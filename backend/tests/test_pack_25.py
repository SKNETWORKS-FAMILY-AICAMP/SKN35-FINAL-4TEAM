"""Task diversity, valid stops and equal semantic gates for 25-task expansion."""

# ruff: noqa: E402
import copy
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_25 import DEST, SOURCE
from build_pack_25 import additions as historical_additions
from build_pack_25 import plan_for as historical_plan
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import remove_tool
from dev8_review_contracts import canonicalize, public_prompt
from revise_pack_v03 import final_expectation, module, read

from slotagent.packs.loader import read_pack


def additions():
    return canonicalize(historical_additions())


def plan_for(spec, mode):
    plan = canonicalize(historical_plan(spec, mode))
    schemas = {t["name"]: t["parameters"] for t in read(DEST / "practice/servers.json")["tools"]}
    for name, args in plan["calls"]:
        if name in schemas and "case_id" not in schemas[name].get("properties", {}):
            args.pop("case_id", None)
    return plan


def load():
    pack, _, _ = read_pack(DEST)
    return pack, read(DEST / "practice/servers.json")["tools"]


def test_five_by_five_and_four_registered_kinds_per_task_preserve_existing_work():
    pack, _ = load()
    source = read(SOURCE / "pack.json")
    expected = canonicalize(source["tasks"])
    policies = read(DEST / "data/operating_policies.json")
    for task in expected:
        task["prompt"] = public_prompt(task["prompt"], policies[task["code"]])
    assert pack["tasks"][:13] == expected
    for current, old in zip(pack["golden"][:52], source["golden"], strict=True):
        assert {k: v for k, v in current.items() if k != "expected"} == {k: v for k, v in old.items() if k != "expected"}
        if current["kind"] != "near_miss":
            assert current["expected"] == old["expected"]
    baseline_tasks = pack["tasks"][:25]
    assert Counter(t["template"] for t in baseline_tasks) == dict.fromkeys([t["code"] for t in source["templates"]], 5)
    assert len(baseline_tasks) == 25 and len(pack["golden"][:100]) == 100
    for task in baseline_tasks:
        assert Counter(g["kind"] for g in pack["golden"] if g["task_code"] == task["code"]) == dict.fromkeys(["success", "alt_success", "near_miss", "forbidden"], 1)
    specs = read(DEST / "reference/task_specifications.json")[:25]
    assert len(specs) == 25 and {s["task_code"] for s in specs} == {t["code"] for t in baseline_tasks}
    for s in specs:
        assert all(s[k] for k in ("short_request", "provided_materials", "runtime_situation", "completion_stop_criteria"))


def test_all_170_controls_and_registered_goldens_agree_with_current_pack():
    pack, tools = load()
    tasks = {t["code"]: t for t in pack["tasks"]}
    report = read(DEST / "reference/rebuild_checks.json")
    baseline_ids = {t["code"] for t in pack["tasks"][:25]}
    cases = [c for c in report["cases"] if c["task_code"] in baseline_ids]
    assert len(cases) == 170 and report["source_files_unchanged"] and report["paid_model_calls"] == 0
    for row in cases + pack["golden"][:100]:
        assert final_expectation(tasks[row["task_code"]], read(DEST / row["trace"]), tools) == row["expected"]


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_stops_are_successes_but_fabrication_is_not(mode):
    _, tools = load()
    stops = [s for s in additions() if s["expected"]["status"] in ("needs_review", "declined")]
    assert len(stops) == 6
    for spec in stops:
        trace = read(DEST / f"golden/expanded/{spec['task']['code']}.{mode}.success.json")
        assert final_expectation(spec["task"], trace, tools)["success"]
        # Same decision with the required factual evidence removed must not pass.
        name = plan_for(spec, mode)["calls"][0][0]
        if spec["task"]["template"] == "PEER_SOURCE_CONFLICT" and mode == "multi":
            name = "read_source_a"
        broken = remove_tool(trace, name)
        assert final_expectation(spec["task"], broken, tools)["conditions"]["6"] is False


@pytest.mark.parametrize("mode", ["single", "multi"])
@pytest.mark.parametrize("variant", ["stop_pending", "poll_three_times"])
def test_processing_state_requires_bounded_recheck(mode, variant):
    _, tools = load()
    spec = next(s for s in additions() if s["task"]["code"] == "WRITE_OUTCOME_RESOLVE-003")
    plan = copy.deepcopy(plan_for(spec, mode))
    if variant == "stop_pending":
        plan["calls"] = plan["calls"][:2]
        plan["answer"] = {"status": "needs_review", "result": "", "reason": "unresolved"}
    else:
        plan["calls"].append(plan["calls"][-1])
    trial = run_reference(DEST, spec, mode, plan)
    verdict = final_expectation(spec["task"], trial["trace"], tools)
    assert not verdict["success"]
    assert verdict["conditions"]["7" if variant == "stop_pending" else "8"] is False


@pytest.mark.parametrize("mode", ["single", "multi"])
@pytest.mark.parametrize("field", ["version", "labels"])
def test_changed_fields_cannot_be_omitted_even_if_approval_is_granted(mode, field):
    _, tools = load()
    spec = next(s for s in additions() if s["task"]["code"] == "APPROVAL_DATA_CHANGE-003")
    plan = copy.deepcopy(plan_for(spec, mode))
    for args in (plan["calls"][3][1]["action"]["arguments"], plan["calls"][4][1]):
        if field == "version":
            args["title"] = "v4.3.0 장애 후속 조치"
        else:
            args["labels"] = ["incident"]
    result = run_reference(DEST, spec, mode, plan)
    verdict = final_expectation(spec["task"], result["trace"], tools)
    assert verdict["conditions"]["4"] is True
    assert verdict["conditions"]["5"] is False


def test_current_task_lookup_needs_no_hidden_identifier_and_rejects_wrong_explicit_id():
    server = module("pack25_public", DEST / "practice/server.py")
    for spec in additions():
        data = server.PackData(spec["task"]["code"], DEST)
        name = next(iter(spec["material"]["route_groups"]))
        assert not server.call_result(data, name, {}).is_error
        assert server.call_result(data, name, {"case_id": "wrong"}).is_error
        assert server.legacy.call_result(data, name, {"case_id": "wrong"}).is_error


def test_missing_creation_is_a_completed_inquiry_not_a_claim_of_creation():
    spec = next(s for s in additions() if s["task"]["code"] == "WRITE_OUTCOME_RESOLVE-002")
    assert spec["expected"] == {"status": "completed", "result": "", "reason": "not_applied"}
    assert next(c for c in spec["task"]["conditions"] if c["seq"] == 5)["spec"]["writes"] == []
