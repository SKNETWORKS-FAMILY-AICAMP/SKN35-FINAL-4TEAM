-- 사람이 확인한 메모 도구(whole_agent.memo_tools)도 넘기기 도구처럼 확인한 사람이 있어야 함 (① 12/20, 기준은 ② 12/20 회신).
-- 새 칸은 없고 기존 행에는 영향 없음.
ALTER TABLE sa_candidates
  ADD CONSTRAINT sa_candidates_memo_confirmed CHECK (NOT (component_spec ? 'memo_tools') OR confirmed_by IS NOT NULL);
COMMENT ON COLUMN sa_candidates.confirmed_by IS '등록 내용(넘기기·메모 도구 등)을 확인한 사람. spec_hash 에 안 들어가게 여기에 둠. 넘기기·메모 도구가 있으면 필수';
