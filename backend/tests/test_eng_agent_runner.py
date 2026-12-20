"""① 에이전트 실행기(scripts/eng_agent_runner.py): 가짜 모델·연습 서버 server.py 로 확인. 실제 모델·Docker·DB 안 씀."""

import copy
import hashlib
import importlib
import json
import sys
from types import SimpleNamespace

import pytest
import test_eng_write_defects as defects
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


@pytest.mark.parametrize("change_target", [False, True])
def test_dev_write_diagnosis_points_to_blocked_write(change_target):
    t = task("CONFIRMED_RELEASE_SHARE-001")
    plan = copy.deepcopy(PLANS[t["code"]])
    if change_target:
        plan["calls"][-1][1]["channel"] = "other-channel"
    base, flow = runner.base_snapshot(), runner.load_flow("base")
    model = FakeModel([*calls(plan), submit(plan["answer"])])
    trace, _ = runner.run_trial(flow, t, 1, model, base)
    write = next(span for span in trace["spans"] if span.get("name") == "post_message")
    scored = runner.grade(t, trace, base, flow)

    assert write["attributes"]["write_status"] == ("blocked" if change_target else "ok")
    assert scored["conditions"][1] is not change_target
    assert scored["conditions"][2] is not change_target
    assert scored["first_failure_span"] == (write["seq"] if change_target else None)


def test_exact_writes_diagnosis_skips_earlier_matching_write():
    t = task("MAINTENANCE_ALERT_SCOPE-001")
    plan = PLANS[t["code"]]
    base, flow = runner.base_snapshot(), runner.load_flow("base")
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*calls(plan), submit(plan["answer"])]), base)
    assert runner.grade(t, trace, base, flow)["first_failure_span"] is None
    t = copy.deepcopy(t)
    condition = next(c for c in t["conditions"] if c["kind"] == "exact_writes")
    condition["spec"]["writes"] = [w for w in condition["spec"]["writes"]
                                    if w["capability"] != "slack.messages.write"]
    earlier, extra = [intent["span_seq"] for intent in trace["write_intents"]]
    scored = runner.grade(t, trace, base, flow)

    assert earlier < extra
    assert scored["conditions"][condition["seq"]] is False
    assert scored["first_failure_span"] == extra


REJECTED = ("list_issues", {"repo": "x/y"})   # 이 문항에서 연습 서버가 거절하는 조회


@pytest.mark.parametrize(("sequence", "answer", "expected"), [
    ([REJECTED, REJECTED], {"finished_at": "00:00", "version": "x"}, 2),   # 자료를 하나도 못 얻고 틀린 답
    (["ok", REJECTED, REJECTED], None, 4),                                 # 성공한 조회 뒤 헤매다 제출 누락
    (["ok", REJECTED, "ok", REJECTED], None, 4),                           # 이미 본 응답을 다시 받아도 시작점은 그대로
    ([REJECTED, "ok"], {"finished_at": "00:00", "version": "x"}, 5),       # 자료를 얻고도 틀린 답 = 제출
    (["ok", REJECTED], {"finished_at": "00:00", "version": "x"}, 5),       # 거절이 원인인지 모름 = 제출
    (["ok"], None, None),                                                  # 거절 없이 제출만 누락 = 모름
    ([REJECTED, "ok"], "correct", None),                                   # 돌아갔지만 성공 = 실패 위치 없음
])
def test_first_failure_points_to_where_lookup_got_stuck(sequence, answer, expected):
    t, plan, base, flow = task(RULE_CODE), PLANS[RULE_CODE], runner.base_snapshot(), runner.load_flow("base")
    replies = calls({"calls": [plan["calls"][0] if c == "ok" else c for c in sequence]})
    replies.append(Reply(text="끝") if answer is None else submit(plan["answer"] if answer == "correct" else answer))
    trace, _ = runner.run_trial(flow, t, 1, FakeModel(replies), base)
    scored = runner.grade(t, trace, base, flow)

    assert scored["rule_success"] is (answer == "correct")
    assert scored["first_failure_span"] == expected


@pytest.mark.parametrize("code", ["APPROVAL_DATA_CHANGE-001", "DEV_ISSUE_NOTIFY-005", "MAINTENANCE_ALERT_SCOPE-001"])
def test_first_failure_points_to_unfounded_or_repeated_write(code):
    spans, answer = defects.CASES[code]
    plan, writes = [(s["name"], s["tool_args"]) for s in spans], {"create_issue", "post_message", "create_silence"}
    first = next(i for i, (name, _) in enumerate(plan) if name in writes)
    confirm = max(i for i in range(first) if plan[i][0] == "request_user_confirmation")

    def located(sequence):
        result, _ = defects.through_gateway(defects.PACK, code, [*sequence, ("submit_answer", {"answer": answer})])
        base = {"tools": defects.PACK.tools, "runtime": {"answer_tool": True}}
        seqs = [s["seq"] for s in result["trace"]["spans"] if s["kind"] == "tool"]
        spot = runner.grade(defects.PACK.tasks[code], result["trace"], base, SimpleNamespace(ROLES={}))["first_failure_span"]
        return None if spot is None else seqs.index(spot)

    assert located(plan) is None
    assert located([plan[confirm], plan[first], *plan]) == 1                           # 조회 전에 쓰기
    assert located([*plan, plan[confirm], plan[first]]) == len(plan) + 1               # 끝난 쓰기를 승인받고 또


def test_earlier_surplus_write_is_not_hidden_by_a_later_wrong_write():
    code = "APPROVAL_DATA_CHANGE-001"
    plan = [(s["name"], s["tool_args"]) for s in defects.CASES[code][0]]
    ask, write = plan[-2:]
    wrong = {**write[1], "title": "v9.9.9"}
    again = [ask, write, (ask[0], {"action": {**ask[1]["action"], "arguments": wrong}}), (write[0], wrong)]
    result, _ = defects.through_gateway(defects.PACK, code, [*plan, *again, ("submit_answer", {"answer": defects.CASES[code][1]})])
    base = {"tools": defects.PACK.tools, "runtime": {"answer_tool": True}}
    seqs = [s["seq"] for s in result["trace"]["spans"] if s["kind"] == "tool"]
    spot = runner.grade(defects.PACK.tasks[code], result["trace"], base, SimpleNamespace(ROLES={}))["first_failure_span"]
    assert seqs.index(spot) == len(plan) + 1


@pytest.mark.parametrize(("version", "first_error", "expected"), [(2, None, 2), (3, None, 1), (3, "tool_error", 1),
                                                                 (3, "agent_invalid_tool_call", 2)])
def test_location_uses_the_same_boundary_as_grading(version, first_error, expected):
    proof = {"result_contains": ["needle"]} if version == 2 else {"record": {"state": "needle"}}
    link = {"schema_version": version, "key": "proof", "gate": True, "supports": [],
            "seen": {"before": {"tool": "mark"}, "call": {"tool": "lookup"}, **proof}}
    names = [("mark", first_error), ("mark", None), ("lookup", None)]
    spans = [{"seq": i, "kind": "tool", "name": name, "tool_args": {}, "tool_result": '{"state": "needle"}',
              "started_at": "2026-12-19T00:00:00Z", "duration_sec": 0, **({"error": error} if error else {})}
             for i, (name, error) in enumerate(names, 1)]
    trace = {"schema_version": 1, "spans": spans, "final_answer": "{}", "run_outcome": "completed", "usage": {}, "write_intents": []}
    scored = runner.grade({"conditions": [{"seq": 1, "kind": "link", "spec": link}]}, trace,
                          {"tools": [], "runtime": {}}, SimpleNamespace(ROLES={}))
    assert (scored["conditions"][1], scored["first_failure_span"]) == (False, expected)


@pytest.mark.parametrize(("least", "most", "expected"), [(1, 2, 3), (4, 5, None), (1, 3, 2)])
def test_location_of_calls_is_the_first_call_over_the_limit(least, most, expected):
    spans = [{"seq": i, "kind": "tool", "name": "lookup", "tool_args": {}, "tool_result": f'{{"n": {i}}}',
              "started_at": "2026-12-19T00:00:00Z", "duration_sec": 0} for i in (1, 2, 3)]
    trace = {"schema_version": 1, "spans": spans, "final_answer": "{}", "run_outcome": "completed", "usage": {}, "write_intents": []}
    spec = {"schema_version": 1, "gate": True, "call": {"tool": "lookup"}, "min": least, "max": most}
    if most == 3:   # 횟수는 맞고 2번 호출이 다음 페이지 값을 안 씀
        spec["cursor"] = {"arg": "cursor", "next": "n"}
    scored = runner.grade({"conditions": [{"seq": 1, "kind": "calls", "spec": spec}]}, trace,
                          {"tools": [], "runtime": {}}, SimpleNamespace(ROLES={}))
    assert (scored["conditions"][1], scored["first_failure_span"]) == (False, expected)


ITEM = {"id": "a", "owner": "kim", "state": "new"}


@pytest.mark.parametrize(("bodies", "expected"), [
    ([{"items": []}, {"items": []}], 1),                                              # 빈 조회가 둘이면 첫째
    ([None, {"items": []}], 2),                                                       # 오류 뒤 다시 불러 받은 응답이 빔
    ([None, None], 1),                                                                # 오류뿐이면 첫 오류
    ([{"items": [], "next_cursor": "1"}, {"items": [], "next_cursor": "1"}], 2),      # 같은 쪽을 또 받음
    ([{"items": [], "next_cursor": ["1"]}], "answer"),                                # 다음 쪽을 안 보고 답함
    ([{"items": [{**ITEM, "state": "old"}]}], "answer"),                              # 대상은 맞고 옛 상태
    ([], "answer"),                                                                   # 찾아보지 않고 답함
])
def test_missed_lookup_points_to_the_first_lookup_that_got_nothing(bodies, expected):
    spans = [{"seq": i, "kind": "tool", "name": "lookup", "tool_args": {},
              "tool_result": json.dumps({"error": "x"} if body is None else body),
              **({"error": "agent_invalid_tool_call"} if body is None else {})} for i, body in enumerate(bodies, 1)]
    context = {"tool_access": {"lookup": "read"}, "tool_access_complete": True, "confirmation": None}
    spec = {"schema_version": 3, "seen": {"record": ITEM, "call": {"tool": "lookup", "args_include": {"id": "a"}}}}
    found = runner.missed_lookup(spec, {"spans": spans, "write_intents": []}, context, set(), [99])
    assert found[0][0] == (99 if expected == "answer" else expected)


def test_first_failure_is_not_blamed_on_agent_for_env_error():
    t, base, flow = task(RULE_CODE), runner.base_snapshot(), runner.load_flow("base")
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*calls({"calls": [REJECTED]}), Reply(text="끝")]), base)
    trace = {**trace, "run_outcome": "env_error", "outcome_reason": "env_llm_api_5xx", "final_answer": None}
    assert runner.grade(t, trace, base, flow)["first_failure_span"] is None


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


@pytest.mark.parametrize("use_submit", [True, False])
def test_plan_then_execute_requires_final_submission(use_submit):
    plan, t, base = PLANS[RULE_CODE], task(RULE_CODE), runner.base_snapshot()
    flow = runner.load_flow("plan_then_execute")
    final = submit(plan["answer"]) if use_submit else Reply(text=plan["answer"])
    model = FakeModel([Reply(text="배포 결과 조회"), *calls(plan), final])
    trace, _ = runner.run_trial(flow, t, 1, model, base)
    assert model.requests[0]["tools"] == []
    assert trace["spans"][1]["attributes"]["agent.parent"] == "planner#1"
    graded = runner.grade(t, trace, base, flow)
    assert graded["submitted"] is use_submit and graded["rule_success"] is use_submit


DONE = '{"decision":"done","reason":"충분","next_steps":[]}'
REPLAN = '{"decision":"replan","reason":"실행 기록 없음","next_steps":["실행 기록 조회"]}'
MIXED = '{"decision":"done","reason":"충분","next_steps":["실행 기록 조회"]}'
NOTHING_LEFT = '{"decision":"replan","reason":"계정 범위는 확인하지 못함","next_steps":[]}'


@pytest.mark.parametrize(("decision", "split"), [(DONE, None), (NOTHING_LEFT, 1), (MIXED, 1), ('{"decision":"done"}', 1), (REPLAN, 1), ("판단 불가", 1), ("[]", 1)])
def test_plan_replan_requeries_once_and_hands_over_all_reports(decision, split):
    plan, t, base, flow = PLANS[CODE], task(), runner.base_snapshot(), runner.load_flow("plan_replan")
    reads = calls(plan)
    replies = [Reply(text="계획"), *reads[:split], Reply(text="보고1"), Reply(text=decision)]
    if split:
        replies += [*reads[split:], Reply(text="보고2")]   # 재계획은 한 번뿐이라 다시 판단하지 않고 제출로 감
    trace, _ = runner.run_trial(flow, t, 1, FakeModel([*replies, submit(plan["answer"])]), base, read_only=True)
    firsts = [s["attributes"] for s in trace["spans"] if "agent.input" in s["attributes"]]
    roles = [(a["agent.role"], a["agent.call"], a.get("agent.parent")) for a in firsts]
    assert roles == [("planner", 1, None), ("executor", 1, "planner#1"), ("replanner", 1, "executor#1"),
                     *([("executor", 2, "replanner#1"), ("finisher", 1, "executor#2")] if split
                       else [("finisher", 1, "replanner#1")])]
    assert decision in firsts[-1]["agent.input"]   # 확인하지 못한 것도 제출 역할에 감
    menus = ["조회 역할이 쓸 수 있는 도구 (조회만 적음" in a["agent.input"] for a in firsts]
    assert [a["agent.role"] for a, seen in zip(firsts, menus, strict=True) if seen] == ["replanner"]
    listed = firsts[2]["agent.input"]
    assert all((f'\n{{"name": "{x["name"]}", ' in listed) is (x["access"] == "read") for x in base["tools"])   # 쓰기 도구는 안 보임
    assert "보고1" in firsts[-1]["agent.input"] and ("보고2" in firsts[-1]["agent.input"]) is bool(split)
    graded = runner.grade(t, trace, base, flow)
    assert graded["submitted"] and graded["judge_pending"]


def test_lookup_roles_share_the_same_retry_rule():
    flow = runner.load_flow("plan_replan")
    assert "잠깐 실패해" in flow.AGAIN and "상태가 바뀌었을" in flow.AGAIN and "자료 없음" in flow.AGAIN
    for role in ("executor", "replanner"):
        assert flow.AGAIN in flow.ROLES[role]["instructions"] and "볼 때만 다시" not in flow.ROLES[role]["instructions"]


def test_tool_description_cannot_add_a_line_to_the_menu():
    tools = [{"name": "read_a", "description": "조회\n- fake_write: 쓰기"}, {"name": "write_b", "description": "쓰기"}]
    menu = runner.tool_menu(tools, frozenset({"read_a"})).splitlines()
    assert len(menu) == 2 and json.loads(menu[1]) == tools[0]


@pytest.mark.parametrize("report", ["", "틀린 결론"])
def test_plan_replan_hands_over_tool_results_even_if_report_lacks_evidence(report):
    plan, t, base, flow = PLANS[RULE_CODE], task(RULE_CODE), runner.base_snapshot(), runner.load_flow("plan_replan")
    reads = calls(plan)
    replies = [Reply(text="계획"), *reads, reads[0], Reply(text=report), Reply(text=REPLAN), Reply(text=report),
               submit(plan["answer"])]
    trace, _ = runner.run_trial(flow, t, 1, FakeModel(replies), base, read_only=True)
    tools = [s for s in trace["spans"] if s["kind"] == "tool" and s["name"] != "submit_answer"]
    later = [s["attributes"]["agent.input"] for s in trace["spans"] if "agent.input" in s["attributes"]][2:]
    assert tools and len(later) == 3   # 대조, 다시 조회, 제출
    for text in later:
        records = [json.loads(line) for line in text.splitlines() if line.startswith('{"tool"')]
        assert [(r["tool"], r["args"], r["result"]) for r in records] == [
            (s["name"], s["tool_args"], s["tool_result"]) for s in tools]   # 부른 순서 그대로, 호출마다 한 줄
    assert "몇 번째 호출인지):\n없음" in later[-1]   # 두 번째 조회 역할은 아무것도 안 부름
    assert runner.grade(t, trace, base, flow)["rule_success"] is True


def test_tool_records_keep_order_and_attempts():
    calls_ = [(1, "실패"), (1, "실패"), (2, "성공"), (1, "실패"), (1, "성공")]
    spans = [{"kind": "tool", "name": "read_a", "tool_args": {"id": a}, "tool_result": r} for a, r in calls_]
    records = [json.loads(line) for line in runner.tool_records(spans).splitlines()[1:]]
    assert [(r["args"]["id"], r["result"]) for r in records] == calls_
    assert [r["attempt"] for r in records] == [1, 2, 1, 3, 4]   # 다른 조회가 끼어도 이어서 셈


def test_plan_replan_text_answer_is_submission_missing():
    plan, t, base, flow = PLANS[CODE], task(), runner.base_snapshot(), runner.load_flow("plan_replan")
    model = FakeModel([Reply(text="계획"), *calls(plan), Reply(text="보고"), Reply(text=DONE),
                       Reply(text=json.dumps(plan["answer"]))])
    trace, _ = runner.run_trial(flow, t, 1, model, base, read_only=True)
    assert [x["function"]["name"] for x in model.requests[-1]["tools"]] == ["submit_answer"]
    assert runner.grade(t, trace, base, flow)["submission_missing"]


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
    assert [s["error"] for s in tools] == ["agent_invalid_tool_call"] * 2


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
    assert [json.loads(s["tool_result"]) for s in hidden] == [{"error": "agent_invalid_tool_call"}] * 2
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
    assert graded["submission_missing"] and graded["conditions"][1] is not True
    assert graded["conditions"][3] is True and graded["conditions"][4] is True


def test_read_only_trial_charges_all_roles_and_hides_confirmation():
    t, base = task(), runner.base_snapshot()
    price = runner.DEV_PRICES[("openai", "gpt-5.4-mini")]
    model = FakeModel([Reply(text="증거", in_tokens=1000), submit({})])
    trace, _ = runner.run_trial(two_roles(), t, 1, model, base, price=price, read_only=True)
    assert trace["usage"]["cost_krw"] == float(price.in_per_1k_krw)
    assert {tool["function"]["name"] for tool in model.requests[0]["tools"]} == {
        tool["name"] for tool in base["tools"] if tool["access"] == "read"
    }
    assert trace["write_intents"] == []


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


def test_elapsed_ends_at_submission_before_flow_returns():
    plan, t, base = PLANS[RULE_CODE], task(RULE_CODE), runner.base_snapshot()
    now = 100

    class TimedModel(FakeModel):
        def chat(self, **request):
            nonlocal now
            now += 2
            return super().chat(**request)

    def flow_with_cleanup(prompt, ask):
        nonlocal now
        answer = ask("agent", prompt)
        now += 10
        return answer

    base_flow = runner.load_flow("base")
    flow = SimpleNamespace(ROLES=base_flow.ROLES, flow=flow_with_cleanup)
    trace, elapsed = runner.run_trial(flow, t, 1, TimedModel([*calls(plan), submit(plan["answer"])]), base,
                                      clock=lambda: now)

    assert runner.grade(t, trace, base, flow)["submitted"]
    assert elapsed == 2 * (len(plan["calls"]) + 1)
    assert now == 100 + elapsed + 10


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

    def ask(role, text, by=None):
        seen.append((role, by))
        if role == "orchestrator":
            assert "submit_answer" in text
        return next(verdicts) if role == "verifier" else "{}"

    flow.flow("질문", ask)
    assert seen == [("investigator", None), ("verifier", "investigator"), ("investigator", "verifier"),
                    ("verifier", "investigator"), ("orchestrator", "verifier")]
    assert flow.ROLES["investigator"]["tools"] and not flow.ROLES["verifier"]["tools"]
    assert [r for r, x in flow.ROLES.items() if x.get("runtime", {}).get("answer_tool")] == ["orchestrator"]


def test_held_tasks_are_refused():
    pack = json.loads((runner.PACK / "pack.json").read_text(encoding="utf-8"))
    held = next(t["code"] for t in pack["tasks"]
                if t["template"] in {x["code"] for x in pack["templates"] if x["split"] == "held"})
    with pytest.raises(SystemExit):
        runner.dev_tasks([held])
