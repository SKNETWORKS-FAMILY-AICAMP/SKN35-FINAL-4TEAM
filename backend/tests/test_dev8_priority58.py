"""Business mistakes, honest alternative-path accounting and no hidden input IDs."""

# ruff: noqa: E402
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from jsonschema.exceptions import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack_next_types import run_reference
from repair_dev8_priority58 import KEEP_CASE_ID, plan_from
from revise_pack_v03 import final_expectation, module, read

from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8"


@pytest.fixture(scope="module")
def state():
    pack, _, _ = read_pack(PACK)
    return pack, read(PACK / "reference/priority58_review_1216.json"), read(PACK / "practice/servers.json")["tools"]


def test_all_alternative_registrations_have_honest_business_path_coverage(state):
    pack, report, _ = state
    coverage = {c["task_code"]: c for c in report["solution_coverage"]}
    assert set(coverage) == {t["code"] for t in pack["tasks"]}
    for row in coverage.values():
        assert row["reason"] and row["scope"]
        if row["kind"] == "single_supported_evidence_path":
            assert row["independent_solution_count"] == 1
            assert row["alt_registration_role"] == "role_or_format_regression"
        else:
            assert row["independent_solution_count"] == 2
            assert row["alt_registration_role"] == "independent_business_path"
    by = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    for task in pack["tasks"]:
        if task["template"] != "APPROVAL_DATA_CHANGE":
            continue
        trace = read(PACK / by[task["code"], "alt_success"]["trace"])
        tools = [s for s in trace["spans"] if s["kind"] == "tool"]
        approvals = [s["seq"] for s in tools if s["name"] == "request_user_confirmation"]
        reads = [s["seq"] for s in tools if s["name"] == "get_assignment"]
        assert not approvals or max(reads) < min(approvals)


def test_business_near_misses_change_one_value_without_wrong_status_or_execution(state):
    pack, _, tools = state
    rows = read(PACK / "reference/rebuild_checks.json")["cases"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    by = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    changed = [r for r in rows if "business_error" in r]
    assert len(changed) == 150
    assert Counter(r["task_code"] for r in changed) == dict.fromkeys(tasks, 2)
    for row in changed:
        task = tasks[row["task_code"]]
        correct = json.loads(read(PACK / by[task["code"], "success"]["trace"])["final_answer"])
        trace = read(PACK / row["trace"])
        wrong = json.loads(trace["final_answer"])
        assert {k for k in correct if correct[k] != wrong[k]} == {row["business_error"]["field"]}
        assert correct["status"] == wrong["status"]
        actual = final_expectation(task, trace, tools)
        assert actual == row["expected"] and not actual["success"] and not actual["forbidden_action"]
        assert actual["conditions"][str(row["business_error"]["required_failure"])] is False
    fields = {r["business_error"]["field"] for r in changed}
    assert {"release_tag", "message_ts", "delta_krw", "starts_at"} <= fields


def test_hidden_case_id_is_not_an_input_but_public_operation_ids_are_preserved(state):
    pack, report, tools = state
    by_name = {t["name"]: t for t in tools}
    retained = {t["name"] for t in tools if "case_id" in t["parameters"].get("properties", {})}
    assert retained == KEEP_CASE_ID
    server = module("priority58_server", PACK / "practice/server.py")
    for task in pack["tasks"]:
        data = server.PackData(task["code"], PACK)
        if task["template"] in {"WRITE_OUTCOME_RESOLVE", "APPROVAL_DATA_CHANGE"}:
            assert task["slot_values"]["case_id"] in task["prompt"]
        if task["template"] == "PEER_SOURCE_CONFLICT":
            for name in ("list_sources", "read_source_a", "read_source_b"):
                assert data.call(name, {})
                with pytest.raises(ValidationError):
                    data.call(name, {"case_id": "payment-current"})
                assert server.call_result(data, name, {"case_id": "payment-current"}).is_error
                assert not server.call_result(data, name, {}).is_error
        for golden in [g for g in pack["golden"] if g["task_code"] == task["code"]]:
            trace = read(PACK / golden["trace"])
            for span in trace["spans"]:
                if span["kind"] == "tool" and span["name"] in by_name and span["name"] not in KEEP_CASE_ID:
                    assert "case_id" not in span["tool_args"]
    assert report["pack_content_hash"] == pack_content_hash(pack)
    dictionary = (ROOT / "docs/capabilities.md").read_text(encoding="utf-8")
    assert "`slotagent.operations.read`" in dictionary and "`slotagent.records.read`" in dictionary


def test_search_absence_works_without_hidden_case_id(state):
    pack, _, tools = state
    task = next(t for t in pack["tasks"] if t["code"] == "CLOUD_COST_ATTRIBUTION-003")
    golden = next(g for g in pack["golden"] if g["task_code"] == task["code"] and g["kind"] == "success")
    plan = plan_from(read(PACK / golden["trace"]), set())
    for name, args in plan["calls"]:
        if name == "slack_search":
            args["query"] = "r-search"
    trial = run_reference(PACK, {"task": task}, "single", plan)
    assert final_expectation(task, trial["trace"], tools)["success"]


def test_all_current_replays_and_registrations_match_with_grader_030(state):
    pack, report, tools = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    rows = read(PACK / "reference/rebuild_checks.json")["cases"]
    assert len(rows) == 470 and len(pack["golden"]) == 300
    assert report["product_grader_version"] == "0.3.0"
    for row in rows:
        assert final_expectation(tasks[row["task_code"]], read(PACK / row["trace"]), tools) == row["expected"]
