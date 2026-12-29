# DB 관계도 (ERD)

2026-12-29 dev 84719d36의 0029_cli_agents.sql은 연결 유형 cli 및 기록 출처 gateway를 추가하고 CLI 전용 NULL 제약을 변경한다. 신규 표·컬럼·외래키는 없으므로 48개 표·77개 FK와 관계도는 동일하다. 운영 DB 적용 여부는 별도 확인이 필요하다.

`backend/db/migrations/` 0001부터 0027까지의 마이그레이션을 빈 PostgreSQL 에 적용해 생성한 기존 카탈로그 ERD(47개 테이블, 외래키 76개)에 최신 dev 93c9998f의 0028 마이그레이션을 대조하여 추가했다. 0028은 신규 테이블 1개와 FK 1개를 추가하므로 이 문서의 범위는 48개 테이블, 외래키 77개이다. 운영 DB 또는 임시 DB에 0028을 새로 적용하지 않았으며, 0028의 UNIQUE(user_id, conversation_id) 및 제목 CHECK 제약은 마이그레이션 원문을 참조한다. 그림에는 PK 와 FK 만 있다. 나머지 칸은 마이그레이션과 [NAMES.md](../../backend/db/NAMES.md)를 본다.

영역마다 그림을 나눴다. 다른 영역의 표를 가리키는 외래키는 그 표의 이름만 상자로 나온다. 오케스트레이터 체크포인트(`orchestrator` 스키마)는 LangGraph 가 만드는 표라 넣지 않았다.

## 계정·결제

```mermaid
erDiagram
  sa_users {
    bigint user_id PK
  }
  sa_user_identities {
    bigint user_identity_id PK
    bigint user_id FK
  }
  sa_user_sessions {
    bigint user_session_id PK
    bigint user_id FK
  }
  sa_user_consents {
    bigint user_consent_id PK
    bigint user_id FK
  }
  sa_free_used_identities {
    bigint free_used_identity_id PK
  }
  sa_payments {
    bigint payment_id PK
    bigint user_id FK
  }
  sa_chat_messages {
    bigint chat_message_id PK
    bigint user_id FK
  }
  sa_chat_audit_requests {
    bigint chat_audit_request_id PK
    bigint user_id FK
  }
  sa_chat_conversation_metadata {
    bigint chat_conversation_metadata_id PK
    bigint user_id FK
    uuid conversation_id
    text title
    timestamptz deleted_at
  }
  sa_users ||--o{ sa_chat_conversation_metadata : user_id
  sa_users ||--o{ sa_chat_audit_requests : user_id
  sa_users ||--o{ sa_chat_messages : user_id
  sa_users ||--o{ sa_payments : user_id
  sa_users ||--o{ sa_user_consents : user_id
  sa_users ||--o{ sa_user_identities : user_id
  sa_users ||--o{ sa_user_sessions : user_id
```

| 표 | 내용 |
|---|---|
| `sa_users` | 사용자 -: 플랫폼을 쓰는 사람. 에이전트 주인, 실험 만든 사람, 라벨러, 점검한 사람이 모두 여기 있음 |
| `sa_user_identities` | 간편로그인 계정 연결. 제공자의 접근 토큰은 저장 안 함 |
| `sa_user_sessions` | 로그인 세션. 쿠키 값 원문은 저장 안 하고 해시만 |
| `sa_user_consents` | [추가만] 개인정보 수집 동의·철회 기록 |
| `sa_free_used_identities` | 탈퇴한 사람이 이미 쓴 무료 비교. 1년 뒤 지움. 사용자 번호와 이어지지 않음 |
| `sa_payments` | 구독 결제 주문. 지금은 토스페이먼츠 테스트 키로만 (실제 돈 안 나감) |
| `sa_chat_messages` | chatbot 대화 [추가만][확장]: chatbot 과 주고받은 말과 함수 호출. 실행 요청은 확인을 받은 기록이 남음 |
| `sa_chat_audit_requests` | 대화 감사 요청 |
| `sa_chat_conversation_metadata` | 사용자별 대화 제목 및 삭제 표시(0028). 원본 메시지·감사 기록·체크포인트는 유지한다. |

## 등록·후보

```mermaid
erDiagram
  sa_domains {
    text domain_code PK
  }
  sa_agents {
    bigint agent_id PK
    text domain_code FK
    bigint owner_id FK
  }
  sa_agent_versions {
    bigint agent_version_id PK
    bigint agent_id FK
  }
  sa_agent_version_shares {
    bigint agent_version_share_id PK
    bigint agent_version_id FK
  }
  sa_slots {
    bigint slot_id PK
    bigint agent_version_id FK
  }
  sa_candidates {
    bigint candidate_id PK
    bigint slot_id FK
    bigint confirmed_by FK
  }
  sa_candidate_create_keys {
    bigint candidate_create_key_id PK
    bigint candidate_id FK
    bigint user_id FK
  }
  sa_agent_versions ||--o{ sa_agent_version_shares : agent_version_id
  sa_agents ||--o{ sa_agent_versions : agent_id
  sa_domains |o--o{ sa_agents : domain_code
  sa_users ||--o{ sa_agents : owner_id
  sa_candidates ||--o| sa_candidate_create_keys : candidate_id
  sa_users ||--o{ sa_candidate_create_keys : user_id
  sa_slots ||--o{ sa_candidates : slot_id
  sa_users |o--o{ sa_candidates : confirmed_by
  sa_agent_versions ||--o{ sa_slots : agent_version_id
```

| 표 | 내용 |
|---|---|
| `sa_domains` | 도메인 [확장]: 평가 분야(IT 운영, 데이터 분석, 고객지원). 결과는 도메인끼리 섞지 않음 |
| `sa_agents` | 에이전트 -: 사용자가 등록한 업무용 에이전트 하나 |
| `sa_agent_versions` | 에이전트 버전 (구성 명세) [불변]: 에이전트의 한 시점 구성: 모델, 지시문, 도구 목록, 연결 방식. 구성이 바뀌면 새 버전 |
| `sa_agent_version_shares` | 다른 사용자의 비교 후보로 공개하는 동의. 주인만 만들 수 있음(API 가 확인). 취소하면 새 실험에는 못 쓰고 끝난 실험 결과는 남음 |
| `sa_slots` | 자리 -: 구성에서 바꿔 끼울 수 있는 기능 단위(예: GitHub 조회). 한 실험은 자리 하나만 바꿈 |
| `sa_candidates` | 후보 [불변][확장]: 그 자리에 넣을 구현 하나(예: MCP 전체 26개 / 필요한 8개 / 직접 도구). 자리마다 지금 구성(기준)이 하나 |
| `sa_candidate_create_keys` | 후보 등록 중복 방지 키 [추가만]: 같은 사용자·같은 키로 다시 보낸 등록 요청이 처음 만든 후보를 돌려받게 함 |

## 평가팩

```mermaid
erDiagram
  sa_pack_versions {
    bigint pack_version_id PK
    text domain_code FK
  }
  sa_templates {
    bigint template_id PK
    bigint pack_version_id FK
  }
  sa_tasks {
    bigint task_id PK
    bigint template_id FK
  }
  sa_answer_conditions {
    bigint answer_condition_id PK
    bigint task_id FK
  }
  sa_data_snapshots {
    bigint data_snapshot_id PK
    bigint pack_version_id FK
  }
  sa_golden_trajectories {
    bigint golden_trajectory_id PK
    bigint template_id FK
  }
  sa_env_checks {
    bigint env_check_id PK
    bigint pack_version_id FK
    bigint checked_by FK
  }
  sa_task_exposures {
    bigint task_exposure_id PK
    bigint task_id FK
    bigint seen_by FK
  }
  sa_validation_runs {
    bigint validation_run_id PK
    bigint pack_version_id FK
    text domain_code FK
    bigint experiment_id FK
  }
  sa_tasks ||--o{ sa_answer_conditions : task_id
  sa_pack_versions ||--o{ sa_data_snapshots : pack_version_id
  sa_pack_versions ||--o{ sa_env_checks : pack_version_id
  sa_users |o--o{ sa_env_checks : checked_by
  sa_templates ||--o{ sa_golden_trajectories : template_id
  sa_domains ||--o{ sa_pack_versions : domain_code
  sa_tasks ||--o{ sa_task_exposures : task_id
  sa_users ||--o{ sa_task_exposures : seen_by
  sa_templates ||--o{ sa_tasks : template_id
  sa_pack_versions ||--o{ sa_templates : pack_version_id
  sa_pack_versions |o--o{ sa_validation_runs : pack_version_id
  sa_domains ||--o{ sa_validation_runs : domain_code
  sa_experiments |o--o{ sa_validation_runs : experiment_id
```

| 표 | 내용 |
|---|---|
| `sa_pack_versions` | 평가팩 버전 [잠금]: 도메인별 시험지 묶음의 한 버전. 잠그면 그 안의 문항·정답·데이터를 못 바꿈 |
| `sa_templates` | 문항 유형 [잠금]: 문항을 찍어 내는 틀. 통계의 묶음 단위(같은 유형 문항은 결과가 비슷해서) |
| `sa_tasks` | 문항 [잠금]: 정답 조건이 붙은 업무 요청 1건. 문항 유형에 값을 넣어 만듦 |
| `sa_answer_conditions` | 정답 조건 [잠금]: 문항이 성공인지 코드로 검사하는 조건 하나(필요 정보, 연결 근거, 순서, 금지 행동, 종료 상태) |
| `sa_data_snapshots` | 연습 데이터 버전 [잠금][확장]: 에이전트가 시험 중에 읽는 데이터의 동결본. 어디에 있는지(DB 스키마, 저장소 등)와 내용 해시 |
| `sa_golden_trajectories` | 골든 궤적 [잠금]: 정답 판정이 미리 정해진 실행 기록 예시. 채점기를 바꿀 때마다 예상대로 판정되는지 시험 |
| `sa_env_checks` | 평가팩 점검 기록 [추가만]: 연습 환경 검증 3가지, 대체 도구, 버전 변경, 골든 궤적 테스트 결과를 한 곳에 기록 |
| `sa_task_exposures` | 문항 열람 기록 [추가만]: 개선하려고 실패 내용을 들여다본 문항. 이 문항은 효과 판정의 "새 문항"에서 빠짐 |
| `sa_validation_runs` | 검증 실험·감시 -: 평가 방법 검증 E1–E6 과 매일 카나리아 감시 한 번 |

## 실험·실행

```mermaid
erDiagram
  sa_experiments {
    bigint experiment_id PK
    bigint slot_id FK
    bigint agent_version_id FK
    bigint created_by FK
    bigint derived_from FK
    bigint pack_version_id FK
  }
  sa_experiment_candidates {
    bigint experiment_candidate_id PK
    bigint candidate_id FK
    bigint experiment_id FK
  }
  sa_trials {
    bigint trial_id PK
    bigint experiment_id FK
    bigint experiment_candidate_id FK
    bigint task_id FK
  }
  sa_spans {
    bigint span_id PK
    bigint trial_id FK
  }
  sa_write_intents {
    bigint write_intent_id PK
    bigint trial_id FK
    bigint span_id FK
  }
  sa_jobs {
    bigint job_id PK
  }
  sa_runner_assignments {
    bigint runner_assignment_id PK
    bigint job_id FK
    bigint trial_id FK
    bigint agent_id FK
    bigint price_setting_id FK
  }
  sa_runner_receipts {
    bigint runner_receipt_id PK
    bigint runner_assignment_id FK
  }
  sa_cost_ledger {
    bigint cost_ledger_id PK
    bigint experiment_id FK
    bigint price_setting_id FK
  }
  sa_budget_topups {
    bigint budget_topup_id PK
    bigint created_by FK
    bigint experiment_id FK
  }
  sa_create_keys {
    bigint create_key_id PK
    bigint user_id FK
    bigint experiment_id FK
  }
  sa_settings {
    bigint setting_id PK
  }
  sa_users ||--o{ sa_budget_topups : created_by
  sa_experiments ||--o{ sa_budget_topups : experiment_id
  sa_experiments |o--o{ sa_cost_ledger : experiment_id
  sa_settings |o--o{ sa_cost_ledger : price_setting_id
  sa_users ||--o{ sa_create_keys : user_id
  sa_experiments ||--o| sa_create_keys : experiment_id
  sa_candidates ||--o{ sa_experiment_candidates : candidate_id
  sa_experiments ||--o{ sa_experiment_candidates : experiment_id
  sa_slots |o--o{ sa_experiments : slot_id
  sa_agent_versions ||--o{ sa_experiments : agent_version_id
  sa_users ||--o{ sa_experiments : created_by
  sa_experiments |o--o{ sa_experiments : derived_from
  sa_pack_versions ||--o{ sa_experiments : pack_version_id
  sa_jobs ||--o{ sa_runner_assignments : job_id
  sa_trials ||--o{ sa_runner_assignments : trial_id
  sa_agents ||--o{ sa_runner_assignments : agent_id
  sa_settings ||--o{ sa_runner_assignments : price_setting_id
  sa_runner_assignments ||--o| sa_runner_receipts : runner_assignment_id
  sa_trials ||--o{ sa_spans : trial_id
  sa_experiments ||--o{ sa_trials : experiment_id
  sa_experiment_candidates ||--o{ sa_trials : experiment_candidate_id
  sa_tasks ||--o{ sa_trials : task_id
  sa_trials ||--o{ sa_write_intents : trial_id
  sa_spans ||--o{ sa_write_intents : span_id
```

| 표 | 내용 |
|---|---|
| `sa_experiments` | 실험 [잠금][확장]: 비교·진단 한 번. 사전 등록(기준), 계산된 필요 문항 수, 예산, 진행 상태를 담음 |
| `sa_experiment_candidates` | 실험 후보 [잠금][확장]: 실험에 넣은 후보와 그때의 버전 묶음(모델·프롬프트·도구 스키마·시드). 재현의 근거 |
| `sa_trials` | 풀이 [큐→불변]: 후보 하나가 문항 하나를 한 번 푼 것. 토큰·비용·시간·최종 답 요약을 담음 |
| `sa_spans` | 실행 기록 단계 [추가만][확장]: 풀이 중 일어난 일 하나(모델 호출, 도구 호출, 계획). 채점·재채점·출처 추적의 원본 |
| `sa_write_intents` | 가짜 쓰기 기록 [추가만]: 보내기·저장 같은 쓰기 도구가 "무엇을 하려 했는지". 실제로는 아무것도 안 보냄 |
| `sa_jobs` | 작업 큐 [큐][확장]: 워커가 가져가 처리할 일 목록(풀이 실행, 채점, 분석, 리포트). 임대 10분, 워커가 1분마다 연장 |
| `sa_runner_assignments` | (DB 설명 없음) |
| `sa_runner_receipts` | (DB 설명 없음) |
| `sa_cost_ledger` | 비용 장부 [추가만]: LLM 을 부를 때마다 든 토큰과 비용. 예산 도달·비용 한도 판단의 근거 |
| `sa_budget_topups` | [추가만] 채점 중 예산이 모자라 멈춘 실험에 사용자가 더 승인한 금액 |
| `sa_create_keys` | 실험 초안 저장 중복 방지 키 [추가만]: 같은 사용자·같은 키의 다시 보낸 저장 요청이 처음 실험을 돌려받게 함 |
| `sa_settings` | 설정 [추가만]: 바뀔 수 있는 기준 숫자·가격표·비용 한도. 값을 바꾸면 새 행을 쌓아 언제 무엇이었는지 남김 |

## 채점·통계·리포트

```mermaid
erDiagram
  sa_grading_runs {
    bigint grading_run_id PK
    bigint experiment_id FK
    bigint pack_version_id FK
  }
  sa_trial_grades {
    bigint trial_grade_id PK
    bigint grading_run_id FK
    bigint trial_id FK
  }
  sa_condition_results {
    bigint condition_result_id PK
    bigint grading_run_id FK
    bigint answer_condition_id FK
    bigint trial_id FK
  }
  sa_policy_results {
    bigint policy_result_id PK
    bigint grading_run_id FK
    bigint trial_id FK
  }
  sa_llm_votes {
    bigint llm_vote_id PK
    bigint trial_id FK
    bigint grading_run_id FK
  }
  sa_labels {
    bigint label_id PK
    bigint grading_run_id FK
    bigint labeler_id FK
    bigint trial_id FK
  }
  sa_grader_checks {
    bigint grader_check_id PK
    bigint experiment_candidate_id FK
    bigint grading_run_id FK
  }
  sa_trial_suspects {
    bigint trial_suspect_id PK
    bigint trial_grade_id FK
  }
  sa_analyses {
    bigint analysis_id PK
    bigint experiment_id FK
    bigint grading_run_id FK
  }
  sa_comparisons {
    bigint comparison_id PK
    bigint analysis_id FK
    bigint baseline_id FK
    bigint exp_candidate_id FK
  }
  sa_reports {
    bigint report_id PK
    bigint experiment_id FK
    bigint analysis_id FK
  }
  sa_experiments ||--o{ sa_analyses : experiment_id
  sa_grading_runs ||--o{ sa_analyses : grading_run_id
  sa_analyses ||--o{ sa_comparisons : analysis_id
  sa_experiment_candidates ||--o{ sa_comparisons : baseline_id
  sa_experiment_candidates ||--o{ sa_comparisons : exp_candidate_id
  sa_grading_runs ||--o{ sa_condition_results : grading_run_id
  sa_answer_conditions ||--o{ sa_condition_results : answer_condition_id
  sa_trials ||--o{ sa_condition_results : trial_id
  sa_experiment_candidates |o--o{ sa_grader_checks : experiment_candidate_id
  sa_grading_runs ||--o{ sa_grader_checks : grading_run_id
  sa_experiments ||--o{ sa_grading_runs : experiment_id
  sa_pack_versions ||--o{ sa_grading_runs : pack_version_id
  sa_grading_runs ||--o{ sa_labels : grading_run_id
  sa_users ||--o{ sa_labels : labeler_id
  sa_trials ||--o{ sa_labels : trial_id
  sa_trials ||--o{ sa_llm_votes : trial_id
  sa_grading_runs ||--o{ sa_llm_votes : grading_run_id
  sa_grading_runs ||--o{ sa_policy_results : grading_run_id
  sa_trials ||--o{ sa_policy_results : trial_id
  sa_experiments ||--o{ sa_reports : experiment_id
  sa_analyses ||--o{ sa_reports : analysis_id
  sa_grading_runs ||--o{ sa_trial_grades : grading_run_id
  sa_trials ||--o{ sa_trial_grades : trial_id
  sa_trial_grades ||--o| sa_trial_suspects : trial_grade_id
```

| 표 | 내용 |
|---|---|
| `sa_grading_runs` | 채점 실행 -: 채점 한 번. 같은 실행 기록을 채점기·평가팩 버전을 바꿔 여러 번 채점할 수 있게 분리 |
| `sa_trial_grades` | 풀이 채점 결과 [추가만][확장]: 풀이 하나의 최종 채점: 성공 여부, 결과 분류, 첫 실패 유형, 태그, 측정 불가 |
| `sa_condition_results` | 조건별 채점 결과 [추가만]: 풀이 하나가 정답 조건 하나를 만족했는지와 그 근거 |
| `sa_policy_results` | 정책 규칙별 채점 결과 [추가만]: 풀이 하나가 실험 사전 등록의 과정 정책(승인 도구, 쓰기 전 같은 대상 조회)을 지켰는지와 근거 |
| `sa_llm_votes` | LLM 판정 투표 [추가만]: LLM 판정기가 규칙으로 못 보는 질문에 답한 것. 같은 질문 3번 + 엇갈리면 상위 모델 1번 |
| `sa_labels` | 사람 라벨 [추가만]: 사람이 후보 이름·채점 결과를 모른 채 다시 판정한 것. 채점기 오류율 계산의 정답지 |
| `sa_grader_checks` | 채점기 점검 결과 [추가만]: 후보별 거짓 성공·실패율, 질문 유형별 LLM 판정기 사전 확인, 라벨 품질(κ) |
| `sa_trial_suspects` | 실패한 dev 풀이에서 먼저 확인해 볼 곳. 원인 판정이 아님. held 는 넣지 않음 |
| `sa_analyses` | 분석 [불변]: 통계 분석 한 번. 어떤 방식·난수로 계산했는지 기록. 순차 검정이면 중간 분석마다 1행 |
| `sa_comparisons` | 비교 결과·판정 [불변][확장]: 후보와 기준의 지표별 차이·신뢰구간과, 1차 지표의 판정 4종 |
| `sa_reports` | 리포트 [확장]: 한 장 요약서와 상세 리포트, 보기 전용 공유 링크 |