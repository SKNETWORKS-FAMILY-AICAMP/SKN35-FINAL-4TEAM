# Runner Doctor 사전 점검 검증 (2026-12-21)

- 기준 원격 dev: e27606388c4be91b9349ea54b072b7a1e5e4a709 (GitHub 원격 확인); 작업 기준 galaxy 273db361287833d361b37ef63a1635b9d8e4ad42 (오류 메시지 개선). 별도 작업공간에서 verify/runner-doctor-1221 사용.
- 신규 CLI: python -m slotagent.runner_doctor. 기존 Runner 실행 CLI 및 API·큐·서명·DB 계약 변경 없음.
- 검사: 서버 origin, Runner 토큰 형식, Ed25519 PEM 형식, 선택한 provider 키 존재, MCP 설정·환경 참조·실행파일, 인증 없는 HTTP GET 도달성. 실제 모델/MCP 호출·작업 임대·제출·DB 쓰기 없음.
- PASS/FAIL/WARN/SKIP, 종료 코드 0/1/2. 원격 인증 및 공개키 일치는 상태 API 미합의로 SKIP. Docker 이미지·마운트·데몬 및 상대 경로, 실행 인자, 모델 키 유효성은 확인하지 않음.

## 검증 명령 및 결과

학원 PC 기존 Python 3.12 가상환경, 별도 checkout backend:
```
python -m ruff check src/slotagent/runner_doctor.py tests/test_runner_doctor.py src/slotagent/runner_diagnostics.py src/slotagent/runner_execute.py src/slotagent/runner_signing.py tests/test_runner_diagnostics.py
python -m pytest tests/test_runner_doctor.py tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
```
- 신규 Doctor 테스트 31건 + 기존 Runner 회귀 89건 = **120 passed in 16.16s**, 실패/skip 없음.
- Ruff: All checks passed.
- 실제 loopback HTTP 테스트: GET / 1회, Authorization 없음, 404 응답은 도달만 PASS, 인증 SKIP. 별도 모의 HTTP로 3xx/5xx·타임아웃·접속/TLS 오류, 본문 미읽기, 비밀값 미노출 검증.
- CLI 오프라인 실측: 임시 토큰과 키 없이 실행, PASS 1 / FAIL 2 / WARN 0 / SKIP 6, exit 1. 예상된 진단 실패이며 실제 네트워크 호출 없음.
- 최초 신규 테스트의 실패는 Windows MCP 라이브러리가 subprocess.Popen 타입을 참조하는 테스트 mock 충돌과 HTTPX URL 문자열 끝 슬래시 가정 때문이었음. mock의 타입을 보존하고 URL 구조 검증으로 수정 후 최종 전체 통과.
- 공용 DB/실제 모델/외부 MCP/전체 프로젝트 회귀 미수행. login·status API 및 run 자동화는 후속.
