"""Executable facts-contract proposal; offline diagnostics only, never changes active grades."""

# ruff: noqa: E402
import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_scope_v02 import read, write
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_rules import read_answer_json


def contains_required(spec, raw):
    """Proposed set_contains semantics; truth of additional claims is checked separately."""
    if spec["match"] != "set_contains" or not isinstance(spec["expected"], list):
        raise ValueError("Expected set_contains with array expected")
    answer = read_answer_json(raw)
    actual = answer.get(spec["key"]) if isinstance(answer, dict) else None
    if not isinstance(actual, list):
        return False

    def literal(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)

    values = {literal(v) for v in actual}
    return ({literal(v) for v in spec["expected"]} <= values
            and not any(literal(v) in values for v in spec.get("must_not", [])))


def build(source):
    schema = copy.deepcopy(read(ROOT / "contracts/schemas/answer_condition.schema.json"))
    schema["$defs"]["match"]["enum"].append("set_contains")
    schema["$defs"]["info"]["allOf"] = [{
        "if": {"properties": {"match": {"const": "set_contains"}}, "required": ["match"]},
        "then": {"properties": {"expected": {"type": "array"}}}}]
    schema["$defs"]["match"]["description"] += (
        ". 제안 set_contains: expected의 모든 원소를 최종 답 배열에 포함. 순서·중복 무관, "
        "문자열은 정확히 비교하며 의미 동의어는 추정하지 않음. 추가 값의 진실성 검사는 별도 필수")
    pack = read(ROOT / "packs/it_ops/v0.2/pack.json")
    tasks = {t["code"]: t for t in pack["tasks"]}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    source_rows = read(source)["rows"]
    codes = [r["task_code"] for r in source_rows]
    if len(codes) != len(set(codes)) or any(splits[tasks[c]["template"]] != "dev" for c in codes):
        raise ValueError("Expected unique dev tasks only")
    rows = []
    candidates = []
    for row in source_rows:
        gates = [c for c in row["conditions"] if c.get("gate", True)]
        verdict = row["judge_verdict"]
        if (row["trace"]["run_outcome"] == "completed" and gates
                and all(c["passed"] is True for c in gates)
                and verdict.get("result_class") not in {None, "correct"}):
            candidates.append({"task_code": row["task_code"], "saved_verdict": verdict,
                               "decision": "review_only_not_automatic_rule_conflict"})
        if not row["valid_submission"]:
            continue
        task = tasks[row["task_code"]]
        condition = next((c for c in task["conditions"] if c["spec"].get("key") == "facts"), None)
        if condition is None:
            continue
        spec = {**condition["spec"], "match": "set_contains"}
        current = next(c["passed"] for c in row["conditions"] if c["seq"] == condition["seq"])
        rows.append({"task_code": task["code"], "current_facts_passed": current,
                     "proposed_membership_passed": contains_required(spec, row["trace"]["final_answer"]),
                     "proposal_spec": spec, "final_answer": row["trace"]["final_answer"],
                     "additional_claim_truth": "not_evaluated", "final_grade_changed": False})
    return {"status": "proposal_not_active_pending_team_review", "source_hash": canonical_hash(read(source)),
            "reverse_conflict_review_candidates": candidates,
            "schema_proposal": schema, "rows": rows, "held_trials": 0, "model_calls": 0,
            "contract": {"membership": "all required literals present; extras allowed only if separately grounded",
                         "status": "existing exact status comparison unchanged",
                         "truth": "grounded must check all actual claims, including extra facts; not a required-value check",
                         "activation_gate": "do not activate set_contains for new10 before grounded+result_class are mandatory; rules-only results are membership diagnostics, not final success",
                         "missing_required": "fail even when grounded=yes",
                         "false_extra": "fail even when membership=true",
                         "unknown_truth": "undecidable, never auto-correct",
                         "literal_limits": "no substring matching or alias guesses; r-search differs from search",
                         "rollout": "new pack/grading version after approval; preserve prior runs and 60-task goldens"},
            "conflict_policy": {
                "existing_direction": "judge correct and gated rule false => existing rule_conflict preserved",
                "reverse_direction": "review candidate only when nonempty gated rules all pass and judge fails",
                "confirmed_conflict": "same proposition independently verified contradictory; retain original verdict, mark undecidable/rule_conflict in NEW grading run",
                "not_conflict": "additional unsupported claim or missing unencoded workflow may legitimately fail",
                "evidence_needed": "first_fail_type alone cannot identify which rule proposition was contradicted",
                "safety": "never auto-correct; out_of_scope, actual forbidden, incomplete/error outcomes and policy gates keep priority"},
            "implementation_handoff": [
                "contracts: add set_contains enum, require array expected, update examples/CHANGELOG and four-person confirmation",
                "① eng_rules: _expected accepts array; _compare checks subset with strict canonical values; must_not blocks individual array members",
                "② builder: switch only new10 facts conditions after engine supports match AND truth-check activation gate is agreed; keep status/uses/exact_writes gates",
                "② public instructions: explain required values and separately supported extras; independently review all60 tasks before rollout",
                "①②③: confirm reverse-conflict evidence and exclusion handling before changing classifier/statistical denominator"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Preserve previous proposal")
    write(args.output, build(args.source))
