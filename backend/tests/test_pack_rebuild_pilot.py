"""Two-stage handoff: shared grading, genuine engine replay and source preservation."""

# ruff: noqa: E402

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_pack_rebuild_pilot as builder
from revise_pack_v03 import final_expectation, module, read, replay

from slotagent.common import contracts
from slotagent.packs.loader import read_pack


def test_build_preserves_source_and_replays_shared_success_and_counterexamples(tmp_path):
    before = builder.hashes(builder.SOURCE)
    root = tmp_path / "v0.4-rebuild-test"
    pack, cases = builder.build(root)
    assert builder.hashes(builder.SOURCE) == before
    assert len(pack["tasks"]) == 2 and len(pack["golden"]) == 4
    assert all(t["split"] == "dev" for t in pack["templates"])
    assert len(cases) == 18
    read_pack(root)
    tools = read(root / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    for case in cases:
        trace = read(root / case["trace"])
        assert final_expectation(tasks[case["task_code"]], trace, tools) == case["expected"]
    # Role sidecars are deliberately absent from product traces and cannot affect grading.
    sidecar = read(root / "reference/rebuild_checks.json")
    assert all(not d["scored"] for d in sidecar["diagnostics"])
    for task in pack["tasks"]:
        single, multi = [c for c in cases if c["task_code"] == task["code"] and c["case"] in ("single", "multi")]
        assert single["expected"] == multi["expected"]
    assert "ISSUE_THEN_MESSAGE-001" not in tasks


def test_registered_paths_execute_against_practice_server_with_fake_model():
    root = builder.DEST
    pack, _, goldens = read_pack(root)
    # Runtime snapshot references repository paths, so use the actual generated checkout.
    runtime = module("rebuild_test_runtime", root / "reference/runtime.py")
    sys.path.insert(0, str(root / "reference"))
    server = module("rebuild_test_server", root / "practice/server.py")
    tools = read(root / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    for entry, trace in goldens:
        task = tasks[entry["task_code"]]
        plan = {"calls": [(s["name"], copy.deepcopy(s["tool_args"]))
                          for s in trace["spans"] if s["kind"] == "tool"],
                "answer": trace["final_answer"]}
        actual = replay(task, plan, root, runtime, server, public_tools=True)
        contracts.validate("trace", actual)
        assert final_expectation(task, actual, tools)["success"]
