"""① 가짜 모델·도구를 사용해 실제 trace 계약과 대화 연속성을 검증합니다."""

import copy
import json

import pytest
from conftest import load

from slotagent.common import contracts
from slotagent.common.llm import FakeModel, ModelError, Reply, ToolCall
from slotagent.common.snapshot import merge_snapshot
from slotagent.engine.loop import (
    MAX_SAME_FAILURES,
    Dependencies,
    RunCancelled,
    ToolEnvironmentError,
    ToolExecutionError,
    run_agent,
)
from slotagent.engine.replay import _stops_on_truncation, replay


@pytest.fixture
def snapshot():
    data = load("slot_and_candidates.json")
    return merge_snapshot(load("agent_version.json"), data["slot"], data["candidates"][0])


def test_read_tool_then_final_answer_has_complete_conversation_and_trace(snapshot):
    original = copy.deepcopy(snapshot)
    fake = FakeModel(
        [
            Reply(
                text="조회하겠습니다",
                tool_calls=(ToolCall("id1", "list_issues", '{"owner":"acme","repo":"ops-service"}'),),
                in_tokens=20,
                out_tokens=5,
            ),
            Reply(text="열린 이슈는 145, 148입니다.", in_tokens=30, out_tokens=7),
        ]
    )
    calls = []

    def tool(name, args, timeout):
        calls.append((name, args, timeout))
        return '[{"number":145},{"number":148}]'

    result = run_agent(
        snapshot, "열린 이슈를 찾아줘", 9, Dependencies(fake, tool), prereg=load("experiment.json")["prereg"]
    )
    contracts.validate("trace", result.trace)
    assert [s["kind"] for s in result.trace["spans"]] == ["llm", "tool", "llm"]
    assert result.trace["final_answer"] == "열린 이슈는 145, 148입니다."
    assert result.trace["usage"]["in_tokens"] == 50
    assert "tool_desc_tokens" not in result.trace["usage"]
    assert [m["role"] for m in fake.requests[1]["messages"]] == ["system", "user", "assistant", "tool"]
    assert fake.requests[1]["messages"][-1]["tool_call_id"] == "id1"
    assert fake.requests[1]["messages"][-2]["tool_calls"][0]["id"] == "id1"
    assert len(calls) == 1 and calls[0][2] > 0
    assert snapshot == original


@pytest.mark.parametrize(
    "name,args", [("absent", "{}"), ("list_issues", "bad-json"), ("list_issues", "[]"), ("list_issues", "{}")]
)
def test_invalid_tool_call_is_returned_to_model_without_executing(snapshot, name, args):
    fake = FakeModel([Reply(tool_calls=(ToolCall("bad", name, args),)), Reply(text="다시 확인이 필요합니다.")])
    executed = []
    result = run_agent(
        snapshot, "조회", 1, Dependencies(fake, lambda *a: executed.append(a)), prereg=load("experiment.json")["prereg"]
    )
    assert result.outcome == "completed"
    assert result.trace["spans"][1]["error"] == "agent_invalid_tool_call"
    assert json.loads(fake.requests[1]["messages"][-1]["content"])["error"] == "agent_invalid_tool_call"
    assert not executed


def test_multiple_tool_calls_keep_assistant_and_all_tool_results(snapshot):
    fake = FakeModel(
        [
            Reply(
                tool_calls=(
                    ToolCall("a", "list_releases", '{"owner":"acme","repo":"ops-service"}'),
                    ToolCall("b", "list_issues", '{"owner":"acme","repo":"ops-service"}'),
                )
            ),
            Reply(text="끝"),
        ]
    )
    result = run_agent(
        snapshot, "조회", 2, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"]
    )
    assert result.outcome == "completed"
    assert [m["role"] for m in fake.requests[1]["messages"]] == ["system", "user", "assistant", "tool", "tool"]
    assert [s["seq"] for s in result.trace["spans"]] == [1, 2, 3, 4]


def test_environment_failure_stops_with_preregistered_classification(snapshot):
    def unavailable(*args):
        raise ToolEnvironmentError()

    fake = FakeModel([Reply(tool_calls=(ToolCall("a", "list_issues", '{"owner":"acme","repo":"ops-service"}'),))])
    result = run_agent(snapshot, "조회", 1, Dependencies(fake, unavailable), prereg=load("experiment.json")["prereg"])
    assert result.outcome == "env_error"
    assert result.trace["outcome_reason"] == "env_mcp_server_down"


def test_rate_limit_classification_comes_from_preregistration(snapshot):
    prereg = load("experiment.json")["prereg"]
    for env, expected in [(False, "agent_error"), (True, "env_error")]:
        config = copy.deepcopy(prereg)
        if env:
            config["outcome_rules"]["env_error_reasons"].append("llm_api_429")
        model = FakeModel([ModelError("llm_api_429", wait_sec=1, api_retries=1, api_429=2)])
        result = run_agent(snapshot, "조회", 1, Dependencies(model, lambda *a: ""), prereg=config)
        assert result.outcome == expected
        assert result.trace["usage"]["api_retries"] == 1
        assert result.trace["spans"][-1]["attributes"]["api_429"] == 2


@pytest.mark.parametrize("limited", [0, 1])
def test_successful_reply_records_429_and_replays(snapshot, limited):
    prereg = load("experiment.json")["prereg"]
    model = FakeModel([Reply(text='{"answer": 1}', api_retries=limited, api_429=limited)])
    trace = run_agent(snapshot, "조회", 1, Dependencies(model, lambda *a: ""), prereg=prereg).trace
    attrs = trace["spans"][-1]["attributes"]
    assert attrs.get("api_429") == (limited or None)  # 0 이면 칸 자체가 없음 (옛 기록과 같은 모양)
    replayed, diffs = replay(snapshot, "조회", 1, trace, prereg=prereg)
    assert replayed is not None and diffs == []


@pytest.mark.parametrize(
    "text,tool_calls",
    [
        ("", ()),
        ("잘린 답", ()),
        ("", (ToolCall("lookup", "list_issues", '{"owner":"acme","repo":"ops-service"}'),)),
        ("", (ToolCall("submit", "submit_answer", '{"answer":{"status":"ok"}}'),)),
    ],
)
def test_output_truncation_stops_before_answer_or_tool_execution(snapshot, text, tool_calls):
    snapshot["runtime"].update(answer_tool=True, max_output_tokens=1000)
    prereg = load("experiment.json")["prereg"]
    model = FakeModel([Reply(text=text, tool_calls=tool_calls, finish_reason="length", out_tokens=1000)])
    recorded = []

    def unexpected_tool(*args):
        pytest.fail("잘린 응답의 도구 호출을 실행했습니다.")

    deps = Dependencies(model, unexpected_tool, on_model_span=recorded.append)
    result = run_agent(snapshot, "조회", 1, deps, prereg=prereg)
    assert result.outcome == "agent_error"
    assert result.trace["outcome_reason"] == "agent_output_truncated"
    assert result.trace["final_answer"] is None
    assert result.trace["usage"]["out_tokens"] == 1000
    assert recorded == result.trace["spans"]
    assert recorded[0]["attributes"]["model.finish_reason"] == "length"
    assert len(model.requests) == 1
    _, differences = replay(snapshot, "조회", 1, result.trace, prereg=prereg)
    assert differences == []


def test_legacy_output_truncation_replays_as_recorded(snapshot):
    prereg = load("experiment.json")["prereg"]
    deps = Dependencies(FakeModel([Reply(text="", finish_reason="length", out_tokens=1000)]), lambda *args: "")
    original = run_agent(snapshot, "조회", 1, deps, prereg=prereg, stop_on_output_truncation=False).trace
    assert original["run_outcome"] == "completed"
    assert original["final_answer"] == ""
    assert "outcome_reason" not in original
    _, differences = replay(snapshot, "조회", 1, original, prereg=prereg)
    assert differences == []
    # DB 재생은 엔진 버전으로 규칙을 고름: 0.3.0 기록은 옛 규칙, 새 규칙을 강제하면 어긋남이 드러남
    assert _stops_on_truncation("0.3.0") is False and _stops_on_truncation("0.3.1") is True
    assert _stops_on_truncation(None) is None and _stops_on_truncation("abc123") is None
    _, differences = replay(snapshot, "조회", 1, original, prereg=prereg, stop_on_output_truncation=True)
    assert differences


def test_repeated_failed_call_is_rejected_after_allowed_retries(snapshot):
    prereg = load("experiment.json")["prereg"]
    same = '{"owner":"acme","repo":"ops-service"}'
    reordered = '{"repo":"ops-service","owner":"acme"}'  # 키 순서만 다른 같은 호출
    fake = FakeModel([
        *[Reply(tool_calls=(ToolCall(f"f{i}", "list_issues", args),)) for i, args in enumerate([same, reordered, same])],
        Reply(tool_calls=(ToolCall("g", "list_issues", reordered),)),  # 4번째 같은 호출 → 거절
        Reply(tool_calls=(ToolCall("c", "list_issues", '{"owner":"acme","repo":"other"}'),)),
        Reply(tool_calls=(ToolCall("d", "list_releases", same), ToolCall("e", "list_releases", same))),
        Reply(text="끝"),
    ])
    executed = []

    def tool(name, args, _timeout):
        executed.append((name, args))
        if name == "list_issues" and args["repo"] == "ops-service":
            raise ToolExecutionError("invalid_tool_request")
        return "[]"

    trace = run_agent(snapshot, "조회", 1, Dependencies(fake, tool), prereg=prereg).trace
    tools = [s for s in trace["spans"] if s["kind"] == "tool"]
    assert [s.get("error") for s in tools] == [*["tool_error"] * MAX_SAME_FAILURES, "agent_invalid_tool_call",
                                              None, None, None]
    assert json.loads(tools[3]["tool_result"])["reason"] == "repeated_failed_call"
    # 허용 횟수까지는 재시도하고, 인자가 다르거나 성공한 호출의 반복은 그대로 실행합니다.
    assert [n for n, _ in executed] == ["list_issues"] * 4 + ["list_releases"] * 2
    replayed, diffs = replay(snapshot, "조회", 1, trace, prereg=prereg)
    assert replayed is not None and diffs == []


def test_max_steps_stops_repeated_calls(snapshot):
    snapshot["runtime"]["max_steps"] = 1
    fake = FakeModel([Reply(tool_calls=(ToolCall("a", "list_issues", '{"owner":"acme","repo":"ops-service"}'),))])
    result = run_agent(
        snapshot, "조회", 1, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"]
    )
    assert result.trace["outcome_reason"] == "agent_max_steps"


def test_timeout_after_tool_return_keeps_tool_record(snapshot):
    now = [0.0]
    fake = FakeModel([Reply(tool_calls=(ToolCall("a", "list_issues", '{"owner":"acme","repo":"ops-service"}'),))])

    def tool(*args):
        now[0] += snapshot["runtime"]["timeout_sec"] + 1
        return "[]"

    result = run_agent(
        snapshot, "조회", 1, Dependencies(fake, tool, clock=lambda: now[0]), prereg=load("experiment.json")["prereg"]
    )
    assert result.outcome == "timeout"
    assert result.trace["spans"][-1]["tool_result"] == "[]"


def test_cancellation_is_not_converted_to_candidate_failure(snapshot):
    fake = FakeModel([])
    with pytest.raises(RunCancelled):
        run_agent(
            snapshot,
            "조회",
            1,
            Dependencies(fake, lambda *a: "", cancelled=lambda: True),
            prereg=load("experiment.json")["prereg"],
        )
    assert not fake.requests


def test_write_call_cannot_escape_to_read_tool_router(snapshot):
    fake = FakeModel(
        [
            Reply(tool_calls=(ToolCall("a", "create_issue", '{"owner":"acme","repo":"ops-service","title":"x"}'),)),
            Reply(text="끝"),
        ]
    )
    executed = []
    result = run_agent(
        snapshot,
        "등록",
        1,
        Dependencies(fake, lambda *a: executed.append(a)),
        prereg=load("experiment.json")["prereg"],
    )
    assert not executed
    assert result.trace["write_intents"][0]["user_confirmed"] is False


def test_step_limit_counts_model_and_each_tool_call(snapshot):
    snapshot["runtime"]["max_steps"] = 2
    model = FakeModel(
        [
            Reply(
                tool_calls=(
                    ToolCall("a", "list_issues", '{"owner":"acme","repo":"ops-service"}'),
                    ToolCall("b", "list_issues", '{"owner":"acme","repo":"ops-service"}'),
                )
            )
        ]
    )
    calls = []
    result = run_agent(
        snapshot,
        "조회",
        1,
        Dependencies(model, lambda *a: calls.append(a) or "[]"),
        prereg=load("experiment.json")["prereg"],
    )
    assert result.trace["outcome_reason"] == "agent_max_steps"
    assert len(calls) == 1
    assert [s["kind"] for s in result.trace["spans"]] == ["llm", "tool"]
