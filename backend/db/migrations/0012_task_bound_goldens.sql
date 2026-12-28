-- 같은 유형·종류라도 다른 문항의 예외 경로를 등록한다. 행을 바꾸지 않아 기존 fingerprint는 유지한다.
ALTER TABLE sa_golden_trajectories
  DROP CONSTRAINT sa_golden_trajectories_template_id_kind_key;
CREATE UNIQUE INDEX sa_golden_trajectories_task_kind_key
  ON sa_golden_trajectories (template_id, kind, (trace #>> '{spans,0,attributes,golden.task_code}'))
  NULLS NOT DISTINCT;
