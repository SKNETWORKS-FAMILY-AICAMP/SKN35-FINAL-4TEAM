import json
from uuid import uuid4

import pytest

from slotagent.runner_check import GATEWAY_TASK, check_events, check_gateway_result, inspect_gateway_result, run_check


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
