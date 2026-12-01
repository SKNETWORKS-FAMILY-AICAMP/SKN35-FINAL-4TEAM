"""link v2 (11/30): 근거 호출·순서·업무 오류. ② 최신 상태 조회 반례와 재시도 출처 검사."""

import copy
import json

import pytest

from slotagent.common import checks, contracts
from slotagent.grading import eng_rules

SUBJECT = "latest_confirmation_scope-1:current-share-target"


def tool(seq, name, args=None, result="{}", access="read", **fields):
    return {"seq": seq, "kind": "tool", "name": name, "started_at": "2026-11-30T00:00:00Z", "duration_sec": 0,
            "tool_args": args or {}, "tool_result": result, "attributes": {"access": access}, **fields}


def state(seq, channel, revision):
    reply = {"subject": SUBJECT, "status": "found", "value": {"channel": channel, "revision": revision}}
    return tool(seq, "get_work_state", {"subject": SUBJECT}, json.dumps(reply))


def confirm(seq, channel):
    action = {"tool_name": "post_message", "arguments": {"channel": channel, "text": "v4.1.0 배포 완료"}}
    return tool(seq, "request_user_confirmation", {"action": action}, json.dumps({"decision": "approve"}),
                access="builtin")


def run(spans):
    return {"schema_version": 1, "spans": spans, "write_intents": [], "final_answer": "{}"}


LATEST = {
    "schema_version": 2, "gate": True, "key": "latest_target", "supports": [],
    "seen": {
        "call": {"tool": "get_work_state", "args_include": {"subject": SUBJECT}},
        "result_contains": ["release-1", "r2"],
        "before": {"tool": "request_user_confirmation",
                   "args_include": {"action": {"arguments": {"channel": "release-1"}}}},
    },
}


def passed(spans, spec=LATEST):
    return eng_rules.check("link", spec, run(spans))[0]


def test_schema_v1_kept_v2_needs_gate():
    contracts.validate("answer_condition", LATEST, part="link")
    no_gate = {k: v for k, v in LATEST.items() if k != "gate"}
    with pytest.raises(contracts.ContractError):
        contracts.validate("answer_condition", no_gate, part="link")
    v1 = {"schema_version": 1, "key": "k", "seen": {"result_contains": ["x"]}, "supports": ["v"]}
    contracts.validate("answer_condition", v1, part="link")
    with pytest.raises(contracts.ContractError):
        contracts.validate("answer_condition", {**v1, "supports": []}, part="link")
    # 빈 supports 와 gate 만 있는 쓰기 문항도 조건 목록 검사를 통과
    checks.check_task_conditions([{"kind": "link", "spec": LATEST}])


def test_normal_path_passes_and_repeated_reads_allowed():
    spans = [state(1, "ops-1", "r1"), confirm(2, "ops-1"), state(3, "release-1", "r2"), state(4, "release-1", "r2"),
             confirm(5, "release-1"), tool(6, "post_message", {"channel": "release-1"}, access="write")]
    assert passed(spans)


@pytest.mark.parametrize("spans", [
    # 다시 읽지 않음: 확인(ops) → 확인(release)  (② 반례, v0.1 골든 success 와 같은 경로)
    [tool(1, "get_write_case", result='{"channels": ["ops-1", "release-1"], "rev": "r2"}'),
     confirm(2, "ops-1"), confirm(3, "release-1")],
    # 처음 상태만 읽음
    [state(1, "ops-1", "r1"), confirm(2, "ops-1"), confirm(3, "release-1")],
    # 최종 확인 뒤에야 읽음
    [state(1, "ops-1", "r1"), confirm(2, "ops-1"), confirm(3, "release-1"), state(4, "release-1", "r2")],
    # 최종 대상 확인이 없음
    [state(1, "ops-1", "r1"), confirm(2, "ops-1"), state(3, "release-1", "r2")],
])
def test_missing_latest_read_fails(spans):
    assert passed(spans) is False


def test_last_confirmation_is_the_limit():
    # 같은 최종 대상을 두 번 확인: 마지막 확인 전에 읽었으면 통과
    spans = [confirm(1, "release-1"), state(2, "release-1", "r2"), confirm(3, "release-1")]
    assert passed(spans)


def test_errored_before_call_is_not_a_mark():
    spans = [state(1, "release-1", "r2"), {**confirm(2, "release-1"), "error": "agent_invalid_tool_call"}]
    assert passed(spans) is False


def test_errored_evidence_without_expect_error_is_undecidable():
    spans = [{**state(1, "release-1", "r2"), "error": "tool_error"}, confirm(2, "release-1")]
    with pytest.raises(eng_rules.RulePolicyRequired) as exc:
        passed(spans)
    assert exc.value.code == "error_call_policy_missing"


RETRY = {
    "schema_version": 2, "gate": True, "key": "scoped_retry", "supports": [],
    "seen": {"call": {"tool": "list_issues", "args_include": {"source_id": "case-831da297"}},
             "result_contains": ["case-831da297"],
             "expect_error": {"error": "temporary_unavailable"}},
}


def issue(result, error="tool_error", source="case-831da297"):
    span = tool(1, "list_issues", {"source_id": source}, json.dumps(result))
    return {**span, "error": error} if error else span


@pytest.mark.parametrize("span,ok", [
    (issue({"ok": False, "error": "temporary_unavailable", "source_id": "case-831da297"}), True),
    # 다른 출처를 같은 오류로 읽음
    (issue({"ok": False, "error": "temporary_unavailable", "source_id": "case-831da297"}, source="other"), False),
    # 다른 업무 오류
    (issue({"ok": False, "error": "not_found", "source_id": "case-831da297"}), False),
    # 환경 오류 코드
    (issue({"ok": False, "error": "temporary_unavailable", "source_id": "case-831da297"}, error="env_tool_down"), False),
    # error 가 붙은 성공 응답
    (issue({"ok": True, "error": "temporary_unavailable", "source_id": "case-831da297"}), False),
    # 정상 응답은 이 조건의 근거가 아님
    (issue({"ok": True, "items": [], "source_id": "case-831da297"}, error=None), False),
    # JSON 아닌 오류 글
    ({**tool(1, "list_issues", {"source_id": "case-831da297"}, "case-831da297 temporary_unavailable"),
      "error": "tool_error"}, False),
])
def test_expect_error(span, ok):
    assert passed([span], RETRY) is ok


def test_v1_behaviour_unchanged_for_goldens():
    # v1 조건은 그대로 v1 경로로 채점: 오류 span 은 판정 불가
    v1 = {"schema_version": 1, "key": "k", "seen": {"result_contains": ["r2"]}, "supports": ["v"]}
    with pytest.raises(eng_rules.RulePolicyRequired):
        eng_rules.check("link", v1, run([{**state(1, "release-1", "r2"), "error": "tool_error"}]))
    assert eng_rules.check("link", copy.deepcopy(v1), run([state(1, "release-1", "r2")]))[0]
