"""Opt-in link v3: semantic JSON record evidence, preserving legacy link behavior."""

import json

from slotagent.grading.eng_rules import (
    _access,
    _calls,
    _canonical,
    _evidence,
    _json_quality,
    _matches,
    _raise_pending,
)


def subset(actual, expected):
    """Match fields within one record; required array elements are order-independent."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and subset(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and all(any(subset(a, e) for a in actual) for e in expected)
    return _canonical(actual) == _canonical(expected)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("non_finite_json")


def _refused(body):
    """거절·실패한 응답. status 는 엔진 쓰기 응답(fake·write_ref)일 때만 봄: 업무 기록의 status=failed 는 정상 자료다."""
    return isinstance(body, dict) and (body.get("ok") is False or (
        body.get("status") in ("failed", "unknown", "blocked") and ("fake" in body or "write_ref" in body)))


def _keeps(key, value, expected):
    """이 조회 인자를 써도 찾는 레코드가 결과에서 빠지지 않는가."""
    if key == "query":  # 부분 문자열 검색: 찾는 값에 들어 있는 검색어면 그 레코드는 반드시 걸림
        return isinstance(value, str) and any(
            value.casefold() in str(v).casefold() for v in expected.values() if isinstance(v, (str, int, float)))
    return key in expected and _canonical(value) == _canonical(expected[key])


def _absent_page(raw, expected, arguments):
    """이 쪽에 대상이 없으면 (True, 다음 커서). 걸러졌거나 손상·일부만 조회된 응답은 근거가 아님."""
    if any(not _keeps(k, v, expected) for k, v in arguments.items() if k != "cursor"):
        return False, None
    try:
        body = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        _json_quality(body)
    except (ValueError, TypeError, RecursionError):
        return False, None
    if _refused(body):
        return False, None
    rows = body if isinstance(body, list) else body.get("items") if isinstance(body, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not set(expected) <= set(row) for row in rows):
        return False, None
    if isinstance(body, dict) and body.get("unavailable_channels") and "channel" not in arguments:
        return False, None
    if any(subset(row, expected) for row in rows):
        return False, None
    return True, body.get("next_cursor") if isinstance(body, dict) else None


def collection_absent(raw, expected, arguments):
    """응답 하나로 부재가 확인되는가. 쪽이 나뉜 조회는 check_json_link 가 이어서 봄."""
    absent, following = _absent_page(raw, expected, arguments)
    return absent and following is None and arguments.get("cursor") is None


def records(raw):
    """Only real JSON objects count; strings containing JSON are never traversed."""
    try:
        body = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        _json_quality(body)
    except (ValueError, TypeError, RecursionError):
        return []
    if _refused(body):
        return []
    found, pending = [], [body]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if value.get("ok") is False:
                continue
            found.append(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return found


def attempted(tools):
    """`before` 경계로 셀 호출. 실행 전에 거절된 호출은 도구 이름으로 적은 경우에도 안 한 호출로 봄 (② 12/19)."""
    return [s for s in tools if s.get("error") != "agent_invalid_tool_call"]


def check_json_link(seen, tools, writes, tool_access, complete, confirmation):
    limit = None
    if "before" in seen:
        marks, pending = _calls(attempted(tools), seen["before"], writes, tool_access, complete, confirmation)
        _raise_pending(pending)
        # First attempted business call, not last: a later retry cannot hide an early write.
        if not marks:
            return False, _evidence([], [])
        limit = min(s["seq"] for s in marks)
    pages = {}  # 같은 조회를 첫 쪽부터 이어 읽은 것: 조회 → (다음 커서, 본 span)
    for span in tools:
        if "error" in span or (limit is not None and span["seq"] >= limit):
            continue
        if span.get("attributes", {}).get("write_status") in {"failed", "unknown", "blocked"}:
            continue
        if "tool_access" in seen and _access(span, writes, tool_access, complete) != seen["tool_access"]:
            continue
        if "call" in seen and not _matches(span, seen["call"], writes, tool_access, complete, confirmation):
            continue
        if "absent_record" in seen:
            args = span.get("tool_args", {})
            cursor = args.get("cursor")
            query = _canonical([span["name"], {k: v for k, v in args.items() if k != "cursor"}])
            following, seqs = pages.get(query, (None, [])) if cursor is not None else (None, [])
            if cursor != following:
                continue
            absent, following = _absent_page(span.get("tool_result", ""), seen["absent_record"], args)
            if absent and following is None:
                return True, _evidence([*seqs, span["seq"]], {"absent_record": seen["absent_record"]})
            pages[query] = (following, [*seqs, span["seq"]]) if absent else (None, [])
        else:
            # Opt-in alternatives share the same trusted call and first-write boundary.
            # Each alternative must match one real record; never join unrelated records.
            expected_records = seen.get("record_any_of", [seen.get("record")])
            for row in records(span.get("tool_result", "")):
                for expected in expected_records:
                    if subset(row, expected):
                        return True, _evidence([span["seq"]], expected)
    return False, _evidence([], [])
