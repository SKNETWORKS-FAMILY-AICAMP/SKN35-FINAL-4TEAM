"""① 외부 평가 push와 공통 채점 투영. 가짜 모델·로컬 HTTP·동결 dev 자료만 사용."""

import asyncio
import gc
import importlib
import json
import os
import sys
import warnings
from contextlib import asynccontextmanager

import httpx2
import pytest
from conftest import ROOT
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine import eng_agent_push as push
from slotagent.engine.eng_gateway import Gateway, GatewayAttempt, ReadOnlyPack, TrialKey

sys.path.insert(0, str(ROOT / "scripts"))
connect = importlib.import_module("eng_agent_connect")
runner = importlib.import_module("eng_agent_runner")

OLD_PACK = connect.PACK.with_name("v0.3-grader020-review5")   # 조회 문항이 많아 시험은 계속 이 팩으로
CODE = "CONFIG_OVERRIDE_PRECEDENCE-001"
OTHER = "CONFIG_OVERRIDE_PRECEDENCE-002"
KEY = TrialKey("candidate", CODE, 1)


@pytest.fixture(scope="module")
def pack():
    return ReadOnlyPack(OLD_PACK)


def plan(code):
    plans = json.loads((OLD_PACK / "reference/plans.json").read_text(encoding="utf-8"))
    return plans[code]


@asynccontextmanager
async def client(gateway, trial, transport=None, extra=None):
    async with httpx2.AsyncClient(transport=transport, trust_env=False,
                                  headers={"Authorization": f"Bearer {trial.credential}", **(extra or {})}) as http:
        async with streamable_http_client(gateway.url, http_client=http, terminate_on_close=False) as streams:
            async with ClientSession(*streams, read_timeout_seconds=5) as session:
                await session.initialize()
                yield session


def test_attempts_bind_credentials_and_keep_task_data_and_counters_apart(pack):
    async def case():
        gateway = Gateway(pack, 8080)
        transport = httpx2.ASGITransport(app=gateway)
        async with (
            gateway.open(KEY, timeout_sec=20) as first,
            gateway.open(TrialKey("candidate", OTHER, 1), timeout_sec=20) as second,
        ):
            assert first.credential != second.credential and first.trial_id != second.trial_id
            assert first.task["code"] == CODE and second.task["code"] == OTHER
            for trial in (first, second):
                trial.start()
            async with httpx2.AsyncClient(transport=transport) as http:
                assert (await http.post(gateway.url, headers={"Mcp-Session-Id": "irrelevant"})).status_code == 401
                assert (await http.post(gateway.url + "/admin")).status_code == 404
            async with client(gateway, first, transport) as a, client(gateway, second, transport) as b:
                tools = {tool.name for tool in (await a.list_tools()).tools}
                assert tools == set(first.allowed) | {"submit_answer"}
                n1, a1 = plan(CODE)["calls"][0]
                n2, a2 = plan(OTHER)["calls"][0]
                left, right = await asyncio.gather(a.call_tool(n1, a1), b.call_tool(n2, a2))
                assert left.content[0].text == runner.practice_tools(CODE)(n1, a1, 5)
                assert right.content[0].text == runner.practice_tools(OTHER)(n2, a2, 5)
                await a.call_tool(n1, a1)
                assert sum(first.data.used.values()) == 2 and sum(second.data.used.values()) == 1
        async with httpx2.AsyncClient(transport=transport) as http:
            assert (await http.post(gateway.url, headers={"Authorization": f"Bearer {first.credential}"})).status_code == 401
        assert len(pack.tasks) == 41   # 53 에서 제한 4유형(12문항) 뺌
        with pytest.raises(ValueError, match="읽기 전용 dev"):
            async with gateway.open(TrialKey("candidate", "SCHEDULED_JOB_MISSING_RUN-001", 1), timeout_sec=20):
                pytest.fail("쓰기 시나리오 문항이 열렸습니다")

    asyncio.run(case())


def test_submit_retries_once_and_closes_reads_and_duplicate_submissions(pack):
    async def case():
        gateway = Gateway(pack, 8080)
        async with gateway.open(KEY, timeout_sec=20) as trial:
            trial.start()
            async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as session:
                invalid = await session.call_tool("submit_answer", {"answer": []})
                assert invalid.is_error and trial.answer is None
                outcomes = await asyncio.gather(
                    session.call_tool("submit_answer", {"answer": {"choice": "one"}}),
                    session.call_tool("submit_answer", {"answer": {"choice": "two"}}),
                )
                assert sum(not r.is_error for r in outcomes) == 1
                first = trial.answer
                name, args = plan(CODE)["calls"][0]
                assert (await session.call_tool(name, args)).is_error
                assert (await session.call_tool("submit_answer", {"answer": {}})).is_error
                assert trial.answer == first and trial.recorder.spans == []
        result = trial.result()
        assert result["submission"]["submission"] == "accepted"
        assert result["output"] == json.loads(first)
        assert result["time_basis"] == "push_start_to_submission"

    asyncio.run(case())


def test_missing_submission_preserves_stop_reason_and_has_null_cost(pack):
    async def case():
        gateway = Gateway(pack, 8080)
        for termination, expected in [(None, "completed"), ("timeout_wall_clock", "timeout"),
                                      ("agent_launch_failed", "agent_error"),
                                      ("env_mcp_server_down", "env_error")]:
            async with gateway.open(KEY, timeout_sec=20) as trial:
                trial.start()
            result = json.loads(json.dumps(trial.result(termination_reason=termination), allow_nan=False))
            assert result["failure_reason"] == "submission_missing"
            assert result["run_outcome"] == expected and result["termination_reason"] == termination
            assert result["cost_source"] == "none" and result["cost_krw"] is None and result["usage"] is None
            assert result["trace"]["usage"] == {} and result["outside_gateway_tools"] == "unknown"
            assert result["time_basis"] == "push_start_to_end"
            assert trial.credential not in json.dumps(result)

    asyncio.run(case())


@pytest.mark.parametrize("missing", [False, True])
def test_dev_rules_match_between_direct_runner_and_http_baseline(pack, missing):
    async def case():
        t = pack.task(CODE)
        reference = plan(CODE)
        answer = reference["answer"]
        if isinstance(answer, str):
            answer = json.loads(answer)
        if missing:
            answer = {}
        replies = [Reply(tool_calls=(ToolCall(str(i), name, json.dumps(args)),))
                   for i, (name, args) in enumerate(reference["calls"])]
        replies.append(Reply(tool_calls=(ToolCall("final", "submit_answer", json.dumps({"answer": answer})),)))
        model = FakeModel(replies)
        snap = runner.base_snapshot()
        snap["tools"] = pack.tools
        snap["write_tools"] = []
        base_flow = runner.load_flow("base")
        direct, _ = runner.run_trial(base_flow, t, 1, FakeModel(replies), snap)
        graded = runner.grade(t, direct, snap, base_flow)
        async with connect.local_gateway(pack) as gateway:
            external = await connect.run_baseline(gateway, KEY, snap, 1, model, runner.PREREG)
        assert external["submitted"] and external["output"] == answer
        assert external["conditions"] == graded["conditions"]
        assert external["rule_success"] == graded["rule_success"] == (not missing)
        assert external["rule_undecidable"] is False
        assert external["failure_reason"] == ("rule_failed" if missing else None)
        assert external["cost_krw"] is None
        assert external["time_basis"] == "baseline_start_to_submission"
        assert external["practice_environment"] == "local_pack_source" and external["p03_verified"] is False
        assert external["grading_mode"] == "dev_rules_only" and external["tool_profile"] == "read_only_and_submit"
        assert {tool["function"]["name"] for tool in model.requests[0]["tools"]} == (
            {tool["name"] for tool in pack.tools} | {"submit_answer"}
        )
        assert [s["tool_result"] for s in external["trace"]["spans"]] == [
            s["tool_result"] for s in direct["spans"] if s["kind"] == "tool"
        ]
        assert external["read_only_context_match"]
        assert {s["kind"] for s in external["trace"]["spans"]} == {"tool"}

    asyncio.run(case())


@pytest.mark.parametrize("scope", ["in_scope", "out_of_scope"])
def test_gateway_scores_submission_using_preflight_scope(pack, monkeypatch, scope):
    async def case():
        gateway = Gateway(pack, 8080)
        transport = httpx2.ASGITransport(app=gateway)
        async with gateway.open(KEY, timeout_sec=20) as trial:
            trial.start()
            async with client(gateway, trial, transport) as session:
                denied = await session.call_tool("nonexistent_tool", {})
                assert denied.is_error and json.loads(denied.content[0].text)["error"] == "tool_not_allowed"
                reference = plan(CODE)
                for name, args in reference["calls"]:
                    assert not (await session.call_tool(name, args)).is_error
                answer = reference["answer"]
                if isinstance(answer, str):
                    answer = json.loads(answer)
                assert not (await session.call_tool("submit_answer", {"answer": answer})).is_error
            trial.close()
            result = trial.result()
        assert result["submitted"] and result["template_scope"] == scope
        assert result["rule_success"] == (scope == "in_scope")
        assert result["failure_reason"] == (None if scope == "in_scope" else "out_of_scope")
        assert not result["read_only_context_match"]
        assert result["rejected_calls"] == [{"name": "nonexistent_tool", "reason": "tool_not_allowed"}]

    monkeypatch.setitem(pack.scopes, pack.task(CODE)["template"], scope)
    asyncio.run(case())


def test_baseline_records_hidden_builtin_without_changing_preflight_scope(pack):
    async def case():
        snap = runner.base_snapshot()
        model = FakeModel([
            Reply(tool_calls=(ToolCall("hidden", "request_user_confirmation",
                                       '{"action":{"tool_name":"create_issue","arguments":{}}}'),)),
            Reply(tool_calls=(ToolCall("final", "submit_answer", '{"answer":{}}'),)),
        ])
        async with connect.local_gateway(pack) as gateway:
            result = await connect.run_baseline(gateway, KEY, snap, 1, model, runner.PREREG)
        assert result["submitted"] and result["failure_reason"] == "rule_failed"
        assert result["template_scope"] == "in_scope" and not result["read_only_context_match"]
        assert result["rejected_calls"] == [{"name": "request_user_confirmation", "reason": "tool_not_allowed"}]
        assert result["trace"]["spans"] == []

    asyncio.run(case())


def test_baseline_cannot_submit_after_its_deadline(pack, monkeypatch):
    async def case():
        model = FakeModel([Reply(tool_calls=(ToolCall("final", "submit_answer", '{"answer":{}}'),))])
        async with connect.local_gateway(pack) as gateway:
            result = await connect.run_baseline(gateway, KEY, runner.base_snapshot(), 1, model, runner.PREREG)
        assert not result["submitted"]
        assert result["run_outcome"] == "timeout" and result["termination_reason"] == "timeout_wall_clock"

    monkeypatch.setattr(GatewayAttempt, "remaining_sec", lambda self: 0.0)
    asyncio.run(case())


def test_push_process_gets_prompt_as_data_and_observes_no_model_calls(pack):
    async def case():
        async with connect.local_gateway(pack) as gateway:
            # stdin을 읽고 API 호출 없이 끝나는 별도 프로세스입니다.
            fake_cli = "import os,sys; assert sys.stdin.read(); assert os.environ['SLOTAGENT_MCP_URL']==sys.argv[1]"
            row = await connect.run_push(gateway, KEY, [sys.executable, "-c", fake_cli, "{mcp_url}"], 20)
            assert row["run_outcome"] == "completed" and row["failure_reason"] == "submission_missing"
            assert row["cost_krw"] is None
            submitting_cli = """
import json, os, sys, urllib.request
assert sys.stdin.read()
def send(method, params):
    body = {"jsonrpc": "2.0", "id": method, "method": method, "params": params}
    req = urllib.request.Request(os.environ["SLOTAGENT_MCP_URL"], data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + os.environ["SLOTAGENT_MCP_TOKEN"],
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
    })
    with urllib.request.urlopen(req, timeout=5) as response:
        return json.load(response)["result"]
send("initialize", {"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"fake","version":"1"}})
assert not send("tools/call", {"name":"submit_answer","arguments":{"answer":{}}}).get("isError", False)
"""
            submitted = await connect.run_push(
                gateway, KEY, [sys.executable, "-c", submitting_cli], 20, capture_cli_output=True
            )
            assert submitted["termination_reason"] is None and submitted["submitted"]
            assert submitted["output"] == {} and submitted["failure_reason"] == "rule_failed"
            assert submitted["cli_diagnostics"] == {"exit_code": 0}
            assert submitted["trial_id"] != row["trial_id"]
            timeout = await connect.run_push(
                gateway, KEY, [sys.executable, "-c", "import time; time.sleep(10)"], 0.1, capture_cli_output=True
            )
            assert timeout["run_outcome"] == "timeout" and timeout["termination_reason"] == "timeout_wall_clock"
            assert timeout["failure_reason"] == "submission_missing"
        prompt = '내용 "\n{mcp_url} & $()'
        argv, stdin = connect.push_args([sys.executable, "{prompt}"], prompt, "http://127.0.0.1:8080/mcp")
        assert argv[1] == prompt and stdin is None

    asyncio.run(case())


@pytest.mark.parametrize("cancelled", [None, lambda: False])
def test_no_time_left_before_waiting_leaves_no_unused_coroutine(cancelled):
    async def case():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(push._until_done(None, None, cancelled), timeout=0)

    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        asyncio.run(case())
        gc.collect()
    assert not [w for w in seen if "never awaited" in str(w.message)]


def test_push_passes_only_needed_host_environment(pack, monkeypatch):
    for name in ("DATABASE_URL", "OPENAI_API_KEY", "UNKNOWN_HOST_VALUE", "DOCKER_HOST"):
        monkeypatch.setenv(name, "host-only")
    code = "import os,sys; sys.exit(3 if 'host-only' in os.environ.values() else 0 if os.environ['GIVEN']=='x' else 4)"

    async def case():
        async with connect.local_gateway(pack) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", code], 20, agent_env={"GIVEN": "x"})

    assert asyncio.run(case())["cli_diagnostics"]["exit_code"] == 0


def test_relay_key_is_redacted_whatever_its_variable_is_called(pack, monkeypatch):
    monkeypatch.setenv("MY_UPSTREAM", "relay-key-value-123")

    async def case():
        async with connect.local_gateway(pack) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", "print('relay-key-value-123 end')"], 20,
                                          capture_cli_output=True, hide_env="MY_UPSTREAM")

    assert asyncio.run(case())["cli_diagnostics"]["stdout_tail"].rstrip() == "[REDACTED] end"


def test_push_captures_bounded_failure_output_and_redacts_credentials(pack):
    async def case():
        failing_cli = """
import os, sys
print('discarded-prefix:' + 'x' * 200_000 + ':stdout-end')
print(os.environ['SLOTAGENT_MCP_TOKEN'], os.environ['SLOTAGENT_TEST_API_KEY'], 'stderr-end', file=sys.stderr)
sys.exit(42)
"""
        async with connect.local_gateway(pack) as gateway:
            command = [sys.executable, "-c", failing_cli]
            row = await connect.run_push(gateway, KEY, command, 20, capture_cli_output=True, agent_env=given)
            quiet_row = await connect.run_push(gateway, KEY, command, 20, agent_env=given)
        assert row["termination_reason"] == "agent_nonzero_exit"
        diagnostics = row["cli_diagnostics"]
        assert diagnostics["exit_code"] == 42
        assert len(diagnostics["stdout_tail"]) == push._CLI_TAIL_BYTES
        assert diagnostics["stdout_tail"].rstrip().endswith(":stdout-end")
        assert "discarded-prefix" not in diagnostics["stdout_tail"]
        assert diagnostics["stderr_tail"].rstrip() == "[REDACTED] [REDACTED] stderr-end"
        assert quiet_row["cli_diagnostics"] == {"exit_code": 42}

    given = {"SLOTAGENT_TEST_API_KEY": "test-private-key-do-not-record"}
    asyncio.run(case())


def test_push_redacts_secret_fragments_at_output_tail_boundary(pack, monkeypatch):
    async def case():
        failing_cli = """
import os, sys
secret = os.environ['SLOTAGENT_TEST_API_KEY'].encode()
sys.stdout.buffer.write(b'x' * 5000 + secret + b'y' * 4046 + secret + b'z' * 20)
sys.stderr.buffer.write(secret + b'q' * 4070)
sys.exit(42)
"""
        async with connect.local_gateway(pack) as gateway:
            command = [sys.executable, "-c", failing_cli]
            row = await connect.run_push(gateway, KEY, command, 20, capture_cli_output=True,
                                         agent_env={"SLOTAGENT_TEST_API_KEY": "S" * 64})
        assert row["termination_reason"] == "agent_nonzero_exit"
        tail = row["cli_diagnostics"]["stdout_tail"]
        assert "SSSS" not in tail
        assert tail.endswith("[REDACTED]" + "z" * 20)
        assert row["cli_diagnostics"]["stderr_tail"] == "[REDACTED]" + "q" * 4070

    # 실행 환경의 다른 인증값 길이가 재현 버퍼의 경계를 바꾸지 않게 합니다.
    for name in tuple(os.environ):
        if push._SECRET_ENV_NAME.search(name.upper()):
            monkeypatch.delenv(name)
    asyncio.run(case())


def test_push_captures_output_on_zero_exit_without_submission(pack):
    async def case():
        command = [sys.executable, "-c", "import sys; print('cli output'); print('cli warning', file=sys.stderr)"]
        async with connect.local_gateway(pack) as gateway:
            captured = await connect.run_push(gateway, KEY, command, 20, capture_cli_output=True)
            quiet = await connect.run_push(gateway, KEY, command, 20)

        for row in (captured, quiet):
            assert row["run_outcome"] == "completed" and row["termination_reason"] is None
            assert row["failure_reason"] == "submission_missing" and not row["submitted"]
        diagnostics = captured["cli_diagnostics"]
        assert diagnostics["exit_code"] == 0
        assert diagnostics["stdout_tail"].rstrip() == "cli output"
        assert diagnostics["stderr_tail"].rstrip() == "cli warning"
        assert quiet["cli_diagnostics"] == {"exit_code": 0}

    asyncio.run(case())


@pytest.mark.parametrize("printed, output", [
    ('{"status": "found"}', {"status": "found"}),
    ('{"answer": {"status": "found"}}', {"status": "found"}),
    ('찾았습니다.\n```json\n{\n "status": "found"\n}\n```\n끝', {"status": "found"}),
    ('기록\n{"step": 1}\n{"status": "found"}\n', {"status": "found"}),
    ("릴리스는 v1 입니다.", None),                          # 문장을 답으로 바꾸지 않음
    ('{"status": "a", "status": "b"}', None),              # 제출 도구와 같은 중복 키 거절
    ('{"status": "a"}, "other": {}', None),
    ("[1]", None),
])
def test_text_answer_reads_one_json_object_from_stdout(pack, printed, output):
    code = f"import sys; assert '제출 방법' in sys.stdin.buffer.read().decode(); sys.stdout.buffer.write({printed.encode()!r})"

    async def case():
        async with connect.local_gateway(pack) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", code], 20, text_answer=True)

    row = asyncio.run(case())
    assert row["output"] == output and row["submitted"] == (output is not None) and row["text_answer"]
    assert row["failure_reason"] == ("submission_missing" if output is None else "rule_failed")
    assert row["submission"] is None if output is None else row["submission"]["origin"] == "agent_output"


def test_text_answer_ignores_output_of_failed_run(pack):
    async def case():
        async with connect.local_gateway(pack) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", "import sys; print('{}'); sys.exit(3)"], 20,
                                          text_answer=True)

    row = asyncio.run(case())
    assert not row["submitted"] and row["termination_reason"] == "agent_nonzero_exit"


def test_cli_requires_explicit_local_dev_mode(capsys):
    with pytest.raises(SystemExit) as exc:
        connect.main(["--candidate", "local", "--task", CODE, "--out", "unused.jsonl", "--", sys.executable])
    assert exc.value.code == 2 and "--local-dev" in capsys.readouterr().err


def test_self_reported_role_header_is_recorded_as_such(pack):
    """R5 S1: X-Agent-Role 은 근거가 아니라 진단용. 모양이 틀리면 버리고, 없으면 attributes 를 안 붙임."""
    async def case():
        gateway = Gateway(pack, 8080)
        async with gateway.open(KEY, timeout_sec=20) as trial:
            trial.start()
            name, args = plan(CODE)["calls"][0]
            for role in ("investigator", "Bad Role!", None):
                extra = {"X-Agent-Role": role} if role else {}
                async with client(gateway, trial, httpx2.ASGITransport(app=gateway), extra) as session:
                    assert not (await session.call_tool(name, args)).is_error
        return [s.get("attributes") for s in trial.recorder.spans]

    assert asyncio.run(case()) == [{"agent.role": "investigator", "agent.role_source": "self_reported"}, None, None]
