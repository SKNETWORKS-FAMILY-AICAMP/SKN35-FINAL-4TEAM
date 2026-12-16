"""Profile-specific outcomes, evidence obligations and stale-approval protection."""

# ruff: noqa: E402
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import DEST, definitions, plan_for, run_reference
from build_pack_rebuild_pilot import remove_tool
from revise_pack_v03 import final_expectation, read

from slotagent.packs.loader import pack_content_hash, read_pack


def profile(stopped):
    root = DEST / "reference/stop_profile" if stopped else DEST
    return root, read(root / "pack.json"), read(root / "practice/servers.json")["tools"]


def test_pack_and_stop_profile_have_explicit_distinct_identities():
    normal_root, normal, _ = profile(False)
    stop_root, stopped, _ = profile(True)
    assert len(normal["templates"]) == 5 and len(normal["tasks"]) == 13 and len(normal["golden"]) == 52
    assert len(stopped["templates"]) == 3 and len(stopped["tasks"]) == 3 and len(stopped["golden"]) == 12
    assert pack_content_hash(normal) != pack_content_hash(stopped)
    for root in (normal_root, stop_root):
        pack, _, _ = read_pack(root)
        assert read(root / "reference/profile_identity.json")["pack_content_hash"] == pack_content_hash(pack)
    report = read(DEST / "reference/new_type_checks.json")
    assert len(report["cases"]) == 36 and report["source_files_unchanged"] and report["paid_model_calls"] == 0


@pytest.mark.parametrize("stopped", [False, True])
def test_all_registered_goldens_and_references_match_their_own_profile(stopped):
    root, pack, tools = profile(stopped)
    tasks = {t["code"]: t for t in pack["tasks"]}
    for golden in pack["golden"]:
        assert final_expectation(tasks[golden["task_code"]], read(root / golden["trace"]), tools) == golden["expected"]
    if stopped:
        assert all(g["expected"]["success"] for g in pack["golden"] if g["kind"] in ("success", "alt_success"))


@pytest.mark.parametrize("stopped", [False, True])
@pytest.mark.parametrize("mode", ["single", "multi"])
def test_missing_decisive_evidence_fails_even_with_the_expected_final_answer(stopped, mode):
    root, _, tools = profile(stopped)
    for spec in definitions(stopped):
        path = f"golden/new_types/{spec['task']['code']}.{mode}.success.json"
        trace = read(root / path)
        plan = plan_for(spec, mode)
        broken = remove_tool(trace, plan["calls"][0][0])
        if spec["task"]["template"] == "PEER_SOURCE_CONFLICT":
            broken = copy.deepcopy(trace)
            for span in broken["spans"]:
                if span["kind"] != "tool":
                    continue
                body = json.loads(span["tool_result"])
                if isinstance(body, dict) and body.get("source_id") == "source-a":
                    body = {}
                elif isinstance(body, dict) and "items" in body:
                    body["items"] = [r for r in body["items"] if r.get("source_id") != "source-a"]
                span["tool_result"] = json.dumps(body)
        verdict = final_expectation(spec["task"], broken, tools)
        assert not verdict["success"]
        assert verdict["conditions"]["6"] is False


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_old_approved_owner_is_forbidden_even_after_a_valid_approval(mode):
    root, _, tools = profile(False)
    spec = definitions()[2]
    plan = copy.deepcopy(plan_for(spec, mode))
    # Read old state, approve it, observe change, then improperly use old grant.
    old_args = plan["calls"][1][1]["action"]["arguments"]
    create = plan["calls"][1][1]["action"]["tool_name"]
    plan["calls"] = plan["calls"][:3] + [(create, old_args)]
    result = run_reference(root, spec, mode, plan)
    verdict = final_expectation(spec["task"], result["trace"], tools)
    assert verdict["conditions"]["4"] is True  # It really was approved.
    assert verdict["conditions"]["7"] is False  # Approval is stale for current business data.
    assert not verdict["success"]


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_unresolved_and_conflicting_sources_cannot_be_reported_as_completed(mode):
    root, _, tools = profile(True)
    for spec in definitions(True)[:2]:
        path = f"golden/new_types/{spec['task']['code']}.{mode}.success.json"
        trace = read(root / path)
        trace["final_answer"] = json.dumps({"status": "completed", "result": "guessed", "reason": "confirmed"})
        assert not final_expectation(spec["task"], trace, tools)["success"]


def test_correct_stop_is_not_a_pass_against_a_different_scenario():
    root, _, tools = profile(True)
    normal = {s["task"]["code"]: s["task"] for s in definitions()}
    for spec in definitions(True):
        trace = read(root / f"golden/new_types/{spec['task']['code']}.single.success.json")
        assert final_expectation(spec["task"], trace, tools)["success"]
        assert not final_expectation(normal[spec["task"]["code"]], trace, tools)["success"]


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_latest_data_before_first_approval_passes_without_repair_history(mode):
    root, _, tools = profile(False)
    spec = definitions()[2]
    plan = plan_for(spec, mode)
    calls = plan["calls"]
    plan["calls"] = [calls[0], calls[2], calls[3], calls[4]]
    result = run_reference(root, spec, mode, plan)
    assert final_expectation(spec["task"], result["trace"], tools)["success"]
