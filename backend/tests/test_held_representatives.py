"""Check representative public paths and adversarial observations before expanding to six cases."""

import copy
import importlib.util
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("held_representatives", ROOT / "scripts/held40_representatives.py")
representatives = importlib.util.module_from_spec(spec)
spec.loader.exec_module(representatives)


def test_ten_unique_public_paths_and_write_schemas():
    rows = representatives.authored()
    assert len(rows) == len({r["template"] for r in rows}) == 10
    checked = representatives.validate(rows)
    assert len(checked) == 10
    assert sum(len(x["reads"]) for x in checked) == 33
    from runtime import TOOLS
    tools = {x["name"]: x for x in TOOLS}
    actions = [r["desired_action"] for r in rows if r["desired_action"]]
    assert len(actions) == 5
    for action in actions:
        tool = tools[action["tool_name"]]
        assert tool["access"] == "write" and tool["write_mode"] == "fake"
        Draft202012Validator(tool["parameters"]).validate(action["arguments"])
    for row in rows:
        assert set(row["public"]) == {"policy", "tables"}
        assert not {"expected", "answer", "reference_reads", "desired_action"} & row["public"].keys()


def test_discovery_rejects_an_identifier_not_observed():
    rows = representatives.authored()
    rows[0]["reference_reads"][1][1]["database"] = "secret-unobserved-id"
    with pytest.raises(ValueError, match="Undiscoverable"):
        representatives.validate(rows)


@pytest.mark.parametrize("index", range(10))
def test_business_oracle_responds_to_changed_evidence(index):
    row = copy.deepcopy(representatives.authored()[index])
    original = representatives.decide(row)
    tables = row["public"]["tables"]
    if index == 0:
        tables["list_backup_records"]["items"][1]["test_ok"] = False
    elif index == 1:
        tables["list_job_runs"]["items"][1]["scheduled_id"] = "other-slot"
    elif index == 2:
        tables["slack_replies"]["items"][1]["confirmed"] = False
    elif index == 3:
        tables["slack_search"]["items"][2]["incident_id"] = "other-incident"
    elif index == 4:
        tables["list_processing_receipts"]["items"].append({"message_id": "qh-c", "state": "completed"})
    elif index == 5:
        tables["slack_replies"]["items"][0]["corrected_status"] = "investigating"
    elif index == 6:
        tables["slack_search"]["items"][0]["confirmed_service_id"] = "analytics-api-h"
    elif index == 7:
        tables["list_alert_silences"]["items"][0]["service_id"] = "analytics-h"
    elif index == 8:
        tables["list_runtime_assets"]["items"][0]["valid_to"] = "2026-12-07T12:00:00+09:00"
        tables["list_runtime_assets"]["items"][1]["valid_from"] = "2026-12-07T12:00:00+09:00"
    else:
        tables["get_runtime_sbom"]["items"][0]["version"] = "4.1.1"
    assert representatives.decide(row) != original
