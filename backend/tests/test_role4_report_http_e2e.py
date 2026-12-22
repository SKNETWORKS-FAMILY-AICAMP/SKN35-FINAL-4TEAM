"""Verify persisted Runner HTTP report premises and PDF without external service access."""

from intake_demo_support import demo_db as demo_db
from test_eng_http_mcp import KEY, serve
from test_eng_http_mcp_run import (
    SERVER,
    AskThenAnswer,
    check_done,
    listening,
    servers_file,
    work,
)
from test_eng_http_mcp_run import (
    platform as platform,
)
from test_eng_http_mcp_run import (
    runner as runner,
)

from slotagent.common.contracts import validate


def test_runner_http_report_shows_not_frozen_and_g0(runner, monkeypatch, tmp_path):
    connect, client, experiment, run = runner
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    total = client.get(f"/api/experiments/{experiment}/status").json()["trials_total"]
    with listening(client.app) as base, serve(**SERVER) as (url, seen, calls):
        config = servers_file(tmp_path, url)
        for number in range(total):
            assert run(base, config, f"report-{number}.json") == 0
    work(connect, None, AskThenAnswer())
    report = check_done(connect, client, experiment, seen, calls, url)
    content = report["content"]
    validate("report_content", content)
    assert report["interpretation"]["status"] == "restricted"
    assert report["interpretation"]["pairs"] == []
    assert report["interpretation"]["decision_reason"] is None
    assert any("HTTP MCP 포함: 고정 자료 아님" in line for line in content["premises"])
    assert any("자료 동일성이 검증된 성능 비교를 의미하지 않습니다" in line for line in content["premises"])
    assert any("평가 한계(G0)" in line for line in content["premises"])
    assert any("러너 기록" in line for line in content["premises"])
    # Metric-specific result chat must cite the same saved report and retain the interpretation limits.
    for question in ("실험 결과 요약", "성공률 차이와 신뢰구간은?", "시간 차이는?"):
        response = client.post(f"/api/chat/experiments/{experiment}/questions", json={"text": question})
        assert response.status_code == 200
        answer = response.json()
        assert answer["report_ids"] == [report["report_id"]]
        assert all(note in answer["notes"] for note in content["premises"])
        assert KEY not in response.text and url not in response.text
    result = client.get(f"/api/reports/{report['report_id']}/pdf")
    assert result.status_code == 200 and result.content.startswith(b"%PDF-")
