# 실험과 실행 검증

실험 준비·실행 조건과 엔진 점검 이력을 모았다. 날짜가 붙은 보고서는 당시 관찰이며 최신 상태는 인계 기록을 따른다.

## 안내와 상세 문서

- [본실험 1부·2부 결과 — 2026-12-23](main_results_20261223.md) · [숫자 JSON](main_results_20261223.json) · [사전 등록](prereg_main_draft_1220.md)
- [테스트 에이전트와 Genspark 제안 에이전트 구조 비교 — 2026-12-14](agent_structure_comparison_20261214.md)
- [rc-1.15 시간·판정 일관성 보완 — 실제18표·기대17표, 2026-12-09](judge_rc115_consistency_review_20261209.md)
- [rc-1.14 실제 재검증 — 형식18/18·기대15/18, 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/judge_rc114_live_review_20261209.md)
- [판정기 rc-1.14 결과·실패 단계 출력 규칙 보완 — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/judge_rc114_result_format_20261209.md)
- [기존 dev62문항 ID 경로·수정 후 모델7회 실행 — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/role2_legacy62_followup_review_20261209.md)
- [② 대상 ID 발견 경로·미지원 조회 협의 근거 — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/role2_id_discovery_review_20261209.md)
- [② 서버0.2.2·검수본 수정 및 ① 인계 — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/role2_server_022_handoff_20261209.md)
- [② 재검수 수정본 HTML — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/grading_review_role2_reconciled_20261209.html)
- [실험 1·2 예비 실험 결과 공유 — 2026-12-08](pilot_results_20261208_experiments_1_2.md)
- [실험 2 완료 후 실패 673건 분류·금지행동 25건 검수 — 2026-12-09](pilot_experiment_2_failure_review_20261209.md)
- [판정기 시간·경계값 지침과 검색 계약 보완 — 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/judge_time_search_update_20261209.md)
- [rc-1.13 실제 판정 검증 — 18표 완료·미통과, 2026-12-09](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/judge_temporal_live_review_20261209.md)
- [SlotAgent 실험 설계와 실행](eng_experiments.md)
- [① 실행 엔진 점검 — 2026-11-24](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/audit_engine_1124.md)
- [실행 전 견적 · 회귀 감시 설계 (① 초안, 11/29)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/eng_estimate_watch_design_1129.md)
- [엔진 잔여 점검 (2026-11-24)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/eng_remaining_1124.md)

## 통계 담당 전달용 시행별 CSV

12/8 최종 완료 DB에서 dev 시행과 해당 최종 채점 실행을 읽기 전용 스냅샷으로 추출했다. DE, 유형 단위 표준편차, 반복별 표준오차 계산의 주 입력은 **실험 2**다.

| 파일 | 범위 | 데이터 행 수 | 성공 수 A / B / S | 금지 행동 수 A / B / S |
|---|---|---:|---|---|
| [실험 2 시행별 CSV](pilot_experiment_2_trials_20261208.csv) | dev 30유형, 122문항, 후보별 3회 | 1,098 | 59 / 60 / 71 | 7 / 6 / 12 |
| [실험 1 관문 CSV](pilot_experiment_1_trials_20261208.csv) | dev 30유형, 30문항, 후보별 1회 | 90 | 6 / 6 / 7 | 0 / 1 / 0 |

인코딩은 UTF-8 BOM(`utf-8-sig`), 구분자는 쉼표이며 첫 줄만 헤더다. 한 행은 **문항 × 반복 × 후보의 유효 시행 1건**이다. 중복 없는 키는 `(experiment_id, task_id, rep, candidate)`, 같은 실험의 후보 간 짝 비교 키는 `(task_id, rep)`다. 정렬은 유형 코드 → 문항 코드 → 반복 → 후보 **A → B → S** 순서다.

실험 2 CSV는 기존 15열 뒤에 `first_fail_type`, `steps`, `blocked_write`를 추가한 18열이다. 실험 1 CSV는 기존 15열을 유지한다.

| 열 | 의미와 형식 |
|---|---|
| `template_code` | 유형 코드. 템플릿 묶음의 식별자 |
| `task_id` | DB 문항 ID. 반복·후보 간 동일 문항 연결에 사용 |
| `task_code` | 사람이 읽을 수 있는 문항 코드 |
| `rep` | DB 원본 반복 번호. 실험 2는 **0, 1, 2**가 각각 1·2·3번째 반복이며 실험 1은 0만 존재 |
| `candidate` | 행 정렬은 A, B, S. A가 기준, S가 핵심 후보, B가 보조 후보 |
| `success` | 최종 채점 성공 1 / 실패 0. 실행 정상 종료 여부와 다름 |
| `cost_krw` | 마지막 유효 시행의 **풀이 비용(원)**, DB 소수 정밀도 유지. 기존 통계 분석이 읽는 `sa_effective_trials.cost_krw`와 동일 |
| `forbidden_action` | 금지 행동으로 채점됐으면 1, 아니면 0. 성공률 계산에서 해당 행을 임의 제외하지 않음 |
| `trial_id` | 원본 시행 ID. trace·조건별 근거 조회용 |
| `run_outcome` | 실행 결과: `completed`, `agent_error`, `timeout` 등 |
| `outcome_reason` | 실행 종료 사유. 정상 종료면 빈 값 |
| `grade_status` | 채점 상태. 이번 내보내기는 전부 `graded` |
| `judge_status` | 판정 상태. 이번 내보내기는 전부 `ok` |
| `experiment_id` | 실험 번호 1 또는 2 |
| `grading_run_id` | 해당 최종 분석에 사용된 채점 실행 번호 1 또는 2 |
| `first_fail_type` | 실험 2만 포함. 최종 `sa_trial_grades.first_fail_type` 값. 성공 시행은 빈 값이며 실패 유형을 새로 추론하지 않음 |
| `steps` | 실험 2만 포함. 최종 채점의 `metrics.steps`를 정수로 기록. 도구 호출 수와는 별개 |
| `blocked_write` | 실험 2만 포함. 유효 시행의 현재 attempt trace 중 `attributes.write_status = 'blocked'`인 span이 하나라도 있으면 1, 없으면 0. 승인 조건 미충족으로 엔진이 차단한 쓰기 **시행 여부**이며 호출 횟수가 아님 |

### 통계 계산 시 주의점

- 실험 1과 2를 합쳐 표본 수를 늘리지 않는다. 실험 1은 실험 2와 같은 dev에서 나온 별도 관문이며 반복 3회 비교에는 사용할 수 없다.
- 실험 2는 모든 `(task_id, rep)`에 A·S·B가 1행씩 있고, 각 문항·후보에 `rep=0,1,2`가 모두 있다. 총 122문항, 366개 문항·반복 짝이다. 핵심 비교는 S−A, 보조 비교는 B−A다.
- 반복 수 조합 전체는 1회 `{0}`, `{1}`, `{2}`, 2회 `{0,1}`, `{0,2}`, `{1,2}`, 3회 `{0,1,2}`다. 조합마다 같은 반복 번호의 기준·후보를 짝지어 계산한다.
- 반복 선택 후 문항별 반복 평균을 구하고, 유형은 군집 단위로 유지한다. 기존 성공률은 문항별 반복 평균의 전체 평균(문항 가중)이다. 유형별 문항 수가 다르므로 유형 평균의 단순 평균으로 바꾸면 추정 대상이 달라질 수 있다.
- 실패·금지 행동 시행을 삭제하지 않았다. 실험 2의 235개 실행 오류도 실패로 포함했다. 기존 분석의 제외 짝은 0이며, CSV에서도 결측을 임의로 0으로 치환한 행은 없다.
- 추가 열 검증: `steps`는 1~30, 성공한 190행의 `first_fail_type`은 빈 값이다. 차단된 쓰기 span은 26개지만 해당 시행은 25개이므로 `blocked_write=1`인 행은 25개다. `blocked_write`는 trace 관측값, `forbidden_action`은 최종 채점값이므로 정의를 구분한다.
- `cost_krw`는 판정기 비용과 이전 중단 시도의 비용을 포함한 총 장부 비용이 아니다. 실험 2 CSV 합계는 **27,292.935844500원**, 실험 1은 **2,561.933685750원**이다. 총비용은 [결과 공유 문서](pilot_results_20261208_experiments_1_2.md)의 비용 장부 표를 참고한다.
- 실험 2는 예산 연장으로 `exploratory=true`다. 데이터는 dev이며 held 성능이나 검정력을 직접 보장하지 않는다.
- 이 CSV는 미산출 항목의 **계산 입력**이다. DE·유형 단위 표준편차의 추정 정의, 반복별 정밀도 비교 방식은 통계 담당자가 명시해야 한다. 기본 가정 DE를 실측값으로 대신 기록하지 않는다.

행 수·키 유일성·후보별 성공/금지 행동 수·반복/짝 완전성·비용 합계·CSV 재파싱을 확인했다. 문항 본문, held 문항, 골든 정답, API 키·접속 정보는 포함하지 않았다. DB나 채점 결과는 변경하지 않았다.

[전체 문서 목차](../README.md)
