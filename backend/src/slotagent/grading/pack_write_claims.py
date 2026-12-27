"""Opt-in review of agent-authored prose in applied writes, never observation evidence."""

import json

TEXT_FIELDS = frozenset({"title", "body", "text", "message", "content", "description"})
MAX_CLAIMS = 128
MAX_CHARACTERS = 65536


def _pointer(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def applied_write_claims(trace):
    """Engine intent payloads are review units, not code-derived assertions/verdicts.

    Unknown application and missing/ambiguous metadata remain coverage issues.
    get_write_result can resolve a unique earlier write_ref.
    """
    spans = {}
    issues, excluded, claims = [], [], []
    for span in trace.get("spans", []):
        if span.get("seq") in spans:
            issues.append("duplicate_span_seq")
        spans[span.get("seq")] = span
    intents = trace.get("write_intents", [])
    intent_seqs = [intent.get("span_seq") for intent in intents]
    if len(set(intent_seqs)) != len(intent_seqs):
        issues.append("duplicate_write_intent")
    for span in spans.values():
        attrs = span.get("attributes") or {}
        if (span.get("kind") == "tool" and (attrs.get("access") == "write" or "write_status" in attrs)
                and span.get("seq") not in intent_seqs
                and attrs.get("write_status") != "blocked"):
            issues.append(f"write_intent_missing:{span.get('seq')}")
    refs = {}
    for intent in intents:
        span = spans.get(intent.get("span_seq"), {})
        ref = (span.get("attributes") or {}).get("write_ref")
        if ref:
            refs[ref] = refs.get(ref, 0) + 1
    characters = 0

    def add_text(value, path, seq, name):
        nonlocal characters
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = path + "/" + _pointer(key)
                if key in TEXT_FIELDS and isinstance(child, str) and child.strip():
                    if len(claims) >= MAX_CLAIMS or characters + len(child) > MAX_CHARACTERS:
                        issues.append(f"write_content_limit:{seq}:{child_path}")
                    else:
                        claims.append({"source": "applied_write", "span_seq": seq, "tool_name": name,
                                       "path": child_path, "value": child})
                        characters += len(child)
                else:
                    add_text(child, child_path, seq, name)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                add_text(child, path + "/" + str(index), seq, name)

    for index, intent in enumerate(intents):
        seq, name = intent.get("span_seq"), intent.get("tool_name")
        span = spans.get(seq)
        if not span or span.get("kind") != "tool" or span.get("name") != name:
            issues.append(f"write_span_mismatch:{seq}")
            continue
        attrs = span.get("attributes") or {}
        status, applied = attrs.get("write_status"), attrs.get("write_applied")
        if status == "blocked" or span.get("error") == "agent_invalid_tool_call":
            if applied is True:
                issues.append(f"write_application_conflict:{seq}")
            excluded.append({"span_seq": seq, "reason": "blocked_or_invalid"})
            continue
        if status not in {"ok", "failed", "unknown"} or type(applied) is not bool:
            issues.append(f"write_status_missing:{seq}")
            continue
        ref = attrs.get("write_ref")
        resolutions = []
        if ref and refs[ref] == 1:
            for check in trace.get("spans", []):
                if (check.get("kind") != "tool" or check.get("name") != "get_write_result"
                        or check.get("seq", 0) <= seq or check.get("error")
                        or check.get("tool_args", {}).get("write_ref") != ref):
                    continue
                try:
                    result = json.loads(check.get("tool_result", ""))
                except (ValueError, TypeError):
                    continue
                if (isinstance(result, dict) and result.get("ok") is not False and result.get("write_ref") == ref
                        and result.get("status") in {"applied", "not_applied"}):
                    resolutions.append(result["status"])
        if len(set(resolutions)) > 1 or (applied and "not_applied" in resolutions):
            issues.append(f"write_application_conflict:{seq}")
        if not applied and "applied" not in resolutions:
            if status == "unknown" and not resolutions:
                issues.append(f"write_application_unknown:{seq}")
            excluded.append({"span_seq": seq, "reason": "not_confirmed_applied"})
            continue
        payload = intent.get("payload")
        if (not isinstance(payload, dict)
                or json.dumps(payload, sort_keys=True, ensure_ascii=False) != json.dumps(span.get("tool_args"), sort_keys=True, ensure_ascii=False)):
            issues.append(f"write_payload_mismatch:{seq}")
            continue
        add_text(payload, f"/write_intents/{index}/payload", seq, name)
    return {"claims": claims, "coverage_issues": sorted(set(issues)), "excluded_writes": excluded}
