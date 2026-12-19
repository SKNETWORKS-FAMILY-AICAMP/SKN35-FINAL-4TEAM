-- 외부 에이전트를 통째로 후보로 등록하고 실행 결과를 남길 자리 (① 12/19 통보, P-15 CLI 쪽).
-- 기존 행은 그대로이고 새 칸은 비어 있음. 워커가 외부 에이전트를 실행하는 코드는 아직 없음.

-- 자리: "에이전트 전체"는 서비스와 읽기/쓰기가 없음. 에이전트 버전마다 하나.
ALTER TABLE sa_slots ALTER COLUMN service DROP NOT NULL, ALTER COLUMN access DROP NOT NULL,
  ADD CONSTRAINT sa_slots_service_access_together CHECK ((service IS NULL) = (access IS NULL));
CREATE UNIQUE INDEX sa_slots_one_whole_agent ON sa_slots(agent_version_id) WHERE service IS NULL;
COMMENT ON COLUMN sa_slots.service IS '서비스 코드. NULL = 에이전트 전체 자리(component_kind = whole_agent 후보만)';
COMMENT ON COLUMN sa_slots.access IS 'read / write. NULL = 에이전트 전체 자리';

-- 후보
ALTER TABLE sa_candidates DROP CONSTRAINT sa_candidates_component_kind_check;
ALTER TABLE sa_candidates ADD CONSTRAINT sa_candidates_component_kind_check
  CHECK (component_kind IN ('tool_bundle', 'custom_tool', 'tool_search', 'prompt', 'model', 'skill', 'workflow', 'whole_agent'));
ALTER TABLE sa_candidates ADD COLUMN confirmed_by bigint REFERENCES sa_users(user_id),
  ADD CONSTRAINT sa_candidates_handoff_confirmed CHECK (NOT (component_spec ? 'handoff_tools') OR confirmed_by IS NOT NULL);
COMMENT ON COLUMN sa_candidates.confirmed_by IS '등록 내용(넘기기 도구 등)을 확인한 사람. spec_hash 에 안 들어가게 여기에 둠. 넘기기 도구가 있으면 필수';

-- 풀이: 못 잰 값은 0 이 아니라 NULL
ALTER TABLE sa_trials ALTER COLUMN api_retries DROP NOT NULL,
  ADD COLUMN wall_sec numeric CHECK (wall_sec >= 0),
  ADD COLUMN cost_source text CHECK (cost_source IN ('measured', 'reported', 'none')),
  ADD COLUMN container_used boolean,
  ADD COLUMN relay_used boolean,
  ADD COLUMN leak_check_clean boolean,
  ADD CONSTRAINT sa_trials_cost_source_matches CHECK (cost_source IS NULL OR (cost_source = 'none') = (cost_krw IS NULL));
COMMENT ON COLUMN sa_trials.wall_sec IS '시작부터 끝까지 걸린 시간(초). 에이전트 전체 비교의 속도는 이 값으로만 비교. 다른 풀이는 NULL';
COMMENT ON COLUMN sa_trials.cost_source IS 'measured 우리가 잰 값 / reported 에이전트가 알려 준 값 / none 못 잼(cost_krw 는 NULL). NULL = 에이전트 전체 비교가 아닌 풀이';
COMMENT ON COLUMN sa_trials.container_used IS '격리 컨테이너로 실행한 것이 확인됐는지. NULL = 해당 없음. 후보에 정한 조건이 아니라 실제 기록';
COMMENT ON COLUMN sa_trials.relay_used IS '모델 호출이 우리 중계를 지난 것이 확인됐는지. NULL = 해당 없음';
COMMENT ON COLUMN sa_trials.leak_check_clean IS '실행 전 이미지 정답 검색에서 아무것도 안 나왔는지. NULL = 검사 안 함. container_used·relay_used 와 셋 다 true 인 풀이만 순위 대상 (② 12/19)';
CREATE OR REPLACE VIEW sa_effective_trials AS
SELECT DISTINCT ON (experiment_candidate_id, task_id, rep) *
  FROM sa_trials
 WHERE status IN ('finished', 'error')
 ORDER BY experiment_candidate_id, task_id, rep, run_no DESC;

-- 비용 장부: 호출별로 못 나누는 풀이는 금액만 한 줄. 이 줄은 span_seq 가 없고 풀이·시도마다 하나.
ALTER TABLE sa_cost_ledger ALTER COLUMN model DROP NOT NULL, ALTER COLUMN in_tokens DROP NOT NULL, ALTER COLUMN out_tokens DROP NOT NULL,
  ADD CONSTRAINT sa_cost_ledger_unknown_only_for_trial_total CHECK (
    (model IS NOT NULL AND in_tokens IS NOT NULL AND out_tokens IS NOT NULL)
    OR (source = 'trial' AND ref_id IS NOT NULL AND attempt IS NOT NULL AND span_seq IS NULL));
CREATE UNIQUE INDEX sa_cost_ledger_trial_total_once ON sa_cost_ledger(ref_id, attempt)
  WHERE source = 'trial' AND span_seq IS NULL AND attempt IS NOT NULL;
COMMENT ON COLUMN sa_cost_ledger.model IS '부른 모델. NULL = 금액만 아는 외부 에이전트 풀이의 합계 줄(토큰도 NULL 가능)';
COMMENT ON COLUMN sa_candidates.component_kind IS '[확장] 바꾸는 구성 요소 종류: tool_bundle 도구 묶음 / custom_tool 직접 만든 도구 / tool_search 도구 검색 / prompt 지시문 / model / skill / workflow / whole_agent 에이전트 전체';
