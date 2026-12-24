# 리포트 외부 kind 제거 및 호환성 검증 (2026-12-24 KST)

- 브랜치: `verify/role4-final-polish-1224`, 기준 galaxy `c6b565b939c2f9e78a9cff15691155a60e36e174`. 앞 단계 조회 기간 제한 해제 변경과 함께 로컬 검증.
- DB `sa_reports.kind`, 저장 리포트 내부 계약, 리포트 생성 완료 판단, 최종 분석 선택, 챗봇의 내부 unified 선택 로직 및 기존 평가·권한 로직 유지. DB migration 없음.
- `GET /api/experiments/{id}/results`: `reports`의 각 원소는 `report_id`만 노출하고 `primary_report_id`는 기존 unified 선택 결과 또는 null. legacy IDs는 유지. `GET /api/reports/{id}`: 내부 검증 후 content의 최상위 kind만 제거. MCP `get_results`/`write_report` 역시 리포트 최상위 kind를 제거. evidence 등 다른 의미의 kind는 유지.
- `public_report_content.schema.json` 신설, API 계약/예시/생성된 TS 타입 동기화. 프론트는 primary ID의 목록 포함 여부 및 동일 실험인지 검사. PDF 링크 및 본문 데이터 유지. 구버전 프론트는 새 API와 호환되지 않으므로 백엔드/프론트 동시 배포 필요.

## 검증 결과

- 별도 로컬 임시 PostgreSQL, 기존 migration, mock model 사용 (Neon/실제 유료 LLM 미사용): 209 passed, 1 skipped, 1 deselected (190.41s). 임시 클러스터 정상 종료 및 제거. 먼저 독립 계약 테스트도 30 passed. 전체 저장소 테스트는 아님.
- 실행 파일: test_contracts, test_eng_orch_http, test_mcp_server, test_intake_file_report, test_result_chat, test_slotbot_router, test_slotbot_api, test_eng_completion, test_role4_report_http_e2e, test_report_comparison_table, test_report_followup, test_eng_limits, test_eng_auth, test_chat_audit_db.
- 검증 항목: legacy 보고서만 있는 경우 primary null, unified 존재 시 정확한 ID, 저장된 kind 보존, 외부 응답 kind 제거, 중첩 evidence 종류 유지, 보고서 생성 완료 조건·최종 분석, 챗봇 인용·멀티턴·초안 처리, 실제 생성 PDF, 365일 이전 기록 및 소유권/요금제 제한.
- TS typecheck 및 Ruff, git diff --check 통과. Node mock fetch: primary 선택, 응답에 kind 없음, null/목록 불일치 primary 거절, 다른 실험 report 거절 통과.
- Playwright Chrome + Next webpack, mock API 및 mock 외부 폰트: 개별 4건 모두 ok (일반 비교/그룹 성공률, 외부 MCP 성공률 표시 제한, 챗봇 멀티턴/승인, 시행 근거 권한). 최초 테스트에서 기존 정책/요청 형식과 불일치하는 assertion 두 건 확인 후 테스트만 고침: 외부 MCP 조건에서는 그룹 성공률이 숨겨지며, 챗봇 요청은 request_id를 포함. 재실행은 4개 테스트 개별 ok 후 Windows 개발 서버 종료 단계에서 응답이 정체되어 Ctrl+C로 정리; 전체 Playwright 프로세스 정상 종료 코드는 확보하지 못함. 임시 설정/실패 기록은 상위 tmp/role4-kind-browser-artifacts-1224로 이동.
- 실제 AWS/Neon/라이브 LLM, 프론트 production build 미검증. 변경사항 commit/push/merge 미실시. GitHub 명세 파일 연동은 다음 단계.
