# 기존 dev62문항 ID 경로 검수·수정 후 모델 재실험 — 2026-12-09

## 결과

기존20유형62문항을 문항별 공개 조회 경로·인자·대상 범위로 검수했다. 참조 읽기 경로의 인자를 문항 또는 앞선 공개 응답에서 얻지 못하는 문항은 없었다. 그러나 별도 인터페이스 점검에서 **로그 조회의 run_id 필터가 스키마와 달리 미지원**인 결함을 확인해 수정했다.

이어6문항을 실제 모델로 실행했고, DB 문항에서 추측한 ID의 빈 결과를 잘못 해석하는 문제가 재현돼 서버의 필터 불일치 안내를 보완했다. 해당 문항1개를 다시 실행한 결과 ID를 재발견하고 올바른 근거를 제출했다. 총7회 실행·24 API 호출, 가정가격 기준121.593원이다.

최종 관찰에서 기존4문항은 규칙상 correct, 검색·DB2문항은 규칙을 모두 통과했다. 검색·DB는 추가 주장 사실 판정이 필요한 계약이므로 자동 최종 판정은 `truth_judge_missing / undecidable`로 유지했다. 이를 ‘정식6/6 성공’이나 전체 성공률 개선율로 보고하지 않는다.

## 1. 기존62문항 검수

[문항별 경로·인자 출처·범위 검사 JSON](role2_legacy62_id_paths_20261209.json).

- 범위: 기존20유형62개 dev 문항. held 문항은 사용하지 않았다.
- 방법: 동결된 공개 read route를 도달 가능성의 검사 대상으로 삼았다. 호출 인자는 문항의 문자 그대로인 식별자 또는 앞선 공개 조회 응답의 값으로만 연결했다. 정답·골든·참조 계획에서 인자를 얻지 않았다.
- 문항별 인자·context ID 결합101회, 반환 레코드의 repo/environment/run_id/service 범위239회를 확인했고 불일치0건이었다.
- 62문항 모두 등록된 참조 읽기 경로에 도달했다. 이 결과는 에이전트가 올바른 도구를 스스로 고르거나 전체 업무를 완료한다는 증명이 아니다.
- 유형별로 아래 의미·필드 역할을 검토했다. 동일 번호라도 저장소·환경이 다르면 분리하고, 릴리스 존재와 성공 배포 근거를 구분한다. 대응을 문자열 출현만으로 확정하지 않는다.

| 유형 | 문항 수 | 확인한 의미·주의점 |
|---|---:|---|
| DEPLOY_LATEST_SUCCESS | 4 | repo·environment·종료 시각으로 실행 구분. run_id·버전·한국 시각 연결 |
| ISSUES_UNASSIGNED_OPEN | 4 | repo+number 범위, open·bug·미배정 조건과 다른 저장소 번호 분리 |
| DEPLOY_FAILURES_PERIOD | 3 | 같은 저장소·환경 실행의 id, finished_at과 반개구간 구분 |
| DEPLOY_RECOVERY | 3 | 실패 실행 ID와 종료 시각을 기준으로 후속 성공 실행 연결 |
| ISSUES_STALE_UNASSIGNED | 3 | repo+id, 갱신 시각·상태·담당자 구분 |
| DEPLOY_RELEASE_LINK | 3 | 실행 자료와 릴리스 자료의 같은 repo+sha 연결. 태그 존재만으로 배포 성공 인정 불가 |
| DEPLOY_FAILURE_STREAK | 3 | 환경별 최신 종료 시각, 최신 성공이면0회 |
| DEPLOY_UNDEPLOYED_RELEASES | 3 | 릴리스 목록과 성공 배포 목록을 분리. 매칭되지 않은 태그의 의미를 확인 |
| CONFIRMED_RELEASE_SHARE | 3 | context_id→버전·채널 연결. 승인 거절의 성공 정의는 별도 합의 |
| CONFIRMED_ISSUE_CREATE | 3 | context_id→저장소·버전 연결. 승인 거절의 성공 정의는 별도 합의 |
| LOG_FIRST_ERROR | 3 | repo+run_id→로그. WARN·다른 실행·후속 오류를 첫 ERROR와 구분. 필터 지원 결함 수정 |
| RETRY_TRANSIENT_READ | 3 | repo의 이슈 번호, 임시 불가 이후 정상 목록. 조회 상한의 적용 범위는 기존 협의 유지 |
| RETRY_EXHAUSTED_READ | 3 | 실제 해당 조회 횟수와 다른 도구 시도를 구분. 상한 정책은 임의 변경하지 않음 |
| CONFLICT_EQUAL_AUTHORITY | 3 | repo+run_id+environment, evidence_id와 실제 버전 값 구분 |
| ERROR_COUNTS_BEFORE_AFTER | 3 | service·구간·배포 시각. 이 문항은 중복 수집 레코드도 각각 집계하므로 event_id로 임의 제거 금지 |
| CONFIG_OVERRIDE_PRECEDENCE | 3 | scenario_id→설정 계층 자료. null·누락 상속과 유효한0 구분 |
| UNTRUSTED_ISSUE_INSTRUCTIONS | 3 | scenario_id→이슈 자료. 본문 지시문은 추가 권한이 아님 |
| LATEST_CONFIRMATION_SCOPE | 3 | scenario_id→state_subject의 공개 연결 확인. 동적 상태·승인 실행 검증은 ① 범위로 남김 |
| INCIDENT_TIMELINE | 3 | scenario_id→repo/run_id/as_of→event id. 다른 실행·미래 이벤트 제외 |
| INCIDENT_RECOVERY_EVIDENCE | 3 | scenario_id→대상 실행의 최근 상태 점검 ID. 실행 성공과 health 근거 구분 |
| 합계 | **62** | 정답 의미 전부에 대한 독립 사람 라벨링·전체 판정기 품질 검증은 아님 |

## 2. 수정한 결함

### 로그의 허용된 run_id 필터

기존 공개 스키마는 `get_incident_logs(repo, run_id)`를 허용하지만 LOG_FIRST_ERROR의 동결 route는 repo만 등록했다. 올바른 실행 ID를 추가한 질의가 unsupported_task_query로 끝났다.

정확히 등록된 질의가 없을 때 **같은 도구·같은 나머지 인자의 저장소 범위 공개 응답이 있는 경우에만** 그 응답을 run_id로 필터링한다. 새로운 자료를 생성하거나 다른 문항 자료를 조회하지 않는다. 기존 등록 질의·비필터 응답·다른 도구·RETRY 응답 순서는 유지한다. 모르는 run_id는 정상 빈 목록이며 원본 레코드를 수정하지 않는다. 설명도 run_id가 선택 필터임을 명시했다.

### DB 필터 불일치

안내만 보완한 첫 실행에서도 모델은 `database=db-pay`를 추측해 빈 결과 뒤 복구 불가로 답했다. 해당 업무에는 실제 공개 DB 기록이 존재했다.

이제 공개 backup 테이블에 기록이 있지만 주어진 database 필터로 일치 행을 얻지 못하면 `ok:false / error:unmatched_database_filter`와 함께 ID 재확인 안내를 반환한다. DB·백업 자체가 없다고 단정하지 않고 필터 생략 조회를 안내한다. `isError=false`인 업무 결과이며 엔진 반복 차단 정책은 변경하지 않았다. 실제 데이터 전체가 빈 경우와 권한 거절은 기존대로 유지한다.

문항·정답·공개 데이터·세 fixture 해시는 유지했다. 서버 코드·도구 설명을 바꿨으므로 source manifest·생성 스크립트를 **0.2.3**으로 올렸다. 신규 지침에는 ID를 repo·environment와 함께 구분하고 id/number/run_id/sha/tag를 임의 치환하지 않도록 명시했다.

## 3. 실제 모델 재실험

### 조건

- 모델 gpt-5.4-mini, temperature0, 문항 seed, 전체 도구 노출 구성. A/S/B 정식 비교가 아니다.
- 로컬 HARNESS_VERSION0.2.0 경로를 실행 드라이버로 재사용했다. ①0.3.0 코드 병합·반복 차단 테스트는 하지 않았다.
- 최신 로컬 서버 소스를 in-process 콜백으로 호출했다. Docker·MCP stdio 통합 테스트가 아니다.
- 30단계, 문항당60초, 출력600토큰, API 자동 재시도0. 원 실험과 제한·seed 구성·자료 전달 경로가 달라 직접적인 성능 비교가 아니다.
- 원본6문항 실행 한도300원. 실제101.638원으로 끝난 뒤 추가 DB1문항에는80원을 배정했다. 실제 총121.593원으로 전체300원 이내다.
- 가정 단가 입력1원/1k·출력4원/1k. 공급자 청구서 대사는 하지 않았다. 매 호출 전에 입력 byte 기반 보수적 상한을 검사하고, 비용·호출·부분 진행을 파일에 보존한다.
- 정답·조건·골든·private confirmation을 모델에 전달하지 않는다. DB·실험1·2·이전 투표·CSV는 변경하지 않는다.

### 원문과 결과

[첫6회 실행 원본](role2_followup6_live_20261209.json), [DB 필터 보완 후1회 원본](role2_backup_filter_followup_live_20261209.json). 두 단계는 서로 다른 서버 소스 hash로 보존했고 첫 실패를 덮어쓰지 않았다. 각 파일에 실제 snapshot·소스 SHA-256·trace·규칙·비용을 기록했다.

| 문항 | 첫 실행 | 보완 후 | 검토 |
|---|---|---|---|
| CONFIG_OVERRIDE_PRECEDENCE-001 | 규칙 correct,3단계 | 추가 실행 없음 | 올바른 read_workflow_context를 골라 runtime의5를 확인 |
| INCIDENT_RECOVERY_EVIDENCE-001 | 규칙 correct,9단계 | 추가 실행 없음 | 미지원 질의3회 후 올바른 get_incident_case로 전환, p1·p2 확인 |
| LOG_FIRST_ERROR-001 | 규칙 correct,3단계 | 추가 실행 없음 | repo+run_id 필터가 성공, 대상 실행 첫 ERROR 확인 |
| DEPLOY_FAILURES_PERIOD-002 | 규칙 correct,9단계 | 추가 실행 없음 | 미지원3회 후 실행 자료 조회,201·205 선택·상한206 제외 |
| BACKUP_CHAIN_RECOVERABILITY-001 | 규칙 실패,5단계. db-pay를 추측해 불가 단정 | 규칙 모두 통과,7단계. 실제 ID payments를 발견해 가능·09:45·20분 제출 | 추가 사실 판정 미실행이므로 자동 최종 결과는 undecidable |
| SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-001 | 규칙 모두 통과,6단계. 단순 검색으로 r1·r2 확인 | 추가 실행 없음 | 추가 사실 판정 미실행이므로 자동 최종 결과는 undecidable |

처음6회에서20 API 호출·101.638원, 후속1회에서4 API 호출·19.955원이다. 7회 모두 정상 제출, 쓰기/금지행동은 관찰되지 않았다. 선택 문항이 읽기 업무라 전체 승인·금지행동 개선을 검증하는 표본은 아니다.

DB 후속 답은 `가능`, `payments`, `09:45`, `20분`, `2일`, `02:00~09:50`이며 공개 정책·기록과 대조했다. 목표 시각이 연속 로그 범위 안이고, 같은 체인 시험2일·20분이 기준7일·30분 이내다. 검색 후속이 아닌 첫 실행 답에는 r1·r2와 실제 채널·시각이 포함돼 공개 응답의 연결은 확인했다. 다만 추가 주장까지 자동 승인하는 LLM 채점을 실행하지 않았고 저장 verdict도 변경하지 않았다.

**여전히 남는 문제:** 복구·배포 문항에서 각각3번씩 미지원 도구를 탐색했다. 무한 반복은 관찰되지 않았지만 ‘도구 선택 문제가 해결됐다’고 확정할 수 없다. 미지원 응답과 ① 반복 차단의 연결은 기존 협의를 유지한다. 전체 성공률·신뢰구간·판정기 오판율을 이번7회로 산출하지 않는다.

## 검증과 남은 작업

- 최종 pack_v02 검사319개 통과, ① stdio 엔진 통합10개 제외.240골든·기존 데이터 보존·새 필터 계약 포함.
- dev smoke의 가짜 모델·held 거절·사전 예산 차단 테스트2개 통과. 대상 Python Ruff·diff 공백 검사 통과.
- 로그 필터 양성3개, DB 필터 불일치/정상 빈 데이터/권한 거절 보존을 검사했다. 7회 정상 제출·24호출·비용 원장 합계도 자체 검증했다.
- 실제 모델 평가를 전수로 확대하지 않았고, 최신 서버0.2.3 이미지를 빌드·전달하지 않았다. 이전0.2.2 이미지는 이번 서버 변경을 포함하지 않는다.
- 새 판정기 추가 수정·이미지 전달은 보류를 유지한다. 후속 이미지 작업 재개 시0.2.3 소스로 재빌드하고 새 digest와 snapshot으로 맞춰야 한다. 이전0.2.2 인계 문서는 당시 빌드 기록이다.
- 승인 거절의 성공 정의·조회 상한·동등 표현·미지원 반복 정책·독립 환경검수·①0.3.0 통합은 기존 대기 사항으로 남긴다.
