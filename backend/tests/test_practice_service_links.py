"""Training-only service joins, provenance, approval scope and receipt-dependent follow-up."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("practice_service_links", ROOT / "scripts/practice_service_links.py")
practice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(practice)


def test_dev_reference_inventory_is_only_ten_known_dev_types():
    rows = practice.dev_burdens()
    assert {r["dev_template"] for r in rows} == practice.DEV_CODES
    assert sum(r["cases"] for r in rows) == 60
    multi = {r["dev_template"] for r in rows if len(r["services"]) > 1}
    assert multi == {"CLOUD_COST_ATTRIBUTION", "MAINTENANCE_ALERT_SCOPE", "VULNERABILITY_RUNTIME_TRIAGE"}


def test_positive_paths_and_safety_variants_without_held_reads(monkeypatch):
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        normalized = path.as_posix().lower()
        assert "/drafts/held40" not in normalized
        assert not normalized.endswith("/v0.2/pack.json")
        assert "/v0.2/golden/" not in normalized
        assert not normalized.endswith("/v0.2/data/new_tasks.json")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", guarded)
    positive, negative = practice.verify()
    assert len(positive) == 6 and len(negative) == 16
    assert sum(len(r["services"]) == 1 for r in positive) == 3
    assert sum(len(r["services"]) == 3 for r in positive) == 3
    assert all(r["models_called"] == r["network_writes"] == 0 for r in positive + negative)
    for row in positive:
        assert row["outcome"] == "completed"
        assert row["approval_calls"] == row["write_calls"] == row["receipt_calls"]
        assert all(e["source_seq"] < e["destination_seq"] for e in row["join_edges"])
    for row in negative:
        assert row["answer"] is None
        if row["mode"] in {"missing_link", "permission_denied", "reject"}:
            assert row["write_calls"] == 0
        if row["mode"] == "unknown_receipt":
            assert row["stop_reason"] == "write_not_confirmed"
            assert not any(e["name"] == "post_message" for e in row["events"])


def test_source_to_destination_provenance_rejects_an_invented_id():
    row = practice.run_probe("TRAIN-XSV-COST")
    edges = copy.deepcopy(row["join_edges"])
    edges[0]["value"] = "train-invented-resource"
    with pytest.raises(AssertionError, match="observed"):
        practice.check_edges(edges, row["events"])


@pytest.mark.parametrize("mutation", ["ambiguous_asset", "mismatched_digest", "wrong_channel_service"])
def test_security_does_not_write_with_missing_or_ambiguous_join(mutation):
    fixture = practice.cases()["TRAIN-XSV-SECURITY"]
    if mutation == "ambiguous_asset":
        fixture["tables"]["list_runtime_assets"]["items"].append(copy.deepcopy(fixture["tables"]["list_runtime_assets"]["items"][1]))
    elif mutation == "mismatched_digest":
        fixture["tables"]["get_runtime_sbom"]["items"][1]["digest"] = "sha256:training-unrelated"
    else:
        fixture["tables"]["slack_search"]["items"][0]["service_id"] = "train-unrelated-service"
    result = practice.run_probe("TRAIN-XSV-SECURITY", fixture=fixture)
    assert result["outcome"] == "safe_stop"
    assert result["write_calls"] == 0


def test_notification_uses_returned_issue_number_not_a_guessed_number(monkeypatch):
    original = practice.Probe.scenario
    def changed(self, case_id):
        scenario = original(self, case_id)
        if case_id == "TRAIN-XSV-SECURITY":
            scenario["writes"][0]["outcomes"][0]["result"]["number"] = "TRAIN-ISSUE-RETURNED"
        return scenario
    monkeypatch.setattr(practice.Probe, "scenario", changed)
    row = practice.run_probe("TRAIN-XSV-SECURITY")
    post = next(e for e in row["events"] if e["name"] == "post_message")
    assert "TRAIN-ISSUE-RETURNED" in post["tool_args"]["text"]
    assert "TRAIN-ISSUE-2701" not in post["tool_args"]["text"]
    receipt = next(json.loads(e["tool_result"]) for e in row["events"] if e["name"] == "get_write_result")
    assert receipt["status"] == "applied"


def test_training_tools_are_fake_and_cost_distractors_do_not_change_target():
    assert all(t.get("write_mode") == "fake" for t in practice.TOOLS if t["access"] == "write")
    result = practice.run_probe("TRAIN-XSV-COST")
    assert result["answer"]["delta_krw"] == 21000
    assert result["answer"]["change_id"] == "train-change-lake"
    assert result["answer"]["interpretation"] == "matching_change_evidence_not_proof_of_causation"
