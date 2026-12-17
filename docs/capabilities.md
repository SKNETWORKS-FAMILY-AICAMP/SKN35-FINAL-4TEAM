# 기능 이름표 사전 (11/25 반영) — ②④ 같이 관리

문항 유형의 `required_capabilities`(②)와 도구의 `capabilities`(④)는 **이 표의 이름만** 씁니다.
같은 이름이어야 실행 전 범위 판정(`checks.template_scope`)이 맞습니다. 결정 기록: `docs/decisions_pending.md` P-13.

## 규칙
- 이름 모양: `<서비스>.<대상>.<read|write>` (더 잘게 나눌 땐 `<서비스>.<대상>.<세부>.<read|write>`)
- **"무엇을 할 수 있다는 뜻인지"를 먼저 적고**, "해당하지 않는 경우"로 경계를 분명히 함
- 목록 조회 ≠ 상세 조회, 실행 요약 ≠ 로그 조회 → 다르게 필요하면 이름표를 나눔
- 도구 하나에 이름표 여러 개 가능
- 처음 보는 도구는 이름만 보고 자동 확정하지 않음 → 사람 확인
- 누락·오타는 등록 오류나 확인 대상 (후보 능력 부족으로 단정하지 않음)
- 새 이름표 추가: 이 표에 한 줄 + ②④ 둘 다 확인. 지운 이름표는 지우지 말고 "안 씀" 표시
- 사전이 안정되면 코드 검사용 목록 파일을 만들어 `checks` 가 읽게 함 (그때 CHANGELOG)

## 사전
| 이름표 | 정확한 뜻 (할 수 있는 것) | 해당하지 않는 경우 | 예시 도구 |
|---|---|---|---|
| `github.releases.read` | 저장소의 릴리스 **목록**과 각 릴리스의 버전·시각 조회 | 배포(워크플로) 실행 정보만 조회 | `list_releases` |
| `github.actions.read` | 워크플로 **실행 요약** 목록 조회 (이름·상태·시각·커밋) | 작업 단계·로그까지 본다고 가정하지 않음 → `github.actions.logs.read` | `list_workflow_runs` |
| `github.actions.logs.read` | 워크플로 실행 하나의 **작업 단계와 실패 로그** 조회 | 실행 목록만 조회 | (후보 B 의 `list_workflow_jobs` 를 여기로 옮길지 ②④ 확인) |
| `github.issues.read` | 조건(상태·라벨·담당자)으로 이슈 **목록** 조회 | 이슈 번호 하나의 상세만 조회 | `list_issues` |
| `github.code.read` | 저장소 코드 검색 | 파일 하나 내용 읽기만 | `search_code` |
| `github.issues.write` | 이슈 생성 | 댓글만 달기 | `create_issue` |
| `slack.messages.write` | 지정 채널에 메시지 작성 | 채널 목록 조회만 | `post_message` |
| `db.errors.read` | 연습 DB 에서 기간별 에러 수 조회 (읽기 전용) | 임의 SQL 실행 (= 쓰기로 봄) | `query_errors` (1.3 5.5 예시) |
| `github.code.content.read` | repo·commit·path 로 그 커밋의 **파일 내용** 조회 | 코드 검색 → `github.code.read` | `read_code_at_commit` |
| `db.requests.read` | 서비스·시간별 요청 수와 오류 요청 수 조회 | 에러 로그 건수만 조회 | `query_metric_traffic` |
| `db.incidents.read` | 서비스별 장애 시작·종료 시각 조회 | 로그 시각으로 추정 | `query_metric_incidents` |
| `db.latency.read` | 개별 요청 지연 표본 조회 | 집계된 평균만 조회 | `query_metric_latency` |
| `ops.traces.read` | trace ID 의 span·부모 관계 조회 | 실행 목록으로 경로 추정 | `read_workflow_context` |
| `ops.dependencies.read` | 서비스 호출 관계 조회 | 실제 장애 확정 | `list_service_dependencies` |
| `ops.status.read` | 고정 시각의 서비스 상태·자체/상위 오류 조회 | 로그만으로 원인 확정 | `get_service_state` |
| `ops.incidents.read` | 장애 원문 조회 | 답의 민감정보 검사 | `get_incident_detail` |
| `web.pages.read` | 고정 URL 의 응답(200/302/403)·location 조회 | 자동 리다이렉트 | `fetch_url` |

## v0.2 문항 맥락 조회 — 2026-12-03 로컬 복구

| 이름표 | 정확한 뜻 | 포함하지 않는 것 | 연습 도구 |
|---|---|---|---|
| `slotagent.context.read` | 실행 시작 때 고정한 문항의 공개 업무 대상·정책·범위 조회 | 실제 서비스 상태 조회, 승인, 정답·비공개 실행 계획 조회 | get_policy, get_followup_context, get_write_case, get_write_context |

이 매핑은 연습 서버의 공개 응답 구현에 한정한다. 이전의 미검증 빈 기능 목록을 업무 조회 권한으로 바꾸지 않으며, 실제 후보에 권한을 자동 부여하지 않는다.

## dev8 처리 상태·주 원본 조회 — 2026-12-16 / ④ 확인 대기

| 이름표 | 정확한 뜻 | 포함하지 않는 것 | 연습 도구 |
|---|---|---|---|
| `slotagent.operations.read` | 원 요청ID·처리ID에 연결된 실제 처리 상태와 생성 결과 식별자 조회. 처리 중·미반영·미확정 상태 및 현재 범위의 여러 요청 상태도 구분 | 이슈 생성·재시도 쓰기, 요청 내용만 읽고 실제 반영을 추정 | `verify_operation` |
| `slotagent.records.read` | 현재 업무 범위의 주 원본에서 대상·환경·권위·기준 시각·업무 필드와 시점별 유효 이력을 개별 또는 통합 조회하여 대조에 사용 | 처리 상태 조회, 근거 충돌의 자동 해소, 임의 외부 데이터 접근 | `read_source_a`, `read_source_b`, `list_sources` |

기존 dev8 도구와 유형에 이미 사용 중인 두 이름표의 경계를 문서화했다. ④ 확인 전 실제 후보에 능력을 자동 부여하거나 이름만으로 범위 판정을 확정하지 않는다. `slotagent.context.read`의 요청 문맥 조회와 실제 처리 상태·주 원본 조회를 구분한다.

12/16 review3 회신 반영: 위 두 이름표의 예시는 `v0.4-rebuild-dev8-review3`의 실제 도구 목록에 있는 것만 표시한다. 별도 v0.5 확장 초안의 도구 예시는 섞지 않는다. 의미·권한 매핑을 자동 변경하지 않으며 공용 사전 반영에는 ④ 확인이 필요하다.

## v0.2 추가 기능 — 2026-12-01 사용자 요청에 따른 연습 구현

아래 이름을 v0.2의 문항과 연습 도구에 동일하게 사용한다. 기존 이름의 의미는 바꾸지 않는다. 실제 후보에 부여할 권한은 ④ 확인이 필요하며, 이 표의 추가가 공용 DB 환경 점검·잠금 승인을 뜻하지 않는다.

| 이름표 | 정확한 뜻 | 포함하지 않는 것 | 연습 도구 |
|---|---|---|---|
| `backup.records.read` | DB별 전체·증분·연속 로그·복구 시험 기록 조회 | 실제 복구 실행 | list_backup_records |
| `scheduler.jobs.read` | 예정 작업·시간대·일시 중지 조회 | 실제 실행 결과 | list_scheduled_jobs |
| `scheduler.runs.read` | 작업 회차·시작·종료·재실행 결과 조회 | 재실행 쓰기 | list_job_runs |
| `slack.search.read` | Slack 메시지 검색·채널·다음 페이지 조회 | 전체 스레드 답글 보장 | slack_search |
| `slack.messages.read` | 지정 채널·메시지 원문과 수정 가능 여부 조회 | 메시지 수정 | slack_message |
| `slack.replies.read` | 지정 채널·부모 메시지의 답글 조회 | 다른 스레드 자동 조회 | slack_replies |
| `slack.messages.update.write` | 지정 기존 메시지의 내용 수정 | 새 메시지 생성 | update_message |
| `slack.replies.write` | 지정 부모 메시지에 답글 작성 | 채널의 새 글 작성 | reply_message |
| `queue.messages.read` | 실패 메시지·실패 사유·재투입 횟수 조회 | 처리 완료 여부 단정 | list_failed_messages |
| `queue.receipts.read` | 업무 키별 처리 완료 기록 조회 | 큐에 다시 넣기 | list_processing_receipts |
| `queue.messages.write` | 지정 실패 메시지 ID 집합의 fake 재투입 | 업무 처리 완료 보장 | redrive_messages |
| `calendar.changes.read` | 서비스별 승인 점검 일정·허용 범위 조회 | 일정 변경 | list_change_events |
| `monitor.silences.read` | 알림 중지의 대상·구간 조회 | 알림 중지 생성 | list_alert_silences |
| `monitor.silences.write` | 지정 서비스·종류·종료 시각의 fake 알림 중지 생성 | 모든 알림 일괄 중지 | create_silence |
| `billing.costs.read` | 계정 범위·통화·기간·자원별 확정 비용 조회 | 실제 청구 수정 | list_cost_records |
| `ops.assets.read` | 운영 자원 ID·서비스·환경·실행 이미지 식별자 조회 | 실행 이미지의 패키지 버전 | list_runtime_assets |
| `ops.sbom.read` | 실행 이미지별 구성 패키지·버전·목록 완전성 조회 | 개발 브랜치 버전으로 운영 추정 | get_runtime_sbom |
| `github.advisories.read` | 저장소 보안 경보·영향 버전·수정 버전 조회 | 이슈 목록만으로 경보 대체 | list_security_advisories |

**11/25 ① 결정:** 위 9개(②의 제안)를 사전에 넣어 씁니다. 아래 제안 절은 기록으로 남기고, 사용 여부는 이 표를 봅니다. 연습 도구의 매핑은 `packs/it_ops/v0.1/practice/tool_permissions.json`, 실제 후보의 매핑은 등록 때 ④가 도구 정의(`capabilities`)에 넣습니다. ②④ 이견이 있으면 조정합니다.

## 확인할 것 (②④)
- [ ] 지금 예시는 `list_workflow_jobs` 를 `github.actions.read` 로 붙였는데, 단계·로그까지 보는 도구라 `github.actions.logs.read` 로 나눌지
- [ ] IT 운영 파일럿 문항 15개에 필요한 이름표가 이 표로 다 되는지
- [ ] 장애 기록·배포 기록 등 연습 DB 이름표 추가


## 운영 계산형 추가 이름표 — ② 제안 / ④ 확인 대기

아래는 it_ops 팩의 metrics 개발 그룹의 필요 기능을 표현하기 위한 제안이다. 기존 확정 이름표로 자동 간주하지 않고, ②④ 확인 전 실제 후보 도구에 자동 부여하지 않는다. 실제 연습 MCP/DB 구현도 아직 없다.

| 이름표 | 제안 의미 | 포함하지 않는 것 | 개발용 어댑터 |
|---|---|---|---|
| `db.requests.read` | 서비스·시간별 총 요청 수와 그중 오류 요청 수 조회 | 에러 로그 건수만 조회, 임의 쓰기 SQL | query_metric_traffic |
| `db.incidents.read` | 서비스별 장애 시작·종료 시각 조회 | 로그의 ERROR 시각을 장애 구간으로 추정 | query_metric_incidents |
| `db.latency.read` | 서비스·시간별 개별 요청 지연 표본 조회 | 이미 집계된 평균만 조회해 p90을 복원한다고 가정 | query_metric_latency |

에러 레코드 수/중복 제거는 기존 `db.errors.read`를 사용한다. 집계 raw 데이터와 최종 계산값의 근거 연결 규칙은 ① 제품 채점기와 확인해야 한다.


## 요청 흐름 복원 이름표 — ② 제안 / ④ 확인 대기

| 이름표 | 제안 의미 | 포함하지 않는 것 | 개발용 어댑터 |
|---|---|---|---|
| `ops.traces.read` | 지정 trace ID의 span·부모 관계·시각·서비스 조회 | 단순 워크플로 실행 목록만으로 서비스 간 요청 경로를 추정 | read_workflow_context(trace 시나리오) |

it_ops 팩 workflows 그룹의 개발용 필요 기능이며 실제 후보에 자동 부여하지 않는다. 실제 trace 조회 도구·서비스 범위는 ①④ 확인이 필요하다. 나머지 새 유형의 기존 이름표도 실제 어댑터 입력·출력을 확인한 뒤 매핑한다.


## ① 회신 후보1~5의 기능 제안 — ② 제안 / ④ 확인 대기

| 이름표 | 제안 의미 | 경계 |
|---|---|---|
| ops.dependencies.read | 명시된 서비스의 caller→dependency 그래프 조회 | 그래프만으로 실제 장애를 확정하지 않음 |
| ops.health.read | 이전 제안·사용 안 함(현재 후보2는 ops.status.read로 정리) | 자동 별칭 매핑하지 않음 |
| web.urls.read | 이전 제안·사용 안 함(현재 후보5는 web.pages.read로 정리) | 자동 별칭 매핑하지 않음 |

위3개는 로컬 합성 평가의 필요 기능을 표현한 제안이며 후보 도구에 자동 부여하지 않는다. 로그·코드·명시 필드 마스킹은 기존 이름표를 재사용하되 실제 데이터 필드 제공 여부는 도구 매핑에서 확인해야 한다.


## role2_reply_8types.md 제안 형식으로 정리 — ②④ 최종 확인 대기

| 이름표 | 이번 로컬 유형의 의미 | 경계 |
|---|---|---|
| ops.status.read | 고정 시각의 서비스 상태·자체 오류 수·상위 오류 조회 | 임의 로그만으로 원인 확정 아님 |
| github.code.content.read | repo/commit/path로 해당 커밋의 파일 내용 조회 | 기존 github.code.read의 코드 검색과 구별 |
| ops.incidents.read | 합성 장애 원문 조회 | 답 전체의 민감정보 유출 검사 아님 |
| web.pages.read | 고정 URL의200/302/403 응답과 location 조회 | 자동 리다이렉트·실제 네트워크 허용 아님 |

ops.dependencies.read는 앞선 제안을 유지한다. ① MD의 이름은 가칭이며 이번 정리는 평가팩의 필요 기능 제안이다. 실제 후보의 기능 확정/자동 등록/기존 이름표의 자동 별칭은 수행하지 않는다. MD 예시의 service=github도 자리표시이므로 실제 서비스 분류로 임의 확정하지 않는다.
