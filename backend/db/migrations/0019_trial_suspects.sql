-- 실패한 dev 풀이에서 AI 가 고른 "먼저 확인해 볼 곳" (① 12/19 통보). 진단용이라 판정·통계에 쓰지 않음.

CREATE TABLE sa_trial_suspects (
  trial_suspect_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  trial_grade_id   bigint NOT NULL UNIQUE REFERENCES sa_trial_grades(trial_grade_id),
  source           text NOT NULL CHECK (source IN ('llm', 'rules')),
  model            text NOT NULL,
  prompt_hash      text NOT NULL,
  items            jsonb NOT NULL CHECK (jsonb_typeof(items) = 'array' AND jsonb_array_length(items) <= 3),
  cost_krw         numeric NOT NULL CHECK (cost_krw >= 0),
  created_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE sa_trial_suspects IS '실패한 dev 풀이에서 먼저 확인해 볼 곳. 원인 판정이 아님. held 는 넣지 않음';
COMMENT ON COLUMN sa_trial_suspects.source IS 'llm = 모델이 고름, rules = 모델 응답을 읽지 못해 규칙 결과를 씀';
COMMENT ON COLUMN sa_trial_suspects.items IS '[{span_seq, reason, certain}] 최대 3개. certain = 규칙 위반으로 확인된 곳. 빈 배열 = 짚을 곳을 못 찾음';
COMMENT ON COLUMN sa_trial_suspects.prompt_hash IS '안내문의 sha256. 안내문이 바뀌면 다른 결과로 봄';
