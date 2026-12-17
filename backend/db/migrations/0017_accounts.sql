-- 회원가입·로그인, 무료/구독, 동의 기록 (① 초안 12/17, 팀 확인 전).
-- 제한 숫자(에이전트 3개, 비교 1회, 보관 7일/30일)는 DB 에 넣지 않고 API 에서 확인함.

-- (1) 사용자: 간편로그인은 sa_user_identities 로 찾으므로 이메일은 연락처일 뿐. 없거나 다른 계정과 같아도 됨
ALTER TABLE sa_users
  ALTER COLUMN email DROP NOT NULL,
  DROP CONSTRAINT sa_users_email_key,
  ADD COLUMN password_hash text CONSTRAINT sa_users_password_is_hash CHECK (password_hash LIKE '$%'),
  ADD COLUMN plan text NOT NULL DEFAULT 'free' CONSTRAINT sa_users_plan_known CHECK (plan IN ('free', 'subscription')),
  ADD COLUMN plan_expires_at timestamptz,
  ADD CONSTRAINT sa_users_plan_expiry CHECK ((plan = 'subscription') = (plan_expires_at IS NOT NULL));
COMMENT ON COLUMN sa_users.password_hash IS '비밀번호 해시($argon2id$… 같은 형식). 원문은 저장 안 함. 간편로그인만 쓰면 NULL';
COMMENT ON COLUMN sa_users.plan IS '요금제: free 무료 / subscription 구독';
COMMENT ON COLUMN sa_users.plan_expires_at IS '구독이 끝나는 시각. 지나면 API 가 무료로 봄. 무료면 NULL';
COMMENT ON COLUMN sa_users.email IS '연락처 이메일. 제공자가 안 주면 NULL. 이 값으로 계정을 찾거나 합치지 않음 (비밀번호 로그인만 예외)';
-- 비밀번호 로그인은 이메일로 찾으므로 그 계정끼리만 이메일이 있어야 하고 겹치지 않음 (쓸지는 팀 확인 전)
ALTER TABLE sa_users ADD CONSTRAINT sa_users_password_needs_email CHECK (password_hash IS NULL OR email IS NOT NULL);
CREATE UNIQUE INDEX sa_users_password_email ON sa_users (lower(email)) WHERE password_hash IS NOT NULL;

-- (2) 간편로그인 연결. 같은 이메일이라고 자동으로 합치지 않고 제공자 쪽 ID 로만 찾음
CREATE TABLE sa_user_identities (
  user_identity_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id          bigint NOT NULL REFERENCES sa_users(user_id),
  provider         text NOT NULL CHECK (provider IN ('google', 'naver', 'github')),
  provider_subject text NOT NULL CHECK (provider_subject <> ''),
  created_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT sa_user_identities_subject_once UNIQUE (provider, provider_subject),
  CONSTRAINT sa_user_identities_provider_per_user UNIQUE (user_id, provider)
);
COMMENT ON TABLE sa_user_identities IS '간편로그인 계정 연결. 제공자의 접근 토큰은 저장 안 함';
COMMENT ON COLUMN sa_user_identities.provider_subject IS '제공자가 주는 바뀌지 않는 사용자 ID (이메일 아님)';

-- (3) 로그인 세션. 로그아웃하면 행을 지움
CREATE TABLE sa_user_sessions (
  user_session_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id         bigint NOT NULL REFERENCES sa_users(user_id),
  token_hash      text NOT NULL UNIQUE,
  expires_at      timestamptz NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE sa_user_sessions IS '로그인 세션. 쿠키 값 원문은 저장 안 하고 해시만';

-- (4) 개인정보 수집 동의. 철회도 새 행(agreed=false)으로 남기고 가장 최근 행을 봄
CREATE TABLE sa_user_consents (
  user_consent_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id          bigint NOT NULL REFERENCES sa_users(user_id),
  document_version text NOT NULL CHECK (document_version <> ''),
  agreed           boolean NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE sa_user_consents IS '[추가만] 개인정보 수집 동의·철회 기록';
COMMENT ON COLUMN sa_user_consents.document_version IS '사용자가 본 동의 문서의 버전';
CREATE INDEX sa_user_consents_latest ON sa_user_consents (user_id, user_consent_id DESC);
CREATE TRIGGER user_consents_append_only BEFORE UPDATE OR DELETE ON sa_user_consents
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change('추가만');

-- (5) 에이전트는 버전·실험이 남아 지울 수 없으므로 보관으로 등록 개수에서 뺌
ALTER TABLE sa_agents ADD COLUMN archived_at timestamptz;
COMMENT ON COLUMN sa_agents.archived_at IS '보관(숨김) 시각. NULL 인 것만 등록 개수로 셈';
