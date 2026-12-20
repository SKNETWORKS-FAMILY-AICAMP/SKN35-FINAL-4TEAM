# Runner 두 PC 검증 준비 (2026-12-20 KST)

## 범위

- `galaxy` 기준 `5058a54c75f782447d2eaee67f0dc61fd65ac1ea`, 작업 브랜치 `verify/runner-https-1220`.
- GitHub compare에서 원격 `galaxy`는 기준과 동일, 원격 `dev`는 3커밋 앞서며 변경 파일은 평가팩/관련 테스트·문서·스크립트임을 확인했다. 직접 fetch는 DNS 실패하여 dev 병합은 미완료다.
- `runner_signing.request_local`의 요청 주소에 HTTPS origin을 추가한다. HTTP는 기존 127.0.0.1만 허용하고 TLS 검증, proxy 환경 무시, 리다이렉트 차단을 유지한다. URL 원문 경로·자격증명·쿼리·fragment·잘못된 포트를 거절한다. 예외 메시지에 입력 주소를 포함하지 않는다.
- 임대/갱신 timeout은 기존 5초, 서명 제출은 연결/풀 5초 및 읽기/쓰기 30초를 적용한다. 실제 큰 Trace 제출에서 30초가 충분한지는 미확인이다. 서명, 임대, 만료와 outbox 계약은 변경하지 않는다.
- 별도 검증 체크아웃을 사용했다. 기존 Guide RAG 작업의 미커밋 파일은 건드리지 않았다.

## 자동검증 결과

- Python 3.12.13, 기존 로컬 테스트 venv 재사용.
- `pytest -q tests/test_runner_signing.py -p no:cacheprovider`: 36개 통과. HTTPS 요청은 mock transport로 검증했으며 실제 원격 TLS 연결은 미검증. 기존 HTTP round-trip은 실제 loopback 서버로 검증했다.
- `pytest -o addopts='' -q tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_submit.py tests/test_report_record_source.py tests/test_report_evaluation_environment.py -p no:cacheprovider`: 62 passed, 2 failed. 두 실패는 `scripts/eng_agent_connect.py` 미구체화에 따른 ModuleNotFoundError; DNS 오류로 누락 blob 복원 실패.
- 더 넓은 Runner/HTTP MCP/Report 통합 테스트는 누락 스크립트(`eng_agent_connect`, `eng_make_suspects`)로 수집 오류 5개. DB 포함 재시도는 장시간 대기하여 종료했다. 전체 회귀 통과로 간주하지 않는다.
- 변경 Python 파일 3개 Ruff 통과, git diff --check 통과.
- 실모델·공용 DB·외부 MCP 호출은 하지 않았다.

## 12/21 공동 검증

1. 최신 dev를 fetch하여 Runner 변경을 반영하고 두 PC에서 같은 커밋 및 HARNESS_VERSION을 사용한다. 누락 파일을 포함한 완전한 체크아웃에서 위 회귀 테스트를 재실행한다.
2. 서버 PC: API·채점 워커를 시작한다. HTTPS 주소가 준비되어 있으면 신뢰할 수 있는 인증서를 사용한다. 없으면 승인된 SSH 터널로 loopback 연결한다(`runner/EXECUTION.md`).
3. Runner PC: 정상 등록된 에이전트의 Runner 토큰, 개인키, 모델 API 키 및 검증된 원격 MCP 읽기 전용 설정을 안전하게 넣는다. 비밀을 공유 채널에 올리지 않는다.
4. 테스트 문항 1개를 등록/실행하고 Runner 작업 수신 → 실행 → Ed25519 서명 → 제출 receipt → 서버 채점 → 최종 리포트 순으로 확인한다. `No work available`은 성공한 평가가 아님에 유의한다.
5. 실패 시 outbox를 보존하고 원인을 기록한다. 제출 receipt와 trial id 일치, 중복 실행 없음, 보고서 보류/실패 표시 정책을 확인한다. 실제 TLS 및 두 PC 통신, 큰 Trace timeout은 별도 검증 항목이다.

`test_space` 및 실제 쓰기 동작 검증은 공동 합의 전 범위에 넣지 않는다.

## 후속 회귀 재검증 (2026-12-20 KST)

- GitHub 커넥터에서 원격 dev `ce0b424f267644d434381c5749242dcf2750b962` 확인. 기준 `5058a54c`의 후손이며 변경 파일은 평가팩·관련 테스트·문서·스크립트로 Runner 제품 코드/회귀 파일 변경과 겹치지 않는다. 로컬 fetch는 여전히 DNS 실패했다.
- 누락된 `scripts/eng_agent_connect.py`, `eng_agent_runner.py`, `eng_make_suspects.py`, `run_pilot_1205.py`는 GitHub로부터 원본 blob을 복원하고 SHA를 대조했다. 기존 체크아웃에서 동일 해시인 평가팩 `pack.json` 및 `frontend/public/examples/agent-spec.json`도 복원했다. 복원 파일은 변경 커밋에 포함하지 않는다.
- `pytest -o addopts='' -q tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_submit.py tests/test_intake_runner_http_mcp.py tests/test_eng_http_mcp.py tests/test_role4_runner_worker_http_policy.py tests/test_report_record_source.py tests/test_report_evaluation_environment.py -p no:cacheprovider`: **106 passed in 35.71s**. 이전 누락 파일 오류는 이 범위에서 해소됨.
- `tests/test_intake_runner_postgres.py`, `test_intake_runner_platform.py`, `test_role4_runner_privacy_audit.py`, `test_role4_report_http_e2e.py`: 5개 수집 완료, 임시 PostgreSQL 첫 시험에서 장시간 대기하여 중단. Docker API 접근 권한도 없어 대체 임시 DB를 시작하지 못했다. 공용 DB는 사용하지 않았다. 해당 5개는 미검증이며 내일 임시 DB에서 재실행한다.
- 원격 반영 시도: 최신 dev tree 위에 변경 파일만 반영하려 했으나 GitHub 커넥터의 Git blob 쓰기 요청이 HTTP 403(`Resource not accessible by integration`)으로 거절됐다. 원격 dev/galaxy ref는 변경하지 않았다. 직접 Git 통신이 가능한 환경에서 fetch → dev/galaxy의 변경 병합 → 임시 DB 회귀 → fast-forward push를 재시도해야 한다. 로컬 임시 브랜치와 커밋을 보존한다.
