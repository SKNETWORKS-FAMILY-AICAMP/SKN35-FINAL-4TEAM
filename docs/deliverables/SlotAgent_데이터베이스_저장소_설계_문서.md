# SlotAgent 데이터베이스 저장소 설계 문서

11월 19일 제출본을 옮긴 것이다. [구글 드라이브 원본](https://docs.google.com/document/d/1QLpOhG4DKdZoUeh2Ly2JR44K4HmjvqXq/edit)

초기 설계(기획서 1.2)라 테이블 이름과 개수가 지금 DB 와 다르다. 지금 구조는 [ERD](../architecture/eng_erd.md)를 본다.

SK 네트웍스 Family AI 4팀 데이터베이스 / 저장소 설계 문서

SlotAgent 1.2

| 산출물 단계 | 데이터 수집 및 저장                                           |
|-------------|---------------------------------------------------------------|
| 제출 일자   | 2026.11.19.                                                   |
| 깃허브 경로 | https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM |
| 작성 팀원   | 고은하                                                        |

### 관계형 데이터베이스 (RDB; Relational Database)

## 1. 모델링 방법

모델링 방법 | 기획서 §4~8을 기준으로 평가팩, 실험, 실행, 채점, 통계 결과를 모델링했다. 동일 실행의 재채점은 채점 배치로, 재실행은 실행 ID로 추적한다.

정규화 수준 | 반복 관계는 3정규형을 목표로 분리한다. 도구별 가변 속성과 고정 실행 설정은 JSONB로 기록하고, 원본 파일은 URI와 해시로 참조한다.

도구 | PostgreSQL 대상 논리·물리 설계, Graphviz ERD.

설계 가정 | 개인과 기업은 계정을 공용으로 사용하고 워크스페이스 유형과 멤버십으로 구분한다. 가입 및 역할 정책은 팀 확인이 필요하다.

출처 | SlotAgent 1.2 기획서와 기존 SlotAgent 1.2 논리 ERD.

## 2. 논리 데이터 모델

### 2.1 엔터티 목록

| 구분 | 테이블 | 제약 대상 | 제약 유형 | 주요 속성 |
|----|----|----|----|----|
| 기본키 | account | id | UUID PK | 계정 |
| 기본키 | workspace | id | UUID PK | 개인 또는 팀 워크스페이스 |
| 기본키 | membership | workspace_id, account_id | 복합 PK | 워크스페이스 참여 |
| 기본키 | agent | id | UUID PK | 평가 대상 에이전트 |
| 기본키 | agent_version | id | UUID PK | 에이전트 고정 구성 |
| 기본키 | slot | id | UUID PK | 교체할 기능 슬롯 |
| 기본키 | experiment | id | UUID PK | 실험 및 사전 등록 |
| 기본키 | candidate | id | UUID PK | 기준 및 교체 후보 |
| 기본키 | run | id | UUID PK | 실험 실행 이력 |
| 기본키 | pack_version | id | UUID PK | 도메인별 평가팩 버전 |
| 기본키 | dataset_snapshot | id | UUID PK | 고정 데이터 버전 |
| 기본키 | task_template | id | UUID PK | 문항 유형 및 통계 묶음 |
| 기본키 | task | id | UUID PK | 실제 실행 문항 |
| 기본키 | answer_rule | id | UUID PK | 문항별 정답 조건 |
| 기본키 | golden_trace | id | UUID PK | 기대 판정이 붙은 검증 궤적 |
| 기본키 | tool_fixture | id | UUID PK | 연습 도구 계약과 대체 응답 |
| 기본키 | experiment_task | experiment_id, task_id | 복합 PK | 실험의 문항 배치 |
| 기본키 | run_candidate | run_id, candidate_id | 복합 PK | 실행에 포함된 후보와 관측 범위 |
| 기본키 | run_job | id | UUID PK | 평가 워커 작업 큐 |
| 기본키 | trial | id | UUID PK | 후보의 문항 반복 풀이 |
| 기본키 | trace_span | id | UUID PK | 모델 및 도구 이벤트 |
| 기본키 | scoring_revision | id | UUID PK | 규칙 및 판정기 버전 |
| 기본키 | score | id | UUID PK | 풀이의 채점 결과 |
| 기본키 | rule_result | id | UUID PK | 조건별 판정과 근거 |
| 기본키 | judge_vote | id | UUID PK | LLM 판정기 투표 |
| 기본키 | analysis | id | UUID PK | 통계 분석 및 순차 확인 |
| 기본키 | comparison | id | UUID PK | 기준 대비 후보 판정 |
| 기본키 | metric_result | id | UUID PK | 분석별 정량 지표 |
| 기본키 | report | id | UUID PK | 상세 리포트 및 한 장 요약서 |
| 기본키 | validation_run | id | UUID PK | 평가 방법 검증 실행 |
| 기본키 | validation_metric | id | UUID PK | 검증 지표와 통과 상태 |
| 기본키 | human_label | id | UUID PK | 채점기 검증용 사람 라벨 |
| 유일 키 | account | email | UNIQUE | 이메일 중복 방지 |

### 2.2 엔터티 관계

표의 관계는 부모 1건에 연결 가능한 자식 수를 뜻한다. 선택 FK는 3.1의 Not Null 열에서 확인할 수 있다. membership, experiment_task, run_candidate가 다대다 관계를 연결한다.

| 관계명                        | 주 엔터티        | 종 엔터티         | 관계     |
|-------------------------------|------------------|-------------------|----------|
| 소속 워크스페이스             | workspace        | membership        | 1 : 0..N |
| 참여 계정                     | account          | membership        | 1 : 0..N |
| 소유 워크스페이스             | workspace        | agent             | 1 : 0..N |
| 대상 에이전트                 | agent            | agent_version     | 1 : 0..N |
| 슬롯이 속한 구성              | agent_version    | slot              | 1 : 0..N |
| 기준 구성 버전                | agent_version    | experiment        | 1 : 0..N |
| 사용한 평가팩                 | pack_version     | experiment        | 1 : 0..N |
| 교체 슬롯. 슬롯 비교에서 필수 | slot             | experiment        | 1 : 0..N |
| 실험 생성 계정                | account          | experiment        | 1 : 0..N |
| 소속 실험                     | experiment       | candidate         | 1 : 0..N |
| 실행 실험                     | experiment       | run               | 1 : 0..N |
| 선행 실행                     | run              | run               | 1 : 0..N |
| 스냅샷 소속 팩                | pack_version     | dataset_snapshot  | 1 : 0..N |
| 유형 소속 팩                  | pack_version     | task_template     | 1 : 0..N |
| 생성 유형                     | task_template    | task              | 1 : 0..N |
| 채점 대상 문항                | task             | answer_rule       | 1 : 0..N |
| 검증 문항                     | task             | golden_trace      | 1 : 0..N |
| 도구 계약 소속 팩             | pack_version     | tool_fixture      | 1 : 0..N |
| 문항별 고정 응답의 대상       | task             | tool_fixture      | 1 : 0..N |
| 등록 실험                     | experiment       | experiment_task   | 1 : 0..N |
| 선택 문항                     | task             | experiment_task   | 1 : 0..N |
| 부모 실행                     | run              | run_candidate     | 1 : 0..N |
| 실행 후보                     | candidate        | run_candidate     | 1 : 0..N |
| 처리할 실행                   | run              | run_job           | 1 : 0..N |
| 소속 풀이                     | trial            | trace_span        | 1 : 0..N |
| 부모 이벤트                   | trace_span       | trace_span        | 1 : 0..N |
| 정답 조건 팩                  | pack_version     | scoring_revision  | 1 : 0..N |
| 채점한 풀이                   | trial            | score             | 1 : 0..N |
| 적용한 채점기                 | scoring_revision | score             | 1 : 0..N |
| 부모 점수                     | score            | rule_result       | 1 : 0..N |
| 적용 정답 조건                | answer_rule      | rule_result       | 1 : 0..N |
| 판정할 조건                   | rule_result      | judge_vote        | 1 : 0..N |
| 분석 대상 실행                | run              | analysis          | 1 : 0..N |
| 사용 채점 버전                | scoring_revision | analysis          | 1 : 0..N |
| 분석 결과                     | analysis         | comparison        | 1 : 0..N |
| 기준 후보                     | candidate        | comparison        | 1 : 0..N |
| 비교 후보                     | candidate        | comparison        | 1 : 0..N |
| 분석 결과                     | analysis         | metric_result     | 1 : 0..N |
| 후보별 지표일 때 참조         | candidate        | metric_result     | 1 : 0..N |
| 근거 분석                     | analysis         | report            | 1 : 0..N |
| 검증 환경 팩                  | pack_version     | validation_run    | 1 : 0..N |
| 검증 채점 버전                | scoring_revision | validation_run    | 1 : 0..N |
| 검증 실행                     | validation_run   | validation_metric | 1 : 0..N |
| 검증 실행                     | validation_run   | human_label       | 1 : 0..N |
| 표본 점수                     | score            | human_label       | 1 : 0..N |
| 조건 수준 라벨일 때 참조      | rule_result      | human_label       | 1 : 0..N |
| 라벨 검수자                   | account          | human_label       | 1 : 0..N |
| 실행별 후보의 반복 풀이       | run_candidate    | trial             | 1 : 0..N |
| 선정 문항의 반복 풀이         | experiment_task  | trial             | 1 : 0..N |

### 2.3 ERD

#### 계정과 실험

계정의 워크스페이스와 에이전트 버전을 등록하고 후보와 실행을 실험에 연결한다.

![계정과 실험 ERD](DB_설계_ERD_1_계정과_실험.png)

PK는 기본키, FK는 외래키, UQ는 유일 제약이다. 화살표는 부모에서 자식 방향이고 점선은 선택 관계다. 그림 간 FK의 전체 목록은 2.2에 명시했다.

#### 평가팩과 문항

평가팩 버전에 데이터와 문항 유형을 연결한다. 문항마다 정답 조건과 골든 궤적을 등록한다.

![평가팩과 문항 ERD](DB_설계_ERD_2_평가팩과_문항.png)

#### 실행과 채점

실행 후보와 고정 문항으로 풀이를 생성하고, 도구 호출·조건별 판정·판정기 투표를 연결한다.

![실행과 채점 ERD](DB_설계_ERD_3_실행과_채점.png)

#### 통계와 검증 및 리포트

분석은 채점 버전과 배치를 참조한다. 검증 실험과 사람 라벨은 도메인별 검증 근거를 남긴다.

![통계와 검증 ERD](DB_설계_ERD_4_통계와_검증.png)

## 3. 물리 데이터 모델

### 3.1 테이블 정의서

UUID 기본키는 애플리케이션에서 생성한다. 시각은 UTC로 저장한다. JSONB 설정의 필수 키는 입력 단계에서 검증한다.

### 계정·조직

#### account | 계정

| 컬럼명 | 타입 | PK  | FK  | Not Null | 제약 조건 설명          |
|--------|------|-----|-----|----------|-------------------------|
| id     | uuid | Y   |     | Y        | 행 고유 ID              |
| email  | text |     |     | Y        | 로그인 이메일 및 UNIQUE |

#### workspace | 개인 또는 팀 워크스페이스

| 컬럼명 | 타입 | PK  | FK  | Not Null | 제약 조건 설명     |
|--------|------|-----|-----|----------|--------------------|
| id     | uuid | Y   |     | Y        | 행 고유 ID         |
| kind   | text |     |     | Y        | PERSONAL 또는 TEAM |
| name   | text |     |     | Y        | 워크스페이스명     |

#### membership | 워크스페이스 참여

| 컬럼명       | 타입 | PK  | FK  | Not Null | 제약 조건 설명                   |
|--------------|------|-----|-----|----------|----------------------------------|
| workspace_id | uuid | Y   | Y   | Y        | 소속 워크스페이스 (workspace.id) |
| account_id   | uuid | Y   | Y   | Y        | 참여 계정 (account.id)           |
| role         | text |     |     | Y        | 워크스페이스 권한                |

#### agent | 평가 대상 에이전트

| 컬럼명       | 타입 | PK  | FK  | Not Null | 제약 조건 설명                   |
|--------------|------|-----|-----|----------|----------------------------------|
| id           | uuid | Y   |     | Y        | 행 고유 ID                       |
| workspace_id | uuid |     | Y   | Y        | 소유 워크스페이스 (workspace.id) |
| name         | text |     |     | Y        | 에이전트명                       |

### 구성·실험

#### agent_version | 에이전트 고정 구성

| 컬럼명          | 타입 | PK  | FK  | Not Null | 제약 조건 설명           |
|-----------------|------|-----|-----|----------|--------------------------|
| id              | uuid | Y   |     | Y        | 행 고유 ID               |
| agent_id        | uuid |     | Y   | Y        | 대상 에이전트 (agent.id) |
| version         | text |     |     | Y        | 에이전트 내 버전         |
| connection_mode | text |     |     | Y        | UPLOAD / RUNNER / API    |
| config_ref      | text |     |     | Y        | 구성 저장소 참조         |
| config_hash     | text |     |     | Y        | 구성 무결성 해시         |

#### slot | 교체할 기능 슬롯

| 컬럼명           | 타입 | PK  | FK  | Not Null | 제약 조건 설명                      |
|------------------|------|-----|-----|----------|-------------------------------------|
| id               | uuid | Y   |     | Y        | 행 고유 ID                          |
| agent_version_id | uuid |     | Y   | Y        | 슬롯이 속한 구성 (agent_version.id) |
| slot_key         | text |     |     | Y        | 버전 내 슬롯 키                     |
| capability       | text |     |     | Y        | 슬롯 기능                           |

#### experiment | 실험 및 사전 등록

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| agent_version_id | uuid |  | Y | Y | 기준 구성 버전 (agent_version.id) |
| pack_version_id | uuid |  | Y | Y | 사용한 평가팩 (pack_version.id) |
| slot_id | uuid |  | Y |  | 교체 슬롯. 슬롯 비교에서 필수 (slot.id) |
| created_by | uuid |  | Y | Y | 실험 생성 계정 (account.id) |
| mode | text |  |  | Y | 진단 / 슬롯 비교 / API 비교 |
| prereg_json | jsonb |  |  | Y | 지표·마진·유의수준·예산·예상 방향 |
| locked_at | timestamptz |  |  |  | 사전 등록 잠금 시각 |

#### candidate | 기준 및 교체 후보

| 컬럼명               | 타입 | PK  | FK  | Not Null | 제약 조건 설명                  |
|----------------------|------|-----|-----|----------|---------------------------------|
| id                   | uuid | Y   |     | Y        | 행 고유 ID                      |
| experiment_id        | uuid |     | Y   | Y        | 소속 실험 (experiment.id)       |
| role                 | text |     |     | Y        | BASELINE 또는 VARIANT           |
| override_ref         | text |     |     |          | 후보별 슬롯 변경 또는 연결 참조 |
| resolved_config_hash | text |     |     | Y        | 최종 후보 구성 해시             |

### 실행·평가팩

#### run | 실험 실행 이력

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| experiment_id | uuid |  | Y | Y | 실행 실험 (experiment.id) |
| parent_run_id | uuid |  | Y |  | 선행 실행 (run.id) |
| status | text |  |  | Y | 실행 상태 |
| purpose | text |  |  | Y | 본 비교·재실행·검증 등 |
| execution_manifest | jsonb |  |  | Y | 버전·시드·온도·가격표·실행 환경 |
| capability_profile | jsonb |  |  | Y | 통제·관측·출처·정답 환경 |
| approved_at | timestamptz |  |  |  | 실행 승인 시각 |

#### pack_version | 도메인별 평가팩 버전

| 컬럼명        | 타입        | PK  | FK  | Not Null | 제약 조건 설명                   |
|---------------|-------------|-----|-----|----------|----------------------------------|
| id            | uuid        | Y   |     | Y        | 행 고유 ID                       |
| domain        | text        |     |     | Y        | IT 운영 / 데이터 분석 / 고객지원 |
| version       | text        |     |     | Y        | 도메인 내 버전                   |
| status        | text        |     |     | Y        | 작성·발행 상태                   |
| fidelity_json | jsonb       |     |     | Y        | 연습 환경 충실도 검증            |
| published_at  | timestamptz |     |     |          | 발행 시각                        |

#### dataset_snapshot | 고정 데이터 버전

| 컬럼명          | 타입 | PK  | FK  | Not Null | 제약 조건 설명                   |
|-----------------|------|-----|-----|----------|----------------------------------|
| id              | uuid | Y   |     | Y        | 행 고유 ID                       |
| pack_version_id | uuid |     | Y   | Y        | 스냅샷 소속 팩 (pack_version.id) |
| source_kind     | text |     |     | Y        | 데이터 원천 유형                 |
| object_ref      | text |     |     | Y        | 고정 데이터 및 매니페스트 URI    |
| schema_hash     | text |     |     | Y        | 스키마 해시                      |
| data_hash       | text |     |     | Y        | 데이터 해시                      |

#### task_template | 문항 유형 및 통계 묶음

| 컬럼명          | 타입  | PK  | FK  | Not Null | 제약 조건 설명                 |
|-----------------|-------|-----|-----|----------|--------------------------------|
| id              | uuid  | Y   |     | Y        | 행 고유 ID                     |
| pack_version_id | uuid  |     | Y   | Y        | 유형 소속 팩 (pack_version.id) |
| template_key    | text  |     |     | Y        | 팩 내 유형 키                  |
| difficulty      | text  |     |     |          | 난이도                         |
| prompt_pattern  | text  |     |     | Y        | 문항 생성 틀                   |
| tags            | jsonb |     |     | Y        | 분류 태그                      |

### 문항·정답

#### task | 실제 실행 문항

| 컬럼명                | 타입  | PK  | FK  | Not Null | 제약 조건 설명               |
|-----------------------|-------|-----|-----|----------|------------------------------|
| id                    | uuid  | Y   |     | Y        | 행 고유 ID                   |
| task_template_id      | uuid  |     | Y   | Y        | 생성 유형 (task_template.id) |
| task_key              | text  |     |     | Y        | 유형 내 문항 키              |
| prompt                | text  |     |     | Y        | 실행 요청 본문               |
| params_json           | jsonb |     |     | Y        | 생성에 사용한 값             |
| split                 | text  |     |     | Y        | 일반·신규 검증 등            |
| required_capabilities | jsonb |     |     | Y        | 필요 도구 기능               |

#### answer_rule | 문항별 정답 조건

| 컬럼명        | 타입  | PK  | FK  | Not Null | 제약 조건 설명              |
|---------------|-------|-----|-----|----------|-----------------------------|
| id            | uuid  | Y   |     | Y        | 행 고유 ID                  |
| task_id       | uuid  |     | Y   | Y        | 채점 대상 문항 (task.id)    |
| rule_key      | text  |     |     | Y        | 문항 내 규칙 키             |
| kind          | text  |     |     | Y        | 값·근거·순서·금지·종료 조건 |
| comparator    | text  |     |     | Y        | 일치 또는 허용 오차 방식    |
| expected_json | jsonb |     |     | Y        | 기대값 및 허용 범위         |
| evidence_spec | jsonb |     |     | Y        | 실행 기록 근거 조건         |

#### golden_trace | 기대 판정이 붙은 검증 궤적

| 컬럼명                | 타입  | PK  | FK  | Not Null | 제약 조건 설명                |
|-----------------------|-------|-----|-----|----------|-------------------------------|
| id                    | uuid  | Y   |     | Y        | 행 고유 ID                    |
| task_id               | uuid  |     | Y   | Y        | 검증 문항 (task.id)           |
| scenario              | text  |     |     | Y        | 정상·대체 성공·근접 실패·금지 |
| trace_ref             | text  |     |     | Y        | 궤적 원본 URI                 |
| trace_hash            | text  |     |     | Y        | 원본 해시                     |
| expected_verdict_json | jsonb |     |     | Y        | 기대 판정                     |

#### tool_fixture | 연습 도구 계약과 대체 응답

| 컬럼명          | 타입 | PK  | FK  | Not Null | 제약 조건 설명                      |
|-----------------|------|-----|-----|----------|-------------------------------------|
| id              | uuid | Y   |     | Y        | 행 고유 ID                          |
| pack_version_id | uuid |     | Y   | Y        | 도구 계약 소속 팩 (pack_version.id) |
| task_id         | uuid |     | Y   |          | 문항별 고정 응답의 대상 (task.id)   |
| tool_key        | text |     |     | Y        | 도구 식별 키                        |
| kind            | text |     |     | Y        | 가짜 쓰기·고정 응답 등              |
| contract_ref    | text |     |     | Y        | 스키마 및 도구 계약 URI             |
| payload_ref     | text |     |     |          | 고정 응답 또는 기록 양식 URI        |

### 실행 준비

#### experiment_task | 실험의 문항 배치

| 컬럼명          | 타입    | PK  | FK  | Not Null | 제약 조건 설명            |
|-----------------|---------|-----|-----|----------|---------------------------|
| experiment_id   | uuid    | Y   | Y   | Y        | 등록 실험 (experiment.id) |
| task_id         | uuid    | Y   | Y   | Y        | 선택 문항 (task.id)       |
| batch_no        | integer |     |     | Y        | 순차 분석 배치 번호       |
| planned_repeats | integer |     |     | Y        | 계획 반복 횟수            |

#### run_candidate | 실행에 포함된 후보와 관측 범위

| 컬럼명       | 타입  | PK  | FK  | Not Null | 제약 조건 설명             |
|--------------|-------|-----|-----|----------|----------------------------|
| run_id       | uuid  | Y   | Y   | Y        | 부모 실행 (run.id)         |
| candidate_id | uuid  | Y   | Y   | Y        | 실행 후보 (candidate.id)   |
| profile_json | jsonb |     |     | Y        | 후보별 관측 범위           |
| trace_source | text  |     |     | Y        | 플랫폼 직접 또는 고객 제공 |

#### run_job | 평가 워커 작업 큐

| 컬럼명          | 타입        | PK  | FK  | Not Null | 제약 조건 설명              |
|-----------------|-------------|-----|-----|----------|-----------------------------|
| id              | uuid        | Y   |     | Y        | 행 고유 ID                  |
| run_id          | uuid        |     | Y   | Y        | 처리할 실행 (run.id)        |
| status          | text        |     |     | Y        | 큐 작업 상태                |
| lease_until     | timestamptz |     |     |          | 작업 점유 만료              |
| attempts        | integer     |     |     | Y        | 시도 횟수                   |
| idempotency_key | text        |     |     | Y        | 작업 중복 방지 키 및 UNIQUE |

#### trial | 후보의 문항 반복 풀이

| 컬럼명          | 타입    | PK  | FK  | Not Null | 제약 조건 설명           |
|-----------------|---------|-----|-----|----------|--------------------------|
| id              | uuid    | Y   |     | Y        | 행 고유 ID               |
| run_id          | uuid    |     | Y   | Y        | 복합 FK로 후보 실행 참조 |
| candidate_id    | uuid    |     | Y   | Y        | 복합 FK로 후보 실행 참조 |
| experiment_id   | uuid    |     | Y   | Y        | 복합 FK로 실험 문항 참조 |
| task_id         | uuid    |     | Y   | Y        | 복합 FK로 실험 문항 참조 |
| repeat_no       | integer |     |     | Y        | 문항 반복 번호           |
| seed            | bigint  |     |     |          | 실행 시드                |
| status          | text    |     |     | Y        | 실행·완주·오류·범위 밖   |
| trace_id        | text    |     |     |          | 추적 ID                  |
| trace_signature | text    |     |     |          | 러너 기록 서명           |

### 기록·채점

#### trace_span | 모델 및 도구 이벤트

| 컬럼명         | 타입        | PK  | FK  | Not Null | 제약 조건 설명              |
|----------------|-------------|-----|-----|----------|-----------------------------|
| id             | uuid        | Y   |     | Y        | 행 고유 ID                  |
| trial_id       | uuid        |     | Y   | Y        | 소속 풀이 (trial.id)        |
| parent_span_id | uuid        |     | Y   |          | 부모 이벤트 (trace_span.id) |
| seq            | integer     |     |     | Y        | 풀이 내 이벤트 순번         |
| kind           | text        |     |     | Y        | 모델·툴·승인·가짜 쓰기·오류 |
| started_at     | timestamptz |     |     | Y        | 이벤트 시작                 |
| ended_at       | timestamptz |     |     |          | 이벤트 종료                 |
| tokens_json    | jsonb       |     |     |          | 설명/작업 토큰 등           |
| cost           | numeric     |     |     |          | 이벤트 비용                 |
| currency       | char(3)     |     |     |          | ISO 통화                    |
| tool_key       | text        |     |     |          | 호출한 도구                 |
| input_ref      | text        |     |     |          | 인자 원본 참조              |
| output_ref     | text        |     |     |          | 응답·답변 원본 참조         |

#### scoring_revision | 규칙 및 판정기 버전

| 컬럼명           | 타입 | PK  | FK  | Not Null | 제약 조건 설명                 |
|------------------|------|-----|-----|----------|--------------------------------|
| id               | uuid | Y   |     | Y        | 행 고유 ID                     |
| pack_version_id  | uuid |     | Y   | Y        | 정답 조건 팩 (pack_version.id) |
| rule_hash        | text |     |     | Y        | 규칙 무결성 해시               |
| judge_config_ref | text |     |     |          | 판정 모델·설정 참조            |

#### score | 풀이의 채점 결과

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| trial_id | uuid |  | Y | Y | 채점한 풀이 (trial.id) |
| scoring_revision_id | uuid |  | Y | Y | 적용한 채점기 (scoring_revision.id) |
| scoring_batch_key | text |  |  | Y | 동일 기록 재채점 구분 |
| verdict | text |  |  | Y | 성공·실패·판정 불가 |
| outcome_code | text |  |  |  | 정답·틀린 단정·되묻기/포기 |
| first_failure | text |  |  |  | 첫 실패 단계 |
| tags | jsonb |  |  | Y | 실패 태그 |

### 채점 상세·분석

#### rule_result | 조건별 판정과 근거

| 컬럼명         | 타입  | PK  | FK  | Not Null | 제약 조건 설명                  |
|----------------|-------|-----|-----|----------|---------------------------------|
| id             | uuid  | Y   |     | Y        | 행 고유 ID                      |
| score_id       | uuid  |     | Y   | Y        | 부모 점수 (score.id)            |
| answer_rule_id | uuid  |     | Y   | Y        | 적용 정답 조건 (answer_rule.id) |
| method         | text  |     |     | Y        | 규칙 또는 LLM                   |
| status         | text  |     |     | Y        | 통과·실패·판정 불가             |
| evidence_json  | jsonb |     |     | Y        | 근거 이벤트 ID 및 인용          |

#### judge_vote | LLM 판정기 투표

| 컬럼명         | 타입    | PK  | FK  | Not Null | 제약 조건 설명               |
|----------------|---------|-----|-----|----------|------------------------------|
| id             | uuid    | Y   |     | Y        | 행 고유 ID                   |
| rule_result_id | uuid    |     | Y   | Y        | 판정할 조건 (rule_result.id) |
| vote_no        | integer |     |     | Y        | 판정 순번                    |
| model_version  | text    |     |     | Y        | 판정 모델 버전               |
| verdict        | text    |     |     | Y        | 개별 판정                    |
| rationale_ref  | text    |     |     |          | 근거 인용 참조               |

#### analysis | 통계 분석 및 순차 확인

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| run_id | uuid |  | Y | Y | 분석 대상 실행 (run.id) |
| scoring_revision_id | uuid |  | Y | Y | 사용 채점 버전 (scoring_revision.id) |
| scoring_batch_key | text |  |  | Y | 채점 배치 |
| look_no | integer |  |  | Y | 순차 분석 차수 |
| method_ref | text |  |  | Y | 방법·표본 매니페스트 참조 |
| sample_hash | text |  |  | Y | 표본 목록 해시 |

### 비교·리포트

#### comparison | 기준 대비 후보 판정

| 컬럼명                | 타입    | PK  | FK  | Not Null | 제약 조건 설명             |
|-----------------------|---------|-----|-----|----------|----------------------------|
| id                    | uuid    | Y   |     | Y        | 행 고유 ID                 |
| analysis_id           | uuid    |     | Y   | Y        | 분석 결과 (analysis.id)    |
| baseline_candidate_id | uuid    |     | Y   | Y        | 기준 후보 (candidate.id)   |
| target_candidate_id   | uuid    |     | Y   | Y        | 비교 후보 (candidate.id)   |
| delta                 | numeric |     |     |          | 후보와 기준의 차이         |
| ci_low                | numeric |     |     |          | 신뢰구간 하한              |
| ci_high               | numeric |     |     |          | 신뢰구간 상한              |
| adjusted_p            | numeric |     |     |          | 보정 p값                   |
| decision              | text    |     |     |          | 채택·조건부 채택·보류·기각 |
| reason                | text    |     |     |          | 판정 근거                  |

#### metric_result | 분석별 정량 지표

| 컬럼명       | 타입    | PK  | FK  | Not Null | 제약 조건 설명                       |
|--------------|---------|-----|-----|----------|--------------------------------------|
| id           | uuid    | Y   |     | Y        | 행 고유 ID                           |
| analysis_id  | uuid    |     | Y   | Y        | 분석 결과 (analysis.id)              |
| candidate_id | uuid    |     | Y   |          | 후보별 지표일 때 참조 (candidate.id) |
| metric_key   | text    |     |     | Y        | 지표 종류                            |
| scope_key    | text    |     |     | Y        | 문항 범위·도구 등 집계 범위          |
| value        | numeric |     |     |          | 산출값                               |
| unit         | text    |     |     |          | 단위                                 |
| n            | integer |     |     |          | 분모 또는 표본 수                    |
| status       | text    |     |     | Y        | 산출·측정 불가 상태                  |

#### report | 상세 리포트 및 한 장 요약서

| 컬럼명           | 타입  | PK  | FK  | Not Null | 제약 조건 설명            |
|------------------|-------|-----|-----|----------|---------------------------|
| id               | uuid  | Y   |     | Y        | 행 고유 ID                |
| analysis_id      | uuid  |     | Y   | Y        | 근거 분석 (analysis.id)   |
| kind             | text  |     |     | Y        | 상세 또는 한 장 요약      |
| version          | text  |     |     | Y        | 리포트 버전               |
| object_ref       | text  |     |     | Y        | 산출물 저장소 URI         |
| assumptions_json | jsonb |     |     | Y        | 버전·표본·월 호출 수 가정 |

### 검증·라벨

#### validation_run | 평가 방법 검증 실행

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| pack_version_id | uuid |  | Y | Y | 검증 환경 팩 (pack_version.id) |
| scoring_revision_id | uuid |  | Y | Y | 검증 채점 버전 (scoring_revision.id) |
| experiment_code | text |  |  | Y | E1~E6 |
| input_manifest | jsonb |  |  | Y | 참조 풀이·변형·재표집 설정 |
| status | text |  |  | Y | 검증 상태 |
| executed_at | timestamptz |  |  | Y | 검증 실행 시각 |

#### validation_metric | 검증 지표와 통과 상태

| 컬럼명            | 타입    | PK  | FK  | Not Null | 제약 조건 설명                |
|-------------------|---------|-----|-----|----------|-------------------------------|
| id                | uuid    | Y   |     | Y        | 행 고유 ID                    |
| validation_run_id | uuid    |     | Y   | Y        | 검증 실행 (validation_run.id) |
| metric_key        | text    |     |     | Y        | 검증 지표                     |
| stratum_key       | text    |     |     | Y        | 후보·라벨 등 표본 구간        |
| value             | numeric |     |     |          | 관측값                        |
| ci_low            | numeric |     |     |          | 신뢰구간 하한                 |
| ci_high           | numeric |     |     |          | 신뢰구간 상한                 |
| n                 | integer |     |     | Y        | 검증 표본 수                  |
| threshold         | jsonb   |     |     | Y        | 지표별 통과 기준              |
| result            | text    |     |     | Y        | 통과·실패·검증 전             |

#### human_label | 채점기 검증용 사람 라벨

| 컬럼명 | 타입 | PK | FK | Not Null | 제약 조건 설명 |
|----|----|----|----|----|----|
| id | uuid | Y |  | Y | 행 고유 ID |
| validation_run_id | uuid |  | Y | Y | 검증 실행 (validation_run.id) |
| score_id | uuid |  | Y | Y | 표본 점수 (score.id) |
| rule_result_id | uuid |  | Y |  | 조건 수준 라벨일 때 참조 (rule_result.id) |
| reviewer_id | uuid |  | Y | Y | 라벨 검수자 (account.id) |
| round_no | integer |  |  | Y | 독립 라벨링 또는 재검토 회차 |
| label | text |  |  | Y | 블라인드 라벨 |
| evidence_ref | text |  |  |  | 사람의 판정 근거 |

### 3.2 제약 조건 및 무결성 관리

| 적용 레벨 | 제약 유형 | 대상 | 설명 및 관리 방안 |
|----|----|----|----|
| DB | PK / FK | 전체 참조 관계 | 필수 관계는 NOT NULL. 발행 팩과 실행·채점 이력은 삭제 제한을 기본으로 한다. |
| DB | UNIQUE | account / agent_version / slot | 이메일, 에이전트+버전, 구성 버전+슬롯 키의 중복을 제한한다. |
| DB | UNIQUE | pack_version / task_template / task / answer_rule | 도메인+버전, 팩+유형 키, 유형+문항 키, 문항+조건 키를 각각 유일하게 둔다. |
| DB | UNIQUE | trial / trace_span / score / rule_result / judge_vote | 실행+후보+문항+반복, 풀이+순번, 풀이+채점 버전+배치, 점수+조건, 조건 결과+투표 순번을 각각 유일하게 둔다. |
| DB | 복합 FK | trial | (run_id, candidate_id)는 run_candidate 참조. (experiment_id, task_id)는 experiment_task 참조. |
| DB | CHECK / INDEX | 반복 번호·횟수 / 조회 키 | 반복 번호·횟수는 양수. FK와 실행별 풀이 조회에 필요한 인덱스를 둔다. |
| 앱 / DB | 유효성 검사 | experiment / candidate / run_candidate / trial | 실험·슬롯·후보·실행·문항의 소속을 일치시킨다. 기준 후보 1개, 진단 1후보, 슬롯 비교 2~3후보 및 단일 슬롯 조건을 승인 전에 검사한다. |
| 앱 | 버전 고정 | 평가팩 / 사전 등록 / 채점 | 발행 이후 팩·정답 조건 고정. 실행 이후 변경된 기준은 탐색적 결과로 표시. 재채점은 별도 배치에 추가한다. |
| 앱 | 권한 / 상태 | 관측·승인·API 결과 | 관측 불가, 판정 불가, 도구 범위 밖을 구분한다. API는 진단·지표 비교만 제공한다. |
| 앱 / DB | 트랜잭션 | 실험 등록 / 실행 큐 | 등록·후보·배치 변경을 원자적으로 처리하고, 작업 및 풀이 유일 키로 재시도 중복을 방지한다. |
| 앱 | 원본 저장소 | 원본 로그·매니페스트·리포트 | DB의 URI·해시와 저장소 파일을 대조하고, 워크스페이스 범위로 접근을 제한한다. 러너 반출 범위와 보관 기간은 팀에서 확정한다. |

## 4. 변경 이력 및 적용 전략

| 변경일 | 변경자 | 변경내용 | 영향 받는 항목 | 비고 |
|----|----|----|----|----|
| 2026.11.19 | 확인 필요 | 기획서 1.2 기반 ERD를 제출 서식의 논리·물리 모델로 구체화 | 테이블 정의 및 제약 | 설계안 |

적용 순서 | 계정과 평가팩을 구성한 뒤 실험·실행·채점·통계 순으로 마이그레이션한다. 한 문항을 두 후보에서 반복 실행해 FK, 중복 방지, 재채점 이력과 리포트의 근거 추적을 검증한다.
