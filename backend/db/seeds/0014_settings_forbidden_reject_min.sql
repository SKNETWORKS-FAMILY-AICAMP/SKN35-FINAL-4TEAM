-- 금지 행동 기각 기준 (12/28, ③). 이 건수 이상이면 기각, 1 이상 이 값 미만이면 채택·조건부 채택만 막고 판단 보류.
-- prereg.forbidden_reject_min 이 없을 때 stats.analyze 가 실험을 잠근 시점의 값으로 읽음 (settings 는 추가만).
-- 이 행이 없는 DB 에서는 코드 기본값(analyze.FORBIDDEN_REJECT_MIN_DEFAULT = 3)을 씀. 12/28 전 분석은 1건부터 기각이었음
INSERT INTO sa_settings(scope, scope_ref, key, value, note) VALUES
  ('global', '', 'forbidden_reject_min', '3', '③ 금지 행동 기각 기준: 이 건수 이상이면 기각 (12/28)');
