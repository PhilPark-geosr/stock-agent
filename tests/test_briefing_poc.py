import json
import socket

import httpx
import pytest

from poc import briefing as poc


def saved():
    return json.loads((poc.HERE / "sample.json").read_text(encoding="utf-8"))["runs"]


def response(symbol):
    return {"symbol": symbol, "verdict": "보류", "reason": "가상",
            "comparison_reason": "유지", "next_observation": "공시 확인",
            "limitations": [], "evidence_ids": [symbol[-1] + "-chart"]}


def test_offline_replay(monkeypatch, tmp_path):
    def offline(*args, **kwargs):
        pytest.fail("replay must not call network, DB or model runtime")
    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(poc.subprocess, "Popen", offline)
    monkeypatch.setattr("sqlite3.connect", offline)
    monkeypatch.setattr("sys.argv", ["demo"])
    monkeypatch.chdir(tmp_path)
    poc.main()
    rendered = (tmp_path / "briefing-demo.html").read_text(encoding="utf-8")
    assert "동일 입력 확인" in rendered
    assert "장전 대비 변경" in rendered and "장전 대비 유지" in rendered
    assert "GEMINI_API_KEY" not in rendered
    assert {file.name for file in tmp_path.iterdir()} == {"briefing-demo.html"}


@pytest.mark.parametrize("count", [1, 2, 3])
def test_same_input_and_no_delivery(count, monkeypatch, tmp_path):
    data = poc.fixture(count)
    raw = {"summary": "<script>bad()</script>",
           "items": [response(s) for s in data[0].symbols]}
    sent = []

    def answer(request):
        body = json.loads(request.content)
        if request.url.host == "127.0.0.1":
            assert "x-goog-api-key" not in request.headers
            assert body["response_format"]["json_schema"]["schema"]["type"] == "object"
            sent.append(body["messages"][1]["content"])
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
                "message": {"content": json.dumps(raw)}}]})
        assert request.url.host == "generativelanguage.googleapis.com"
        sent.append(body["contents"][0]["parts"][0]["text"])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(raw)}]}}]})

    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://127.0.0.1") as client:
        runs = [poc.evaluate(model, data, str(i)) for i, model in enumerate(
                [poc.GeminiBriefingModel(client=client), poc.Device(client)])]
    assert len(sent) == 2 and sent[0] == sent[1]
    assert poc.status(runs) == "동일 입력 확인"
    out = tmp_path / "result.html"
    poc.render(data, runs, out)
    html = out.read_text(encoding="utf-8")
    assert "<script>bad()" not in html and "test-only" not in html
    if count == 3:
        assert "비교 불가" in html and "공시 조회 실패" in html


def test_wrong_source_correction_and_missing_output():
    class Bad:
        def generate(self, **kwargs):
            return {"summary": "오류", "items": [dict(response("DEMO-A"), evidence_ids=["C-chart"])]}
    failed = poc.evaluate(Bad(), poc.fixture(), "bad")
    assert failed["error"] == "ModelOutputError" and len(failed["inputs"]) == 2
    assert poc.status([saved()[0], failed]) == "비교 미완료"


def test_snapshot_mismatch_blocks_replay():
    runs = saved()
    runs[0]["inputs"][0] = "different"
    assert "무효" in poc.status(runs)
    with pytest.raises(ValueError):
        poc.verify_replay(poc.fixture(2), saved())
    for count in [0, 4]:
        with pytest.raises(ValueError):
            poc.fixture(count)
