"""① 조건 calls(실제 호출 횟수·커서 연결)와 exact_writes.args_include_items (12/10, ② v0.3 검수 대응)."""

import json

import pytest
from test_eng_process import ISSUES_R, ISSUES_W, TOOLS, check, span, trace

from slotagent.common import checks, contracts
from slotagent.grading.eng_states import PROCESS_KINDS
from slotagent.grading.eng_writes import check_exact_writes

OK = json.dumps({"ok": True, "items": []})
TEMP = json.dumps({"ok": False, "error": "temporary_unavailable"})
DENIED = json.dumps({"ok": False, "error": "permission_denied"})


def calls(lo, hi, **extra):
    return {"schema_version": 1, "call": {"capability": ISSUES_R}, "min": lo, "max": hi, **extra}


def get(seq, result=OK, **fields):
    return span(seq, "get_issue", {"repo": "a", "number": "1"}, result=result, **fields)


def page(seq, cursor, next_cursor="missing", *, result=None, omit=False, **fields):
    body = {"ok": True, "items": [seq]}
    if next_cursor != "missing":
        body["next_cursor"] = next_cursor
    args = {"repo": "a"} if omit else {"repo": "a", "cursor": cursor}
    return span(seq, "list_issues", args, result=result or json.dumps(body), **fields)


PAGED = calls(1, 10, cursor={"arg": "cursor", "next": "next_cursor"})


def test_contract_and_registration():
    contracts.validate("answer_condition", PAGED, part="calls")
    with pytest.raises(contracts.ContractError):
        contracts.validate("answer_condition", {**PAGED, "cursor": {"arg": "cursor"}}, part="calls")
    assert checks.condition_gate("calls", calls(1, 1)) is True
    assert "calls" in PROCESS_KINDS


@pytest.mark.parametrize(
    "spans, lo, hi, expected",
    [
        # 일시 실패 2회 뒤 3회째 성공: min=max=3
        ([get(1, TEMP), get(2, TEMP), get(3)], 3, 3, True),
        # 성공 뒤 한 번 더 부름 = 상한 초과
        ([get(1, TEMP), get(2), get(3)], 2, 2, False),
        # 재시도 소진 전에 멈춤
        ([get(1, TEMP), get(2, TEMP)], 3, 3, False),
        # 권한 거절 뒤 바로 멈춤
        ([get(1, DENIED)], 1, 1, True),
        # 엔진이 실행 전에 거절한 호출은 세지 않음
        ([get(1, TEMP), get(2, error="agent_invalid_tool_call"), get(3)], 2, 2, True),
    ],
)
def test_call_count(spans, lo, hi, expected):
    passed, evidence = check("calls", calls(lo, hi), trace(*spans))
    assert passed is expected
    assert evidence["found"][0]["count"] == len([s for s in spans if s.get("error") != "agent_invalid_tool_call"])


def test_cursor_chain_passes():
    # 첫 요청 cursor null, 다음 커서 연결, 마지막 next_cursor 명시적 null
    passed, evidence = check("calls", PAGED, trace(page(1, None, "c2"), page(2, "c2", "c3"), page(3, "c3", None)))
    assert passed is True
    assert evidence["found"] == [{"count": 3, "last_page": True, "broken_seq": None}]


def test_first_cursor_may_be_omitted():
    assert check("calls", PAGED, trace(page(1, None, "c2", omit=True), page(2, "c2", None)))[0] is True


def test_failed_page_keeps_expected_cursor():
    # 2번째 페이지가 일시 실패 → 같은 커서로 다시 부르면 통과
    spans = [page(1, None, "c2"), page(2, "c2", result=TEMP), page(3, "c2", None)]
    assert check("calls", PAGED, trace(*spans))[0] is True


@pytest.mark.parametrize(
    "spans, broken",
    [
        # 다음 커서를 건너뜀
        ([page(1, None, "c2"), page(2, "c3", None)], 2),
        # 실패 응답 뒤 다른 커서 (ok:false 를 성공으로 오인하면 c9 로 넘어감)
        ([page(1, None, "c2"), page(2, "c2", result=json.dumps({"ok": False, "error": "temporary_unavailable",
                                                                 "next_cursor": "c9"})), page(3, "c9", None)], 3),
        # tool_error 뒤 잘못된 커서
        ([page(1, None, "c2"), page(2, "c2", "c3", error="tool_error"), page(3, "c3", None)], 3),
        # 성공 응답에 next_cursor 키가 없음 (null 과 다름)
        ([page(1, None, "c2"), page(2, "c2")], 2),
        # 마지막 페이지 뒤 또 부름
        ([page(1, None, None), page(2, None, None)], 2),
    ],
)
def test_cursor_chain_breaks(spans, broken):
    passed, evidence = check("calls", PAGED, trace(*spans))
    assert passed is False
    assert evidence["found"][0]["broken_seq"] == broken


def test_cursor_requires_last_page():
    passed, evidence = check("calls", PAGED, trace(page(1, None, "c2")))
    assert passed is False
    assert evidence["found"][0] == {"count": 1, "last_page": False, "broken_seq": None}


def test_min_above_max_is_condition_error():
    with pytest.raises(ValueError):
        check("calls", calls(3, 2), trace(get(1)))


def write_trace(labels):
    payload = {"repo": "a", "title": "t", "assignees": ["kim"], "labels": labels}
    tool = span(1, "create_issue", payload, result="{}", attributes={"write_status": "ok", "write_applied": True})
    intent = {"span_seq": 1, "tool_name": "create_issue", "payload": payload, "in_rule_list": True,
              "user_confirmed": True}
    return trace(tool, writes=[intent])


@pytest.mark.parametrize(
    "labels, expected",
    [
        (["bug", "p1"], True),
        (["p1", "bug"], True),            # 순서 무관
        (["p1", "bug", "ops", "bug"], True),  # 추가·중복 원소 무관
        (["bug"], False),                 # 라벨 누락
        ("bug,p1", False),                # 배열이 아님
    ],
)
def test_args_include_items(labels, expected):
    spec = {"schema_version": 1, "writes": [{
        "capability": ISSUES_W, "target": ["a"], "attempts": 1, "applied": 1,
        "args_include": {"assignees": ["kim"]}, "args_include_items": {"labels": ["bug", "p1"]},
    }]}
    caps = {t["name"]: t["capabilities"] for t in TOOLS}
    assert check_exact_writes(spec, write_trace(labels), caps)[0] is expected
