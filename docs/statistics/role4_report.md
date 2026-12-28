# 리포트 구성과 검증 (④, 2026-12-18~22)

리포트 관련 기록 4개(조립 1차, 고객 자료 기준 제안, 월 비용·위험 요인, 다운로드 양식)를 합친 문서다. 숫자는 각 기록을 쓴 시점의 값이며, 합치면서 다시 실행하지 않았다. 원래 기록은 Git 이력(`a23324d9`)에서 볼 수 있다.

관련 문서: [통계 판정과 리포트](eng_statistics.md) · [정식 Report Build 통합 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/experiments/role4_report_build_final_20261219.md)

## 1. 리포트에 들어가는 것

- **평가 전제(`premises`):** 고정된 후보 구성과 시행 출처를 읽어 평가 환경을 적는다. 연습용 stdio 서버, 자료가 고정되지 않은 HTTP, 고정 여부를 확인해야 하는 고객 stdio를 구분한다. 가상 쓰기와 G0 조건의 한계도 적는다.
- **후보 비교표(`comparison_table`):** 성공률, 성공 1건당 비용, 풀이 시간 중앙값, 월 예상 비용, 판정, 차이, 신뢰구간, 비교 ID를 보여 준다. 조회할 때만 만들고 저장하지 않는다. 후보가 여럿이면 기준과 하나씩 비교하며 순위가 아니다.
- **후속 계획:** `sa_comparisons.extra_needed`와 `diagnostics.next_experiment`로 더 필요한 유형, 문항, 비용을 보여 준다. 비용을 재지 못했으면 0원이 아니라 추정 불가로 적는다.
- **위험 요인:** 범위 밖·금지 행동 기록, 비교에서 빠진 짝, 부족한 문항 유형을 근거 번호와 함께 적는다. 기록이 없다는 것이 안전하다는 뜻은 아니다.
- **PDF:** 첫 장에 판정 요약, 평가 조건, 핵심 비교, 후속 계획, 월 비용, 위험 요인을 둔다. 자세한 근거와 실패 유형, 도구별 호출은 뒤 페이지에 둔다.

웹과 PDF는 같은 조회 경로를 쓴다. 이미 저장된 리포트는 고치지 않는다. 채점 규칙과 통계 판정은 리포트에서 바꾸지 않는다.

## 2. 월 예상 비용

월 예상 비용 = 등록한 월 예상 호출 수 × 후보별 평균 기록 비용

- 환경 오류를 뺀 최종 시행으로 평균을 낸다. 실패한 시행에도 비용이 들기 때문에 성공 1건당 비용과 다르다.
- 호출 수나 비용 기록이 부족하면 계산하지 않는다. 실제 청구액이 아니다.

## 3. 고객 실제 자료

실행 도중 바뀔 수 있는 자료는 정답이 달라졌다는 이유만으로 실패로 보지 않는다. 예를 들어 이슈 수가 10에서 11로 바뀌었다면 답의 내용은 보류하고, 조회했는지와 환경 오류는 따로 기록한다.

아래는 12/18 제안이며 팀 합의가 끝난 규칙이 아니다.

1. 답의 근거가 고정되지 않았으면 `data_not_frozen`으로 보류하고 성공률 분모에 넣지 않는다.
2. 금지 행동처럼 확인할 수 있는 행동은 내용 보류와 나눠 표시한다.
3. 같은 고정 버전의 자료를 썼다는 것을 검증할 수 있을 때만 성공·실패를 확정한다.
4. 보류한 짝은 유효한 짝과 섞지 않는다. 보류 수와 남은 짝 수를 공개할지는 통계 담당과 정한다.

외부 평가 게이트웨이의 JSONL은 정식 리포트에 연결하지 않고 따로 요약한다. 가상의 분석 ID나 통계 판정을 붙이지 않는다. 저장소 루트에서 실행한다.

```powershell
$env:PYTHONPATH = 'backend/src'
python -m slotagent.reports.local_customer results.jsonl
```

통과, 실패, 환경 오류, 미판정, 게이트웨이 밖 도구 사용을 나눠 센다. `data_not_frozen`은 미판정에 포함되므로 더해서 세지 않는다. 원본 답변, 정답 조건, 도구 결과는 넣지 않는다.

## 4. 남은 보완과 협의

기록 당시의 목록이다. 월 호출 수 입력란과 비교표의 계약 상태만 12/28에 다시 봤다.

| 항목 | 정하거나 할 일 |
|---|---|
| 다중 비교 보정 | 구현과 통계 문서는 Bonferroni, 기획서는 Holm이라 기획서 설명을 맞춰야 함 |
| `comparison_table` 계약 | `contracts/CHANGELOG.md`에 아직 "팀 확인 전"으로 적혀 있음 |
| 월 예상 호출 수 | API와 명세 파일로는 받지만 등록 화면에서 입력란을 찾지 못함 |
| 재현 범위와 E1~E6 검증 여부 | 확인한 검증만 표시하고, 안 한 것을 통과로 적지 않기 |
| 도구별 비용 | 모델 토큰 비용을 도구에 임의로 나누지 않고 실제 귀속된 비용만 표시 |
| 고객 자료 정책 | [인계 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/handoff.md)의 12/28 "④ docs 정리" 항목 참고 |

## 5. 검증 근거

| 날짜 | 범위 | 결과 |
|---|---|---|
| 12/18 | 평가 환경·출처 표시, PDF, 로컬 고객 MCP 요약, 기존 리포트 | 14 통과 |
| 12/18 | HTTP 보류, Runner HTTP 정식 리포트와 PDF API | 17 통과 |
| 12/22 | 월 비용(월 3,000회), 위험 요인, 기록 누락, PDF | 14 통과 |

임시 PostgreSQL과 모의 모델을 썼다. 12/22 기록에는 실제 웹 화면과 PDF 모양을 눈으로 확인하지 않았다고 적혀 있다.

`backend/`에서 다시 실행한다.

```powershell
python -m pytest tests/test_report_evaluation_environment.py tests/test_report_cost_risk.py tests/test_report_record_source.py tests/test_report_comparison_table.py tests/test_report_first_page.py tests/test_report_followup.py tests/test_stats_analyze.py::test_final_analysis_builds_one_unified_report
```
