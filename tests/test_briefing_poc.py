"""Offline checks for the independent KR briefing PoC (FR-C18 to C22)."""
from datetime import timedelta
import json
import sys

import httpx
import pytest

from poc import briefing as poc


class Morning:
    def __init__(self):
        self.sent = []

    def generate(self, *, payload, **kwargs):
        self.sent.append(payload)
        return {"summary": "장전", "items": [
            dict(symbol=s, verdict=v, reason="기존 근거", comparison_reason="비교 불가",
                 evidence_ids=[s+"-chart"], limitations=[], next_observation=c)
            for s, v, c in zip(payload["analyze_symbols"], ["매수", "매도", "보류"], poc.CONDITIONS)
        ]}


def morning(source):
    return poc.MorningPlanner(Morning()).plan(source, "test")


def note():
    return dict(reflection="전일 대비 종가가 상승했고 거래량도 증가했다.",
                next_check="다음 종가도 오늘 종가보다 높을까?")


@pytest.mark.parametrize("count", [1, 2, 3])
def test_no_future_evidence_or_private_fields(count):
    source = poc.fixture(count)
    model = Morning()
    first = poc.MorningPlanner(model).plan(source, "test")
    payload, = model.sent
    assert payload["context"]["purpose"] == "pre_market"
    assert payload["previous"] is None
    for item in payload["evidence"]["evidence"]:
        assert item["kind"] != "news"
        if item["kind"] == "chart":
            bars = item["data"]["candles"]
            assert len(bars) == 20 and all(b["date"] < str(source.day) for b in bars)
    source.stocks[0].closing = None
    source.stocks[0].titles[-1].text = "마감 후 추가한 내용"
    assert morning(source)["record"]["inputs"] == first["record"]["inputs"]
    source.stocks[0].titles[-1].published = poc.datetime.fromisoformat("2026-09-04T08:30:00+09:00")
    assert morning(source)["record"]["inputs"] != first["record"]["inputs"]


def test_reject_invalid_history_and_count():
    for count in (0, 4):
        with pytest.raises(ValueError):
            poc.fixture(count)
    source = poc.fixture()
    source.stocks[0].history[-1].day = source.day
    with pytest.raises(ValueError):
        poc.Replay.model_validate_json(source.model_dump_json())


@pytest.mark.parametrize("bad", [{"next_observation": "상당한 변화"}, {"evidence_ids": ["DEMO-B-chart"]},
                                 {"verdict": "기대"}, {"symbol": "다른 종목"}])
def test_validate_and_retry_morning(bad):
    class Bad(Morning):
        def generate(self, **kwargs):
            response = super().generate(**kwargs)
            response["items"][0].update(bad)
            return response

    model = Bad()
    with pytest.raises(poc.ModelOutputError):
        poc.MorningPlanner(model).plan(poc.fixture(2), "test")
    assert len(model.sent) == 2


def test_one_way_handoff(monkeypatch):
    source = poc.fixture()
    saved = morning(source)
    snapshot = poc.digest(saved)
    monkeypatch.setattr(poc.GeminiBriefingModel, "generate", lambda *a, **kw: pytest.fail("Gemini"))
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.host == "127.0.0.1"
        schema = body["response_format"]["json_schema"]["schema"]
        assert set(schema["properties"]) == {"reflection", "next_check"}
        facts = json.loads(body["messages"][1]["content"])
        assert set(facts) == {"장전 관찰 조건", "대조 결과", "전일 대비 종가", "전일 대비 거래량"}
        return httpx.Response(200, json={"choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(note())}}]})

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="http://127.0.0.1") as client:
        result = poc.CloseReview(poc.Device(client)).run(source, saved)
    assert len(requests) == 3 and poc.digest(saved) == snapshot
    a, b, c = result["rows"]
    assert [a["status"], b["status"], c["status"]] == ["조건 충족", "조건 충족", "조건 미충족"]
    assert a["note"] == note() and b["note"] is None and c["note"] is None
    assert c["plan"]["verdict"] == "보류" and "verdict" not in c


def test_compound_condition_and_equality():
    prev = poc.fixture(1).stocks[0].history[-1]
    assert not any(poc.evaluate(q, prev, prev) for q in poc.CONDITIONS)
    for delta, q in [(1, poc.CONDITIONS[3]), (-1, poc.CONDITIONS[4])]:
        end = prev.model_copy(update={"close": prev.close + delta})
        assert not poc.evaluate(q, prev, end)
        end.volume += 1
        assert poc.evaluate(q, prev, end)


def test_missing_record_and_partial_close():
    source = poc.fixture()
    saved = morning(source)
    source.stocks[0].confirmed = False
    source.stocks[1].closing.day -= timedelta(days=1)
    assert poc.CloseReview(None).run(source, None)["calls"] == 0
    result = poc.CloseReview(None).run(source, saved)
    assert [r["status"] for r in result["rows"]] == ["판단 불가", "판단 불가", "조건 미충족"]
    assert result["rows"][0]["after"] is None


@pytest.mark.parametrize("bad", [dict(note(), verdict="매수"), dict(note(), reflection="매 도 하세요."),
                                 dict(note(), reflection="종가 상승, 거래량 증가로 조건 미충족"),
                                 dict(note(), next_check="내일은 매수"), None])
def test_fail_closed_preserves_facts(bad):
    class Invalid:
        def explain(self, facts):
            if bad is None:
                raise httpx.ConnectError("offline")
            return bad

    source = poc.fixture(1)
    row, = poc.CloseReview(Invalid()).run(source, morning(source))["rows"]
    assert row["status"] == "조건 충족" and row["after"]["close"] == 10500
    assert row["note"] is None


def test_unrelated_or_changed_record(tmp_path):
    source = poc.fixture()
    data = morning(source)
    path = tmp_path / "record.json"
    poc.save(path, data)
    with pytest.raises(FileExistsError):
        poc.save(path, morning(source))
    with pytest.raises(ValueError):
        poc.CloseReview(None).run(poc.fixture(2), data)
    source.day += timedelta(days=1)
    with pytest.raises(ValueError):
        poc.CloseReview(None).run(source, data)
    data["record"]["items"][0]["verdict"] = "보류"
    with pytest.raises(ValueError):
        poc.CloseReview(None).run(poc.fixture(), data)


def test_offline_replay(monkeypatch, tmp_path):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("network"))
    output = tmp_path / "result.html"
    monkeypatch.setattr(sys, "argv", ["poc.briefing", "--output", str(output)])
    poc.main()
    assert "구조 비교" in output.read_text(encoding="utf-8")
    snapshot = json.loads((poc.HERE / "sample.json").read_bytes())
    data = poc.verify_replay(snapshot)
    assert data["morning"]["record"]["inputs"] == poc.input_hash(*poc.morning_input(poc.fixture()))
    assert len(data["rows"]) == 3 and all(row["note"] for row in data["rows"])
    data["source"] = "<script>bad()</script>"
    poc.render(data, output)
    assert "<script>bad()" not in output.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        poc.verify_replay(snapshot)


def test_absent_morning_never_triggers_model(monkeypatch, tmp_path):
    monkeypatch.setattr(poc, "server", lambda *a: pytest.fail("model"))
    output = tmp_path / "result.html"
    monkeypatch.setattr(sys, "argv", ["poc.briefing", "--review", str(tmp_path/"missing.json"),
                                      "--output", str(output)])
    poc.main()
    assert "당일 장전 기록 없음" in output.read_text(encoding="utf-8")
