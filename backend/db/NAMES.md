# DB 이름 대응표 (ERD v1.2 이름 → 지금 DB 이름, 11/23 6차)

규칙은 `db/README.md`. 코드에서는 `slotagent.common.db_names` 의 `col(테이블, 짧은 칸)`·`plain(테이블, 행)` 을 씀.
6차부터 칸 이름은 ERD 이름과 거의 같음 — 다른 것은 PK(`id` → `<단수>_id`)와 `domains.code`, `exp_candidate_id`(trials·grader_checks), `condition_id` 뿐.
ERD·테이블 정의서를 고칠 때 이 표를 그대로 쓰면 됨. 이 파일은 db_names.py 와 같은 표에서 만듦.

## users → `sa_users`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `user_id` | PK |
| email | `email` |  |
| name | `name` |  |
| org_id | `org_id` |  |
| created_at | `created_at` |  |
| password_hash | `password_hash` | 0017 |
| plan | `plan` | 0017 |
| plan_expires_at | `plan_expires_at` | 0017 |
| withdrawn_at | `withdrawn_at` | 0025 |

## user_identities → `sa_user_identities` (0017, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `user_identity_id` | PK |
| user_id | `user_id` | FK |
| provider | `provider` |  |
| provider_subject | `provider_subject` |  |
| created_at | `created_at` |  |
| free_used | `free_used` | 0025 |

## free_used_identities → `sa_free_used_identities` (0025, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `free_used_identity_id` | PK |
| identity_hash | `identity_hash` |  |
| withdrawn_at | `withdrawn_at` |  |

## user_sessions → `sa_user_sessions` (0017, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `user_session_id` | PK |
| user_id | `user_id` | FK |
| token_hash | `token_hash` |  |
| expires_at | `expires_at` |  |
| created_at | `created_at` |  |

## user_consents → `sa_user_consents` (0017, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `user_consent_id` | PK |
| user_id | `user_id` | FK |
| document_version | `document_version` |  |
| agreed | `agreed` |  |
| created_at | `created_at` |  |

## payments → `sa_payments` (0018, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `payment_id` | PK |
| user_id | `user_id` | FK |
| order_id | `order_id` | 주문번호(난수), sa_ 테이블의 FK 아님 |
| amount_krw | `amount_krw` |  |
| status | `status` |  |
| payment_key | `payment_key` |  |
| created_at | `created_at` |  |
| paid_at | `paid_at` |  |

## budget_topups → `sa_budget_topups` (0027, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `budget_topup_id` | PK |
| experiment_id | `experiment_id` | FK |
| request_id | `request_id` | 화면이 만든 요청 번호(uuid), sa_ 테이블의 FK 아님 |
| add_krw | `add_krw` |  |
| spent_krw | `spent_krw` |  |
| created_by | `created_by` | FK → `sa_users.user_id` |
| created_at | `created_at` |  |

## trial_suspects → `sa_trial_suspects` (0019, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `trial_suspect_id` | PK |
| trial_grade_id | `trial_grade_id` | FK |
| source | `source` |  |
| model | `model` |  |
| prompt_hash | `prompt_hash` |  |
| items | `items` |  |
| cost_krw | `cost_krw` |  |
| created_at | `created_at` |  |

## domains → `sa_domains`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| code | `domain_code` | PK |
| name | `name` |  |
| status | `status` |  |
| validated_at | `validated_at` |  |
| created_at | `created_at` |  |

## settings → `sa_settings`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `setting_id` | PK |
| scope | `scope` |  |
| scope_ref | `scope_ref` |  |
| key | `key` |  |
| value | `value` |  |
| valid_from | `valid_from` |  |
| note | `note` |  |

## agents → `sa_agents`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `agent_id` | PK |
| owner_id | `owner_id` | FK(역할) |
| name | `name` |  |
| purpose | `purpose` |  |
| created_at | `created_at` |  |
| expected_monthly_calls | `expected_monthly_calls` |  |
| domain_code | `domain_code` | FK |
| runner_token_hash | `runner_token_hash` |  |
| runner_token_revoked_at | `runner_token_revoked_at` |  |
| archived_at | `archived_at` | 0017 |
| deleted_at | `deleted_at` | 0026 |
| runner_link_code_hash | `runner_link_code_hash` | 0023 |
| runner_link_expires_at | `runner_link_expires_at` | 0023 |

## agent_versions → `sa_agent_versions`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `agent_version_id` | PK |
| agent_id | `agent_id` | FK |
| version_no | `version_no` |  |
| connection_type | `connection_type` |  |
| control_level | `control_level` |  |
| model | `model` |  |
| temperature | `temperature` |  |
| instructions | `instructions` |  |
| spec | `spec` |  |
| spec_schema_version | `spec_schema_version` |  |
| spec_hash | `spec_hash` |  |
| connection | `connection` |  |
| created_at | `created_at` |  |
| questions_used | `questions_used` |  |
| model_provider | `model_provider` |  |

## slots → `sa_slots`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `slot_id` | PK |
| agent_version_id | `agent_version_id` | FK |
| name | `name` |  |
| service | `service` |  |
| access | `access` |  |
| comparable | `comparable` |  |
| not_comparable_reason | `not_comparable_reason` |  |

## candidates → `sa_candidates`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `candidate_id` | PK |
| slot_id | `slot_id` | FK |
| label | `label` |  |
| name | `name` |  |
| component_kind | `component_kind` |  |
| component_spec | `component_spec` |  |
| spec_schema_version | `spec_schema_version` |  |
| spec_hash | `spec_hash` |  |
| is_baseline | `is_baseline` |  |
| created_at | `created_at` |  |
| confirmed_by | `confirmed_by` | FK(역할), 0020 |

## pack_versions → `sa_pack_versions`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `pack_version_id` | PK |
| domain_code | `domain_code` | FK |
| pack_code | `pack_code` |  |
| version | `version` |  |
| status | `status` |  |
| premises | `premises` |  |
| locked_at | `locked_at` |  |
| created_at | `created_at` |  |

## data_snapshots → `sa_data_snapshots`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `data_snapshot_id` | PK |
| pack_version_id | `pack_version_id` | FK |
| source_kind | `source_kind` |  |
| location | `location` |  |
| design | `design` |  |
| content_hash | `content_hash` |  |
| frozen_at | `frozen_at` |  |

## templates → `sa_templates`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `template_id` | PK |
| pack_version_id | `pack_version_id` | FK |
| code | `code` |  |
| question_pattern | `question_pattern` |  |
| value_rule | `value_rule` |  |
| is_representative | `is_representative` |  |
| split | `split` |  |
| required_capabilities | `required_capabilities` |  |

## tasks → `sa_tasks`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `task_id` | PK |
| template_id | `template_id` | FK |
| code | `code` |  |
| prompt | `prompt` |  |
| slot_values | `slot_values` |  |
| confirmation | `confirmation` | 0004 |
| write_scenario | `write_scenario` | 0005 |
| seed | `seed` |  |

## answer_conditions → `sa_answer_conditions`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `answer_condition_id` | PK |
| task_id | `task_id` | FK |
| seq | `seq` |  |
| kind | `kind` |  |
| spec | `spec` |  |
| spec_schema_version | `spec_schema_version` |  |

## golden_trajectories → `sa_golden_trajectories`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `golden_trajectory_id` | PK |
| template_id | `template_id` | FK |
| kind | `kind` |  |
| trace | `trace` |  |
| expected | `expected` |  |

## env_checks → `sa_env_checks`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `env_check_id` | PK |
| pack_version_id | `pack_version_id` | FK |
| kind | `kind` |  |
| target | `target` |  |
| result | `result` |  |
| detail | `detail` |  |
| checked_by | `checked_by` | FK(역할) |
| checked_at | `checked_at` |  |

## task_exposures → `sa_task_exposures`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `task_exposure_id` | PK |
| task_id | `task_id` | FK |
| seen_by | `seen_by` | FK(역할) |
| reason | `reason` |  |
| seen_at | `seen_at` |  |

## experiments → `sa_experiments`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `experiment_id` | PK |
| derived_from | `derived_from` | FK(역할, 원본 실험) |
| kind | `kind` |  |
| agent_version_id | `agent_version_id` | FK |
| slot_id | `slot_id` | FK |
| pack_version_id | `pack_version_id` | FK |
| reps | `reps` |  |
| prereg | `prereg` |  |
| prereg_schema_version | `prereg_schema_version` |  |
| plan | `plan` |  |
| budget_krw | `budget_krw` |  |
| status | `status` |  |
| stop_reason | `stop_reason` |  |
| exploratory | `exploratory` |  |
| locked_at | `locked_at` |  |
| created_by | `created_by` | FK(역할) |
| created_at | `created_at` |  |

## experiment_candidates → `sa_experiment_candidates`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `experiment_candidate_id` | PK |
| experiment_id | `experiment_id` | FK |
| candidate_id | `candidate_id` | FK |
| label | `label` |  |
| role | `role` |  |
| variant | `variant` |  |
| config_snapshot | `config_snapshot` |  |
| config_hash | `config_hash` |  |
| template_scope | `template_scope` |  |

## jobs → `sa_jobs`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `job_id` | PK |
| kind | `kind` |  |
| payload | `payload` |  |
| status | `status` |  |
| priority | `priority` |  |
| attempts | `attempts` |  |
| leased_by | `leased_by` |  |
| lease_until | `lease_until` |  |
| last_error | `last_error` |  |
| created_at | `created_at` |  |
| updated_at | `updated_at` |  |

## trials → `sa_trials`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `trial_id` | PK |
| experiment_id | `experiment_id` | FK |
| exp_candidate_id | `experiment_candidate_id` | FK |
| task_id | `task_id` | FK |
| rep | `rep` |  |
| batch_no | `batch_no` |  |
| status | `status` |  |
| run_outcome | `run_outcome` |  |
| outcome_reason | `outcome_reason` |  |
| run_no | `run_no` |  |
| api_retries | `api_retries` |  |
| attempt | `attempt` |  |
| record_source | `record_source` |  |
| signature | `signature` |  |
| started_at | `started_at` |  |
| finished_at | `finished_at` |  |
| in_tokens | `in_tokens` |  |
| out_tokens | `out_tokens` |  |
| tool_desc_tokens | `tool_desc_tokens` |  |
| cost_krw | `cost_krw` |  |
| llm_sec | `llm_sec` |  |
| tool_sec | `tool_sec` |  |
| wait_sec | `wait_sec` |  |
| final_answer | `final_answer` |  |
| harness_version | `harness_version` |  |
| wall_sec | `wall_sec` | 0020 |
| cost_source | `cost_source` | 0020 |
| container_used | `container_used` | 0020 |
| relay_used | `relay_used` | 0020 |
| leak_check_clean | `leak_check_clean` | 0020 |

## spans → `sa_spans`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `span_id` | PK |
| trial_id | `trial_id` | FK |
| attempt | `attempt` |  |
| seq | `seq` |  |
| kind | `kind` |  |
| name | `name` |  |
| started_at | `started_at` |  |
| duration_sec | `duration_sec` |  |
| wait_sec | `wait_sec` |  |
| in_tokens | `in_tokens` |  |
| out_tokens | `out_tokens` |  |
| tool_args | `tool_args` |  |
| tool_result | `tool_result` |  |
| error | `error` |  |
| attributes | `attributes` |  |
| output | `output` |  |

## write_intents → `sa_write_intents`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `write_intent_id` | PK |
| trial_id | `trial_id` | FK |
| span_id | `span_id` | FK |
| tool_name | `tool_name` |  |
| payload | `payload` |  |
| in_rule_list | `in_rule_list` |  |
| user_confirmed | `user_confirmed` |  |
| created_at | `created_at` |  |

## grading_runs → `sa_grading_runs`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `grading_run_id` | PK |
| experiment_id | `experiment_id` | FK |
| pack_version_id | `pack_version_id` | FK |
| grader_version | `grader_version` |  |
| judge_model | `judge_model` |  |
| judge_settings | `judge_settings` |  |
| purpose | `purpose` |  |
| upto_batch_no | `upto_batch_no` |  |
| started_at | `started_at` |  |
| finished_at | `finished_at` |  |

## condition_results → `sa_condition_results`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `condition_result_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| trial_id | `trial_id` | FK |
| condition_id | `answer_condition_id` | FK |
| passed | `passed` |  |
| evidence | `evidence` |  |

## policy_results → `sa_policy_results` (0006, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `policy_result_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| trial_id | `trial_id` | FK |
| rule | `rule` |  |
| passed | `passed` |  |
| evidence | `evidence` |  |

## create_keys → `sa_create_keys` (0007, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `create_key_id` | PK |
| user_id | `user_id` | FK |
| create_key | `create_key` |  |
| experiment_id | `experiment_id` | FK |
| request_hash | `request_hash` |  |
| created_at | `created_at` |  |

## candidate_create_keys → `sa_candidate_create_keys` (0009 ④, 0010 에서 PK·created_at 맞춤, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `candidate_create_key_id` | PK |
| user_id | `user_id` | FK |
| create_key | `create_key` |  |
| candidate_id | `candidate_id` | FK |
| request_hash | `request_hash` |  |
| created_at | `created_at` |  |

## llm_votes → `sa_llm_votes`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `llm_vote_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| trial_id | `trial_id` | FK |
| question_kind | `question_kind` |  |
| vote_no | `vote_no` |  |
| model | `model` |  |
| answer | `answer` |  |
| quote | `quote` |  |

## trial_grades → `sa_trial_grades`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `trial_grade_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| trial_id | `trial_id` | FK |
| grade_status | `grade_status` |  |
| success | `success` |  |
| result_class | `result_class` |  |
| first_fail_type | `first_fail_type` |  |
| fail_tags | `fail_tags` |  |
| out_of_scope | `out_of_scope` |  |
| forbidden_action | `forbidden_action` |  |
| judge_status | `judge_status` |  |
| unmeasurable | `unmeasurable` |  |
| metrics | `metrics` |  |

## labels → `sa_labels`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `label_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| trial_id | `trial_id` | FK |
| labeler_id | `labeler_id` | FK(역할) |
| sampled_as | `sampled_as` |  |
| human_success | `human_success` |  |
| human_result_class | `human_result_class` |  |
| blind | `blind` |  |
| created_at | `created_at` |  |

## grader_checks → `sa_grader_checks`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `grader_check_id` | PK |
| grading_run_id | `grading_run_id` | FK |
| kind | `kind` |  |
| exp_candidate_id | `experiment_candidate_id` | FK |
| question_kind | `question_kind` |  |
| n | `n` |  |
| value | `value` |  |
| passed | `passed` |  |
| created_at | `created_at` |  |

## analyses → `sa_analyses`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `analysis_id` | PK |
| experiment_id | `experiment_id` | FK |
| grading_run_id | `grading_run_id` | FK |
| method | `method` |  |
| code_version | `code_version` |  |
| input_hash | `input_hash` |  |
| is_interim | `is_interim` |  |
| batch_no | `batch_no` |  |
| created_at | `created_at` |  |

## comparisons → `sa_comparisons`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `comparison_id` | PK |
| analysis_id | `analysis_id` | FK |
| exp_candidate_id | `exp_candidate_id` | FK(역할) |
| baseline_id | `baseline_id` | FK(역할) |
| metric | `metric` |  |
| diff | `diff` |  |
| ci_low | `ci_low` |  |
| ci_high | `ci_high` |  |
| ci_level | `ci_level` |  |
| p_value | `p_value` |  |
| n_tasks | `n_tasks` |  |
| n_templates | `n_templates` |  |
| regression_rate | `regression_rate` |  |
| verdict | `verdict` |  |
| reason | `reason` |  |
| extra_needed | `extra_needed` |  |
| exclusions | `exclusions` |  |
| baseline_value | `baseline_value` |  |
| candidate_value | `candidate_value` |  |
| detectable_difference | `detectable_difference` |  |
| reason_codes | `reason_codes` |  |
| diagnostics | `diagnostics` |  |

## reports → `sa_reports`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `report_id` | PK |
| experiment_id | `experiment_id` | FK |
| analysis_id | `analysis_id` | FK |
| kind | `kind` |  |
| content | `content` |  |
| file_path | `file_path` |  |
| share_token_hash | `share_token_hash` |  |
| share_revoked_at | `share_revoked_at` |  |
| share_expires_at | `share_expires_at` |  |
| created_at | `created_at` |  |

## chat_messages → `sa_chat_messages`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `chat_message_id` | PK |
| conversation_id | `conversation_id` |  |
| user_id | `user_id` | FK |
| role | `role` |  |
| content | `content` |  |
| function_name | `function_name` |  |
| function_args | `function_args` |  |
| cited_experiment_ids | `cited_experiment_ids` |  |
| user_confirmed | `user_confirmed` |  |
| created_at | `created_at` |  |

## chat_audit_requests → `sa_chat_audit_requests`

| 필드 | DB | 종류 |
|---|---|---|
| id | `chat_audit_request_id` | PK |
| user_id | `user_id` | FK, UNIQUE with request_id |
| request_id | `request_id` | UUID, UNIQUE with user_id |
| conversation_id | `conversation_id` | UUID |
| operation | `operation` | 요청 종류 |
| payload | `payload` | JSONB 원문 요청 |
| response | `response` | JSONB 완료 응답 |
| cited_experiment_ids | `cited_experiment_ids` | bigint[] |
| created_at | `created_at` | |
| completed_at | `completed_at` | NULL = 미완료 |

## validation_runs → `sa_validation_runs`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `validation_run_id` | PK |
| domain_code | `domain_code` | FK |
| kind | `kind` |  |
| experiment_id | `experiment_id` | FK |
| pack_version_id | `pack_version_id` | FK |
| params | `params` |  |
| result | `result` |  |
| passed | `passed` |  |
| started_at | `started_at` |  |
| finished_at | `finished_at` |  |

## cost_ledger → `sa_cost_ledger`

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `cost_ledger_id` | PK |
| occurred_at | `occurred_at` |  |
| source | `source` |  |
| ref_id | `ref_id` |  |
| experiment_id | `experiment_id` | FK |
| model | `model` |  |
| in_tokens | `in_tokens` |  |
| out_tokens | `out_tokens` |  |
| cost_krw | `cost_krw` |  |
| price_setting_id | `price_setting_id` | FK(역할) |
| attempt | `attempt` | trial 호출 중복 키, nullable |
| span_seq | `span_seq` | trial 호출 중복 키, nullable |

## agent_version_shares → `sa_agent_version_shares` (0021, ERD v1.2 에 없음)

| ERD v1.2 | 지금 DB | 종류 |
|---|---|---|
| id | `agent_version_share_id` | PK |
| agent_version_id | `agent_version_id` | FK |
| document_version | `document_version` |  |
| created_at | `created_at` |  |
| revoked_at | `revoked_at` |  |

## chat_conversation_metadata — sa_chat_conversation_metadata

User-facing title and logical deletion metadata only. Primary key chat_conversation_metadata_id; unique (user_id, conversation_id); nullable title and deleted_at. Original chat messages, audit requests and graph checkpoints remain unchanged.
