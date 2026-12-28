"""① runtime.answer_tool: 최종 답을 submit_answer 도구로 받기 (12/02, Codex 설계 검증 F1·F2·F6·B안 반영)."""

import copy
import json
from dataclasses import replace

import pytest
from conftest import load

from slotagent.common import checks, contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import merge_snapshot
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.engine.replay import _external, replay
from slotagent.engine.write_proxy import SUBMIT, WriteProxy
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_rules import read_answer_json

PREREG = load("experiment.json")["prereg"]
LIST = ToolCall("r", "list_issues", '{"owner":"acme","repo":"ops-service"}')


def snap(on=True):
    data = load("slot_and_candidates.json")
    value = merge_snapshot(load("agent_version.json"), data["slot"], data["candidates"][0])
    if on:
        value["runtime"]["answer_tool"] = True
    return value


def run(snapshot, replies):
    fake, executed = FakeModel(replies), []
    result = run_agent(snapshot, "조회", 1, Dependencies(fake, lambda *a: executed.append(a) or "[]"), prereg=PREREG)
    contracts.validate("trace", result.trace)
    return result, fake, executed


def offered(fake, i=0):
    return SUBMIT in json.dumps(fake.requests[i]["tools"], ensure_ascii=False)


def submit(args, call_id="s"):
    return ToolCall(call_id, SUBMIT, args)


def test_off_keeps_old_behaviour():
    result, fake, _ = run(snap(False), [Reply(tool_calls=(submit('{"answer":{"x":1}}'),)), Reply(text="글 답")])
    assert not offered(fake)
    assert result.trace["spans"][1]["error"] == "agent_invalid_tool_call"
    assert result.trace["final_answer"] == "글 답"


def test_valid_submit_is_final_json_without_tool_span():
    answer = '{"answer":{"issues":["145","148"],"n":2,"note":"한글"}}'
    result, fake, _ = run(snap(), [Reply(tool_calls=(LIST,)), Reply(text="제출", tool_calls=(submit(answer),))])
    assert offered(fake) and offered(fake, 1)
    assert result.outcome == "completed"
    assert [s["kind"] for s in result.trace["spans"]] == ["llm", "tool", "llm"]  # 제출은 도구 span 이 아님
    assert read_answer_json(result.trace["final_answer"]) == {"issues": ["145", "148"], "n": 2, "note": "한글"}


@pytest.mark.parametrize("args", [
    '{"answer":{"x":0,"x":1}}',      # 중복 키 — 다시 직렬화하면 x=1 로 지워짐 (F1)
    '{"answer":{"x":1e-4000}}',      # 0 으로 내려앉는 수 (F1)
    '{"answer":{"x":NaN}}',
    '{"answer":{"x":' + "1" * 1100 + '}}',
    '{"answer":[1]}', '{"answer":"글"}', '{"answer":null}', '{}', '{"answer":{},"extra":1}', "bad-json",
])
def test_invalid_submit_is_returned_to_model(args):
    result, fake, executed = run(snap(), [Reply(tool_calls=(submit(args),)), Reply(text="다시 씀")])
    assert result.trace["spans"][1]["error"] == "agent_invalid_tool_call"
    assert json.loads(fake.requests[1]["messages"][-1]["content"])["error"] == "agent_invalid_tool_call"
    assert result.trace["final_answer"] == "다시 씀" and not executed


@pytest.mark.parametrize("calls", [
    (LIST, submit('{"answer":{}}')), (submit('{"answer":{}}'), LIST),
    (submit('{"answer":{"a":1}}'), submit('{"answer":{"a":2}}', "s2")),
])
def test_mixed_reply_runs_nothing(calls):
    result, _, executed = run(snap(), [Reply(tool_calls=calls)])
    assert result.trace["outcome_reason"] == "agent_invalid_tool_call"
    assert not executed and [s["kind"] for s in result.trace["spans"]] == ["llm"]
    assert result.trace["final_answer"] is None


def test_submit_needs_no_extra_step():
    s = snap()
    s["runtime"]["max_steps"] = 1
    result, _, _ = run(s, [Reply(tool_calls=(submit('{"answer":{"a":1}}'),))])
    assert result.outcome == "completed" and result.trace["final_answer"] == '{"a": 1}'


def test_text_end_still_allowed_when_on():
    # 제출 누락 분류는 P-17 합의 전이라 만들지 않음: 글로 끝나면 예전처럼 글이 답
    result, _, _ = run(snap(), [Reply(text="글 답")])
    assert result.outcome == "completed" and result.trace["final_answer"] == "글 답"


def test_old_snapshot_may_use_the_name_but_new_one_may_not():
    tool = {"name": SUBMIT, "description": "옛 후보 도구", "parameters": {"type": "object"}, "service": "github", "origin": "mcp",
            "access": "read"}
    old, new = snap(False), snap()
    for s in (old, new):
        s["tools"].append(copy.deepcopy(tool))
    WriteProxy(old)
    assert SUBMIT in _external(old) and SUBMIT not in _external(new)
    from_snapshot(old, None)
    with pytest.raises(ValueError):
        WriteProxy(new)
    with pytest.raises(ValueError):
        from_snapshot(new, None)
    assert SUBMIT in checks.RESERVED_TOOL_NAMES


def test_grading_context_treats_submit_as_builtin_only_when_on():
    assert from_snapshot(snap(), None)["tool_access"][SUBMIT] == "builtin"
    assert SUBMIT not in from_snapshot(snap(False), None)["tool_access"]


@pytest.mark.parametrize("flag", [None, False])
def test_old_candidate_tool_named_submit_still_runs_when_off(flag):
    # Codex 12/02 I1: 꺼진 실험에서는 옛 후보의 submit_answer 가 보통 업무 도구
    s = snap(False)
    if flag is not None:
        s["runtime"]["answer_tool"] = flag
    s["tools"].append({"name": SUBMIT, "description": "옛 후보 도구", "parameters": {"type": "object"},
                       "service": "github", "origin": "mcp:slack", "access": "read"})
    result, _, executed = run(s, [Reply(tool_calls=(submit('{"x":1}'),)), Reply(text="끝")])
    assert "error" not in result.trace["spans"][1] and executed[0][0] == SUBMIT


def nested(depth):
    return '{"a":' * (depth - 1) + "{}" + "}" * (depth - 1)


@pytest.mark.parametrize("depth,ok", [(64, True), (65, False)])
def test_submit_depth_matches_strict(depth, ok):
    # Codex 12/02 I2: 포장을 빼고 strict 와 같은 깊이 64 까지
    result, _, _ = run(snap(), [Reply(tool_calls=(submit('{"answer":' + nested(depth) + "}"),)), Reply(text="다시")])
    assert (result.trace["final_answer"] != "다시") is ok
    if ok:
        read_answer_json(result.trace["final_answer"])


def test_info_evidence_points_at_submitting_llm_span():
    from slotagent.grading.eng_rules import check
    spec = {"schema_version": 1, "key": "n", "expected": 2, "match": "exact"}
    result, _, _ = run(snap(), [Reply(tool_calls=(LIST,)), Reply(tool_calls=(submit('{"answer":{"n":2}}'),))])
    passed, evidence = check("info", spec, result.trace)
    assert passed and evidence["span_seqs"] == [3]  # llm·tool·llm(제출)
    # 글로 끝난 답은 예전처럼 같은 글의 llm span, 제출과 답이 다르면 연결 안 함
    text, _, _ = run(snap(), [Reply(text='{"n": 2}')])
    assert check("info", spec, text.trace)[1]["span_seqs"] == [1]
    forged = copy.deepcopy(result.trace)
    forged["final_answer"] = '{"n":2,"m":1}'
    assert check("info", spec, forged)[1]["span_seqs"] == []


@pytest.mark.parametrize("answer", ["{}", '{"status":"unknown","note":"x"}'])
def test_valid_submit_missing_key_is_failure(answer):
    """유효 제출의 필수 키 누락은 모양과 상관없이 실패 (② 12/03 동의). 글 답은 판정 불가 그대로."""
    from slotagent.grading.eng_rules import RulePolicyRequired, check
    spec = {"schema_version": 1, "key": "n", "expected": 2, "match": "exact"}
    result, _, _ = run(snap(), [Reply(tool_calls=(submit('{"answer":' + answer + "}"),))])
    passed, evidence = check("info", spec, result.trace)
    assert passed is False and evidence["span_seqs"] == [1]
    text, _, _ = run(snap(), [Reply(text=answer)])
    with pytest.raises(RulePolicyRequired, match="answer_key_missing"):
        check("info", spec, text.trace)


@pytest.mark.parametrize("final", ['{"n":true}', '{"n":1.0}'])
def test_evidence_not_linked_when_values_differ_in_type(final):
    from slotagent.grading.eng_rules import check
    spec = {"schema_version": 1, "key": "n", "expected": 1, "match": "exact"}
    result, _, _ = run(snap(), [Reply(tool_calls=(submit('{"answer":{"n":1}}'),))])
    forged = copy.deepcopy(result.trace)
    forged["final_answer"] = final
    assert check("info", spec, forged)[1]["span_seqs"] == []


@pytest.mark.parametrize("bad", [
    {"tool_calls": None}, {"tool_calls": [None]}, {"tool_calls": [{"function": None}]},
    {"tool_calls": [{"function": {"name": SUBMIT, "arguments": None}}]},
])  # attributes 자체가 null 이면 trace 계약에서 먼저 거절
def test_evidence_skips_odd_records(bad):
    from slotagent.grading.eng_rules import check
    spec = {"schema_version": 1, "key": "n", "expected": 2, "match": "exact"}
    result, _, _ = run(snap(), [Reply(tool_calls=(submit('{"answer":{"n":2}}'),))])
    trace = copy.deepcopy(result.trace)
    trace["spans"][-1]["attributes"] = bad
    passed, evidence = check("info", spec, trace)
    assert passed and evidence["span_seqs"] == []


# ---- runtime.require_tool_call: 글만 쓰고 끝나는 길을 막음 (12/02, Codex 검토 1~4) -------------------------------
@pytest.mark.parametrize("provider", ["openai", "anthropic", "google", "deepseek"])
def test_adapter_forces_tool_call_only_when_asked(provider):
    from test_eng_llm import provider_response, setup_provider
    model, client, _, args = setup_provider(provider, [provider_response(provider)] * 2)
    args["tools"] = [{"name": "list_issues", "description": "이슈 목록", "parameters": {"type": "object"}}]
    model.chat(**args)
    model.chat(**args, require_tool=True)
    old, new = client.requests
    assert "tool_choice" not in old  # 판정기 등 기본 호출은 그대로
    assert new["tool_choice"] == ({"type": "any"} if provider == "anthropic" else "required")
    assert {k: v for k, v in new.items() if k != "tool_choice"} == old


@pytest.mark.parametrize("name,dropped", [
    ("claude-sonnet-5-5", True), ("claude-opus-5-5-20261001", True), ("claude-fable-5-2", True),
    ("claude-sonnet-5", False), ("claude-opus-5", False), ("claude-haiku-5-5", False),
])
def test_force_is_dropped_and_reported_for_models_that_reject_it(name, dropped):
    from test_eng_llm import provider_response, setup_provider
    model, client, _, args = setup_provider("anthropic", [provider_response("anthropic")] * 2)
    args |= {"model": name, "tools": [{"name": "list_issues", "description": "이슈 목록", "parameters": {"type": "object"}}]}
    assert model.chat(**args).force_unsupported is False  # 강제를 안 켰으면 남길 것도 없음
    assert model.chat(**args, require_tool=True).force_unsupported is dropped
    assert ("tool_choice" in client.requests[1]) is not dropped


def test_deepseek_force_is_sent_but_reported_as_ignored():
    from test_eng_llm import provider_response, setup_provider
    for provider, ignored in (("deepseek", True), ("google", False), ("openai", False)):
        model, client, _, args = setup_provider(provider, [provider_response(provider)] * 2)
        args["tools"] = [{"name": "list_issues", "description": "이슈 목록", "parameters": {"type": "object"}}]
        assert model.chat(**args).force_unsupported is False
        assert model.chat(**args, require_tool=True).force_unsupported is ignored
        assert client.requests[1]["tool_choice"] == "required"  # 요청은 전과 같음


def test_dropped_force_is_kept_in_trace_and_replay():
    s = snap()
    s["runtime"]["require_tool_call"] = True
    replies = [Reply(tool_calls=(submit('{"answer":{"a":1}}'),), force_unsupported=True)]
    result, _, _ = run(s, replies)
    assert result.trace["spans"][0]["attributes"]["model.force_unsupported"] is True
    again, diverged = replay(s, "조회", 1, result.trace, prereg=PREREG)
    assert not diverged and again["spans"][0]["attributes"]["model.force_unsupported"] is True
    normal, _, _ = run(s, [replace(replies[0], force_unsupported=False)])
    assert "model.force_unsupported" not in normal.trace["spans"][0]["attributes"]


def test_deepseek_thinking_survives_replay():
    call = replace(LIST, reasoning_content="생각")
    result, _, _ = run(snap(), [Reply(tool_calls=(call,)), Reply(tool_calls=(submit('{"answer":{"a":1}}'),))])
    again, diverged = replay(snap(), "조회", 1, result.trace, prereg=PREREG)
    assert not diverged and "생각" in json.dumps(again, ensure_ascii=False)


def test_adapter_refuses_force_without_tools():
    from test_eng_llm import provider_response, setup_provider
    model, _, _, args = setup_provider("openai", [provider_response("openai")])
    with pytest.raises(ValueError):
        model.chat(**{**args, "tools": []}, require_tool=True)


def test_loop_passes_force_only_when_on():
    s = snap()
    s["runtime"]["require_tool_call"] = True
    _, fake, _ = run(s, [Reply(tool_calls=(LIST,)), Reply(tool_calls=(submit('{"answer":{"a":1}}'),))])
    assert all(r.get("require_tool") is True for r in fake.requests)
    _, fake, _ = run(snap(), [Reply(tool_calls=(submit('{"answer":{"a":1}}'),))])
    assert "require_tool" not in fake.requests[0]  # 예전 요청 dict 그대로
    assert "reasoning_effort" not in fake.requests[0]


def test_loop_passes_reasoning_effort_only_when_set():
    s = snap()
    s["runtime"]["reasoning_effort"] = "low"
    contracts.validate("config_snapshot", s)
    _, fake, _ = run(s, [Reply(tool_calls=(submit('{"answer":{"a":1}}'),))])
    assert fake.requests[0]["reasoning_effort"] == "low"
    s["runtime"]["reasoning_effort"] = "max"
    with pytest.raises(contracts.ContractError):
        contracts.validate("config_snapshot", s)


@pytest.mark.parametrize("runtime", [{"require_tool_call": True}, {"require_tool_call": True, "answer_tool": False}])
def test_force_needs_answer_tool(runtime):
    s = snap(False)
    s["runtime"].update(runtime)
    with pytest.raises(contracts.ContractError):
        contracts.validate("config_snapshot", s)


def test_force_changes_config_hash():
    from slotagent.common.hashing import canonical_hash as config_hash
    s = snap()
    forced = copy.deepcopy(s)
    forced["runtime"]["require_tool_call"] = True
    assert config_hash(s) != config_hash(forced)
