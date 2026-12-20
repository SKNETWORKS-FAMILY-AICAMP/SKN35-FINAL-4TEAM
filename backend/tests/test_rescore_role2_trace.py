"""Saved-trace rescoring must not rerun agents or silently replace inputs."""

import json
import sys
from pathlib import Path

import pytest

from slotagent.common.llm import FakeModel, Reply

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import rescore_role2_trace as rescore  # noqa: E402


def test_rescore_preserves_trace_and_only_calls_judge(tmp_path, monkeypatch):
    monkeypatch.setattr(rescore, "truth_judge_required", lambda task: True)
    case = json.loads((ROOT / "docs/role2_smoke_handoff_1203.json").read_text(encoding="utf-8"))["reports"][1]
    row = case["metrics_regression"]["row"]
    source, output = tmp_path / "source.json", tmp_path / "output.json"
    source.write_text(json.dumps({"rows": [row]}), encoding="utf-8")
    binary = Reply(text='{"answer":"yes","quote":"observed"}')
    final = Reply(text='{"answer":"correct","result_class":"correct","first_fail_type":null,'
                       '"judge_status":"ok","quote":"observed"}')
    fake = FakeModel([binary] * 6 + [final] * 3)
    report = rescore.run(source, output, live=True, adapter=fake)
    assert len(report["votes"]) == 9
    assert report["rows"][0]["after"]["result_class"] == "correct"
    assert report["rows"][0]["input"]["trace"] == row["trace"]
    assert report["rows"][0]["input"]["conditions"] == row["conditions"]
    assert report["agent_calls"] == report["held_trials"] == 0
    assert report["summary"]["became_correct"] == [row["task_code"]]
    assert report["summary"]["correct_became_failure"] == []
    assert report["judge_settings"]["rubric_version"] == "rc-1.12"
    with pytest.raises(FileExistsError):
        rescore.run(source, output)


def test_dry_run_makes_no_model_calls(tmp_path):
    case = json.loads((ROOT / "docs/role2_smoke_handoff_1203.json").read_text(encoding="utf-8"))["reports"][1]
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"rows": [case["metrics_regression"]["row"]]}), encoding="utf-8")
    report = rescore.run(source, tmp_path / "output.json", adapter=object())
    assert report["votes"] == report["rows"] == []


def test_saved_vote_replay_has_no_api_calls_and_preserves_all_thirty_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr("slotagent.grading.pack_judge.ProviderModel", object)
    report = rescore.replay_saved_votes(ROOT / "docs/role2_rescore_rc110_1203.json", tmp_path / "replay.json")
    assert report["model_calls"] == 0 and report["cost_krw"] == "0"
    assert len(report["rows"]) == 30
    saved = json.loads((tmp_path / "replay.json").read_text(encoding="utf-8"))
    assert all((r["before"]["result_class"] == "correct") == (r["after"]["result_class"] == "correct")
               for r in saved["rows"])
    assert any(r["before"]["judge_status"] == "undecidable" and r["after"]["judge_status"] == "ok"
               for r in saved["rows"])


def test_new_contract_rescore_recomputes_old_equal_failure_and_sets_truth_marker(tmp_path):
    saved = json.loads((ROOT / "docs/role2_rescore_rc110_1203.json").read_text(encoding="utf-8"))
    old = next(r for r in saved["rows"] if r["task_code"] == "SCHEDULED_JOB_MISSING_RUN-001")
    row = {"task_code": old["task_code"], "trace": old["input"]["trace"],
           "conditions": old["input"]["conditions"], "judge_verdict": old["after"]}
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"rows": [row]}), encoding="utf-8")
    yes = Reply(text='{"answer":"yes","quote":"observed"}')
    correct = Reply(text='{"answer":"correct","result_class":"correct","first_fail_type":null,'
                         '"judge_status":"ok","quote":"observed"}')
    report = rescore.run(source, tmp_path / "output.json", live=True, adapter=FakeModel([yes] * 6 + [correct] * 3))
    result = report["rows"][0]
    assert result["requires_truth_judge"] is True
    assert result["source_conditions"][1]["passed"] is False
    assert result["input"]["conditions"][1]["passed"] is True
    assert result["after"]["result_class"] == "correct"


def test_resume_reuses_paid_votes_without_duplicate_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(rescore, "truth_judge_required", lambda task: True)
    case = json.loads((ROOT / "docs/role2_smoke_handoff_1203.json").read_text(encoding="utf-8"))["reports"][1]
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"rows": [case["metrics_regression"]["row"]]}), encoding="utf-8")
    yes = Reply(text='{"answer":"yes","quote":"observed"}')
    correct = Reply(text='{"answer":"correct","result_class":"correct","first_fail_type":null,'
                         '"judge_status":"ok","quote":"observed"}')
    first = rescore.run(source, tmp_path / "first.json", live=True, adapter=FakeModel([yes] * 6 + [correct] * 3))
    first["rows"] = []  # Interrupted after saving votes, before saving the completed trial.
    resume = tmp_path / "partial.json"
    resume.write_text(json.dumps(first), encoding="utf-8")
    resumed = rescore.run(source, tmp_path / "resumed.json", live=True, adapter=object(), resume_from=resume)
    assert len(resumed["rows"]) == 1 and len(resumed["votes"]) == 9
    assert resumed["rows"][0]["after"]["result_class"] == "correct"
    assert json.loads(resume.read_text(encoding="utf-8"))["rows"] == []


def test_atomic_report_write_retries_transient_windows_lock(tmp_path, monkeypatch):
    import pack_scope_v02

    original = Path.replace
    calls = []

    def locked_once(path, target):
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError("transient reader lock")
        return original(path, target)

    monkeypatch.setattr(Path, "replace", locked_once)
    monkeypatch.setattr(pack_scope_v02.time, "sleep", lambda _: None)
    output = tmp_path / "report.json"
    pack_scope_v02.write(output, {"votes": [1]})
    assert len(calls) == 2 and json.loads(output.read_text(encoding="utf-8")) == {"votes": [1]}
