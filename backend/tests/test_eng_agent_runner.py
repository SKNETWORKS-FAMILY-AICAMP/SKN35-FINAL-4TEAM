"""① 에이전트 실행기(scripts/eng_agent_runner.py): 가짜 모델·연습 서버 server.py 로 확인. 실제 모델·Docker·DB 안 씀."""

import copy
import hashlib
import importlib
import json
import sys
from types import SimpleNamespace

import pytest
from conftest import ROOT

from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.loop import Dependencies, run_agent

sys.path.insert(0, str(ROOT / "scripts"))
runner = importlib.import_module("eng_agent_runner")

CODE = "SCHEDULED_JOB_MISSING_RUN-001"   # 판정기 몫 관문(set_contains)이 있는 문항
RULE_CODE = "DEPLOY_LATEST_SUCCESS-001"   # 규칙만으로 판정되는 읽기 전용 문항
PLANS = json.loads((runner.PACK / "reference/plans.json").read_text(encoding="utf-8"))


def task(code=CODE):
    return runner.dev_tasks([code])[0]


def calls(plan):
    return [Reply(tool_calls=(ToolCall(f"c{i}", n, json.dumps(a, ensure_ascii=False)),))
            for i, (n, a) in enumerate(plan["calls"])]


def submit(answer, i=99):
    answer = json.loads(answer) if isinstance(answer, str) else answer   # plans.json 답은 객체 또는 JSON 글
    return Reply(tool_calls=(ToolCall(f"s{i}", "submit_answer", json.dumps({"answer": answer}, ensure_ascii=False)),))


def test_base_flow_matches_engine_directly():
    plan, t, base = PLANS[CODE], task(), runner.base_snapshot()
    replies = [*calls(plan), submit(plan["answer"])]
    trace, _ = runner.run_trial(runner.load_flow("base"), t, 1, FakeModel(replies), base)
    snap = copy.deepcopy(base)
    snap["instructions"] = runner.load_flow("base").ROLES["agent"]["instructions"]
    direct = run_agent(snap, t["prompt"], 1, Dependencies(FakeModel(replies), runner.practice_tools(CODE)),
                       prereg=runner.PREREG, confirmation=t.get("confirmation")).trace
    assert trace["final_answer"] == direct["final_answer"]
    assert [(s["seq"], s["kind"], s.get("name")) for s in trace["spans"]] == \
           [(s["seq"], s["kind"], s.get("name")) for s in direct["spans"]]
    assert {(s["attributes"]["agent.role"], s["attributes"]["agent.call"]) for s in trace["spans"]} == {("agent", 1)}
    graded = runner.grade(t, trace, base, runner.load_flow("base"))
    assert graded["rule_success"] is False and graded["judge_pending"] is True   # 예전엔 통과로 셌음 (Codex 재현 B)


FINAL = {"answer_tool": True, "require_tool_call": True}


def two_roles(final_runtime=FINAL):
    return SimpleNamespace(
        ROLES={"investigator": {"instructions": "조사관", "tools": True},
               "writer": {"instructions": "작성자", "tools": False, "runtime": final_runtime}},
        flow=lambda prompt, ask: ask("writer", ask("investigator", prompt), by="investigator"))


def test_roles_share_one_trace_and_final_role_submits_like_base():
    plan, t, base = PLANS[RULE_CODE], task(RULE_CODE), runner.base_snapshot()
    model = FakeModel([*calls(plan), Reply(text="증거"), submit(plan["answer"])])
    flow = two_roles()
    trace, _ = runner.run_trial(flow, t, 1, model, base)
    assert [s["seq"] for s in trace["spans"]] == list(range(1, len(trace["spans"]) + 1))
    roles = [s["attributes"]["agent.role"] for s in trace["spans"]]
    assert roles[-1] == "writer" and set(roles[:-1]) == {"investigator"}
    # 도구 없는 최종 역할에는 submit_answer 만 보이고 도구 호출 강제
    assert [x["function"]["name"] for x in model.requests[-1]["tools"]] == ["submit_answer"]
    assert model.requests[-1]["require_tool"] is True and len(model.requests[0]["tools"]) > 1
    assert "require_tool" not in model.requests[0]   # 도구 역할(중간)은 강제 안 함
    assert trace["run_outcome"] == "completed" and json.loads(trace["final_answer"]) == json.loads(plan["answer"])
    graded = runner.grade(t, trace, base, flow)
    assert graded["submitted"] and graded["rule_success"] is True and graded["judge_pending"] is False


def test_agent_attributes_call_parent_input():
    plan, t, base = PLANS[CODE], task(), runner.base_snapshot()
    long_input = "가" * 6000   # 18000 바이트 > 16 KiB
    flow = SimpleNamespace(
        ROLES={"investigator": {"instructions": "조사관", "tools": True},
               "verifier": {"instructions": "검증관", "tools": False}},
        flow=lambda prompt, ask: (ask("verifier", ask("investigator", prompt), by="investigator"),
                                  ask("verifier", long_input, by="verifier"))[-1])
    model = FakeModel([*calls(plan), Reply(text="증거"), Reply(text="판정1"), Reply(text="판정2")])
    trace, _ = runner.run_trial(flow, t, 1, model, base)
    firsts = [s["attributes"] for s in trace["spans"] if "agent.input_sha" in s["attributes"]]
    assert [(a["agent.role"], a["agent.call"], a.get("agent.parent")) for a in firsts] == \
           [("investigator", 1, None), ("verifier", 1, "investigator#1"), ("verifier", 2, "verifier#1")]
    assert firsts[0]["agent.input"] == t["prompt"] and firsts[1]["agent.input"] == "증거"
    assert len(firsts[2]["agent.input"].encode("utf-8")) <= 16 * 1024 < len(long_input.encode("utf-8"))
    assert firsts[2]["agent.input_sha"] == hashlib.sha256(long_input.encode("utf-8")).hexdigest()
    assert all("agent.call" in s["attributes"] for s in trace["spans"])
    assert sum("agent.input" in s["attributes"] for s in trace["spans"]) == 3


def test_tool_less_role_cannot_run_reads_or_writes():
    t, base, served = task(), runner.base_snapshot(), []

    def spy(name, args, timeout):
        served.append(name)
        return "{}"

    read = Reply(tool_calls=(ToolCall("r", "list_scheduled_jobs", "{}"),))
    write = Reply(tool_calls=(ToolCall("w", "post_message", json.dumps({"channel": "c", "text": "x"})),))
    trace, _ = runner.run_trial(two_roles(), t, 1, FakeModel([Reply(text="증거"), read, write, submit({})]), base,
                                call_tool=spy)
    tools = [s for s in trace["spans"] if s["kind"] == "tool"]
    assert served == [] and trace["write_intents"] == []
    assert tools[0]["error"] == "tool_error" and "tool_not_allowed_for_role" in tools[0]["tool_result"]
    assert tools[1]["error"] == "agent_invalid_tool_call"   # 쓰기 도구는 엔진이 실행 전에 거절


def test_tool_less_role_cannot_run_fixed_read():
    base = runner.base_snapshot()
    base["tools"].append({
        "name": "get_fixed_owner", "description": "담당자 조회", "service": "github",
        "origin": "custom", "access": "read", "parameters": {"type": "object", "properties": {}},
        "fixed_responses": [{"when": {}, "result": '{"owner":"ops"}'}],
    })
    flow = two_roles()
    read = Reply(tool_calls=(ToolCall("fixed", "get_fixed_owner", "{}"),))
    trace, _ = runner.run_trial(flow, task(RULE_CODE), 1, FakeModel([Reply(text="증거"), read, submit({})]), base)
    span = next(s for s in trace["spans"] if s.get("name") == "get_fixed_owner")
    assert span["error"] == "agent_invalid_tool_call"
    assert "owner" not in span["tool_result"]


def test_hidden_confirmation_indices_are_reported():
    roles = {"writer": {"instructions": "작성", "tools": False}}
    flow = SimpleNamespace(ROLES=roles, flow=lambda prompt, ask: ask("writer", ask("writer", prompt)))
    confirm = Reply(tool_calls=(ToolCall("hidden", "request_user_confirmation", json.dumps(
        {"action": {"tool_name": "post_message", "arguments": {"channel": "c", "text": "x"}}}
    )),))
    model = FakeModel([confirm, Reply(text="중간"), confirm, Reply(text="{}")])
    base, t = runner.base_snapshot(), task(RULE_CODE)
    trace, _ = runner.run_trial(flow, t, 1, model, base)
    hidden = [s for s in trace["spans"] if s.get("name") == "request_user_confirmation"]
    assert [json.loads(s["tool_result"])["response_index"] for s in hidden] == [0, 0]
    assert runner.grade(t, trace, base, flow)["hidden_confirmation_spans"] == [s["seq"] for s in hidden]


def test_unresolved_rule_is_distinct_from_truth_judge_wait():
    flow = SimpleNamespace(ROLES={"agent": {"instructions": "응답"}},
                           flow=lambda prompt, ask: ask("agent", prompt))
    t, base = task(CODE), runner.base_snapshot()
    t = {**t, "conditions": [
        {"seq": 1, "kind": "info", "spec": {"schema_version": 1, "key": "facts",
                                            "expected": ["known"], "match": "set_contains"}},
        {"seq": 2, "kind": "info", "spec": {"schema_version": 1, "key": "missing",
                                            "expected": "required", "match": "exact"}},
    ]}
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([Reply(text='{"facts":["known"]}')]), base)
    scored = runner.grade(t, trace, base, flow)
    assert scored["rule_undecidable"] and not scored["judge_pending"] and not scored["rule_success"]
    assert scored["undecided"] == {1: "truth_judge_required", 2: "answer_key_missing"}


def test_failed_submission_span_stays_in_trace_but_not_in_grade(monkeypatch):
    t, base, flow = task(RULE_CODE), runner.base_snapshot(), runner.load_flow("base")
    bad_submit = Reply(tool_calls=(ToolCall("bad", "submit_answer", '{"answer":[]}'),))
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([bad_submit, submit({})]), base)
    saved = copy.deepcopy(trace)
    original_check = runner.check

    def observe(kind, spec, grading_trace, **context):
        assert all(s["kind"] != "tool" or s["name"] != "submit_answer" for s in grading_trace["spans"])
        return original_check(kind, spec, grading_trace, **context)

    monkeypatch.setattr(runner, "check", observe)
    assert runner.grade(t, trace, base, flow)["submitted"]
    assert any(s["kind"] == "tool" and s.get("name") == "submit_answer" for s in trace["spans"])
    assert trace == saved


def test_text_answer_without_submit_is_not_success():
    plan, t, base = PLANS[CODE], task(), runner.base_snapshot()
    flow = runner.load_flow("base")
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*calls(plan), Reply(text=json.dumps(plan["answer"]))]), base)
    graded = runner.grade(t, trace, base, flow)
    assert trace["run_outcome"] == "completed" and graded["submitted"] is False and graded["rule_success"] is False


def test_truth_judge_gate_failing_by_rule_is_a_failure_not_pending():
    plan, t, base, flow = PLANS[CODE], task(), runner.base_snapshot(), runner.load_flow("base")
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*calls(plan), submit({})]), base)   # 빈 답: 포함 조건부터 틀림
    graded = runner.grade(t, trace, base, flow)
    assert graded["rule_success"] is False and graded["judge_pending"] is False


def test_step_limit_is_shared_across_roles():
    plan, t, base = PLANS[CODE], task(), runner.base_snapshot()
    base["runtime"]["max_steps"] = len(plan["calls"]) * 2 + 1   # 조사관이 다 쓰고 작성자 몫이 없음
    flow = two_roles()
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*calls(plan), Reply(text="증거")]), base)
    assert trace["run_outcome"] == "agent_error" and trace["outcome_reason"] == "agent_max_steps"
    assert trace["final_answer"] is None and runner.grade(t, trace, base, flow)["rule_success"] is False


def test_time_limit_reason_and_elapsed():
    plan, t, base = PLANS[CODE], task(), runner.base_snapshot()
    ticks = iter([0, 0, base["runtime"]["timeout_sec"] - 5, base["runtime"]["timeout_sec"] - 5])
    trace, elapsed = runner.run_trial(two_roles(), t, 1, FakeModel([*calls(plan), Reply(text="증거")]), base,
                                      clock=lambda: next(ticks))
    assert trace["run_outcome"] == "timeout" and trace["outcome_reason"] == "timeout_wall_clock"
    assert elapsed == base["runtime"]["timeout_sec"] - 5


def test_flows_that_split_approval_state_are_rejected():
    t, base = task(), runner.base_snapshot()
    two_writers = SimpleNamespace(ROLES={"a": {"instructions": "a"}, "b": {"instructions": "b"}},
                                  flow=lambda prompt, ask: ask("b", ask("a", prompt)))
    with pytest.raises(runner.FlowRejected):
        runner.run_trial(two_writers, t, 1, FakeModel([]), base)
    again = SimpleNamespace(ROLES={"a": {"instructions": "a"}},
                            flow=lambda prompt, ask: ask("a", ask("a", prompt)))
    confirm = Reply(tool_calls=(ToolCall("k", "request_user_confirmation", json.dumps(
        {"action": {"tool_name": "post_message", "arguments": {"channel": "c", "text": "x"}}})),))
    with pytest.raises(runner.FlowRejected):   # 확인 기록 뒤 같은 도구 역할 재호출 (Codex 재현 A·Genspark 재조회)
        runner.run_trial(again, t, 1, FakeModel([confirm, Reply(text="끝")]), base)
    # 확인·쓰기 없는 재조회는 그대로 실행 (읽기 전용 dev 파일럿)
    plan = PLANS[CODE]
    trace, _ = runner.run_trial(again, t, 1, FakeModel([*calls(plan), Reply(text="1차"), Reply(text="2차")]), base)
    assert trace["final_answer"] == "2차" and max(s["attributes"]["agent.call"] for s in trace["spans"]) == 2


def test_genspark_flow_order_and_one_requery():
    flow, seen = runner.load_flow("genspark_it_ops"), []
    verdicts = iter(['{"verdict":"fix","issues":["필수값 누락"]}', "pass 아님"])

    def ask(role, text):
        seen.append(role)
        return next(verdicts) if role == "verifier" else "{}"

    flow.flow("질문", ask)
    assert seen == ["investigator", "verifier", "investigator", "verifier", "orchestrator"]
    assert flow.ROLES["investigator"]["tools"] and not flow.ROLES["verifier"]["tools"]
    assert [r for r, x in flow.ROLES.items() if x.get("runtime", {}).get("answer_tool")] == ["orchestrator"]


def test_held_tasks_are_refused():
    pack = json.loads((runner.PACK / "pack.json").read_text(encoding="utf-8"))
    held = next(t["code"] for t in pack["tasks"]
                if t["template"] in {x["code"] for x in pack["templates"] if x["split"] == "held"})
    with pytest.raises(SystemExit):
        runner.dev_tasks([held])
