# Runner Login CLI 및 Doctor 수정 검증 (2026-12-21)

- 원격 dev e27606388c4be91b9349ea54b072b7a1e5e4a709, 작업 기준 galaxy b0f2d3820fbadaf31c10594f6f735ea66c1c2271. 별도 checkout verify/runner-login-1221.
- ① 회신 합의: POST /runner/v1/login 요청 connection_code, public_key_base64 / 응답 agent_id, runner_token, key_id; 401 link_code_invalid; 422 invalid_public_key. 실제 서버·마이그레이션·웹 UI는 ① 개발 예정으로 이번 범위 아님.
- Doctor: 임의 GET 제거, 공식 Status API 전까지 SERVER_REACH/RUNNER_AUTH SKIP. 로컬 profile 검사 추가. 기존 --offline 호환.
- Login: 숨김 입력, Ed25519 생성, 공개키와 코드 교환, 응답 키 ID/형식 검증. Windows 현재 사용자 DPAPI 보호 파일, POSIX 사용자 전용 파일 권한(암호화 아님). 원본 서버 origin 고정. --replace 명시적 교체·이전 프로필 보존, 새 키로 이전 outbox 제출 차단. 기존 수동 인증 실행 CLI 유지, --profile로 token을 env에 넣지 않고 API 호출.
- Windows DPAPI 실제 비밀 아닌 테스트 값 roundtrip PASS, 저장 파일 암호화 확인. 운영 토큰/실제 모델/외부 MCP/공용 DB 호출 없음. MockTransport 및 로컬 시험 서버 이용.

## 검증 명령과 결과

학원 PC 기존 Python 3.12 가상환경을 별도 checkout backend에서 사용.
```
python -m ruff check src/slotagent/runner_profiles.py src/slotagent/runner_login.py src/slotagent/runner_doctor.py src/slotagent/runner_execute.py src/slotagent/runner_signing.py src/slotagent/runner_diagnostics.py tests/test_runner_login.py tests/test_runner_doctor.py tests/test_runner_diagnostics.py
python -m pytest tests/test_runner_login.py tests/test_runner_doctor.py tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
```
- Ruff: All checks passed.
- **129 passed in 10.87s**, 실패/skip 없음. 기존 Doctor의 GET 검사 테스트는 새 계약(서버 요청 없음)으로 변경.
- 모의 API 정상/실패·응답 키 ID 검증, 실제 Windows 암호화·재로그인 및 이전 outbox 보존, 저장 실패 복구 안내, 다른 origin 차단, 명시적 token 전달 및 env 미변경, Doctor 네트워크 호출 없음 검증.
- 실제 서버 로그인·인증·Status API 및 전체 프로젝트 테스트는 미수행. POSIX 저장 경로·권한 동작은 Linux 실환경 미검증. 서버 구현 후 임시 DB/다른 PC에서 통합 시험 필요.
