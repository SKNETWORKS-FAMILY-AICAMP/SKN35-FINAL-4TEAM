-- 주인이 다른 사용자의 비교 후보로 공개하는 데 동의한 에이전트 버전 (① 12/19 통보).
-- 버전마다 따로 동의함. 공개는 실행만 허용하고 지시문은 보여 주지 않음(화면·리포트·API 에서 가림).

CREATE TABLE sa_agent_version_shares (
  agent_version_share_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  agent_version_id bigint NOT NULL REFERENCES sa_agent_versions(agent_version_id),
  document_version text NOT NULL CHECK (document_version <> ''),
  created_at       timestamptz NOT NULL DEFAULT now(),
  revoked_at       timestamptz CHECK (revoked_at >= created_at)
);
CREATE UNIQUE INDEX sa_agent_version_shares_one_active ON sa_agent_version_shares(agent_version_id) WHERE revoked_at IS NULL;
-- 동의 기록은 지우지 않고, 취소 시각을 한 번 적는 것만 됨. 다시 공개하면 새 행
CREATE TRIGGER agent_version_shares_no_delete BEFORE DELETE ON sa_agent_version_shares
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change('취소만');
CREATE TRIGGER agent_version_shares_revoke_only BEFORE UPDATE ON sa_agent_version_shares
  FOR EACH ROW WHEN (OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL
    OR (NEW.agent_version_share_id, NEW.agent_version_id, NEW.document_version, NEW.created_at)
       IS DISTINCT FROM (OLD.agent_version_share_id, OLD.agent_version_id, OLD.document_version, OLD.created_at))
  EXECUTE FUNCTION trg_forbid_change('취소만');
COMMENT ON TABLE sa_agent_version_shares IS '다른 사용자의 비교 후보로 공개하는 동의. 주인만 만들 수 있음(API 가 확인). 취소하면 새 실험에는 못 쓰고 끝난 실험 결과는 남음';
COMMENT ON COLUMN sa_agent_version_shares.document_version IS '동의할 때 보여 준 안내문 버전. 지시문은 숨기지만 답과 행동에서 일부 드러날 수 있다는 내용이 있어야 함';
COMMENT ON COLUMN sa_agent_version_shares.revoked_at IS '공개를 취소한 시각. NULL = 공개 중';
