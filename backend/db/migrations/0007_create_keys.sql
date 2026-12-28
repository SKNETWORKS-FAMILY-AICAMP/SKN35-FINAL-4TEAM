-- 실험 초안 저장 중복 방지 키 (2026-11-30, 오케스트레이터 설계 7절 1). ① 먼저 적용, 4명 확인 전.
-- 같은 사용자가 같은 키로 다시 저장하면 새 실험을 만들지 않고 처음 만든 실험을 돌려줍니다.
-- 키와 실험은 POST /api/experiments 의 한 트랜잭션 안에서 같이 저장합니다.
CREATE TABLE sa_create_keys (
  create_key_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id        bigint NOT NULL REFERENCES sa_users(user_id),
  create_key     text NOT NULL CHECK (length(create_key) BETWEEN 1 AND 200),
  experiment_id  bigint NOT NULL UNIQUE REFERENCES sa_experiments(experiment_id),
  request_hash   text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT sa_create_keys_per_user UNIQUE (user_id, create_key)
);
CREATE TRIGGER create_keys_append_only BEFORE UPDATE OR DELETE ON sa_create_keys
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change('추가만');
COMMENT ON TABLE sa_create_keys IS '실험 초안 저장 중복 방지 키 [추가만]: 같은 사용자·같은 키의 다시 보낸 저장 요청이 처음 실험을 돌려받게 함';
COMMENT ON COLUMN sa_create_keys.create_key_id IS '행 번호. 자동으로 1씩 늘어나는 내부 ID';
COMMENT ON COLUMN sa_create_keys.user_id IS '저장을 요청한 사용자 (키는 사용자마다 따로)';
COMMENT ON COLUMN sa_create_keys.create_key IS '요청의 idempotency_key (오케스트레이터는 thread_id:승인 해시를 다시 해시한 값)';
COMMENT ON COLUMN sa_create_keys.experiment_id IS '이 키로 처음 만든 실험';
COMMENT ON COLUMN sa_create_keys.request_hash IS '키를 뺀 요청의 정규 해시. 같은 키에 다른 요청이 오면 idempotency_conflict';
COMMENT ON COLUMN sa_create_keys.created_at IS '처음 저장한 시각';
