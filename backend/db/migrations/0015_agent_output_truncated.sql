-- 모델 출력 한도에 걸려 종료된 시행의 사유를 따로 저장합니다.
ALTER TABLE sa_trials
  DROP CONSTRAINT sa_trials_outcome_reason_known,
  ADD CONSTRAINT sa_trials_outcome_reason_known CHECK (outcome_reason IS NULL OR outcome_reason IN
    ('env_mcp_server_down', 'env_practice_repo_unreachable', 'env_practice_db_unreachable', 'env_llm_api_5xx',
     'env_worker_lost', 'env_write_proxy_error', 'llm_api_429',
     'agent_max_steps', 'agent_invalid_tool_call', 'agent_llm_refused', 'agent_output_truncated',
     'agent_crash', 'timeout_wall_clock'));
