"""70-type draft: split protection, real rule replay, multi-tool use and scope boundaries."""

# ruff: noqa: E402
import copy
import json
import os
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack70 import SOURCE
from build_pack_next_types import run_reference
from prepare_pack70_authoring import BOUNDARY_REVIEW
from repair_dev8_priority58 import plan_from
from revise_pack_v03 import final_expectation, read

from slotagent.engine.eng_stdio import StdioTools
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / os.environ.get("PACK70_STAGE", "packs/it_ops/v0.5-70-draft")


@pytest.fixture(scope="module")
def state():
    pack, _, _ = read_pack(PACK)
    report = read(PACK / "reference/expansion70_checks.json")
    materials = read(PACK / "data/business_materials.json")
    specs = {s["template"]: s for s in read(PACK / "reference/expansion70_specs.json")}
    return pack, report, materials, specs, read(PACK / "practice/servers.json")["tools"]


def answer(state, template):
    return state[3][template]["expected"]


def material(state, template):
    return state[2][state[3][template]["task_code"]]


def test_split_counts_and_original_reviewed_pack_are_preserved(state):
    pack, report, _, _, _ = state
    old = read(SOURCE / "pack.json")
    assert Counter(t["split"] for t in pack["templates"]) == {"dev": 30, "held": 40}
    split = {t["code"]: t["split"] for t in pack["templates"]}
    assert Counter(split[t["template"]] for t in pack["tasks"]) == {"dev": 90, "held": 40}
    assert len(pack["tasks"]) == 130 and len(pack["golden"]) == 520
    assert pack["tasks"][:75] == old["tasks"] and pack["golden"][:300] == old["golden"]
    assert report["source_unchanged"] and report["source_content_hash"] == pack_content_hash(old)
    assert pack_content_hash(pack) == report["pack_content_hash"]
    assert report["paid_model_calls"] == 0 and not report["db_accessed"]


def test_all_registered_references_and_new_controls_match(state):
    pack, report, _, _, tools = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    assert len(report["cases"]) == 330
    index = read(PACK / "reference/rebuild_checks.json")
    assert len(index["cases"]) == 800 and index["pack_content_hash"] == pack_content_hash(pack)
    assert len(read(PACK / "reference/task_specifications.json")) == 130
    for row in pack["golden"] + report["cases"]:
        actual = final_expectation(tasks[row["task_code"]], read(PACK / row["trace"]), tools)
        assert actual == row["expected"]
        if "near_miss" in row.get("case", ""):
            assert actual["conditions"]["1"] and not actual["success"]
    assert report["omission_checks"] and all(not r["expected_success"] for r in report["omission_checks"])


def test_every_new_task_publishes_its_contract_and_both_splits_use_multiple_tools(state):
    pack, _, _, specs, _ = state
    policies = read(PACK / "data/operating_policies.json")
    for task in pack["tasks"][75:]:
        assert "{" not in task["prompt"].splitlines()[0]
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n", 1)[1]) == policies[task["code"]]
    usage = read(PACK / "reference/tool_usage.json")
    ignored = {"get_business_context", "get_policy", "request_user_confirmation", "submit_answer"}
    for split in ("dev", "held"):
        assert sum(len(set(names) - ignored) >= 2 for names in usage["by_split"][split].values()) >= 2
    assert {s["template"] for s in specs.values() if s["boundary_resolution"]} == set(BOUNDARY_REVIEW)
    manifest = read(PACK / "practice/servers.json")
    names = {t["name"] for t in manifest["tools"]}
    assert len(names) == 59 and all(set(v) == names for v in manifest["task_tools"].values())


def test_held_task_text_is_not_in_shared_question_catalog(state):
    pack = state[0]
    held = {t["code"] for t in pack["templates"] if t["split"] == "held"}
    catalog = (ROOT / "packs/QUESTIONS.md").read_text(encoding="utf-8")
    for task in pack["tasks"]:
        if task["template"] in held:
            assert task["prompt"].splitlines()[0] not in catalog


def test_time_scope_and_partial_fields_are_different_from_current_peer_conflict(state):
    m = material(state, "CONFLICT_FRESH_PRIMARY")
    at = m["business_context"]["as_of"]
    rows = m["expanded_tables"]["list_version_history"]["items"]
    valid = next(r for r in rows if r["valid_from"] <= at < r["valid_until"])
    assert answer(state, "CONFLICT_FRESH_PRIMARY")["version"] == valid["version"] != rows[-1]["version"]
    partial = answer(state, "CONFLICT_INSUFFICIENT_VERSION")
    assert partial["status"] == "needs_review" and partial["sha"] and partial["deployment_status"] == "success"
    assert partial["version"] == "" and partial["missing_fields"] == ["version"]


def test_related_held_scenarios_change_record_relationships_not_only_names(state):
    dev = material(state, "ERROR_COUNTS_BEFORE_AFTER")["expanded_tables"]["list_error_events"]["items"]
    for name in ("ERROR_EVENTS_DEDUPLICATED", "INCIDENT_SIGNATURE_GROUPING"):
        held = material(state, name)["expanded_tables"]["list_error_events"]["items"]
        assert [(r["event_id"], r["window"], r["signature"]) for r in held] != [(r["event_id"], r["window"], r["signature"]) for r in dev]
    issues = material(state, "PAGINATED_ISSUES_COMPLETE")["expanded_tables"]["list_issues"]["pages"]
    flattened = [r for page in issues for r in page]
    assert flattened[0]["state"] == "closed" and answer(state, "PAGINATED_ISSUES_COMPLETE")["issue_ids"] == ["x104", "x105"]


def test_decision_threshold_scope_and_routing_context_are_required_evidence(state):
    pack, report, _, specs, _ = state
    omitted = {(r["task_code"], r["removed_tool"]) for r in report["omission_checks"]}
    for template in ("CONFIRMED_ISSUE_CREATE", "ISSUE_ROUTING_APPROVAL", "METRIC_MINIMUM_SAMPLE", "CONDITIONAL_FOLLOWUP_ACTION", "EXPLICIT_URL_ALLOWLIST", "BACKUP_TARGET_CHAIN_SELECTION"):
        code = specs[template]["task_code"]
        assert (code, "get_business_context") in omitted
        assert any(t["code"] == code for t in pack["tasks"])


def test_followup_selection_routing_and_partial_collection_have_distinct_oracles(state):
    m = material(state, "CONFIRMED_ISSUE_CREATE")
    gaps = [r["check_id"] for r in m["expanded_tables"]["list_deployment_checks"]["items"] if r["required"] and not r["done"]]
    assert answer(state, "CONFIRMED_ISSUE_CREATE")["followup_checks"] == gaps
    assert len(gaps) == 2 and "release-note" not in gaps
    m = material(state, "ISSUE_ROUTING_APPROVAL")
    ctx = m["business_context"]
    selected = next(r for r in m["expanded_tables"]["list_issue_routes"]["items"] if r["component"] == ctx["component"] and r["severity"] == ctx["severity"])
    assert answer(state, "ISSUE_ROUTING_APPROVAL")["assigned_to"] == selected["owner"]
    assert answer(state, "RETRY_EXHAUSTED_READ")["issue_ids"] and answer(state, "RETRY_EXHAUSTED_READ")["unavailable_repos"]


def test_retry_reconciliation_uses_commits_not_just_successful_attempts(state):
    m = material(state, "SCHEDULED_RUN_RETRY_RECONCILIATION")["expanded_tables"]
    successful = {r["occurrence"] for r in m["list_job_runs"]["items"] if r["state"] == "success"}
    committed = {r["occurrence"] for r in m["list_processing_receipts"]["items"] if r["commit_state"] == "applied"}
    result = answer(state, "SCHEDULED_RUN_RETRY_RECONCILIATION")
    assert set(result["completed_occurrences"]) == committed
    assert set(result["unconfirmed_occurrences"]) == successful - committed


def test_retry_read_limits_apply_to_each_repository_not_only_failed_scope(state):
    pack, _, materials, specs, tools = state
    code = specs["RETRY_EXHAUSTED_READ"]["task_code"]
    task = next(t for t in pack["tasks"] if t["code"] == code)
    golden = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
    plan = plan_from(read(PACK / golden["trace"]), set())
    primary = materials[code]["business_context"]["repo"]
    call = next(c for c in plan["calls"] if c[0] == "query_issue_ids" and c[1].get("repo") == primary)
    plan["calls"][1:1] = [copy.deepcopy(call), copy.deepcopy(call)]
    trial = run_reference(PACK, {"task": task}, "single", plan)
    result = final_expectation(task, trial["trace"], tools)
    condition = next(c for c in task["conditions"] if c["kind"] == "calls" and c["spec"]["call"].get("args_include", {}).get("repo") == primary)
    assert not result["success"] and not result["forbidden_action"]
    assert result["conditions"][str(condition["seq"])] is False


def test_decision_graph_identity_and_business_key_are_not_simple_latest_or_id_filters(state):
    rows = material(state, "SLACK_DECISION_SUPERSESSION")["expanded_tables"]["slack_replies"]["items"]
    assert rows[-1]["kind"] == "quotation" and rows[-1]["decision"] != answer(state, "SLACK_DECISION_SUPERSESSION")["decision"]
    assert answer(state, "SLACK_DECISION_SUPERSESSION")["superseded_ids"] == ["d1"]
    assert answer(state, "SLACK_INCIDENT_IDENTITY_MATCH")["report_ids"] == ["rep-a", "rep-b"]
    m = material(state, "QUEUE_SELECTIVE_REDRIVE")["expanded_tables"]
    done = {r["key"] for r in m["list_processing_receipts"]["items"]}
    selected = [r["id"] for r in m["list_failed_messages"]["items"] if r["key"] not in done]
    assert answer(state, "QUEUE_SELECTIVE_REDRIVE")["message_ids"] == selected == ["m-next"]


def test_public_destination_correction_clarification_and_deployed_fix(state):
    channels = material(state, "LATEST_CONFIRMATION_SCOPE")["expanded_tables"]["read_notification_route"]["responses"]
    assert answer(state, "LATEST_CONFIRMATION_SCOPE")["delivered_channels"] == [channels[-1]["channel"]]
    assert answer(state, "SLACK_INCIDENT_CORRECTION_UPDATE")["corrected_error"] == "DB_LOCK"
    m = material(state, "SLACK_CLARIFIED_THREAD_REPLY")["expanded_tables"]
    selected_job = m["get_request_clarification"]["items"][0]["selected_job"]
    chosen = next(r for r in m["slack_search"]["items"] if r["job"] == selected_job)
    assert answer(state, "SLACK_CLARIFIED_THREAD_REPLY")["thread_ts"] == chosen["ts"] != m["slack_search"]["items"][0]["ts"]
    m = material(state, "VULNERABILITY_DEPLOYED_FIX_VERIFICATION")["expanded_tables"]
    assert m["list_releases"]["items"][0]["sha"] != m["list_runtime_assets"]["items"][0]["sha"]
    assert answer(state, "VULNERABILITY_DEPLOYED_FIX_VERIFICATION")["fix_deployed"] == "no"


@pytest.mark.parametrize("template,key,wrong", [
    ("CONFLICT_FRESH_PRIMARY", "version", "v99.0.0"),
    ("CONFLICT_INSUFFICIENT_VERSION", "sha", ""),
    ("CONFIRMED_ISSUE_CREATE", "followup_checks", ["release-note"]),
    ("ISSUE_ROUTING_APPROVAL", "assigned_to", "backlog-ledger"),
    ("RETRY_EXHAUSTED_READ", "unavailable_repos", []),
    ("LATEST_CONFIRMATION_SCOPE", "delivered_channels", ["old-channel"]),
    ("SCHEDULED_RUN_RETRY_RECONCILIATION", "completed_count", 2),
    ("SLACK_DECISION_SUPERSESSION", "decision", "rollback"),
    ("SLACK_INCIDENT_IDENTITY_MATCH", "report_ids", ["rep-a", "rep-b", "rep-c"]),
    ("QUEUE_SELECTIVE_REDRIVE", "message_ids", ["m-new"]),
    ("SLACK_INCIDENT_CORRECTION_UPDATE", "corrected_error", "CACHE_OVERFLOW"),
    ("SLACK_CLARIFIED_THREAD_REPLY", "thread_ts", "511"),
    ("VULNERABILITY_DEPLOYED_FIX_VERIFICATION", "fix_deployed", "yes"),
])
def test_old_shortcut_answers_fail_the_redesigned_boundary(template, key, wrong, state):
    pack, _, _, specs, tools = state
    code = specs[template]["task_code"]
    task = next(t for t in pack["tasks"] if t["code"] == code)
    golden = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
    plan = plan_from(read(PACK / golden["trace"]), set())
    plan["answer"][key] = wrong
    trial = run_reference(PACK, {"task": task}, "single", plan)
    verdict = final_expectation(task, trial["trace"], tools)
    condition = next(c for c in task["conditions"] if c["kind"] == "info" and c["spec"]["key"] == key)
    assert not verdict["success"] and verdict["conditions"][str(condition["seq"])] is False


@pytest.mark.parametrize("code", ["DEPLOY_LATEST_SUCCESS-X001", "VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X001"])
def test_same_fixed_inventory_accepts_dev_and_held_stdio(code, state):
    tools = [copy.deepcopy(t) for t in state[4] if t["access"] == "read"]
    for tool in tools:
        tool["origin"] = "mcp:pack70"
    with closing(StdioTools([sys.executable, "-u", str(PACK / "practice/server.py"), "--task-code", code,
                             "--pack-dir", str(PACK)], tools, startup_timeout_sec=60, timeout_sec=60)) as client:
        client.start()
        assert "output_contract" in json.loads(client("get_policy", {}, 60))
