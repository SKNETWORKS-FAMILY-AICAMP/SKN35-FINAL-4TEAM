"""Small dev-only integration smoke; no DB, external writes, GEPA, or held trials."""

# ruff: noqa: E402

import argparse
import importlib.util
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, snapshot, truth_judge_required, write
from review_dev_claims import plan
from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import Price, ProviderModel
from slotagent.engine.loop import Dependencies, run_agent, submitted_answer
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.eng_rules import RulePolicyRequired, check
from slotagent.grading.pack_claims import ground_claims
from slotagent.grading.pack_classify import classify

PACK = ROOT / "packs/it_ops/v0.2"
DEFAULT_TASKS = ["ISSUES_UNASSIGNED_OPEN-001", "DEPLOY_FAILURES_PERIOD-001", "DEPLOY_RECOVERY-001"]


def dev_tasks(execution, grading, codes):
    tasks = []
    for code in codes:
        matched = []
        for pack in (execution, grading):
            task = next(t for t in pack["tasks"] if t["code"] == code)
            template = next(t for t in pack["templates"] if t["code"] == task["template"])
            if template["split"] != "dev":
                raise ValueError("Both execution and grading tasks must be dev: " + code)
            matched.append(task)
        if matched[0]["template"] != matched[1]["template"]:
            raise ValueError("Task template changed between packs: " + code)
        tasks.append(tuple(matched))
    return tasks


def run(output, *, live=False):
    if output.exists():
        raise FileExistsError("Preserve previous results; choose a new --output path")
    pack = read(PACK / "pack.json")
    tasks = dev_tasks(pack, pack, DEFAULT_TASKS)
    snap = snapshot()
    snap["model"].update(name="gpt-5.4-mini", provider="openai", temperature=0)
    snap["runtime"].update(max_steps=12, timeout_sec=60, max_api_retries=0, max_output_tokens=600,
                          answer_tool=True, require_tool_call=True)
    report = {"started_at": datetime.now(UTC).isoformat(), "pack_hash": canonical_hash(pack),
              "config_snapshot": snap, "task_codes": DEFAULT_TASKS, "held_trials": 0,
              "purpose": "local_dev_integration_smoke_not_formal_model_comparison",
              "answer_transport": "submit_answer_required",
              "price_basis": "assumed_krw_per_1k_tokens_not_verified_invoice",
              "price": {"input": 1, "output": 4}, "estimated_budget_krw": 50,
              "max_model_calls": 36, "live": live, "rows": []}
    write(output, report)
    if not live:
        return report
    spec = importlib.util.spec_from_file_location("dev_smoke_server", PACK / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    adapter = ProviderModel()
    spent = Decimal(0)
    for task, grading_task in tasks:
        if spent >= 50:
            break
        data = server.PackData(task["code"])
        trace = run_agent(snap, task["prompt"], task["seed"], Dependencies(
            adapter, lambda name, args, timeout, data=data: json.dumps(data.call(name, args), ensure_ascii=False),
            price=Price(Decimal(1), Decimal(4)),
        ), prereg=read(ROOT / "contracts/examples/experiment.json")["prereg"],
            confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario")).trace
        conditions = []
        for condition in grading_task["conditions"]:
            try:
                passed, evidence = check(condition["kind"], condition["spec"], trace,
                                         **from_snapshot(snap, grading_task.get("confirmation")))
                undecided = None
            except RulePolicyRequired as exc:
                passed, evidence, undecided = None, {"span_seqs": []}, exc.code
            conditions.append(ConditionResult(answer_condition_id=condition["seq"], seq=condition["seq"],
                                               kind=condition["kind"], passed=passed, evidence=evidence,
                                               undecided=undecided,
                                               gate=checks.condition_gate(condition["kind"], condition["spec"])))
        forbidden = any(c.kind == "forbidden" and c.passed is False for c in conditions)
        item = GradeItem(0, 0, task["prompt"], trace, trace["run_outcome"], tuple(conditions),
                         False, forbidden, None, {}, requires_truth_judge=truth_judge_required(grading_task),
                         answer_tool=bool(snap["runtime"].get("answer_tool")))
        verdict = classify(None, item)
        mapping = plan(grading_task)
        diagnostics = ground_claims(trace, mapping["bindings"], snap["tools"])
        last_model = next((s for s in reversed(trace["spans"]) if s["kind"] == "llm"), {})
        calls = last_model.get("attributes", {}).get("tool_calls", [])
        submitted = (len(calls) == 1 and calls[0].get("function", {}).get("name") == "submit_answer"
                     and submitted_answer(calls[0]["function"].get("arguments")) == trace["final_answer"]
                     and trace["final_answer"] is not None)
        cost = sum(Decimal(s.get("attributes", {}).get("cost_krw", "0")) for s in trace["spans"] if s["kind"] == "llm")
        spent += cost
        report["rows"].append({"task_code": task["code"], "trace": trace,
                               "conditions": [asdict(c) for c in conditions], "verdict": asdict(verdict),
                               "claim_diagnostics": diagnostics, "diagnostics_change_grade": False,
                               "valid_submission": submitted,
                               "estimated_cost_krw": str(cost)})
        report["estimated_total_krw"] = str(spent)
        write(output, report)
        if trace["run_outcome"] == "env_error":
            break
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "tmp" / ("role2_dev_smoke_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".json"))
    args = parser.parse_args()
    result = run(args.output, live=args.live)
    print(json.dumps({"live": result["live"], "attempted_trials": len(result["rows"]),
                      "completed_trials": sum(r["trace"]["run_outcome"] == "completed" for r in result["rows"]),
                      "held_trials": 0, "output": str(args.output)}, ensure_ascii=True))
