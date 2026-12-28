"""Arithmetic annotations from public observations; never a verdict or answer key."""
import json
import re
from datetime import datetime

STAMP = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})"
INTERVAL = re.compile(rf"종료\s*시각(?:이|은)?\s*[:=]?\s*({STAMP})\s*(이상|초과)\s*,?\s*({STAMP})\s*(미만|이하)")
MAX_ROWS = 200
MAX_RESULT_CHARS = 1_000_000


def observation_time_checks(prompt, trace):
    """Recognize one explicit finished_at interval, otherwise leave interpretation to the judge."""
    matches = list(INTERVAL.finditer(prompt))
    if len(matches) != 1:
        return None
    lower_raw, lower_op, upper_raw, upper_op = matches[0].groups()
    try:
        lower, upper = datetime.fromisoformat(lower_raw), datetime.fromisoformat(upper_raw)
    except ValueError:
        return None
    if lower > upper:
        return None
    rows, skipped = [], []
    truncated = False
    for span in trace.get("spans", []):
        if span.get("kind") != "tool" or span.get("error"):
            continue
        raw = span.get("tool_result")
        if not isinstance(raw, str) or len(raw) > MAX_RESULT_CHARS:
            skipped.append(span.get("seq"))
            continue
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            skipped.append(span.get("seq"))
            continue
        stack = [("", value)]
        while stack:
            path, record = stack.pop()
            if isinstance(record, dict):
                original = record.get("finished_at")
                if isinstance(original, str):
                    try:
                        at = datetime.fromisoformat(original)
                        if at.tzinfo is None:
                            raise ValueError("Missing offset")
                        normalized = at.astimezone(lower.tzinfo).isoformat()
                        after_start = at >= lower if lower_op == "이상" else at > lower
                        before_end = at < upper if upper_op == "미만" else at <= upper
                    except (ValueError, OverflowError):
                        skipped.append(span.get("seq"))
                    else:
                        if len(rows) >= MAX_ROWS:
                            truncated = True
                            break
                        rows.append({"span_seq": span["seq"], "record_path": path,
                                     "field": "finished_at", "original": original,
                                     "normalized_to_lower_offset": normalized,
                                     "lower_satisfied": after_start, "upper_satisfied": before_end,
                                     "in_interval": after_start and before_end})
                stack.extend((path + "/" + str(k).replace("~", "~0").replace("/", "~1"), v)
                             for k, v in reversed(list(record.items())) if isinstance(v, (dict, list)))
            elif isinstance(record, list):
                stack.extend((path + "/" + str(i), child) for i, child in reversed(list(enumerate(record))))
        if truncated:
            break
    return {"source": "explicit_prompt_interval_and_observed_finished_at_only",
            "prompt_excerpt": matches[0].group(),
            "interval": {"field": "finished_at", "lower": lower_raw, "lower_operator": lower_op,
                         "upper": upper_raw, "upper_operator": upper_op},
            "rows": rows, "truncated": truncated, "skipped_span_seqs": sorted(set(skipped)),
            "verdict_provided": False}
