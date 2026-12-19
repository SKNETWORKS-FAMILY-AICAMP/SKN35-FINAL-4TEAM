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

## 평가 MCP 기반 로컬 check

백엔드 Python 환경과 로그인된 Codex CLI로 실행합니다. 먼저 로컬 터미널에서 `codex login`을 실행해 로그인하세요. 외부 에이전트 실행기의 새 환경변수 제한 정책에서는 `OPENAI_API_KEY` 등의 API 키와 DB 주소가 자동 전달되지 않습니다. 환경변수에만 API 키를 설정한 경우 인증에 실패할 수 있습니다. 키를 명령줄 인자로 전달하거나 실행 기록에 남기지 마세요.

합성 배포 조회 과제 한 건에서 **Codex 프로세스 실행, 평가 MCP 조회, 같은 시행의 최종 답 접수**를 순서대로 확인합니다.

```powershell
$env:PYTHONPATH = "backend/src"
python -m slotagent.runner_check check --auto-review
```

`--auto-review`는 비대화형 Codex의 도구 호출에 내장 승인 검토를 사용합니다. 위 명령은 임시 로컬 stdio MCP의 접수 기록을 확인합니다.

태민님 게이트웨이의 로컬 dev 규칙 채점까지 확인하려면, `eng_agent_connect.py`가 포함된 체크아웃(검증 기준 `7d79251`)과 새 결과 파일 경로를 지정합니다.

```powershell
python -m slotagent.runner_check check --auto-review --gateway-root "C:\path\to\taemin-checkout" --output gateway-check.jsonl
```

게이트웨이가 발급한 시행으로 `CONFIG_OVERRIDE_PRECEDENCE-001` 한 건을 실행합니다. 결과 JSONL의 한 시행에서 Codex 종료, MCP 조회, 최종 답 접수, 규칙 채점 결과를 확인합니다.

이미 저장한 단일 시행을 다시 확인할 때는 `python -m slotagent.runner_check inspect gateway-check.jsonl`을 사용합니다. 이 명령은 에이전트를 다시 실행하지 않고 기록을 읽습니다.

게이트웨이에서 답이 접수되지 않은 경우 종료 사유를 먼저 봅니다. 실행 실패·시간 초과·비정상 종료를 구분하고, 종료 사유 없이 제출 기록이 없으면 ‘최종 답 제출 미확인’으로 표시합니다. 게이트웨이의 환경 오류는 채점 실패와 별도로 표시합니다.

답 접수 및 MCP 조회를 확인한 후에는 규칙 채점 통과와 판정 보류를 구분합니다. `rule_undecidable`(조건 확정 불가), `data_not_frozen`(자료 미고정), `truth_judge_required`(판정기 평가 대기)는 오답으로 표시하지 않습니다.

종료 코드: 0은 check 통과, 1은 check 실패/실행 오류, 2는 판정 보류 또는 대기입니다(잘못된 명령 인자도 argparse가 2를 반환하므로 진단 메시지를 함께 확인하세요). 이는 로컬 진단 결과이며 정식 플랫폼 채점·통계·순위는 변경하지 않습니다.
