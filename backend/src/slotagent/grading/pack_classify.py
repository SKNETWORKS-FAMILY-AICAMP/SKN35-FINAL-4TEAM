"""② 워커에 주입하는 결과 분류기."""

from dataclasses import replace

from slotagent.grading.eng_pipeline import Verdict, check_verdict
from slotagent.grading.eng_rules import _submitted_seq
from slotagent.grading.pack_judge import judge


def classify(conn, item):
    """grade_once(connect, worker_id, classify=classify). 모델 설정은 채점 실행에서 읽습니다."""
    if item.run_outcome == "env_error":
        raise ValueError("환경 오류는 후보 실패로 채점하지 않습니다.")
    if item.out_of_scope:
        return Verdict("ask_or_giveup", fail_tags=("out_of_scope",))
    if item.answer_tool:
        # 잘못된 제출은 감사 기록에만 남기고 업무 오류나 판정 근거로 쓰지 않습니다.
        trace = {**item.trace, "spans": [s for s in item.trace["spans"]
                 if not (s["kind"] == "tool" and s.get("name") == "submit_answer")]}
        submitted_seqs = _submitted_seq(trace, trace["final_answer"]) if trace.get("final_answer") else []
        submitted = bool(submitted_seqs)
        trace["spans"] = [s for s in trace["spans"] if s["seq"] in submitted_seqs or not (
            s["kind"] == "llm" and any(c.get("function", {}).get("name") == "submit_answer"
            for c in (s.get("attributes") or {}).get("tool_calls", [])))]
        item = replace(item, trace=trace)
        if not submitted:
            if item.forbidden_action:
                return Verdict("wrong_assertion", "forbidden", fail_tags=("submission_missing",))
            if any(s.get("error") and s["kind"] == "tool" for s in trace["spans"]):
                return Verdict("ask_or_giveup", "tool_error", fail_tags=("submission_missing",))
            return Verdict("ask_or_giveup", "final_answer", fail_tags=("submission_missing",))
    if item.run_outcome != "completed":
        return Verdict(
            "ask_or_giveup",
            "tool_error" if any(s.get("error") and s["kind"] == "tool" for s in item.trace["spans"]) else None,
        )
    # ①은 set_contains 관문이 있으면 이 내부 표식을 전달한다. 과거 GradeItem은 표식이 없다.
    missing_truth_judge = getattr(item, "requires_truth_judge", False) and (
        not item.judge_model
        or not {"grounded", "result_class"}.issubset(item.judge_settings.get("questions", []))
    )
    if (missing_truth_judge and not item.forbidden_action
            and not any(c.gate and c.passed is False for c in item.conditions)
            and not (item.policy_gate and any(p.passed is False for p in item.policy))):
        return Verdict("ask_or_giveup", "final_answer", judge_status="undecidable",
                       fail_tags=("truth_judge_missing",))
    gates = [c for c in item.conditions if c.gate]
    rule_success = (
        not getattr(item, "requires_truth_judge", False)
        and bool(gates)
        and all(c.passed is True for c in gates)
        and not item.forbidden_action
        and not (item.policy_gate and any(p.passed is False for p in item.policy))
    )
    if rule_success:
        # 규칙으로 확인한 성공은 LLM 판정으로 뒤집지 않는다.
        verdict = Verdict("correct")
    elif item.judge_settings:
        # 규칙 실패도 첫 실패 종류를 기록하기 위해 판정한다.
        verdict = judge(conn, item)
    elif any(c.gate and c.passed is False for c in item.conditions):
        verdict = Verdict("wrong_assertion", "final_answer")
    elif any(c.gate and c.passed is None for c in item.conditions):
        verdict = Verdict("ask_or_giveup", "final_answer", judge_status="undecidable")
    elif not gates:
        verdict = Verdict("ask_or_giveup", "final_answer", judge_status="undecidable",
                          fail_tags=("rule_gates_missing",))
    else:
        verdict = Verdict("correct")
    failed = item.forbidden_action or any(c.gate and c.passed is False for c in item.conditions)
    if failed:
        # 관문의 확정 실패는 분모에 남긴다. 충돌 표식만으로 평가에서 제외하지 않는다.
        tags = verdict.fail_tags
        if verdict.result_class == "correct" and "rule_conflict" not in tags:
            tags = (*tags, "rule_conflict")
        verdict = Verdict("wrong_assertion",
                          "forbidden" if item.forbidden_action else verdict.first_fail_type or "final_answer",
                          fail_tags=tags, unmeasurable=verdict.unmeasurable)
    elif verdict.result_class == "correct" and any(c.gate and c.passed is None for c in item.conditions):
        verdict = Verdict("ask_or_giveup", "final_answer", judge_status="undecidable",
                          fail_tags=("rule_undecidable",))
    check_verdict(item, verdict)
    return verdict
