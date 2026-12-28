-- 에이전트 삭제 (① 12/27, ② 요청). 버전·실험·리포트가 가리켜 행은 남기고 목록에서만 뺌.
-- 실험을 지우면 무료 비교 횟수(실험 수로 셈)가 되살아나므로 기록은 그대로 둠.
-- 삭제한 것은 보관도 된 상태라 등록 개수·새 실험·비교 상대에서 빠짐.
ALTER TABLE sa_agents ADD COLUMN deleted_at timestamptz,
  ADD CONSTRAINT sa_agents_deleted_is_archived CHECK (deleted_at IS NULL OR archived_at IS NOT NULL);
COMMENT ON COLUMN sa_agents.deleted_at IS '사용자가 삭제한 시각. 채워지면 목록에 안 나오고 되돌릴 수 없음';
