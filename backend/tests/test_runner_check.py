import json
import sys
from uuid import uuid4

import pytest

from slotagent.runner_check import (
    GATEWAY_TASK,
    check_events,
    check_gateway_result,
    inspect_gateway_result,
    main,
    run_check,
)


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([], "mcp_lookup_missing"),
        ([("submit_answer", True)], "mcp_lookup_missing"),
        ([("list_deployments", True)], "answer_missing"),
        ([("list_deployments", True), ("submit_answer", False)], "answer_missing"),
        ([("submit_answer", True), ("list_deployments", True)], "answer_missing"),
        ([("list_deployments", True), ("submit_answer", True)], None),
    ],
)
def test_check_requires_lookup_then_answer_in_the_same_trial(tmp_path, events, expected):
    trial_id = uuid4()
    other_trial = uuid4()
    log = tmp_path / "events.jsonl"
    if events:
        log.write_text(
            "".join(
                json.dumps({"trial_id": str(trial_id if matches else other_trial), "event": name}) + "\n"
                for name, matches in events
            ),
            encoding="utf-8",
        )
    assert check_events(log, trial_id) == expected


def test_check_reports_missing_agent_executable(tmp_path):
    assert run_check(str(tmp_path / "missing-codex"), 5, auto_review=False) == "agent_start_failed"


def test_gateway_check_requires_lookup_submission_and_rules_for_same_row():
    trace = {
        "spans": [{"kind": "tool", "name": "read_workflow_context"}],
        "final_answer": '{"effective_timeout_sec":5}',
    }
    result = {
        "trial_id": "trial-a",
        "task_code": GATEWAY_TASK,
        "candidate": "codex",
        "grading_mode": "dev_rules_only",
        "submitted": True,
        "termination_reason": None,
        "cli_diagnostics": {"exit_code": 0},
        "trace": trace,
        "submission": {"name": "submit_answer", "submission": "accepted"},
        "output": {"effective_timeout_sec": 5},
        "rule_success": True,
    }
    assert check_gateway_result(result) is None
    assert check_gateway_result({**result, "termination_reason": "timeout_wall_clock"}) is None
    assert check_gateway_result({**result, "trace": {**trace, "spans": []}}) == "mcp_lookup_missing"
    assert check_gateway_result({**result, "submitted": False, "submission": None}) == "answer_missing"
    assert check_gateway_result({**result, "rule_success": False}) == "rule_grading_failed"
    assert check_gateway_result({**result, "trace": {**trace, "trial_id": "trial-b"}}) == "gateway_result_invalid"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("agent_launch_failed", "agent_start_failed"),
        ("agent_nonzero_exit", "agent_exit_failed"),
        ("timeout_wall_clock", "agent_timeout"),
        (None, "answer_missing"),
    ],
)
def test_gateway_check_distinguishes_missing_submission(reason, expected, capsys):
    result = {
        "trial_id": "trial-a",
        "task_code": GATEWAY_TASK,
        "candidate": "codex",
        "grading_mode": "dev_rules_only",
        "submitted": False,
        "termination_reason": reason,
        "failure_reason": "submission_missing",
        "cli_diagnostics": {"exit_code": 0},
        "trace": {"spans": []},
    }
    assert check_gateway_result(result) == expected
    if reason is None:
        assert "평가 도구 호출 기록 없음" in capsys.readouterr().out


def test_inspection_rejects_multiple_trials(tmp_path):
    result = tmp_path / "result.jsonl"
    result.write_text("{}\n{}\n", encoding="utf-8")
    assert inspect_gateway_result(result) == "gateway_result_invalid"


@pytest.fixture
def gateway_row():
    return {
        "trial_id": "trial-a",
        "task_code": GATEWAY_TASK,
        "candidate": "codex",
        "grading_mode": "dev_rules_only",
        "submitted": True,
        "termination_reason": None,
        "trace": {
            "run_outcome": "completed",
            "spans": [{"kind": "tool", "name": "read_workflow_context"}],
            "final_answer": '{"effective_timeout_sec":5}',
        },
        "submission": {"name": "submit_answer", "submission": "accepted"},
        "output": {"effective_timeout_sec": 5},
        "rule_success": True,
    }


@pytest.mark.parametrize(
    ("reason", "flag", "success", "expected", "exit_code", "status"),
    [
        (None, False, True, None, 0, "check 통과"),
        ("rule_undecidable", True, False, "rule_undecidable", 2, "check 보류"),
        ("data_not_frozen", False, False, "data_not_frozen", 2, "check 보류"),
        ("truth_judge_required", False, False, "truth_judge_required", 2, "check 판정 대기"),
        (None, True, False, "rule_undecidable", 2, "check 보류"),
        ("rule_failed", False, False, "rule_grading_failed", 1, "check 실패"),
        ("outside_tool_used", True, False, "rule_grading_failed", 1, "check 실패"),
    ],
)
def test_inspect_reports_different_diagnostic_states(
    gateway_row, tmp_path, monkeypatch, capsys, reason, flag, success, expected, exit_code, status
):
    row = {**gateway_row, "failure_reason": reason, "rule_undecidable": flag, "rule_success": success}
    assert check_gateway_result(row) == expected
    log = tmp_path / "gateway.jsonl"
    log.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["runner_check", "inspect", str(log)])
    capsys.readouterr()
    assert main() == exit_code
    captured = capsys.readouterr()
    assert status in (captured.err if exit_code == 1 else captured.out)
    if exit_code == 2:
        assert expected in captured.out
        assert "check 실패" not in captured.err
        assert "check 통과" not in captured.out


@pytest.mark.parametrize(
    ("termination", "expected"),
    [(None, "gateway_environment_error"), ("agent_nonzero_exit", "agent_exit_failed"),
     ("other_environment_error", "gateway_environment_error")],
)
def test_environment_errors_precede_grading(gateway_row, termination, expected):
    gateway_row.update(
        submitted=False,
        termination_reason=termination,
        failure_reason="submission_missing",
        rule_success=False,
    )
    gateway_row["trace"]["run_outcome"] = "env_error"
    assert check_gateway_result(gateway_row) == expected


def test_gateway_hold_does_not_bypass_required_evidence(gateway_row):
    gateway_row.update(failure_reason="rule_undecidable", rule_success=False)
    gateway_row["trace"]["spans"] = []
    assert check_gateway_result(gateway_row) == "mcp_lookup_missing"
    gateway_row["submission"] = None
    assert check_gateway_result(gateway_row) == "answer_missing"
