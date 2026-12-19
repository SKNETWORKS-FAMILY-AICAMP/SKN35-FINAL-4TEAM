"""① 외부 에이전트 채점 보류(X3): 관문 밖을 못 본 시행, 고객 주소 서버, 확인한 넘기기 도구. 기준은 ② 12/19 회신. 모델·Docker 안 씀."""

import json

import httpx2
import pytest
from test_eng_gateway import CODE, OLD_PACK, ReadOnlyPack, client, connect, plan
from test_eng_model_relay import ask, chat, run

from slotagent.engine.eng_gateway import GatewayAttempt, TrialKey, _grade, check_handoff
from slotagent.engine.eng_model_relay import outside_tools

TOOLS = [
    {"name": name, "origin": "mcp:x", "access": access, "description": "d", "parameters": {"type": "object"}, "capabilities": [cap]}
    for name, access, cap in (("read_a", "read", "a.read"), ("read_b", "read", "b.read"), ("write_a", "write", "a.write"))]
LOOKUP = {"kind": "link", "spec": {"schema_version": 3, "gate": True, "key": "seen", "supports": [], "seen": {
    "record": {"id": 1}, "tool_access": "read", "call": {"capability": "a.read"}}}}
RECEIPT = {"kind": "link", "spec": {"schema_version": 3, "gate": True, "key": "created_receipt", "supports": [], "seen": {
    "record": {"number": "9"}, "tool_access": "write", "call": {"capability": "a.write"}}}}
INFO = {"kind": "info", "spec": {"schema_version": 1, "key": "v", "match": "exact", "expected": "1"}}
BANNED = {"kind": "forbidden", "spec": {"schema_version": 1, "call": {"tool": "read_b"}}}
USES = {"kind": "uses", "spec": {"schema_version": 1, "gate": True, "call": {"tool": "read_a"}}}


def reason(conditions, calls=(), answer='{"v": "1"}', **how):
    spans = [{"seq": n, "kind": "tool", "name": name, "tool_args": {}, "tool_result": result,
              "started_at": "2026-12-19T00:00:00+00:00", "duration_sec": 0.0} for n, (name, result) in enumerate(calls, 1)]
    trace = {"schema_version": 1, "spans": spans, "write_intents": [], "final_answer": answer, "run_outcome": "completed", "usage": {}}
    task = {"conditions": [{"seq": n, **c} for n, c in enumerate(conditions, 1)]}
    graded = _grade(task, trace, TOOLS, True, **how)
    assert graded["rule_success"] is (graded["failure_reason"] is None)
    return graded["failure_reason"], graded["undecided"]


SEEN, OTHER = ("read_a", '{"id": 1}'), ("read_b", '{"id": 2}')


@pytest.mark.parametrize(("conditions", "calls", "answer", "sealed", "loose"), [
    ([INFO, LOOKUP], [SEEN], '{"v": "1"}', None, None),
    ([INFO, LOOKUP], [], '{"v": "1"}', "rule_failed", "rule_undecidable"),   # link 만 떨어짐
    ([INFO, LOOKUP], [OTHER], '{"v": "1"}', "rule_failed", "rule_undecidable"),
    ([INFO, USES], [], '{"v": "1"}', "rule_failed", "rule_undecidable"),
    ([INFO, LOOKUP], [], '{"v": "2"}', "rule_failed", "rule_failed"),        # 답도 틀리면 그대로 실패
    ([INFO, LOOKUP, BANNED], [OTHER], '{"v": "1"}', "rule_failed", "rule_failed"),
    ([INFO, RECEIPT], [SEEN], '{"v": "1"}', "rule_failed", "rule_failed"),   # 쓰기 결과는 관문에만 있음
])
def test_missing_lookup_is_held_only_when_outside_is_unseen(conditions, calls, answer, sealed, loose):
    assert reason(conditions, calls, answer)[0] == sealed
    assert reason(conditions, calls, answer, observed=False)[0] == loose


def page(cursor):
    return "read_a", json.dumps({"next": cursor})


@pytest.mark.parametrize(("call", "cursor", "calls", "loose"), [
    ("read_a", False, [SEEN], "rule_undecidable"),                             # 최소 2회에 모자람
    ("read_a", False, [SEEN] * 4, "rule_failed"),                              # 최대 3회를 넘음
    ("read_a", True, [page("p2"), page("p3")], "rule_undecidable"),            # 횟수는 맞고 페이지가 끊김
    ("read_a", True, [page("p2")] * 4, "rule_failed"),                         # 끊겼어도 횟수가 넘치면 실패
    ("write_a", False, [("write_a", "{}")], "rule_failed"),                    # 쓰기는 관문에만 있음
])
def test_call_count_is_held_only_when_outside_calls_could_explain_it(call, cursor, calls, loose):
    spec = {"schema_version": 1, "gate": True, "call": {"tool": call}, "min": 2, "max": 3,
            **({"cursor": {"arg": "cursor", "next": "next"}} if cursor else {})}
    assert reason([{"kind": "calls", "spec": spec}], calls)[0] == "rule_failed"
    assert reason([{"kind": "calls", "spec": spec}], calls, observed=False)[0] == loose
    assert reason([{"kind": "calls", "spec": spec}], calls, held=True, observed=False)[0] == "data_not_frozen"


@pytest.mark.parametrize(("conditions", "calls", "seen_all", "unseen"), [
    ([INFO, LOOKUP], [SEEN], "data_not_frozen", "data_not_frozen"),
    ([INFO, LOOKUP], [], "rule_failed", "data_not_frozen"),          # 조회를 아예 안 부름
    ([LOOKUP], [], "rule_failed", "rule_undecidable"),
    ([LOOKUP], [OTHER], "data_not_frozen", "data_not_frozen"),       # 같은 자료를 다른 도구로 봤을 수 있음
    ([LOOKUP], [("read_a", '{"id": 7}')], "data_not_frozen", "data_not_frozen"),   # 자료가 바뀜
    ([INFO, LOOKUP, BANNED], [SEEN, OTHER], "rule_failed", "rule_failed"),         # 금지 행동은 자료와 상관없음
    ([INFO, RECEIPT], [SEEN], "rule_failed", "rule_failed"),
])
def test_customer_url_server_confirms_only_what_changed_data_cannot_explain(conditions, calls, seen_all, unseen):
    assert reason(conditions, calls, held=True, observed=True)[0] == seen_all
    assert reason(conditions, calls, held=True, observed=False)[0] == unseen


def test_rejected_lookup_is_not_a_lookup():
    span = {"seq": 1, "kind": "tool", "name": "read_a", "tool_args": {}, "tool_result": "{}", "error": "agent_invalid_tool_call",
            "started_at": "2026-12-19T00:00:00+00:00", "duration_sec": 0.0}
    trace = {"schema_version": 1, "spans": [span], "write_intents": [], "final_answer": "{}", "run_outcome": "completed", "usage": {}}
    for error, expected in (("agent_invalid_tool_call", "rule_failed"), ("tool_error", "data_not_frozen")):
        span["error"] = error
        assert _grade({"conditions": [{"seq": 1, **LOOKUP}]}, trace, TOOLS, True, held=True)["failure_reason"] == expected


@pytest.mark.parametrize(("calls", "loose"), [
    ([SEEN], "rule_failed"),                                  # 조회했지만 그 뒤의 쓰기를 안 함: 밖에서 본 것과 상관없음
    ([], "rule_failed"),
    ([OTHER, ("write_a", "{}")], "rule_undecidable"),         # 썼고, 자료는 밖에서 봤을 수 있음
])
def test_missing_write_after_lookup_is_confirmed_failure(calls, loose):
    seen = {**LOOKUP["spec"]["seen"], "before": {"capability": "a.write"}}
    lookup = {**LOOKUP, "spec": {**LOOKUP["spec"], "seen": seen}}
    assert reason([lookup], calls)[0] == "rule_failed"
    assert reason([lookup], calls, observed=False)[0] == loose
    # 앞서야 할 호출이 조회면 그것도 밖에서 했을 수 있음
    seen["before"] = {"capability": "b.read"}
    assert reason([lookup], [SEEN], observed=False)[0] == "rule_undecidable"


@pytest.mark.parametrize(("call", "expected"), [
    ({"status": 200, "complete": True}, "none"),
    ({"status": 200, "complete": False}, "unknown"),                             # 중간에 끊겨 뒤의 도구 호출을 못 봤을 수 있음
    ({"status": 200, "complete": True, "error": "unreadable_response"}, "unknown"),
    ({"status": 200}, "unknown"),                                                # 아직 받는 중
])
def test_partly_seen_model_response_is_unknown(pack, call, expected):
    trial = GatewayAttempt(pack, TrialKey("c", CODE, 1), 10)
    trial.model_calls = [{"offered_tools": [], "tool_calls": [], **call}, {"offered_tools": [], "status": 429, "complete": True}]
    assert trial._outside(object(), sealed=True)[1] == expected


@pytest.fixture(scope="module")
def pack():
    return ReadOnlyPack(OLD_PACK)


HANDOFF = {"agent_version": "docker-agent 1.0", "confirmed_by": "reviewer", "tools": [
    {"name": "transfer_task", "description": "다른 역할에 일을 넘김", "parameters": {"type": "object"}}]}


def solving(called, **how):
    answer = json.loads(plan(CODE)["answer"])

    async def use(http, gateway, trial):
        await ask(http, gateway)
        async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
            for name, args in plan(CODE)["calls"]:
                await mcp.call_tool(name, args)
            await mcp.call_tool("submit_answer", {"answer": answer})

    return lambda pack: run(pack, [chat(calls=[(name, "{}") for name in called])], use, **how)[0]


def test_confirmed_handoff_tool_is_recorded_and_not_a_failure(pack):
    bare = solving(["transfer_task"])(pack)
    assert bare["failure_reason"] == "outside_tool_used" and "handoff_tools" not in bare
    sealed = solving(["transfer_task"], handoff=HANDOFF, sealed=True)(pack)
    assert sealed["rule_success"] and sealed["outside_gateway_tools"] == "none"
    assert sealed["handoff_tools"] == {**HANDOFF, "called": ["transfer_task"]}
    # 컨테이너가 아니면 넘겨받은 에이전트가 중계를 지났는지 모름
    assert solving(["transfer_task"], handoff=HANDOFF)(pack)["outside_gateway_tools"] == "unknown"
    # 다른 밖 도구는 여전히 실패, 뒷부분만 같은 이름도 인정 안 함
    for name in ("bash", "my_transfer_task"):
        mixed = solving(["transfer_task", name], handoff=HANDOFF, sealed=True)(pack)
        assert mixed["failure_reason"] == "outside_tool_used" and mixed["outside_tools"]["called"] == [name]


def test_trial_without_relayed_model_calls_is_unknown(pack):
    async def use(http, gateway, trial):
        pass

    assert run(pack, [], use)[0]["outside_gateway_tools"] == "unknown"


@pytest.mark.parametrize("change", [
    {"confirmed_by": " "}, {"agent_version": ""}, {"tools": []}, {"tools": [{"name": "transfer_task"}]}, {"extra": 1},
    {"tools": HANDOFF["tools"] * 2}, {"tools": [{**HANDOFF["tools"][0], "name": "read_a"}]},
    {"tools": [{**HANDOFF["tools"][0], "name": "ops_submit_answer"}]}])
def test_unconfirmed_or_clashing_handoff_record_is_refused(change):
    with pytest.raises(ValueError):
        check_handoff({**HANDOFF, **change}, {"read_a"})


def test_handoff_names_match_exactly():
    calls = [{"offered_tools": ["transfer_task", "x_transfer_task"], "tool_calls": []}]
    assert outside_tools(calls, ["read_a"], {"transfer_task"})["offered"] == ["x_transfer_task"]


def test_cli_handoff_record_needs_relay(capsys):
    with pytest.raises(SystemExit):
        connect.main(["--local-dev", "--candidate", "c", "--task", CODE, "--out", "x", "--handoff-tools", "h.json", "--", "agent"])
    assert "--model-upstream" in capsys.readouterr().err
