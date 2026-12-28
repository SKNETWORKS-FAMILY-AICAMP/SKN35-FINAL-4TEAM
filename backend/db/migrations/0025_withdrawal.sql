-- 회원 탈퇴 (① 12/23). 사용자 행은 실험·동의·결제가 가리켜 남기고 이름·이메일·로그인 연결만 지움.
-- 0024 는 ④ 챗봇 브랜치가 씀.

ALTER TABLE sa_users ADD COLUMN withdrawn_at timestamptz,
  ADD CONSTRAINT sa_users_withdrawn_no_contact CHECK (withdrawn_at IS NULL OR (email IS NULL AND password_hash IS NULL));
COMMENT ON COLUMN sa_users.withdrawn_at IS '탈퇴 시각. 채워지면 이름·이메일·로그인 연결이 지워진 상태';

ALTER TABLE sa_user_identities ADD COLUMN free_used boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN sa_user_identities.free_used IS '탈퇴 전 계정에서 이미 쓴 무료 비교. true 면 무료 횟수로 안 셈';

-- 탈퇴한 뒤 다시 가입해 무료 비교를 또 받는 것을 막음. 무료 비교를 쓴 로그인만 남김
CREATE TABLE sa_free_used_identities (
  free_used_identity_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  identity_hash         text NOT NULL UNIQUE CHECK (identity_hash <> ''),
  withdrawn_at          timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE sa_free_used_identities IS '탈퇴한 사람이 이미 쓴 무료 비교. 1년 뒤 지움. 사용자 번호와 이어지지 않음';
COMMENT ON COLUMN sa_free_used_identities.identity_hash IS '제공자와 제공자 쪽 ID 의 HMAC-SHA256 (비밀값 SLOTAGENT_AUTH_SECRET). 원래 ID 는 저장 안 함';
COMMENT ON COLUMN sa_free_used_identities.withdrawn_at IS '탈퇴 시각. 1년이 지나면 지움';
