-- 판정기 rubric rc-1.15 (12/10 사용자 확정, 본 실험 재관문·held 채점용). 0002 의 rc-1.12 행은 그대로 두고 새 행을 추가
-- ①이 sa_grading_runs 를 만들 때 valid_from 이 가장 늦은 행을 복사하므로, 적용 뒤 새 채점 실행부터 rc-1.15
INSERT INTO sa_settings(scope, scope_ref, key, value, note) VALUES
  ('domain', 'it_ops', 'judge.settings',
   '{"schema_version":1,"temperature":0,"votes":3,"grounded_model":"gpt-4.1","tiebreak_model":"gpt-4.1","questions":["plan_steps","grounded","result_class"],"rubric_version":"rc-1.15"}',
   '판정기 rc-1.15 (12/10 확정, 사전 등록 1절). 다른 칸은 0002 와 같음');
