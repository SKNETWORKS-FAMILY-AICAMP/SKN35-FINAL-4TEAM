"""① link v3: 부재 근거의 조회 범위와 업무 status 값."""

import json

import pytest

from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_json_evidence import collection_absent
from slotagent.grading.eng_rules import check

TARGET = {"resource_id": "r-search"}
PAGE1 = {"items": [{"resource_id": "r-1"}], "next_cursor": "1"}
LAST = {"items": [], "next_cursor": None}


def link(seen, *calls, name="slack_search"):
    """calls = (인자, 응답[, span 추가 칸])."""
    spans = [{"seq": 2 * i + 1, "kind": "tool", "name": name, "started_at": "2026-12-16T00:00:00Z", "duration_sec": 0,
              "tool_args": args, "tool_result": json.dumps(result), **(extra[0] if extra else {})}
             for i, (args, result, *extra) in enumerate(calls)]
    spec = {"schema_version": 3, "gate": True, "key": "k", "supports": [], "seen": seen}
    trace = {"schema_version": 1, "run_outcome": "completed", "final_answer": "{}", "spans": spans, "write_intents": [],
             "usage": {"in_tokens": 0, "out_tokens": 0, "llm_sec": 0, "tool_sec": 0, "wait_sec": 0, "api_retries": 0}}
    tools = [{"name": name, "access": "read", "capabilities": ["slack.search.read"]}]
    return check("link", spec, trace, **from_tools(tools, None))


def absent(*calls):
    return link({"absent_record": TARGET, "call": {"capability": "slack.search.read"}}, *calls)


@pytest.mark.parametrize("args,expected", [
    ({"query": "r-search"}, True), ({"query": "R-Search"}, True), ({"query": "search"}, True),
    ({"query": "r-search 담당자"}, False), ({"query": "r-other"}, False), ({"owner": "r-search"}, False),
])
def test_search_text_counts_only_when_it_cannot_hide_the_target(args, expected):
    assert collection_absent(json.dumps(LAST), TARGET, args) is expected


@pytest.mark.parametrize("calls,expected", [
    ([({}, PAGE1)], False),                                                      # 첫 쪽만 봄
    ([({}, PAGE1), ({"cursor": "1"}, LAST)], True),                              # 끝까지 봄
    ([({"cursor": "1"}, LAST)], False),                                          # 마지막 쪽만 봄
    ([({}, {**PAGE1, "items": [TARGET]}), ({"cursor": "1"}, LAST)], False),      # 첫 쪽에 대상이 있음
    ([({}, PAGE1), ({"cursor": "2"}, LAST)], False),                             # 쪽을 건너뜀
    ([({"query": "r-search"}, PAGE1), ({"cursor": "1"}, LAST)], False),          # 다른 조회의 다음 쪽
    ([({}, PAGE1), ({"cursor": "1"}, {"ok": False}, {"error": "tool_error"}), ({"cursor": "1"}, LAST)], True),
    ([({}, {**LAST, "unavailable_channels": ["C-9"]})], False),                  # 못 본 채널이 있음
    ([({}, {**LAST, "unavailable_channels": []})], True),
])
def test_absence_needs_the_whole_listing(calls, expected):
    assert absent(*calls)[0] is expected


def test_paged_absence_points_to_every_page():
    assert absent(({}, PAGE1), ({"cursor": "1"}, LAST))[1]["span_seqs"] == [1, 3]


@pytest.mark.parametrize("result,expected", [
    ([{"run_id": 7, "status": "failed"}], True),                  # 실패한 배포 기록도 정상 조회 결과
    ({"run_id": 7, "status": "unknown"}, True),
    ({"ok": False, "run_id": 7}, False),
    ({"fake": True, "status": "blocked", "run_id": 7}, False),    # 엔진이 막은 쓰기 응답
    ({"write_ref": "w1", "status": "unknown", "run_id": 7}, False),
])
def test_business_status_is_data_but_engine_write_status_is_not(result, expected):
    assert link({"record": {"run_id": 7}}, ({}, result))[0] is expected


@pytest.mark.parametrize("body,expected", [
    ({"items": [{"channel": "C-1"}]}, True),
    ({"context": {"channels": ["C-2", "C-1"]}}, True),
    ({"context": {"channels": ["C-10"]}}, False),
    ({"text": '인용 {"channel":"C-1"}'}, False),
    ({"unrelated": ["C-1"]}, False),
    ({"ok": False, "channels": ["C-1"]}, False),
    ({"context": {"channels": [1]}}, False),
])
def test_opt_in_record_alternatives_preserve_structure(body, expected):
    seen = {"record_any_of": [{"channel": "C-1"}, {"channels": ["C-1"]}],
            "tool_access": "read", "call": {"capability": "slack.search.read"}}
    assert link(seen, ({}, body))[0] is expected


def test_record_alternatives_do_not_join_fields_from_different_objects():
    seen = {"record_any_of": [{"service": "svc", "channels": ["C-1"]}]}
    assert link(seen, ({}, {"items": [{"service": "svc"}, {"channels": ["C-1"]}]}))[0] is False


@pytest.mark.parametrize("seen", [
    {"record_any_of": []},
    {"record_any_of": [{}]},
    {"record": {"x": 1}, "record_any_of": [{"x": 1}]},
    {"absent_record": {"x": 1}, "record_any_of": [{"x": 1}]},
    {"record": {"x": 1}, "absent_record": {"x": 1}},
    {"absent_record": {"x": 1}},
])
def test_invalid_alternative_specs_are_rejected(seen):
    from slotagent.common.contracts import ContractError

    with pytest.raises(ContractError):
        link(seen, ({}, {"x": 1}))
