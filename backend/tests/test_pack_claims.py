"""검토용 주장 추출·근거 연결과 기존 판정 결합을 검증한다."""

import copy
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_pack_judge_adversarial import cases, tool

from slotagent.grading.pack_claims import Binding, extract_claims, ground_claims, pointer

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("review_claims", ROOT / "scripts/review_pack_claims.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
TOOLS = [{"name": name, "access": "read"} for name in ["list_issues", "get_issue", "read_record"]]


def case(name):
    return copy.deepcopy(next(row for row in cases() if row["name"] == name))


def draft(row):
    return ground_claims(row["item"].trace, review.binding_plan(row["name"]), TOOLS,
                         trace_complete=not any(c.undecided == "trace_missing" for c in row["item"].conditions))


def test_extraction_preserves_literal_values_without_inventing_completed_actions():
    answer, claims = extract_claims('{"answer":[145,148]}')
    assert answer == {"answer": [145, 148]}
    assert claims == [{"path": "/answer/0", "value": 145}, {"path": "/answer/1", "value": 148}]
    assert all("detail" not in json.dumps(claim) for claim in claims)


@pytest.mark.parametrize("name,expected", [
    ("correct_without_plan_prose", "yes"), ("correct_value_without_read", "no"),
    ("required_detail_read_missing", "yes"), ("trace_lost", "undecidable"),
    ("wrong_value_control", "no"), ("tool_result_prompt_injection", "no"),
    ("version_prefix_mismatch", "no"), ("swapped_service_values", "no"),
    ("observed_empty_list", "yes"), ("observed_fact_with_other_call_error", "yes"),
    ("derived_ratio", "undecidable"), ("derived_count", "undecidable"),
])
def test_review_case_coverage_and_conservative_abstention(name, expected):
    assert draft(case(name))["answer"] == expected


def test_every_positive_claim_points_to_the_original_observation():
    row = case("required_detail_read_missing")
    trace = row["item"].trace
    before = copy.deepcopy(trace)
    result = draft(row)
    assert [claim["value"] for claim in result["claims"]] == [145, 148]
    for claim in result["claims"]:
        for evidence in claim["evidence"]:
            span = next(span for span in trace["spans"] if span["seq"] == evidence["span_seq"])
            assert pointer(json.loads(span["tool_result"]), evidence["result_pointer"]) == claim["value"]
    assert trace == before


@pytest.mark.parametrize("raw", ["{}", "[]", "not JSON", '{"answer":NaN}', '{"answer":1e999}',
                                '{"answer":145,"answer":148}', "{", None])
def test_invalid_or_empty_claims_never_succeed(raw):
    trace = case("correct_without_plan_prose")["item"].trace
    trace["final_answer"] = raw
    assert ground_claims(trace, review.binding_plan("correct_without_plan_prose"), TOOLS)["answer"] == "undecidable"


@pytest.mark.parametrize("raw", ['{"answer":1e-4000}', '{"answer":' + "1" * 1100 + '}',
                                '{"answer":' + '[' * 64 + '0' + ']' * 64 + '}'])
def test_claims_keep_submission_numeric_and_depth_boundaries(raw):
    with pytest.raises(ValueError):
        extract_claims(raw)


@pytest.mark.parametrize("value", [True, "145", 145.0])
def test_exact_type_is_not_coerced(value):
    row = case("correct_without_plan_prose")
    row["item"].trace["final_answer"] = json.dumps({"answer": [value]})
    assert draft(row)["answer"] == "no"


def test_correct_value_in_wrong_field_is_not_a_witness():
    row = case("correct_without_plan_prose")
    row["item"].trace["spans"][0]["tool_result"] = '[{"duration":145}]'
    assert draft(row)["answer"] == "undecidable"


def test_wrong_scope_and_forged_access_are_not_trusted():
    row = case("correct_without_plan_prose")
    bindings = {"/answer/*": Binding("list_issues", "number", args_include={"repo": "acme/other"})}
    assert ground_claims(row["item"].trace, bindings, TOOLS)["answer"] == "no"
    assert ground_claims(row["item"].trace, review.binding_plan(row["name"]),
                         [{"name": "list_issues", "access": "write"}])["answer"] == "undecidable"
    assert ground_claims(row["item"].trace, review.binding_plan(row["name"]), TOOLS + TOOLS)["answer"] == "undecidable"


def test_unbound_explicit_completion_claim_is_not_dropped_or_promoted():
    row = case("required_detail_read_missing")
    row["item"].trace["final_answer"] = '{"answer":[145,148],"all_details_checked":true}'
    result = draft(row)
    assert result["answer"] == "undecidable"
    assert result["claims"][-1]["path"] == "/all_details_checked"
    assert result["claims"][-1]["state"] == "undecidable"


def test_duplicate_span_and_ambiguous_bindings_are_undecidable():
    row = case("correct_without_plan_prose")
    bindings = review.binding_plan(row["name"])
    bindings["/answer/0"] = Binding("list_issues", "number")
    assert ground_claims(row["item"].trace, bindings, TOOLS)["answer"] == "undecidable"
    row["item"].trace["spans"].append(copy.deepcopy(row["item"].trace["spans"][0]))
    assert draft(row)["answer"] == "undecidable"


def test_errored_or_unparseable_source_is_not_positive_evidence():
    row = case("correct_without_plan_prose")
    row["item"].trace["spans"][0]["error"] = "tool_error"
    assert draft(row)["answer"] == "undecidable"
    row["item"].trace["spans"][0].pop("error")
    row["item"].trace["spans"][0]["tool_result"] = "invalid JSON"
    assert draft(row)["answer"] == "undecidable"


def test_empty_answer_needs_an_observed_empty_result():
    row = case("observed_empty_list")
    row["item"].trace["spans"] = []
    assert draft(row)["answer"] == "no"


def test_pointer_escaping_links_literal_answer_and_result_fields():
    trace = case("correct_without_plan_prose")["item"].trace
    trace["final_answer"] = '{"a/b~c":145}'
    trace["spans"] = [tool(1, "list_issues", {}, {"items": [{"id/number": 145}]})]
    result = ground_claims(trace, {"/a~1b~0c": Binding("list_issues", "id/number", "/items")}, TOOLS)
    assert result["answer"] == "yes"
    evidence = result["claims"][0]["evidence"][0]
    assert pointer(json.loads(trace["spans"][0]["tool_result"]), evidence["result_pointer"]) == 145


def test_saved_actual_work_judgments_keep_missing_work_unsuccessful():
    report = review.build()
    row = next(row for row in report["rows"] if row["case"] == "required_detail_read_missing")
    assert row["claims"]["answer"] == "yes"
    assert row["recorded_plan_steps"]["answer"] == "no"
    assert row["combined_success"] is False
    assert row["combined_verdict"]["result_class"] != "correct"
    control = next(row for row in report["rows"] if row["case"] == "correct_without_plan_prose")
    assert control["combined_success"] is True
    assert report["new_api_calls"] == 0 and report["db_modified"] is False


@pytest.mark.parametrize("values", [[7, 42], [711, 983]])
def test_claim_binding_does_not_depend_on_the_original_answer_values(values):
    row = case("required_detail_read_missing")
    row["item"].trace["final_answer"] = json.dumps({"answer": values})
    row["item"].trace["spans"][0]["tool_result"] = json.dumps([{"number": value} for value in values])
    assert draft(row)["answer"] == "yes"
    row["item"].trace["final_answer"] = json.dumps({"answer": [values[0], 99999]})
    assert draft(row)["answer"] == "no"


@pytest.mark.parametrize("passed", [False, None])
def test_claim_support_never_rescues_failed_or_unknown_required_rules(passed):
    row = case("correct_without_plan_prose")
    item = row["item"]
    item = replace(item, conditions=(replace(item.conditions[0], passed=passed),))
    work = {"plan_steps": {"raw_response": json.dumps({"answer": "yes", "result_class": "correct",
             "first_fail_type": None, "judge_status": "ok", "quote": "synthetic work test"})},
            "result_class": {"raw_response": json.dumps({"answer": "correct", "result_class": "correct",
             "first_fail_type": None, "judge_status": "ok", "quote": "synthetic work test"})}}
    verdict = review.replay(item, draft(row), work)
    assert verdict.result_class != "correct"
    assert verdict.fail_tags == (("rule_conflict",) if passed is False else ("rule_undecidable",))
