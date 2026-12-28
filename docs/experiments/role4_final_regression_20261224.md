# 12/24 최종 회귀 검증 — 조회 기간·리포트 kind·GitHub 명세

- 기준 galaxy `c6b565b939c2f9e78a9cff15691155a60e36e174`; 원격 dev `e9193b479ff0a194d3c907034581b09291a7f235`는 galaxy 조상(1커밋 뒤). GitHub 연결 도구로 최신 상태 재확인. 일반 Git CLI 원격 조회는 DNS 오류.
- Python 3.12.13 / pytest 9.2.0, 독립 임시 로컬 PostgreSQL 및 전체 migration, mock LLM/GitHub. 운영 Neon 및 유료 LLM 미사용. **284 passed, 1 skipped, 1 deselected (184.73s)**; 임시 DB 종료·정리 확인.
- 테스트 파일: test_github_spec, test_register_agent, test_intake_api_registration, test_contracts, test_eng_orch_http, test_mcp_server, test_intake_file_report, test_result_chat, test_slotbot_router, test_slotbot_api, test_eng_completion, test_role4_report_http_e2e, test_report_comparison_table, test_report_followup, test_eng_limits, test_eng_auth, test_chat_audit_db, test_eng_api. 실제 GitHub/실제 LLM 등 라이브 검증은 제외.
- 화면: 실제 Chrome + Next webpack, mock API/외부 폰트. 9개 개별 테스트 all ok: 로컬 JSON/YAML 등록 2개, GitHub JSON/YAML/YML 3개, 결과 표시 2개, 챗봇 멀티턴/승인 1개, 시행 근거 권한 1개. Windows 개발 서버 종료 정체 후 Ctrl+C로 정리(Playwright 전체 프로세스 정상 종료 코드 없음). 임시 설정 및 결과는 작업공간 상위 tmp/role4-final-regression-artifacts-1224로 분리.
- TypeScript typecheck, 변경 Python Ruff, git diff --check 통과. 추가 행 일반 토큰/개인키 패턴 검사 0건(완전한 비밀 탐지 아님).
- DB 컬럼과 기존 권한·평가 로직 유지. DB migration 없음. 실제 AWS 배포/실제 GitHub Contents API 호출 및 프론트 production build는 미검증. 공개 GitHub만 지원하고 비공개 OAuth는 발표 이후.
- 배포 시 API kind 계약 변경과 프론트 primary_report_id 사용을 함께 반영해야 함. 팀 계약 검토 및 AWS 재배포 후 실연 필요.
