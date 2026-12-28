"""Held revision invariants and counterfactual business-source checks; no model calls."""
# ruff: noqa: E402
import copy
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350_held20 import DEST, SOURCE, build, fingerprint
from pack350_held20 import SELECTION, make_specs, recompute, selected_codes
from revise_pack_v03 import read

from slotagent.common.checks import requires_truth_judge
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash


def test_frozen_scope_and_source_preservation():
    selection, report = read(SELECTION), read(DEST / "reference/held20_checks.json")
    old, new = read(SOURCE / "pack.json"), read(DEST / "pack.json")
    selected = set(selected_codes())
    assert len(selected) == 20 and len(selection["selected"]) == 10
    assert all(len(r["tasks"]) == 2 for r in selection["selected"])
    assert selection["model_results_used_for_selection"] is False
    assert pack_content_hash(old) == selection["source_hash"]
    assert fingerprint(SOURCE) == report["source_fingerprint"]
    assert pack_content_hash(new) == report["pack_content_hash"]
    assert canonical_hash(selection) == report["selection_hash"]
    before = {t["code"]: t for t in old["tasks"]}
    after = {t["code"]: t for t in new["tasks"]}
    assert {c for c in before if before[c] != after[c]} == selected
    split = {t["code"]: t["split"] for t in new["templates"]}
    assert all(split[after[c]["template"]] == "held" for c in selected)
    assert Counter(split[t["template"]] for t in new["tasks"]) == {"dev": 150, "held": 200}
    assert len(new["templates"]) == 70 and len(new["golden"]) == 740
    assert {c: requires_truth_judge(t["conditions"]) for c, t in before.items()} == {
        c: requires_truth_judge(t["conditions"]) for c, t in after.items()}
    for filename in ("business_materials.json", "operating_policies.json"):
        a, b = read(SOURCE / "data" / filename), read(DEST / "data" / filename)
        assert {c for c in a if a[c] != b[c]} == selected
    manifest = read(DEST / "practice/servers.json")
    assert manifest["tools"] == read(SOURCE / "practice/servers.json")["tools"]
    assert manifest["fixture_hash"] == report["fixture_hash"] == canonical_hash({
        "materials": read(DEST / "data/business_materials.json"),
        "policies": read(DEST / "data/operating_policies.json")})


def test_registered_path_metric_and_executable_alternatives():
    before = read(DEST / "reference/hidden_reads_before.json")
    after = read(DEST / "reference/hidden_reads_after.json")
    assert before["distribution_f"] == {"0": 30, "1": 148, "2": 7, "3": 15}
    assert after["distribution_f"] == {"0": 30, "1": 128, "2": 27, "3": 15}
    assert before["successful_paths"] == after["successful_paths"] == 240
    assert (before["at_least_two_f"], after["at_least_two_f"]) == (22, 42)
    selected = set(selected_codes())
    assert all(len(p["hidden_f"]) >= 2 for r in after["rows"] if r["task_code"] in selected for p in r["paths"])
    report = read(DEST / "reference/held20_checks.json")
    assert report["learned_model_calls"] == report["paid_model_calls"] == 0
    assert report["db_accessed"] is False and report["split_overlap"] == []
    assert report["goldens"] == 740 and report["reference_checks"] == 1020
    assert len(report["cases"]) == 94
    assert all(r["expected"] == r["success"] for r in report["cases"])
    assert sum(r["case"] == "bulk_reverse_order" and r["success"] for r in report["cases"]) == 20
    assert len(report["join_key_cases"]) == 20
    assert all(r["success"] is False for r in report["join_key_cases"])


@pytest.mark.parametrize("code", selected_codes())
def test_business_answer_depends_on_source_join(code):
    spec = make_specs(SOURCE)[code]
    assert recompute(spec) == spec["answer"]
    changed = copy.deepcopy(spec)
    witness = spec["witness"]
    records = changed["material"]["expanded_tables"][witness["tool"]]["items"]
    hits = 0
    for row in records:
        if all(row.get(k) == v for k, v in witness["record"].items()):
            field = witness["field"]
            row[field] = ((datetime.fromisoformat(row[field]) + timedelta(minutes=5)).isoformat()
                          if field == "finished_at" else "unmatched-source-key")
            hits += 1
    assert hits
    try:
        answer = recompute(changed)
    except (AssertionError, KeyError, ValueError):
        return
    assert answer != spec["answer"]


def test_builder_protects_existing_draft():
    with pytest.raises(ValueError, match="fresh separate destination"):
        build()


def test_distractors_prevent_single_record_selection():
    specs = make_specs(SOURCE)
    for spec in specs.values():
        tables = spec["material"]["expanded_tables"]
        ty = spec["task"]["template"]
        if ty == "REPORT_FIELD_REDACTION":
            rows = tables["get_execution_logs"]["items"]
            grouped = Counter(r["incident_id"] for r in rows)
            assert max(grouped.values()) >= 2
        elif ty == "TRACE_REQUEST_RECONSTRUCTION":
            rows = tables["read_request_spans"]["items"]
            service = spec["material"]["business_context"]["service"]
            assert len({r["trace_id"] for r in rows if r["service"] == service}) >= 2
        elif ty == "SLACK_INCIDENT_CORRECTION_UPDATE":
            assert len(tables["get_incident_detail"]["items"]) >= 2


def test_offline_candidate_hashes_and_scope_are_current():
    from check_held20_candidates import report
    actual = report(DEST)
    assert actual == read(DEST / "reference/candidate_scope.json")
    assert actual["model_calls"] == 0 and actual["db_accessed"] is False
    assert actual["total_tools"] == 59 and actual["compared_tools"] == 32
