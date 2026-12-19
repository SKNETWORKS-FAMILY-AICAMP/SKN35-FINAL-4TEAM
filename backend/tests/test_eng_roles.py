"""① 역할이 여러 개인 에이전트 (P-18 12/18, routing = sequence). 등록 검사·스냅숏·실행 기록을 확인합니다."""

import copy

import pytest
from conftest import load

from slotagent.common import checks, contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import SnapshotError, merge_snapshot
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
    ({"r0": {"model": "gpt-5.4"}}, "역할별 모델은 다음 단계"),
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
    with pytest.raises(SnapshotError, match="도구 검색 후보는 다음 단계"):
        snapshot(with_roles(), candidate=2)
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
