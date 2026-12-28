# 예비 실험·기술 관문·본 실험 실행 절차 (①, 12/05)

기준: 기획서 1.3 11장·실험 탭, "SlotAgent 실험을 위한 수정 가이드". 스크립트는 `run_pilot_1205.py`(예비 실험),
`run_model_gates.py`(모델별 기술 관문·본 실험 held), `check_bm25_offline.py`(BM25 점검, 기록용).
모든 명령은 **backend 폴더**에서 PowerShell 로 실행합니다. 상태 파일(`pilot_state_1205.json`, `gate_state.json`)과
결과 파일은 명령을 실행한 폴더에 생기니(잃어도 같은 이름·명세의 에이전트와 같은 키의 실험을 다시 찾아 씀) 실행할 폴더를 정해 두고 바꾸지 마세요(저장소 밖 폴더 권장, `PILOT_STATE`·`GATE_STATE` 로 경로 지정 가능).

## Docker 로 돌리기 (12/09, 선택)

워커·스크립트를 이미지(`backend/Dockerfile`, compose `worker` 프로필)로 돌릴 수 있습니다. 아래 명령은 **루트**에서 실행하고,
`uv run python ../scripts/X.py` 대신 `docker compose run --rm worker python /app/scripts/X.py` 를 씁니다.
상태 파일·`pilot_servers_1205.json` 은 `SLOTAGENT_WORK_DIR`(기본 `../final_test/slotagent_work`) = 컨테이너 `/work` 에 생깁니다.
코드를 고치면 `build` 를 다시 해야 반영됩니다. 실행 기록에 워커 이미지 digest 도 남깁니다.

```powershell
docker compose --profile worker build worker
docker compose run --rm worker python /app/scripts/run_pilot_1205.py check
docker compose --profile worker up -d      # 워커 4개, 수는 SLOTAGENT_WORKERS 로 (기본 명령 = --stdio /work/pilot_servers_1205.json --grade --stats)
```
워커는 호스트 Docker 소켓으로 연습 서버를 옆 컨테이너로 띄웁니다(호스트 Docker 전체 권한). 다른 DB 를 쓰려면 compose 의 `DATABASE_URL` 을 바꿉니다.

## 0. 시작 전 (한 번)

| 할 일 | 확인 |
|---|---|
| ② 필수 기능 보완(18유형 `slotagent.context.read`)이 dev 에 올라왔는지 | `git log origin/dev` |
| `.env`: `DATABASE_URL`(파일럿 DB), `OPENAI_API_KEY` (관문 전 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY`·`DEEPSEEK_API_KEY`) | 키는 커밋 금지 |
| 시드 적용: compose 는 migrations 만 자동, **seeds 는 손으로** `backend/db/seeds/*.sql` 0001~0010 (0010 = it_ops 도메인 행) | 아래 `check` |
| 연습 서버 이미지 재빌드(루트): `docker build -f packs/it_ops/v0.2/practice/Dockerfile -t slotagent-it-ops-v02:0.2.1 .` 뒤 digest 기록 | `docker image inspect` |
| 팩 v0.2 를 DB 에 넣고(②) 시작 전 검사(`sa_env_checks`)를 다시 남김 | `check` 의 "시작 전 검사 통과" |
| `$env:SLOTAGENT_USER_ID = "<sa_users.user_id>"` | |

```powershell
uv run python ../scripts/run_pilot_1205.py plan     # 후보 구성·범위. 종료 코드 1 이면 멈춤 (B 는 보완 뒤 22개)
uv run python ../scripts/check_bm25_offline.py --out bm25_1205.json   # 기록용, 결과 보고 설정 안 고침
uv run python ../scripts/run_pilot_1205.py check    # 빠짐이 "팩이 잠기지 않음" 하나뿐이면 lock
uv run python ../scripts/run_pilot_1205.py lock     # 팩이 draft 이고 시작 전 검사가 다 있을 때만
uv run python ../scripts/run_pilot_1205.py check    # "준비됨" 이 나와야 다음
uv run python ../scripts/run_pilot_1205.py servers --image slotagent-it-ops-v02@sha256:<digest>
```

## 1. 예비 실험 (dev 30유형, gpt-5.4-mini, A·S·B)

```powershell
uv run python ../scripts/run_pilot_1205.py register
uv run python ../scripts/run_pilot_1205.py create --stage gate      # 90시행, 예산 1만 원
uv run python ../scripts/run_pilot_1205.py run --stage gate
```
워커는 다른 창에서 (여러 개 띄워도 됨):
```powershell
$env:PYTHONPATH = "src"; uv run python -m slotagent.workers.eng_serve --stdio pilot_servers_1205.json --grade --stats
```
관문 채점이 끝나면:
```powershell
uv run python ../scripts/run_pilot_1205.py gate-check   # 종료 코드 1 = 멈춤
uv run python ../scripts/run_pilot_1205.py cost         # 완료된 관문 풀이+채점 비용에 여유 30%를 더한 총예산 제안
uv run python ../scripts/run_pilot_1205.py create --stage main --budget <제안값>   # 1,098시행
uv run python ../scripts/run_pilot_1205.py run --stage main
uv run python ../scripts/run_pilot_1205.py status --stage main
```

**멈춤 기준** (관문, 실험 탭 6.3): 판정 불가 + 환경 오류 > 5% 또는 판정기 형식 오류 > 3% → 본 실행 금지, 팀에 알리고
원인을 고친 뒤 관문을 다시: **새 상태 파일 + `register --round 2`**(모델 관문은 `create --round 2`). `--round` 없이 상태 파일만 새로 하면 지난 관문을 그대로 다시 찾아옵니다(복구). `gate-check` 는 끝나지 않은 풀이가 있거나 본 채점(initial·regrade)이 없으면 거절합니다. S 검색 기록에서 S 의 검색 호출이 0 이면 검색 기록 저장을 먼저 확인.
본 실행 중 예산이 바닥나면 엔진이 멈추고 불완전 실험으로 남습니다. 반복 수(3회)는 실행 중에 바꾸지 않습니다.

채점도 풀이와 같은 총예산을 사용합니다. 관문의 풀이·본 채점이 모두 완료돼야 `cost`가 견적을 제안하며,
풀이 비용과 채점 비용을 후보별로 나눠 표시합니다. 관문과 본 실행의 난이도·판정 호출 수가 달라 실제 비용은 달라질 수 있습니다.
채점 예산이 소진되면 실험은 `stopped`, 사유는 `budget`, 채점 작업 오류는 `BudgetExhausted`로 남습니다.
완료된 채점과 저장된 투표는 유지되며, 예산 부족이 해소된 뒤 `advance.resume_failed_grading`으로 같은 채점 실행을 재개합니다.
예산이 여전히 부족하면 재개를 거절합니다. 잠긴 실험의 예산은 DB가 변경을 금지하므로 이 변경이 예산을 자동 상향하거나
잠금 제한을 우회하지 않습니다. 예산 변경 절차는 별도로 정해야 합니다. 채점 기준·모델·프롬프트는 바뀌지 않습니다.

## 2. 모델별 기술 관문 (dev 30유형 × A·S × 2회 = 모델당 120)

12/08 사용자 결정: 모델은 1.3 계획대로 4종(Haiku·Gemini Flash-Lite·DeepSeek·GPT)이며 기술 관문은 합계 480시행이다. 본 실험 사전 등록·report도 4종 기준("4종 중 3종 이상 판정 일치")으로 작성한다. (12/06 의 2종 축소는 취소)

```powershell
uv run python ../scripts/run_model_gates.py create --model anthropic:claude-haiku-5-5 --model google:gemini-3.1-flash-lite --model deepseek:deepseek-flash --model openai:gpt-5.4-mini
uv run python ../scripts/run_model_gates.py run --stage gate
uv run python ../scripts/run_model_gates.py report --stage gate --out gates_1205.json
```
`cost`·`report` 는 비용이 기록되지 않은 실행 수도 냅니다(`cost` 는 하나라도 있으면 예산 제안 거절). `report` 에서 모델별 종료 사유(형식 오류·429), 환경 오류 재실행(`reruns`), 도구 오류, 검색 호출, 풀이당 비용(재실행 포함),
제출 누락(`graded.submission_missing`), 판정기 형식 오류율, 2회 반복 일치율을 봅니다. 횟수는 최종 유효 풀이 기준입니다.
반복 일치율은 성공률이 아닙니다(둘 다 실패해도 일치).
관문을 통과하지 못한 모델은 본 실험에서 빼고 report 에 사유를 적습니다. 가격 시드가 없는 모델은 거절됩니다.

**S′(SP, 보조 비교, 12/09)**: dev 진단으로 만든 S 개선안을 모델 하나에만 넣습니다. 재관문 `create` 에 두 옵션을 더하면 그 모델은
관문 A·S·SP(dev 연기 확인, 그 모델 예산은 1.5배로), held 는 본 실험 A·S 와 **따로** A 대 SP 실험(`held_sp_id`)으로 만들어집니다(SP 를 본 실험에 넣으면 Holm 묶음이 커져 그 모델만 A 대 S 기준이 달라짐). 다른 모델은 A·S 그대로.
```powershell
uv run python ../scripts/make_s_prime_1209.py <experiment_2_readonly.json> --out <폴더>    # dev 문항만 읽음, held 섞이면 멈춤
uv run python ../scripts/run_model_gates.py create --round 2 --model ... --s-prime <폴더>/s_prime_1209.json --s-prime-model gpt-5.4-mini
```
SP 는 S 와 `search.always_loaded`(S 도구 이름)만 달라야 등록됩니다. 등록 뒤에는 상태 파일의 후보 ID 를 쓰므로 S′ 파일을 바꿔도 반영되지 않습니다(파일 sha256 은 상태 파일 `s_prime_sha256`).
사전 등록에는 SP 대 S 를 **탐색적 보조 비교**(그 모델 하나, dev 에서 진단해 만든 후보)로 적습니다.

**프롬프트 자리·E3 (메인 모델 1종, 기획서 7.1)**: `create` 에 `--prompt <지시문 파일> --main-model gpt-5.4-mini` 를 더하면
그 모델에 P(프롬프트)·A2(A 와 같은 명세) 를 등록하고 관문 A 대 P(dev, `prompt_gate_id`)를 따로 만듭니다. `held` 는 그 모델에
Tool 비교 + A 대 P(`held_prompt_id`) + A 대 A2(`held_e3_id`) 를 만들고, `run --stage held` 가 모두 재검사 뒤 함께 돌립니다.
지시문 파일은 `practice/instructions.txt` 원문 뒤에 덧붙인 것만 받습니다(② 응답 규칙은 A 와 같게). 파일 sha256 은 상태 파일 `prompt_sha256`.

## 3. 본 실험 (held) — 사전 등록·평가팩·후보 잠금 뒤에만

```powershell
uv run python ../scripts/run_model_gates.py held --reps <정한 값> --budget <모델당 원> --model claude-haiku-5-5 --model gemini-3.1-flash-lite --model deepseek-flash --model gpt-5.4-mini --i-registered
uv run python ../scripts/run_model_gates.py run --stage held      # 시작 직전 held 열람·묶음 밖 풀이를 다시 확인
uv run python ../scripts/run_model_gates.py report --stage held --out held_1205.json
```
held 실험은 **이 스크립트의 `run --stage held` 로만** 시작합니다(API `/run` 을 직접 부르면 재검사를 건너뜀).
held 문항이 열람되었거나 한 번이라도 풀이가 만들어졌으면 거절됩니다. 그래서 **held 를 쓰는 실험은 모두 만든 뒤에**
`run` 합니다(하나라도 시작하면 뒤에 만드는 held 실험은 거절). 프롬프트 자리·E3 실험은 아직 이 스크립트에 없습니다.

## 4. 실행 기록 (실험마다)

실행 커밋, 연습 서버 이미지 digest, 판정기 rubric_version·지시문 sha256, 후보 snapshot·config_hash(`sa_experiment_candidates`),
plan.tasks 명단, 가격 설정 id, 상태 파일. 실행 중 코드를 고치면 바꾼 커밋과 이유를 함께 적습니다.
