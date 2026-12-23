# SlotBot 챗봇 DB 구조 및 API·컬럼 매핑 AS-IS (2026-12-23)

작성: 고은하 · 공유 대상: 현주, 태민 및 팀원

## 1. 기준과 적용 상태

| 구분 | 확인 결과 |
|---|---|
| 최신 원격 dev | `9f27a5e58a16b7677528305030a53ae435d19b7c` |
| 챗봇 검토 브랜치 | `verify/slotbot-audit-review-1222`, `3d327e9cc7a104dcbae4872ff6cd28f6d99b7c84` (dev 기반, 추가 6 커밋) |
| 검토 코드에서 구현한 기능 | 0024 감사 저널·대화 이력, 중복 방지 및 복구, 무료 7일/구독 30일 조회 제한 |
| 공용 Neon 적용 상태 | 12/23 태민의 후속 회신 기준 0024 공용 DB 적용 완료. 재실행 금지, 0024 SQL 파일 수정 금지. 이 문서 작성 시 공용 DB에 직접 접속·수정하지 않았음 |
| dev 코드 상태 | 0023까지 마이그레이션 존재. `backend/src`에서 `sa_chat_messages`/`sa_chat_audit_requests` 직접 참조 없음. 아래 신규 저장·조회 매핑은 검토 브랜치의 AS-IS이며 배포 완료 상태가 아님 |
| 검증 | 임시 PostgreSQL 42 passed, 1 deselected (사용자 실행 보고, `095098ba`), 별도 비DB 88 passed, Ruff PASS. 테스트 집합 일부 중복; 실제 LLM·브라우저 E2E·전체 저장소 테스트는 제외 |

**핵심:** 기존 LangGraph 체크포인트는 실행 상태·멀티턴 복구용으로 유지하며, 기존 `sa_chat_messages`는 사용자/함수/답변 이력 조회용, 신규 `sa_chat_audit_requests`는 요청별 실행 의도·완료 여부·중복 방지용으로 사용한다. 이전 12/22 AS-IS 문서의 “대화 테이블 미사용” 설명은 dev 기존 상태에 해당하고 최신 검토 코드에는 해당하지 않는다.

## 2. 전체 연결 구조

```mermaid
flowchart TD
    U[로그인 사용자] --> A[POST /api/chat/*]
    A --> V[사용자·실험·보관기간 확인]
    V --> J[sa_chat_audit_requests: 요청 의도 기록]
    J --> G[LangGraph: 질문 라우팅 / 실험 준비 그래프]
    G <--> C[orchestrator 체크포인트: thread_id / 상태]
    G --> R[기존 실험·통계·리포트 조회]
    G --> P[승인된 계획만 실험 초안 생성]
    P --> K[sa_experiments / sa_experiment_candidates / sa_create_keys]
    G --> T[완료 트랜잭션]
    R --> T
    K --> T
    T --> M[sa_chat_messages: 사용자 / 함수 / 답변]
    T --> N[sa_chat_audit_requests: response / completed_at]
    M --> H[GET /api/chat/history]
    N --> Q[GET pending / POST recover]
```

`/experiments/{id}/questions`는 직접 결과를 조회해 이력·저널을 저장하는 별도 경로로, LangGraph 호출은 하지 않는다. 두 테이블과 체크포인트 및 제품 DB 초안 생성은 동일한 분산 트랜잭션으로 묶여 있지 않다.

### 논리적 연결 키

| 키 | 데이터형 / 관계 |
|---|---|
| `user_id` | bigint, `sa_users.user_id` FK(두 sa_ 이력 표). API의 `_user()`가 인증 세션에서 결정하며 요청 body로 받지 않음 |
| `thread_id` ↔ `conversation_id` | LangGraph의 문자열 ID(일반적으로 32자리 소문자 hex) ↔ PostgreSQL UUID. `UUID(thread_id)`로 변환. DB에는 체크포인트와의 FK가 없고 논리적 매핑 |
| `request_id` | UUID, 저널의 `(user_id, request_id)` UNIQUE. 질문·준비 요청은 선택적 요청 키, 승인·handoff는 서버에서 결정적 UUIDv5 생성 |
| `experiment_id` | bigint, `sa_experiments.experiment_id`. `cited_experiment_ids`는 참조 ID 배열로 별도 FK 없음. API에서 소유권·보관기간 검사 |
| `create_key` | 제품 API의 `idempotency_key`; `sa_create_keys.(user_id, create_key)` UNIQUE. 그래프는 `thread_id:approval_hash` 문자열을 사용하고 제품 API가 별도의 `request_hash`를 저장 |

주의: `sa_chat_messages`에는 `request_id` 또는 `chat_audit_request_id` 컬럼이 없다. 따라서 동일 대화의 이력과 저널은 `user_id, conversation_id`로 조회할 수 있지만, 특정 메시지 행과 저널 요청을 정확하게 1:1 조인하는 키는 없다. `message_count`는 사용자·함수·응답을 합친 **행 수**이지 대화 턴 수가 아니다.

## 3. 테이블별 컬럼

### 3.1 `sa_chat_messages` (기존 테이블, 검토 코드에서 실제 사용)

| 컬럼 | 타입 / NULL | 저장 기준 |
|---|---|---|
| `chat_message_id` | bigint identity PK / NOT NULL | DB 자동 생성, 상세 이력 페이지 커서 |
| `conversation_id` | uuid / NOT NULL | API thread ID를 UUID로 변환 |
| `user_id` | bigint FK / NOT NULL | 인증 사용자 |
| `role` | text / NOT NULL | `user`, `function`, `assistant` 중 하나 |
| `content` | text / NULL | user: 질문 원문 또는 승인/handoff JSON 문자열; assistant: 전체 응답 JSON 문자열; function: NULL |
| `function_name` | text / NULL | function 행에만 존재. 기존 5개 + 0024에서 `search_guide`, `get_status` 허용 |
| `function_args` | jsonb / NULL | function 행의 인자/요약 JSON. 아래 5절 참고 |
| `cited_experiment_ids` | bigint[] / NOT NULL, 기본 `[]` | 같은 완료 턴의 모든 행에 참조 실험 ID를 정렬·중복 제거해 저장 |
| `user_confirmed` | boolean / NULL | 질문/읽기 및 assistant는 NULL, 목표·계획 승인/거절 user 행은 확인 여부, 초안 생성 function 행은 true |
| `created_at` | timestamptz / NOT NULL, 기본 now() | DB 저장 시각, 대화 만료 판단 기준 |

제약: append-only(UPDATE/DELETE 금지), `role='function'` iff `function_name IS NOT NULL`, `create_experiment`/`start_run`은 `user_confirmed=true` 필수. 인덱스 `(conversation_id, chat_message_id)`.

### 3.2 `sa_chat_audit_requests` (0024 신규 검토 테이블)

| 컬럼 | 타입 / NULL | 저장 기준 |
|---|---|---|
| `chat_audit_request_id` | bigint identity PK / NOT NULL | DB 자동 생성 |
| `user_id` | bigint FK / NOT NULL | 인증 사용자 |
| `request_id` | uuid / NOT NULL | 요청 키; 사용자와 조합 UNIQUE |
| `conversation_id` | uuid / NOT NULL | 처리 대상 thread UUID |
| `operation` | text / NOT NULL | `ask`, `result`, `start`, `handoff`, `approval` |
| `payload` | jsonb / NOT NULL | 검증된 API 요청 객체(아래 매핑). 요청 키 자체는 별도 컬럼 |
| `response` | jsonb / NULL | 완료 응답 전체. NULL은 미완료 |
| `cited_experiment_ids` | bigint[] / NOT NULL, 기본 `[]` | 완료 시 참조 실험 목록 |
| `created_at` | timestamptz / NOT NULL, 기본 now() | 요청 접수 시각 |
| `completed_at` | timestamptz / NULL | 이력 저장 트랜잭션 완료 시 `now()` |

제약: `response IS NULL`과 `completed_at IS NULL`은 항상 일치. 삭제 불가, 요청 원문 변경 불가, 첫 완료 업데이트만 허용. 미완료 요청 인덱스 `(user_id, created_at) WHERE completed_at IS NULL`.

### 3.3 `orchestrator` 스키마 (LangGraph 라이브러리 관리)

`runtime.checkpointer()`가 `CREATE SCHEMA IF NOT EXISTS orchestrator` 후 `PostgresSaver.setup()`을 호출한다. 제품 SQL 마이그레이션이 아니라 라이브러리가 관리한다. 현재 저장소의 runtime 코드 및 로컬 설치 라이브러리 DDL 기준 구조이며, 공용 DB에서 직접 표 존재 여부를 재검증한 것은 아니다.

| 테이블 | 주요 컬럼 / 키 | 역할 |
|---|---|---|
| `checkpoints` | `thread_id`, `checkpoint_ns`, `checkpoint_id` PK; `parent_checkpoint_id`, `type`, `checkpoint` jsonb, `metadata` jsonb | 그래프 진행 체크포인트 |
| `checkpoint_blobs` | `thread_id`, `checkpoint_ns`, `channel`, `version` PK; `type`, `blob` bytea | 채널별 직렬화 상태 |
| `checkpoint_writes` | `thread_id`, `checkpoint_ns`, `checkpoint_id`, `task_id`, `idx` PK; `channel`, `type`, `blob` bytea, `task_path` | 노드의 중간 쓰기 및 복구 |
| `checkpoint_migrations` | `v` integer PK | 라이브러리 DDL 버전 |

질문 그래프 `RouterState`는 `user_id`, `audit_request_id`, `text`, `scope`, `conversation_context`, `intents/aspects/candidates`, `sections`, `reply` 등을 저장한다. 실험 준비 `OrchState`는 `user_id`, 대상 agent/slot/pack, `comparison_context`, 목표·계획·`create_request`, `approval_hash`, `approvals`, `last_audit_request_id`, `create_key`, `experiment_id` 등을 저장한다. 이 값들은 개별 제품 DB 컬럼이 아니라 그래프의 직렬화된 상태이다.

## 4. API 인자 ↔ 컬럼 매핑

접두사는 `/api/chat`. `text`: 앞뒤 공백 제거, 1~500자. 제품 ID는 1 이상 bigint 범위 정수. body의 thread/request/handoff ID는 각각 해당 모델에서 32자 소문자 hex 형식을 사용하며 URL의 approval/history ID는 UUID 타입. `?`는 선택 인자.

| Method · Path | 요청 인자 | `sa_chat_audit_requests` 매핑 | `sa_chat_messages` 매핑 / 응답 |
|---|---|---|---|
| POST `/ask` | `text`, `experiment_id?`, `thread_id?`, `request_id?` | `operation=ask`; 요청 ID는 client 또는 UUIDv4; thread 미지정 시 사용자+요청 키의 UUIDv5; `payload={text,experiment_id,thread_id}` | user.content=`text`; function 행은 결과/가이드/상태별 인자; assistant.content=전체 응답 JSON 문자열; 응답 `thread_id,route,intents,aspects,candidates,source,sections,message,next_action` |
| POST `/experiments/{experiment_id}/questions` | path `experiment_id`, `text`, `request_id?` | `operation=result`; thread는 사용자+요청 키의 UUIDv5; `payload={text,experiment_id}` | user=`text`; function=`get_results`/`{experiment_id}`; assistant=결과 객체; 근거 실험 확인 시 참조 ID 기록; 그래프 미사용 |
| POST `/threads` | `text,agent_version_id,slot_id,pack_version_id,request_id?` | `operation=start`; 요청 키로 새 thread 결정; `payload`에는 request_id 제외한 입력 4개 | user=`text`; function 없음; assistant=`{thread_id,pending}`; 목표 확인 대기 |
| POST `/threads/{thread_id}/answers` | path `thread_id`; `kind: goal or plan`, `action: approve or reject`, `approval_hash?` | `operation=approval`; 사용자+thread+입력 전체로 결정적 UUIDv5; `payload={kind,action,approval_hash}` | user.content=위 3개 JSON 문자열; user_confirmed=서버 승인판정, 승인된 계획의 초안 생성 시 function=`create_experiment`, args=요약, true; assistant=`{thread_id,pending}` |
| POST `/threads/from-result` | `thread_id, handoff_id` | `operation=handoff`; `request_id`는 사용자+원본 thread+handoff ID 기반; `conversation_id=handoff.id` (새 준비 thread); `payload={thread_id,handoff_id}` | user.content=`{request,source_thread_id,source_experiment_id}` JSON 문자열; assistant=목표 확인 응답; 원본 실험 ID를 참조한다 |

공통: 모든 쓰기 요청에서 `user_id`는 서버가 결정, `conversation_id=UUID(thread_id)`. 요청 수락 시 `payload`를 저널에 먼저 저장하고, 완료 시 `response`와 참조 ID, `completed_at` 및 메시지 이력을 함께 기록한다. 승인 hash가 다른 경우/지난 승인에는 새 저널을 생성하지 않고 422로 처리하며, 동일한 정상 요청 재전송은 기존 완료 응답을 재사용한다.

### 조회·복구 API

| Method · Path | 인자 / 기본값 | 읽는 데이터 / 응답 |
|---|---|---|
| GET `/history` | `limit` 1~100, 기본 50 | `sa_chat_messages` 사용자·대화별 그룹: `conversation_id, last_message_at=max(created_at), message_count=count(*)`. 만료 그룹 제외한 후 제한 적용 |
| GET `/history/{conversation_id}` | UUID path, `limit` 1~200 기본 100, `before?` 메시지 PK | 소유자 확인 후 `messages[]`: `chat_message_id,role,content,function_name,function_args,cited_experiment_ids,user_confirmed,created_at` (오름차순으로 반환되는 최신 페이지); 만료 실험 인용 행은 `redacted:true` 및 내용 마스킹 |
| GET `/history/pending` | `limit` 1~100 기본 50 | `sa_chat_audit_requests` 중 `completed_at IS NULL`, 보관 기간 내 요청: `request_id,conversation_id,operation,created_at`; payload/response 미노출 |
| POST `/history/recover/{request_id}` | UUID path, body 없음 | 소유 저널의 `operation,payload,conversation_id`로 위 쓰기 API 재호출. 완료 응답 재사용 또는 검증된 체크포인트·초안 복구 |

`content`는 JSONB가 아니라 text다. assistant·승인·handoff 내용이 JSON 문자열인 경우 따로 파싱해야 한다. `redacted`는 DB 컬럼이 아닌 응답 전용 필드로, 마스킹된 행의 역할은 남지만 원문/함수/인자/참조/승인 값은 반환하지 않는다.

## 5. 함수 호출 이력 `function_args` 매핑

| `function_name` DB 값 | `function_args`에 실제 저장하는 항목 | 조건 / 계약 |
|---|---|---|
| `get_results` | 일반 질문 `{experiment_id, aspects, candidates}`; 직접 결과 질문 `{experiment_id}` | `aspects`, `candidates`는 문자열 배열. 요약 계약 `$defs.get_results_audit` |
| `search_guide` | `{text}` | 가이드 섹션당 한 번 기록, MCP 도구 아님 |
| `get_status` | `{experiment_id}` | 조회 가능한 상태 섹션, MCP 도구 아님 |
| `create_experiment` | `{experiment_id,approval_hash,agent_version_id,slot_id,pack_version_id,reps,candidates,budget_krw?}` | 승인된 계획으로 초안이 생성된 경우. `candidates`는 제품 후보 ID 배열, `user_confirmed=true`, 요약 계약 `$defs.create_experiment_audit` |
| `calc_sample_size`, `start_run`, `write_report` | 기존 MCP 계약에 정의됨 | 0024는 기존 허용값을 유지하나 현재 웹 챗 이력의 `functions` 구성에서 이 세 값의 별도 function 행을 기록하지 않는다. 계산은 plan-proposal API 사용; 챗은 직접 실행하지 않으며 리포트 수치 조회는 get_results |

기존 MCP 함수 계약 5개는 유지한다. 추가된 네 정의 `search_guide`, `get_status`, `get_results_audit`, `create_experiment_audit`는 `contracts/schemas/chat.schema.json`에서 구분한다. **저장된 function_name 자체는 `get_results_audit`/`create_experiment_audit`가 아니라 기존 이름**이다. DB는 enum/승인 CHECK를 적용하지만 `record_turn()`에서 JSON Schema를 호출마다 직접 검증하는 코드로 구현되지는 않았다(계약 테스트에서 검증). `function_args`는 전체 내부 tool trace 또는 전체 MCP 실행 인자가 아니다.

## 6. 제품 DB와 연계

| 표 또는 뷰 | 챗봇 이용 방식 |
|---|---|
| `sa_users` | 사용자 소유권, `plan`, `plan_expires_at` 기준 현재 요금제 확인 |
| `sa_agents`, `sa_agent_versions`, `sa_slots`, `sa_experiment_candidates`, `sa_experiments` | 대상 소유권, 비교 가능 슬롯/후보 조회. 초안 승인 시 기존 제품 API를 통해 `sa_experiments`, `sa_experiment_candidates` 생성 |
| `sa_create_keys` | `create_key_id` PK, `user_id`, `create_key`, `experiment_id` FK(unique), `request_hash`, `created_at`. 사용자+키 UNIQUE, 같은 키/요청은 기존 초안 재사용 |
| `sa_analyses`, `sa_comparisons`, `sa_reports` | 기존 평가/통계/리포트 결과 읽기 |
| `sa_effective_trials`, `sa_trial_grades`, `sa_trials`, `sa_spans` | 비교·개별 시행·근거 조회 |
| `sa_cost_ledger`, `sa_grading_runs` 등 | 기존 실험 상태 API의 비용·처리 상태 조회 |

초안 저장 흐름: 목표 승인 → 후보·계획 제안(`POST /api/experiments/plan-proposal`) → 계획 승인(hash 일치) → `POST /api/experiments`에 `idempotency_key` 전달 → `sa_experiments.status=draft` → 웹 실행 화면으로 인계. 제품 DB는 초안과 `sa_create_keys`를 한 트랜잭션에서 생성하고, 챗봇 감사 이력은 별도의 완료 트랜잭션으로 기록한다. 웹 챗 `/answers`는 `goal|plan`만 허용하므로 계획 승인이 곧 실험 실행 승인은 아니다.

## 7. 보안·보관 및 복구 정책

- 소유자는 로그인 세션에서 판정한다. 타 사용자 대화·실험·복구 요청은 404. 로그인 없이 운영하는 내부 모드는 기존 서버 설정의 사용자 ID 및 제한 없음 정책을 유지한다.
- 무료 7일/유효 구독 30일: 완료된 마지막 메시지 `max(created_at)` 기준으로 대화 전체를 숨긴다. 메시지가 없는 미완료 대화는 최초 접수 `min(audit.created_at)` 기준. 시점이 정확히 cutoff와 같은 대화는 조회 가능하다. 구독 만료 시 무료 기준으로 전환되며 업그레이드 시 새 범위 이력 조회 가능. 사용자별 보관기간과 실험별 보관기간은 독립 적용된다.
- 조회 가능한 대화에서 만료/비소유 실험을 인용한 행은 응답에서 원문, 함수명, 함수 인자, 참조 ID, 승인 상태를 가리며 다른 메시지는 유지한다. **데이터 물리 삭제가 아니라 조회·접근 제한**이며 DB 감사 기록과 체크포인트는 유지한다.
- `audit.begin()`은 같은 사용자/요청 ID의 대화·operation·payload가 다르면 거절한다. `audit.complete()`의 row lock 및 단일 완료 트랜잭션이 메시지 중복 저장을 방지한다. 사용자 또는 thread별 advisory lock, 그래프 체크포인트, 제품 API의 idempotency key를 함께 사용한다.
- 장애 후 같은 요청을 명시적으로 재시도하고 이전 응답 또는 검증된 초안/체크포인트를 복구한다. 모든 장애의 무조건 자동복구, 실행 승인 재개, 무손실 분산 트랜잭션을 보장하는 설계는 아니다. 브라우저 새로고침 이후 메모리의 pending 요청 ID는 유지되지 않을 수 있으며 백엔드 pending/recover API가 제공된다.

## 8. 현주님 확인 요청 및 배포 순서

1. 기존 ERD에 `sa_chat_messages` 사용과 0024 `sa_chat_audit_requests` 추가를 반영할지 확인. 두 표와 LangGraph `orchestrator`는 역할이 다르다.
2. 대화·요청 연결 키, nullable 컬럼 및 함수 인자 요약 구조를 API 구현과 대조해 확인. 메시지별 요청 PK 연결/물리 삭제 정책 등은 현 단계에서 임의 확장하지 않음.
3. 계약 신규 정의 4개 팀 확인. 보관 정책은 실제 DB 삭제가 아닌 API 접근 제한임을 확인.
4. 태민이 공용 DB 0024 적용 완료 회신(재실행·SQL 변경 불필요). `test_eng_db.py`, `test_handoff_e2e.py`의 표 개수 기대값을 45로 정정하고, 계약 정의 4개 팀 확인 후 태민이 dev 병합 → 실제 LLM 및 웹 통합 검증. 0024 없는 별도 환경에 신규 코드 먼저 배포하면 챗봇 요청이 실패할 수 있음.

### 근거 소스 (상대 경로)

- [기존 테이블 DDL](../../backend/db/migrations/0001_product.sql), [0024 감사 저널 DDL](../../backend/db/migrations/0024_chat_audit_requests.sql), [초안 키 DDL](../../backend/db/migrations/0007_create_keys.sql)
- [chat API](../../backend/src/slotagent/api/chat.py), [intake chat API](../../backend/src/slotagent/api/intake_chat.py), [요금제](../../backend/src/slotagent/api/eng_limits.py), [제품 초안 API](../../backend/src/slotagent/api/eng_intake.py), [제품 초안 서비스](../../backend/src/slotagent/intake/service.py)
- [history 저장](../../backend/src/slotagent/chatbot/history.py), [audit 저널](../../backend/src/slotagent/chatbot/audit.py), [질문 라우터](../../backend/src/slotagent/chatbot/router.py), [결과 조회](../../backend/src/slotagent/chatbot/results.py), [웹 승인](../../backend/src/slotagent/chatbot/web.py), [체크포인트 runtime](../../backend/src/slotagent/orchestrator/runtime.py), [준비 그래프](../../backend/src/slotagent/orchestrator/graph.py)
- [함수 계약](../../contracts/schemas/chat.schema.json), [DB 감사 테스트](../../backend/tests/test_chat_audit_db.py), [API 테스트](../../backend/tests/test_slotbot_api.py), [로그인 격리 테스트](../../backend/tests/test_eng_auth.py), [강제 종료 복구 테스트](../../backend/tests/test_slotbot_process_recovery.py), [검토 및 검증 기록](slotbot_audit_recovery_1222.md)
