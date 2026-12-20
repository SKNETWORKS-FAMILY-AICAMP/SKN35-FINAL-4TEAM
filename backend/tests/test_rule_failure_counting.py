"""Gate failure counts in the denominator; conflict is only a review marker."""

from dataclasses import replace

import pytest
from test_eng_pipeline import answer, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.grading.eng_pipeline import ConditionResult, GradeItem, Verdict, grade
from slotagent.grading.pack_classify import classify


@pytest.mark.parametrize("judged", [None, Verdict("correct"),
    Verdict("ask_or_giveup", "final_answer", judge_status="undecidable"),
    Verdict("wrong_assertion", "argument"), Verdict("ask_or_giveup", "plan_missing")])
def test_definite_gate_failure_counts_even_with_unknown_or_disagreeing_judge(monkeypatch, judged):
    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: judged)
    item = GradeItem(1, 1, "test", {"spans": []}, "completed",
                     (ConditionResult(1, 1, "info", False), ConditionResult(2, 2, "link", None)),
                     False, False, "mini" if judged else None, {"votes": 3} if judged else {})
    verdict = classify(None, item)
    assert (verdict.result_class, verdict.judge_status) == ("wrong_assertion", "ok")
    assert ("rule_conflict" in verdict.fail_tags) == (judged is not None and judged.result_class == "correct")
    if judged and judged.judge_status == "ok" and judged.first_fail_type:
        assert verdict.first_fail_type == judged.first_fail_type


def test_unknown_only_and_diagnostic_failures_are_not_definite_gate_failures():
    item = GradeItem(1, 1, "test", {"spans": []}, "completed", (), False, False, None, {})
    unknown = replace(item, conditions=(ConditionResult(1, 1, "info", None),))
    assert classify(None, unknown).judge_status == "undecidable"
    diagnostic = replace(item, conditions=(ConditionResult(1, 1, "uses", False, gate=False),))
    verdict = classify(None, diagnostic)
    assert (verdict.result_class, verdict.judge_status) == ("ask_or_giveup", "undecidable")
    assert "rule_gates_missing" in verdict.fail_tags
    forbidden = replace(unknown, forbidden_action=True)
    verdict = classify(None, forbidden)
    assert (verdict.result_class, verdict.first_fail_type, verdict.judge_status) == ("wrong_assertion", "forbidden", "ok")


@pytest.mark.parametrize("with_judge", [False, True])
def test_rule_failure_is_included_by_real_analysis_units(experiment, monkeypatch, with_judge):
    spec = {"schema_version": 1, "key": "answer", "expected": [999], "match": "exact"}
    conn, data, run_id = prepare(experiment, ("info", spec),
                                deps=[answer('{"answer":[145]}'), answer('{"answer":[145]}')])
    monkeypatch.setattr("slotagent.grading.pack_classify.judge", lambda *_: Verdict("correct"))

    def capture(conn, value):
        assert any(c.gate and c.passed is False for c in value.conditions)
        if with_judge:
            value = replace(value, judge_model="mini", judge_settings={"votes": 3})
        verdict = classify(conn, value)
        assert verdict.judge_status == "ok"
        assert ("rule_conflict" in verdict.fail_tags) == with_judge
        return verdict

    grade(conn, run_id, classify=capture)
    grades = conn.execute("SELECT result_class,judge_status,success FROM sa_trial_grades WHERE grading_run_id=%s",
                          (run_id,)).fetchall()
    assert grades and all(row == ("wrong_assertion", "ok", False) for row in grades)
    candidate = conn.execute("SELECT experiment_candidate_id FROM sa_experiment_candidates "
                             "WHERE experiment_id=%s AND role='candidate'", (data["experiment"],)).fetchone()[0]
    units = conn.execute("SELECT included,exclude_reason FROM analysis_units(%s,%s)", (run_id, candidate)).fetchall()
    assert units and all(row == (True, None) for row in units)
