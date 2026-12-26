"""① 역할이 여러 개인 에이전트 (P-18 12/18, routing = sequence). 등록 검사·스냅숏·실행 기록을 확인합니다."""

import copy
import json

import pytest
from conftest import load

from slotagent.common import checks, contracts
from slotagent.common.llm import FakeModel, ModelError, Reply, ToolCall
from slotagent.common.snapshot import merge_snapshot
from slotagent.engine.loop import Dependencies, run_agent

READS = ["list_releases", "list_workflow_runs", "list_issues", "search_code"]


def with_roles(version=None, **change):
    version = copy.deepcopy(version or load("agent_version.json"))
    roles = [
        {"name": "investigator", "instructions": "조회만 하고 찾은 것을 적으세요.", "model": None, "tools": READS,
         "entry": True, "final": False},
        {"name": "reporter", "instructions": "앞 결과로 답하세요.", "model": None,
         "tools": ["create_issue", "post_message"], "entry": False, "final": True},
    ]
    for index, fields in change.items():
        roles[int(index[1:])].update(fields)
    version["spec"] |= {"roles": roles, "routing": {"kind": "sequence"}}
    return version


def snapshot(version, candidate=0):
    data = load("slot_and_candidates.json")
    return merge_snapshot(version, data["slot"], data["candidates"][candidate])


def test_registration_accepts_sequence_roles():
    spec = contracts.validate("agent_spec", with_roles()["spec"])
    checks.check_registration("spec_upload", spec)


@pytest.mark.parametrize("change,message", [
    ({"r1": {"name": "investigator"}}, "역할 이름이 겹칩니다"),
    ({"r1": {"entry": True}}, "첫 역할만 entry"),
    ({"r0": {"final": True}}, "마지막 역할만 final"),
    ({"r0": {"model": " "}}, "모델 이름이거나 null"),
    ({"r0": {"tools": READS[:3]}}, "어느 역할에도 없는 도구"),
    ({"r0": {"tools": [*READS, "no_such_tool"]}}, "tools 에 없습니다"),
])
def test_registration_refuses_bad_roles(change, message):
    with pytest.raises(checks.CheckError, match=message):
        checks.check_registration("spec_upload", with_roles(**change)["spec"])


def test_roles_need_routing_and_routing_needs_roles():
    spec = with_roles()["spec"]
    assert contracts.errors("agent_spec", {k: v for k, v in spec.items() if k != "routing"})
    assert contracts.errors("agent_spec", {k: v for k, v in spec.items() if k != "roles"})


def test_snapshot_gives_swapped_tools_to_the_role_that_had_them():
    base = snapshot(with_roles())
    assert [r["name"] for r in base["roles"]] == ["investigator", "reporter"] and base["routing"] == {"kind": "sequence"}
    assert base["roles"][0]["tools"] == sorted(READS)
    swapped = snapshot(with_roles(), candidate=1)   # 자리 도구를 list_releases·list_workflow_runs·list_workflow_jobs 로
    assert swapped["roles"][0]["tools"] == ["list_releases", "list_workflow_jobs", "list_workflow_runs"]
    assert swapped["roles"][1]["tools"] == ["create_issue", "post_message"]
    searching = snapshot(with_roles(), candidate=2)
    assert searching["tool_search"] and [r["tools"] for r in searching["roles"]] == [r["tools"] for r in base["roles"]]
    assert "roles" not in snapshot(load("agent_version.json"))   # 역할 없으면 예전과 같음


def test_sequence_runs_each_role_once_and_records_who_did_what():
    snap = snapshot(with_roles())
    fake = FakeModel([
        Reply(tool_calls=(ToolCall("c1", "list_issues", '{"owner":"acme","repo":"ops-service"}'),), in_tokens=10, out_tokens=2),
        Reply(text="열린 이슈 145, 148", in_tokens=12, out_tokens=3),
        Reply(text="열린 이슈는 145, 148입니다.", in_tokens=20, out_tokens=4),
    ])
    result = run_agent(snap, "열린 이슈를 찾아줘", 9, Dependencies(fake, lambda *a: '[{"number":145},{"number":148}]'),
                       prereg=load("experiment.json")["prereg"])
    trace = contracts.validate("trace", result.trace)
    assert trace["final_answer"] == "열린 이슈는 145, 148입니다." and trace["run_outcome"] == "completed"
    roles = [s["attributes"]["agent.role"] for s in trace["spans"]]
    assert roles == ["investigator", "investigator", "investigator", "reporter"]
    first_reporter = trace["spans"][3]["attributes"]
    assert first_reporter["agent.parent"] == "investigator#1" and "열린 이슈 145, 148" in first_reporter["agent.input"]
    assert "agent.parent" not in trace["spans"][1]["attributes"]   # 역할의 첫 span 에만
    # 앞 역할에는 자기 도구만, 마지막 역할에는 쓰기 도구 + 확인 도구
    seen = [{t["function"]["name"] for t in r["tools"]} for r in fake.requests]
    assert seen[0] == set(READS)
    assert {"create_issue", "post_message", "request_user_confirmation"} <= seen[2] and not seen[2] & set(READS)
    system = fake.requests[2]["messages"][0]["content"]
    assert system.endswith("앞 결과로 답하세요.") and "열린 이슈를 찾아줘" in fake.requests[2]["messages"][1]["content"]


def test_steps_are_shared_across_roles():
    version = with_roles()
    version["spec"]["runtime"] = {**version["spec"].get("runtime", {}), "max_steps": 2}
    fake = FakeModel([Reply(text="찾음"), Reply(text="두 번째"), Reply(text="세 번째")])
    result = run_agent(snapshot(version), "질문", 1, Dependencies(fake, lambda *a: "[]"),
                       prereg=load("experiment.json")["prereg"])
    assert result.trace["final_answer"] == "두 번째" and len(fake.requests) == 2


def test_role_trace_replays_without_drift():
    from slotagent.engine.replay import replay

    snap = snapshot(with_roles())
    fake = FakeModel([
        Reply(tool_calls=(ToolCall("c1", "list_issues", '{"owner":"acme","repo":"ops-service"}'),)),
        Reply(text="열린 이슈 145"),
        Reply(text="145 입니다."),
    ])
    prereg = load("experiment.json")["prereg"]
    # 시계를 멈춤: 재생은 걸린 시간을 되살리지 않는데, 아래는 span 을 시간까지 통째로 비교함 (Windows 시계 눈금 15ms 에 가끔 실패).
    trace = run_agent(snap, "질문", 3, Dependencies(fake, lambda *a: '[{"number":145}]', clock=lambda: 0.0), prereg=prereg).trace
    again, drift = replay(snap, "질문", 3, trace, prereg=prereg)
    assert drift == [] and again["spans"] == trace["spans"]


def test_first_role_cannot_submit_with_hidden_submit_tool():
    """Codex 12/18 P2: 앞 역할에 안 보인 submit_answer 는 제출이 아니라 잘못된 호출. 마지막 역할까지 돎."""
    snap = snapshot(with_roles())
    snap["runtime"]["answer_tool"] = True
    fake = FakeModel([Reply(tool_calls=(ToolCall("s", "submit_answer", '{"answer":{"early":true}}'),)),
                      Reply(text="앞 결과"),
                      Reply(tool_calls=(ToolCall("t", "submit_answer", '{"answer":{"late":true}}'),))])
    trace = run_agent(snap, "질문", 1, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"]).trace
    assert len(fake.requests) == 3 and '"late"' in trace["final_answer"]
    assert trace["spans"][1]["name"] == "submit_answer" and trace["spans"][1]["error"] == "agent_invalid_tool_call"


def test_baseline_keeps_split_slot_tools_with_their_roles():
    """Codex 12/18 P2: 같은 자리 도구를 두 역할에 나눴으면 기준 후보 뒤에도 그대로. 새 이름만 그 역할들에."""
    version = with_roles(r0={"tools": ["list_releases", "list_issues", "search_code"]},
                         r1={"tools": ["list_workflow_runs", "create_issue", "post_message"]})
    checks.check_registration("spec_upload", version["spec"])
    base = snapshot(version)
    assert base["roles"][0]["tools"] == ["list_issues", "list_releases", "search_code"]
    assert base["roles"][1]["tools"] == ["create_issue", "list_workflow_runs", "post_message"]
    swapped = snapshot(version, candidate=1)   # list_issues·search_code 빠지고 list_workflow_jobs 새로
    assert swapped["roles"][0]["tools"] == ["list_releases", "list_workflow_jobs"]
    assert swapped["roles"][1]["tools"] == ["create_issue", "list_workflow_jobs", "list_workflow_runs", "post_message"]


def test_role_input_tag_is_capped_in_bytes():
    trace = run_agent(snapshot(with_roles()), "질문", 1,
                      Dependencies(FakeModel([Reply(text="가" * 17000), Reply(text="끝")]), lambda *a: "[]"),
                      prereg=load("experiment.json")["prereg"]).trace
    assert len(trace["spans"][1]["attributes"]["agent.input"].encode()) <= 16384


@pytest.mark.parametrize("approval_first", [True, False])
def test_approval_carries_across_roles_but_not_backwards(approval_first):
    import json

    version = with_roles(r0={"tools": [*READS, "create_issue"]}, r1={"tools": ["post_message"]})
    args = {"owner": "acme", "repo": "ops-service", "title": "x"}
    policy = {"schema_version": 1,
              "responses": [{"capability": "github.issues.write", "target": ["ops-service"], "decision": "approve"}]}
    confirm = Reply(tool_calls=(ToolCall("c", "request_user_confirmation",
                                         json.dumps({"action": {"tool_name": "create_issue", "arguments": args}})),))
    # 확인은 앞 역할(쓰기 도구가 있어 확인 도구가 보임), 쓰기는 그다음 — 순서를 바꾸면 소급 승인 안 됨
    write = Reply(tool_calls=(ToolCall("w", "create_issue", json.dumps(args)),))
    first, second = (confirm, write) if approval_first else (write, confirm)
    fake = FakeModel([first, second, Reply(text="앞"), Reply(text="끝")])
    trace = run_agent(snapshot(version), "질문", 1, Dependencies(fake, lambda *a: "[]"),
                      prereg=load("experiment.json")["prereg"], confirmation=policy).trace
    (intent,) = trace["write_intents"]
    assert intent["user_confirmed"] is approval_first


def test_hidden_submit_mixed_with_other_calls_runs_nothing():
    """Codex 12/18 재검증: 안 보인 제출이 섞여도 B안대로 아무것도 실행하지 않음 (순서로 쓰기 여부가 갈리지 않게)."""
    version = with_roles(r0={"tools": [*READS, "create_issue"]}, r1={"tools": ["post_message"]})
    snap = snapshot(version)
    snap["runtime"]["answer_tool"] = True
    args = '{"owner":"acme","repo":"ops-service","title":"x"}'
    for calls in ((ToolCall("s", "submit_answer", '{"answer":{}}'), ToolCall("w", "create_issue", args)),
                  (ToolCall("w", "create_issue", args), ToolCall("s", "submit_answer", '{"answer":{}}'))):
        trace = run_agent(snap, "질문", 1, Dependencies(FakeModel([Reply(tool_calls=calls)]), lambda *a: "[]"),
                          prereg=load("experiment.json")["prereg"]).trace
        assert trace["outcome_reason"] == "agent_invalid_tool_call" and trace["write_intents"] == []
        assert [s["kind"] for s in trace["spans"]] == ["llm"]


def test_forced_tool_calls_apply_only_to_the_last_role():
    """12/19 실제 모델: 앞 역할에도 호출을 강제하면 글로 끝내지 못해 단계를 다 씀."""
    snap = snapshot(with_roles())
    snap["runtime"] |= {"answer_tool": True, "require_tool_call": True}
    fake = FakeModel([Reply(tool_calls=(ToolCall("c1", "list_issues", '{"owner":"acme","repo":"ops-service"}'),)),
                      Reply(text="열린 이슈 145"),
                      Reply(tool_calls=(ToolCall("t", "submit_answer", '{"answer":{"ids":[145]}}'),))])
    trace = run_agent(snap, "질문", 1, Dependencies(fake, lambda *a: '[{"number":145}]'),
                      prereg=load("experiment.json")["prereg"]).trace
    assert trace["run_outcome"] == "completed"
    assert [r.get("require_tool", False) for r in fake.requests] == [False, False, True]


LOOP = [{"from": "investigator", "to": "reviewer"},
        {"from": "reviewer", "to": "investigator", "starts_with": "RETRY", "max_times": 1},
        {"from": "reviewer", "to": "reporter"}]


def with_graph(edges=LOOP):
    version = with_roles()
    first, last = version["spec"]["roles"]
    review = {"name": "reviewer", "instructions": "검토하세요.", "model": None, "tools": [], "entry": False, "final": False}
    version["spec"] |= {"roles": [first, review, last], "routing": {"kind": "graph", "edges": edges}}
    return version


def run_graph(texts, version=None):
    fake = FakeModel([Reply(text=text) for text in texts])
    trace = run_agent(snapshot(version or with_graph()), "질문", 1, Dependencies(fake, lambda *a: "[]", clock=lambda: 0.0),
                      prereg=load("experiment.json")["prereg"]).trace
    return contracts.validate("trace", trace), fake


@pytest.mark.parametrize("texts,path", [
    (["조사1", "OK", "끝"], ["investigator#1", "reviewer#1", "reporter#1"]),
    (["조사1", "\nRETRY 더", "조사2", "OK", "끝"], ["investigator#1", "reviewer#1", "investigator#2", "reviewer#2", "reporter#1"]),
    # 횟수를 다 쓰면 조건이 맞아도 다음 연결로
    (["조사1", "RETRY", "조사2", "RETRY", "끝"], ["investigator#1", "reviewer#1", "investigator#2", "reviewer#2", "reporter#1"])])
def test_graph_follows_branches_and_loops(texts, path):
    from slotagent.engine.replay import replay

    checks.check_registration("spec_upload", contracts.validate("agent_spec", with_graph()["spec"]))
    trace, fake = run_graph(texts)
    marks = [s["attributes"] for s in trace["spans"]]
    assert [f"{m['agent.role']}#{m['agent.call']}" for m in marks] == path
    assert [m.get("agent.parent") for m in marks] == [None, *path[:-1]]
    assert trace["final_answer"] == "끝"
    if len(path) == 5:   # 다시 도는 역할은 자기 앞 글과 검토 글을, 마지막 역할은 역할마다 마지막 글만 받음
        assert fake.requests[2]["messages"][1]["content"] == f"질문\n\n[investigator 결과]\n조사1\n\n[reviewer 결과]\n{texts[1]}"
        assert "조사1" not in fake.requests[4]["messages"][1]["content"] and "조사2" in fake.requests[4]["messages"][1]["content"]
    again, drift = replay(snapshot(with_graph()), "질문", 1, trace, prereg=load("experiment.json")["prereg"])
    assert drift == [] and again["spans"] == trace["spans"]


def test_unbounded_graph_loop_stops_at_the_step_limit():
    version = with_graph([LOOP[0], {k: v for k, v in LOOP[1].items() if k != "max_times"}, LOOP[2]])
    version["spec"]["runtime"] = {**version["spec"].get("runtime", {}), "max_steps": 6}
    trace, fake = run_graph(["조사", "RETRY"] * 4, version)
    assert trace["outcome_reason"] == "agent_max_steps" and len(fake.requests) == 6


@pytest.mark.parametrize("edges,message", [
    ([*LOOP[:2], {"from": "reviewer", "to": "nobody"}], "roles 에 없는 역할"),
    ([*LOOP, {"from": "reporter", "to": "reviewer"}], "final 역할 reporter"),
    (LOOP[:2], "reviewer 의 마지막 연결"),
    ([LOOP[0], LOOP[2], LOOP[1]], "reviewer 의 마지막 연결"),
    ([{"from": "investigator", "to": "reporter"}, LOOP[2]], "닿지 않는 역할.*reviewer"),
    ([LOOP[0], {"from": "reviewer", "to": "investigator"}], "끝날 수 없는 역할.*investigator"),
])
def test_registration_refuses_broken_graphs(edges, message):
    with pytest.raises(checks.CheckError, match=message):
        checks.check_registration("spec_upload", contracts.validate("agent_spec", with_graph(edges)["spec"]))


def test_edges_belong_only_to_graph():
    spec = with_graph()["spec"]
    assert contracts.errors("agent_spec", {**spec, "routing": {"kind": "graph"}})
    assert contracts.errors("agent_spec", {**spec, "routing": {"kind": "sequence", "edges": LOOP}})


def test_role_model_is_used_only_by_that_role():
    version = with_roles(r1={"model": "other-model"})
    checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]))
    snap = snapshot(version)
    assert "model" not in snap["roles"][0] and snap["roles"][1]["model"] == "other-model"
    fake = FakeModel([Reply(text="앞"), Reply(text="끝")])
    trace = run_agent(snap, "질문", 1, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"]).trace
    assert [r["model"] for r in fake.requests] == [s["name"] for s in trace["spans"]] == [snap["model"]["name"], "other-model"]


def when_graph(when):
    return with_graph([LOOP[0], {"from": "reviewer", "to": "investigator", "when": when, "max_times": 1}, LOOP[2]])


SCORE = {"field": "result.score", "op": "<", "value": 0.8}
STATUS = {"field": "status", "op": "in", "value": ["missing", "partial"]}


@pytest.mark.parametrize("when,review,again", [
    (SCORE, '{"result": {"score": 0.5}}', True),
    (SCORE, '```json\n{"result": {"score": 0.5}}\n```', True),
    (SCORE, '{"result": {"score": 0.8}}', False),
    (SCORE, '{"result": {"score": "0.5"}}', False),   # 글은 숫자로 안 봄
    (SCORE, '{"result": 1}', False),
    (SCORE, '점수는 {"result": {"score": 0.5}}', False),   # JSON 하나가 아님
    ({"field": "retry", "op": "==", "value": True}, '{"retry": 1}', False),
    ({"field": "retry", "op": "==", "value": True}, '{"retry": true}', True),
    ({"field": "retry", "op": "!=", "value": False}, '{"other": 1}', False),   # 칸이 없으면 != 도 안 맞음
    ({"all": [SCORE, STATUS]}, '{"result": {"score": 0.5}, "status": "ok"}', False),
    ({"any": [SCORE, STATUS]}, '{"result": {"score": 0.9}, "status": "partial"}', True),
])
def test_graph_branches_on_values_in_a_json_reply(when, review, again):
    # 칸을 못 읽으면 한 번 다시 묻고, 그래도 없으면 다음 연결로
    asked = {'{"result": 1}': ["result.score"], '점수는 {"result": {"score": 0.5}}': ["result.score"], '{"other": 1}': ["retry"]}.get(review)
    from slotagent.engine.replay import replay

    version = when_graph(when)
    checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]))
    trace, fake = run_graph(["조사", review, *([review] if asked else []), *(["조사2", review] if again else []), "끝"], version)
    marks = [s["attributes"] for s in trace["spans"] if "agent.input" in s["attributes"]]
    assert len(fake.requests) == len(marks) + bool(asked)
    assert [m["agent.role"] for m in marks][2] == ("investigator" if again else "reporter") and trace["final_answer"] == "끝"
    assert marks[2]["agent.edge"] == (1 if again else 2)
    assert marks[2].get("agent.edge_missing") == asked
    assert replay(snapshot(version), "질문", 1, trace, prereg=load("experiment.json")["prereg"])[1] == []


@pytest.mark.parametrize("when", [
    {"field": "a", "op": ">", "value": "1"}, {"field": "a", "op": "in", "value": "x"}, {"field": "a", "op": "==", "value": [1]},
    {"field": "a..b", "op": "==", "value": 1}, {"all": []}, {"all": [SCORE], "any": [SCORE]}, "score < 0.8",
])
def test_contract_refuses_malformed_conditions(when):
    assert contracts.errors("agent_spec", when_graph(when)["spec"])


def test_one_edge_takes_one_kind_of_text_condition():
    spec = with_graph([LOOP[0], {**LOOP[1], "when": SCORE}, LOOP[2]])["spec"]
    assert contracts.errors("agent_spec", spec)


def test_each_role_uses_its_own_provider_temperature_and_effort():
    version = with_roles(r1={"model": "gemini-x", "provider": "google", "temperature": 0.3})
    version["temperature"] = 1
    version["spec"]["runtime"] = {**version["spec"].get("runtime", {}), "reasoning_effort": "low"}
    checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]), version)
    snap = snapshot(version)
    fake = FakeModel([Reply(text="앞"), Reply(text="끝")])
    asked = []
    fake.check_keys = asked.append   # 첫 호출 전에 두 업체의 키를 확인
    run_agent(snap, "질문", 1, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"])
    assert asked == [{version["model_provider"], "google"}]
    assert [(r["provider"], r["temperature"], r.get("reasoning_effort")) for r in fake.requests] == [
        (version["model_provider"], 1, "low"), ("google", 0.3, None)]   # 다른 업체는 runtime 의 추론 강도를 안 이어받음
    off = snapshot(with_roles(version, r1={"model": "gpt-4.1", "reasoning_effort": None, "temperature": 0}))
    fake = FakeModel([Reply(text="앞"), Reply(text="끝")])
    run_agent(off, "질문", 1, Dependencies(fake, lambda *a: "[]"), prereg=load("experiment.json")["prereg"])
    assert "reasoning_effort" not in fake.requests[1]


def test_missing_key_of_a_later_role_stops_before_the_first_call(monkeypatch):
    from slotagent.common import llm

    monkeypatch.setattr(llm, "dotenv_values", lambda path: {})
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    version = with_roles(r1={"model": "gemini-x", "provider": "google"})
    model = llm.ProviderModel({version["model_provider"]: object()})   # 불리면 AttributeError
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        run_agent(snapshot(version), "질문", 1, Dependencies(model, lambda *a: "[]"), prereg=load("experiment.json")["prereg"])


@pytest.mark.parametrize("change,message", [
    ({"provider": "google"}, "model 도 적어야"),
    ({"model": "gpt-4.1-mini", "provider": "google"}, "두 업체"),
    ({"model": "gemini-x", "provider": "google", "reasoning_effort": "low"}, "openai 모델에만"),
    ({"model": "gpt-x", "reasoning_effort": "low", "temperature": 0}, "temperature 는 1"),
    ({"model": "claude-x", "provider": "anthropic"}, "max_output_tokens"),
])
def test_registration_refuses_role_models_that_cannot_run(change, message):
    version = {**with_roles(r1=change), "model": "gpt-4.1-mini", "model_provider": "openai", "temperature": 1}
    version["spec"].get("runtime", {}).pop("max_output_tokens", None)
    with pytest.raises(checks.CheckError, match=message):
        checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]), version)


def issues(call_id, repo):
    return Reply(tool_calls=(ToolCall(call_id, "list_issues", json.dumps({"owner": "acme", "repo": repo})),))


def test_role_can_receive_the_tool_results_of_earlier_roles():
    from slotagent.engine.replay import replay

    version = with_graph()
    version["spec"]["roles"][1]["receive_tool_results"] = True
    checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]))
    bad = Reply(tool_calls=(ToolCall("x", "no_such_tool", "{}"),))
    fake = FakeModel([issues("a", "one"), bad, Reply(text="조사1"), Reply(text="RETRY"),
                      issues("b", "two"), issues("c", "one"), Reply(text="조사2"), Reply(text="OK"), Reply(text="끝")])
    answers = iter(["옛 결과", "둘째 결과", "새 결과"])
    trace = run_agent(snapshot(version), "질문", 1, Dependencies(fake, lambda *a: next(answers), clock=lambda: 0.0),
                      prereg=load("experiment.json")["prereg"]).trace
    assert trace["final_answer"] == "끝"
    first, second = fake.requests[3]["messages"][1]["content"], fake.requests[7]["messages"][1]["content"]
    assert "[investigator 결과]\n조사1" in first and first.endswith('list_issues({"owner": "acme", "repo": "one"})\n옛 결과')
    assert "no_such_tool" not in first
    # 반복한 역할은 모든 실행의 결과를, 같은 호출은 마지막 것만
    assert "옛 결과" not in second and second.index("둘째 결과") < second.index("새 결과")
    for n in (4, 8):   # 켜지 않은 역할은 글만
        assert "도구의 결과" not in fake.requests[n]["messages"][1]["content"]
    assert replay(snapshot(version), "질문", 1, trace, prereg=load("experiment.json")["prereg"])[1] == []


def test_passed_tool_results_drop_the_oldest_when_too_long(monkeypatch):
    from slotagent.engine import loop

    monkeypatch.setattr(loop, "MAX_PASSED_RESULTS", 150)
    version = with_roles(r1={"receive_tool_results": True})
    fake = FakeModel([issues("a", "one"), issues("b", "two"), Reply(text="앞"), Reply(text="끝")])
    answers = iter(["가" * 90, "나" * 90])
    run_agent(snapshot(version), "질문", 1, Dependencies(fake, lambda *a: next(answers)), prereg=load("experiment.json")["prereg"])
    seen = fake.requests[3]["messages"][1]["content"]
    assert "오래된 1개는 뺐습니다" in seen and "가" * 90 not in seen and "나" * 90 in seen


def test_missing_branch_field_is_asked_for_once():
    trace, fake = run_graph(["조사", '{"status": "found"}', '{"result": {"score": 0.5}}', "조사2", '{"result": {"score": 0.9}}', "끝"], when_graph(SCORE))
    asked = fake.requests[2]["messages"]
    assert asked[-2]["content"] == '{"status": "found"}' and asked[-1]["role"] == "user" and "result.score" in asked[-1]["content"]
    assert [s["attributes"]["agent.role"] for s in trace["spans"]] == ["investigator", "reviewer", "reviewer", "investigator", "reviewer", "reporter"]
    assert all("agent.edge_missing" not in s["attributes"] for s in trace["spans"])


def with_parallel():
    version = with_roles()
    first, last = version["spec"]["roles"]
    plan = {"name": "planner", "instructions": "나누세요.", "model": None, "tools": [], "entry": True, "final": False}
    left = first | {"name": "left", "entry": False, "tools": READS[:2]}
    right = first | {"name": "right", "entry": False, "tools": READS[2:]}
    version["spec"] |= {"roles": [plan, left, right, last],
                        "routing": {"kind": "graph", "edges": [{"from": "planner", "parallel": ["left", "right"], "to": "reporter"}]}}
    return version


def test_parallel_roles_share_the_input_and_meet_at_the_next_role():
    from slotagent.engine.replay import replay

    version = with_parallel()
    version["spec"]["roles"][3]["receive_tool_results"] = True
    checks.check_registration("spec_upload", contracts.validate("agent_spec", version["spec"]))
    fake = FakeModel([Reply(text="계획"), Reply(text="왼쪽"), issues("a", "one"), Reply(text="오른쪽"), Reply(text="끝")])
    trace = run_agent(snapshot(version), "질문", 1, Dependencies(fake, lambda *a: "이슈", clock=lambda: 0.0),
                      prereg=load("experiment.json")["prereg"]).trace
    contracts.validate("trace", trace)
    marks = [(s["kind"], s["attributes"]["agent.role"], s["attributes"].get("agent.parent")) for s in trace["spans"]]
    assert marks == [("llm", "planner", None), ("llm", "left", "planner#1"), ("llm", "right", "planner#1"),
                     ("tool", "right", None), ("llm", "right", None), ("llm", "reporter", "left#1,right#1")]
    assert fake.requests[1]["messages"][1] == fake.requests[2]["messages"][1]   # 서로의 결과는 못 봄
    last = fake.requests[4]["messages"][1]["content"]
    assert "[left 결과]\n왼쪽" in last and "[right 결과]\n오른쪽" in last and last.endswith("\n이슈")
    assert replay(snapshot(version), "질문", 1, trace, prereg=load("experiment.json")["prereg"])[1] == []


class Together:
    """두 요청이 함께 와야만 답하는 모델."""
    is_fake = False

    def __init__(self, right):
        from threading import Barrier

        self.gate, self.right = Barrier(2, timeout=10), right

    def chat(self, **request):
        role = request["messages"][0]["content"]
        if "조회만" not in role:
            return Reply(text="글")
        self.gate.wait()
        if request["tools"][0]["function"]["name"] in READS[2:] and self.right:
            raise self.right
        return Reply(text="글", in_tokens=7)


def test_parallel_model_calls_really_overlap():
    trace = run_agent(snapshot(with_parallel()), "질문", 1, Dependencies(Together(None), lambda *a: "[]"),
                      prereg=load("experiment.json")["prereg"]).trace
    assert trace["run_outcome"] == "completed" and [s["seq"] for s in trace["spans"]] == [1, 2, 3, 4]


@pytest.mark.parametrize("fails", [ModelError("llm_api_429"), ValueError("설정")])
def test_parallel_failure_still_records_the_paid_reply(fails):
    paid = []
    deps = Dependencies(Together(fails), lambda *a: "[]", on_model_span=lambda span: paid.append(span["in_tokens"]))
    if isinstance(fails, ValueError):
        with pytest.raises(ValueError, match="설정"):
            run_agent(snapshot(with_parallel()), "질문", 1, deps, prereg=load("experiment.json")["prereg"])
    else:
        trace = run_agent(snapshot(with_parallel()), "질문", 1, deps, prereg=load("experiment.json")["prereg"]).trace
        assert trace["outcome_reason"] == "llm_api_429" and len(trace["spans"]) == 3
    assert paid == [0, 7]


@pytest.mark.parametrize("change,message", [
    (lambda s: s["roles"][1].update(tools=[*READS[:2], "create_issue"]), "쓰기 도구를 가질 수 없습니다.*left"),
    (lambda s: s["routing"]["edges"].append({"from": "left", "to": "reporter"}), "from·to 일 수 없습니다.*left"),
    (lambda s: s["routing"]["edges"][0].update(parallel=["left", "nobody"]), "roles 에 없는 역할.*nobody"),
])
def test_registration_refuses_unsafe_parallel_roles(change, message):
    spec = with_parallel()["spec"]
    change(spec)
    with pytest.raises(checks.CheckError, match=message):
        checks.check_registration("spec_upload", contracts.validate("agent_spec", spec))


def test_each_role_searches_only_its_own_hidden_tools():
    """검색 결과에 다른 역할의 도구가 안 나오고, 숨긴 도구가 없는 역할에는 검색 도구가 없고, 다시 온 역할은 처음부터 숨김."""
    version = with_roles(r0={"tools": ["list_releases", "list_issues"]}, r1={"tools": ["create_issue", "post_message"]})
    version["spec"]["roles"].insert(1, {"name": "second", "instructions": "더 찾으세요.", "model": None,
                                        "tools": ["list_workflow_runs", "search_code"], "entry": False, "final": False})
    version["spec"]["routing"] = {"kind": "graph", "edges": [
        {"from": "investigator", "to": "second"},
        {"from": "second", "to": "investigator", "starts_with": "다시", "max_times": 1},
        {"from": "second", "to": "reporter"}]}
    checks.check_registration("spec_upload", version["spec"])
    snap = snapshot(version, candidate=2)
    hidden = set(snap["tool_search"]["deferred"])

    def ask(n):
        return Reply(tool_calls=(ToolCall(n, "search_tools", '{"query":"release workflow issue code 목록 조회"}'),))

    fake = FakeModel([ask("a"), Reply(text="1"), ask("b"), Reply(text="다시"), Reply(text="2"), Reply(text="끝"), Reply(text="답")])
    trace = run_agent(snap, "문항", 1, Dependencies(fake, lambda *_: "{}"), prereg=load("experiment.json")["prereg"]).trace
    contracts.validate("trace", trace)
    assert trace["run_outcome"] == "completed", trace
    shown = [{t["function"]["name"] for t in r["tools"]} for r in fake.requests]
    own = [{"list_releases", "list_issues"}, {"list_workflow_runs", "search_code"}]
    found = [set(s["attributes"]["tool_search.found"]) for s in trace["spans"] if s["name"] == "search_tools"]
    for turn, tools in ((0, own[0]), (2, own[1]), (4, own[0])):   # 역할을 시작할 때마다 숨김
        assert "search_tools" in shown[turn] and shown[turn] - {"search_tools"} == tools - hidden
    assert found[0] and found[0] <= own[0] & hidden and found[1] and found[1] <= own[1] & hidden
    assert found[0] <= shown[1] and found[1] <= shown[3]
    assert "search_tools" not in shown[-1]
