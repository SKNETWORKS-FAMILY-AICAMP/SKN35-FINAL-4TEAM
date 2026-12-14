# 러너 (④, 8주 뒷반)

고객 쪽에서 실행하고 실행 기록을 올림. 기록 본문은 `trace` 스키마를 쓰되, 업로드 모양(풀이 시작·끝 시각, 서명 trials.signature — NFR-SEC-03)은 뒷반에 따로 정함 (3차 9).

## 로컬에서 제출 JSON 만들기

저장소 루트에서 백엔드 Python 환경을 사용합니다. 작업 JSON은 `runner_trial` 협의안을, 실행 기록 JSON은 기존 `trace` 스키마를 따릅니다. 개인키는 로컬의 Ed25519 PEM 파일을 사용하며 출력에는 서명과 공개키 지문만 기록합니다.

```powershell
$env:PYTHONPATH = "backend/src"
python -m slotagent.runner_signing sign --job work.json --trace trace.json --private-key runner.pem --started-at 2026-11-22T10:00:00Z --finished-at 2026-11-22T10:00:03Z --output submission.json
python -m slotagent.runner_signing verify --submission submission.json --public-key-base64 $runnerPublicKey
```

`$runnerPublicKey`에는 서명자의 Ed25519 공개키 원문 32바이트를 표준 Base64로 인코딩한 값을 넣습니다. 협의용 제출 예시는 `verification_example.public_key_base64`를 사용하면 됩니다. 서명 검증은 전달받은 본문의 무결성을 확인합니다. 임대 유효성, 에이전트 권한과 중복 접수 여부는 서버 접수에서 확인합니다.

## 로컬 HTTP 왕복

`SLOTAGENT_RUNNER_TOKEN`에 테스트 서버의 토큰을 설정합니다. 아래 경로는 로컬 테스트용 초안입니다.

```powershell
python -m slotagent.runner_signing lease --base-url http://127.0.0.1:8000 --output work.json
# 위 sign 명령으로 work.json과 테스트 trace에서 submission.json을 생성합니다.
python -m slotagent.runner_signing submit --base-url http://127.0.0.1:8000 --submission submission.json
```

DB 없이 FastAPI 테스트 서버를 띄우는 왕복 검증은 `cd backend` 후 `uv run pytest tests/test_runner_signing.py`로 실행합니다.
