"""Small dev-only integration smoke; no DB, external writes, GEPA, or held trials."""

# ruff: noqa: E402

import argparse
import hashlib
import importlib.util
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, snapshot, truth_judge_required, write
from review_dev_claims import plan

from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import Price, ProviderModel
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine.loop import Dependencies, ToolExecutionError, run_agent, submitted_answer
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


class SmokeBudgetReached(RuntimeError):
    pass


def run(output, *, live=False, task_codes=None, max_steps=12, budget_krw=50):
    if output.exists():
        raise FileExistsError("Preserve previous results; choose a new --output path")
    pack = read(PACK / "pack.json")
    codes = DEFAULT_TASKS if task_codes is None else task_codes
    if not codes or len(codes) != len(set(codes)):
        raise ValueError("Expected unique nonempty dev task codes")
    budget = Decimal(str(budget_krw))
    if not budget.is_finite() or budget <= 0 or type(max_steps) is not int or not 1 <= max_steps <= 30:
        raise ValueError("Expected positive finite budget and max_steps 1..30")
    tasks = dev_tasks(pack, pack, codes)
    snap = snapshot()
    snap["model"].update(name="gpt-5.4-mini", provider="openai", temperature=0)
    snap["runtime"].update(max_steps=max_steps, timeout_sec=60, max_api_retries=0, max_output_tokens=600,
                          answer_tool=True, require_tool_call=True)
    report = {"started_at": datetime.now(UTC).isoformat(), "pack_hash": canonical_hash(pack),
              "config_snapshot": snap, "task_codes": codes, "held_trials": 0,
              "purpose": "local_dev_integration_smoke_not_formal_model_comparison",
              "answer_transport": "submit_answer_required",
              "price_basis": "assumed_krw_per_1k_tokens_not_verified_invoice",
              "price": {"input": 1, "output": 4}, "estimated_budget_krw": str(budget),
              "max_model_calls": len(tasks)*max_steps, "live": live, "rows": [], "model_calls": [],
              "harness_version": HARNESS_VERSION,
              "transport": "in_process_packdata_not_docker_or_stdio",
              "source_sha256": {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in [
                  "backend/src/slotagent/engine/loop.py", "backend/src/slotagent/engine/write_proxy.py",
                  "packs/it_ops/v0.2/practice/server.py", "packs/it_ops/v0.2/practice/servers.json",
                  "packs/it_ops/v0.2/reference/runtime.py", "packs/it_ops/v0.2/practice/instructions.txt"]}}
    write(output, report)
    if not live:
        return report
    spec = importlib.util.spec_from_file_location("dev_smoke_server", PACK / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    adapter = ProviderModel()
    spent = Decimal(0)
    price = Price(Decimal(1), Decimal(4))

    def bounded_chat(**request):
        nonlocal spent
        upper_input = len(json.dumps({k:request[k] for k in ("messages", "tools")}, ensure_ascii=False).encode())+1024
        upper_cost = price.calculate(upper_input, request["max_tokens"])
        if spent+upper_cost > budget or len(report["model_calls"]) >= report["max_model_calls"]:
            raise SmokeBudgetReached
        reply = adapter.chat(**request)
        spent += reply.cost_krw
        report["model_calls"].append({"task_code": task["code"], "reply": reply.message(),
                                      "in_tokens":reply.in_tokens,"out_tokens":reply.out_tokens,
                                      "estimated_cost_krw":str(reply.cost_krw)})
        report["estimated_total_krw"] = str(spent)
        write(output, report)
        return reply

    for task, grading_task in tasks:
        data = server.PackData(task["code"])
        report["in_progress_task"] = task["code"]

        def call_read(name, args, timeout, data=data):
            response = server.call_result(data, name, args)
            text = response.content[0].text
            if response.is_error:
                raise ToolExecutionError(text)
            return text

        try:
            trace = run_agent(snap, task["prompt"], task["seed"], Dependencies(
                SimpleNamespace(chat=bounded_chat), call_read, price=price,
            ), prereg=read(ROOT / "contracts/examples/experiment.json")["prereg"],
                confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario")).trace
        except SmokeBudgetReached:
            report["stop_reason"] = "budget_or_call_limit"
            write(output, report)
            return report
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
        report["rows"].append({"task_code": task["code"], "trace": trace,
                               "conditions": [asdict(c) for c in conditions], "verdict": asdict(verdict),
                               "claim_diagnostics": diagnostics, "diagnostics_change_grade": False,
                               "valid_submission": submitted,
                               "estimated_cost_krw": str(cost)})
        report["estimated_total_krw"] = str(spent)
        report.pop("in_progress_task", None)
        write(output, report)
        if trace["run_outcome"] == "env_error":
            break
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--task", action="append", dest="task_codes")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--budget-krw", type=Decimal, default=Decimal(50))
    parser.add_argument("--output", type=Path,
                        default=ROOT / "tmp" / ("role2_dev_smoke_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".json"))
    args = parser.parse_args()
    result = run(args.output, live=args.live, task_codes=args.task_codes, max_steps=args.max_steps, budget_krw=args.budget_krw)
    print(json.dumps({"live": result["live"], "attempted_trials": len(result["rows"]),
                      "completed_trials": sum(r["trace"]["run_outcome"] == "completed" for r in result["rows"]),
                      "held_trials": 0, "output": str(args.output)}, ensure_ascii=True))
