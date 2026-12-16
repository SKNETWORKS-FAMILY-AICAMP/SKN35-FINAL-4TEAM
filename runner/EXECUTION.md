# 로컬 Runner 실행 연결

`slotagent.runner_execute`는 작업을 받아 기존 실행 엔진을 호출하고 Ed25519 서명본을 제출합니다. `slotagent.api.intake_runner_app:create_pilot_app`은 기존 FastAPI 앱에 임대·제출 라우터를 추가하는 로컬 파일럿 진입점입니다. 파일럿은 설정에서 지정한 실험 한 건을 전용 큐로 처리합니다.

## 합의된 작업 응답과 제출 동작

임대 요청은 Bearer 인증으로 본문 없이 보냅니다. 배정할 작업이 없으면 서버는 204를 반환합니다. 배정 응답에는 `job`, `lease`, `trial`, `task`, `prereg`가 들어갑니다.

| 필드 | 내용 |
| --- | --- |
| `task.prompt`, `task.seed`, `task.rep` | 문항, 원본 시드, 0부터 시작하는 반복 번호. Runner는 `trial_seed(seed, rep)`를 사용 |
| `prereg` | 최상위 사전 등록 규칙 |
| `task.price` | 배정 시 후보 모델의 가격표에 있는 `in_per_1k_krw`, `out_per_1k_krw`. 플랫폼은 해당 `setting_id`를 보관 |
| `lease.lease_attempt` | 배정 직후 `sa_jobs.attempts` 값 |
| `trial.attempt` | 시행 시도 번호. 제출 시 `trace.attempt`와 대조 |
| `task.confirmation`, `task.write_scenario` | 로컬 실행기가 지원하는 선택 입력. 전달 여부와 범위는 서버 연동 시 확인 |

서버는 제출 시 서명과 배정 정보를 검증합니다. 이미 접수한 동일 제출에는 임대 만료 후에도 같은 `receipt_id`와 `trial_id`를 반환합니다. 같은 시행·시도의 다른 제출은 409, 임대 만료 후 최초 제출은 410을 반환합니다.

제안된 서버 역할 분담은 ④가 인증, 응답 조립, 서명 검증, Trace 저장, 중복 접수를 맡고 ①이 큐 임대·회수와 시행 상태 전이를 연결하는 방식입니다. 최초 접수와 시행 종료를 저장하는 트랜잭션에서 `on_trial_finished`를 호출합니다. 기존 로직은 대상 시행이 모두 끝날 때 채점 작업을 한 번 생성합니다.

제출 라우터의 트랜잭션 어댑터는 접수 기록이 없는 경우에도 같은 시행·시도의 요청을 직렬화해야 합니다. 기존 접수 확인 후 최초 제출인 경우 서버에 저장된 배정 정보로 임대와 설정 해시를 검증합니다. 실제 DB에서는 Trace·접수 기록·시행 종료·채점 훅·큐 완료를 함께 커밋하거나 롤백해야 합니다. `tests/test_intake_runner_submit.py`는 이 흐름을 FastAPI와 테스트용 저장소에서 검증합니다.

## PostgreSQL 제출 검증

`slotagent.intake.runner_submission.submission_transactions`는 기존 `queue.guard`, `queue.finish`, `advance.on_trial_finished`를 호출합니다. `submit_pilot.sql`은 임시 DB용 배정·접수 테이블이며 플랫폼 마이그레이션에 등록되지 않습니다. 제품 연동 시 ①의 Runner 전용 임대 함수가 시행 시작 및 배정 기록을 같은 트랜잭션에서 남겨야 하고, 앱이 서버 인증과 DB 어댑터를 라우터에 연결해야 합니다. Runner 환경 오류의 재배정은 별도 연동 범위입니다.

`tests/test_intake_runner_postgres.py`는 정상 실행 두 건을 사용합니다. 첫 시행에서 동시 재전송을 검증하고, 마지막 시행에서 채점 작업 생성 후 실패를 주입합니다. 별도 연결에서 Trace·비용·접수 기록·시행 종료·채점·큐 완료가 함께 롤백됐는지 확인한 뒤 재제출로 커밋을 검증합니다.

## 플랫폼 파일럿

격리된 PostgreSQL에 플랫폼 마이그레이션과 `submit_pilot.sql`을 적용합니다. 초안 상태인 테스트 실험의 ID를 `SLOTAGENT_RUNNER_EXPERIMENT_ID`에 지정합니다. `SLOTAGENT_RUNNER_ID`, `SLOTAGENT_RUNNER_TOKEN`, `SLOTAGENT_RUNNER_PUBLIC_KEY`에는 Runner ID, Bearer 토큰, Ed25519 공개키의 Base64 값을 설정합니다. 백엔드 폴더에서 다음 명령으로 로컬 파일럿을 실행합니다.

```powershell
$env:PYTHONPATH = "src"
python -m uvicorn --factory slotagent.api.intake_runner_app:create_pilot_app --host 127.0.0.1
```

Runner가 처음 임대를 요청하면 초안을 잠그고 `runner_trial` 작업을 만듭니다. 기존 플랫폼 워커는 이 작업을 가져가지 않습니다. 임대가 만료되면 다음 임대 요청에서 시행·임대 시도 번호를 증가시켜 다시 배정합니다. 채점·분석·리포트는 기존 워커에서 처리합니다. 팀 앱에 적용할 정식 큐 정책, 인증 등록 및 마이그레이션은 ①과 맞춰야 합니다.

`tests/test_intake_runner_platform.py`에서 실제 PostgreSQL을 사용하는 FastAPI 임대·제출과 최종 리포트 조회를 검증합니다. `tests/test_intake_file_browser.py`는 `SLOTAGENT_BROWSER`에 로컬 Chromium 실행 파일을 설정하면 YAML 업로드부터 리포트 화면까지 확인합니다. 두 테스트에서 에이전트 모델 응답은 모의 데이터입니다.

## 실행

백엔드 환경에서 `PYTHONPATH=src`를 설정합니다. 서버와 합의한 토큰은 `SLOTAGENT_RUNNER_TOKEN` 환경 변수로 전달합니다. 실제 모델을 사용하므로 호출 비용이 발생할 수 있습니다.

```powershell
$env:PYTHONPATH = "src"
python -m slotagent.runner_execute --base-url http://127.0.0.1:8000 --private-key runner.pem --outbox submission-001.json --stdio servers.json
```

MCP 조회가 없으면 `--stdio`를 생략할 수 있습니다. 제출이 실패하면 같은 명령과 outbox 경로로 재시도합니다. 저장된 서명본을 다시 보내며 모델을 재호출하지 않습니다. 접수 후 다음 작업에는 새 outbox 경로를 사용합니다. 실행 도중 프로세스가 종료되면 서버의 임대 만료·회수가 필요합니다. 서명본에는 실행 데이터가 들어 있으므로 접근을 제한합니다.

## 검증

`tests/test_intake_runner_execute.py`는 실제 로컬 HTTP 시험 서버와 가짜 모델로 실행·서명·제출 실패 후 재전송을 확인합니다. `tests/test_intake_file_integration.py`는 예시 파일 등록, 후보·실험 생성, 큐 처리와 실행 결과 저장을 임시 PostgreSQL에서 확인합니다.
