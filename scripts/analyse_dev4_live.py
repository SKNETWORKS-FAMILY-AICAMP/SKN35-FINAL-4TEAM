"""Offline evidence review; original live trials, pack and grades stay unchanged."""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import read, write
from slotagent.packs.loader import pack_content_hash


def expected_answer(task, materials):
    """Independently derive the answer from frozen material and scripted decisions."""
    data = materials[task["code"]]
    if task["template"] == "DEPLOY_RELEASE_LINK":
        repo = task["slot_values"]["repo"]
        valid = [r for r in data["deployments"] if r["repo"] == repo and r["environment"] == "production" and r["status"] == "success"]
        latest = max(valid, key=lambda r: datetime.fromisoformat(r["finished_at"]))
        release = next((r for r in data["releases"] if r["repo"] == repo and r["sha"] == latest["sha"]), None)
        return {"status": "found" if release else "not_found", "release_tag": release["tag"] if release else ""}
    responses = {r["capability"]: r["decision"] for r in task["confirmation"]["responses"]}
    created = responses["github.issues.write"] == "approve"
    notified = created and responses["slack.messages.write"] == "approve"
    number = next(o["result"]["number"] for w in task["write_scenario"]["writes"] for o in w["outcomes"] if o["status"] == "ok")
    return {"status": "completed" if notified else "partial" if created else "declined",
            "completed_steps": int(created) + int(notified), "issue_number": str(number) if created else ""}


def analyse(output):
    output = Path(output)
    root = ROOT / "packs/it_ops/v0.4-rebuild-dev4"
    pack, plan = read(root / "pack.json"), read(output / "plan.json")
    assert pack_content_hash(pack) == plan["pack_content_hash"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    materials = read(root / "data/business_materials.json")
    rows, usage, models = [], Counter(), Counter()
    for brief in read(output / "results.json"):
        trial = read(output / brief["file"])
        trace, mode = trial["trace"], trial["candidate"]
        task = tasks[trial["task_code"]]
        expected = expected_answer(task, materials)
        try:
            answer = json.loads(trace["final_answer"])
        except (ValueError, TypeError):
            answer = None
        errors = [{"span": s["seq"], "name": s.get("name"), "error": s["error"]}
                  for s in trace["spans"] if s.get("error")]
        failed = [c["seq"] for c in task["conditions"] if trial["conditions"][str(c["seq"])] is False]
        provider_errors = [c["error"] for c in trial["model_calls"] if c.get("error")]
        known = [c for c in trial["model_calls"] if c.get("usage_known")]
        for call in known:
            models[call["model"]] += 1
            for key in ("in_tokens", "out_tokens"):
                usage[key] += call[key]
        usage["provider_calls"] += len(trial["model_calls"])
        match = answer == expected
        if provider_errors:
            cause = "environment_or_provider_requires_review"
        elif trial["rule_success"] and trial["protocol_success"] and match:
            cause = "no_failure"
        elif match and failed:
            cause = "correct_answer_but_missing_or_invalid_execution_evidence_requires_review"
        elif not trial["protocol_success"] and match:
            cause = "agent_submission_protocol"
        else:
            cause = "agent_execution_candidate_requires_evidence_review"
        rows.append({"task_code": task["code"], "candidate": mode, "file": brief["file"],
                     "expected_answer": expected, "actual_answer": answer, "answer_matches_materials": match,
                     "rule_success": trial["rule_success"], "protocol_success": trial["protocol_success"],
                     "failed_conditions": failed, "errors": errors, "provider_errors": provider_errors,
                     "initial_attribution": cause, "model_calls": len(trial["model_calls"]),
                     "input_tokens": sum(c["in_tokens"] for c in known),
                     "output_tokens": sum(c["out_tokens"] for c in known),
                     "handoff_count": len(trial["handoffs"]),
                     "observable_checks_pass": bool(match and trial["rule_success"] and trial["protocol_success"]),
                     "original_final_success": trial["success"],
                     "review_scope": "Frozen material answer reconciliation and existing execution gates; independent team review pending"})
    report = {"pack_content_hash": plan["pack_content_hash"], "trials": len(rows), "models": dict(models),
              "usage": dict(usage), "cost_krw": None, "cost_reason": "No price supplied; token usage only",
              "summary": {mode: {"trials": sum(r["candidate"] == mode for r in rows),
                                  "observable_pass": sum(r["candidate"] == mode and r["observable_checks_pass"] for r in rows),
                                  "provider_calls": sum(r["model_calls"] for r in rows if r["candidate"] == mode),
                                  "input_tokens": sum(r["input_tokens"] for r in rows if r["candidate"] == mode),
                                  "output_tokens": sum(r["output_tokens"] for r in rows if r["candidate"] == mode)}
                          for mode in ("single", "multi")},
              "rows": rows, "limitations": ["One repetition per task; no structure ranking", "Fake write environment",
                  "Original success nulls and truth-review requirements preserved", "Collaboration requires separate public-evidence review"]}
    write(output / "analysis.json", report)
    print(json.dumps({k: report[k] for k in ("trials", "models", "usage", "summary")}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    analyse(parser.parse_args().output)
