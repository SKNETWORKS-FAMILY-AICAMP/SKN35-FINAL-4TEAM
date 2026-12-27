-- 예산이 모자라 채점 중에 멈춘 실험에 예산을 더해 남은 채점을 잇는다.
-- 처음 승인한 sa_experiments.budget_krw 는 그대로 둔다. 잠긴 실험의 설계를 못 바꾸는 규칙(trg_experiments)도 그대로다.
CREATE TABLE sa_budget_topups (
  budget_topup_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  experiment_id   bigint NOT NULL REFERENCES sa_experiments(experiment_id),
  request_id      uuid NOT NULL,
  add_krw         numeric NOT NULL CHECK (add_krw > 0 AND add_krw <= 1000000000),
  spent_krw       numeric NOT NULL CHECK (spent_krw >= 0),
  created_by      bigint NOT NULL REFERENCES sa_users(user_id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (experiment_id, request_id)
);
COMMENT ON TABLE sa_budget_topups IS '[추가만] 채점 중 예산이 모자라 멈춘 실험에 사용자가 더 승인한 금액';
COMMENT ON COLUMN sa_budget_topups.request_id IS '화면이 만든 요청 번호. 같은 요청을 두 번 보내도 한 번만 더함';
COMMENT ON COLUMN sa_budget_topups.spent_krw IS '승인할 때까지 비용 장부에 쌓인 금액 (사용자가 보고 승인한 값)';
CREATE TRIGGER budget_topups_append_only BEFORE UPDATE OR DELETE ON sa_budget_topups
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change('추가만');

-- 채점 단계에서 멈춘 경우만. 풀이 중에 멈춰 취소된 풀이가 있으면 일부 문항만으로 결론이 나므로 막는다.
CREATE FUNCTION trg_budget_topup_allowed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM sa_experiments WHERE experiment_id = NEW.experiment_id
     AND status = 'stopped' AND stop_reason = 'budget' FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION '예산이 모자라 멈춘 실험에만 예산을 더할 수 있습니다' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM sa_trials WHERE experiment_id = NEW.experiment_id AND status NOT IN ('finished', 'error'))
     OR NOT EXISTS (SELECT 1 FROM sa_grading_runs WHERE experiment_id = NEW.experiment_id
                       AND purpose = 'initial' AND finished_at IS NULL) THEN
    RAISE EXCEPTION '풀이가 모두 끝나고 채점만 남은 실험에만 예산을 더할 수 있습니다' USING ERRCODE = 'P0001';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER budget_topup_allowed BEFORE INSERT ON sa_budget_topups
  FOR EACH ROW EXECUTE FUNCTION trg_budget_topup_allowed();

-- 지금 쓸 수 있는 예산 = 처음 예산 + 더 승인한 금액. 처음 예산이 없으면(제한 없음) NULL.
CREATE FUNCTION experiment_budget_krw(p_experiment_id bigint) RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT e.budget_krw + coalesce((SELECT sum(t.add_krw) FROM sa_budget_topups t
                                   WHERE t.experiment_id = e.experiment_id), 0)
    FROM sa_experiments e WHERE e.experiment_id = p_experiment_id
$$;
