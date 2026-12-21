"""Compare a fixed, synthetic KR close with the existing briefing validator."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time

import httpx
from jinja2 import Environment, FileSystemLoader

from app.application.briefing_analysis import BriefingAnalyzer
from app.domain.briefings import BriefingContext, EvidenceSnapshot, ModelOutputError
from app.integrations.llm.gemini_briefing_model import GeminiBriefingModel, SCHEMA, SYSTEM_CONTRACT

HERE = Path(__file__).resolve().parent
GUIDANCE = HERE.parent / "prompt.md"
MODEL_NAME = "Qwen3-1.7B-Q4_K_M"
MODEL_SHA = "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"
SYMBOLS = ("DEMO-A", "DEMO-B", "DEMO-C")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def fixture(count=1):
    if not 1 <= count <= 3:
        raise ValueError("가상 종목은 1~3개입니다.")
    symbols = list(SYMBOLS[:count])
    end = date(2026, 9, 4)
    days = [end - timedelta(days=k) for k in range(29, -1, -1)
            if (end - timedelta(days=k)).weekday() < 5][-21:]
    cutoff = "2026-09-04T16:00:00+09:00"
    ctx = BriefingContext(market="KR", purpose="post_market", trade_date=end,
                          previous_trade_date=days[-2], cutoff_at=cutoff, started_at=cutoff,
                          n=20, sessions=days[1:], symbols=symbols)
    morning = ctx.model_copy(update={"purpose": "pre_market", "sessions": days[:-1],
        "started_at": datetime.fromisoformat("2026-09-04T08:30:00+09:00"),
        "cutoff_at": datetime.fromisoformat("2026-09-04T08:30:00+09:00")})
    old, evidence, sources = [], [], []
    for i, symbol in enumerate(symbols):
        base = 10000 + 2000 * i
        candles = []
        for k, day in enumerate(days[1:]):
            close = base + (k - 18) * 20 + (k % 3) * 10
            volume = 100000 + (k % 3) * 3000
            if k == 19:
                close, volume = [(10500, 220000), (11400, 180000), (14000, 60000)][i]
            opening = candles[-1]["close"] if candles else close - 10
            candles.append(dict(date=str(day), open=opening, high=max(opening, close)+50,
                                low=min(opening, close)-50, close=close, volume=volume))
        def add(kind, text, published, data=None):
            evidence.append(dict(id=f"{symbol[-1]}-{kind}", symbol=symbol, kind=kind,
                                 source="가상 자료", text=text, published_at=published,
                                 collected_at=cutoff, data=data or {}))
            sources.append(dict(symbol=symbol, source="가상 자료", kind=kind, status="ok"))
        add("chart", "20거래일 일봉, 원·주", "2026-09-04T15:30:00+09:00", {"candles": candles})
        add("news", ["신제품 출하 시작. 매출 규모 미공개.", "주요 고객의 주문 이연 보도.",
                     "신규 사업 검토 보도. 확정 일정 없음."][i], "2026-09-04T11:00:00+09:00")
        if i < 2:
            add("disclosure", ["공급 계약 체결. 계약 금액 비공개.", "공급 일정 연기. 변경일 미정."][i],
                "2026-09-03T17:00:00+09:00")
            old.append(dict(symbol=symbol, verdict=["보류", "매수"][i],
                            reason=["거래량 회복 확인 필요", "공급 일정 유지 기대"][i],
                            next_observation=["거래량이 20만 주 이상인지 확인", "공급 지연 여부 확인"][i]))
        else:
            sources.append(dict(symbol=symbol, source="가상 자료", kind="disclosure",
                                status="failed", detail="공시 조회 실패"))
    guidance = GUIDANCE.read_text(encoding="utf-8").strip()
    previous_context = morning.model_dump(mode="json")
    previous_context["symbols"] = symbols[:2]
    prev = dict(result={"summary": "가상 장전 브리핑", "items": old},
                context=previous_context, prompt_id=digest(guidance), eligible_symbols=symbols[:2])
    snap = EvidenceSnapshot(evidence=evidence, sources=sources, eligible_symbols=symbols)
    return ctx, snap, guidance, prev


def local_schema(value):
    if isinstance(value, dict):
        return {k: v.lower() if k == "type" else local_schema(v) for k, v in value.items()}
    return value


class Device:
    def __init__(self, client):
        self.client = client

    def generate(self, *, prompt, payload, validation_errors=None):
        content = json.dumps({"analysis_guidance": prompt, "input": payload,
                              "validation_errors": validation_errors}, ensure_ascii=False)
        body = {"messages": [{"role": "system", "content": SYSTEM_CONTRACT},
                             {"role": "user", "content": content}],
                "temperature": 0, "max_tokens": 2600,
                "response_format": {"type": "json_schema", "json_schema":
                    {"name": "briefing", "strict": True, "schema": local_schema(SCHEMA)}}}
        response = self.client.post("/v1/chat/completions", json=body)
        response.raise_for_status()
        try:
            result = response.json()
            choice = result["choices"][0]
            if choice["finish_reason"] != "stop" or result.get("truncated"):
                raise RuntimeError("truncated")
            return json.loads(choice["message"]["content"])
        except (TypeError, KeyError, IndexError, ValueError) as exc:
            raise ModelOutputError("로컬 JSON 형식 오류") from exc


@contextmanager
def server(exe, model):
    with model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL_SHA:
            raise ValueError("Qwen3 모델 파일 해시를 확인하세요.")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
    args = [str(exe.resolve()), "-m", str(model.resolve()), "--host", "127.0.0.1",
            "--port", port, "-c", "16384", "-np", "1", "--reasoning", "off",
            "--no-webui", "--no-context-shift", "--no-slots", "--no-mmproj"]
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "SYSTEMROOT", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA"}}
    process = subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with httpx.Client(base_url="http://127.0.0.1:" + port, timeout=240, trust_env=False) as client:
            for _ in range(180):
                if process.poll() is not None:
                    raise RuntimeError("llama-server 시작 실패")
                try:
                    if client.get("/health", timeout=1).is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.5)
            else:
                raise RuntimeError("llama-server 준비 시간 초과")
            yield Device(client)
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)


class Observed:
    def __init__(self, model):
        self.model = model
        self.calls = []

    def generate(self, *, prompt, payload, validation_errors=None):
        self.calls.append(digest([SYSTEM_CONTRACT, SCHEMA, prompt, payload]))
        return self.model.generate(prompt=prompt, payload=payload, validation_errors=validation_errors)


def evaluate(model, data, name):
    obs = Observed(model)
    ctx, snap, guidance, prev = data
    started = time.monotonic()
    try:
        result = BriefingAnalyzer(obs).analyze(ctx, snap, guidance, previous=prev, prompt_id=digest(guidance))
        result_data = {"result": result.model_dump(mode="json")}
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        cause = exc.__cause__ if isinstance(exc.__cause__, httpx.HTTPError) else exc
        error = type(cause).__name__
        if isinstance(cause, httpx.HTTPStatusError):
            error += " " + str(cause.response.status_code)
        result_data = {"error": error}
    return dict(model=name, seconds=round(time.monotonic()-started, 2), inputs=obs.calls, **result_data)


def status(runs):
    hashes = {key for run in runs for key in run["inputs"]}
    if len(hashes) > 1:
        return "입력 불일치 · 비교 무효"
    if len(runs) != 2 or any("result" not in r or not r["inputs"] for r in runs):
        return "비교 미완료"
    return "동일 입력 확인"


def verify_replay(data, runs):
    # Reconstruct the actual production payload without calling either provider.
    class Probe:
        def generate(self, **kwargs):
            raise RuntimeError("input observed")

    expected = evaluate(Probe(), data, "probe")["inputs"]
    if not expected or status(runs) != "동일 입력 확인" or runs[0]["inputs"][0] != expected[0]:
        raise ValueError("실행 기록과 현재 자료·지침이 달라 재생할 수 없습니다.")


def render(data, runs, output, replay=False):
    ctx, snap, guidance, previous = data
    env = Environment(loader=FileSystemLoader(HERE), autoescape=True)
    env.policies["json.dumps_kwargs"] = {"ensure_ascii": False}
    html = env.get_template("compare.html").render(ctx=ctx, snap=snap, previous=previous["result"],
        runs=runs, state=status(runs), replay=replay, guidance=guidance)
    output.write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send synthetic data and prompt.md to Gemini")
    parser.add_argument("--server", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--count", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--env", type=Path)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--output", type=Path, default=Path("briefing-demo.html"))
    args = parser.parse_args()
    if args.live:
        if not args.server or not args.model:
            parser.error("--server and --model are required")
        if args.env:
            from dotenv import dotenv_values
            settings = dotenv_values(args.env, interpolate=False)
            for key in ("GEMINI_MODEL", "GEMINI_API_KEY"):
                if settings.get(key):
                    os.environ[key] = settings[key]
        if not os.getenv("GEMINI_API_KEY"):
            parser.error("GEMINI_API_KEY required")
        data = fixture(args.count)
        started = time.monotonic()
        with server(args.server, args.model) as device:
            prep = round(time.monotonic()-started, 2)
            local = evaluate(device, data, MODEL_NAME)
            local["prepare"] = prep
            print("device", local.get("error", "ok"), local["seconds"], flush=True)
        gemini = evaluate(GeminiBriefingModel(), data, os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
        runs = [gemini, local]
        print("gemini", gemini.get("error", "ok"), gemini["seconds"], status(runs))
        if args.capture:
            args.capture.write_text(json.dumps(dict(count=args.count, runs=runs), ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    else:
        saved = json.loads((HERE / "sample.json").read_text(encoding="utf-8"))
        data, runs = fixture(saved["count"]), saved["runs"]
        verify_replay(data, runs)
    render(data, runs, args.output, replay=not args.live)


if __name__ == "__main__":
    main()
