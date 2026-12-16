"""Real supplied malformed votes and saved rule/judge outcomes remain reproducible offline."""

import json
import sys
from pathlib import Path

import pytest

from slotagent.grading.pack_judge import parse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import review_judge_handoff as review  # noqa: E402

REPORT = review.read(ROOT / "docs/role2_judge_handoff_1203.json")


@pytest.mark.parametrize("case", REPORT["invalid_votes"], ids=lambda c: f"{c['trial_id']}:{c['question']}:{c['vote_no']}")
def test_actual_invalid_votes_are_not_silently_coerced(case):
    with pytest.raises(ValueError):
        parse(case["raw"], case["question"])


@pytest.mark.parametrize("case", REPORT["trials"], ids=lambda c: str(c["trial_id"]))
def test_saved_judgments_and_rule_results_reproduce_final_grade(case):
    expected = dict(case["recorded_final"])
    if case["trial_id"] in (14, 29):
        # rc-1.12의 관문 실패 분류만 갱신하고 과거 기록은 보존한다.
        expected["result_class"] = "wrong_assertion"
    assert review.replay(case, REPORT["settings"]) == expected


def test_supplied_counts_and_actual_format_blockers():
    assert REPORT["summary"] == {
        "trials": 30, "votes": 286, "invalid_votes": 14,
        "invalid_by_question": {"plan_steps": 8, "result_class": 6},
        "invalid_by_result_class": {"undecidable": 8, "partial": 5, "info_missing": 1},
        "recorded_final_matches": 30, "rule_undecidable_trials": 17,
        "blocked_rule_reasons": {"answer_not_json_object": 49},
        "blocked_answer_forms": {"code_fence": 16, "other_text": 1},
    }
    assert REPORT["model_api_calls"] == 0
    assert json.loads(REPORT["invalid_votes"][0]["raw"])["answer"] == "yes"


@pytest.mark.parametrize("grounded_regression", [False, True])
def test_bounded_judge_smoke_with_fake_model(tmp_path, monkeypatch, grounded_regression):
    import run_role2_judge_smoke as smoke

    from slotagent.common.llm import FakeModel, Reply

    replies = []
    questions = ("grounded",) if grounded_regression else smoke.QUESTIONS
    for control in smoke.cases(grounded_regression):
        for question in questions:
            answer = control["expected"][question][0]
            data = {"answer": answer, "quote": "synthetic test"}
            if question == "result_class":
                unknown = answer == "undecidable"
                data.update(result_class="ask_or_giveup" if unknown else answer,
                            first_fail_type=None if answer == "correct" else "final_answer",
                            judge_status="undecidable" if unknown else "ok")
            replies.extend(Reply(text=json.dumps(data)) for _ in range(3 if grounded_regression else 1))
    fake = FakeModel(replies)
    monkeypatch.setattr(smoke, "ProviderModel", lambda: fake)
    report = smoke.run(tmp_path / "judge.json", live=True, grounded_regression=grounded_regression)
    count = 12 if grounded_regression else 9
    assert report["summary"] == {"completed_calls": count, "format_valid": count, "expected_answer_matches": count}
    assert all(not request.get("require_tool") and not request["tools"] for request in fake.requests)


def test_grounded_regression_has_unseen_id_and_unseen_attribute_negative_controls():
    import run_role2_judge_smoke as smoke

    _, fresh, invented, state = smoke.cases(True)
    observed = {r["number"] for r in json.loads(fresh["input"]["trace"]["spans"][0]["tool_result"])}
    assert set(json.loads(fresh["input"]["trace"]["final_answer"])["answer"]) == observed
    assert set(json.loads(invented["input"]["trace"]["final_answer"])["answer"]) - observed
    assert "state" not in json.loads(state["input"]["trace"]["spans"][0]["tool_result"])[1]
    assert fresh["expected"]["grounded"] == ["yes"]
    assert invented["expected"]["grounded"] == state["expected"]["grounded"] == ["no"]
