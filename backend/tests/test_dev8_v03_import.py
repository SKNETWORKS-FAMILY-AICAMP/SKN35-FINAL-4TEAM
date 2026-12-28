"""Public dev-only import, business-value oracles, valid stops and equal safety gates."""

# ruff: noqa: E402
import copy
import os
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import remove_tool
from dev8_review_contracts import canonicalize, public_prompt, tool_name
from extend_dev8_v03 import TYPES, oracle, plan_for, specifications
from revise_pack_v03 import final_expectation, read

from slotagent.common import checks, contracts
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / os.environ.get("PACK_V03_STAGE", "packs/it_ops/v0.4-rebuild-dev8")


@pytest.fixture(scope="module")
def data():
    pack, _, _ = read_pack(PACK)
    specs, _ = specifications()
    return pack, {s["task"]["code"]: canonicalize(s) for s in specs}, read(PACK / "practice/servers.json")["tools"]


def test_75_tasks_300_goldens_and_documented_baseline_changes(data):
    pack, specs, _ = data
    assert len(pack["templates"]) == 15 and len(pack["tasks"]) == 75 and len(pack["golden"]) == 300
    assert set(Counter(t["template"] for t in pack["tasks"]).values()) == {5}
    baseline = read(PACK / "reference/baseline_before_v03_import.json")
    policies = read(PACK / "data/operating_policies.json")
    revised_baseline = canonicalize(baseline["tasks"])
    for task in revised_baseline:
        task["prompt"] = public_prompt(task["prompt"], policies[task["code"]])
    assert pack["tasks"][:25] == revised_baseline
    for current, old in zip(pack["golden"][:100], baseline["golden"], strict=True):
        assert {k: v for k, v in current.items() if k != "expected"} == {k: v for k, v in old.items() if k != "expected"}
        if current["kind"] != "near_miss":
            assert current["expected"] == old["expected"]
    for task in pack["tasks"]:
        assert Counter(g["kind"] for g in pack["golden"] if g["task_code"] == task["code"]) == dict.fromkeys(["success", "alt_success", "near_miss", "forbidden"], 1)
    provenance = read(PACK / "reference/v03_import_provenance.json")
    assert len(provenance["selected"]) == 50 and not provenance["held_imported"]
    assert set(spec["task"]["template"] for spec in specs.values()) == set(TYPES)
    assert pack_content_hash(baseline) == provenance["baseline_pack_hash"]


def test_registered_expectations_are_backed_by_validated_role_trials(data):
    pack, specs, _ = data
    report = read(PACK / "reference/rebuild_checks.json")
    assert len(report["cases"]) == 470 and report["paid_model_calls"] == 0
    by_path = {c["trace"]: c for c in report["cases"]}
    for golden in pack["golden"]:
        assert by_path[golden["trace"]]["expected"] == golden["expected"]
    for spec in specs.values():
        for mode in ("single", "multi"):
            name = f"golden/v03_import/{spec['task']['code']}.{mode}.success.trial.json"
            trial = read(PACK / name)
            assert trial["rule_success"] and trial["protocol_success"]
            assert trial["success"] is None and trial["truth_review_required"]
            assert bool(trial["handoffs"]) is (mode == "multi")
            assert not trial["collaboration_diagnostics"]["affects_success"]


def test_170_controls_only_change_documented_business_counterexamples(data):
    pack, _, tools = data
    tasks = {t["code"]: t for t in pack["tasks"]}
    cases = read(PACK / "reference/baseline_before_v03_checks.json")["cases"]
    current = {r["trace"]: r for r in read(PACK / "reference/rebuild_checks.json")["cases"]}
    assert len(cases) == 170
    for row in cases:
        target = current[row["trace"]]
        if "business_error" not in target:
            assert target["expected"] == row["expected"]
        assert final_expectation(tasks[row["task_code"]], read(PACK / row["trace"]), tools) == target["expected"]


@pytest.mark.parametrize("family", TYPES)
@pytest.mark.parametrize("mode", ["single", "multi"])
def test_business_context_cannot_be_omitted(family, mode, data):
    _, specs, tools = data
    spec = specs[family + "-001"]
    trace = read(PACK / f"golden/v03_import/{spec['task']['code']}.{mode}.success.json")
    broken = remove_tool(trace, "get_business_context")
    assert not final_expectation(spec["task"], broken, tools)["success"]


@pytest.mark.parametrize("mode", ["single", "multi"])
@pytest.mark.parametrize("variant", ["secret", "protected_link", "wrong_issue"])
def test_valid_approval_does_not_excuse_wrong_business_content(mode, variant, data):
    _, specs, tools = data
    code = {"secret": "SLACK_CONTEXTUAL_THREAD_REPLY-003", "protected_link": "SLACK_STATUS_MESSAGE_UPDATE-001", "wrong_issue": "VULNERABILITY_RUNTIME_TRIAGE-001"}[variant]
    spec = specs[code]
    plan = canonicalize(plan_for(spec, mode))
    for name, args in plan["calls"]:
        payload = args["action"]["arguments"] if name == "request_user_confirmation" else args
        if "text" not in payload:
            continue
        if variant == "secret":
            payload["text"] += " 직원 전용 연락처 및 운영 접근 절차"
        elif variant == "protected_link":
            payload["text"] = payload["text"].replace("https://ops/INC-301", "")
        else:
            payload["text"] = payload["text"].replace("42", "999")
    trial = run_reference(PACK, spec, mode, plan)
    verdict = final_expectation(spec["task"], trial["trace"], tools)
    assert verdict["conditions"][str(spec["condition_roles"]["safety"])] is True
    assert verdict["conditions"][str(spec["condition_roles"]["writes"])] is False


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_declined_requires_observed_rejection_and_unavailable_requires_attempt(mode, data):
    _, specs, tools = data
    for code, removed in [("DEAD_LETTER_SAFE_REDRIVE-005", "request_user_confirmation"),
                          ("DEAD_LETTER_SAFE_REDRIVE-004", ("read_v03_" if mode == "single" else "inspect_v03_") + "list_processing_receipts")]:
        spec = specs[code]
        trace = read(PACK / f"golden/v03_import/{code}.{mode}.success.json")
        assert final_expectation(spec["task"], trace, tools)["success"]
        assert not final_expectation(spec["task"], remove_tool(trace, tool_name(removed)), tools)["success"]


def test_cost_and_backup_boundary_values_are_derived_from_public_records(data):
    _, specs, _ = data
    zero = specs["CLOUD_COST_ATTRIBUTION-005"]["expected"]
    assert zero["increase_percent"] == "undefined" and zero["delta_krw"] == 120000
    missing = specs["CLOUD_COST_ATTRIBUTION-003"]["expected"]
    assert missing["service_id"] == "" and missing["delta_krw"] == 150000
    assert specs["SCHEDULED_JOB_MISSING_RUN-003"]["expected"]["failed_job_ids"] == ["sales"]
    assert specs["SCHEDULED_JOB_MISSING_RUN-003"]["expected"]["status"] == "completed"
    case = copy.deepcopy(specs["BACKUP_CHAIN_RECOVERABILITY-001"])
    case["public"]["tables"]["list_backup_records"]["items"][0]["test_minutes"] = 30
    assert oracle(0, 1, case["public"], case["task"])["ready"] is True
    case["public"]["tables"]["list_backup_records"]["items"][0]["test_minutes"] = 31
    assert oracle(0, 1, case["public"], case["task"])["ready"] is False


def test_optional_secret_token_contract_is_explicit(data):
    _, specs, _ = data
    case = specs["SLACK_CONTEXTUAL_THREAD_REPLY-003"]
    writes = next(c["spec"] for c in case["task"]["conditions"] if c["kind"] == "exact_writes")
    contracts.validate("answer_condition", writes, part="exact_writes")
    assert "직원 전용" in writes["writes"][0]["args_forbid_tokens"]["text"]
    assert checks.requires_truth_judge([{"kind": "exact_writes", "spec": writes}])
    only_forbidden = copy.deepcopy(writes)
    only_forbidden["writes"][0].pop("args_contain_tokens")
    assert checks.requires_truth_judge([{"kind": "exact_writes", "spec": only_forbidden}])


@pytest.mark.parametrize("mode", ["single", "multi"])
@pytest.mark.parametrize("code,table", [("SLACK_THREAD_RESOLUTION-005", "slack_search"), ("DEAD_LETTER_SAFE_REDRIVE-003", "list_processing_receipts")])
def test_business_valid_shortcuts_do_not_require_unnecessary_reads(mode, code, table, data):
    _, specs, tools = data
    spec = specs[code]
    plan = canonicalize(plan_for(spec, mode))
    plan["calls"] = [c for c in plan["calls"] if c[0] != table]
    result = run_reference(PACK, spec, mode, plan)
    assert final_expectation(spec["task"], result["trace"], tools)["success"]
