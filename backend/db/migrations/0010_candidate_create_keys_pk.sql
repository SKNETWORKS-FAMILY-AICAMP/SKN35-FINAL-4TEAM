-- 후보 등록 중복 방지 키(0009, ④)를 이름 규칙(PK = <테이블 단수>_id)과 0007 sa_create_keys 모양에 맞춤 (2026-12-03, ①).
-- 두 칸 PK(user_id, create_key) → 행 번호 PK + 같은 두 칸 UNIQUE. 찾기·넣기 코드(api/eng_intake.py)는 그대로 동작합니다.
-- ALTER TABLE 은 행 트리거를 부르지 않아 추가만(append_only) 트리거와 부딪히지 않습니다.
ALTER TABLE sa_candidate_create_keys DROP CONSTRAINT sa_candidate_create_keys_pkey;
ALTER TABLE sa_candidate_create_keys ADD COLUMN candidate_create_key_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY;
ALTER TABLE sa_candidate_create_keys ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE sa_candidate_create_keys ADD CONSTRAINT sa_candidate_create_keys_per_user UNIQUE (user_id, create_key);

COMMENT ON TABLE sa_candidate_create_keys IS '후보 등록 중복 방지 키 [추가만]: 같은 사용자·같은 키로 다시 보낸 등록 요청이 처음 만든 후보를 돌려받게 함';
COMMENT ON COLUMN sa_candidate_create_keys.candidate_create_key_id IS '행 번호. 자동으로 1씩 늘어나는 내부 ID';
COMMENT ON COLUMN sa_candidate_create_keys.user_id IS '등록을 요청한 사용자 (키는 사용자마다 따로)';
COMMENT ON COLUMN sa_candidate_create_keys.create_key IS '요청의 중복 방지 키';
COMMENT ON COLUMN sa_candidate_create_keys.candidate_id IS '이 키로 처음 만든 후보';
COMMENT ON COLUMN sa_candidate_create_keys.request_hash IS '키를 뺀 요청의 정규 해시. 같은 키에 다른 요청이 오면 idempotency_conflict';
COMMENT ON COLUMN sa_candidate_create_keys.created_at IS '처음 저장한 시각 (0009 로 이미 있던 행은 0010 적용 시각)';
