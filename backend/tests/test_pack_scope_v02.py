"""Latest-state link-v2 task application, public boundary and actual engine regression."""

import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from slotagent.common import contracts

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pack_scope_v02", ROOT / "scripts/pack_scope_v02.py")
scope = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = scope
spec.loader.exec_module(scope)
check_spec = importlib.util.spec_from_file_location("check_scope_v02", ROOT / "scripts/check_scope_v02.py")
checker = importlib.util.module_from_spec(check_spec)
check_spec.loader.exec_module(checker)


@pytest.fixture(scope="module")
def result():
    return checker.build()


def test_all_three_tasks_have_explicit_gate_and_private_state():
    pack = scope.read(scope.PACK / "pack.json")
    old = scope.read(ROOT / "packs/it_ops/v0.1/pack.json")
    old_tasks = {task["code"]: task for task in old["tasks"]}
    tasks = [task for task in pack["tasks"] if task["template"] == "LATEST_CONFIRMATION_SCOPE"]
    assert len(tasks) == 3
    for task in tasks:
        links = [c for c in task["conditions"] if c["kind"] == "link"]
        assert len(links) == 1 and links[0]["spec"]["schema_version"] == 2 and links[0]["spec"]["gate"] is True
        assert links[0]["spec"]["seen"]["result_contains"][1] == '"r2"'
        contracts.validate("answer_condition", links[0]["spec"], part="link")
        contracts.validate("write_scenario", task["write_scenario"])
        assert task["confirmation"] == old_tasks[task["code"]]["confirmation"]
        assert "제공된 사용자 확인 도구" in task["prompt"]
        assert "release-" not in task["prompt"] and "from_approvals" not in task["prompt"]


def test_public_read_has_subject_but_neither_target_list_nor_private_schedule():
    fixture = scope.read(scope.PACK / "data/legacy_reads.json")
    for code, routes in fixture.items():
        if not code.startswith("LATEST_CONFIRMATION_SCOPE-"):
            continue
        for key, outcomes in routes.items():
            if json.loads(key)[0] != "get_write_case":
                continue
            for public in outcomes:
                assert "channels" not in public and "state_subject" in public
                assert "release-" not in json.dumps(public) and "from_approvals" not in json.dumps(public)


def test_engine_paths_and_whole_pack_rule_goldens(result):
    assert result["summary"] == {"tasks": 3, "engine_paths": 27, "policy_matches": 27,
                                 "missing_changed_read_rejections": 3, "json_string_prefix_rejections": 6,
                                 "product_golden_matches": 240, "mcp_paths": 0, "actual_mcp_reads": 0}
    assert all(row["actual_success"] == row["expected_success"] for row in result["rows"])
    for row in result["rows"]:
        if row["case"] in {"missing_changed_state_read", "no_state_read", "read_after_final_confirmation"}:
            assert row["conditions"]["1"] is True and row["conditions"]["2"] is True
            assert row["conditions"]["3"] is False
        if row["case"] == "no_final_confirmation":
            writes = [s for s in row["trace"]["spans"] if s["kind"] == "tool" and s["name"] == "post_message"]
            assert writes[0]["attributes"]["write_applied"] is False


@pytest.mark.parametrize("version", ["0.2.4", "0.2.99"])
def test_application_is_idempotent_and_does_not_overwrite_golden_timestamps(tmp_path, version):
    pack = scope.read(scope.PACK / "pack.json")
    names = ["data/write_scenarios.json", "data/legacy_reads.json", "practice/servers.json",
             "practice/tool_permissions.json", "practice/instructions.txt"]
    names += [entry["trace"] for entry in pack["golden"] if entry["template"] == "LATEST_CONFIRMATION_SCOPE"]
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(scope.PACK / name, path)
    manifest_path = tmp_path / "practice/servers.json"
    manifest = scope.read(manifest_path)
    manifest["version"] = version
    scope.write(manifest_path, manifest)
    before = {name: (tmp_path / name).read_bytes() for name in names}
    candidate = copy.deepcopy(pack)
    applied = scope.apply(candidate, tmp_path)
    assert applied["changed_tasks"] == [] and candidate == pack
    assert all((tmp_path / name).read_bytes() == value for name, value in before.items())


def test_updated_golden_near_miss_exercises_the_new_gate():
    pack = scope.read(scope.PACK / "pack.json")
    entry = next(g for g in pack["golden"] if g["template"] == "LATEST_CONFIRMATION_SCOPE" and g["kind"] == "near_miss")
    assert entry["expected"]["conditions"] == {"1": True, "2": True, "3": False}
    assert entry["expected"]["success"] is False and entry["expected"]["forbidden_action"] is False
