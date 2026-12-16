"""Team contract: observable diagnostics separated from common task gates."""

# ruff: noqa: E402
import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from check_dev4_team_alignment import build
from pack_collaboration_diagnostics import diagnose
from revise_pack_v03 import read


def test_same_defects_fail_same_gates_with_real_role_adapter(tmp_path):
    report = build(tmp_path / "team")
    assert len(report["cases"]) == 20
    assert sum(c["expected"]["success"] for c in report["cases"]) == 4
    assert report["paid_model_calls"] == 0
    for bundle in report["bundles"]:
        for mode, item in bundle["success_records"].items():
            trial = read(tmp_path / "team" / item["trial"])
            assert trial["rule_success"] and trial["protocol_success"]
            assert trial["success"] is None  # Independent final review still pending.
            assert bool(trial["handoffs"]) is (mode == "multi")
            assert {r["role"] for r in trial["model_calls"]} == ({"single"} if mode == "single" else {"researcher", "executor"})


def test_diagnostics_never_infer_absence_or_distortion_from_missing_logs():
    for mode, status in (("single", "not_applicable"), ("multi", "unobservable")):
        result = diagnose(mode, [], {"spans": []})
        assert all(i["status"] == status for i in result["items"].values())
        assert not result["scored"] and not result["affects_success"]
    handoffs = [{"message": "opaque text"}]
    assert diagnose("multi", handoffs, {})["items"]["handoff_distortion"]["status"] == "unobservable"


def test_evidence_based_review_does_not_mutate_trace_or_add_a_score():
    trace = {"spans": [{"name": "read"}], "final_answer": "correct"}
    before = copy.deepcopy(trace)
    review = {"handoff_distortion": {"status": "problem_observed", "reason": "공개 기록의 값이 불일치",
                                      "evidence": ["handoffs/0", "trace/spans/0"]}}
    result = diagnose("multi", [{"message": "x"}], trace, review)
    assert result["items"]["handoff_distortion"]["status"] == "problem_observed"
    assert trace == before and not result["affects_success"] and "score" not in result
    review["handoff_distortion"]["evidence"] = ["trace/spans/99"]
    with pytest.raises(ValueError):
        diagnose("multi", [{}], trace, review)
