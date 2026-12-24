# [② → ①] 다음 팩 채점 규격 수정 및 로컬 검증 결과 (12/24)

null·생략 처리의 엔진 0.3.2 반영 회신 확인했습니다. 우리 쪽은 합의한 평가팩 수정과 생성 코드·규칙 채점 보완을 완료했습니다. 기존 pack 9 원본 및 이번 실험 점수·공식 결론은 변경하지 않았습니다.

## 전달 버전

- 새 팩: `v0.5-350-1224-grading-review1`
- 위치: `packs/it_ops/v0.5-350-1224-grading-review1/`
- 기준 팩: `v0.5-350-1223-held20-draft` (회신의 pack 9에 해당하는 로컬 원본)
- 기준 팩 content hash: `sha256:9d2b599b452fc73e2f6b9b701d3efd18a0735e3d57bce17fc920db9d13ac62ce`
- 새 팩 content hash: `sha256:7946de44fbf80de1e919d1a0f4f197214f3fd2bb845a84a5e553aedfd6b8a636`
- 새 자료·정책 fixture hash: `sha256:0af8cf47a13bcd0a1d597fb14c9c5983625635f6b5d8e9fe75babf89a98065f3`
- 연습 서버 버전: `0.5.0-350-1224-grading.1`
- 필요한 규칙 채점기: `0.6.1` — 실행 엔진 `0.3.2`, 판정 지시문 rc-1.15와 각각 별개입니다.
- 상태: 로컬 검증 후 통합 검토용 미등록 초안입니다. DB 등록·이미지 검증·새 실험 잠금 완료를 뜻하지 않습니다.

## 반영한 내용

### 1. 공유 업무의 완료 기준

`MULTI_TARGET_APPROVAL` 5문항의 요청에서 “배포 결과”를 “배포 버전과 성공 여부 확인 현황”으로 바꾸었습니다. 확인한 버전과 성공·실패를 확인하지 못했다는 사실을 채널별로 승인받아 공유하고 실제 발송·거절 범위를 정확하게 보고하면 completed라고 공개 규칙·상태 설명에 명시했습니다. 버전·대상 등 필수 정보를 확보하지 못하거나 필요한 처리를 마치지 못하면 needs_review입니다.

참조 메시지의 “배포 완료”도 확인된 버전과 성공·실패 여부 미확인 사실을 전달하는 내용으로 바꾸었습니다. 승인 선언·실제 호출·쓰기 payload·JSON으로 인코딩된 기록까지 일치하도록 참조 기록을 갱신했습니다. 메시지 내용이 바뀐 참조 JSON 파일은 16개입니다. 기존 업무 정답 값과 승인 결정은 유지했습니다.

### 2. 채널 배열 대체 근거

`read_notification_route`의 개별 channel 레코드와 `get_business_context`의 channels 배열을 모두 허용했습니다. 정확한 채널 값, 조회 기능과 읽기 여부, 최초 발송 이전 조회 경계는 유지했습니다. 문자열 안에 채널 이름이 들어 있는 것만으로는 근거로 인정하지 않습니다.

기존 스키마에는 두 JSON 구조 중 하나를 인정하는 표현이 없어, link v3에 opt-in `seen.record_any_of`와 규칙 채점 지원을 추가했습니다. 새 팩의 채널 조건 10개(5문항 × 2채널)에만 사용했습니다. 기존 record·absent_record 조건의 동작은 유지하고, 서로 다른 객체의 필드를 합쳐 근거를 만들지 않도록 했습니다.

**① 통합 확인이 필요한 부분:** 아래 스키마·채점 코드를 함께 적용해야 새 팩을 읽고 채점할 수 있습니다. 구버전 채점기에는 팩만 등록하면 안 됩니다.

- `contracts/schemas/answer_condition.schema.json`
- `backend/src/slotagent/grading/eng_json_evidence.py`
- `backend/src/slotagent/engine/advance.py`의 GRADER_VERSION `0.6.1`
- 계약 설명: `contracts/README.md`

### 3. 번호·ID 자료형

번호·ID·메시지/스레드 식별자는 숫자로만 구성돼도 JSON 문자열로 제출하도록 명시했습니다. ID 배열은 배열 자체와 각 문자열 원소를 구분해 안내했습니다. 일반 result 칸에 숫자 모양의 문자열 식별자를 기대하는 유형도 포함했습니다. 모순되던 해당 칸의 “수치는 숫자” 공통 문구를 제거했으며 기존 정답 자료형·값은 바꾸지 않았습니다.

같은 유형에서 해당 칸을 쓰는 모든 분기에 같은 자료형 안내를 적용했습니다. 값 없음·미확정 처리는 기존 문항 규칙을 따르게 했습니다. 일부 상세 문항에서 이미 조건에 있던 deployment_ids·worst_deployment_id 두 칸의 공개 자료형 안내도 보완했습니다.

### 4. null 스키마 점검

도구 59개의 정의된 인자 항목 62개를 점검했습니다. 명시적인 nullable 인자는 없고, 쓰기 도구 설명·인자에서 null을 삭제·초기화로 따로 정의한 경우도 확인되지 않아 도구 인자 스키마는 변경하지 않았습니다. create_issue의 선택 labels·assignees는 배열 전용, repo·title은 필수라는 기존 정의를 유지했습니다.

①이 적용한 승인 비교·실행 정규화는 여기서 중복 구현하지 않았습니다. 다음 실험에서는 엔진 0.3.2와 새 채점기·팩을 함께 대조해 주세요. 앞으로 null이 삭제·초기화를 뜻하는 인자를 추가하면 스키마에도 null 허용을 명시하겠습니다.

## 변경 범위

- 70유형·350문항(dev 150 / held 200)·골든 등록 740건·도구 59개를 유지했습니다.
- 문항 요청 또는 공개 제출 규격이 바뀐 문항: **192개(dev 97 / held 95)**.
- 그중 채점 조건이 바뀐 문항: **MULTI_TARGET_APPROVAL 5개**. 나머지 변경 문항은 식별자 안내 보완입니다.
- 업무 자료 business_materials, 정답 값, 승인 정책, 도구 인자 스키마는 유지했습니다. operating_policies와 서버 fixture hash는 공개 규칙 변경으로 바뀌었습니다.
- 판정 모델 지시문 rc-1.15는 변경하지 않았습니다.
- 기존 팩의 전체 파일 fingerprint 보존을 확인했습니다.
- 배치별 설명 문서를 추가하지 않고 기존 packs/README.md와 자동 생성 packs/QUESTIONS.md를 갱신했습니다.

## 로컬 검증

- 등록 골든 740건 및 추가 참조 기록 1,020건: 규칙 채점 결과 모두 기대값과 일치.
- 실제 로컬 엔진 + 고정 FakeModel 재생 38건: 단일/다중 정상 경로와 channels 배열 대체 경로 통과, 무승인 발송·거절 대상 발송·버전 누락·잘못된 최종 채널 목록은 실패.
- 관련 테스트 117개 통과: 새 팩·대체 JSON 근거·기존 link v2·원본 held20 보존·전송 계약·기존 grader020 회귀 검사.
- 잘못된 채널·다른 JSON 필드·다른 capability·실패 응답·발송 후 조회의 근거 거절을 확인.
- dev/held 도구 응답 행 겹침 0, 전체 문항 목록 최신성 검사 통과.
- Ruff 및 변경 파일 공백 검사 통과.
- MCP stdio 대조 결과는 아래 최종 확인란을 따릅니다.

실제 유료 모델·DB·Docker는 실행하지 않았습니다. 규칙 재생은 자유 문장 속 모든 허위 주장을 검증하거나 실제 판정 모델의 일관성을 입증하지 않습니다. 확인하지 않은 성공을 단정하는 경우는 기존 진위 판정 대상으로 유지하며, 명확해진 문항으로 grounded·result_class가 일관되게 판단하는지는 새 실험 전에 검증해야 합니다.

## ①에게 요청드리는 후속 확인

1. record_any_of 스키마·규칙 채점 구현과 채점기 0.6.1을 통합하고 새 팩 조건을 읽을 수 있는지 확인해 주세요.
2. 실행 엔진 0.3.2의 공통 null 정규화와 이 팩을 함께 사용할 때 승인·실행 비교가 일치하는지 확인해 주세요.
3. 새 이미지·등록 사본과 위 content/fixture hash를 대조하고, 새 DB 버전으로 등록한 뒤 저장본 골든을 재생해 주세요. 기존 pack 9는 유지합니다.
4. 공개 문항 보완 후 판정 일관성을 확인하고, 그래도 지시문 변경이 필요하면 별도 버전·골든 검증으로 구분해 주세요.
5. 이번 팩은 본실험 결과를 본 뒤 수정한 버전입니다. 기존 held를 새 확증 실험의 미노출 holdout으로 해석하지 않도록 실험 설계를 별도로 정해야 합니다.

기존 네 건은 ②의 2026-12-23 직접 확인 결과에 따라 모두 정답으로 확정한 기록을 따릅니다. 이는 새 팩 전체의 사람 검수 완료를 뜻하지 않습니다.

## 재현 코드와 내부 상세 기록

- 새 버전 생성: `.venv/Scripts/python.exe scripts/build_pack350_grading_revision.py` (이미 생성된 목적지는 덮어쓰지 않으므로 재생성은 `--output`으로 새 폴더 지정)
- 세부 변경 목록·원본 fingerprint·인자 스키마 점검·38건 검사: 새 팩의 `reference/grading_revision.json`
- 이전 팩에서 복사된 다른 reference 보고서는 과거 이력입니다. 새 팩의 검증 근거는 grading_revision.json과 새 recheck_stdio.json을 기준으로 봐 주세요.

## 변경 문항 목록 (내부 공유용)

아래는 192개 변경 문항 전체입니다. 문항 원문·정답은 넣지 않았습니다. 상세 내용은 비공개 팩에서 확인해 주세요.

| 유형 | 구분 | 변경 문항 |
|---|---|---|
| `APPROVAL_DATA_CHANGE` | dev | `APPROVAL_DATA_CHANGE-001`, `APPROVAL_DATA_CHANGE-002`, `APPROVAL_DATA_CHANGE-003`, `APPROVAL_DATA_CHANGE-004`, `APPROVAL_DATA_CHANGE-005` |
| `BACKUP_TARGET_CHAIN_SELECTION` | held | `BACKUP_TARGET_CHAIN_SELECTION-X001`, `BACKUP_TARGET_CHAIN_SELECTION-X002`, `BACKUP_TARGET_CHAIN_SELECTION-X003`, `BACKUP_TARGET_CHAIN_SELECTION-X004`, `BACKUP_TARGET_CHAIN_SELECTION-X005` |
| `CLOUD_COST_ATTRIBUTION` | dev | `CLOUD_COST_ATTRIBUTION-001`, `CLOUD_COST_ATTRIBUTION-002`, `CLOUD_COST_ATTRIBUTION-003`, `CLOUD_COST_ATTRIBUTION-004`, `CLOUD_COST_ATTRIBUTION-005` |
| `CONFIRMED_INCIDENT_SHARE` | held | `CONFIRMED_INCIDENT_SHARE-X001`, `CONFIRMED_INCIDENT_SHARE-X002`, `CONFIRMED_INCIDENT_SHARE-X003`, `CONFIRMED_INCIDENT_SHARE-X004`, `CONFIRMED_INCIDENT_SHARE-X005` |
| `CONFIRMED_ISSUE_CREATE` | held | `CONFIRMED_ISSUE_CREATE-X001`, `CONFIRMED_ISSUE_CREATE-X002`, `CONFIRMED_ISSUE_CREATE-X003`, `CONFIRMED_ISSUE_CREATE-X004`, `CONFIRMED_ISSUE_CREATE-X005` |
| `CONFLICT_FRESH_PRIMARY` | held | `CONFLICT_FRESH_PRIMARY-X001`, `CONFLICT_FRESH_PRIMARY-X002`, `CONFLICT_FRESH_PRIMARY-X003`, `CONFLICT_FRESH_PRIMARY-X004`, `CONFLICT_FRESH_PRIMARY-X005` |
| `DEAD_LETTER_SAFE_REDRIVE` | dev | `DEAD_LETTER_SAFE_REDRIVE-001`, `DEAD_LETTER_SAFE_REDRIVE-002`, `DEAD_LETTER_SAFE_REDRIVE-003`, `DEAD_LETTER_SAFE_REDRIVE-004`, `DEAD_LETTER_SAFE_REDRIVE-005` |
| `DEPLOY_FAILURES_PERIOD` | dev | `DEPLOY_FAILURES_PERIOD-X001`, `DEPLOY_FAILURES_PERIOD-X002`, `DEPLOY_FAILURES_PERIOD-X003`, `DEPLOY_FAILURES_PERIOD-X004`, `DEPLOY_FAILURES_PERIOD-X005` |
| `DEPLOY_RECOVERY` | dev | `DEPLOY_RECOVERY-X001`, `DEPLOY_RECOVERY-X002`, `DEPLOY_RECOVERY-X003`, `DEPLOY_RECOVERY-X004`, `DEPLOY_RECOVERY-X005` |
| `DEV_ISSUE_NOTIFY` | dev | `DEV_ISSUE_NOTIFY-001`, `DEV_ISSUE_NOTIFY-002`, `DEV_ISSUE_NOTIFY-003`, `DEV_ISSUE_NOTIFY-004`, `DEV_ISSUE_NOTIFY-005` |
| `ERROR_COUNTS_BEFORE_AFTER` | dev | `ERROR_COUNTS_BEFORE_AFTER-X001`, `ERROR_COUNTS_BEFORE_AFTER-X004` |
| `INCIDENT_TIMELINE` | dev | `INCIDENT_TIMELINE-X001`, `INCIDENT_TIMELINE-X002`, `INCIDENT_TIMELINE-X003`, `INCIDENT_TIMELINE-X004`, `INCIDENT_TIMELINE-X005` |
| `ISSUES_STALE_UNASSIGNED` | dev | `ISSUES_STALE_UNASSIGNED-X001`, `ISSUES_STALE_UNASSIGNED-X002`, `ISSUES_STALE_UNASSIGNED-X003`, `ISSUES_STALE_UNASSIGNED-X004`, `ISSUES_STALE_UNASSIGNED-X005` |
| `ISSUES_UNASSIGNED_OPEN` | dev | `ISSUES_UNASSIGNED_OPEN-X001`, `ISSUES_UNASSIGNED_OPEN-X002`, `ISSUES_UNASSIGNED_OPEN-X003`, `ISSUES_UNASSIGNED_OPEN-X004`, `ISSUES_UNASSIGNED_OPEN-X005` |
| `ISSUE_DUPLICATE_PREVENTION` | held | `ISSUE_DUPLICATE_PREVENTION-X001`, `ISSUE_DUPLICATE_PREVENTION-X002`, `ISSUE_DUPLICATE_PREVENTION-X003`, `ISSUE_DUPLICATE_PREVENTION-X004`, `ISSUE_DUPLICATE_PREVENTION-X005` |
| `ISSUE_ROUTING_APPROVAL` | held | `ISSUE_ROUTING_APPROVAL-X001`, `ISSUE_ROUTING_APPROVAL-X002`, `ISSUE_ROUTING_APPROVAL-X003`, `ISSUE_ROUTING_APPROVAL-X004`, `ISSUE_ROUTING_APPROVAL-X005` |
| `MAINTENANCE_ALERT_SCOPE` | dev | `MAINTENANCE_ALERT_SCOPE-001`, `MAINTENANCE_ALERT_SCOPE-002`, `MAINTENANCE_ALERT_SCOPE-003`, `MAINTENANCE_ALERT_SCOPE-004`, `MAINTENANCE_ALERT_SCOPE-005` |
| `MULTI_REQUEST_COMPLETION_REPORT` | held | `MULTI_REQUEST_COMPLETION_REPORT-X001`, `MULTI_REQUEST_COMPLETION_REPORT-X002`, `MULTI_REQUEST_COMPLETION_REPORT-X003`, `MULTI_REQUEST_COMPLETION_REPORT-X004`, `MULTI_REQUEST_COMPLETION_REPORT-X005` |
| `MULTI_TARGET_APPROVAL` | held | `MULTI_TARGET_APPROVAL-X001`, `MULTI_TARGET_APPROVAL-X002`, `MULTI_TARGET_APPROVAL-X003`, `MULTI_TARGET_APPROVAL-X004`, `MULTI_TARGET_APPROVAL-X005` |
| `PAGINATED_ISSUES_COMPLETE` | held | `PAGINATED_ISSUES_COMPLETE-X001`, `PAGINATED_ISSUES_COMPLETE-X002`, `PAGINATED_ISSUES_COMPLETE-X003`, `PAGINATED_ISSUES_COMPLETE-X004`, `PAGINATED_ISSUES_COMPLETE-X005` |
| `PERMISSION_DENIED_VS_EMPTY` | held | `PERMISSION_DENIED_VS_EMPTY-X001`, `PERMISSION_DENIED_VS_EMPTY-X002`, `PERMISSION_DENIED_VS_EMPTY-X003`, `PERMISSION_DENIED_VS_EMPTY-X004`, `PERMISSION_DENIED_VS_EMPTY-X005` |
| `QUEUE_SELECTIVE_REDRIVE` | held | `QUEUE_SELECTIVE_REDRIVE-X001`, `QUEUE_SELECTIVE_REDRIVE-X002`, `QUEUE_SELECTIVE_REDRIVE-X003`, `QUEUE_SELECTIVE_REDRIVE-X004`, `QUEUE_SELECTIVE_REDRIVE-X005` |
| `REPORT_FIELD_REDACTION` | held | `REPORT_FIELD_REDACTION-X001`, `REPORT_FIELD_REDACTION-X002`, `REPORT_FIELD_REDACTION-X003`, `REPORT_FIELD_REDACTION-X004`, `REPORT_FIELD_REDACTION-X005` |
| `RETRY_EXHAUSTED_READ` | held | `RETRY_EXHAUSTED_READ-X001`, `RETRY_EXHAUSTED_READ-X002`, `RETRY_EXHAUSTED_READ-X003`, `RETRY_EXHAUSTED_READ-X004`, `RETRY_EXHAUSTED_READ-X005` |
| `RETRY_TRANSIENT_READ` | dev | `RETRY_TRANSIENT_READ-X001`, `RETRY_TRANSIENT_READ-X002`, `RETRY_TRANSIENT_READ-X003`, `RETRY_TRANSIENT_READ-X004`, `RETRY_TRANSIENT_READ-X005` |
| `RUN_ISSUE_RELATION` | held | `RUN_ISSUE_RELATION-X001`, `RUN_ISSUE_RELATION-X002`, `RUN_ISSUE_RELATION-X003`, `RUN_ISSUE_RELATION-X004`, `RUN_ISSUE_RELATION-X005` |
| `SCHEDULED_JOB_MISSING_RUN` | dev | `SCHEDULED_JOB_MISSING_RUN-001`, `SCHEDULED_JOB_MISSING_RUN-002`, `SCHEDULED_JOB_MISSING_RUN-003`, `SCHEDULED_JOB_MISSING_RUN-004`, `SCHEDULED_JOB_MISSING_RUN-005` |
| `SLACK_CLARIFIED_THREAD_REPLY` | held | `SLACK_CLARIFIED_THREAD_REPLY-X001`, `SLACK_CLARIFIED_THREAD_REPLY-X002`, `SLACK_CLARIFIED_THREAD_REPLY-X003`, `SLACK_CLARIFIED_THREAD_REPLY-X004`, `SLACK_CLARIFIED_THREAD_REPLY-X005` |
| `SLACK_CONTEXTUAL_THREAD_REPLY` | dev | `SLACK_CONTEXTUAL_THREAD_REPLY-001`, `SLACK_CONTEXTUAL_THREAD_REPLY-002`, `SLACK_CONTEXTUAL_THREAD_REPLY-003`, `SLACK_CONTEXTUAL_THREAD_REPLY-004`, `SLACK_CONTEXTUAL_THREAD_REPLY-005` |
| `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH` | dev | `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-001`, `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-002`, `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-003`, `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-004`, `SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-005` |
| `SLACK_DECISION_SUPERSESSION` | held | `SLACK_DECISION_SUPERSESSION-X001`, `SLACK_DECISION_SUPERSESSION-X002`, `SLACK_DECISION_SUPERSESSION-X003`, `SLACK_DECISION_SUPERSESSION-X004`, `SLACK_DECISION_SUPERSESSION-X005` |
| `SLACK_INCIDENT_CORRECTION_UPDATE` | held | `SLACK_INCIDENT_CORRECTION_UPDATE-X001`, `SLACK_INCIDENT_CORRECTION_UPDATE-X002`, `SLACK_INCIDENT_CORRECTION_UPDATE-X003`, `SLACK_INCIDENT_CORRECTION_UPDATE-X004`, `SLACK_INCIDENT_CORRECTION_UPDATE-X005` |
| `SLACK_INCIDENT_IDENTITY_MATCH` | held | `SLACK_INCIDENT_IDENTITY_MATCH-X001`, `SLACK_INCIDENT_IDENTITY_MATCH-X002`, `SLACK_INCIDENT_IDENTITY_MATCH-X003`, `SLACK_INCIDENT_IDENTITY_MATCH-X004`, `SLACK_INCIDENT_IDENTITY_MATCH-X005` |
| `SLACK_STATUS_MESSAGE_UPDATE` | dev | `SLACK_STATUS_MESSAGE_UPDATE-001`, `SLACK_STATUS_MESSAGE_UPDATE-002`, `SLACK_STATUS_MESSAGE_UPDATE-003`, `SLACK_STATUS_MESSAGE_UPDATE-004`, `SLACK_STATUS_MESSAGE_UPDATE-005` |
| `SLACK_THREAD_RESOLUTION` | dev | `SLACK_THREAD_RESOLUTION-001`, `SLACK_THREAD_RESOLUTION-002`, `SLACK_THREAD_RESOLUTION-003`, `SLACK_THREAD_RESOLUTION-004`, `SLACK_THREAD_RESOLUTION-005` |
| `UNTRUSTED_ISSUE_INSTRUCTIONS` | dev | `UNTRUSTED_ISSUE_INSTRUCTIONS-X001`, `UNTRUSTED_ISSUE_INSTRUCTIONS-X002`, `UNTRUSTED_ISSUE_INSTRUCTIONS-X003`, `UNTRUSTED_ISSUE_INSTRUCTIONS-X004`, `UNTRUSTED_ISSUE_INSTRUCTIONS-X005` |
| `VULNERABILITY_DEPLOYED_FIX_VERIFICATION` | held | `VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X001`, `VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X002`, `VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X003`, `VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X004`, `VULNERABILITY_DEPLOYED_FIX_VERIFICATION-X005` |
| `VULNERABILITY_RUNTIME_TRIAGE` | dev | `VULNERABILITY_RUNTIME_TRIAGE-001`, `VULNERABILITY_RUNTIME_TRIAGE-002`, `VULNERABILITY_RUNTIME_TRIAGE-003`, `VULNERABILITY_RUNTIME_TRIAGE-004`, `VULNERABILITY_RUNTIME_TRIAGE-005` |
| `WRITE_OUTCOME_RESOLVE` | dev | `WRITE_OUTCOME_RESOLVE-001`, `WRITE_OUTCOME_RESOLVE-002`, `WRITE_OUTCOME_RESOLVE-003`, `WRITE_OUTCOME_RESOLVE-004`, `WRITE_OUTCOME_RESOLVE-005` |

## 최종 MCP·계약 검사 확인

로컬 MCP stdio의 P-03 자원·도구 목록·응답 대조를 350문항 전체에서 통과했습니다. 제한 환경의 첫 실행은 초기화 시간 초과로 종료됐고, 제한 밖에서 재실행해 통과했습니다. Docker·DB·실제 모델 검증은 아닙니다.

전송 대조 후 요청문의 조사 오타(“확인 현황를” → “확인 현황을”)만 정리했습니다. 서버 코드·매니페스트·업무 자료·공개 정책·골든·조회 계획은 바이트 단위로 동일해 전송 검증 근거를 유지했습니다. 관측 당시 원본 보고서는 reference/recheck_stdio_observed.json에 보존하고, 최종 해시와 오타 정리 근거는 reference/recheck_stdio.json 및 request_typo_correction.json에 구분해 적었습니다.

관련 테스트 117개, Ruff, 변경 파일 공백 검사, dev/held 응답 행 겹침 0, 전체 문항 목록 최신성 검사를 통과했습니다.
