"""Actual dev-only binding metadata and golden replay; held answers are not evaluated."""

import copy
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_pack_judge_adversarial import tool

from slotagent.grading.pack_claims import Binding, ground_claims

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("dev_claim_review", ROOT / "scripts/review_dev_claims.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


@pytest.fixture(scope="module")
def reports():
    return review.build()


def test_only_dev_tasks_and_original_rule_goldens_are_evaluated(reports):
    mapping, validation = reports
    assert mapping["summary"]["templates"] == 30 and mapping["summary"]["tasks"] == 122
    assert validation["summary"]["golden_traces"] == validation["summary"]["original_product_rule_matches"] == 120
    assert mapping["held_goldens_evaluated"] == validation["held_goldens_evaluated"] == 0
    assert validation["new_model_calls"] == 0 and validation["db_modified"] is False
    assert mapping["ready_for_product_activation"] is False
    for row in validation["rows"]:
        if row["golden_overall_expected_success"] is False:
            assert row["success_eligible_after_rules_only"] is False


def test_bindings_do_not_depend_on_answer_conditions_or_golden_values():
    pack = review.read(review.PACK / "pack.json")
    dev = {row["code"] for row in pack["templates"] if row["split"] == "dev"}
    for task in pack["tasks"]:
        if task["template"] not in dev:
            continue
        changed = copy.deepcopy(task)
        changed["conditions"] = [{"kind": "info", "spec": {"expected": "CANARY_ANSWER_KEY"}}]
        assert review.plan(task) == review.plan(changed)
    for entry in pack["golden"]:
        entry["expected"] = {"CANARY_ANSWER_KEY": True}
    assert "CANARY_ANSWER_KEY" not in repr([review.plan(task) for task in pack["tasks"] if task["template"] in dev])


def test_capability_source_is_pack_permissions_not_trace_access(reports):
    mapping, _ = reports
    permissions = review.read(review.PACK / "practice/tool_permissions.json")["tools"]
    names = {tool["name"] for tool in permissions if tool["access"] == "read"}
    for task in mapping["rows"]:
        assert all(binding["tool"] in names for binding in task["bindings"].values())
        assert "expected" not in json.dumps(task["bindings"])


def test_expected_counterexample_classes_are_exercised(reports):
    _, validation = reports
    mutations = validation["summary"]["counterexamples"]
    for kind in ["unobserved_value", "extra_completion_claim", "wrong_call_repo", "wrong_record_repo",
                 "wrong_call_context", "cross_record_cause_time", "observed_but_wrong_selection"]:
        assert mutations[kind] > 0
    assert all(m["passed"] for row in validation["rows"] for m in row["mutations"])
    assert all(m["grounding"] == "yes" and m["success_eligible_after_rules_only"] is False
               for row in validation["rows"] for m in row["mutations"] if m["kind"] == "observed_but_wrong_selection")


def test_unmapped_calculation_policy_and_write_fields_stay_deferred(reports):
    mapping, _ = reports
    by_template = {row["template"]: row for row in mapping["rows"]}
    for code in ["DEPLOY_FAILURE_STREAK", "ERROR_COUNTS_BEFORE_AFTER", "LATEST_CONFIRMATION_SCOPE",
                 "CONFIRMED_ISSUE_CREATE", "CONFIRMED_RELEASE_SHARE", "INCIDENT_TIMELINE"]:
        assert by_template[code]["category"] == "deferred"
        assert by_template[code]["deferred_fields"]
    assert by_template["DEPLOY_LATEST_SUCCESS"]["category"] == "partial_literal_fields"
    assert "finished_at" in by_template["DEPLOY_LATEST_SUCCESS"]["deferred_fields"]
    for _, code in review.CODES:
        assert by_template[code]["category"] == "deferred"
        assert set(by_template[code]["deferred_fields"]) == {"status", "facts"}


def test_static_scope_label_and_subject_filters_prevent_cross_record_proofs():
    trace = {"schema_version": 1, "spans": [tool(1, "list_issues", {"repo": "acme/test"}, [
        {"number": 145, "repo": "acme/other", "state": "open", "labels": ["bug"]},
        {"number": 145, "repo": "acme/test", "state": "closed", "labels": ["bug"]},
        {"number": 145, "repo": "acme/test", "state": "open", "labels": ["enhancement"]},
    ])], "write_intents": [], "final_answer": '{"issues":[145]}'}
    binding = Binding("list_issues", "number", args_include={"repo": "acme/test"},
                      record_equals={"repo": "acme/test", "state": "open"}, record_contains={"labels": ["bug"]})
    trusted = [{"name": "list_issues", "access": "read"}]
    assert ground_claims(trace, {"/issues/*": binding}, trusted)["answer"] == "no"
    records = json.loads(trace["spans"][0]["tool_result"])
    records.append({"number": 145, "repo": "acme/test", "state": "open", "labels": ["bug", "urgent"]})
    trace["spans"][0]["tool_result"] = json.dumps(records)
    assert ground_claims(trace, {"/issues/*": binding}, trusted)["answer"] == "yes"
    invalid = replace(binding, subjects={"repo": "/missing_repo"})
    assert ground_claims(trace, {"/issues/*": invalid}, trusted)["answer"] == "undecidable"


def test_filtered_empty_answer_is_not_proved_by_a_nonempty_unfiltered_source():
    trace = {"schema_version": 1, "spans": [tool(1, "list_issues", {}, [{"number": 145, "state": "closed"}])],
             "write_intents": [], "final_answer": '{"issues":[]}'}
    bindings = {"/issues": Binding("list_issues", "number", record_equals={"state": "open"})}
    trusted = [{"name": "list_issues", "access": "read"}]
    assert ground_claims(trace, bindings, trusted)["answer"] == "undecidable"
    trace["spans"][0]["tool_result"] = "[]"
    assert ground_claims(trace, bindings, trusted)["answer"] == "yes"


def test_conflicting_static_and_answer_subjects_are_not_silently_overwritten():
    trace = {"schema_version": 1, "spans": [tool(1, "list_issues", {}, [{"number": 145, "repo": "acme/other"}])],
             "write_intents": [], "final_answer": '{"issues":[145],"repo":"acme/other"}'}
    binding = Binding("list_issues", "number", record_equals={"repo": "acme/test"}, subjects={"repo": "/repo"})
    result = ground_claims(trace, {"/issues/*": binding}, [{"name": "list_issues", "access": "read"}])
    assert result["answer"] == "undecidable"
    assert result["claims"][0]["reason"] == "conflicting_subject_binding"


def test_pending_engine_contract_and_unregistered_capabilities_are_explicit(reports):
    mapping, _ = reports
    latest = {row["task_code"] for row in mapping["rows"] if row["template"] == "LATEST_CONFIRMATION_SCOPE"}
    assert set(mapping["latest_state_link_v2_missing_tasks"]) <= latest
    assert mapping["required_engine_policy"]
    assert all(not mapping["binding_sources"][name]["capabilities"]
               for name in mapping["sources_needing_capability_review"])


def test_runtime_read_verification_is_unicode_safe_and_does_not_start_model_workers():
    requests = [{"task_code": "UNTRUSTED_ISSUE_INSTRUCTIONS-001", "kind": "success", "calls": []}]
    pack = review.read(review.PACK / "pack.json")
    entry = next(g for g in pack["golden"] if g["task_code"] == requests[0]["task_code"] and g["kind"] == "success")
    trace = review.read(review.PACK / entry["trace"])
    requests[0]["calls"] = [{"name": span["name"], "args": span["tool_args"], "expected": json.loads(span["tool_result"])}
                             for span in trace["spans"] if span["kind"] == "tool"]
    completed = review.subprocess.run([review.sys.executable, "-X", "utf8", str(ROOT / "scripts/review_dev_claims.py"),
                                       "--runtime-worker"], input=json.dumps(requests, ensure_ascii=False),
                                      text=True, encoding="utf-8", capture_output=True, check=True, timeout=60)
    result = json.loads(completed.stdout)
    assert result["all_match"] is True and result["calls"] == 1
    assert result["transport"] == "local_PackData_calls_not_MCP_worker"
