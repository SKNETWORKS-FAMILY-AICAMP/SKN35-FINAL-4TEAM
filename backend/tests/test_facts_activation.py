"""Active facts inclusion requires every value and a separate truth judgment."""

import json
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_pipeline import GradeItem, check_conditions
from slotagent.grading.eng_rules import check
from slotagent.grading.pack_classify import classify
from slotagent.grading.pack_judge import parse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pack_scope_v02 import read, truth_judge_required  # noqa: E402

PACK = ROOT / "packs/it_ops/v0.2"
DATA = read(PACK / "pack.json")
TASKS = [t for t in DATA["tasks"] if "case_id" in t["slot_values"]]


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t["code"])
def test_every_required_value_is_still_required_and_extras_are_membership_only(task):
    spec = next(c["spec"] for c in task["conditions"] if c["spec"].get("key") == "facts")
    assert spec["match"] == "set_contains" and truth_judge_required(task)
    trace = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": None}
    for missing in spec["expected"]:
        trace["final_answer"] = json.dumps({"facts": [v for v in spec["expected"] if v != missing]})
        assert check("info", spec, trace)[0] is False
    trace["final_answer"] = json.dumps({"facts": [*spec["expected"], "UNVERIFIED_EXTRA"]})
    assert check("info", spec, trace)[0] is True
    assert check("info", {**spec, "match": "set_equal"}, trace)[0] is False


@pytest.mark.parametrize("entry", [e for e in DATA["golden"] if e["kind"] == "alt_success"
                                  and any(t["code"] == e["task_code"] for t in TASKS)],
                         ids=lambda e: e["template"])
def test_observed_extra_golden_cannot_succeed_without_truth_judge(entry, monkeypatch):
    task = next(t for t in TASKS if t["code"] == entry["task_code"])
    trace = read(PACK / entry["trace"])
    assert "Asia/Seoul" in json.loads(trace["final_answer"])["facts"]
    assert any(s["name"] == "get_policy" and json.loads(s["tool_result"]).get("timezone") == "Asia/Seoul"
               for s in trace["spans"] if s["kind"] == "tool")
    tools = read(PACK / "practice/tool_permissions.json")["tools"]
    conditions = check_conditions([{**c, "answer_condition_id": c["seq"]} for c in task["conditions"]],
                                  trace, from_tools(tools, task.get("confirmation")))
    assert all(c.passed is True for c in conditions)
    item = GradeItem(0, 1, task["prompt"], trace, trace["run_outcome"], conditions, False, False, None, {},
                     requires_truth_judge=truth_judge_required(task))
    verdict = classify(None, item)
    assert verdict.judge_status == "undecidable" and verdict.result_class != "correct"

    def vote(conn, item, question, number, model, adapter):
        value = {"answer": "no", "quote": "synthetic unsupported-claim control"} if question == "grounded" else {
            "answer": "correct", "result_class": "correct", "first_fail_type": None,
            "judge_status": "ok", "quote": "membership passes"}
        return parse(json.dumps(value), question)

    monkeypatch.setattr("slotagent.grading.pack_judge.vote", vote)
    monkeypatch.setattr("slotagent.grading.pack_judge.ProviderModel", object)
    from dataclasses import replace

    item = replace(item, judge_model="mini", judge_settings={"schema_version": 1, "temperature": 0, "votes": 3,
                                                           "questions": ["grounded", "result_class"]})
    verdict = classify(SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE)), item)
    assert (verdict.result_class, verdict.judge_status) == ("wrong_assertion", "ok")


def test_cloud_identification_and_all_sixty_markers():
    assert len(TASKS) == 60
    for code, required in [("CLOUD_COST_ATTRIBUTION-004", "search"), ("CLOUD_COST_ATTRIBUTION-005", "r-search")]:
        task = next(t for t in TASKS if t["code"] == code)
        assert required in next(c["spec"]["expected"] for c in task["conditions"] if c["spec"].get("key") == "facts")


def test_local_marker_uses_authoritative_match_and_gate():
    task = deepcopy(TASKS[0])
    spec = next(c["spec"] for c in task["conditions"] if c["spec"].get("key") == "facts")
    spec["gate"] = False
    assert not truth_judge_required(task)
    spec["gate"] = True
    assert truth_judge_required(task)
    spec["match"] = "set_equal"
    assert not truth_judge_required(task)
