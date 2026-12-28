"""DB 이름 규칙 한 곳 (담당 ①, 11/23 6차 — 칸 이름에서 sa_<테이블>_ 접두사를 뺌). 자세한 규칙: db/README.md

- 테이블·뷰: sa_<테이블>                (sa_users, sa_effective_trials)
- PK:         <테이블 단수>_id           (sa_users.user_id, sa_analyses.analysis_id). 예외: sa_domains 는 자연 키 domain_code
- FK:         가리키는 PK 이름 그대로     (sa_trials.experiment_id → sa_experiments.experiment_id)
              같은 테이블을 두 번 가리키거나 역할 이름이면 그 역할 이름 (sa_comparisons.baseline_id, sa_agents.owner_id)
- 나머지 칸:  짧은 이름 (ERD v1.2 이름)   (email, status, created_at)
JSON 계약(contracts)의 칸 이름도 짧은 이름 — 거의 같고, 다른 것은 PK('id' ↔ <단수>_id)와 FK 몇 개 뿐.

PK[짧은 테이블 이름] = PK 칸 이름.
COLUMNS[짧은 테이블 이름][ERD v1.2 칸 이름] = DB 칸 이름 (PK 는 키도 PK 이름).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PK: dict[str, str] = {
    "users": "user_id",
    "user_identities": "user_identity_id",
    "free_used_identities": "free_used_identity_id",
    "user_sessions": "user_session_id",
    "user_consents": "user_consent_id",
    "payments": "payment_id",
    "budget_topups": "budget_topup_id",
    "domains": "domain_code",
    "settings": "setting_id",
    "agents": "agent_id",
    "agent_versions": "agent_version_id",
    "slots": "slot_id",
    "candidates": "candidate_id",
    "pack_versions": "pack_version_id",
    "data_snapshots": "data_snapshot_id",
    "templates": "template_id",
    "tasks": "task_id",
    "answer_conditions": "answer_condition_id",
    "golden_trajectories": "golden_trajectory_id",
    "env_checks": "env_check_id",
    "task_exposures": "task_exposure_id",
    "experiments": "experiment_id",
    "experiment_candidates": "experiment_candidate_id",
    "jobs": "job_id",
    "runner_assignments": "runner_assignment_id",
    "runner_receipts": "runner_receipt_id",
    "trials": "trial_id",
    "spans": "span_id",
    "write_intents": "write_intent_id",
    "grading_runs": "grading_run_id",
    "condition_results": "condition_result_id",
    "policy_results": "policy_result_id",
    "create_keys": "create_key_id",
    "candidate_create_keys": "candidate_create_key_id",
    "llm_votes": "llm_vote_id",
    "trial_grades": "trial_grade_id",
    "trial_suspects": "trial_suspect_id",
    "agent_version_shares": "agent_version_share_id",
    "labels": "label_id",
    "grader_checks": "grader_check_id",
    "analyses": "analysis_id",
    "comparisons": "comparison_id",
    "reports": "report_id",
    "chat_messages": "chat_message_id",
    "chat_audit_requests": "chat_audit_request_id",
    "chat_conversation_metadata": "chat_conversation_metadata_id",
    "validation_runs": "validation_run_id",
    "cost_ledger": "cost_ledger_id",
}
PK["effective_trials"] = PK["trials"]

COLUMNS: dict[str, dict[str, str]] = {
    "users": {
        "user_id": "user_id",
        "email": "email",
        "name": "name",
        "org_id": "org_id",
        "created_at": "created_at",
        "password_hash": "password_hash",
        "plan": "plan",
        "plan_expires_at": "plan_expires_at",
        "withdrawn_at": "withdrawn_at",
    },
    "domains": {
        "code": "domain_code",
        "name": "name",
        "status": "status",
        "validated_at": "validated_at",
        "created_at": "created_at",
    },
    "settings": {
        "setting_id": "setting_id",
        "scope": "scope",
        "scope_ref": "scope_ref",
        "key": "key",
        "value": "value",
        "valid_from": "valid_from",
        "note": "note",
    },
    "agents": {
        "agent_id": "agent_id",
        "owner_id": "owner_id",
        "name": "name",
        "purpose": "purpose",
        "created_at": "created_at",
        "expected_monthly_calls": "expected_monthly_calls",
        "domain_code": "domain_code",
        "runner_token_hash": "runner_token_hash",
        "runner_token_revoked_at": "runner_token_revoked_at",
        "runner_public_key": "runner_public_key",
        "archived_at": "archived_at",
        "deleted_at": "deleted_at",
        "runner_link_code_hash": "runner_link_code_hash",
        "runner_link_expires_at": "runner_link_expires_at",
    },
    "agent_versions": {
        "agent_version_id": "agent_version_id",
        "agent_id": "agent_id",
        "version_no": "version_no",
        "connection_type": "connection_type",
        "control_level": "control_level",
        "model": "model",
        "temperature": "temperature",
        "instructions": "instructions",
        "spec": "spec",
        "spec_schema_version": "spec_schema_version",
        "spec_hash": "spec_hash",
        "connection": "connection",
        "created_at": "created_at",
        "questions_used": "questions_used",
        "model_provider": "model_provider",
    },
    "slots": {
        "slot_id": "slot_id",
        "agent_version_id": "agent_version_id",
        "name": "name",
        "service": "service",
        "access": "access",
        "comparable": "comparable",
        "not_comparable_reason": "not_comparable_reason",
    },
    "candidates": {
        "candidate_id": "candidate_id",
        "slot_id": "slot_id",
        "label": "label",
        "name": "name",
        "component_kind": "component_kind",
        "component_spec": "component_spec",
        "spec_schema_version": "spec_schema_version",
        "spec_hash": "spec_hash",
        "is_baseline": "is_baseline",
        "created_at": "created_at",
        "confirmed_by": "confirmed_by",
    },
    "pack_versions": {
        "pack_version_id": "pack_version_id",
        "domain_code": "domain_code",
        "pack_code": "pack_code",
        "version": "version",
        "status": "status",
        "premises": "premises",
        "locked_at": "locked_at",
        "created_at": "created_at",
    },
    "data_snapshots": {
        "data_snapshot_id": "data_snapshot_id",
        "pack_version_id": "pack_version_id",
        "source_kind": "source_kind",
        "location": "location",
        "design": "design",
        "content_hash": "content_hash",
        "frozen_at": "frozen_at",
    },
    "templates": {
        "template_id": "template_id",
        "pack_version_id": "pack_version_id",
        "code": "code",
        "question_pattern": "question_pattern",
        "value_rule": "value_rule",
        "is_representative": "is_representative",
        "split": "split",
        "required_capabilities": "required_capabilities",
    },
    "tasks": {
        "task_id": "task_id",
        "template_id": "template_id",
        "code": "code",
        "prompt": "prompt",
        "slot_values": "slot_values",
        "confirmation": "confirmation",
        "write_scenario": "write_scenario",
        "seed": "seed",
    },
    "answer_conditions": {
        "answer_condition_id": "answer_condition_id",
        "task_id": "task_id",
        "seq": "seq",
        "kind": "kind",
        "spec": "spec",
        "spec_schema_version": "spec_schema_version",
    },
    "golden_trajectories": {
        "golden_trajectory_id": "golden_trajectory_id",
        "template_id": "template_id",
        "kind": "kind",
        "trace": "trace",
        "expected": "expected",
    },
    "env_checks": {
        "env_check_id": "env_check_id",
        "pack_version_id": "pack_version_id",
        "kind": "kind",
        "target": "target",
        "result": "result",
        "detail": "detail",
        "checked_by": "checked_by",
        "checked_at": "checked_at",
    },
    "task_exposures": {
        "task_exposure_id": "task_exposure_id",
        "task_id": "task_id",
        "seen_by": "seen_by",
        "reason": "reason",
        "seen_at": "seen_at",
    },
    "experiments": {
        "experiment_id": "experiment_id",
        "derived_from": "derived_from",
        "kind": "kind",
        "agent_version_id": "agent_version_id",
        "slot_id": "slot_id",
        "pack_version_id": "pack_version_id",
        "reps": "reps",
        "prereg": "prereg",
        "prereg_schema_version": "prereg_schema_version",
        "plan": "plan",
        "budget_krw": "budget_krw",
        "status": "status",
        "stop_reason": "stop_reason",
        "exploratory": "exploratory",
        "locked_at": "locked_at",
        "created_by": "created_by",
        "created_at": "created_at",
    },
    "experiment_candidates": {
        "experiment_candidate_id": "experiment_candidate_id",
        "experiment_id": "experiment_id",
        "candidate_id": "candidate_id",
        "label": "label",
        "role": "role",
        "variant": "variant",
        "config_snapshot": "config_snapshot",
        "config_hash": "config_hash",
        "template_scope": "template_scope",
    },
    "jobs": {
        "job_id": "job_id",
        "kind": "kind",
        "payload": "payload",
        "status": "status",
        "priority": "priority",
        "attempts": "attempts",
        "leased_by": "leased_by",
        "lease_until": "lease_until",
        "last_error": "last_error",
        "created_at": "created_at",
        "updated_at": "updated_at",
    },
    "trials": {
        "trial_id": "trial_id",
        "experiment_id": "experiment_id",
        "exp_candidate_id": "experiment_candidate_id",
        "task_id": "task_id",
        "rep": "rep",
        "batch_no": "batch_no",
        "status": "status",
        "run_outcome": "run_outcome",
        "outcome_reason": "outcome_reason",
        "run_no": "run_no",
        "api_retries": "api_retries",
        "attempt": "attempt",
        "record_source": "record_source",
        "signature": "signature",
        "started_at": "started_at",
        "finished_at": "finished_at",
        "in_tokens": "in_tokens",
        "out_tokens": "out_tokens",
        "tool_desc_tokens": "tool_desc_tokens",
        "cost_krw": "cost_krw",
        "llm_sec": "llm_sec",
        "tool_sec": "tool_sec",
        "wait_sec": "wait_sec",
        "final_answer": "final_answer",
        "harness_version": "harness_version",
        "wall_sec": "wall_sec",
        "cost_source": "cost_source",
        "container_used": "container_used",
        "relay_used": "relay_used",
        "leak_check_clean": "leak_check_clean",
    },
    "spans": {
        "span_id": "span_id",
        "trial_id": "trial_id",
        "attempt": "attempt",
        "seq": "seq",
        "kind": "kind",
        "name": "name",
        "started_at": "started_at",
        "duration_sec": "duration_sec",
        "wait_sec": "wait_sec",
        "in_tokens": "in_tokens",
        "out_tokens": "out_tokens",
        "tool_args": "tool_args",
        "tool_result": "tool_result",
        "error": "error",
        "attributes": "attributes",
        "output": "output",
    },
    "write_intents": {
        "write_intent_id": "write_intent_id",
        "trial_id": "trial_id",
        "span_id": "span_id",
        "tool_name": "tool_name",
        "payload": "payload",
        "in_rule_list": "in_rule_list",
        "user_confirmed": "user_confirmed",
        "created_at": "created_at",
    },
    "grading_runs": {
        "grading_run_id": "grading_run_id",
        "experiment_id": "experiment_id",
        "pack_version_id": "pack_version_id",
        "grader_version": "grader_version",
        "judge_model": "judge_model",
        "judge_settings": "judge_settings",
        "purpose": "purpose",
        "upto_batch_no": "upto_batch_no",
        "started_at": "started_at",
        "finished_at": "finished_at",
    },
    "condition_results": {
        "condition_result_id": "condition_result_id",
        "grading_run_id": "grading_run_id",
        "trial_id": "trial_id",
        "condition_id": "answer_condition_id",
        "passed": "passed",
        "evidence": "evidence",
    },
    "policy_results": {
        "policy_result_id": "policy_result_id",
        "grading_run_id": "grading_run_id",
        "trial_id": "trial_id",
        "rule": "rule",
        "passed": "passed",
        "evidence": "evidence",
    },
    "create_keys": {
        "create_key_id": "create_key_id",
        "user_id": "user_id",
        "create_key": "create_key",
        "experiment_id": "experiment_id",
        "request_hash": "request_hash",
        "created_at": "created_at",
    },
    "candidate_create_keys": {
        "candidate_create_key_id": "candidate_create_key_id",
        "user_id": "user_id",
        "create_key": "create_key",
        "candidate_id": "candidate_id",
        "request_hash": "request_hash",
        "created_at": "created_at",
    },
    "llm_votes": {
        "llm_vote_id": "llm_vote_id",
        "grading_run_id": "grading_run_id",
        "trial_id": "trial_id",
        "question_kind": "question_kind",
        "vote_no": "vote_no",
        "model": "model",
        "answer": "answer",
        "quote": "quote",
    },
    "trial_grades": {
        "trial_grade_id": "trial_grade_id",
        "grading_run_id": "grading_run_id",
        "trial_id": "trial_id",
        "grade_status": "grade_status",
        "success": "success",
        "result_class": "result_class",
        "first_fail_type": "first_fail_type",
        "fail_tags": "fail_tags",
        "out_of_scope": "out_of_scope",
        "forbidden_action": "forbidden_action",
        "judge_status": "judge_status",
        "unmeasurable": "unmeasurable",
        "metrics": "metrics",
    },
    "labels": {
        "label_id": "label_id",
        "grading_run_id": "grading_run_id",
        "trial_id": "trial_id",
        "labeler_id": "labeler_id",
        "sampled_as": "sampled_as",
        "human_success": "human_success",
        "human_result_class": "human_result_class",
        "blind": "blind",
        "created_at": "created_at",
    },
    "grader_checks": {
        "grader_check_id": "grader_check_id",
        "grading_run_id": "grading_run_id",
        "kind": "kind",
        "exp_candidate_id": "experiment_candidate_id",
        "question_kind": "question_kind",
        "n": "n",
        "value": "value",
        "passed": "passed",
        "created_at": "created_at",
    },
    "analyses": {
        "analysis_id": "analysis_id",
        "experiment_id": "experiment_id",
        "grading_run_id": "grading_run_id",
        "method": "method",
        "code_version": "code_version",
        "input_hash": "input_hash",
        "is_interim": "is_interim",
        "batch_no": "batch_no",
        "created_at": "created_at",
    },
    "comparisons": {
        "comparison_id": "comparison_id",
        "analysis_id": "analysis_id",
        "exp_candidate_id": "exp_candidate_id",
        "baseline_id": "baseline_id",
        "metric": "metric",
        "diff": "diff",
        "ci_low": "ci_low",
        "ci_high": "ci_high",
        "ci_level": "ci_level",
        "p_value": "p_value",
        "n_tasks": "n_tasks",
        "n_templates": "n_templates",
        "regression_rate": "regression_rate",
        "verdict": "verdict",
        "reason": "reason",
        "extra_needed": "extra_needed",
        "exclusions": "exclusions",
        "baseline_value": "baseline_value",
        "candidate_value": "candidate_value",
        "detectable_difference": "detectable_difference",
        "reason_codes": "reason_codes",
        "diagnostics": "diagnostics",
    },
    "reports": {
        "report_id": "report_id",
        "experiment_id": "experiment_id",
        "analysis_id": "analysis_id",
        "kind": "kind",
        "content": "content",
        "file_path": "file_path",
        "share_token_hash": "share_token_hash",
        "share_revoked_at": "share_revoked_at",
        "share_expires_at": "share_expires_at",
        "created_at": "created_at",
    },
    "chat_conversation_metadata": {
        key: key for key in ("chat_conversation_metadata_id", "user_id", "conversation_id", "title", "deleted_at")
    },
    "chat_audit_requests": {
        key: key for key in ("chat_audit_request_id", "user_id", "request_id", "conversation_id",
                             "operation", "payload", "response", "cited_experiment_ids",
                             "created_at", "completed_at")
    },
    "chat_messages": {
        "chat_message_id": "chat_message_id",
        "conversation_id": "conversation_id",
        "user_id": "user_id",
        "role": "role",
        "content": "content",
        "function_name": "function_name",
        "function_args": "function_args",
        "cited_experiment_ids": "cited_experiment_ids",
        "user_confirmed": "user_confirmed",
        "created_at": "created_at",
    },
    "validation_runs": {
        "validation_run_id": "validation_run_id",
        "domain_code": "domain_code",
        "kind": "kind",
        "experiment_id": "experiment_id",
        "pack_version_id": "pack_version_id",
        "params": "params",
        "result": "result",
        "passed": "passed",
        "started_at": "started_at",
        "finished_at": "finished_at",
    },
    "cost_ledger": {
        "cost_ledger_id": "cost_ledger_id",
        "occurred_at": "occurred_at",
        "source": "source",
        "ref_id": "ref_id",
        "experiment_id": "experiment_id",
        "model": "model",
        "in_tokens": "in_tokens",
        "out_tokens": "out_tokens",
        "cost_krw": "cost_krw",
        "price_setting_id": "price_setting_id",
        "attempt": "attempt",
        "span_seq": "span_seq",
    },
}
COLUMNS["effective_trials"] = COLUMNS["trials"]
COLUMNS["runner_assignments"] = {
    key: key for key in ("runner_assignment_id", "trial_id", "attempt", "agent_id", "job_id",
                         "lease_attempt", "lease_id", "price_setting_id")
}
COLUMNS["runner_receipts"] = {
    key: key for key in ("runner_receipt_id", "runner_assignment_id", "payload_hash", "submission")
}
COLUMNS["user_identities"] = {
    key: key for key in ("user_identity_id", "user_id", "provider", "provider_subject", "created_at", "free_used")
}
COLUMNS["free_used_identities"] = {
    key: key for key in ("free_used_identity_id", "identity_hash", "withdrawn_at")
}
COLUMNS["user_sessions"] = {
    key: key for key in ("user_session_id", "user_id", "token_hash", "expires_at", "created_at")
}
COLUMNS["user_consents"] = {
    key: key for key in ("user_consent_id", "user_id", "document_version", "agreed", "created_at")
}
COLUMNS["payments"] = {
    key: key for key in ("payment_id", "user_id", "order_id", "amount_krw", "status", "payment_key", "created_at", "paid_at")
}
COLUMNS["budget_topups"] = {
    key: key for key in ("budget_topup_id", "experiment_id", "request_id", "add_krw", "spent_krw", "created_by", "created_at")
}
COLUMNS["trial_suspects"] = {
    key: key for key in ("trial_suspect_id", "trial_grade_id", "source", "model", "prompt_hash", "items", "cost_krw", "created_at")
}
COLUMNS["agent_version_shares"] = {
    key: key for key in ("agent_version_share_id", "agent_version_id", "document_version", "created_at", "revoked_at")
}


def table(name: str) -> str:
    return f"sa_{name}"


def col(tbl: str, short: str) -> str:
    """짧은 칸 이름 → DB 칸 이름. 'id' 는 그 테이블의 PK."""
    if short == "id":
        return PK[tbl]
    return COLUMNS[tbl][short]


def plain(tbl: str, row: Mapping[str, Any]) -> dict:
    """DB 행(dict) → 짧은 이름 dict (예시 JSON·계약과 같은 모양). PK 는 'id'."""
    back = {v: k for k, v in COLUMNS[tbl].items()}
    out = {back.get(k, k): v for k, v in row.items()}
    pk = col(tbl, "id")
    if pk in row:
        out["id"] = row[pk]
    return out
