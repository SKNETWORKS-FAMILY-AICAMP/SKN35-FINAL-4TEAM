"""Counterexamples for the proposed inclusion contract; active grading is unchanged."""

import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from slotagent.grading.eng_rules import RulePolicyRequired

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from review_grading_contract import contains_required  # noqa: E402


@pytest.mark.parametrize(("actual", "expected", "passed"), [
    (["settlement", "09:30", "실행기록 없음"], ["settlement", "09:30"], True),
    (["settlement"], ["settlement", "09:30"], False),
    (["r-search"], ["search"], False),
    ([True], [1], False),
    ([1.0], [1], False),
    (["r2", "r1", "r1"], ["r1", "r2"], True),
    ("r1", ["r1"], False),
    (None, ["r1"], False),
])
def test_membership_is_not_substring_alias_or_truth_judgment(actual, expected, passed):
    spec = {"key": "facts", "expected": expected, "match": "set_contains"}
    assert contains_required(spec, json.dumps({"facts": actual})) is passed


def test_prohibited_array_member_cannot_hide_in_extras():
    spec = {"key": "facts", "expected": ["r1"], "match": "set_contains", "must_not": ["fake"]}
    assert not contains_required(spec, '{"facts":["r1","fake"]}')
    with pytest.raises(RulePolicyRequired):
        contains_required(spec, '{"facts":["r1"],"facts":[]}')


def test_proposed_schema_and_recorded_counterexamples():
    report = json.loads((ROOT / "docs/role2_grading_contract_proposal_1203.json").read_text(encoding="utf-8"))
    schema = report["schema_proposal"]
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator({**schema, "$ref": "#/$defs/info"})
    for row in report["rows"]:
        validator.validate(row["proposal_spec"])
        assert row["final_grade_changed"] is False
    assert list(validator.iter_errors({"schema_version": 1, "key": "facts", "expected": "r1", "match": "set_contains"}))
    # Inclusion cannot prove truth: a false extra must still be rejected by grounded.
    assert contains_required({"key": "facts", "expected": ["r1"], "match": "set_contains"},
                             '{"facts":["r1","invented assertion"]}')


def test_all_new_task_required_facts_remain_required():
    pack = json.loads((ROOT / "packs/it_ops/v0.2/pack.json").read_text(encoding="utf-8"))
    count = 0
    for task in pack["tasks"]:
        for condition in task["conditions"]:
            if condition["spec"].get("key") != "facts":
                continue
            spec = {**condition["spec"], "match": "set_contains"}
            expected = spec["expected"]
            assert contains_required(spec, json.dumps({"facts": expected}))
            assert contains_required(spec, json.dumps({"facts": [*expected, "UNVERIFIED_EXTRA"]}))
            for missing in expected:
                assert not contains_required(spec, json.dumps({"facts": [v for v in expected if v != missing]}))
            count += 1
    assert count == 60


def test_contract_review_refuses_held_input(tmp_path):
    from review_grading_contract import build

    pack = json.loads((ROOT / "packs/it_ops/v0.2/pack.json").read_text(encoding="utf-8"))
    held = {t["code"] for t in pack["templates"] if t["split"] == "held"}
    code = next(t["code"] for t in pack["tasks"] if t["template"] in held)
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"rows": [{"task_code": code}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="dev tasks"):
        build(source)


def test_output_review_and_engine_handoff_cover_all_new_tasks():
    report = json.loads((ROOT / "docs/role2_contract_review_rc111_1203.json").read_text(encoding="utf-8"))
    rows = report["output_contract_review"]["tasks"]
    assert len(rows) == len({r["task_code"] for r in rows}) == 60
    assert all(len(r["facts_review"]) == len(r["expected"]["facts"]) for r in rows)
    findings = report["output_contract_review"]["findings"]
    flagged = {c for finding in findings for c in finding.get("tasks", [])}
    assert {"CLOUD_COST_ATTRIBUTION-004", "CLOUD_COST_ATTRIBUTION-005"} <= flagged
    connection = report["truth_judge_connection"]
    assert "requires_truth_judge" in connection["role1_field"]
    assert "do not activate" in connection["integration_pending"]
