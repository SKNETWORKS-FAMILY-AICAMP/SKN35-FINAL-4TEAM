"""Explicit negative evidence is failure; unresolved evidence alone is undecidable."""

import json
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

from slotagent.grading.eng_pipeline import GradeItem
from slotagent.grading.pack_judge import combine_answers, judge, parse


def answers(plan="yes", grounded="yes", final="correct", fail=None):
    return {"plan_steps": parse(json.dumps({"answer": plan, "quote": "test"}), "plan_steps"),
            "grounded": parse(json.dumps({"answer": grounded, "quote": "test"}), "grounded"),
            "result_class": parse(json.dumps({"answer": final, "result_class": final,
                "first_fail_type": fail, "judge_status": "ok", "quote": "test"}), "result_class")}


@pytest.mark.parametrize(("plan", "grounded", "result", "stage", "status"), [
    ("yes", "yes", "correct", None, "ok"),
    ("yes", "no", "wrong_assertion", "final_answer", "ok"),
    ("no", "yes", "ask_or_giveup", "plan_missing", "ok"),
    ("no", "no", "ask_or_giveup", "plan_missing", "ok"),
    ("undecidable", "no", "wrong_assertion", "final_answer", "ok"),
    ("no", "undecidable", "ask_or_giveup", "plan_missing", "ok"),
    ("yes", "undecidable", "ask_or_giveup", "final_answer", "undecidable"),
])
def test_negative_votes_do_not_disappear_from_denominator(plan, grounded, result, stage, status):
    verdict = combine_answers(answers(plan, grounded))
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == (result, stage, status)


@pytest.mark.parametrize("stage", ["intent", "tool_choice", "argument", "tool_error", "forbidden", "order"])
def test_final_result_causal_failure_is_not_replaced_by_secondary_no(stage):
    verdict = combine_answers(answers("no", "no", "wrong_assertion", stage))
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == ("wrong_assertion", stage, "ok")


def test_unknown_final_cannot_erase_definite_false_claim():
    results = answers(grounded="no")
    results["result_class"] = {"answer": "undecidable", "judge_status": "undecidable"}
    verdict = combine_answers(results)
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == (
        "wrong_assertion", "final_answer", "ok")


def test_disagreement_without_tiebreak_does_not_hide_later_grounded_no(monkeypatch):
    calls = []

    def vote(conn, item, question, number, model, adapter):
        calls.append((question, number))
        if question == "result_class":
            return answers()[question]
        value = "no" if question == "grounded" or number == 2 else "yes"
        return parse(json.dumps({"answer": value, "quote": "observed"}), question)

    monkeypatch.setattr("slotagent.grading.pack_judge.vote", vote)
    settings = {"schema_version": 1, "temperature": 0, "votes": 3,
                "questions": ["plan_steps", "grounded", "result_class"]}
    item = GradeItem(1, 1, "test", {"spans": []}, "completed", (), False, False, "mini", settings)
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    verdict = judge(conn, item, adapter=object())
    assert len(calls) == 9
    assert (verdict.result_class, verdict.judge_status) == ("wrong_assertion", "ok")
