# 정식 Report Build 통합 검증 (2026-12-19)

## 범위와 구현

- 최신 원격 dev/galaxy `54a96fbec4528037c18294c2a25676cb85f4ef7a`에서 별도 검증 브랜치로 기존 Report Build 작업을 통합했다.
- 기존 DB 및 report_content JSON 계약을 유지한다. 신규 보고서를 조립할 때 잠긴 후보 config_snapshot과 record_source를 사용해 HTTP MCP의 자료 변경 가능성, 연습용 stdio 기준, 고객 stdio의 고정 여부 미확인, 가상 쓰기 및 G0 한계를 premises로 기록한다. 기존 생성된 리포트는 소급 변경하지 않는다.
- 화면에서 "평가 전제 및 해석 한계" 섹션을 제공하고 PDF에서 비교 근거보다 앞에 전제를 표시한다. 결과 챗봇은 전체 요약뿐 아니라 성공률·시간 등 지표별 질의에서도 저장된 리포트 전제를 동일하게 표시한다.
- 외부 에이전트 CLI(C안)의 고객 MCP JSONL은 별도의 로컬 규칙 채점 참고 요약으로 조립한다. data_not_frozen은 미판정, 환경 오류와 게이트웨이 밖 도구 사용은 오답과 별도 집계한다. 비용/토큰을 임의로 0으로 채우거나 플랫폼 정식 통계 리포트에 혼합하지 않는다.
- 실시간 자료 채점 정책, CLI 결과의 DB 정식 리포트 통합 및 통계 판정, P-18 다중 에이전트 등록은 이번 변경 대상이 아니다. 팀에서 계약을 확정한 후 별도로 추진한다.

## 검증 결과

| 검증 | 결과 |
|---|---|
| 리포트 환경/출처·PDF 단위 및 CLI 요약 | 14 passed |
| 실제 로컬 HTTP MCP 통합 리포트, 결과 챗봇, File Spec 및 최종 분석 | 5 passed |
| 합성 민감정보 감사 | 2 passed |
| 백엔드 합계 | **21 passed / 0 failed / 0 skipped** |
| 프런트 TypeScript | 통과 (기존 설치본과 package-lock 동일 확인) |
| 브라우저 (모의 API, Chrome 데스크톱/모바일) | 각 1개 통과 표시 (시험 종료 정리 지연으로 프로세스 중단) |

백엔드 시험: test_report_evaluation_environment.py, test_report_record_source.py, test_role4_report_http_e2e.py, test_result_chat.py, test_intake_file_report.py, test_stats_analyze.py::test_final_analysis_builds_one_unified_report, test_role4_runner_privacy_audit.py. 별도 임시 PostgreSQL, 로컬 가짜 MCP 서버 및 모의 모델 사용. 유료 호출 또는 외부 MCP 서비스 재연결 없음.

브라우저 시험은 두 케이스 모두 ok를 확인했으나 개발 서버 종료 정리가 지연되어 시험 프로세스를 중단했다(정상 종료 코드는 확인하지 못함). 브라우저 시험은 최신 API에 맞춰 기존 live-result.spec.ts 모의 comparison-summary/auth 응답을 보완하여 다시 실행했다. 해당 화면에서 평가 환경·한계, 후보별 근거 및 그룹 성공률이 보이는지 확인했다. 실제 운영 서비스 또는 전체 프런트 E2E 시험, 브라우저 화면의 모든 시각적 상태까지 입증하지 않는다.

민감정보 감사의 제한은 docs/roles/role4_runner_privacy_audit_1219.md와 같다. DB 원문 및 로그인 없는 내부 dev 상세 근거는 합성 민감정보 노출 경로로 확인되므로 발표에는 실제 업무 데이터 대신 합성 데이터와 집계 화면을 사용한다.

## 인계

플랫폼/Runner 정식 Report Build의 범위에서 구현·회귀 확인을 완료했다. 리포트는 현재 채점 규칙에 따른 결과이며, 외부 실시간 자료에 대해 후보 성능 우위를 확정하지 않는다. CLI 요약은 별도 참고 출력으로 유지한다.

## 최신 dev 통합 회귀 검증 (12/19 추가)

- 원격 dev `af87a0836fb362bf2135290a6ef8e75b9af4a584`를 검증 브랜치에 병합(`56ac9218`). 기존 원격 galaxy `54a96fbe` 및 dev 변경을 모두 보존하였다.
- 최초 회귀 검증: 137 passed, 1 failed. 최신 근거 조회 API가 항목 점수 계산 시 요구하는 `ending`, 도구 `builtin`·`error` 등의 필드가 합성 단위 테스트 데이터에 없어 발생한 실패였다. 실제 DB 기반 민감정보 검증은 통과했다. 합성 데이터만 최신 구조에 맞추고 import 정렬 및 `zip(strict=True)`를 보완했다. 제품 채점·Runner 계약은 변경하지 않았다.
- 수정 후 전체 회귀 재실행: **138 passed / 0 failed / 0 skipped** (182.55초). 기존 리포트 21개와 Runner HTTP 정책·실행·제출, 외부 API 진단·HTTPS, 등록, 실패 근거·suspects 테스트를 포함한다. 임시 DB와 모의 호출만 사용했다.
- 백엔드 전체 `ruff check .` 통과, 프런트엔드 TypeScript 통과, Next.js production build(정적 페이지 6개) 통과. 빌드 결과 local 실행 및 mock API 기반 Playwright 데스크톱·모바일 **2 passed** (6.4초, 종료 코드 0). 앞선 별도 세션의 loopback 접근 실패 및 서버 종료 지연은 동일 세션의 로컬 서버 실행/정리 방식으로 해결했다.
- 실제 GitHub·Slack·Jira 업무 자료 및 유료 LLM 추가 호출 없음. 공용 DB 변경 없음. 기존 실서비스 검증 결과는 연결 호환성 확인용이며 성능 순위·우위 결론에 사용하지 않는다.
- 새 팀 합의(고객 서버는 확정 실패·보류 건수만 표시, 모델 중계 OFF 외부 에이전트는 순위에서 제외)는 별도 통계/표시 계약 반영과 테스트가 필요한 후속 범위다. 이 회귀 검증이 해당 정책의 제품 구현 완료를 뜻하지 않는다.
