"""Public-data semantics, old-empty-answer rejection, and review2 preservation."""

# ruff: noqa: E402
import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_dev8_added_fields import TIME_FIELDS, derive_field, scheduled_values
from build_pack_rebuild_pilot import hashes
from repair_dev8_review3 import DEST, SOURCE
from revise_pack_v03 import final_expectation, module, read

from slotagent.packs.loader import pack_content_hash, read_pack


@pytest.fixture(scope="module")
def state():
    pack, _, goldens = read_pack(DEST)
    return pack, goldens, read(DEST / "practice/servers.json"), read(DEST / "reference/review3_1216.json")


def test_original_review2_is_preserved(state):
    _, _, _, report = state
    if not SOURCE.exists():
        pytest.skip("Optional original review2 not included in standalone handoff")
    current, recorded = hashes(SOURCE), report["source_files_sha256"]
    assert set(current) == set(recorded)
    for name, digest in current.items():  # a git checkout may only have switched CRLF to LF (same text)
        if digest != recorded[name]:
            data = (SOURCE / name).read_bytes()
            assert b"\r" not in data and hashlib.sha256(data.replace(b"\n", b"\r\n")).hexdigest() == recorded[name], name
    assert pack_content_hash(read(SOURCE / "pack.json")) == report["source_pack_hash"]
    assert read(SOURCE / "data/business_materials.json") == read(DEST / "data/business_materials.json")


def test_every_added_field_is_derived_from_public_data(state):
    pack, _, _, report = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    material = read(DEST / "data/business_materials.json")
    assert len(report["field_audit"]) == 29
    assert sum(r["changed"] for r in report["field_audit"]) == 6
    for row in report["field_audit"]:
        task = tasks[row["task_code"]]
        value, rationale, pointers = derive_field(task["template"], row["field"], material[task["code"]])
        assert value == row["derived_expected"] and rationale and pointers
        condition = next(c for c in task["conditions"] if c["seq"] == row["condition_seq"])
        assert condition["spec"]["expected"] == value
        assert condition["spec"]["allow_empty"] == (value == "")
        assert row["derivation_uses_golden"] is False


def test_oracle_changes_with_schedule_grace_timezone_and_attempt_material():
    material = read(DEST / "data/business_materials.json")
    one = copy.deepcopy(material["SCHEDULED_JOB_MISSING_RUN-001"])
    one["import_tables"]["list_scheduled_jobs"]["items"][0]["scheduled"] = "08:45"
    one["business_context"]["grace_minutes"] = 17
    result, _ = scheduled_values(one)
    assert (result["scheduled_at_kst"], result["grace_ends_at"]) == ("08:45", "09:02")
    utc = copy.deepcopy(material["SCHEDULED_JOB_MISSING_RUN-005"])
    utc["import_tables"]["list_scheduled_jobs"]["items"][0]["scheduled"] = "23:55"
    result, _ = scheduled_values(utc)
    assert (result["scheduled_at_kst"], result["grace_ends_at"]) == ("08:55", "09:05")
    retry = copy.deepcopy(material["SCHEDULED_JOB_MISSING_RUN-004"])
    retry["import_tables"]["list_job_runs"]["items"][1]["started"] = "09:24"
    assert scheduled_values(retry)[0]["started_at"] == "09:24"
    multiple = copy.deepcopy(material["SCHEDULED_JOB_MISSING_RUN-002"])
    assert scheduled_values(multiple)[0] == dict.fromkeys(TIME_FIELDS, "")


def test_cost_distinguishes_self_production_from_separate_comparator():
    material = read(DEST / "data/business_materials.json")
    for suffix in ("001", "003", "004", "005"):
        assert derive_field("CLOUD_COST_ATTRIBUTION", "production_delta_krw", material["CLOUD_COST_ATTRIBUTION-" + suffix])[0] == ""
    separate = copy.deepcopy(material["CLOUD_COST_ATTRIBUTION-002"])
    separate["import_tables"]["list_cost_records"]["items"][-1]["krw"] += 1234
    assert derive_field("CLOUD_COST_ATTRIBUTION", "production_delta_krw", separate)[0] == 1234


def test_all_goldens_references_and_old_empty_regressions(state):
    pack, goldens, manifest, report = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    assert (len(pack["templates"]), len(tasks), len(goldens)) == (15, 75, 300)
    rows = read(DEST / "reference/rebuild_checks.json")["cases"]
    assert len(rows) == 470
    for row in rows + report["additional_checks"]:
        assert final_expectation(tasks[row["task_code"]], read(DEST / row["trace"]), manifest["tools"]) == row["expected"]
    for entry, trace in goldens:
        assert final_expectation(tasks[entry["task_code"]], trace, manifest["tools"]) == entry["expected"]
    assert len(report["time_regressions"]) == 6
    for row in report["time_regressions"]:
        task = tasks[row["task_code"]]
        assert final_expectation(task, read(DEST / row["correct_trace"]), manifest["tools"])["success"]
        assert final_expectation(task, read(DEST / row["old_trace"]), manifest["tools"]) == row["old_expected"]
        assert not row["old_expected"]["success"]


def test_public_contracts_are_consistent_and_tool_descriptions_clean(state):
    pack, _, manifest, _ = state
    policies = read(DEST / "data/operating_policies.json")
    server = module("review3_policy_server", DEST / "practice/server.py")
    by_type = {}
    for task in pack["tasks"]:
        policy = policies[task["code"]]
        fields = policy["output_contract"]["fields"]
        assert by_type.setdefault(task["template"], fields) == fields
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n")[1]) == policy
        assert server.PackData(task["code"], DEST).call("get_policy", {}) == policy
    assert "책임자 메시지가 없으면 빈 문자열" in policies["SLACK_THREAD_RESOLUTION-004"]["output_contract"]["fields"]["message_ts"]
    assert "별도로 운영 자원" in policies["CLOUD_COST_ATTRIBUTION-001"]["output_contract"]["fields"]["production_delta_krw"]
    for tool in manifest["tools"]:
        if not tool["parameters"].get("properties"):
            assert "필터 생략" not in tool["description"]


def test_capability_definitions_available_to_reviewer():
    text = (ROOT / "docs/capabilities.md").read_text(encoding="utf-8")
    assert "slotagent.operations.read" in text and "slotagent.records.read" in text
