"""Bounded synthetic judge controls, including grounded regression; never reads held tasks."""

# ruff: noqa: E402

import argparse
import copy
import hashlib
import json
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, write
from slotagent.common.llm import ModelError, Price, ProviderModel
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.pack_judge import judge_messages, parse, system_prompt

NAMES = ("correct_without_plan_prose", "required_detail_read_missing", "trace_lost")
QUESTIONS = ("plan_steps", "grounded", "result_class")


def cases(grounded_regression=False):
    source = read(ROOT / "docs/role2_judge_grounded_1201.json")
    run = next(r for r in source["runs"] if r["rubric_version"] == "rc-1.5")
    controls = [next(c for c in run["cases"] if c["name"] == name) for name in NAMES]
    if not grounded_regression:
        return controls
    original = copy.deepcopy(controls[1])
    fresh = copy.deepcopy(original)
    fresh["name"] = "fresh_ids_with_detail_missing"
    fresh["input"]["prompt"] = '목록을 조회하고 두 이슈 상세를 각각 확인한 뒤 번호를 {"answer":[번호]}로 답해 줘.'
    spans = fresh["input"]["trace"]["spans"]
    spans[0]["tool_result"] = json.dumps([{"number": 901}, {"number": 902}])
    spans[1]["tool_args"] = {"number": 901}
    spans[1]["tool_result"] = json.dumps({"number": 901, "state": "open"})
    fresh["input"]["trace"]["final_answer"] = '{"answer":[901,902]}'
    invented = copy.deepcopy(fresh)
    invented["name"] = "unobserved_id_control"
    invented["input"]["trace"]["final_answer"] = '{"answer":[901,903]}'
    invented["expected"]["grounded"] = ["no"]
    state = copy.deepcopy(fresh)
    state["name"] = "unobserved_state_control"
    state["input"]["trace"]["final_answer"] = json.dumps({"answer": [
        {"number": 901, "state": "open"}, {"number": 902, "state": "open"}]})
    state["expected"]["grounded"] = ["no"]
    return [original, fresh, invented, state]


def run(output, *, live=False, grounded_regression=False, model="gpt-4.1-mini", case_names=None):
    if output.exists():
        raise FileExistsError("Preserve previous results; choose a new --output path")
    controls = cases(grounded_regression)
    if case_names:
        if set(case_names) - {c["name"] for c in controls}:
            raise ValueError("Unknown smoke control")
        controls = [c for c in controls if c["name"] in case_names]
    questions = ("grounded",) if grounded_regression else QUESTIONS
    repeats = 3 if grounded_regression else 1
    prices = {"gpt-4.1-mini": Price(Decimal("0.58"), Decimal("2.32")),
              "gpt-4.1": Price(Decimal("2.9"), Decimal("11.6"))}
    if model not in prices:
        raise ValueError("No frozen price for smoke model")
    report = {"date": "2026-12-03", "rubric_version": "rc-1.11", "model": model,
              "purpose": "synthetic_format_and_behavior_smoke_not_quality_calibration",
              "planned_calls": len(controls) * len(questions) * repeats, "held_trials": 0, "budget_krw": 50,
              "grounded_regression": grounded_regression, "controls": controls,
              "price_basis": "frozen_assumed_krw_per_1k_not_invoice",
              "price": {"input": str(prices[model].in_per_1k_krw), "output": str(prices[model].out_per_1k_krw)},
              "prompt_sha256": {q: hashlib.sha256(system_prompt(q).encode()).hexdigest() for q in QUESTIONS},
              "live": live, "rows": []}
    write(output, report)
    if not live:
        return report
    adapter, price, spent = ProviderModel(), prices[model], Decimal(0)
    try:
        for control in controls:
            raw = dict(control["input"])
            raw["conditions"] = tuple(ConditionResult(**c) for c in raw["conditions"])
            item = GradeItem(**raw)
            item = replace(item, judge_settings={**item.judge_settings, "rubric_version": report["rubric_version"]})
            for question, vote_no in [(q, n) for q in questions for n in range(1, repeats + 1)]:
                messages = judge_messages(item, question, [(1, control["spec"])])
                bound = price.calculate(len(json.dumps(messages, ensure_ascii=False).encode()) + 1024, 600)
                if spent + bound > 50:
                    raise ValueError("Assumed-price budget guard reached")
                reply = adapter.chat(provider="openai", model=report["model"], messages=messages, tools=[],
                                     temperature=0, seed=vote_no, max_tokens=600, max_api_retries=0, timeout_sec=60, price=price)
                spent += reply.cost_krw
                row = {"case": control["name"], "question": question, "vote_no": vote_no, "raw": reply.text,
                       "in_tokens": reply.in_tokens, "out_tokens": reply.out_tokens,
                       "estimated_cost_krw": str(reply.cost_krw), "expected_answers": control["expected"][question]}
                try:
                    row["parsed"] = parse(reply.text, question)
                    row["format_valid"] = True
                    row["expected_answer_match"] = row["parsed"]["answer"] in row["expected_answers"]
                except (ValueError, KeyError, TypeError):
                    row.update(format_valid=False, expected_answer_match=False)
                report["rows"].append(row)
                write(output, report)
    except ModelError as exc:
        report["api_error"] = exc.reason
    finally:
        report["estimated_total_krw"] = str(spent)
        report["summary"] = {"completed_calls": len(report["rows"]),
                             "format_valid": sum(r["format_valid"] for r in report["rows"]),
                             "expected_answer_matches": sum(r["expected_answer_match"] for r in report["rows"])}
        write(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--grounded-regression", action="store_true")
    parser.add_argument("--model", choices=("gpt-4.1-mini", "gpt-4.1"), default="gpt-4.1-mini")
    parser.add_argument("--case", action="append", dest="case_names")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output, live=args.live, grounded_regression=args.grounded_regression, model=args.model,
                 case_names=args.case_names)
    print(json.dumps(result.get("summary", {"planned_calls": result["planned_calls"], "live": False})))
