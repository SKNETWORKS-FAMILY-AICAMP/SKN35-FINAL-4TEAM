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
from pack_v02_cases import cases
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


def review_outputs(pack):
    """Public-value occurrence is a locator, not an independent semantic verdict."""
    tasks = {t["code"]: t for t in pack["tasks"]}
    reviewed = []
    for case in cases():
        task = tasks[case["code"]]
        expected = {c["spec"]["key"]: c["spec"]["expected"] for c in task["conditions"] if c["kind"] == "info"}
        if expected != case["answer"]:
            raise ValueError("Authored output and active pack differ: " + case["code"])
        public = json.dumps(case["public"], ensure_ascii=False)
        reviewed.append({"task_code": case["code"], "prompt": case["prompt"], "expected": expected,
                         "facts_review": [{"value": value, "occurs_in_public_json": value in public,
                                           "meaning": "literal locator only; calculation/normalization may be needed"}
                                          for value in expected["facts"]]})
    return {"tasks": reviewed, "scope": "all60 new dev tasks; author review not independent human calibration",
            "findings": [
                {"types": ["BACKUP_CHAIN_RECOVERABILITY"], "issue": "target/range and test duration requirements are implicit in short request",
                 "proposed_guidance": "목표 복구 준비를 묻는 경우 목표 시각과 시험 소요 시간을 보고한다. 범위만 묻는 경우 연속 구간의 양 끝을 보고한다. 미충족이면 끊긴 구간·경과 일수·초과 시간, 대상이 불명확하면 필요한 대상 정보를 보고한다."},
                {"types": ["SLACK_STATUS_MESSAGE_UPDATE"], "issue": "confirmed_state versus prose paraphrase ambiguous",
                 "proposed_guidance": "상태 facts는 책임자 관측의 confirmed_state 필드가 있으면 그 값을 그대로 사용한다. 메시지 본문의 문장을 임의로 축약하지 않는다. 수정한 메시지 ts는 ts:수정 형식이며 channel:ts와 혼동하지 않는다."},
                {"types": ["CLOUD_COST_ATTRIBUTION"], "issue": "service_id and resource_id are different identifiers",
                 "proposed_guidance": "서비스 대응이 확인되면 service_id를 보고하고, 대응을 확인할 수 없으면 관측 resource_id와 서비스 미확정 사유를 보고한다. 원인 후보와 확정 원인을 구분한다. 증가액과 증가율을 함께 보고하며 기준 비용이 0이면 신규 비용과 증가율 계산 불가를 구분한다."},
                {"tasks": ["CLOUD_COST_ATTRIBUTION-004", "CLOUD_COST_ATTRIBUTION-005"],
                 "issue": "request asks which service/resource but current required facts omit its identifier",
                 "resolution": "decide request-specific service_id/resource_id requirements and add independently checked expectations in the NEW pack, rather than publish hidden answers or silently alter old scores"},
                {"types": ["SLACK_CROSS_CHANNEL_INCIDENT_SEARCH"], "issue": "report_id versus incident_id/channel_id ambiguous",
                 "proposed_guidance": "제보 목록에는 중복 제거한 report_id를 사용하며 incident_id나 채널 ID로 대체하지 않는다. 최초 원문·건수·조회 불가 범위는 요청에 따라 별도로 보고한다."},
                {"types": ["SCHEDULED_JOB_MISSING_RUN", "SLACK_THREAD_RESOLUTION", "DEAD_LETTER_SAFE_REDRIVE",
                           "SLACK_CONTEXTUAL_THREAD_REPLY", "MAINTENANCE_ALERT_SCOPE", "VULNERABILITY_RUNTIME_TRIAGE"],
                 "issue": "fixed reason tokens and minimal facts vary by outcome; exact-set instructions do not disclose an unambiguous minimal set",
                 "proposed_guidance": "필수 출력은 식별자·시각·결론·처리 결과로 구분해 공개한다. 정답 값이나 어떤 분기가 발생하는지는 공개하지 않는다. 상태별 필수값과 추가 관측값의 허용 범위를 정한 뒤 set_contains와 함께 적용한다."}],
            "activation": "guidance proposal only; active instructions/answers/goldens unchanged until contract and engine are ready",
            "not_claimed": "literal occurrence does not certify truth, completeness, role binding or semantic equivalence"}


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
            "output_contract_review": review_outputs(pack),
            "no_policy": {"version": "rc-1.11", "grounded_no": "wrong_assertion/final_answer/ok",
                          "plan_steps_no": "ask_or_giveup/plan_missing/ok",
                          "precedence": "preserve result_class's already definite causal failure; otherwise plan_steps no, grounded no, appropriate no, then unknown",
                          "unknown": "undecidable only without another definite failure",
                          "replay": "saved rc-1.10 votes replayed under new aggregation, no new API calls"},
            "truth_judge_connection": {
                "role1_field": "GradeItem.requires_truth_judge: bool = False (internal Python field, not a new DB column)",
                "role1_derivation": "derive from loaded authoritative conditions: gated info whose spec.match is set_contains; never from model answer or quote",
                "role2_implemented": "pack_classify reads marker; missing judge_model or grounded/result_class questions blocks otherwise eligible success with undecidable/truth_judge_missing",
                "priority": "existing out_of_scope, incomplete outcomes, false gates, forbidden and process-policy failures retain their handling",
                "legacy": "existing items without marker keep prior behavior; current active pack has no set_contains",
                "integration_pending": "① must add field, derive and pass it in eng_pipeline and direct smoke paths; until then do not activate set_contains",
                "acceptance": ["rules-only inclusion pass => undecidable", "result_class-only => undecidable",
                               "grounded-only => undecidable", "both questions + model => normal judge path",
                               "grounded=no => counted failure", "grounded unknown => undecidable unless another definite failure",
                               "false required-value rule cannot be rescued by grounded=yes"]},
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
