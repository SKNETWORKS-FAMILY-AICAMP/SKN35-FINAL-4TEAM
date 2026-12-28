-- 정답 조건 calls: 실제 호출 횟수·페이지 커서 연결 (2026-12-10, ② v0.3 검수 대응). 세부 모양은 contracts 검사가 맡습니다.
ALTER TABLE sa_answer_conditions DROP CONSTRAINT sa_answer_conditions_kind_check;
ALTER TABLE sa_answer_conditions ADD CONSTRAINT sa_answer_conditions_kind_check
  CHECK (kind IN ('info', 'link', 'order', 'forbidden', 'uses', 'end_state', 'exact_writes', 'calls'));
COMMENT ON COLUMN sa_answer_conditions.kind IS '조건 종류: info 필요 정보 / link 연결 근거 / order 순서 / forbidden 금지 행동 / uses 필수 기능 호출 / end_state 종료 상태 / exact_writes 정확한 쓰기 / calls 실제 호출 횟수·커서 연결';
