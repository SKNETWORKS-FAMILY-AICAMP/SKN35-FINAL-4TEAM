"""① S′ 초안 스크립트: 내보내기 → 진단 입력 변환, held 문항이면 멈춤."""

import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import make_s_prime_1209 as sp  # noqa: E402

from slotagent.orchestrator import diagnose, improve  # noqa: E402


def export(split="dev"):
    hidden = {"name": "hidden_read", "description": "read hidden things", "parameters": {"type": "object"}}
    snap = {"tool_search": {"method": "bm25", "deferred": ["hidden_read"], "top_k": 5}, "tools": [hidden]}
    def trial(tid, cid, ok, spans):
        return {"trial": {"trial_id": tid, "attempt": 1, "experiment_candidate_id": cid, "task_id": 7, "rep": 0},
                "grade": {"success": ok}, "trace": {"attempt": 1, "spans": spans}}
    tool = lambda seq, name, **kw: {"seq": seq, "kind": "tool", "name": name, "tool_args": {}, **kw}  # noqa: E731
    return {"candidates": [{"experiment_candidate_id": 1, "label": "A", "config_snapshot": {}},
                           {"experiment_candidate_id": 2, "label": "S", "config_snapshot": snap}],
            "tasks": [{"task_id": 7, "code": "T-001", "template_code": "T", "split": split}],
            "trials": [trial(1, 1, True, [tool(2, "hidden_read")]),
                       trial(2, 2, False, [{"seq": 1, "kind": "llm"},
                                           tool(2, "search_tools", tool_args={"query": "x"},
                                                attributes={"tool_search.found": []}),
                                           tool(3, "visible", error="tool_error", tool_result='{"error":"not_found"}')])]}


def test_export_to_diagnosis_and_promote():
    trials = sp.trials_from_export(export())
    s = next(t for t in trials if t["label"] == "S")
    assert s["deferred"] == ["hidden_read"] and s["template"] == "T"
    assert s["calls"] == [{"seq": 2, "name": "search_tools", "error": False, "error_code": None, "found": [], "query": "x"},
                          {"seq": 3, "name": "visible", "error": True, "error_code": "not_found", "found": None,
                           "query": None}]
    diag = diagnose.diagnose(trials, baseline="A", candidate="S")
    assert improve.causes(diag, "S") == {"hidden_read": [{"code": "not_found_by_search", "count": 1}]}
    comp = {"kind": "tool_search", "tools": [{"name": "hidden_read"}, {"name": "other"}], "search": {"top_k": 5}}
    assert improve.promote(comp, diag, "S")["draft"]["search"]["always_loaded"] == ["hidden_read"]


def test_held_tasks_stop():
    with pytest.raises(SystemExit, match="held"):
        sp.trials_from_export(export("held"))
