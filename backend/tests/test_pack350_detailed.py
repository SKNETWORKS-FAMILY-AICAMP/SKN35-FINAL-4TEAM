"""350-task detailed-request version: only 10 user requests change; everything graded stays identical."""

# ruff: noqa: E402
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350_detailed import DEST, DETAILED, MARKER, SOURCE
from build_pack_rebuild_pilot import hashes
from revise_pack_v03 import final_expectation, read

from slotagent.packs.loader import pack_content_hash, read_pack


@pytest.fixture(scope="module")
def state():
    pack, _, goldens = read_pack(DEST)
    return pack, goldens, read(SOURCE / "pack.json"), read(DEST / "reference/detailed_requests.json")


def test_counts_and_source_preserved(state):
    pack, _, source, report = state
    assert hashes(SOURCE) == report["source_files_sha256"]
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740
    assert pack["golden"] == source["golden"] and pack["templates"] == source["templates"]
    assert pack_content_hash(pack) == report["pack_content_hash"]
    assert read(DEST / "reference/rebuild_checks.json")["pack_content_hash"] == report["pack_content_hash"]


def test_only_ten_requests_changed_rule_blocks_identical(state):
    pack, _, source, report = state
    split = {t["code"]: t["split"] for t in pack["templates"]}
    old = {t["code"]: t for t in source["tasks"]}
    changed = []
    for task in pack["tasks"]:
        before = old[task["code"]]
        assert {k: v for k, v in task.items() if k != "prompt"} == {k: v for k, v in before.items() if k != "prompt"}
        assert task["prompt"].partition(MARKER)[2] == before["prompt"].partition(MARKER)[2]
        if task["prompt"] != before["prompt"]:
            changed.append(task)
    assert {t["code"] for t in changed} == set(DETAILED) == {c["task_code"] for c in report["changed_tasks"]}
    assert Counter(split[t["template"]] for t in changed) == {"dev": 5, "held": 5}
    assert len({t["template"] for t in changed}) == 10
    for name in ("data/business_materials.json", "data/operating_policies.json", "practice/servers.json"):
        assert (DEST / name).read_bytes() == (SOURCE / name).read_bytes()


def test_detailed_requests_do_not_leak_expected_values(state):
    pack = state[0]
    for task in pack["tasks"]:
        if task["code"] not in DETAILED:
            continue
        request = task["prompt"].partition(MARKER)[0]
        assert len(request) >= 150 and "\n" not in request
        for c in task["conditions"]:
            value = c["spec"].get("expected") if c["kind"] == "info" else None
            values = value if isinstance(value, list) else [value]
            for v in values:
                if isinstance(v, str) and len(v) > 2:
                    assert v not in request, (task["code"], v)


def test_all_goldens_keep_identical_expectations(state):
    pack, goldens, _, _ = state
    tools = read(DEST / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    for golden, trace in goldens:
        assert final_expectation(tasks[golden["task_code"]], trace, tools) == golden["expected"]


def test_held_requests_not_public_and_docker_paths_follow_folder(state):
    pack = state[0]
    catalog = (ROOT / "packs/QUESTIONS.md").read_text(encoding="utf-8")
    held = {t["code"] for t in pack["templates"] if t["split"] == "held"}
    for task in pack["tasks"]:
        if task["template"] in held:
            assert task["prompt"].splitlines()[0] not in catalog
    docker = (DEST / "practice/Dockerfile").read_text(encoding="utf-8")
    assert SOURCE.name not in docker and DEST.name in docker
    assert SOURCE.name + "/" not in (DEST / "practice/Dockerfile.dockerignore").read_text(encoding="utf-8")
    specs = {s["task_code"]: s for s in read(DEST / "reference/task_specifications.json")}
    for code, (_, request, _) in DETAILED.items():
        assert specs[code]["short_request"] == request
