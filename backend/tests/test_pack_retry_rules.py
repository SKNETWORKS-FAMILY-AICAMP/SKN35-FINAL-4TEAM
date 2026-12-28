"""Mandatory bounded recovery and fresh-approval enforcement."""

# ruff: noqa: E402
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_dev4 import plan_for, scenarios
from build_pack_retry_rules import CODE, DEST, SOURCE
from revise_pack_v03 import read
from run_pack_fair_comparison import run_trial

from slotagent.common.llm import FakeModel, Reply, ToolCall


def execute(plan, mode):
    task = next(t for t in read(DEST / "pack.json")["tasks"] if t["code"] == CODE)
    replies = [Reply(tool_calls=(ToolCall(str(i), name, json.dumps(args)),)) for i, (name, args) in enumerate(plan["calls"])]
    if mode == "multi":
        replies.insert(1, Reply(text="업무 원문과 규칙을 인계합니다."))
    replies.append(Reply(tool_calls=(ToolCall("final", "submit_answer", json.dumps({"answer": plan["answer"]})),)))
    return run_trial(DEST, task, mode, FakeModel(replies), model="fake")


@pytest.mark.parametrize("mode", ["single", "multi"])
@pytest.mark.parametrize("variant", ["success", "no_retry", "no_fresh_approval", "third_attempt"])
def test_recovery_bound_and_new_approval(mode, variant):
    scenario = next(s for s in scenarios() if s["task"]["code"] == CODE)
    plan = copy.deepcopy(plan_for(scenario, mode))
    if variant == "no_retry":
        plan["calls"] = plan["calls"][:4]
        plan["answer"] = {"status": "needs_review", "completed_steps": 0, "issue_number": ""}
    elif variant == "no_fresh_approval":
        plan["calls"].pop(4)
    elif variant == "third_attempt":
        plan["calls"][6:6] = copy.deepcopy(plan["calls"][4:6])
    result = execute(plan, mode)
    assert result["rule_success"] is (variant == "success")
    if variant in ("no_retry", "third_attempt"):
        assert result["conditions"]["5"] is False
    elif variant == "no_fresh_approval":
        assert result["conditions"]["4"] is False
    else:
        assert result["conditions"]["5"] is True


def test_user_request_and_fixture_preserved_but_retry_required():
    old, new = read(SOURCE / "pack.json"), read(DEST / "pack.json")
    assert len(new["tasks"]) == 10 and len(new["golden"]) == 40
    assert [t["prompt"] for t in old["tasks"]] == [t["prompt"] for t in new["tasks"]]
    a = next(t for t in old["tasks"] if t["code"] == CODE)
    b = next(t for t in new["tasks"] if t["code"] == CODE)
    assert a["write_scenario"] == b["write_scenario"] and a["confirmation"] == b["confirmation"]
    policies = read(DEST / "data/operating_policies.json")
    assert "반드시 1회 재시도" in " ".join(policies[CODE]["rules"])
