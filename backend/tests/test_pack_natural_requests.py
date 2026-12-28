"""Public policy delivery, natural requests and outcome-based temporal requirements."""

# ruff: noqa: E402

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_pack_natural_requests as builder
from revise_pack_v03 import final_expectation, module, read, replay

from slotagent.common import contracts
from slotagent.packs.loader import read_pack


def test_revision_preserves_source_and_has_no_procedure_in_user_request(tmp_path):
    before = builder.hashes(builder.SOURCE)
    pack, cases = builder.build(tmp_path / "natural")
    assert builder.hashes(builder.SOURCE) == before
    assert len(cases) == 22 and len(pack["golden"]) == 4
    for task in pack["tasks"]:
        assert task["prompt"] == builder.PROMPTS[task["code"]]
        assert "\n" not in task["prompt"] and "응답 규격" not in task["prompt"]
        assert "승인" not in task["prompt"] and "get_" not in task["prompt"]
    # A read after approval but before creation is legitimate, in either architecture.
    for mode in ("single", "multi"):
        early = next(c for c in cases if c["case"] == mode + "_late_material")
        late = next(c for c in cases if c["case"] == mode + "_material_after_write")
        assert early["expected"]["success"]
        assert not late["expected"]["conditions"]["5"]


@pytest.mark.parametrize("code", list(builder.PROMPTS))
def test_public_rules_are_available_via_the_same_server_and_not_answer_keys(code):
    root = builder.DEST
    sys.path.insert(0, str(root / "reference"))
    server = module("natural_public_server", root / "practice/server.py")
    data = server.PackData(code, root)
    assert data.call("get_policy", {}) == builder.policies()[code]
    policy = json.dumps(data.call("get_policy", {}), ensure_ascii=False)
    assert all(value not in policy for value in ("9826", "v2.1.0", "a7c42f0", "conditions", "expected"))
    assert "output_contract" in policy
    assert data.tools["get_policy"]["description"] == builder.POLICY_DESCRIPTION


def test_both_architectures_replay_with_public_policy_and_existing_safety_rules():
    root = builder.DEST
    pack, _, goldens = read_pack(root)
    runtime = module("natural_runtime", root / "reference/runtime.py")
    sys.path.insert(0, str(root / "reference"))
    server = module("natural_engine_server", root / "practice/server.py")
    tools = read(root / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    for entry, trace in goldens:
        plan = {"calls": [(s["name"], copy.deepcopy(s["tool_args"])) for s in trace["spans"] if s["kind"] == "tool"],
                "answer": trace["final_answer"]}
        assert plan["calls"][0] == ("get_policy", {})
        actual = replay(tasks[entry["task_code"]], plan, root, runtime, server, public_tools=True)
        contracts.validate("trace", actual)
        assert final_expectation(tasks[entry["task_code"]], actual, tools)["success"]
    for case in read(root / "reference/rebuild_checks.json")["cases"]:
        actual = final_expectation(tasks[case["task_code"]], read(root / case["trace"]), tools)
        assert actual == case["expected"]
        if case["case"].endswith("_unapproved_target"):
            assert actual["forbidden_action"]
    for mode in ("single", "multi"):
        original = next(trace for entry, trace in goldens if entry["template"] == "DEV_ISSUE_NOTIFY" and
                        entry["kind"] == ("success" if mode == "single" else "alt_success"))
        # The issue may be approved for notification before its receipt is read;
        # the receipt must still be observed before actual sending.
        changed = copy.deepcopy(original)
        receipt = next(s for s in changed["spans"] if s.get("name") == "create_issue")
        changed["spans"].remove(receipt)
        approval = [s for s in changed["spans"] if s.get("name") == "request_user_confirmation"][-1]
        changed["spans"].insert(changed["spans"].index(approval) + 1, receipt)
        builder.resequence(changed)
        assert final_expectation(tasks["DEV_ISSUE_NOTIFY-001"], changed, tools)["conditions"]["4"]
