# Runner 오류 메시지 개선 검증 (2026-12-21)

- 기준: 원격 dev e27606388c4be91b9349ea54b072b7a1e5e4a709, galaxy d821fbeeec14b59f653faaac9d16ab117c834d57. 학원 PC에서 내려받은 Git 객체를 전체 bundle로 옮겨 별도 checkout에서 검증.
- 범위: Runner 실행 CLI 오류 코드/해결 안내, 토큰 형식 검사 공통 함수, outbox 오류 분류. 서명/임대/큐/DB/채점/리포트 계약은 변경하지 않음. 표준 오류 메시지는 기존 영어 CLI 기준, 접수 JSON stdout 유지.
- 신규 테스트: 토큰 누락/자리표시자/공백, 개인키 파일/형식, MCP 파일/JSON/구조, outbox 보존, HTTP 오류 코드 허용 목록, 네트워크/타임아웃/TLS 유형 및 비밀값 미노출.
- 실제 모델/고객 서비스/공용 DB 호출 없음. 가짜 모델·모의 HTTP 및 로컬 테스트 서버 사용.

## 검증 명령과 결과

학원 PC 기존 Python 3.12 가상환경을 별도 checkout의 backend에서 호출:

```
python -m ruff check src/slotagent/runner_diagnostics.py src/slotagent/runner_execute.py src/slotagent/runner_signing.py tests/test_runner_diagnostics.py
python -m pytest tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
```

- Ruff: All checks passed.
- pytest: **89 passed in 15.63s**, 실패/skip 없음.
- 전체 프로젝트 회귀/실사용 인증 테스트 수행하지 않음.
- doctor/login 본체는 미구현. 서버 status API는 협의 대기.
