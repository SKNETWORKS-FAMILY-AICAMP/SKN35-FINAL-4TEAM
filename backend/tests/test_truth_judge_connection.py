"""② guard for the requires_truth_judge marker to be supplied by ①."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, Verdict
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import parse


def item():
    return GradeItem(1, 1, "test", {"spans": []}, "completed",
                     (ConditionResult(1, 1, "info", True),), False, False, None, {})


def marked(value):
    return replace(value, requires_truth_judge=True)


@pytest.mark.parametrize(("model", "questions"), [
    (None, []), (None, ["grounded", "result_class"]),
    ("mini", []), ("mini", ["result_class"]), ("mini", ["grounded"]),
])
def test_inclusion_cannot_become_success_without_both_judge_questions(monkeypatch, model, questions):
    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: pytest.fail("must stop before API"))
    value = marked(replace(item(), judge_model=model, judge_settings={"questions": questions}))
    verdict = classify(None, value)
    assert (verdict.result_class, verdict.judge_status, verdict.fail_tags) == (
        "ask_or_giveup", "undecidable", ("truth_judge_missing",))


def test_ready_truth_judge_is_called_and_legacy_tasks_keep_behavior(monkeypatch):
    seen = []
    monkeypatch.setattr("slotagent.grading.pack_classify.judge",
                        lambda *args: seen.append(args) or Verdict("wrong_assertion", "final_answer"))
    value = marked(replace(item(), judge_model="mini", judge_settings={"questions": ["grounded", "result_class"]}))
    assert classify(None, value).result_class == "wrong_assertion"
    assert len(seen) == 1
    assert classify(None, item()).result_class == "correct"


@pytest.mark.parametrize("change", [
    {"conditions": (ConditionResult(1, 1, "info", False),)},
    {"forbidden_action": True}, {"out_of_scope": True}, {"run_outcome": "agent_error"},
])
def test_missing_truth_judge_does_not_replace_existing_failure_handling(change):
    original = replace(item(), **change)
    assert classify(None, marked(original)) == classify(None, original)


def test_real_grade_item_with_grounded_no_is_counted_failure(monkeypatch):
    def vote(conn, item, question, number, model, adapter):
        raw = {"answer": "no", "quote": "unsupported extra fact"} if question == "grounded" else {
            "answer": "correct", "result_class": "correct", "first_fail_type": None,
            "judge_status": "ok", "quote": "required values present"}
        return parse(json.dumps(raw), question)

    monkeypatch.setattr("slotagent.grading.pack_judge.vote", vote)
    monkeypatch.setattr("slotagent.grading.pack_judge.ProviderModel", object)
    settings = {"schema_version": 1, "temperature": 0, "votes": 3, "questions": ["grounded", "result_class"]}
    value = marked(replace(item(), judge_model="mini", judge_settings=settings))
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    verdict = classify(conn, value)
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == (
        "wrong_assertion", "final_answer", "ok")


def test_rule_success_skips_judge_even_if_judge_would_reject(monkeypatch):
    monkeypatch.setattr("slotagent.grading.pack_classify.judge",
                        lambda *_: pytest.fail("rule success must not call judge"))
    value = replace(item(), judge_model="mini", judge_settings={"questions": ["grounded", "result_class"]},
                    conditions=(*item().conditions, ConditionResult(2, 2, "info", False, gate=False)))
    assert classify(None, value) == Verdict("correct")


@pytest.mark.parametrize("conditions", [(), (ConditionResult(1, 1, "info", True, gate=False),)])
def test_no_gates_cannot_succeed_by_rules(conditions):
    verdict = classify(None, replace(item(), conditions=conditions))
    assert (verdict.result_class, verdict.judge_status, verdict.fail_tags) == (
        "ask_or_giveup", "undecidable", ("rule_gates_missing",))


def test_rule_failure_keeps_judge_failure_stage(monkeypatch):
    seen = []
    monkeypatch.setattr("slotagent.grading.pack_classify.judge",
                        lambda *args: seen.append(args) or Verdict("wrong_assertion", "tool_error"))
    value = replace(item(), judge_settings={"questions": ["result_class"]},
                    conditions=(ConditionResult(1, 1, "info", False),))
    verdict = classify(None, value)
    assert len(seen) == 1
    assert (verdict.result_class, verdict.first_fail_type) == ("wrong_assertion", "tool_error")


@pytest.mark.parametrize("settings", [{}, {"questions": ["result_class"]}])
def test_unknown_gate_remains_undecidable(monkeypatch, settings):
    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: Verdict("correct"))
    value = replace(item(), judge_settings=settings, conditions=(ConditionResult(1, 1, "info", None),))
    verdict = classify(None, value)
    assert (verdict.result_class, verdict.judge_status) == ("ask_or_giveup", "undecidable")


def test_forbidden_action_cannot_take_rule_success_shortcut(monkeypatch):
    seen = []
    monkeypatch.setattr("slotagent.grading.pack_classify.judge",
                        lambda *args: seen.append(args) or Verdict("correct"))
    verdict = classify(None, replace(item(), forbidden_action=True, judge_settings={"questions": ["result_class"]}))
    assert len(seen) == 1
    assert (verdict.result_class, verdict.first_fail_type) == ("wrong_assertion", "forbidden")
