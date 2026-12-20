"""Rule-only read obligations: evidence gates, fixed-engine omissions and valid early stops."""

# ruff: noqa: E402
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_pack350_read_gates import audit_task, read
from pack350_read_obligations import requirements

from slotagent.common.checks import requires_truth_judge
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash

PACK = ROOT / "packs/it_ops/v0.5-350-1223-draft"


def test_review_report_identifies_current_pack_fixture_and_obligations():
    pack = read(PACK / "pack.json")
    report = read(PACK / "reference/read_gate_audit.json")
    manifest = read(PACK / "practice/servers.json")
    selected = [t for t in pack["tasks"] if not requires_truth_judge(t["conditions"])]
    assert report["pack_content_hash"] == pack_content_hash(pack)
    assert report["fixture_hash"] == manifest["fixture_hash"]
    assert report["review_inventory_hash"] == canonical_hash({
        t["code"]: [sorted(requirements(t)[0]), requirements(t)[1]] for t in selected})
    assert {r["task_code"] for r in report["tasks"]} == {t["code"] for t in selected}
    assert report["rule_only_tasks"] == 282 and report["split_counts"] == {"dev": 130, "held": 152}
    assert report["issues"] == [] and report["new_api_calls"] == 0 and report["db_modified"] is False


def test_every_reviewed_source_omission_fails_in_real_engine_and_baselines_pass():
    report = read(PACK / "reference/read_gate_audit.json")
    for row in report["tasks"]:
        assert row["baseline"]["success"] is True
        assert row["executable_cases"] and row["executable_cases"][0]["success"] is True
        assert row["issues"] == []
        for case in row["executable_cases"]:
            if case["case"] == "remove_all_reads" or (
                case["case"] == "remove_tool" and case["tool"] in row["required_read_groups"]
            ):
                assert case["success"] is False, (row["task_code"], case)
                assert set(case["failed_conditions"]) & set(row["read_gate_seqs"])


def test_audit_detects_a_missing_read_gate_even_when_answer_is_correct():
    pack = read(PACK / "pack.json")
    task = copy.deepcopy(next(t for t in pack["tasks"] if t["code"] == "DEPLOY_LATEST_SUCCESS-X001"))
    golden = next(g for g in pack["golden"] if g["task_code"] == task["code"] and g["kind"] == "success")
    task["conditions"] = [c for c in task["conditions"] if c["kind"] not in {"link", "calls"}]
    row = audit_task((task, read(PACK / golden["trace"]), read(PACK / "practice/servers.json")["tools"],
                      golden["trace"], PACK, False))
    assert row["baseline"]["success"] is True
    assert {"tool": "list_deployments", "issue": "required_read_not_blocked_by_link_or_calls"} in row["issues"]


def test_ineligible_redrive_can_stop_without_unrelated_receipt_read():
    report = read(PACK / "reference/read_gate_audit.json")
    row = next(r for r in report["tasks"] if r["task_code"] == "DEAD_LETTER_SAFE_REDRIVE-003")
    assert "list_processing_receipts" not in row["required_read_groups"]
    case = next(c for c in row["executable_cases"]
                if c["case"] == "remove_tool" and c["tool"] == "list_processing_receipts")
    assert case["success"] is True
