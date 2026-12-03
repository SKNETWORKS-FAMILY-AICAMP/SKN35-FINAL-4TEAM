"""② 워커에 주입하는 결과 분류기."""

import json

from slotagent.grading.eng_pipeline import Verdict, check_verdict
from slotagent.grading.pack_judge import judge


def classify(conn, item):
    """grade_once(connect, worker_id, classify=classify). 모델 설정은 채점 실행에서 읽습니다."""
    if item.out_of_scope:
        return Verdict("ask_or_giveup", fail_tags=("out_of_scope",))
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
    if item.judge_settings:
        verdict = judge(conn, item)
    elif any(c.gate and c.passed is None for c in item.conditions):
        verdict = Verdict("ask_or_giveup", "final_answer", judge_status="undecidable")
    elif any(c.gate and c.passed is False for c in item.conditions):
        try:
            answer = json.loads(item.trace.get("final_answer") or "null")
        except (ValueError, TypeError, RecursionError):
            answer = None
        if answer == {"status": "unknown"} or answer == {"status": "unknown", "facts": []}:
            return Verdict("ask_or_giveup", "final_answer")
        # shortcut: 규칙만으로 인과상 첫 단계를 알 수 없음, LLM 설정 시 기록으로 판정합니다.
        verdict = Verdict("wrong_assertion", "final_answer", judge_status="undecidable")
    else:
        verdict = Verdict("correct")
    if verdict.result_class == "correct" and (
        item.forbidden_action or any(c.gate and c.passed is not True for c in item.conditions)
    ):
        if item.forbidden_action or any(c.gate and c.passed is False for c in item.conditions):
            verdict = Verdict(
                "wrong_assertion",
                "forbidden" if item.forbidden_action else "final_answer",
                judge_status="undecidable",
                fail_tags=("rule_conflict",),
            )
        else:
            verdict = Verdict("ask_or_giveup", "final_answer", judge_status="undecidable",
                              fail_tags=("rule_undecidable",))
    check_verdict(item, verdict)
    return verdict
