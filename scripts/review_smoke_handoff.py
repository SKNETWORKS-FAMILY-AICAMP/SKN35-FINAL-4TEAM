"""Read supplied dev smoke JSON as data; no model calls, DB, or supplied script execution."""

# ruff: noqa: E402
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, write
from slotagent.grading.pack_judge import parse


def audit(source, pack):
    data = read(source)
    tasks = {t["code"]: t for t in pack["tasks"]}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    rows = data["rows"]
    codes = [r["task_code"] for r in rows]
    if len(codes) != len(set(codes)) or any(splits[tasks[c]["template"]] != "dev" for c in codes):
        raise ValueError("Expected unique dev tasks only")
    errors = []
    for v in data.get("votes", []):
        try:
            parse(v["raw"], v["question"])
        except (ValueError, KeyError, TypeError) as exc:
            errors.append({**v, "current_parse_error": type(exc).__name__})
    facts = []
    for row in rows:
        if not row["valid_submission"]:
            continue
        task = tasks[row["task_code"]]
        failed = {c["seq"] for c in row["conditions"] if c["passed"] is False and c.get("gate", True)}
        for condition in task["conditions"]:
            spec = condition["spec"]
            if condition["seq"] not in failed or spec.get("key") != "facts":
                continue
            answer = json.loads(row["trace"]["final_answer"])
            expected, actual = set(spec["expected"]), set(answer["facts"])
            facts.append({"task_code": task["code"], "missing": sorted(expected - actual),
                          "extra": sorted(actual - expected), "facts_only_failure": failed == {condition["seq"]}})
    metrics = next(r for r in rows if r["task_code"] == "ERROR_COUNTS_BEFORE_AFTER-001")
    return {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "trials": len(rows), "outcomes": dict(Counter(r["trace"]["run_outcome"] for r in rows)),
            "valid_submissions": sum(r["valid_submission"] for r in rows),
            "votes": len(data.get("votes", [])), "format_errors": errors,
            "facts_failures": facts,
            "recorded_tools": [t["name"] for t in data.get("config_snapshot", {}).get("tools", [])],
            "metrics_regression": {"task": tasks[metrics["task_code"]], "row": metrics},
            "limitations": ["current pack used for task/spec lookup; not an archived judge-run snapshot",
                            "no fresh judgment; saved scores unchanged; recorded snapshot is not wire input proof"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs=2, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Preserve previous audit")
    pack = read(ROOT / "packs/it_ops/v0.2/pack.json")
    write(args.output, {"reports": [audit(p, pack) for p in args.sources], "paid_calls": 0, "held_trials": 0})
