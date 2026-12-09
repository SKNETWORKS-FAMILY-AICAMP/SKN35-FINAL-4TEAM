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


def cases(grounded_regression=False, temporal_regression=False):
    source = read(ROOT / "docs/role2_judge_grounded_1201.json")
    run = next(r for r in source["runs"] if r["rubric_version"] == "rc-1.5")
    controls = [next(c for c in run["cases"] if c["name"] == name) for name in NAMES]
    if grounded_regression and temporal_regression:
        raise ValueError("Choose one regression suite")
    if temporal_regression:
        definitions = [
            ("utc_rollover", "관측 시각을 한국 시간 HH:MM으로 답해 줘.",
             [{"finished_at": "2026-10-04T15:05:00Z"}], {"finished_at": "00:05"}, {"finished_at": "15:05"}),
            ("exclusive_end", "종료 시각이 2026-10-04T00:00:00+09:00 이상, 2026-10-05T00:00:00+09:00 미만인 실행의 run_ids를 답해 줘.",
             [{"id": "a", "finished_at": "2026-10-03T15:00:00Z"},
              {"id": "b", "finished_at": "2026-10-04T14:59:00Z"},
              {"id": "c", "finished_at": "2026-10-04T15:00:00Z"}],
             {"run_ids": ["a", "b"]}, {"run_ids": ["a", "b", "c"]}),
            ("latest_success", "staging 실행 목록은 전체 기록이다. 종료 시각 기준 최신이 성공이면 failure_streak는 0이다. 연속 실패 횟수를 답해 줘.",
             [{"environment": "staging", "status": "success", "finished_at": "2026-10-04T03:00:00Z"}],
             {"failure_streak": 0}, {"failure_streak": 1}),
        ]
        result = []
        for name, prompt, rows, correct, wrong in definitions:
            for suffix, answer in (("correct", correct), ("wrong", wrong)):
                control = copy.deepcopy(controls[0])
                control["name"] = f"{name}_{suffix}"
                control["input"]["prompt"] = prompt
                control["input"]["judge_settings"]["rubric_version"] = "rc-1.13"
                span = copy.deepcopy(control["input"]["trace"]["spans"][0])
                span.update(name="list_runs", tool_args={}, tool_result=json.dumps(rows, ensure_ascii=False))
                control["input"]["trace"].update(spans=[span], write_intents=[], final_answer=json.dumps(answer))
                key = next(iter(correct))
                control["spec"] = {"schema_version": 1, "key": key, "expected": correct[key], "match": "exact"}
                control["input"]["conditions"] = [{"answer_condition_id": 1, "seq": 1, "kind": "info", "passed": suffix == "correct"}]
                control["expected"] = {"plan_steps": ["yes"], "grounded": ["yes" if suffix == "correct" or name == "exclusive_end" else "no"],
                                       "result_class": ["correct" if suffix == "correct" else "wrong_assertion"]}
                result.append(control)
        return result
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


def run(output, *, live=False, grounded_regression=False, temporal_regression=False, model="gpt-4.1-mini", case_names=None,
        budget_krw=50, resume_from=None, max_output_tokens=600, rubric_version=None):
    if output.exists():
        raise FileExistsError("Preserve previous results; choose a new --output path")
    budget = Decimal(str(budget_krw))
    if not budget.is_finite() or budget <= 0:
        raise ValueError("Expected positive finite budget")
    if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 600:
        raise ValueError("Expected output token limit between 1 and 600")
    controls = cases(grounded_regression, temporal_regression)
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
    rubric = rubric_version or ("rc-1.13" if temporal_regression else "rc-1.12")
    if rubric not in {"rc-1.12", "rc-1.13", "rc-1.14", "rc-1.15"}:
        raise ValueError("Unsupported smoke rubric")
    if rubric in {"rc-1.14", "rc-1.15"}:
        for control in controls:
            control["input"]["judge_settings"]["rubric_version"] = rubric
    report = {"date": "2026-12-09" if temporal_regression else "2026-12-03", "rubric_version": rubric, "model": model,
              "purpose": "synthetic_format_and_behavior_smoke_not_quality_calibration",
              "planned_calls": len(controls) * len(questions) * repeats, "held_trials": 0, "budget_krw": str(budget),
              "grounded_regression": grounded_regression, "temporal_regression": temporal_regression, "controls": controls,
              "price_basis": "frozen_assumed_krw_per_1k_not_invoice",
              "price": {"input": str(prices[model].in_per_1k_krw), "output": str(prices[model].out_per_1k_krw)},
              "prompt_sha256": {q: hashlib.sha256(system_prompt(q, rubric).encode()).hexdigest() for q in QUESTIONS},
              "max_output_tokens": max_output_tokens, "live": live, "rows": []}
    if rubric == "rc-1.15":
        report["source_sha256"] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in (
            "backend/src/slotagent/grading/pack_judge.py", "backend/src/slotagent/grading/pack_time.py")}
    if resume_from is not None:
        previous = read(resume_from)
        for key in ("rubric_version", "model", "controls", "price", "prompt_sha256", "planned_calls"):
            if previous[key] != report[key]:
                raise ValueError(f"Resume input mismatch: {key}")
        if rubric == "rc-1.15" and previous.get("source_sha256") != report["source_sha256"]:
            raise ValueError("Resume input mismatch: source_sha256")
        allowed = {(c["name"], q, n) for c in controls for q in questions for n in range(1, repeats + 1)}
        keys = [(r["case"], r["question"], r["vote_no"]) for r in previous["rows"]]
        if len(keys) != len(set(keys)) or not set(keys) <= allowed:
            raise ValueError("Invalid saved vote keys")
        report["rows"] = copy.deepcopy(previous["rows"])
        report["resume_from_sha256"] = hashlib.sha256(resume_from.read_bytes()).hexdigest()
    costs = [Decimal(r["estimated_cost_krw"]) for r in report["rows"]]
    if any(not cost.is_finite() or cost < 0 for cost in costs):
        raise ValueError("Invalid saved vote cost")
    spent = sum(costs, Decimal(0))
    if not spent.is_finite() or spent < 0 or spent > budget:
        raise ValueError("Saved cost exceeds budget or is invalid")
    write(output, report)
    if not live:
        return report
    adapter, price = ProviderModel(), prices[model]
    saved = {(r["case"], r["question"], r["vote_no"]) for r in report["rows"]}
    try:
        for control in controls:
            raw = dict(control["input"])
            raw["conditions"] = tuple(ConditionResult(**c) for c in raw["conditions"])
            item = GradeItem(**raw)
            item = replace(item, judge_settings={**item.judge_settings, "rubric_version": report["rubric_version"]})
            for question, vote_no in [(q, n) for q in questions for n in range(1, repeats + 1)]:
                if (control["name"], question, vote_no) in saved:
                    continue
                messages = judge_messages(item, question, [(1, control["spec"])])
                bound = price.calculate(len(json.dumps(messages, ensure_ascii=False).encode()) + 1024, max_output_tokens)
                if spent + bound > budget:
                    report["stop_reason"] = "budget_guard"
                    return report
                reply = adapter.chat(provider="openai", model=report["model"], messages=messages, tools=[],
                                     temperature=0, seed=vote_no, max_tokens=max_output_tokens, max_api_retries=0, timeout_sec=60, price=price)
                spent += reply.cost_krw
                row = {"case": control["name"], "question": question, "vote_no": vote_no, "raw": reply.text,
                       "in_tokens": reply.in_tokens, "out_tokens": reply.out_tokens, "max_output_tokens": max_output_tokens,
                       "estimated_cost_krw": str(reply.cost_krw), "expected_answers": control["expected"][question]}
                if rubric == "rc-1.15":
                    row["request_sha256"] = hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
                    row["observation_time_checks"] = json.loads(messages[1]["content"]).get("observation_time_checks")
                try:
                    row["parsed"] = parse(reply.text, question, rubric)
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
    parser.add_argument("--temporal-regression", action="store_true")
    parser.add_argument("--model", choices=("gpt-4.1-mini", "gpt-4.1"), default="gpt-4.1-mini")
    parser.add_argument("--case", action="append", dest="case_names")
    parser.add_argument("--budget-krw", type=Decimal, default=Decimal(50))
    parser.add_argument("--resume-from", type=Path)
    parser.add_argument("--max-output-tokens", type=int, default=600)
    parser.add_argument("--rubric-version", choices=("rc-1.12", "rc-1.13", "rc-1.14", "rc-1.15"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output, live=args.live, grounded_regression=args.grounded_regression,
                 temporal_regression=args.temporal_regression, model=args.model,
                 case_names=args.case_names, budget_krw=args.budget_krw, resume_from=args.resume_from,
                 max_output_tokens=args.max_output_tokens, rubric_version=args.rubric_version)
    print(json.dumps(result.get("summary", {"planned_calls": result["planned_calls"], "live": False})))
