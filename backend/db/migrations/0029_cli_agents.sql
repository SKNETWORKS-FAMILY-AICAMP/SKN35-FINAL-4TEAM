-- 고객 PC 에서 자기 에이전트를 돌려 푸는 연결 방식 (① 12/28, 계약 초안에 4명 동의). 기존 행은 그대로.

-- 이름만 등록한 뒤 러너가 에이전트 이름·버전·설정 해시를 알리면 버전이 생김. 모델·온도·지시문은 우리가 모르므로 비움
ALTER TABLE sa_agent_versions DROP CONSTRAINT sa_agent_versions_connection_type_check;
ALTER TABLE sa_agent_versions ADD CONSTRAINT sa_agent_versions_connection_type_check
  CHECK (connection_type IN ('spec_upload', 'runner', 'api', 'cli'));
ALTER TABLE sa_agent_versions
  ALTER COLUMN model DROP NOT NULL, ALTER COLUMN model_provider DROP NOT NULL,
  ALTER COLUMN temperature DROP NOT NULL, ALTER COLUMN instructions DROP NOT NULL,
  ADD CONSTRAINT sa_agent_versions_unknown_only_for_cli CHECK (CASE WHEN connection_type = 'cli'
    THEN num_nonnulls(model, model_provider, temperature, instructions) = 0
    ELSE num_nulls(model, model_provider, temperature, instructions) = 0 END);
COMMENT ON COLUMN sa_agent_versions.connection_type IS '연결 방식: spec_upload 설정 파일 / runner 러너 / api API / cli 고객 PC 의 에이전트(원격 관문). 질문은 연결 방식이 아님 (questions_used)';
COMMENT ON COLUMN sa_agent_versions.model IS '모델 이름. cli 는 우리가 모르므로 NULL (알려 준 모델은 기준 후보 component_spec.models)';

-- 관문이 저장한 기록. 도구 호출과 답을 우리 서버가 직접 받으므로 러너 서명이 필요 없음
ALTER TABLE sa_trials DROP CONSTRAINT sa_trials_record_source_check;
ALTER TABLE sa_trials ADD CONSTRAINT sa_trials_record_source_check
  CHECK (record_source IN ('platform', 'runner', 'customer', 'gateway'));
COMMENT ON COLUMN sa_trials.record_source IS '기록 출처: platform 플랫폼 / runner 러너 / customer 고객 쪽 / gateway 원격 관문(에이전트는 고객 PC, 도구·답 기록은 우리 서버). 평가 가능성 프로파일';
