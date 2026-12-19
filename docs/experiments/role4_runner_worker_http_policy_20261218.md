# 2026-12-18 Runner B안 / 플랫폼 워커 HTTP MCP 정책 확인

- 기준: 병합 `8d8e2f1` (`galaxy` `42bfc21` + `dev` `cb3b57c5`, 태민 수정 `da80e690` 포함).
- 정책 구현은 수정하지 않았습니다. B안 `load_runner_mcp_config()`는 local URL 설정을 자체 HTTPS·인증 정책 검사 후 `LocalStdioConfig`로 전달하고, Docker 설정만 `load_stdio()`로 위임합니다. 워커 CLI는 `load_stdio(..., allow_url=False)`를 호출합니다. 따라서 B안의 local URL 처리에 워커 차단이 중복 적용되지 않습니다.
- 검증: 같은 로컬 HTTP MCP 서버와 동일한 서버 설정 파일을 Runner로 열어 인증된 실제 도구 조회(`list_issues`)와 응답 처리 성공. 같은 설정을 실제 워커 CLI subprocess에 주면 시작 단계에서 오류 종료하고 서버 HTTP 요청·호출 수는 늘지 않습니다. 시험용 인증값은 기록·오류에서 노출되지 않습니다.
- 외부 HTTPS 주소 설정은 인증 환경변수 참조가 있는 경우 Runner에서 허용하고 워커에서 거절합니다. 해당 예시 주소는 접속하지 않았습니다. 비보안 외부 HTTP, 인증정보 직접 입력 등 기존 거절 정책도 확인했습니다.
- `test_role4_runner_worker_http_policy.py`, `test_intake_runner_http_mcp.py`, `test_eng_serve.py`: **31 passed**, 실패/제외 0건. 실제 HTTP는 임시 루프백 서버, 모델은 모형이며 외부 서비스 호출 및 요금 발생 없음.
- `test_eng_http_mcp_run.py`: **1 passed**. 임시 DB에서 HTTP MCP 에이전트 등록 → `--stdio` Runner CLI → 세 시행 정상 완료 및 실제 HTTP 도구 호출 3건 → 서명 결과 접수 → 플랫폼 채점·분석·리포트 생성까지 확인. 평가 상태 `done`, 세 시행 `finished/completed`. 시험용 키·서버 URL이 DB 도구 결과와 리포트에 남지 않음을 확인했습니다.
- 합계 **32 passed, 0 failed, 0 skipped**. 공유 dev 병합 전 전체 대상 회귀 검증은 별도로 진행해야 합니다.
