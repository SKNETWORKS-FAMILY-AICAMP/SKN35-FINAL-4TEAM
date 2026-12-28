"""① 고객 MCP 서버·문항 파일로 여는 게이트웨이. 시험용 stdio 서버만 쓰고 모델 호출 없음."""

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx2
import pytest
from test_eng_gateway import TrialKey, client, connect

from slotagent.engine.eng_gateway import Gateway
from slotagent.engine.eng_stdio_pack import StdioPack
from slotagent.engine.loop import ToolEnvironmentError

SCHEMA = {"type": "object", "properties": {"repo": {"type": "string"}}, "required": ["repo"]}
KEY = TrialKey("candidate", "Q1", 1)
ANSWER = {"answer": {"count": 2}}


def write(tmp_path, *, listed=SCHEMA, change=None, **mode):
    config = json.dumps({"tools": [{"name": "list_issues", "inputSchema": listed}], "pid_file": str(tmp_path / "pid"), **mode})
    data = {
        "servers": {"customer": [sys.executable, "-u", str(Path(__file__).with_name("eng_stdio_server.py")), config]},
        "tools": [{"name": "list_issues", "description": "이슈 조회", "parameters": SCHEMA, "service": "github",
                   "access": "read", "origin": "mcp:customer"}],
        "tasks": [{"code": "Q1", "prompt": "열린 이슈는 몇 개인가요? answer 칸: count", "conditions": [
            {"kind": "info", "spec": {"schema_version": 1, "key": "count", "match": "number", "expected": 2}},
            {"kind": "link", "spec": {"schema_version": 2, "gate": True, "key": "seen_148",
                                      "seen": {"result_contains": ["148"]}, "supports": ["count"]}}]}],
    }
    if change:
        change(data)
    path = tmp_path / "customer.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def run(pack, use, *, timeout_sec=20, sealed=False):
    async def case():
        gateway = Gateway(pack, 8080)
        async with gateway.open(KEY, timeout_sec=timeout_sec) as trial:
            trial.start()
            async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
                await use(mcp)
            trial.close()
            return trial.result(sealed=sealed)

    return asyncio.run(case())


def test_customer_server_and_answer_are_graded_with_trace(tmp_path):
    pack = StdioPack(write(tmp_path))

    async def solve(mcp):
        assert {t.name for t in (await mcp.list_tools()).tools} == {"list_issues", "submit_answer"}
        assert "148" in (await mcp.call_tool("list_issues", {"repo": "a"})).content[0].text
        await mcp.call_tool("submit_answer", ANSWER)

    async def guess(mcp):
        assert (await mcp.call_tool("list_issues", {"repo": 1})).is_error   # 인자가 틀리면 서버에 안 보냄
        await mcp.call_tool("submit_answer", ANSWER)

    result = run(pack, solve)
    assert result["rule_success"] and result["practice_environment"] == "customer_stdio"
    assert [s["name"] for s in result["trace"]["spans"]] == ["list_issues"] and result["pack_sha256"] == pack.sha256
    result = run(pack, guess, sealed=True)   # 자료를 안 보고 맞힌 답은 떨어짐
    assert result["failure_reason"] == "rule_failed" and result["conditions"] == {1: True, 2: False}
    loose = run(pack, guess)   # 관문 밖에서 봤을 수 있으면 실패 대신 보류(② 12/19)
    assert not loose["rule_success"] and loose["rule_undecidable"] and loose["undecided"] == {2: "outside_unobserved"}
    assert result["trace"]["spans"][0]["error"] == "agent_invalid_tool_call"


@pytest.mark.parametrize("mode", ["exit", "rpc_error", "bad_json"])
def test_dead_customer_server_is_env_error_not_agent_failure(tmp_path, mode):
    async def use(mcp):
        assert (await mcp.call_tool("list_issues", {"repo": "a"})).is_error
        assert (await mcp.call_tool("submit_answer", ANSWER)).is_error

    result = run(StdioPack(write(tmp_path, mode=mode)), use)
    assert (result["run_outcome"], result["outcome_reason"]) == ("env_error", "env_mcp_server_down")
    assert not result["submitted"] and not result["rule_success"]


def test_slow_server_at_attempt_deadline_is_not_env_error_and_is_stopped(tmp_path):
    async def use(mcp):
        assert "attempt_expired" in (await mcp.call_tool("list_issues", {"repo": "a"})).content[0].text

    begun = time.monotonic()
    result = run(StdioPack(write(tmp_path, mode="call_timeout")), use, timeout_sec=1)
    assert result["run_outcome"] != "env_error" and time.monotonic() - begun < 15


def test_closing_attempt_during_customer_call_stops_server(tmp_path):
    async def case():
        gateway = Gateway(StdioPack(write(tmp_path, mode="call_timeout")), 8080)
        begun = time.monotonic()
        async with gateway.open(KEY, timeout_sec=60) as trial:
            trial.start()
            running = asyncio.create_task(gateway.pack.call(trial.data, "list_issues", {"repo": "a"}, 60))
            await asyncio.sleep(0.3)
            running.cancel()
            trial.close()
            with pytest.raises(asyncio.CancelledError):
                await running
        return time.monotonic() - begun

    assert asyncio.run(case()) < 15


def test_changed_server_tool_stops_before_agent_starts(tmp_path):
    pack = StdioPack(write(tmp_path, listed={"type": "object", "properties": {}}))
    with pytest.raises(ToolEnvironmentError):
        run(pack, None)


@pytest.mark.parametrize("change", [
    lambda d: d["tools"][0].update(name="submit_answer"),
    lambda d: d["tools"].append(d["tools"][0]),
    lambda d: d["tasks"].append(d["tasks"][0]),
    lambda d: d["tasks"][0].update(write_scenario={}),
    lambda d: d["tasks"][0].update(conditions=[]),
    lambda d: d["tasks"][0]["conditions"][0]["spec"].pop("expected"),
    lambda d: d["servers"].clear(),
])
def test_bad_customer_file_is_refused(tmp_path, change):
    with pytest.raises(ValueError):
        StdioPack(write(tmp_path, change=change))


def test_cli_runs_customer_file(tmp_path, capsys):
    out = tmp_path / "out.jsonl"
    argv = ["--local-dev", "--candidate", "c", "--task", "Q1", "--out", str(out), "--pack"]
    connect.main([*argv, str(write(tmp_path)), "--", sys.executable, "-c", "pass"])
    row = json.loads(out.read_text(encoding="utf-8"))
    assert row["task_code"] == "Q1" and row["failure_reason"] == "submission_missing"
    with pytest.raises(SystemExit):
        connect.main([*argv, str(write(tmp_path, listed={"type": "object"})), "--", sys.executable, "-c", "pass"])
    assert "자료 서버를 시작하지 못했습니다" in capsys.readouterr().err
