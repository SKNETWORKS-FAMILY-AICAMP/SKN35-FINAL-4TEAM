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


def collection_absent(raw, expected, arguments):
    # Filters must not exclude the very record whose absence is being asserted.
    if any(key not in expected or _canonical(value) != _canonical(expected[key]) for key, value in arguments.items()):
        return False
    try:
        body = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        _json_quality(body)
    except (ValueError, TypeError, RecursionError):
        return False
    if isinstance(body, dict) and (body.get("ok") is False or body.get("status") in ("failed", "unknown", "blocked")):
        return False
    rows = body if isinstance(body, list) else body.get("items") if isinstance(body, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not set(expected) <= set(row) for row in rows):
        return False
    return not any(subset(row, expected) for row in rows)


def records(raw):
    """Only real JSON objects count; strings containing JSON are never traversed."""
    try:
        body = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        _json_quality(body)
    except (ValueError, TypeError, RecursionError):
        return []
    if isinstance(body, dict) and (body.get("ok") is False or body.get("status") in ("failed", "unknown", "blocked")):
        return []
    found, pending = [], [body]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if value.get("ok") is False or value.get("status") in ("failed", "unknown", "blocked"):
                continue
            found.append(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return found


def check_json_link(seen, tools, writes, tool_access, complete, confirmation):
    limit = None
    if "before" in seen:
        marks, pending = _calls(tools, seen["before"], writes, tool_access, complete, confirmation)
        _raise_pending(pending)
        # First attempted business call, not last: a later retry cannot hide an early write.
        if not marks:
            return False, _evidence([], [])
        limit = min(s["seq"] for s in marks)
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
            if collection_absent(span.get("tool_result", ""), seen["absent_record"], span.get("tool_args", {})):
                return True, _evidence([span["seq"]], {"absent_record": seen["absent_record"]})
        elif any(subset(row, seen["record"]) for row in records(span.get("tool_result", ""))):
            return True, _evidence([span["seq"]], seen["record"])
    return False, _evidence([], [])
