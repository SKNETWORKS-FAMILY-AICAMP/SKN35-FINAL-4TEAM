# Runner 실행 연결

## 고객 Codex CLI 시험판 (계약 초안 protocol 1)

기존 `login → doctor → run`과 서명 제출 큐는 그대로 유지합니다. 아래는
별도의 `cli` 명령으로, 서버의 `/runner/v1/cli/{agent,start,heartbeat,finish}`
가 준비된 뒤에만 연결됩니다. 서버 계약·마이그레이션·채점/통계는 이 변경에 포함되지 않습니다.

```powershell
# 백엔드 폴더, PYTHONPATH=src. 실제 모델 호출 없이 설정만 검사.
uv run python -m slotagent.runner cli --base-url https://slotagent.example --codex "C:\path\to\codex.exe"
# 서버 연동 후, 독립적으로 격리된 승인된 시험 환경에서만 실행.
uv run python -m slotagent.runner login --base-url https://slotagent.example --profile cli-demo
uv run python -m slotagent.runner cli --base-url https://slotagent.example --profile cli-demo --pilot-isolated --max-jobs 1 --once
```

- `--codex` 생략 시 PATH 또는 지원되는 Windows/npm 설치 경로에서 네이티브 실행 파일을 찾습니다. `.cmd`는 셸로 실행하지 않습니다. `--codex-profile`은 Codex 설정 프로필과 동일해야 합니다.
- 설정 검사는 합성 MCP 환경에서 확인한 개별 `enabled=false` 재정의 방식입니다. 모든 구성 MCP를 열거해 비활성화하고, 예약 이름의 평가 MCP 하나만 활성화됐는지 다시 검사합니다. 이름 충돌·모르는 형식·검사 실패 시 실행하지 않습니다. 고객 설정 파일을 고치지 않습니다.
- 기본 명령은 preflight만 하며 서버 등록이나 작업 실행을 하지 않습니다. `--pilot-isolated`는 별도로 격리한 시험 환경에 대한 실행자 확인이지, 격리를 기술적으로 증명하는 기능이 아닙니다. 고객 설정의 hooks/plugins 일부를 거절하며 read-only/never 옵션을 사용하나 외부 도구·네트워크·간접 실행 전체 차단은 미검증입니다. 외부 고객 서비스에는 열지 않습니다.
- 실행하며 15초마다 heartbeat를 전송하고, 404 또는 연결 실패 시 중단합니다. 시간 초과/비정상 종료를 보고합니다. finish는 동일 본문으로 제한 재시도하며, 미확인 시 다음 작업을 받지 않습니다. 프로세스가 종료된 뒤 남은 자식 프로세스 및 crash 시 durable 제출 복구는 추가 검증이 필요합니다.
- 설정 해시는 명령 틀·버전·선택된 모델 환경변수 이름·민감 필드를 제거한 TOML과 사용자 지시문 파일 해시입니다. 비활성 고객 MCP 설정은 이름만 포함합니다. 관리 정책·플러그인·임의 위치의 파일까지 완전하게 증명하지 않습니다. 원본 설정·실행 경로·인증 값은 서버에 보내지 않습니다.
- `models`는 확인하지 못하면 `[]`, 사용량은 Codex `turn.completed` 이벤트에서 확인한 입력·출력 토큰만 사용하고 미수집은 `null`로 전송합니다. 평가 MCP 토큰은 동일 서버 origin에 한해 자식 환경 변수로 전달하며 인자나 로그에 출력하지 않습니다. 비용은 계산하지 않습니다.

현재 정식 서버 연동 전의 참고용 시험판입니다. 실제 gateway API의 상태·응답, 버전 없는 agent 인증, 단일 후보 결과 및 보류·끊김 집계는 팀 계약 확정 후 추가 통합 및 검증해야 합니다.

12/28 검증 기준: dev `3541b1ee`, Windows Python 3.12.13, 신규 CLI·기존 Runner(HTTP/서명/MCP 포함)·리포트 출처 테스트 243건 통과, Ruff 통과. 설치된 Codex `0.167.0-alpha.3.2`의 가상 사용자/프로필 MCP preflight 통과. 모의 HTTP 서버와 로컬 합성 자식 프로세스로 확인했으며 실제 고객 MCP·운영 DB·LLM·AWS gateway 실행은 하지 않았습니다.

`slotagent.runner_execute`는 플랫폼의 정식 Runner 큐에서 작업을 받아 기존 실행 엔진을 호출하고 Ed25519 서명본을 제출합니다.

## 시작과 인증

로컬 PostgreSQL에 마이그레이션 0015와 0016을 적용합니다. 백엔드 폴더에서 `DATABASE_URL`, `PYTHONPATH=src`를 설정하고 기본 API를 실행합니다.

```powershell
uv run uvicorn --factory slotagent.api.eng_app:create_app --host 127.0.0.1 --port 8000
```

운영자는 Runner로 등록한 에이전트의 ID와 Ed25519 원시 공개키 32바이트를 Base64로 인코딩한 값을 사용해 토큰을 발급합니다. DB에는 토큰의 SHA-256 해시와 공개키를 저장합니다. 다시 발급하면 기존 토큰이 무효화됩니다. 출력된 토큰은 Runner 환경 변수로 전달합니다.

```powershell
uv run python -m slotagent.intake.runner_credentials issue <agent_id> <public_key_base64>
uv run python -m slotagent.intake.runner_credentials revoke <agent_id>
```

플랫폼의 `POST /api/experiments/{id}/run`으로 실험을 시작하면 Runner 에이전트의 시행이 `runner_trial` 큐에 들어갑니다. 풀이를 처리하려면 해당 에이전트의 Runner가 필요하고, 채점·통계·리포트는 기존 워커가 처리합니다.

## 임대와 제출

Bearer 인증은 등록된 에이전트와 공개키를 확인합니다. `POST /runner/v1/lease`는 요청의 `harness_version`이 플랫폼 버전과 같을 때 작업을 배정합니다. 버전이 다르면 `409 runner_version_mismatch`를 반환하며 큐와 시도 횟수는 그대로 유지합니다. 배정할 작업이 없으면 204입니다. 통합 검증에서는 플랫폼과 Runner를 같은 커밋에서 실행합니다.

| 필드 | 내용 |
| --- | --- |
| `task.prompt`, `task.seed`, `task.rep` | 문항, 원본 시드, 0부터 시작하는 반복 번호. Runner는 `trial_seed(seed, rep)`를 사용 |
| `prereg` | 최상위 사전 등록 규칙 |
| `task.price` | 배정 시 후보 모델의 가격표에 있는 `in_per_1k_krw`, `out_per_1k_krw`. 플랫폼은 해당 `setting_id`를 보관 |
| `task.prices` | 역할별 모델이 있을 때만. `{모델 이름: 가격}`, 기본 모델 포함. 플랫폼은 제출받을 때 배정 시각의 가격표로 다시 계산하고, 역할과 모델 이름이 배정과 다르면 거절 |
| `lease.lease_attempt` | 배정 직후 `sa_jobs.attempts` 값 |
| `trial.attempt` | 시행 시도 번호. 제출 시 `trace.attempt`와 대조 |
| `task.confirmation`, `task.write_scenario` | 로컬 실행기가 지원하는 선택 입력. 전달 여부와 범위는 서버 연동 시 확인 |

`POST /runner/v1/renew`에 `job_id`와 `lease_id`를 보내면 해당 에이전트의 활성 임대를 연장합니다. 성공은 204, 다른 에이전트의 임대는 404, 만료는 410입니다.

제출은 서명과 배정을 검증합니다. 같은 서명본을 다시 보내면 임대 만료 후에도 같은 `receipt_id`와 `trial_id`를 반환합니다. 같은 시행·시도의 다른 제출은 409, 만료된 임대의 최초 제출은 410입니다. 최초 접수 트랜잭션은 Trace와 비용, 시행 결과 및 접수 기록을 저장하고 환경 오류는 재실행을 예약한 뒤 채점 조건을 확인하고 큐 작업을 완료합니다.

첫 제출의 서명된 `harness_version`은 배정 때 기록한 시행 버전과 일치해야 합니다. 버전이 다르면 `409 runner_version_mismatch`를 반환하고 결과 저장 없이 임대가 만료되기를 기다립니다. 실행 CLI는 이 응답을 받은 outbox를 `.version-mismatch`가 붙은 별도 파일로 옮겨 다음 실행에서 새 작업을 받을 수 있게 합니다.

## 실행

백엔드 환경에서 `PYTHONPATH=src`를 설정합니다. 서버와 합의한 토큰은 `SLOTAGENT_RUNNER_TOKEN` 환경 변수로 전달합니다. 실제 모델을 사용하므로 호출 비용이 발생할 수 있습니다.

```powershell
$env:PYTHONPATH = "src"
python -m slotagent.runner_execute --base-url http://127.0.0.1:8000 --private-key runner.pem --outbox submission-001.json --mcp-config servers.json
```

### 다른 PC에서 실행 (서버 연결)

- `--base-url`은 HTTPS origin(호스트와 선택적 포트) 또는 `http://127.0.0.1`만 허용합니다. 경로(`/` 제외), URL 내 인증정보, 쿼리, fragment 및 리다이렉트는 허용하지 않습니다.
- HTTPS는 신뢰할 수 있는 인증서와 호스트 이름 검증이 필요합니다. 인증서 검증을 끄지 않습니다. HTTP LAN 주소를 직접 사용하지 않습니다.
- 작업 수신·임대 연장 요청은 5초, 제출 요청은 연결·풀 5초 및 읽기·쓰기 30초의 제한을 적용합니다. 제출 실패 시 기존 outbox를 보존하고 동일 서명 제출을 재시도합니다.
- 서버와 Runner는 같은 커밋/엔진 버전으로 맞추고, Runner 토큰·개인키·모델 API 키·MCP 자격증명은 각 PC에서 안전하게 설정합니다. 메신저나 Git에 올리지 않습니다.

HTTPS 서버 주소가 준비되지 않았다면, 승인된 SSH 접속이 가능한 서버 PC에 API/채점 워커를 실행하고 Runner PC에서 아래 터널을 유지합니다(SSH 서버 및 접속 권한 필요).

```powershell
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 <account>@<server-pc>
```

Runner PC에서 새로운 터미널을 열고 위의 `http://127.0.0.1:8000` 실행 명령으로 문항 1개의 작업 수신 → 실행 → 서명 제출 → 채점 → 리포트를 확인합니다. 터널 연결을 사용하기 전에 Runner PC의 8000 포트가 비어 있는지 확인합니다. SSH 호스트 키는 별도로 확인합니다.

MCP 조회가 없으면 `--mcp-config`를 생략할 수 있습니다. 기존 `--stdio` 명령도 호환됩니다. 제출이 실패하면 같은 명령과 outbox 경로로 재시도합니다. 저장된 서명본을 다시 보내며 모델을 재호출하지 않습니다. 접수 후 다음 작업에는 새 outbox 경로를 사용합니다. 실행 중에는 CLI가 20초마다 임대를 연장합니다. 프로세스가 종료되면 서버가 만료된 임대를 회수합니다. 서명본에는 실행 데이터가 들어 있으므로 접근을 제한합니다.

### 원격 HTTP MCP (제한 지원)

Runner는 하나이며, 기존 `kind: local` 설정에서 프로그램 실행 명령(stdio)과 Streamable HTTP 서버 주소를 함께 사용할 수 있습니다. 등록 명세의 MCP 서버 이름과 `transport`는 설정과 일치해야 합니다. 예시:

```json
{
  "kind": "local",
  "servers": {
    "github": {
      "url": "https://api.githubcopilot.com/mcp/",
      "headers": {
        "Authorization": "Bearer ${GITHUB_TOKEN}",
        "X-MCP-Readonly": "true"
      }
    }
  }
}
```

- 외부 서버는 HTTPS와 환경 변수 참조 방식의 Bearer 토큰 또는 `X-API-Key`를 사용합니다. 평문 키, URL 쿼리 인증, 쿠키 인증, OAuth 로그인 및 구형 SSE 전용 서버는 지원 범위에서 제외합니다. 로컬 루프백 HTTP는 테스트용으로 허용합니다.
- 읽기 전용 최소 권한 키를 고객 환경에서 준비하고, 평가에 사용할 읽기 도구만 등록하세요. 서버가 읽기 전용이 아니라고 표시한 도구는 연결되지 않습니다. 서버의 선언만으로 실제 권한을 보장하지는 않습니다.
- 선택적 시작 검사(`check`)도 등록된 읽기 도구로 제한됩니다. 쓰기는 가짜 실행만 허용하며 운영 환경에 실제로 전송하지 않습니다.
- 같은 서버를 매 시행마다 초기화하거나 데이터를 고정하지 않으므로, 외부 자료 변화가 평가 결과에 영향을 줄 수 있습니다. 동결된 평가팩과 같은 데이터 조건인지는 별도로 확인해야 합니다.
- 위 GitHub 주소는 연결 설정 예시입니다. 실제 서비스의 인증·권한 및 평가 데이터 호환성은 별도 검증해야 합니다.

단, 제출 요청이 `410 Gone`으로 거절되면 만료된 서명본을 삭제하지 않고 `<이름>.<UUID>.expired.json`으로 옮긴 뒤 오류로 종료합니다. 같은 outbox 경로로 다시 실행하면 새 작업을 임대할 수 있습니다. 이미 접수된 서명본의 재전송은 기존 접수증을 반환하므로 만료 파일로 분리되지 않습니다. 일시적인 통신 오류나 5xx 응답은 기존 outbox를 그대로 보존합니다.

## 검증

`tests/test_intake_runner_execute.py`는 실제 로컬 HTTP 시험 서버와 가짜 모델로 실행·서명·제출 실패 후 재전송을 확인합니다. `tests/test_intake_file_integration.py`는 예시 파일 등록, 후보·실험 생성, 큐 처리와 실행 결과 저장을 임시 PostgreSQL에서 확인합니다.

`tests/test_intake_runner_http_mcp.py`는 통합 설정, 외부 HTTPS·인증 제한, 등록된 읽기 도구의 시작 검사 제한, 실제 쓰기 차단 및 HTTP MCP 정상/오류의 서명 제출을 확인합니다. 12/18 검증 브랜치에서 이 파일과 `test_eng_http_mcp.py`, `test_intake_runner_execute.py`, `test_intake_runner_submit.py`, `test_runner_signing.py`를 함께 실행해 57건 통과했습니다(로컬 시험 서버·가짜 모델·모의 제출; 실제 GitHub 서비스 검증은 별도).

## Runner 오류 진단 (CLI)

실행 실패 시 표준 오류(stderr)에 안정적인 오류 코드와 해결 방법이 표시됩니다. 정상 접수증의 stdout JSON 형식과 종료 코드(실패 1)는 유지됩니다. 예:

```text
[RUNNER_TOKEN_MISSING] Set SLOTAGENT_RUNNER_TOKEN before running the Runner. Retain any outbox file.
[PRIVATE_KEY_NOT_FOUND] Private key file not found. Check --private-key. Retain any outbox file.
[MCP_CONFIG_NOT_FOUND] MCP configuration file not found. Check --mcp-config. Retain any outbox file.
[SERVER_TIMEOUT] Runner server request timed out. Check connectivity and retry. Retain any outbox file.
```

- 토큰 형식/인증 실패, 개인키 파일과 형식, MCP 설정 파일과 문법/정책, 서버 접속·시간 제한·TLS, 제출 충돌·임대 만료·버전 불일치를 구분합니다.
- 토큰, 요청 헤더, 서버 오류 본문, 원본 예외 문자열은 표시하지 않습니다. 서버 주소/MCP 정책 오류는 기존의 고정 메시지만 표시합니다.
- 기존 outbox 검증/재전송·만료/버전 불일치 격리 정책은 유지합니다. outbox 오류 시 덮어쓰거나 삭제하지 말고 접수 상태를 확인하세요.
- `doctor`는 아래 별도 명령으로 사전 점검할 수 있습니다. `login` CLI는 아래와 같이 준비되었으며 서버 API 연동은 대기 중입니다.

## Doctor: 실행 전 사전 점검

Runner 실행에 필요한 로컬 설정을 점검합니다. 백엔드 폴더에서 기존과 같이 PYTHONPATH=src를 설정한 뒤 실행하세요.

```powershell
$env:PYTHONPATH = "src"
uv run python -m slotagent.runner_doctor --base-url http://127.0.0.1:8000 --private-key runner.pem --mcp-config servers.json --provider openai
```

- `--provider`를 지정하면 해당 모델 제공자의 API 키 환경변수 존재 여부를 검사합니다 (openai, anthropic, google, deepseek). 생략하면 SKIP입니다.
- `--mcp-config` 또는 기존 별칭 `--stdio`로 신뢰하는 구성 파일을 검사합니다. 생략하면 SKIP입니다. 명시된 MCP 환경변수 이름과 길이, 로컬 실행 파일/PATH만 확인하며 실행 인자나 상대 경로의 실제 대상, 외부 MCP 인증/도구, Docker 데몬/이미지/마운트는 확인하지 않습니다.
- 온라인 Doctor는 유효한 서버 origin과 토큰이 있을 때 공식 `GET /runner/v1/status`만 한 번 호출합니다. `--offline`이면 서버 요청 없이 모든 상태 항목을 SKIP합니다.
- SERVER_REACH는 HTTP 응답 도달 여부, RUNNER_AUTH는 인증 및 상태 응답 유효성, RUNNER_AGENT는 저장 프로필의 에이전트 일치, RUNNER_KEY는 로컬 공개키 지문과 등록 키 일치, HARNESS_VERSION은 서버와 로컬 버전 일치를 각각 확인합니다. 기존 개인키/환경변수 방식은 로컬 에이전트 ID가 없어 RUNNER_AGENT만 SKIP합니다. 공개키 검사는 서명 제출 시험이 아니며 모델/MCP 인증이나 실제 평가 성공을 보장하지 않습니다.
- 평가 작업 수신·임대 갱신·제출·모델/MCP 실행·DB 변경은 하지 않습니다. 토큰/키 값, 원본 오류 및 응답 본문은 출력하지 않습니다.
- 결과: PASS/FAIL/WARN/SKIP 및 개수. 종료 코드 0은 FAIL 없음(미검증 항목이 있을 수 있음), 1은 하나 이상의 FAIL, 2는 CLI 인자 오류입니다.

예시 (토큰을 정리한 후 오프라인으로 실행):

```text
[FAIL] RUNNER_TOKEN: [RUNNER_TOKEN_MISSING] Set SLOTAGENT_RUNNER_TOKEN before running the Runner.
[SKIP] SERVER_REACH: Offline mode; no network request made.
[SKIP] RUNNER_AUTH: Offline mode; no network request made.
[SKIP] RUNNER_AGENT: Offline mode; no network request made.
[SKIP] RUNNER_KEY: Offline mode; no network request made.
[SKIP] HARNESS_VERSION: Offline mode; no network request made.
```

Login 서버 API는 dev a0165a3c에 구현되었고 실제 DB 연결 통합 검증은 별도 진행합니다.

## Login CLI 및 저장된 Runner 프로필

로그인한 사용자가 웹에서 연결 코드를 발급받은 뒤 고객 PC에서 실행하는 명령입니다. `POST /runner/v1/login`에 연결 코드와 Base64 Ed25519 공개키만 보냅니다. 서버는 agent_id, runner_token, key_id를 응답해야 합니다. 키 ID 검증 후 로컬에 보관합니다. 실제 DB 및 배포 서버 연결 검증은 별도 진행합니다.

```powershell
$env:PYTHONPATH = "src"
uv run python -m slotagent.runner_login --base-url https://slotagent.example --profile my-agent
uv run python -m slotagent.runner_doctor --base-url https://slotagent.example --profile my-agent --mcp-config servers.json --provider openai
uv run python -m slotagent.runner_execute --base-url https://slotagent.example --profile my-agent --outbox submission-001.json --mcp-config servers.json
```

- 연결 코드는 대화형 터미널에서 숨김 입력합니다. 코드/토큰/개인키를 인자나 stdout에 쓰지 않습니다. HTTPS 또는 허용된 로컬 루프백만 사용하며 TLS 검증, 리다이렉트 미추적, 프록시 환경변수 미사용 정책을 유지합니다. 개인키/모델·MCP 키는 서버로 보내지 않습니다.
- Windows 프로필 위치는 사용자 LocalAppData의 SlotAgent/runner입니다. Windows 현재 사용자 DPAPI 암호화를 적용하고 실패하면 평문 저장하지 않습니다. POSIX는 사용자 소유 0700 디렉터리·0600 파일로 제한하며 OS 암호화 저장소는 아직 지원하지 않습니다. 프로필 파일에는 토큰과 키가 포함되므로 공유하지 않습니다. 이름은 서버와 에이전트를 구분해 정하세요.
- 기존 프로필을 교체할 때만 `--replace`를 붙입니다. 이전 보호된 프로필 파일은 .previous.profile로 보관되고, 기존 outbox 서명은 새 키로 검증되지 않아 제출이 차단됩니다. 이전 파일을 덮어쓰거나 삭제하지 말고 접수 이력을 확인하세요. 서버 재연결 시 기존 토큰이 폐기되고 이전 임대가 만료 후 재배정될 수 있습니다. 응답 유실/저장 실패 시 새 연결 코드를 받아 복구해야 합니다.
- 프로필의 서버 origin이 실행 주소와 다르면 사용을 거부합니다. `--profile` 사용 시 저장된 토큰으로 API를 호출하며 토큰을 환경변수로 설정하지 않습니다. 기존 `--private-key`와 SLOTAGENT_RUNNER_TOKEN 환경변수 방식은 호환 유지합니다.
- Doctor는 프로필의 로컬 토큰/개인키와 서버 status의 에이전트 ID/등록 키/Harness 버전을 비교합니다. 공식 endpoint만 사용하며 TLS 검증/리다이렉트 차단/환경 프록시 미사용 정책을 유지합니다. 서버 미배포(404), 인증 거절(401), 네트워크 및 응답 오류, 에이전트·키·버전 불일치는 FAIL로 보고합니다. 프로필 origin 불일치나 토큰 누락 시 요청하지 않습니다.
- 로그인 중 강제 종료가 발생해 .lock이 남으면 다른 로그인 프로세스가 없음을 확인하고 해당 프로필의 .lock만 제거한 후 다시 시도하세요. 자동 프로필 폐기·다중 OS 암호화 저장소·run 반복 실행은 후속입니다.

## 자동 Run CLI (12/21)

기존 단건 실행은 유지됩니다. 통합 CLI는 `login`, `doctor`, `run`을 제공합니다. 패키지 설치 간소화는 별도 작업입니다. 아래 주소는 예시이며 실제 서버 주소로 바꾸세요.

```powershell
# backend에서 실행
$env:PYTHONPATH = "src"
uv run python -m slotagent.runner login --base-url https://slotagent.example
uv run python -m slotagent.runner doctor --base-url https://slotagent.example --profile default --mcp-config servers.json --provider openai
uv run python -m slotagent.runner run --base-url https://slotagent.example --mcp-config servers.json
# 새 작업 2개까지만 실행 (기존 미제출분은 먼저 모두 복구)
uv run python -m slotagent.runner run --base-url https://slotagent.example --mcp-config servers.json --max-jobs 2
```

- run은 기본 default 프로필을 사용합니다. --profile NAME 또는 기존 --private-key와 SLOTAGENT_RUNNER_TOKEN도 지원합니다. 모델 및 MCP 인증 정보는 별도 준비가 필요합니다.
- 같은 서버 origin 및 키 ID별 기본 outbox 위치: Windows %LOCALAPPDATA%/SlotAgent/runner/outbox, POSIX ~/.local/share/slotagent/runner/outbox 아래 해시 디렉터리입니다. --outbox-dir은 사용자 개인 로컬 폴더로만 지정하세요. 재실행은 동일한 위치/키/서버를 사용합니다. 다른 키 또는 다른 폴더의 자료는 자동 이동하거나 재전송하지 않습니다.
- 미제출 *.pending.json의 서명을 확인하여 먼저 제출합니다. 성공한 접수증을 확인하면 *.submitted.json으로 이름을 바꿔 보관합니다. 새 작업은 고유 UUID 파일명으로 순차 실행합니다. 서버 204(작업 없음) 또는 --max-jobs 한도에서 완료하며, 작업이 나중에 생성될 때까지 대기하지 않습니다.
- 접수 응답 누락/네트워크 오류/충돌/잘못된 접수증이면 정지하고 pending 파일을 보존합니다. 재실행 시 동일 서명 제출로 복구하며 모델을 다시 호출하지 않습니다. 410/버전 불일치는 각각 expired/version-mismatch 파일로 보존하고 실패 종료합니다. 운영자가 원인을 확인한 다음 재실행하세요.
- 같은 outbox 범위의 동시 run은 OS 잠금으로 차단됩니다. 단건 실행 또는 다른 outbox 루트와 동시에 수행하지 마세요. 서명 결과를 임시 파일에 완전히 기록/flush한 뒤 기존 파일을 덮어쓰지 않는 방식으로 게시합니다. 결과 저장 전 강제 종료/디스크 오류 시 임대 작업은 서버 만료 정책으로 복구되며 모델 작업이 다시 수행될 수 있습니다.
- outbox에는 실제 자료/추적 정보가 포함될 수 있습니다. 로그인 프로필 암호화와 달리 outbox JSON은 암호화되지 않습니다. 사용자 전용 폴더에 보관하고 공유/Git 커밋 금지. 자동 삭제하지 않으므로 접수 내역 확인 후 사용자 보존 정책에 따라 직접 정리하세요. 예전 수동 outbox는 자동 검색하지 않습니다.

## Claude Desktop / Cursor MCP 설정 직접 사용 (12/21)

사용자가 신뢰하는 JSON 파일을 명시해서 불러옵니다. 자동 검색, 원본 수정, 서버 추가·실행(Doctor), 설치, 설정 파일 전송은 하지 않습니다. SlotAgent의 기존 local 및 docker 형식도 유지합니다.

```powershell
# backend에서 실행. 주소는 예시, 프로필/모델 키는 미리 준비합니다.
$env:PYTHONPATH = "src"
uv run python -m slotagent.runner doctor --base-url https://slotagent.example --profile default --provider openai --mcp-config "$env:APPDATA\Claude\claude_desktop_config.json" --offline
uv run python -m slotagent.runner run --base-url https://slotagent.example --mcp-config "$env:USERPROFILE\.cursor\mcp.json" --max-jobs 1
# Cursor 프로젝트별 .cursor/mcp.json 파일도 명시 가능
```

예시: 기존 앱이 실제 키 값을 env에 기록한 경우 원본을 바꾸지 말고 별도 Runner용 설정 사본에서 같은 이름의 환경변수 참조로 바꾸세요. 실제 키를 채팅/명령줄/Git에 붙여넣지 마세요.

```json
{
  "mcpServers": {
    "local-mcp": {
      "command": "python",
      "args": ["server.py", "--data-dir", "./data"],
      "cwd": "./mcp",
      "env": {"MCP_API_KEY": "${env:MCP_API_KEY}"}
    },
    "remote-mcp": {
      "url": "https://example.invalid/mcp",
      "headers": {"Authorization": "Bearer ${env:MCP_HTTP_KEY}"}
    }
  }
}
```

- local stdio: 별도 cwd가 없으면 설정 파일의 폴더를 자식 프로세스 작업 폴더로 사용합니다. cwd 상대경로도 설정 폴더 기준입니다. 명시적 상대 실행 파일 경로(./bin/server 등)는 해당 작업 폴더 기준 절대경로로 바꿉니다. bare command(python, npx)는 기존 실행 파일 검색 규칙을 따릅니다. argv는 순서/문자열 그대로 전달하므로 상대 스크립트/자료 경로는 자식의 cwd 기준으로 해석되고 일반 패키지명/옵션은 손대지 않습니다. 전역 cwd를 변경하지 않습니다. 기존 local servers.json에도 이 규칙을 적용합니다. Docker/워커의 기존 경로 정책은 유지합니다.
- env: 기존 명시적 환경변수 전달 및 비밀값 마스킹 정책 때문에 같은 이름의 ${NAME} 또는 ${env:NAME}만 수용합니다. 값 직접 입력, 다른 이름 참조, 앱 전용 치환식/비활성화 설정, OAuth/구식 SSE는 명확한 오류로 중단합니다. HTTP는 기존 제한된 Streamable HTTP 정책(외부 HTTPS, env 참조 Bearer/X-API-Key, 실제 쓰기 금지)을 유지합니다.
- Doctor는 파일 형식/명시적 환경변수/실행 파일 존재 여부를 점검하지만 스크립트 인자나 자료 접근, MCP 시작 또는 OAuth를 확인하지 않습니다. 파일에 들어 있는 command/args는 고객이 신뢰하는 것만 사용하며 비밀값을 args에 넣지 않습니다. MCP 이름은 등록한 에이전트 명세와 일치해야 합니다.
