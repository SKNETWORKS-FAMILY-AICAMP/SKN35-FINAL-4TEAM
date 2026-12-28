"""Audit supplied judge responses and replay saved verdict/rule combinations; no API or DB."""

# ruff: noqa: E402

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, write
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, Verdict
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import parse


def replay(case, settings):
    conditions = tuple(ConditionResult(answer_condition_id=c[0], seq=c[0], kind=c[1], passed=c[2],
                                       undecided=c[3], gate=c[4]) for c in case["conditions"])
    item = GradeItem(0, case["trial_id"], "", {"spans": case["error_spans"], "final_answer": case["answer"]},
                     case["outcome"], conditions, False,
                     any(c.kind == "forbidden" and c.passed is False for c in conditions), "saved", settings)
    # Saved judgment is input data, not a fresh model judgment or a reconstructed full trace.
    saved = Verdict(**case["judge_verdict"]) if case["judge_verdict"] else None
    with patch("slotagent.grading.pack_classify.judge", return_value=saved):
        return json.loads(json.dumps(asdict(classify(None, item))))


def build(source, regraded):
    original, result = read(source), read(regraded)
    trials = {int(t["trial_id"]): t for t in original["trials"]}
    items = {g["trial_id"]: g for g in original["grade_items"]}
    ids = [t["trial_id"] for t in result["trials"]]
    if len(trials) != len(original["trials"]) or len(items) != len(original["grade_items"]) or len(set(ids)) != len(ids):
        raise ValueError("Duplicate trial identifiers")
    if set(ids) != set(trials) or set(ids) != set(items):
        raise ValueError("Source and regrade trial identifiers differ")
    errors, rows = [], []
    count = 0
    for trial in result["trials"]:
        tid = trial["trial_id"]
        src = trials[tid]
        if (src["code"], src["label"]) != (trial["code"], trial["label"]):
            raise ValueError("Source and regrade trial identity differs")
        for vote in trial["votes"]:
            count += 1
            try:
                parse(vote["raw"], vote["question"])
            except (ValueError, KeyError, TypeError) as exc:
                raw = json.loads(vote["raw"])
                errors.append({"trial_id": tid, "code": trial["code"], "question": vote["question"],
                               "vote_no": vote["vote_no"], "raw": vote["raw"],
                               "invalid_result_class": raw.get("result_class"), "parse_error": type(exc).__name__})
        case = {"trial_id": tid, "code": src["code"], "label": src["label"], "outcome": src["outcome"],
                "answer": None if src["answer"] == "None" else src["answer"], "conditions": items[tid]["conditions"],
                "error_spans": [{"kind": s[3], "error": s[7]} for s in original["spans"]
                                if s[:2] == [src["code"], src["label"]] and s[7] != "None"],
                "judge_verdict": trial["judge_verdict"], "recorded_final": trial["final"]}
        final = replay(case, result["settings"])
        rows.append({**case, "replayed_final": final, "matches_recorded": final == trial["final"]})
    blocked = [r for r in rows if "rule_undecidable" in r["recorded_final"].get("fail_tags", [])]
    return {"date": "2026-12-03", "kind": "saved_judge_and_rule_replay_not_full_execution_or_rejudgment",
            "source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, regraded)},
            "settings": result["settings"], "model_api_calls": 0, "database_modified": False,
            "summary": {"trials": len(rows), "votes": count, "invalid_votes": len(errors),
                        "invalid_by_question": dict(Counter(e["question"] for e in errors)),
                        "invalid_by_result_class": dict(Counter(e["invalid_result_class"] for e in errors)),
                        "recorded_final_matches": sum(r["matches_recorded"] for r in rows),
                        "rule_undecidable_trials": len(blocked),
                        "blocked_rule_reasons": dict(Counter(c[3] for r in blocked for c in r["conditions"] if c[2] is None)),
                        "blocked_answer_forms": dict(Counter("code_fence" if (r["answer"] or "").lstrip().startswith("```")
                                                             else "other_text" for r in blocked))},
            "invalid_votes": errors, "trials": rows,
            "limits": ["Recorded conditions and judgments are replayed; rules are not recomputed from missing evidence.",
                       "Original span timing, attributes, model outputs and condition evidence are missing.",
                       "Old answers, saved votes and grades are not repaired or replaced.",
                       "No success claim about the new judge prompts follows from replaying old raw responses."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--regraded", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/role2_judge_handoff_1203.json")
    args = parser.parse_args()
    report = build(args.source, args.regraded)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, report)
    print(json.dumps(report["summary"], ensure_ascii=True))
