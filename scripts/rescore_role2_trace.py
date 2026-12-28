"""Rescore saved dev traces with current rules/judge; never reruns agents or writes a DB."""

# ruff: noqa: E402
import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, snapshot, truth_judge_required, write
from psycopg.pq import TransactionStatus

from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import ModelError, Price, ProviderModel
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.eng_rules import RulePolicyRequired, check
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import judge_messages, parse, system_prompt

PRICES = {"gpt-4.1-mini": Price(Decimal("0.58"), Decimal("2.32")),
          "gpt-4.1": Price(Decimal("2.9"), Decimal("11.6"))}


def summarize(report):
    return {"completed_trials": len(report["rows"]), "completed_votes": len(report["votes"]),
            "invalid_votes": sum(not v["format_valid"] for v in report["votes"]),
            "forbidden_votes": sum(v["parsed"]["first_fail_type"] == "forbidden" for v in report["votes"]),
            "after_classes": dict(Counter(r["after"]["result_class"] for r in report["rows"])),
            "became_correct": [r["task_code"] for r in report["rows"]
                               if r["before"]["result_class"] != "correct" and r["after"]["result_class"] == "correct"],
            "correct_became_failure": [r["task_code"] for r in report["rows"]
                                       if r["before"]["result_class"] == "correct" and r["after"]["result_class"] != "correct"]}


def replay_saved_votes(source, output):
    """Reuse saved votes to isolate aggregation changes; no API or old-result rewrite."""
    if output.exists():
        raise FileExistsError("Preserve previous results")
    saved = read(source)
    settings = read(ROOT / "contracts/examples/grading_analysis_report.json")["grading.judge_settings"][0]
    votes = {(v["task_code"], v["question"], v["vote_no"]): v["parsed"] for v in saved["votes"]}
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    report = {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "judge_settings": settings,
              "implementation_sha256": {name: hashlib.sha256((ROOT / "backend/src/slotagent/grading" / name).read_bytes()).hexdigest()
                                        for name in ("pack_judge.py", "pack_classify.py")},
              "mode": "saved_votes_aggregation_only_not_new_model_judgment", "model_calls": 0,
              "cost_krw": "0", "rows": []}
    for index, row in enumerate(saved["rows"], 1):
        data = row["input"]
        item = GradeItem(0, index, data["prompt"], data["trace"], data["trace"]["run_outcome"],
                         tuple(ConditionResult(**c) for c in data["conditions"]), False,
                         any(c["kind"] == "forbidden" and c["passed"] is False for c in data["conditions"]),
                         saved["judge_model"], settings,
                         requires_truth_judge=truth_judge_required({"conditions": [
                             {"kind": next(c["kind"] for c in data["conditions"] if c["seq"] == seq), "spec": spec}
                             for seq, spec in data["specs"]]}))

        def recorded_vote(conn, item, question, number, model, adapter, task_code=row["task_code"]):
            return votes[(task_code, question, number)]

        with patch("slotagent.grading.pack_judge.vote", recorded_vote):
            after = asdict(classify(conn, item))
        report["rows"].append({"task_code": row["task_code"], "before": row["after"], "after": after})
    write(output, report)
    return report


def run(source, output, *, live=False, adapter=None, resume_from=None):
    if output.exists():
        raise FileExistsError("Preserve previous results")
    original = read(source)
    pack = read(ROOT / "packs/it_ops/v0.2/pack.json")
    tasks = {t["code"]: t for t in pack["tasks"]}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    rows = original["rows"]
    codes = [r["task_code"] for r in rows]
    if len(codes) != len(set(codes)) or any(splits[tasks[c]["template"]] != "dev" for c in codes):
        raise ValueError("Expected unique dev tasks")
    settings = read(ROOT / "contracts/examples/grading_analysis_report.json")["grading.judge_settings"][0]
    grading_snapshot = snapshot()
    report = {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "pack_hash": canonical_hash(pack), "judge_settings": settings, "judge_model": "gpt-4.1-mini",
              "judge_prompt_sha256": {q: hashlib.sha256(system_prompt(q, settings.get("rubric_version")).encode()).hexdigest()
                                      for q in settings["questions"]},
              "price_basis": "assumed_KRW_per_1k_not_invoice", "budget_krw": 1000,
              "price": {m: {"input": str(p.in_per_1k_krw), "output": str(p.out_per_1k_krw)}
                        for m, p in PRICES.items()},
              "scope": "same_saved_trace_current_pack_rules_and_judge",
              "grading_config_snapshot": grading_snapshot,
              "config_snapshot": original.get("config_snapshot"),
              "snapshot_limitation": "source has no snapshot unless explicitly recorded; agent not rerun",
              "held_trials": 0, "agent_calls": 0, "live": live, "planned_trials": len(rows),
              "rows": [], "votes": []}
    completed = 0
    if resume_from is not None:
        previous = read(resume_from)
        for key in ("source_sha256", "pack_hash", "judge_settings", "judge_model", "judge_prompt_sha256",
                    "grading_config_snapshot", "price", "scope", "budget_krw"):
            if previous[key] != report[key]:
                raise ValueError("Resume inputs changed: " + key)
        completed = len(previous["rows"])
        if [r["task_code"] for r in previous["rows"]] != codes[:completed]:
            raise ValueError("Resume rows must be a completed prefix")
        report["rows"], report["votes"] = previous["rows"], previous["votes"]
        report["estimated_total_krw"] = previous["estimated_total_krw"]
        if sum(Decimal(v["cost_krw"]) for v in previous["votes"]) != Decimal(previous["estimated_total_krw"]):
            raise ValueError("Resume cost ledger differs from saved votes")
        report["resumed_from_sha256"] = hashlib.sha256(resume_from.read_bytes()).hexdigest()
    write(output, report)
    if not live:
        return report
    model_adapter = adapter or ProviderModel()
    spent = Decimal(report.get("estimated_total_krw", "0"))
    saved_votes = {(v["task_code"], v["question"], v["vote_no"], v["model"]): v["parsed"] for v in report["votes"]}
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))

    def recorded_vote(conn, item, question, number, model, adapter):
        nonlocal spent
        saved = saved_votes.get((row["task_code"], question, number, model))
        if saved is not None:
            return saved
        messages = judge_messages(item, question, specs)
        price = PRICES[model]
        bound = price.calculate(len(json.dumps(messages, ensure_ascii=False).encode()) + 1024, 1200)
        if spent + bound > report["budget_krw"]:
            raise ValueError("assumed_price_budget_guard")
        provider = (settings.get("tiebreak_provider", settings.get("provider", "openai"))
                    if number == 4 else settings.get("provider", "openai"))
        reply = model_adapter.chat(provider=provider, model=model, messages=messages, tools=[],
                             temperature=settings["temperature"], seed=number, max_tokens=1200,
                             max_api_retries=0, timeout_sec=60, price=price)
        spent += reply.cost_krw
        error = None
        try:
            data = parse(reply.text, question, settings.get("rubric_version"))
        except (ValueError, KeyError, TypeError) as exc:
            error = type(exc).__name__
            data = {"answer": "undecidable", "result_class": "ask_or_giveup", "first_fail_type": "final_answer",
                    "judge_status": "undecidable", "quote": "invalid_judge_response"}
        report["votes"].append({"task_code": row["task_code"], "question": question, "vote_no": number,
                                "model": model, "provider": provider, "raw": reply.text, "parsed": data,
                                "format_valid": error is None, "parse_error": error,
                                "in_tokens": reply.in_tokens, "out_tokens": reply.out_tokens,
                                "cost_krw": str(reply.cost_krw)})
        report["estimated_total_krw"] = str(spent)
        write(output, report)
        return data

    try:
        with patch("slotagent.grading.pack_judge.vote", recorded_vote):
            for index, row in enumerate(rows, 1):
                if index <= completed:
                    continue
                task = tasks[row["task_code"]]
                specs = [(c["seq"], c["spec"]) for c in task["conditions"]]
                conditions = []
                for c in task["conditions"]:
                    try:
                        passed, evidence = check(c["kind"], c["spec"], row["trace"],
                                                 **from_snapshot(grading_snapshot, task.get("confirmation")))
                        undecided = None
                    except RulePolicyRequired as exc:
                        passed, evidence, undecided = None, {"span_seqs": []}, exc.code
                    conditions.append(ConditionResult(c["seq"], c["seq"], c["kind"], passed, evidence, undecided,
                                                       checks.condition_gate(c["kind"], c["spec"])))
                item = GradeItem(0, index, task["prompt"], row["trace"], row["trace"]["run_outcome"],
                                 tuple(conditions), False,
                                 any(c.kind == "forbidden" and c.passed is False for c in conditions),
                                 report["judge_model"], settings, requires_truth_judge=truth_judge_required(task),
                                 answer_tool=bool(grading_snapshot["runtime"].get("answer_tool")))
                after = asdict(classify(conn, item))
                report["rows"].append({"task_code": row["task_code"], "before": row["judge_verdict"],
                                       "after": after, "trace_sha256": canonical_hash(row["trace"]),
                                       "requires_truth_judge": item.requires_truth_judge,
                                       "source_conditions": row["conditions"],
                                       "input": {"prompt": task["prompt"], "trace": row["trace"],
                                                 "conditions": [asdict(c) for c in conditions], "specs": specs}})
                write(output, report)
    except ModelError as exc:
        report["stopped"] = exc.reason
    except ValueError as exc:
        report["stopped"] = str(exc)
    finally:
        report["estimated_total_krw"] = str(spent)
        report["summary"] = summarize(report)
        write(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume-from", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--replay-votes", action="store_true")
    args = parser.parse_args()
    if args.replay_votes and args.resume_from:
        parser.error("--resume-from is for rescoring, not --replay-votes")
    result = (replay_saved_votes(args.source, args.output) if args.replay_votes
              else run(args.source, args.output, live=args.live, resume_from=args.resume_from))
    print(json.dumps({"trials": len(result["rows"]), "votes": len(result.get("votes", [])),
                      "cost_krw": result.get("estimated_total_krw", result.get("cost_krw")),
                      "stopped": result.get("stopped")}))
