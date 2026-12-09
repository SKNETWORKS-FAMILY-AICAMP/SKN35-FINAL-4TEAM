"""Offline time oracles and prompt routing; no claim of LLM accuracy."""
import json
import sys
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.pack_judge import TEMPORAL_GUIDANCE, judge_messages, system_prompt

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import run_role2_judge_smoke as smoke  # noqa: E402
from run_role2_judge_smoke import cases, run  # noqa: E402


@pytest.mark.parametrize("control", cases(temporal_regression=True), ids=lambda c: c["name"])
def test_temporal_controls_have_independent_time_oracles_and_versioned_messages(control):
    raw = dict(control["input"])
    rows = json.loads(raw["trace"]["spans"][0]["tool_result"])
    answer = json.loads(raw["trace"]["final_answer"])
    if control["name"].startswith("utc_rollover"):
        expected = {"finished_at": datetime.fromisoformat(rows[0]["finished_at"]).astimezone(ZoneInfo("Asia/Seoul")).strftime("%H:%M")}
    elif control["name"].startswith("exclusive_end"):
        start = datetime.fromisoformat("2026-10-04T00:00:00+09:00")
        end = datetime.fromisoformat("2026-10-05T00:00:00+09:00")
        expected = {"run_ids": [r["id"] for r in rows if start <= datetime.fromisoformat(r["finished_at"]) < end]}
    else:
        latest = max(rows, key=lambda r: datetime.fromisoformat(r["finished_at"]))
        assert latest["status"] == "success"
        expected = {"failure_streak": 0}
    assert (answer == expected) == control["name"].endswith("_correct")
    assert control["spec"]["expected"] == next(iter(expected.values()))
    raw["conditions"] = tuple(ConditionResult(**c) for c in raw["conditions"])
    item = GradeItem(**raw)
    for question in ("plan_steps", "grounded", "result_class"):
        legacy = replace(item, judge_settings={**item.judge_settings, "rubric_version": "rc-1.12"})
        revised = replace(item, judge_settings={**item.judge_settings, "rubric_version": "rc-1.13"})
        before = judge_messages(legacy, question, [(1, control["spec"])])
        after = judge_messages(revised, question, [(1, control["spec"])])
        assert before[0]["content"] == system_prompt(question)
        assert TEMPORAL_GUIDANCE not in before[0]["content"]
        assert TEMPORAL_GUIDANCE in after[0]["content"]
        assert json.loads(after[1]["content"])["rubric_version"] == "rc-1.13"
        if question == "grounded":
            assert "specs" not in json.loads(after[1]["content"])


def test_temporal_smoke_prepares_controls_without_model_calls_and_preserves_results(tmp_path):
    output = tmp_path / "temporal.json"
    report = run(output, temporal_regression=True)
    assert report["rubric_version"] == "rc-1.13"
    assert report["planned_calls"] == 18
    assert report["live"] is False and report["rows"] == []
    with pytest.raises(FileExistsError):
        run(output, temporal_regression=True)


def test_resume_reuses_votes_and_cost_and_rejects_changed_input(tmp_path, monkeypatch):
    source = tmp_path / "partial.json"
    report = run(source, temporal_regression=True)
    report["rows"] = [{"case": "utc_rollover_correct", "question": "plan_steps", "vote_no": 1,
                       "estimated_cost_krw": "1", "format_valid": True, "expected_answer_match": True}]
    source.write_text(json.dumps(report), encoding="utf-8")
    original = source.read_bytes()
    calls = []

    def chat(**kwargs):
        payload = json.loads(kwargs["messages"][1]["content"])
        calls.append(payload)
        answer = ({"answer": "correct", "result_class": "correct", "first_fail_type": None, "judge_status": "ok"}
                  if payload["question"] == "result_class" else {"answer": "yes"})
        return SimpleNamespace(text=json.dumps({**answer, "quote": "test"}), cost_krw=Decimal(1), in_tokens=10, out_tokens=10)

    monkeypatch.setattr(smoke, "ProviderModel", lambda: SimpleNamespace(chat=chat))
    result = run(tmp_path / "resumed.json", live=True, temporal_regression=True, resume_from=source, budget_krw=1000)
    assert len(calls) == 17 and result["summary"]["completed_calls"] == 18
    assert Decimal(result["estimated_total_krw"]) == 18
    assert calls[0]["question"] == "grounded"
    assert source.read_bytes() == original
    report["prompt_sha256"]["grounded"] = "changed"
    source.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="Resume input mismatch"):
        run(tmp_path / "invalid.json", temporal_regression=True, resume_from=source)
    report["prompt_sha256"] = result["prompt_sha256"]
    report["rows"][0]["estimated_cost_krw"] = "-1"
    source.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid saved vote cost"):
        run(tmp_path / "invalid-cost.json", temporal_regression=True, resume_from=source)
