"""Regression from role ① supplied dev traces; no paid calls."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from slotagent.grading.pack_judge import parse, system_prompt

REPORT = Path(__file__).resolve().parents[2] / "docs/role2_smoke_handoff_1203.json"


def test_observed_counts_include_duplicates_but_exclude_end_boundary():
    for report in json.loads(REPORT.read_text(encoding="utf-8"))["reports"]:
        case = report["metrics_regression"]
        span = next(s for s in case["row"]["trace"]["spans"] if s["name"] == "query_metric_errors")
        records = json.loads(span["tool_result"])
        start, pivot, end = map(datetime.fromisoformat, [
            "2026-11-24T11:30:00+09:00", "2026-11-24T12:00:00+09:00", "2026-11-24T12:30:00+09:00"])
        times = [datetime.fromisoformat(r["at"]) for r in records if r["level"] == "ERROR"]
        before = sum(start <= t < pivot for t in times)
        after = sum(pivot <= t < end for t in times)
        assert (before, after) == (2, 3)
        assert json.loads(case["row"]["trace"]["final_answer"]) == {
            "before_count": before, "after_count": after, "delta_count": after - before}
        assert "중복 수집 레코드도 각각 포함" in case["task"]["prompt"]
    assert "계산 과정 설명 없이도 인정" in system_prompt("result_class")


def test_supplied_malformed_votes_stay_invalid_and_facts_are_diagnostic_only():
    reports = json.loads(REPORT.read_text(encoding="utf-8"))["reports"]
    assert [r["trials"] for r in reports] == [30, 30]
    assert reports[1]["votes"] == 214
    assert len(reports[1]["format_errors"]) == 2
    for vote in reports[1]["format_errors"]:
        with pytest.raises((ValueError, KeyError, TypeError)):
            parse(vote["raw"], vote["question"])
    scheduled = next(f for f in reports[0]["facts_failures"]
                     if f["task_code"] == "SCHEDULED_JOB_MISSING_RUN-001")
    assert scheduled["missing"] == []
    assert scheduled["extra"]
    assert scheduled["facts_only_failure"]
