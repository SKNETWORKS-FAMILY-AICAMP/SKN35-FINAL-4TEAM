"""② guard for the requires_truth_judge marker to be supplied by ①."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, Verdict
from slotagent.grading.pack_classify import classify


def item():
    return GradeItem(1, 1, "test", {"spans": []}, "completed",
                     (ConditionResult(1, 1, "info", True),), False, False, None, {})


def marked(value):
    return SimpleNamespace(**vars(value), requires_truth_judge=True)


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
