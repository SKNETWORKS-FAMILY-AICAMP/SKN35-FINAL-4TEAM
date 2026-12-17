"""350-task authoring: review3 synchronization, normal-only additions and public-data checks."""

# ruff: noqa: E402
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350 import DEST, REVIEW3, SOURCE
from build_pack_rebuild_pilot import hashes, remove_tool
from repair_dev8_review3 import answer_trace
from revise_pack_v03 import final_expectation, read

from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack


@pytest.fixture(scope="module")
def state():
    pack, _, goldens = read_pack(DEST)
    return pack, goldens, read(DEST / "practice/servers.json"), read(DEST / "reference/expansion350_checks.json")


def test_sources_unchanged_counts_and_new_success_only_registrations(state):
    pack, _, _, report = state
    assert hashes(SOURCE) == report["source_files_sha256"]
    assert hashes(REVIEW3) == report["review3_files_sha256"]
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740
    assert set(Counter(t["template"] for t in pack["tasks"]).values()) == {5}
    splits = {t["code"]: t["split"] for t in pack["templates"]}
    assert Counter(splits[t["template"]] for t in pack["tasks"]) == {"dev": 150, "held": 200}
    added = {r["task_code"] for r in report["variant_specs"]}
    assert len(added) == 220
    assert Counter(g["task_code"] for g in pack["golden"] if g["task_code"] in added) == dict.fromkeys(added, 1)
    assert {g["kind"] for g in pack["golden"] if g["task_code"] in added} == {"success"}
    assert pack_content_hash(pack) == report["pack_content_hash"]


def test_reviewed_75_tasks_300_goldens_and_public_materials_are_exactly_synced(state):
    pack, _, manifest, _ = state
    reviewed = read(REVIEW3 / "pack.json")
    tasks = {t["code"]: t for t in pack["tasks"]}
    goldens = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    for task in reviewed["tasks"]:
        assert tasks[task["code"]] == task
    for golden in reviewed["golden"]:
        assert goldens[golden["task_code"], golden["kind"]] == golden
        assert (DEST / golden["trace"]).read_bytes() == (REVIEW3 / golden["trace"]).read_bytes()
    for name in ("business_materials.json", "operating_policies.json"):
        actual = read(DEST / "data" / name)
        for code, value in read(REVIEW3 / "data" / name).items():
            assert actual[code] == value
    tools = {t["name"]: t for t in manifest["tools"]}
    assert len(tools) == 59
    assert all(tools[t["name"]] == t for t in read(REVIEW3 / "practice/servers.json")["tools"])
    assert "slotagent://practice/manifest" in (DEST / "practice/legacy_server.py").read_text(encoding="utf-8")
    assert "practice/base_server.py" in (DEST / "practice/Dockerfile").read_text(encoding="utf-8")


def test_public_contracts_and_new_business_materials_are_not_identical_copies(state):
    pack, _, manifest, report = state
    policies = read(DEST / "data/operating_policies.json")
    materials = read(DEST / "data/business_materials.json")
    assert manifest["fixture_hash"] == canonical_hash({"materials": materials, "policies": policies})
    by = {}
    for task in pack["tasks"]:
        p = policies[task["code"]]
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n")[1]) == p
        if "-X" in task["code"]:
            assert by.setdefault(task["template"], p) == p
    variants = Counter(r["template"] for r in report["variant_specs"])
    assert len(variants) == 55 and set(variants.values()) == {4}
    for code in variants:
        data = [materials[t["code"]]["expanded_tables"] for t in pack["tasks"] if t["template"] == code]
        assert len({canonical_hash(d) for d in data}) >= 3  # Some lawful outcomes repeat; public relations still vary.


def test_all_registered_goldens_and_new_business_value_counterchecks(state):
    pack, goldens, manifest, report = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    additions = {r["task_code"] for r in report["variant_specs"]}
    for golden, trace in goldens:
        task = tasks[golden["task_code"]]
        assert final_expectation(task, trace, manifest["tools"]) == golden["expected"]
        if task["code"] in additions:
            answer = json.loads(trace["final_answer"])
            key = next(k for k in answer if k != "status")
            value = answer[key]
            answer[key] = (
                ["wrong-item"]
                if isinstance(value, list)
                else value + 7
                if isinstance(value, (int, float))
                else "wrong-business-value"
            )
            result = final_expectation(task, answer_trace(trace, answer), manifest["tools"])
            assert not result["success"] and result["conditions"]["1"]  # correct status alone must not pass
            assert not final_expectation(task, remove_tool(trace, "get_business_context"), manifest["tools"])["success"]


def test_independent_arithmetic_filters_and_relationship_checks(state):
    pack = state[0]
    materials = read(DEST / "data/business_materials.json")
    specs = {r["task_code"]: r for r in state[3]["variant_specs"]}
    for task in pack["tasks"]:
        if task["code"] not in specs:
            continue
        material = materials[task["code"]]
        tables, context = material["expanded_tables"], material["business_context"]
        result = specs[task["code"]]["expected_result"]
        template = task["template"]
        if template == "INCIDENT_INTERVAL_UNION":
            expected = sum(
                any(r["start_minute"] <= minute < r["end_minute"] for r in tables["list_incident_windows"]["items"])
                for minute in range(60)
            )
            assert result["downtime_minutes"] == expected
        elif template == "ERROR_EVENTS_DEDUPLICATED":
            events = tables["list_error_events"]["items"]
            assert result["event_count"] + result["duplicate_count"] == len(events)
            assert result["event_count"] == len(set(r["event_id"] for r in events))
        elif template == "DEPLOY_LATEST_SUCCESS":
            eligible = [
                r
                for r in tables["list_deployments"]["items"]
                if r["environment"] == "production" and r["status"] == "success"
            ]
            chosen = sorted(eligible, key=lambda r: datetime.fromisoformat(r["finished_at"]))[-1]
            assert result["version"] == chosen["version"]
        elif template == "ISSUE_ROUTING_APPROVAL":
            chosen = [
                r
                for r in tables["list_issue_routes"]["items"]
                if r["component"] == context["component"] and r["severity"] == context["severity"]
            ]
            assert len(chosen) == 1 and result["assigned_to"] == chosen[0]["owner"]
        elif template == "QUEUE_SELECTIVE_REDRIVE":
            done = {r["key"] for r in tables["list_processing_receipts"]["items"] if r["state"] == "completed"}
            for message in result["message_ids"]:
                row = next(r for r in tables["list_failed_messages"]["items"] if r["id"] == message)
                assert row["key"] not in done and row["error"] == "TRANSIENT"
                assert not any(
                    r["key"] == row["key"] and r["error"] == "TRANSIENT" and r["sequence"] > row["sequence"]
                    for r in tables["list_failed_messages"]["items"]
                )
        elif template == "VULNERABILITY_DEPLOYED_FIX_VERIFICATION":
            if result["fix_deployed"] == "yes":
                assert tables["list_runtime_assets"]["items"][0]["sha"] == tables["list_releases"]["items"][0]["sha"]
                assert result["issue_number"] == ""


def test_existing_reference_indexes_are_current_and_held_prompts_not_public(state):
    pack, _, _, report = state
    index = read(DEST / "reference/rebuild_checks.json")
    assert index["pack_content_hash"] == report["pack_content_hash"] and len(index["cases"]) == 1020
    assert len(read(DEST / "reference/task_specifications.json")) == 350
    catalog = (ROOT / "packs/QUESTIONS.md").read_text(encoding="utf-8")
    held = {t["code"] for t in pack["templates"] if t["split"] == "held"}
    for task in pack["tasks"]:
        if task["template"] in held:
            assert task["prompt"].splitlines()[0] not in catalog
