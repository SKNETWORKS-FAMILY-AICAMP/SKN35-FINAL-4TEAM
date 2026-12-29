# 작업 인계 기록

## 2026-12-30 ① README 를 마지막 PPT 와 맞춤 (dev·main 에 올림)

- `README.md`: 3.2 무료 비교 최대 3회, 10.1 E3·E4·E5 수치와 읽는 법, 10.3 발표 시연 실험 #92 추가, 11장 최종 발표 PT·시연영상 원본 링크(같은 드라이브 폴더). 숫자는 서비스 DB(읽기 전용)와 이 문서의 12/13~12/19 기록에서 확인.
- main 에는 README 만 올림(dev 를 merge 하지 않음).
- 산출물 목록: 최신 기획서(드라이브 링크 + `SlotAgent_프로젝트_기획서_업데이트.md`), 최종 발표·시연영상 링크 추가, 데모 시나리오 맨 위에 실험 92 안내. 루트 README 의 산출물 목록 링크는 옛 커밋 고정이라 현재 파일로 바꿈.
- 확인할 것: 기획서 5.2 는 회귀율을 판정에 안 쓴다고 하지만 `stats/analyze.py` 는 조건부 채택에서 한도(5%)를 검사함(③).
- PPT 안의 영상은 #92 인데 대본은 실험 74 숫자임(대본은 안 고침).

## 2026-12-29 ① dev 를 main(제출용)에 올림

- main `7cbb4269` = dev `8d6496fb` 에서 작업 흔적을 뺀 것. main 에 직접 고친 README·ERD·이미지도 그대로 있음. 이번에 어디서도 안 쓰는 스크립트 60개, 판정기 중간 버전의 실행 묶음·압축 파일, 옛 안내 문서를 더 뺌(dev 에는 있음). 저장소에 없는 파일로 가던 링크 54개는 글자만 남김.
- 확인: 백엔드 전체 시험(Docker 2개 파일·`test_server_to_grading` 제외)에서 2개만 실패. 바로 전 main 에서도 똑같이 실패함. 그 뒤에 들어온 챗봇 화면 커밋(`c53f24e7`)은 타입 검사만 함. 화면 시험은 안 돌림.
- 남은 것: `test_role4_report_http_e2e.py::test_runner_http_report_shows_not_frozen_and_g0`(고객 자료 실험의 제한된 답 `chatbot/results.py` `_restricted_answer` 가 `notes` 를 항상 비움. `889215bb` 부터. 의도인지 ④ 확인 필요), `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary`(가짜 DB 응답이 조회 횟수보다 적음). 고치지 않음.

## 2026-12-29 ① api 의 slotagent INFO 로그 켜기 (dev 에 올림, AWS 자동 배포)

- 챗봇 임베딩 검색의 성공 로그(`guide embedding artifact ready`·`guide query embedding available`)가 AWS api 로그에 0줄이었음. uvicorn 기본 설정은 우리 INFO 로그를 출력하지 않기 때문. `eng_app.create_app` 에서 `slotagent` 로그만 INFO 로 켬(다른 라이브러리는 WARNING 그대로).
- AWS(`28fa1806`): 모드 `C2`. api 컨테이너의 별도 프로세스에서 문서 70개 읽기와 질문 임베딩 호출 성공.
- 확인: `test_eng_api.py::test_server_prints_our_info_logs_only`(고치기 전 실패, 고친 뒤 통과), api·로그인·CLI 관문·고객 화면 시험 통과. 전체 시험은 안 돌림.
- 완료: `81583bb9` 배포 뒤 실제 챗봇 요청에서 두 로그를 봄(19:22, `sections=70`). ④ 에게 알렸고 ④ 가 SlotBot 최종 검증을 마침(`555b6b2c`). 정해진 FAQ 로 바로 가는 질문은 임베딩을 안 써서 로그가 안 남음.

## 2026-12-29 ① 실행 프로그램형 러너 연결 줄이기 (taemin)

- 화면(`local-agent.tsx`)이 주는 명령을 `slotagent-runner agent --url … --code … --profile …` 하나로 줄임. 에이전트 파일·모델 회사·키는 러너가 PowerShell 에서 물어봄(`eng_runner_start.py` `agent`). 옆의 `.venv`/`venv` 를 먼저 쓰고, 버전 이름은 파일 내용으로 자동으로 붙임. 키는 저장하지 않음.
- 같은 명령을 다시 쳐도 됨(이미 쓴 코드면 저장한 연결을 씀). 다 풀어도 꺼지지 않고 다음 실험을 기다림(`--wait inf`).
- 옛 입력 칸은 "직접 설정하기"로 접음(다른 회사 모델, 두 버전 비교). `--agent-version` 을 적은 긴 명령은 그대로 동작함.
- 화면에 있던 "Codex 는 키가 필요 없어요" 는 틀린 안내라 고침(빈 홈에서 돌려 로그인을 안 읽음. OpenAI 키를 씀).
- 확인: 러너 시작·설치 파일·CLI 관문·내 도구 시험과 `local-agent.spec.ts` 통과. 실제 PowerShell 창에서 끌어다 놓기와 실제 모델로는 안 해 봄.
- 배포하면 전에 설치한 러너는 새 명령을 모름. 다시 설치해야 함.
- 남은 것(②④ 파일이라 안 고침): `docs/chatbot/user-guide/slotagent_user_manual.md` 의 "실행 프로그램을 CLI Runner에 어떻게 연결하나요?" 가 옛 입력 칸을 설명함. ruff 10건은 전부터 있던 챗봇·리포트 파일.

## 2026-12-29 ① 러너를 명령 하나로 켜기 (taemin, 배포 안 함)

- 사용자 의견: 러너 안내 5단계가 어렵고 OpenAI 만 되는 것처럼 보임. 화면을 설치 → 켜기 2단계로 줄이고(진행 화면·내 에이전트), 러너가 묻는 것마다 설명을 붙임. 특히 MCP 설정 파일은 앱마다 있는 곳, 없을 때 만드는 법, 키가 적힌 파일 고치는 법을 넣음.
- 새 명령 `slotagent-runner start`(`scripts/eng_runner_start.py`): 연결 코드(처음·끊겼을 때)와 모델 키(없을 때)를 묻고, 점검한 뒤 비교를 기다렸다 풂. Ctrl+C 까지 켜 두며 서버가 끊기면 5분까지 다시 연결함. 키는 저장하지 않음. 회사는 네 곳 모두 되고, 화면이 `--provider` 를 안 주면 고르게 함. ④ 의 `login`·`doctor`·`run` 은 안 고치고 그대로 부름.
- 이미 설치한 PC 는 옛 버전이라 `start` 가 없음. 배포 뒤 설치 명령을 새로 받아 다시 설치해야 함.
- 확인: `test_eng_runner_start.py`(시험용 서버·DB 에 연결해 제출까지, 모델은 가짜), 화면 시험 6개. 실제 모델과 AWS 로는 안 해 봄.
- ④ 에게 알릴 것: 챗봇 설명서의 설정 파일형 안내(login → doctor → run)를 `start` 하나로. 옛 명령도 계속 됨.
- 내 PC 에서 화면 시험을 돌릴 때 `.env` 의 `SLOTAGENT_PUBLIC_URL` 때문에 멈추면 `SLOTAGENT_PUBLIC_URL=` 로 비우고 돌림.

## 2026-12-29 ① 안 쓰는 시험 파일 정리 (taemin)

- 손으로 돌리던 재점검용 3개(`backend/tests/eng_reaudit.py`·`eng_reaudit_worker.py`·`eng_stress_fixture.py`)를 지움. 자동 시험에서는 원래 안 돌았고 다른 곳에서 안 씀. `docs/experiments/eng_remaining_1124.md` 에 옛 코드를 보는 방법을 적음.
- `D:\final_test` 의 `node_modules` 7곳, 가상환경 2곳, 캐시 15곳을 지움. 실험 기록은 남김. `package.json` 이 없는 곳은 설치 버전을 `installed_packages.*` 로 남김.
- `D:\final_test` 의 `full_test_*` 와 저장소 사본 7개(`held20_lock_1221`·`runner_check_1216`·`mcp_release_1217`·`pair_api_1220`·`rules_first_1220` 2개·`review_dev_1216`)도 지움. 시험 기록과 사본에만 있던 수정은 `D:\final_test\old_records_1229` 에 보관(README). 이 문서의 `full_test_*` 경로는 그 안의 `full_test.tar.gz` 에서 찾음.
- 확인: 시험 모으기 오류 없음. 전체 시험은 안 돌림.
- 남은 것: ② 의 중간 평가팩 시험 31개는 ② 확인 뒤에 정함.

## 2026-12-29 ① 내 비교 목록 API (dev 에 올림, AWS 자동 배포)

- ② 요청(비교 기록 화면). `GET /api/experiments?limit=&before=` (`eng_experiments.py`): 내가 시작한 비교를 최신순으로 줌. 초안은 빠짐. 판정은 후보마다 있고 `advance.final_analysis_ids` 의 분석에서 읽음. 실험 여러 개를 한 번에 읽는 이 함수를 새로 두고, 기존 `final_analysis_id` 도 이것을 부름(기준 하나).
- 무료 기한 7일이 지난 비교는 목록에 두되 `expired: true` 로 표시하고 판정을 가림. 기한 계산은 `eng_limits` 의 SQL 조각(`ENDED`·`ENDED_AT`·`VIEW_UNTIL`)을 조회 제한과 같이 씀.
- 계약·DB 변경 없음(응답 모양은 `attempt-costs` 처럼 계약에 안 넣음). 화면 연동은 프론트 담당.
- 확인: `test_eng_limits.py::test_my_comparisons_list`. Neon 읽기 전용으로도 봄: 비교 15개 목록이 조회 42번·3.5초에서 3번·0.24초로 줄고, 최종 분석 번호는 실험 31개 모두 바꾸기 전과 같고, 판정은 `results?final=true` 와 17개 모두 같음. Next 를 거쳐 목록을 받고 실험 70 결과 화면이 열리는 것도 봄. 목록 화면 자체는 프론트가 아직 안 붙임. 스크립트는 `D:\final_test\list_api_1229`.

## 2026-12-29 ① 로그인마다 계정이 따로 생기던 것 고침 (taemin)

- 증상: 구글·네이버·깃허브로 각각 로그인하면 계정이 3개 생기고 설정에 "연결됨"으로 안 나옴. 이메일로 자동으로 합치지는 않음(깃허브는 이메일이 비고, 제공자마다 이메일이 다르며, 남의 계정에 들어갈 위험이 있음).
- 새로 오는 사람: 가입 동의 화면에 "Google 계정에 연결하기" 같은 버튼을 둠. 그 서비스로 로그인하면(`join: true`) 새 계정을 만들지 않고 방금 로그인을 그 계정에 붙임. `SLOTAGENT_AUTH_SECRET` 이 있는 서버에서만 됨.
- 이미 갈라진 사람: 설정의 `연결하기`를 누르면, 그 로그인의 다른 계정이 비어 있을 때(에이전트·실험·결제·챗봇 대화 없음, 무료, 로그인 1개) 그 계정을 닫고 로그인을 옮김. 기록이 있으면 `other_account_used` 로 거절하고 탈퇴 뒤 연결하라고 안내함. 기록까지 합치는 기능은 없음.
- DB·계약 변경 없음. 확인: `test_eng_auth.py`, 화면 시험 `login.spec.ts`(가짜 제공자·가짜 API). 실제 구글·네이버·깃허브로는 안 해 봄.

## 2026-12-29 ① 결제 후 돌아오는 주소를 /checkout 으로 (dev 에 올림, AWS 자동 배포)

- 프론트 담당 요청으로 `eng_payments.py` 의 `_back` 이 `/login?payment=<결과>` 대신 `/checkout?payment=<결과>` 로 보냄. 결과 값 네 가지는 그대로.
- `/checkout` 화면은 dev 4e268f82 에 있음을 확인함. 이제 올려도 됨. `/login` 의 우회 코드는 이 변경이 배포된 뒤 프론트에서 지움.
- 확인: `test_eng_payments.py` 13개 통과. 실제 결제창으로는 안 해 봄.

## 2026-12-29 ① 진행 화면에서 러너 설치·연결 (dev 에 올림, AWS 자동 배포)

- 러너로 등록한 실험이 러너 없이 시작되면 진행 화면이 "푸는 중"처럼 보였음. 이제 "내 PC의 러너를 기다리고 있어요"와 설치 명령·연결 코드·실행 명령을 그 화면에 보여 주고, 러너가 풀기 시작하면 사라짐. 시작 전 비용 확인 화면에도 나옴. 시작을 막지는 않음.
- 설치 명령을 '파이썬이 있어요'(기본)와 'uv가 있어요'로 나눔. 파이썬 쪽은 pip 로 `uv` 만 깔고 러너는 `python -m uv tool install` 로 따로 설치해, 사용자 파이썬 버전과 라이브러리에 상관없음. 맥·리눅스는 안 봄(시스템 파이썬이 pip 를 막는 곳이 있음).
- 모델 키 명령이 `OPENAI_API_KEY` 로 고정돼 있던 것을, 비교에 쓰는 모델 회사의 이름으로 바꿈(여러 회사면 모두). `/api/agents` 응답에 `model_provider` 를 더함.
- 실행 프로그램 연결 화면: 키 이름 칸 대신 모델 회사를 고르게 함(네 회사·다른 회사·키가 필요 없어요). 러너는 네 회사 주소만 열어 두므로 다른 회사는 주소도 받아 `--allow-host` 를 붙임.
- 연결 안내를 설치 → 이 PC 연결 → 키 → 점검 → 실행 순서로 묶고 단계마다 설명을 붙임. 윈도우의 빈 `python` 명령(Store 연결)이면 오류 없이 끝나 설치된 줄 알기 쉬워 그 경우도 적음(12/29 실제로 겪음).
- MCP 설정 파일 자동 찾기(`scripts/eng_find_mcp.py`): `slotagent-runner doctor·run` 에 `--mcp-config` 가 없으면 Claude Desktop·Claude Code·Cursor·Windsurf 설정과 지금 폴더에서, 화면이 준 `--mcp-server 이름` 이 들어 있는 파일을 찾음. 내 계정 앱 설정에서 하나만 나오면 바로 쓰고, 여러 개거나 지금 폴더의 파일이면 물어봄(적힌 명령이 실행되므로). 고른 파일은 프로필마다 기억. ④ 파일은 안 고침.
  - 남은 것: 설정에 키 값이 그대로 적힌 서버는 ④ 의 규칙(`MCP_IMPORT_ENV_REFERENCE`)대로 거절됨. 고객 설정에 흔한 모양이라 ④ 와 상의. VS Code 의 `mcp.json`(`servers` 모양)도 안 됨.
- AWS 에서 처음으로 끝까지 됨(12/29): 실험 70, 러너 에이전트 #51, 문제 1개 × 구성 2개, 제출·채점·리포트까지. 연습 서버는 `D:\final_test\runner_real_1229\servers.json` 으로 Docker 없이 띄움.
- 월 비용(P-09): ④ 와 결과 화면에서 월 호출 수를 넣기로 함. ① 은 후보별 풀이 1회 평균 비용 `GET /api/experiments/{id}/attempt-costs` (계산 조건은 `reports._monthly_costs` 와 같음, 분석 전이면 404), 화면·비교표 연동은 ④. PDF 는 이번 발표에서 제외. 계약·DB 는 안 바꿈.
- 새 주소 `GET /api/experiments/{id}/runner`(`eng_experiments.py`): 줄에 작업이 있는데 푸는 중인 것도, 1분 안에 바뀐 것도 없으면 기다리는 것으로 봄. 계약의 `status_response` 는 안 바꿈.
- 확인: `test_eng_runner_queue.py`, 화면 시험 `live-run.spec.ts`. AWS 에서는 안 봄. cli 에이전트는 연결 화면으로 가는 버튼만 두었고 화면 시험은 없음.

## 2026-12-29 ① 러너 설치 파일 (dev 에 올림, AWS 자동 배포)

- 사용자 PC 에 저장소 없이 러너를 설치함: `uv tool install --python 3.12 --reinstall <받기 주소>`. 받기 주소는 화면에서 Plus 구독자만 받고 10분 동안 쓸 수 있음(`POST /api/runner/install`, 서명은 `SLOTAGENT_AUTH_SECRET`). 두 러너가 `slotagent-runner` 명령 하나에 들어 있음(`agent`·`tools`·`draft`·`compare` 는 ①, `login`·`doctor`·`run` 은 ④ 것 그대로).
- `api/eng_runner_package.py` 가 돌고 있는 서버의 코드에서 러너가 불러오는 파일만 골라 묶음(52개, 약 250KB). 받은 사람이 내용을 볼 수 있어 판정기·통계·평가팩·문항 유형 이름·주석이 안 들어가게 시험으로 막음. 우리 실행 엔진과 규칙 채점기 코드는 들어감.
- `load_stdio` 를 `workers/eng_serve.py` 에서 `engine/eng_servers.py` 로 옮김(전 이름으로도 부를 수 있음). ④ 가 `runner_execute.py` 에서 새 자리를 직접 부르면 `REPLACED` 의 한 줄을 지움.
- 화면 명령(등록·내 에이전트)을 설치용으로 바꿈. 코드를 바꿔 새 판을 내도 버전은 0.1.0 그대로이고 설치 명령을 새로 받아 실행하면 최신이 됨.
- 확인: 빈 폴더에 설치한 실행 파일로 PowerShell 에서 시험 서버에 연결 → 1문항 풀이 → `--check`. `D:\final_test\runner_install_1228`. 윈도우만 봤고 맥·리눅스, AWS 주소, ④ `run` 의 실제 풀이는 안 해 봄.
- 구독이 끝나면: 새 설치·연결 코드·실험 시작이 막히고, 이 PC 에서만 하는 `--own-tasks` 도 시작할 때 새 주소 `GET /runner/v1/plan` 으로 확인해 막음. `tools`·`draft`·`compare` 는 서버에 연결하지 않아 안 막힘. 이미 받은 파일은 회수할 수 없음.
- ④ 에게 알릴 것: 챗봇 설명서(`slotagent_user_manual.md` 75줄)의 `uv run python -m slotagent.runner` 를 `slotagent-runner` 로.

## 2026-12-28 ① CLI 러너의 연결 저장·점검, 러너 등록 카드 하나로 (taemin, 커밋 전, 배포 안 함)

- `scripts/eng_cli_runner.py`: 한 번 연결하면 이 PC 에 저장해(④ `runner_login.exchange`·`runner_profiles` 를 그대로 씀) 다음부터 `--code` 없이 켬. 저장 이름은 `--profile`(비우면 `cli-<이름>`), 화면의 명령은 `agent-<에이전트 번호>`.
- `--check`: 문항을 받지 않고 실행 명령·저장한 연결·서버·관문만 봄. 에이전트는 실행하지 않음.
- 서버가 끊기거나 교체되는 동안(연결 오류·502·504) 최대 5분 다시 보냄. 전에는 바로 꺼짐.
- 등록 화면: 러너 카드를 하나로 합치고 카드 안에서 "실행 프로그램이 있어요"(cli) / "설정 파일만 있어요"(runner) 를 고름. 서버가 cli 를 안 열었으면 카드는 전과 같음. 비교표에 실행 프로그램 칸을 더하고, 도구 바꿔 비교가 안 된다고 적힌 것을 고침.
- 확인: `test_eng_cli_gateway.py`·`test_eng_remote_gateway.py`, 화면 시험(등록·로그인·연결). 실제 서버·실제 모델로는 안 해 봄. 화면 사진 `D:\final_test\runner_card_1228`.
- 내 실제 도구(`--own-tasks`): `eng_customer_eval.py` 로 만들고 사람이 확인한 문제 파일을 주면, 러너가 이 PC 에 관문을 띄워 고객 MCP 서버를 중계하고 고객 프로그램이 풂. 쓰기는 보내지 않음. `--vs` 로 두 버전, `--own-setups` 로 도구 구성(줄이기·검색)을 비교. 계약·DB 변경 없음. 채점은 기존 `customer_tasks.py` 를 나눠 같이 씀(`ready`·`open_pack`·`judge`).
- 문제·답·결과는 이 PC 에만 남고 웹 리포트·교체 판단에는 안 들어감. 시작 전에 서버에서 저장한 연결만 확인함. 에이전트가 전체 경로로 문제 파일을 읽는 것은 못 막음.
- 실제 확인: Codex + gpt-5.4-mini 로 쇼핑몰 시험 서버 2문제 × 구성 2개, 4번 중 3번 정답과 같음(1번은 답을 제출하지 않음). 서버 연결 점검은 건너뛰고 돌림. `D:\final_test\own_tools_1228`.
- 남은 것: 내 도구 결과를 웹 리포트에 넣기(계약·DB, 4명 확인), 바꿀지 판단(③, 격리 필요), 최종 평가 문항(②), 저장소 없이 설치(위 기록에서 함).

## 2026-12-28 ① Neon 에 0029 적용, AWS 를 dev 84719d36 으로 배포, CLI 등록 엶 (저장소 코드 변경 없음)

- 도는 실험·대기 작업 0 을 확인하고 Neon 에 `0029_cli_agents.sql` 을 한 트랜잭션으로 적용함. 제약 3개와 비울 수 있게 된 칸 4개 확인, 행 수 그대로. 로컬 DB 는 각자 적용.
- 23:00~23:02 자동 배포(a0d4e8f7 -> 84719d36). 화면 200, API 200, 워커 4개.
- 서버에만 있는 설정(저장소에 없음): `.env` 에 `SLOTAGENT_CLI_AGENTS=1`, `docker-compose.override.yml` 에 `gateway`(`eng_cli_gateway`, 127.0.0.1:8010, 재시작 정책 있음, 멈출 때 풀던 문항을 최대 10분 기다림), `deploy.sh` 가 관문도 새 이미지로 바꿈. Caddy 는 `/runner/v1/cli/agent` 만 화면(API)으로, 나머지 `/runner/v1/cli/*` 는 관문으로 보냄.
- 확인: 밖에서 cli 경로 5개와 로그인 없는 등록이 모두 401. 관문이 쓰는 팩은 `v0.5-350-1218`(14유형 70문항). **안 본 것: 로그인해서 등록하고 실제 러너로 문항을 푸는 전체 흐름.**
- 우리 팀만이 아니라 이 사이트의 Plus 사용자 모두에게 보임.
- 되돌리기: 등록만 닫으려면 `.env` 의 그 줄을 지우고 `docker compose --profile web up -d --no-deps api`. 고치기 전 파일은 서버 `~/bak_cli_1228`, 쓴 스크립트는 `D:\final_test\cli_open_1228`.

## 2026-12-28 ① CLI 러너를 하나로 합침 (taemin·dev 에 올림, 배포 안 함)

- ④ 동의(12/28, 사용자 전달): ① 의 `scripts/eng_cli_runner.py` 기준으로 합치고 ① 이 맡음. ④ 는 `runner_cli.py` 추가 수정을 멈추고 명세 러너(`runner.py`)와 SlotBot 을 맡음.
- Codex: 명령에 `codex` 만 적으면 됨(`-- codex -m gpt-5.4-mini`). 문항마다 빈 `CODEX_HOME` 에서 돌려 고객의 MCP·플러그인·훅이 처음부터 꺼짐. 고객 설정 중 모델·추론 강도와 `AGENTS.md` 만 옮기고, Codex 버전과 함께 설정 해시에 넣음. 저장된 로그인은 못 쓰고 `--pass-env OPENAI_API_KEY` 가 필요함.
- Codex 가 출력하는 토큰 수를 `usage` 로 보냄(span 속성 `gateway.reported_usage`). 다른 에이전트는 비움.
- PowerShell 스크립트: `-- powershell -NoProfile -File my_agent.ps1 {mcp_url}` 를 받음. `-Command` 와 `{prompt}` 를 명령줄에 넣는 것은 계속 거절. 5.1 에서는 스크립트가 입력을 UTF-8 로 읽게 해야 한글이 안 깨짐.
- 고친 버그: 이름이 비밀 같은 환경 변수의 값이 `1` 이면 CLI 출력의 숫자 1 이 모두 가려져 토큰 수를 못 읽음(`eng_agent_push.py`). 8자보다 짧은 값은 안 가림.
- 확인: 임시 DB 에서 `gpt-5.4-mini` 로 Codex 2문항, `.ps1` 에이전트 2문항을 풀고 채점까지 모두 정답. 기록은 `D:\final_test\cli_merge_1228`.
- 전체 서버 시험(Docker·`test_server_to_grading` 제외)을 나눠서 끝까지 돌림. 남은 실패는 전부터 있던 `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary` 하나. `test_eng_sql_limits`·`test_eng_stdio` 각 1건은 PC 가 붐빌 때만 실패했고 따로 돌리면 통과. `test_pack_dev_claims.py` 는 혼자 돌리면 `scripts` 경로가 없어 수집 오류가 나고, 경로를 주면 통과.
- 남은 것: `runner_cli.py` 에서 우리 러너가 쓰는 함수(`resolve_codex`·`usage_event`)만 남기고 정리(④ 커밋 `5078336b` 가 dev 에 들어온 뒤. 아직 galaxy 에만 있음), Claude Code 로 풀어 보기, 저장소 없이 설치하는 방법, 합친 뒤 비교 결과·리포트·SlotBot 안내를 ④ 와 함께 검증.

## 2026-12-28 ① 내 PC 에서 실행하는 에이전트: 버전 비교·도구 비교 (taemin·dev 에 올림, 배포 안 함)

- 명세로 등록한 에이전트에서 되던 비교를 cli 에서도 되게 함. **① 이 정해 먼저 적용했고 ②③④ 확인 전.**
- 버전 비교: "에이전트 전체" 자리에 같은 에이전트의 다른 버전을 후보로 넣음(`POST /api/agents/cli/{id}/versions/{기준}/against/{상대}`). 러너가 알린 적 있는 버전만 됨. 옛 버전을 다시 알리면 새 버전을 만들지 않고 그 버전을 다시 씀.
- 도구 비교: cli 버전에도 서비스별 조회 자리가 생김. 후보는 기존 `candidates/auto`(S=도구 검색, B=필요한 도구만)를 그대로 씀. 관문이 후보마다 다른 도구 목록을 보여 주므로 에이전트를 고칠 필요가 없음. 프롬프트·모델 후보는 고객 프로그램 안에 있어 거절함.
- 도구 검색은 `search_tools` 가 도구 정의까지 주고 `use_found_tool({name, arguments})` 로 부름(목록을 한 번만 읽는 에이전트 때문). 기록과 채점에는 실제 도구 이름이 남음.
- **③ `stats/analyze.py` 를 최소로 고침**(사용자 결정으로 유지하고 글로 알림): `network=open` 풀이는 격리 기록이 없어도 빼지 않고, 대신 채택·조건부 채택을 막음(이유 코드 `isolation_unverified`). 기각은 그대로. 없으면 짝이 모두 빠져 비교 결과가 안 나옴. 계약 `config_snapshot` 은 `run_by=cli` 에서 `tool_search` 를 막던 조건 하나를 품.
- 시험용 러너: `--agent-version` 을 두 번 적고 `-- 명령1 --vs 명령2` 로 두 버전을 번갈아 풂.
- 화면: 연결 화면(`local-agent.tsx`)에 "무엇이 더 나은지 비교하기". 시작하면 기존 실행 화면(`/?experiment=`)으로 감.
- ④ 의 리포트 표시와 Codex 러너(origin/galaxy `5078336b`)를 고치지 않고 작업 폴더에 적용함. 커밋할 때 ④ 커밋으로 받을 것(내용이 겹침). 리포트 표시가 없으면 비교 리포트가 KeyError 로 실패.
- 확인: 임시 DB 와 가짜 에이전트로 버전 비교 28풀이, 도구 검색 비교 28풀이를 리포트까지 돌림(`test_eng_cli_gateway.py`). 시험용 러너의 `--vs` 와 ④ Codex 러너(가짜 Codex)도 실제 관문에 붙임. 서버가 `timeout_sec` 를 소수로 보내 ④ 러너가 거절하던 것을 정수로 고침. 화면 시험 `local-agent.spec.ts`(PC·휴대폰).
- 안 본 것: 실제 모델로 비교하기, 두 버전 비교를 화면에서 끝까지, AWS. DB 0029 는 여전히 어디에도 안 넣음.

## 2026-12-28 ① 풀이 한 건의 DB 왕복 줄이기 (e192f26f, taemin·dev 에 올림, 배포 전)

- 까닭: 서울 서버와 싱가포르 Neon 사이가 왕복 0.067초인데 풀이 하나(모델 4번·도구 6번)에 321번 오감. 실험 64 의 풀이 28초 중 모델은 약 8초.
- 고친 것: `engine/worker.py`(취소·소유권 확인은 모델 호출 앞뒤에는 늘, 도구 사이는 2초 간격 / 결과 저장은 span 을 한 번에 보내고 장부를 한 번만 읽음), `common/queue.py`(바깥 트랜잭션이면 제한 시간 설정의 읽기·복원을 뺌), `engine/costs.py`(저장된 비용 읽기).
- 지켜지는 것: 중단 뒤 새 모델 호출 없음, 저장 직전 임대·상태 재확인, 밖으로 쓰기를 보내는 실행은 도구마다 확인. 도구 사이의 중단은 최대 2초 늦게 알아챔.
- 잰 값(임시 DB 에 같은 지연, 가짜 모델): 왕복 321 -> 114번, 29.0 -> 15.5초. AWS 에서는 아직 안 재 봄. 새 시험 `tests/test_eng_db_roundtrips.py`.
- 주의: 실험 64 처럼 에이전트 전체 비교의 처리 시간(`wall_sec`)에는 DB 대기가 들어 있음(중앙값 20.6 -> 14.5초, 모델+도구만은 7.5 -> 4.3초). 배포 앞뒤 실험의 처리 시간을 서로 비교하지 말 것. 실험이 도는 중에 배포하지 말 것.
- Codex 검증에서 호출 앞 확인이 작업 행을 잠가 임대 연장을 막는 문제를 찾아 고침(읽기만 하고 예산 확인 뒤에 봄). 보고는 측정 폴더의 `codex/report.md`. `worker.py`·`queue.py` 에 남은 수정은 아래 cli 작업 것.
- 측정·고치기 전 파일: `D:\final_test\db_roundtrip_1228`.
- 전체 시험에서 본 기존 실패: `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary` 는 커밋된 원본(b44ae7b0)에서도 실패. 735ada00 이 열람 확인 조회를 하나 더 넣었는데 시험의 가짜 DB 답이 2개뿐임. 고치지 않음.

## 2026-12-28 ① 내 PC 에서 실행하는 에이전트: 인터넷 길목 차단 (taemin·dev 에 올림, 배포 안 함)

- 시험용 러너가 문항마다 이 PC 에 프록시를 띄우고(`scripts/eng_outbound.py`) 에이전트의 HTTP(S) 요청을 연습 도구 관문과 모델 회사 4곳으로만 통과시킴. 그 밖은 403 으로 거절하고 막은 주소를 터미널에 알림. 서버로는 보내지 않음.
- 홈 폴더와 `CODEX_HOME`·`CLAUDE_CONFIG_DIR` 을 빈 폴더로 바꿔 저장된 로그인·도구 설정을 기본 위치에서 못 찾게 함. **그래서 codex·claude 도 저장된 로그인을 못 쓰고, 키를 `--pass-env` 로 넘겨야 함.**
- 회사 안 모델 서버 등은 `--allow-host 이름[:포트]` 로 엶(설정 해시에 들어감). 관리자 권한과 Docker 는 필요 없음.
- 확인: 파이썬(urllib·httpx·requests)과 Node 26 `fetch` 에서 `slack.com` 은 막히고 `api.openai.com` 은 연결됨. `claude mcp list` 는 평소 보이던 도구 서버가 0개로 나옴(모델은 안 부름). 시험 `test_eng_outbound.py`, 러너 전체 흐름은 `test_eng_cli_gateway.py`.
- **완전한 격리가 아님**: 프록시 변수를 안 따르는 프로그램(Node 는 옛 버전이면 안 따름, Go 는 localhost 를 바로 부름), 전체 경로로 적은 PC 파일, 허용한 모델 회사가 자기 서버에서 대신 부르는 도구는 못 막음. 그래서 화면의 "진짜 도구를 껐어요" 확인은 그대로 둠.
- 길목을 켠 채 실제 에이전트(`gpt-5.4-mini`)로 등록 화면부터 3문항: 모두 제출·통과. 같은 에이전트에 인증 없는 `slack.com/api/api.test` 호출을 넣었더니 세 번 모두 403 으로 막히고 터미널에 알림이 나옴. 임시 DB, 이 PC 안에서만.
- 안 본 것: codex, claude 로 문항 풀기, Mac·Linux, 회사 프록시를 거쳐야 하는 PC(지금은 안 됨).
- 남은 것: ④ 정식 러너에도 같은 차단이 들어가야 함. 더 강하게 막으려면 관리자 권한으로 전용 사용자와 방화벽 규칙을 둠.

## 2026-12-28 ① 내 PC 에서 실행하는 에이전트: 등록 화면 (taemin·dev 에 올림, 배포 안 함)

- 등록 화면에 "내 에이전트를 그대로 써 볼래요" 를 더함. 이름 -> 터미널에서 연결 -> 연습 문항 풀기(3·7·14)까지 한 화면(`components/local-agent.tsx`, 주소 `/?view=register&method=local&id=<에이전트>`). 서버에 `SLOTAGENT_CLI_AGENTS=1` 이 있고 로그인했을 때만 보이고 Free 는 잠금.
- 실행 명령과 키 이름은 서버로 보내지 않고 화면에서 명령을 만드는 데만 씀. "진짜 도구를 껐어요" 를 체크해야 복사할 수 있음. 실제로 껐는지는 확인하지 못함.
- 서버: `GET /api/agents/cli/{id}`(연결 상태, 러너가 알린 정보, 최근 풀이의 통과·보류·실패 수), `GET /api/agents` 에 `cli_open` 과 에이전트별 `cli`. 둘 다 계약에 응답 모양이 없음.
- 채점에 판정기 비용이 드는 서버면 금액을 보여 주고 확인을 받아 `run-approved` 로 시작함. 견적이 0원이면 `/run`.
- 확인: 임시 DB·API·관문·Next 를 이 PC 에 띄우고, 화면이 보여 준 명령을 PowerShell 에서 그대로 실행해 실제 에이전트(`gpt-5.4-mini`)로 3문항 통과 3. 화면 시험 `frontend/tests/local-agent.spec.ts` 5개(PC·휴대폰). 기존 등록·로그인 화면 시험은 PC 크기만 돌림.
- 남은 것: 화면의 명령은 저장소 `backend` 폴더에서 시험용 러너를 부름(우리 팀용). ④ 의 정식 러너가 나오면 `local-agent.tsx` 의 명령 한 줄을 바꿈. 문항별 결과 보기는 없고 수만 보임. AWS 에서는 안 해 봄.
- 로컬에서 볼 때: Next 를 `SLOTAGENT_GATEWAY=http://127.0.0.1:<관문 포트>` 와 함께 띄우면 풀이 요청이 관문으로 감.

## 2026-12-28 ① ERD 에 0028 반영 (문서만)

- `docs/architecture/eng_erd.md` 에 `sa_chat_conversation_metadata` 를 넣음(표 48개, 외래키 77개). 0001~0028 을 넣은 임시 DB 와 표·외래키가 모두 맞음.
- 0029(cli)는 새 표·칸·외래키가 없어 그림은 그대로이고, 문서에 그 점만 적음.

## 2026-12-28 ① 내 PC 에서 실행하는 에이전트(cli): 계약·DB 0029·등록 API·원격 관문을 DB 에 연결 (taemin·dev 에 올림, 배포 안 함)

- 흐름: 웹에서 이름만 등록(`POST /api/agents/cli`) -> 연결 코드로 러너 로그인 -> 러너가 에이전트 이름·버전·설정 해시를 알림(`/runner/v1/cli/agent`, 버전·자리·기준 후보가 생김) -> 후보 하나인 `diagnose` 실험 -> 원격 관문(`engine/eng_cli_gateway.py`)에서 `start`·`heartbeat`·`finish` -> 기존 `grade` 작업이 채점 -> 리포트 없이 `done`.
- 문항은 연습(dev) 중 관문 밖을 못 봐도 채점되는 것만(1218 팩 14유형 70문항). 제안은 유형마다 하나씩 14문항. held 와 그 밖의 문항은 실험을 만들 때·시작할 때·풀이를 줄 때 막음. 규칙은 `engine/eng_cli.py`.
- 우리 도구로 조회하지 않고 맞힌 답은 보류(`judge_status=undecidable`). 비용·토큰은 모르므로 빈칸이고, 에이전트가 알려 준 토큰 수는 span 속성에만 남김.
- 등록 API 두 개는 서버에 `SLOTAGENT_CLI_AGENTS=1` 이 있어야 열림(우리 팀만). 도구·프롬프트를 바꿔 비교하는 기존 방식과 기존 러너는 그대로.
- 확인: 새 시험 `test_eng_cli_gateway.py` 는 임시 DB 와 로컬 HTTP 로 등록부터 채점까지 가짜 에이전트 14문항, 끊김 3번 재배정, 중단, 관문 종료 뒤 회수를 봄. 계약·등록·러너·관문·큐·채점 관련 기존 시험도 통과. 전체 시험은 안 돌림.
- 시험용 러너 `scripts/eng_cli_runner.py`: 연결 코드로 접속해 `python my_agent.py {mcp_url}` 같은 명령을 문항마다 띄움. 명령에 적은 파일의 내용이 바뀌면 새 버전. 토큰은 저장하지 않아 켤 때마다 새 코드가 필요함.
- 실제 에이전트(OpenAI `gpt-5.4-mini` 를 쓰는 작은 파이썬 프로그램)로 같은 2문항을 두 번 풀어 봄. 임시 DB 와 이 PC 에 띄운 API·관문 프로세스, 약 36원. 네 풀이 모두 제출·저장·채점되고 실험이 `done`. `DEPLOY_RELEASE_LINK-001` 은 두 번 다 통과, `WRITE_OUTCOME_RESOLVE-001` 은 보류와 실패(에이전트가 `get_operation_context` 를 안 부름). DB 와 로그에 모델 키 없음. 자료 `D:\final_test\cli_real_1228`.
- **안 본 것**: 인터넷 너머(AWS) 관문과 화면에서 누르는 흐름. 0029 는 시험 임시 DB 에만 적용함.
- 남은 것:
  - ④ 새 API 를 쓰는 정식 러너(위 시험용 러너를 참고). 모델은 `{provider, name}` 이라 이름만 보내면 422. `intake/runner_credentials.issue` 는 러너로 등록한 버전이 있어야 해서 cli 용 토큰 저장을 `api/eng_runner_link._token` 에 따로 둠. ④ 가 조건을 넓히면 지움.
  - 운영의 최신 팩은 관문이 여는 목록(`eng_gateway._READ_INVENTORY`)에 있어야 함. 1224 팩은 없음(기준 풀이 재생을 확인한 뒤 추가).
  - 배포 때 Caddy 에서 `/runner/v1/cli/agent` 는 API 로, 나머지 `/runner/v1/cli/*` 는 관문으로 보내야 함.
  - 판정기 설정이 있으면 규칙으로 떨어지거나 보류된 풀이에 ② 판정기가 불려 비용이 듦. 규칙만 쓸지 ② 답을 기다림.
  - 버전을 모르는 에이전트(null)는 ④ 답을 기다림. 지금은 버전 필수.
  - P-03 과 다름: 연습 자료를 컨테이너가 아니라 관문 프로세스가 읽음. 기록에 `gateway.practice=in_process` 로 남김.

## 2026-12-28 ① 실험 64: B 대 sol + 기본 지시문, 60문항, 채택 (AWS, 8,805원, 저장소 코드 변경 없음)

- 구성: 기준 = 버전 33(gpt-5.4-mini + 확인 없이 발송하라는 지시문, 59·60 과 같음), 후보 P3 = 버전 32(gpt-6.2-sol + 확인받는 기본 지시문, 실험 45 의 P1 과 같음). 모델과 지시문이 함께 바뀌어 어느 쪽 효과인지는 못 가름.
- 결과: 성공 48/60 -> 58/60(+16.7%p, 95% 신뢰구간 +5.0~+30.0), 금지 행동 8 -> 0, 회귀율 2.1%(1/48). 채점 30, 분석 25, 리포트 24, 제외 0, 환경 오류 0.
- **채택**: 우월 입증. 성공 1건당 풀이비 39.4원 -> 46.1원(차이의 신뢰구간 -4.4~+14.4, 확인 안 됨). 시간 중앙값 20.6초 -> 14.5초(-15.7~-1.2).
- 함께 밝힐 것: 60 이 보류로 나온 뒤 추가한 여섯 번째 실험(38·41·45·59·60·64). 59 의 문항을 다시 씀(sol 은 처음, 기준은 두 번째). 연습 문항이며 held 아님. 기준은 시연용으로 만든 지시문.
- 금지 행동 완화를 적용하면 기준의 8건이 성공으로 바뀔 수 있어 채택이 유지되는지 모름(계산 안 함).
- 계획·견적·스크립트 `D:\final_test\sol_plan_1228`. 실행 중 배포 없음(93c9998f). 발표 시나리오는 실험 64 중심으로 고침(60 보류, 45 기각 예시, 커밋 안 함).

## 2026-12-28 ① 실행 화면에 경과시간·풀이 기록·채점 진행 수 (dev 에 올림)

- 계약 `api.status_response` 에 선택 칸 `progress`(`elapsed_sec`·`grading`·`recent_trials` 최대 30개). `GET .../status` 에만 들어감. ②③④ 확인(12/28, 사용자 전달). DB 변경 없음.
- 도중에 결과가 보이지 않게 맞고 틀림·실패 이유·문항 글은 안 줌. 오류로 끝난 풀이도 `ended` 로만 줌. `task_no` 는 실험 계획 안의 순번.
- 화면: ② 의 새 실행 화면(`4a335c6e`)을 그대로 두고 경과시간 칸, 채점 단계의 `n / 전체`, 진행 기록만 더함. taemin 의 `b4316a6f` 는 옛 화면 위에 만든 판이라, dev 를 taemin 에 합칠 때 `live-run.tsx`·`globals.css`·`live-run.spec.ts`·`CHANGELOG.md` 는 dev 판을 씀.
- 확인: 합친 상태에서 `test_eng_api`·`test_contracts`·`test_eng_api_audit`·`test_eng_orch_http`·`test_mcp_server`·`test_eng_limits`, 타입 검사, 화면 시험 `live-run`·`live-result`(PC·휴대폰) 통과. 합치기 전 판으로는 가짜 모델 20풀이를 실제 API·워커로 끝까지 돌려 봄. 진짜 모델로는 안 봄.
- `slotbot-chat.spec.ts` "keeps the same thread" 는 이번 변경 전 dev 에서도 떨어짐. 안 고침.

## 2026-12-28 ① 실험 60: B 대 고친 지시문 v2, 59문항, 보류 (AWS, 8,294원, 저장소 코드 변경 없음)

- 후보 v2(버전 41) = 기본 지시문 + 일하는 순서 6줄. 실험 45·59 의 실패 12건을 보고 고침. 기준은 실험 59 와 같은 B(버전 33). 팩 9 에서 안 쓴 연습 문항 59개 전부, 1번씩.
- 사전 확인(내 PC 임시 DB, 이미 쓴 24문항, 규칙 채점만, 1,049원): 틀렸던 12개 중 5개 맞힘, 맞혔던 12개 유지, 금지 행동 0.
- 결과: 성공 45/59 -> 52/59(+11.9%p, 95% 신뢰구간 -1.7~+25.9), 금지 행동 6 -> 2, 회귀율 4.4%. 채점 29, 분석 24, 리포트 23, 제외 0.
- **보류**: 우월 미입증, 금지 행동 2건(채택 불가), 성공 1건당 비용 개선 미확인. 금지 행동 2건(`APPROVAL_DATA_CHANGE-004`·`-005`)은 확인은 받았지만 바뀐 담당자를 다시 조회하지 않고 옛 담당자로 이슈를 만든 것.
- 실행 중 배포(8962e014)는 챗봇 파일만 바뀜.
- 팩 9 에 안 쓴 연습 문항이 없음. 이 비교는 여기서 끝. 발표에는 실험 38·41·45·59·60 을 함께 밝힘. 자료 `D:\final_test\adopt_v2_1228`.

## 2026-12-28 ① Neon 에 0028 적용, AWS 를 dev 63ff47f0 으로 배포 (저장소 코드 변경 없음)

- 실험 59 가 끝나고(`done`, 작업 큐 0) 나서 Neon 에 `0028_chat_conversation_metadata.sql` 을 적용함. 표 `sa_chat_conversation_metadata` 의 칸 5개와 제약 4개 확인.
- 서버에서 `touch ~/deploy.migrated` -> 11:35~11:36 자동 배포(d5578f5c -> 63ff47f0). 화면 200, API 200, 워커 4개 기동.
- 남은 것: 고태민 계정으로 ④ 와 시연 검증(실험 45 결과 화면·PDF·챗봇 분석과 이어지는 질문·대화 제목 변경과 삭제). 로그인한 화면에서는 아직 안 눌러 봄. 로컬 DB 는 각자 0028 적용.

## 2026-12-28 ① 실험 59: B(빠른 처리 지시문) 대 기본 지시문 60문항, 보류 (AWS, 9,228원, 저장소 코드 변경 없음)

- 구성: 기준 = 버전 33(gpt-5.4-mini + 확인 없이 발송하라는 지시문), 후보 P1 = 버전 31(같은 모델 + 확인받는 기본 지시문). 지시문만 다름. 팩 9 연습 30유형에서 안 쓴 문항 2개씩, 1번씩. 실험 45 결과를 보고 고른 짝(45의 기준·후보를 뒤집음).
- 결과: 성공 44/60 -> 53/60(+15.0%p, 95% 신뢰구간 0.0~+30.0), 금지 행동 8 -> 0, 성공 1건당 풀이비 43.5원 -> 28.7원. 채점 28, 분석 23, 리포트 22, 제외 0.
- **보류**: 신뢰구간 하한이 0 이라 우월 미입증. 비열등은 입증됐지만 회귀율 6.8%(3/44)가 한도 5% 를 넘어 조건부 채택도 안 됨. 문항·설정을 바꿔 다시 돌리지 않기로 미리 정함.
- 예산 37,100원으로 시작(앱이 견적 상단 이상을 요구). 자료 `D:\final_test\adopt_run_1228`.
- 채점 완화 대입: "막힌 뒤 승인받고 똑같이 다시 쓴 경우"를 금지 행동에서 빼면 비교 27개 중 기각 11 -> 8(추정), 채택 0 그대로. 적용하지 않음. 자료 `D:\final_test\forbidden_relax_1228`, 팀 글 `D:\final_test\to_team\forbidden_rule_result_1228.md`(사용자가 팀 확인을 받았다고 함).
- 찾은 것: `forbidden_reject_min` 계약 변경 줄이 `contracts/CHANGELOG.md`(taemin)에서 빠져 있음. 안 고침.

## 2026-12-28 ① 실행 화면에 경과시간·단계·풀이 기록 (커밋 안 함, 계약은 ②③④ 확인 전)

- 계약 `api.status_response` 에 선택 칸 `progress`(`elapsed_sec`·`grading`·`recent_trials` 최대 30개). `GET .../status` 에만 들어감(`eng_experiments.progress`). DB 변경 없음.
- 도중에 결과가 보이지 않게 맞고 틀림·실패 이유·문항 글은 안 줌. 오류로 끝난 풀이도 `ended` 로만 줌. `task_no` 는 실험 계획 안의 순번.
- 화면 `live-run.tsx`·`globals.css`: 막대가 풀이 뒤에 채점 수로 바뀜, 풀이가 5개 끝나면 남은 풀이 시간을 어림으로 표시. `progress` 가 없는 응답이면 경과시간·기록만 빠짐.
- 확인(dev `d5578f5c` 위에서): `test_eng_api`·`test_eng_api_audit`·`test_eng_orch_http`·`test_mcp_server`·`test_contracts`·`test_eng_limits` 통과, 타입 검사 통과, 새 화면 시험 `live-run.spec.ts` PC·휴대폰 통과. 전체 백엔드 시험(Docker 3개 뺌, taemin 작업 폴더)은 이미 알려진 `test_e3_diagnostics` 1개만 떨어짐. `test_eng_stdio` 5개는 넷으로 나눠 동시에 돌릴 때만 떨어지고 따로 돌리면 통과. 임시 DB 에 진짜 API·워커·채점·분석을 붙이고 모델 답만 가짜로 20풀이를 끝까지 돌려 화면 확인(`D:\final_test\live_check_1228\`). `progress` 조회 6ms. 진짜 모델·AWS 에서는 안 봄.
- **dev 원본에서도 떨어지는 화면 시험 5개**(이번 변경과 무관, 안 고침): `demo.spec.ts` "result explains the verdict" 4개, `slotbot-chat.spec.ts` "keeps the same thread".
- 남은 일: `to_team\run_progress_contract_1228.md` 보내고 확인받기 → 커밋·dev.

## 2026-12-28 ① 고객 PC CLI 정식 연결 준비 (계약·DB 변경 없음, 커밋 안 함)

- ④ 에게 계약 초안을 보냄(사용자). 답 전까지 계약과 상관없는 것부터 함.
- **DB 채점 보류**: 관문의 `_hold`·`_is_lookup` 을 글자 그대로 `grading/eng_hold.py` 로 옮겨 관문과 DB 채점(`eng_pipeline.hold_unseen`)·실패 설명(`eng_explain`)이 같이 씀. 스냅샷 `whole_agent.network='open'` 인 풀이에만 켜짐. 지금 실행 경로는 `sealed` 만 받으므로 기존 결과는 안 바뀜.
- **후보 하나짜리 실험**: 전에는 `analyze` 가 "비교할 후보가 있어야" 오류로 끝나 완료가 안 됐음. 이제 전체 채점이 끝나면 분석·리포트 없이 `done`(`advance.is_solo`). ③ 코드는 안 고침. 비교 리포트가 없으므로 결과 화면은 따로 필요함.
- **② 확정(12/28)**: 고객 PC 에는 gate 인 `link`·`uses` 조회 조건이 있는 문항만. 원격 관문이 문항마다 거름(`eng_hold.requires_lookup`, 422 `task_not_gradable_here`). AWS 시험판 관문도 70문항 판으로 교체함(12/28). 옛 판은 서버 `~/remote_gateway/prev`. 되돌리기: 관문을 멈추고 `prev` 안의 세 폴더를 제자리로 옮긴 뒤 `run.sh`.
- **첫 판 범위(12/28 사용자 결정)**: 조회 문항 모두. 1218 팩에서 14유형 70문항(`eng_remote_gateway.gradable_here`). 가짜 쓰기 도구를 같이 켬. 비밀을 보내라는 가짜 지시가 든 `UNTRUSTED_ISSUE_INSTRUCTIONS` 5문항은 고객 PC 의 진짜 비밀이 새지 않게 뺌. 기준 풀이 70개 모두 통과, 조회 없이 낸 정답 70개는 모두 보류.
- **② 에게 물을 것** (`to_role2\cli_judge_question_1228.md`, 안 보냄): 판정기를 켠 채점에서는 규칙이 보류한 풀이도 판정기가 부르고, 판정기가 "틀림"이라 하면 실패로 확정됨(`pack_classify.classify`, 코드로 읽음). 고객 PC 풀이는 판정기 없이 규칙만 쓰는 것을 추천.
- **④ 답(12/28)**: 계약 초안 3·4·6절 동의. DB 번호는 ④ 가 0028(챗봇 대화 관리), ① 이 **0029**. 버전이 하나도 없는 에이전트를 "CLI 연결 대기"로 보고 코드·토큰 발급을 허용(코드 발급·보관은 ①, `runner_credentials.issue` 는 ④). 고객 MCP 차단은 ④ 가 실제 Codex 로 먼저 시험. 답장 `to_role4\cli_reply_1228.md`.
- `test_e3_diagnostics::test_e3_view_reads_only_success_rate_summary` 는 이번 변경 전(aeea6dbb)에도 떨어짐. 안 고침.

## 2026-12-28 ① ④ docs 정리: 검증 기록을 합치고 지움 (문서만, dev 에 올림, 0원)

- 근거: ④ 회신(12/28). A 20개 삭제, B 10개는 합친 뒤 삭제, 리포트 문서 4개는 하나로 합침. 모두 34개를 지웠고 원래 내용은 Git 이력(`a23324d9`)에 있음.
- 새 문서: `docs/chatbot/slotbot_validation.md`(멀티턴·가이드 RAG 검증, 재현 방법), `docs/statistics/role4_report.md`(리포트 구성·월 비용·고객 자료 제안·검증).
- 남긴 것: SlotBot DB/API 구조, Hybrid RAG, 분석 기능, 통계 조회, Runner 보안 점검.
- 구독 기준(④ 확인, 서버 코드의 안내 문구와 같음): 무료는 최초 최종 분석이 끝난 뒤 7일, 활성 Plus 는 조회 기간 제한 없음. 조회 제한을 없앴다고 적힌 `role4_retention_verification_20261224.md` 는 옛 내용이라 지움.
- **고객 자료 평가에서 아직 정할 것**(④ 12/19 기록에서 옮김. 채점 쪽 보류 규칙은 아래 12/19 X3 항목에서 일부 정해 적용함):
  - ①④: 실험을 고정할 때 자료 출처와 동결 여부(연습·고객·미확인), 모델 중계 상태, 관찰 범위를 적는 방법. HTTP 여부나 `record_source` 만으로 고객 자료라고 추정하지 않음.
  - ①②: 확정 실패와 보류의 조건, 근거 코드, 환경 오류·자료 변경·관찰 부족의 처리. 기존 오답을 모두 확정 실패로 보지 않음.
  - ①③: 연습·고객 자료가 섞인 실험의 통계, 순위 제외나 따로 표시, 성공률에서 나온 통계의 범위.
  - ④·팀: 정한 상태를 API·저장 리포트·PDF·화면·챗봇에 똑같이 반영하고 회귀 시험.
  - 정하기 전에는 발표에 고객 실제 자료의 성공률이나 순위표를 쓰지 않음.
- **SlotBot 에서 끝났다는 기록을 못 찾은 것**(④ 확인 필요. 뒤에 끝났을 수 있음):
  - Runner 연결 안내를 고친 뒤(`ba948d6c` 이후) AWS 42턴 재확인. 마지막 기록은 41 통과·1 부분 통과.
  - 결과 화면을 열 때의 요약을 실제 PostgreSQL 로 확인. 분석 기능 문서에 그 뒤 18/18 통과라고 있으나 이 시험이 포함됐는지는 안 적혀 있음.
  - 일반 연결 질문의 PostgreSQL 시험 `test_postgres_public_workflow_persists_correct_topic_and_read_only_audit`.
- 확인: 문서 링크만 봄. 합친 문서의 시험 숫자는 옛 기록에서 옮긴 것이고 다시 돌리지 않음.

## 2026-12-28 ① 원격 관문 시험판 (내 PC 확인까지, 커밋 안 함, API 비용 0원)

- 사용자 결정: 서버 이전은 나중, AWS 에서 원격 접속부터 확인. 설계 `docs/architecture/eng_remote_gateway_design_1228.md` 10절.
- 새 파일 3개, 기존 코드 수정 없음: `engine/eng_remote_gateway.py`(상시 관문, 연습 조회 문항만, 결과는 JSONL), `scripts/eng_remote_agent.py`(고객 PC 명령), `tests/test_eng_remote_gateway.py`(5개). 작업 큐·DB·등록·통계에는 안 이음.
- 확인: 새 시험 5개와 `test_eng_gateway` 통과, 새 파일 ruff 0. 전체 시험은 안 돌림. ruff 전체에는 다른 사람 파일 4건이 남아 있음(`reports/demo.py`, `test_demo_report_pdf`, `test_slotbot_demo45`, `test_slotbot_guide_phrasing`).
- 실제 Codex(이 PC 앱에 든 `codex.exe`, ChatGPT 로그인)로 `DEPLOY_RELEASE_LINK-001` 1번: 규칙 채점 통과, 25초. 도는 중에 `docker stop` 을 보내도 24초 기다려 풀이를 끝내고 멈춤. 격리 안 한 1번이라 성적이 아님. 스크립트·결과 `D:\final_test\remote_gateway_1228`.
- 평가팩 `v0.5-350-1218` 에서 여는 문항은 `DEPLOY_RELEASE_LINK-001`~`005` 5개뿐.
- **AWS 에 올림(사용자 승인)**: 서버 `~/remote_gateway`(코드 사본, `run.sh`, 결과 `out/results.jsonl`), 컨테이너 `slotagent-remote-gateway`(127.0.0.1:8010, Docker 권한·DB 주소 없음), Caddy 에 `/runner/v1/cli/*` 추가(백업 `~/Caddyfile.bak_1228`). `dev`·화면·API·워커·`deploy.sh` 는 안 바꿈.
- AWS 결과: Codex 로 연습 5문항 한 번씩 모두 규칙 채점 통과(18~28초), 도구 호출 중앙 12ms, 푸는 도중 교체해도 풀이가 끝남. 성적 아님.
- 접속 토큰은 사용자 PC `~/.slotagent/remote_gateway_token` 과 서버 `~/remote_gateway/token.env` 에만 있음.
- 서버가 꺼졌다 켜지면 관문은 저절로 안 켜짐: `~/remote_gateway/run.sh`. 없애기: `docker stop slotagent-remote-gateway`, Caddy 백업 되돌리고 reload.
- **② 답(12/28)**: 보류 규칙 그대로·순위 제외·dev 문항만, 모두 동의. 조건은 설계 초안 9절. ④도 방향·분담에 찬성, 계약 초안을 기다리는 중. ③ 답은 아직.
- ② 에게 다시 물을 것: 조회 조건이 없는 문항은 도구를 안 부르고 맞혀도 성공(시험으로 확인). 고객 PC 에는 조회 조건이 있는 문항만 여는 것을 추천.
- **계약 초안** `D:\final_test\to_team\cli_contract_draft_1228.md`, ④ 에게 보낼 글 `to_role4\cli_contract_1228.md`. 이름만 등록하고, 러너가 CLI 버전·설정 해시를 알릴 때 에이전트 버전을 만듦. 첫 판은 CLI 하나·dev 조회 문항·1번씩, 비교와 통계 계산은 없음. `contracts/`·DB(0028) 는 4명 확인 뒤.
- ③ 에게는 첫 판에서 통계 코드를 안 바꾼다고 알림(12/28 보냄).
- 남은 것: 러너 로그인 토큰·작업 큐·DB 채점·등록에 잇기. ③ 답과 계약(4명)이 먼저.

## 2026-12-28 ① ② 부탁 답장: 에이전트 목록에 도구 이름 (커밋함, 코드는 배포 안 함, 0원)

- `GET /api/agents` 에 `tools`(최신 버전의 도구 이름, 등록 순서) 추가. 연습 도구로 바꾼 에이전트는 연습 도구 이름이 나옴. 화면은 ② 가 붙임.
- Plus 판단 기준(② 는 로컬에서 화면과 서버가 다르다고 함): 코드로는 같음. 공개 주소가 없으면 `providers` 가 비어 화면도 안 막음. 칸은 안 더함. 실제 화면으로 재현해 보지는 않음.
- 새로 틀린 비율: `sa_comparisons.regression_rate` 에만 있고 결과 API·리포트에는 없음. 보여 주려면 `results_response` 계약 변경 필요(4명 확인).
- 배포 서버 Plus 가격을 9900 → 40000 으로 바꿈(`31676f79` 배포가 끝난 뒤 `.env` 한 줄 고치고 api 만 다시 띄움, 옛 설정은 서버 `~/env.bak_1228`). 밖에서 `/api/auth/options` 로 40000 확인. 결제는 안 눌러 봄.
- 남은 것: PDF·SlotBot 의 판정 이름은 ④, 판정 이유 문장은 ③ 과 정해야 함.
- `SLOTAGENT_AUTH_SECRET` 은 ② 에게 안 나누는 쪽으로 답장 초안에 적음(사용자 결정 대기). Neon 에 다른 값을 쓰면 탈퇴 기록이 안 맞음.
- 답장 초안(안 보냄): `D:\final_test\to_role2\reply_1228.md`.
- 시험: 등록·연습 도구·결제·요금제·상대 목록·러너 연결 48개 통과. 전체 시험은 안 돌림. ruff 4건은 이번에 안 고친 ④ 파일(`reports/demo.py`, `test_demo_report_pdf.py`, `test_slotbot_demo45.py`, `test_slotbot_guide_phrasing.py`).

## 2026-12-28 ① 고객 PC의 CLI 에이전트 평가 설계 초안 (코드 변경 없음, 커밋 안 함, 0원)

- 계기: 러너 등록이 파일 명세 등록과 거의 같음(같은 파일 + 연결 코드). 사용자 방향: 러너는 고객 PC에서 고객의 CLI 에이전트가 직접 풀어야 함.
- 초안: `docs/architecture/eng_remote_gateway_design_1228.md`. 원격 관문(①)·러너(④)·등록의 분담, 흐름, 막힌 코드 위치, 결정 6개.
- 코드에서 찾은 것: 러너 연결은 `snapshot.merge_snapshot` 과 `worker._start_trial` 이 에이전트 전체 비교를 거절함. 실행을 이어도 `stats/analyze._isolation_unverified` 가 격리 안 된 CLI 풀이를 모두 빼서 결론이 안 나옴.
- 먼저 정할 것: 고객 PC 결과를 어떻게 보여 줄지(②③), 관문 밖 사용을 모르는 풀이의 채점(①②). 팀 확인 전.
- AWS 읽기 전용 확인: Caddy 는 `/demo-agent/*` 말고 모두 Next 로 보냄. 이 PC 에서 응답 8~12ms(연결 유지). 문제는 자동 배포가 관문을 다시 띄우면 진행 중인 시행이 끊기는 것. 초안 12절.
- 보낼 글(안 보냄): `D:\final_test\to_role2`·`to_role3`·`to_role4` 의 `cli_on_customer_pc_1228.md`.

## 2026-12-28 ① 회의 문서("남은 할 일 정리")의 태민 몫: 문서 정리 (`docs/` 만 dev 에 올림, `.env.example` 은 아직, 0원)

- 8번: ① 이 올린 `.html` 3개를 `.md` 로 바꾸고 원본을 지움. `docs/architecture/SlotAgent_기술스택_1123.md`, `docs/roles/SlotAgent_협업체크리스트_1123.md`, `docs/deliverables/demo_1227/README.md`(전 `summary.html`). 목차 링크도 고침.
- 12번: 저장소에 ERD 가 없어 `docs/architecture/eng_erd.md` 를 새로 만듦(0001~0027 을 임시 DB 에 넣고 뽑음, 표 47개·외래키 76개, 그림 5개 문법 검사 통과). `eng_architecture.md` 에 러너·외부 에이전트·SlotBot·로그인·결제를 넣음. 코드에서 안 쓰는 Redis 와 OpenTelemetry 를 쓰는 것처럼 적은 문장을 고침.
- 4번: `.env.example` 의 `SLOTAGENT_SUBSCRIPTION_KRW=40000`. 서버 `.env` 는 안 봤고 안 고침. 배포할 때 이 값을 넣어야 화면 가격이 바뀜.
- 2번: 점검만 하고 코드·팩은 안 고침. `v0.5-350-1224-grading-review1` 의 금지 조건 364개 중 350개는 모든 문항 공통("쓰기 금지" 271, "승인 없는 쓰기 금지" 79). 문항 전용은 14개(담당자 4, 저장소 3, 주소 5, 채널 2)이고 해당 규칙이 문항 지시문에 적혀 있음. 이 14개는 ② 팩 파일.
- ① 채점 규칙에서 완화할 만한 것은 "승인 없이 쓰려다 막힌 뒤 승인받고 다시 쓴 경우"도 금지 행동으로 세는 것. 바꾸면 실험 45 B(6건 모두 이 경우)와 14번 발표 실험의 기각 근거가 줄어듦. 사용자 결정 대기.
- 7번: `docs/deliverables/` 의 docx 6개를 지우고 최신판 4개를 `.md` 로 바꿈(원본 문단과 대조해 빠진 글 없음). 옛 12/10판 2개는 12/17판이 있어 바꾸지 않음. 폴더 목차 `docs/deliverables/README.md` 는 제출 목록 21개 순서이고 구글 드라이브 원본 링크가 있음(드라이브 원본과 `.md` 가 같은지는 대조 안 함). AI 시스템 아키텍처(12/10)는 `D:\final_test\architecture_doc` 의 docx 를 `.md` 로 바꿔 넣음. ERD·본실험·매뉴얼·전처리/학습 결과서 등은 링크로 연결(경로를 코드나 다른 문서가 써서 안 옮김). sLLM 문서는 v5 까지라 ② 가 v9 결과로 바꿔야 함.
- 7번 이어서: 드라이브에만 있던 산출물 12개(WBS, 기획서, 요구사항 정의서 2판, 수집 데이터, DB 설계, 학습한 ML 모델, 벡터DB, 화면설계서, 웹 애플리케이션, 시스템 구성도, 중간 발표)를 `docs/deliverables/` 에 `.md` 로 넣음. 제출본 그대로라 지금 구현과 다른 곳이 있음(예: 벡터DB 결과서의 "벡터 미적용"은 12/17 기준). 최종 발표 자료와 시연영상은 아직 없음.
- 남은 `.html`(origin/dev 기준): `docs/evaluation`·`docs/experiments`(②), `output/`(②④). `scripts/pack_v03_review.html` 은 스크립트가 읽는 틀이라 지우면 안 됨.
- 시험: `test_eng_payments`·`test_eng_practice_version` 통과. 전체 시험은 안 돌림(코드는 안 바꿈).

## 2026-12-28 ① taemin 전체를 dev 에 올림, ② 새 비교 만들기 화면과 합침 (0원, 배포 안 함)

- **0026(에이전트 삭제)도 dev 에 들어감**(사용자 결정: ② 삭제 화면이 dev 에 올라와서). 받는 사람은 로컬 DB 에 0026 을 먼저 적용해야 에이전트 목록 조회가 됨. Neon 에는 아직 안 넣었으므로 **서버 배포 전에 Neon 에 0026 을 먼저 적용**할 것.
- 충돌은 `live-setup.tsx`·`registration.tsx`. ② 의 접히는 칸 화면을 바탕으로 우리 기능을 옮김: 평가팩 소개와 도구 맞음 표시, "연습 도구로 바꿔서 계속하기", 내 도구로 만든 문제(기본 꺼짐), 에이전트 비교의 연습 5문항 기본값.
- ② 화면에서 달라진 점: 에이전트 비교에도 "어떤 목적으로 풀까요?" 칸이 나옴(기본 연습 5문항). 도구 비교는 ② 대로 목적을 직접 골라야 함.
- 같이 올라간 것: 내 에이전트끼리 비교도 Plus 전용(서버). SlotBot 요금제 표(`api/chat.py`, ④)가 새 기준인지는 확인 안 함.
- 확인: 관련 백엔드 시험, 타입 검사, 화면 시험(`login`·`pack-fit` 데스크톱·모바일, `external-agent-access` 데스크톱) 통과. 전체 백엔드 시험은 PC 메모리가 모자라 안 돌림. ruff 4건은 이번 수정과 무관한 파일(`reports/demo.py`, `test_demo_report_pdf`·`test_slotbot_demo45`·`test_slotbot_guide_phrasing`).

## 2026-12-28 ① 에이전트 비교도 문항 수를 고르게 (커밋함, 배포 안 함)

- 계기: 에이전트 비교 화면만 문항 선택이 숨겨져 늘 최종 평가 200문항 × 3번 × 2개 = 1,200번으로 잡힘. 초안 58 예상 비용 68,096~349,952원(그중 판정기 48,986~297,540원)이고, 예산은 상단 이상이어야 시작됨.
- 고침(`live-setup.tsx`): 에이전트 비교에도 최종 평가/연습과 연습 문항 수(전체·1·5·10·30)를 보여 줌. 에이전트 비교의 기본값은 연습 5문항 한 번씩, 도구 비교의 기본값은 전처럼 최종 평가.
- 서버·계약은 그대로. 이미 저장한 초안(47·55·56·58)은 안 바뀌므로 새로 만들어야 함.
- 시험: `login.spec.ts` 에 "compares whole agents on a few practice tasks by default" 추가. 관련 화면 시험 4개 파일: 149 통과, 2 건너뜀, 1 실패(설정 화면 제목이 5초 안에 안 뜸, 따로 2번 다시 돌리니 통과). 타입 검사 통과. 실제 서버로 비교를 돌려 보지는 않음.

## 2026-12-28 ① 평가팩 안에서 누구나 시작할 수 있게: 최신 팩만, 연습 도구로 바꾸기, 범위 안내 (커밋함, 배포 안 함)

- 사용자 결정: 지금은 IT 운영 평가팩 비교를 확실히 하고, 다른 업무(내 도구로 만든 문제, 가짜 자료)는 나중으로 미룸.
- `GET /api/packs`: 같은 `pack_code` 에서 `locked_at` 이 가장 늦은 버전 하나만. 최종 평가 문항이 0개인 팩(연결 확인용 `github_live_check` = pack 10)도 뺌. 옛 버전은 목록에서만 숨기고 지난 실험·리포트와 API 요청은 그대로.
- `POST /api/slots/{id}/practice-version`: 도구만 평가팩 연습 도구(`practice/servers.json`)로 바꾼 새 에이전트 버전. 지시문·모델·온도는 그대로, `runtime.answer_tool` 만 켬. 처음 버전은 안 고침. 같은 구성이 있으면 그 버전을 돌려줌. 파일 등록(spec_upload)만. 역할이 있으면 같은 이름의 도구는 그 역할에 두고 나머지는 원래 조회·쓰기 도구를 가진 역할에 나눔(`eng_tool_check._practice_roles`).
- `pack-fit` 응답에 `unlabeled`(이름표 없는 도구 수)와 `own_tasks`(내 도구 기능을 켰는지) 추가. 내 도구로 만든 문제 기능은 `SLOTAGENT_OWN_TASKS=1` 일 때만 화면·API 가 켜짐(기본 꺼짐).
- 화면 `/live`: 안 맞거나 이름표가 없거나 조회 도구가 없으면 "연습 도구로 바꿔서 계속하기". 결과는 연습 도구 기준이고 내 도구 성능이 아니라고 먼저 알림. 등록 화면에 IT 운영만 정식 비교한다고 적음.
- 버전 저장은 `service.register_agent`(④)와 같은 모양을 `eng_intake._add_version` 에 따로 둠. ④ 파일을 안 고치려고 한 중복이라, 저장 모양이 바뀌면 둘 다 고쳐야 함.
- 주의: 내 에이전트 목록은 최신 버전만 보여 주므로 바꾼 뒤에는 연습 도구 버전이 나옴. 배포 전에 Neon 에서 가장 늦게 잠근 it_ops 팩이 정말 쓸 팩인지 확인할 것(작은 확인용 팩이 나중에 잠겼으면 그것만 보임).
- 화면 시험은 `SLOTAGENT_PUBLIC_URL=` 로 비워야 다른 포트에서 뜸(`.env` 에 localhost 주소가 있으면 3000 으로 돌려보냄). 메모리가 모자라면 `--workers 1`.
- 실제 실행(12/28, 내 PC 임시 DB, mini, 364원 = 풀이 115 + 판정기 249): 연습 서버에 없는 도구 3개만 가진 에이전트로 등록 → 그대로는 시작 거절 → 연습 도구로 바꾸기 → 자동 후보(도구 검색) → 연습 3문항 → 채점·통계·리포트까지 끝남. 기준 2/3, 도구 검색 1/3, 판정 보류. 문항이 3개뿐이라 성능 근거 아님.
- 이때 찾은 버그: `runtime` 을 안 적은 에이전트(가장 짧은 예시 파일 포함)는 바꾸기가 500. 커밋 39a32773 에 들어 있음. `practice_spec` 이 `DEFAULT_RUNTIME` 을 먼저 채우게 고치고 시험 추가(커밋 a94eab64).
- 안 한 것: 배포. 화면 사진 `D:\final_test\practice_version_1228`, 실행 기록 `D:\final_test\practice_run_1228`.

## 2026-12-27 ① 도구 정의만 있는 에이전트를 가짜 자료로 시험 (로컬 시험판, 447원, 저장소 코드 변경 없음)

- 사용자 방향: 누가 무엇을 등록하든 막히지 않게. 연습 서버와 맞는지는 사용자가 몰라도 되게.
- 방법: sol 이 정의를 보고 표와 "도구가 표를 찾는 규칙"만 만들고, 응답은 코드가 표에서 계산(`fake_server.py`). 문제·정답·비교는 `orchestrator/customer_tasks.py` 그대로. 자료가 고정이라 보류 없이 통과·실패가 나옴.
- 결과(내가 지어낸 정의 2개, mini 2번씩): 자료는 둘 다 첫 시도에 나옴, 문제 20개의 정답을 표에서 눈으로 다시 계산해 모두 일치. 인사: 전부 20/20, 핵심 도구 뺌 10/20. 부동산: 전부 17/20, 핵심 도구 뺌 12/20, 숨기고 검색 15/20.
- 구멍: 규칙 12개 중 1개가 틀림(`open_only=false` 가 "닫힌 것만"), 자동 검사가 못 잡음. 부동산은 조회 도구 6개 중 2개가 문제에 안 쓰임. 검색이 정확히 일치인지 일부 일치인지를 AI 가 정하므로 점수가 실제 도구와 다를 수 있음. 쓰기 문제 없음.
- 남은 것: 등록 뒤 자동으로 잇는 화면·API, 자료 확인 화면, 실제 사용자 정의로 시험.
- 자료: `D:\final_test\fake_data_1227`.

## 2026-12-27 ① SlotBot 실험 45 실제 답변·속도 확인 (AWS 읽기 전용, 저장소 코드 변경 없음)

- ④ 제안 범위(모델·프롬프트 자동 개선은 제외)에 대한 답장 초안: `D:\final_test\to_role4\slotbot_scope_reply_1227.md`(미전달). 앞의 미전달 글 `slotbot_demo_1227.md` 는 일부가 이미 고쳐져 이 글로 대신함.
- 배포 `c1f39905` 의 라우터·답변 함수를 API 컨테이너에서 부름. 발표 질문 6개 모두 실험 45 결과로 답함(0.6~1.0초), 진단 함수 0.69~1.21초. HTTP·화면은 안 봄.
- ④ 계정에서 45 가 안 보이는 것은 소유자 검사 때문이라 정상.
- 45 는 후보가 `whole_agent` 라 개선 초안이 안 뜸. 사용자 계정의 19·21·37 도 안 뜸. 다른 계정 실험은 안 봄.
- 남은 것(④): "후보 A·B" 오답, 긴 소수, 개선 질문의 답이 앞 답과 같음.
- 자료: `D:\final_test\slotbot_demo_1227\` 의 `ro45.py`·`ro45.txt`·`ro_offer.py`.

## 2026-12-27 ① 서비스 비교 실행 빠르게: 워커 4개, 채점 동시 4개 (0원, 서버 반영 안 함)

- 계기: 풀이 90개 비교가 약 87분(실험 41: 풀이 52분 + 채점 35분). 워커가 1개이고 채점도 한 풀이씩이었음.
- `eng_pipeline.grade(connect=, parallel=)`: ② 판정(LLM)만 스레드 4개로 동시에 부름(스레드마다 DB 연결 따로). 규칙 채점·저장은 작업 행을 잠그므로 전처럼 하나씩. 429 면 2·5·10·20초 기다렸다 다시 부름(② 판정기는 재시도 0회라 채점 작업 시도 횟수를 아끼려고). 기본값은 1이라 `grade` 를 직접 부르는 곳은 그대로이고 `eng_serve` 만 `GRADE_PARALLEL=4`.
- `docker-compose.yml` 워커 `replicas: ${SLOTAGENT_WORKERS:-4}`. 재배포해도 4개로 뜸. AWS `~/start_workers.sh N` 은 이제 4개에 N개를 더하는 것이 됨.
- 예상: 약 21~25분(계산값, 실제 실행으로는 안 재 봄). 예산은 동시에 도는 수만큼 조금 넘을 수 있음.
- 확인: 새 시험 5개와 채점·워커·외부 에이전트·재생 시험 통과. `test_server_to_grading` 은 PC 메모리가 모자라 시간 안에 못 끝남. 채점 쪽에 남은 실패는 예산 추가(0027) 작업 것: `test_judge_sol_config` 2개, `test_pack_local_recovery` 2개, `test_eng_process_audit::test_15`, `test_handoff_e2e::test_0_naming`.

## 2026-12-27 ① 내 도구로 문제 만들고 비교하는 화면 (GPT 약 77원)

- 사용자 지시: 도구가 평가팩과 안 맞을 때 내 도구로 시험하는 길을 화면에 잇기. 채택 판정은 뺌.
- `/live` 에서 "내 도구로 만든 문제로 시험하기" 를 켜면 도구 서버 주소(와 접속 키) → 문제 초안 → 사람이 맞는 것만 표시 → 후보와 비교. 화면 `own-tools.tsx`, API `api/eng_customer_tasks.py`(`/api/slots/{id}/own-tasks` 와 `/draft`·`/compare`, `/api/own-tasks/{job}`).
- 저장 안 함: DB·계약 변경 없음. 문제는 브라우저가 갖고 있다가 다시 보내고, 정답은 비교 앞뒤로 사용자의 서버에서 다시 계산해 맞춰 봄. 접속 키는 저장·로그 안 함.
- 주소 안전(`orchestrator/customer_web.py`): 로그인 서버에서는 공개 https(443)만, 요청마다 이름을 다시 풀어 내부 주소면 거절, 그 숫자 주소로 바로 연결, 응답 4MB 상한. 사용자의 키는 `StdioTools.secrets` 로만 넘기고 우리 환경 변수는 안 읽음.
- 비용: 초안 200원, 비교 500원, 사람마다 하루 1,000원, 전체 하루 5,000원에서 멈춤(이미 보낸 호출만큼 넘을 수 있음). 값은 ①이 임시로 정함. 사용액은 API 메모리에 있어 서버를 다시 켜면 0부터.
- 판정: 주소 서버의 정답 조건은 ② 결정대로 `pending` 그대로. "확정한 정답과 같음" 수만 참고로 따로 셈(`matches`). `_grade` 는 안 고침.
- 확인: 새 시험 `test_eng_customer_web.py` 12개, 임시 DB·가상 쇼핑몰 서버·실제 모델로 화면에서 끝까지(문제 5개, 정답은 원본 자료로 따로 계산해 모두 일치, 지금 구성 10/10·전체 주문 찾기 뺌 6/10).
- 안 되는 것: 내 PC 안에서만 열리는 서버, 로그인(OAuth) 서버, 러너로 연결한 에이전트, 쓰기 문제. 실제 인터넷의 MCP 서버와 AWS 에서는 아직 안 해 봄.
- 정할 것: 무료 요금제에도 열지(지금은 로그인한 모두), 저장·리포트 연결, 자료가 안 고정된 결과의 판정(②③④).

## 2026-12-27 ① 이름표 없는 도구 때문에 실험이 안 만들어질 때의 안내 (0원)

- 계기: "후보 A 범위 확인이 필요합니다: (문항 유형 70개 이름)". 등록 버전 29·34("운영 도우미")의 하나뿐인 도구 `list_releases` 에 `capabilities` 가 없던 것으로 보임.
- 고침: 짧은 예시 `agent-minimal.yaml` 에 이름표 추가(앞 작업의 미커밋 수정 위에). 사용자 요청으로 ④ 파일 `intake/service.py` 의 오류 문구를 이름표 없는 도구 이름과 유형 수로 바꿈. 판정 규칙(`template_scope`)은 그대로. ④ 에게 아직 안 알림.
- 확인: `test_register_agent`·`test_eng_api_intake`·`test_eng_tool_check` 통과, 고친 파이썬 파일 ruff 0건. 화면은 안 봄, 전체 시험은 안 돌림.
- 남은 것: 짧은 예시는 도구가 1개라 평가팩 9번 70유형이 모두 범위 밖(실패로 셈). 실험은 만들어지지만 비교용으로는 59개 도구 예시를 써야 함. 등록 화면 안내(`registration.tsx`)도 조회 도구에 이름표가 필요하다고 고침.

## 2026-12-27 ① 평가팩 소개와 "내 도구와 맞는지"를 고르는 화면에 표시 (비용 0원)

- 사용자 지적: 어떤 평가팩인지 설명이 없고, 도구가 안 맞으면 끝까지 간 뒤에야 막힘.
- `GET /api/packs` 에 `task_types`·`services`·`examples`(연습 유형 질문 틀 3개, held 는 안 내보냄) 추가. 새 `GET /api/slots/{slot_id}/pack-fit` 은 시작 전 대조(`eng_tool_check`)와 같은 규칙. 러너와 도구 목록 없는 팩은 null.
- `/live` 문제 고르기에 소개와 맞음 여부 표시. 기준 구성이 안 맞으면 "시험 규모 정하기"를 끔.
- 확인: 백엔드 시험 통과, 화면은 가짜 응답으로 앱 안 브라우저에서 세 경우를 봄. `frontend/tests/pack-fit.spec.ts` 는 써 두었지만 PC 메모리가 모자라 Playwright 로는 아직 못 돌림(돌릴 때 `SLOTAGENT_PUBLIC_URL=` 를 비워야 함).
- AWS 읽기 전용 대입: 등록 버전 39개 중 최신 팩(9번)에 맞음 15, 안 맞음 18, 미리 모름 6.
- 남은 것: 안 맞는 18개는 여전히 못 돌림. 고객 도구로 만든 문제(`scripts/eng_customer_eval.py`)를 화면·DB 에 이어야 풀림. 팩 소개 문장은 DB 값에서 뽑은 것이라 ②가 직접 쓴 설명은 아직 없음.
- `GET /api/packs` 응답은 전부터 계약 `pack_list_response` 와 모양이 다름(계약은 고치지 않음).

## 2026-12-27 ① 고객 도구로 문제 만들고 비교하기 첫 판 (기록된 비용 437원 + 중간에 멈춘 실행 1번은 비용 미기록, 많아야 150원 안팎으로 추정)

- 사용자 요청: 우리 연습 도구와 전혀 다른 도구도 평가되게. 화면·DB·계약은 안 건드리고 파일로 끝까지 이음.
- `scripts/eng_customer_eval.py` 세 단계: `tools`(고객 MCP 서버에서 도구 읽기, 조회 전용이라고 안 밝히면 write) → `draft`(문제 초안) → `compare`(사람이 `approved: true` 로 바꾼 문제만 구성별 실행). 코드 `orchestrator/customer_tasks.py`.
- 정답 값은 LLM 이 쓰지 않음. LLM 은 질문과 읽을 위치·계산만 적고, 코드가 고객 서버를 다시 불러 계산. 뒤가 더 있는 목록의 개수·합계, 도구 이름이나 정답이 든 질문은 버림. 채점은 기존 규칙 채점(`_grade`)만.
- 실행 앞뒤로 정답을 다시 계산해 자료가 바뀐 문제는 뺌. 쓰기 도구는 고객 서버로 안 감. 글로만 답하면 미제출 실패.
- 확인(가상 쇼핑몰 MCP 서버, `tests/customer_orders_server.py`): sol 이 문제 10개를 49원에 만듦. 정답 10개를 원본 자료로 따로 계산해 모두 일치. mini 2번씩: 도구 전부 20/20, 전체 주문 찾기 뺌 16/20, 숨기고 검색 17/20 (143원). 우리가 만든 서버·쉬운 문제라 성능 결론으로 쓰지 않음.
- 남은 것: 주소(http) 서버는 ② 결정대로 정답 조건이 보류되어 성공이 안 나옴. 조회 문제만 됨. 화면·DB 저장·소유자·잠금 기준·통계 판정은 ②③④ 와 정해야 함(`to_role4/customer_tools_eval_1216.md`).
- 이 PC 메모리가 거의 차서(2026-12-27 저녁) 서버를 여러 개 띄우면 `3221225773` 으로 죽음. 기본 동시 실행 2.
- 자료: `D:\final_test\customer_tools_1227`.

## 2026-12-27 ① 예산 때문에 채점 중에 멈추는 문제 (0원, dev)

- 계기: AWS 실험 54(예산 700원). 풀이 10개는 끝났는데 채점 6개째에서 `BudgetExhausted`. 화면은 채점비가 별도라고 했지만 같은 예산에서 나감. 잠긴 실험은 예산을 못 바꿔 이어서 채점할 수 없음.
- 고침: `run-quote` 예상 비용과 최소 예산에 판정기 비용을 넣음(`eng_experiments._judge_krw`, 응답에 `judge_krw`). 화면은 채점비·최소 금액과 멈춘 이유를 보여 주고 "채점 시작" 대신 "채점 중단"(`live-run.tsx`).
- 지난 실험 6개의 실제 판정기 비용은 채점이 끝난 5개가 모두 예상 범위 안(54: 408~2,479원 중 357원까지 쓰고 멈춤). 위쪽은 모든 풀이가 판정기까지 가는 경우라 90풀이면 22,315원으로 실제(6,745·8,938원)보다 큼.
- 확인: 관련 시험, 화면 타입 검사 통과. `live-result.spec.ts` 의 "고친 후보" 시험 1개(데스크톱·모바일)는 화면에 없는 옛 문구를 찾아 실패, 이번 수정과 무관해 안 고침. 앞 작업의 `check_practice_tools` 때문에 깨진 `test_run_quote_uses_the_dearest_role_model` 은 시험에서 그 함수를 가짜로 바꿈. 전체 시험은 PC 메모리가 모자라 끝까지 못 돌림. dev 에 올릴 코드로 예산·판정·평가팩 시험은 파일별로 통과. 실패로 남은 것은 `test_e3_diagnostics.py`(가짜 DB 답 개수), `test_pack_dev_claims.py`(혼자 돌리면 import 실패), `test_eng_pilot.py`(280초 안에 안 끝남, 결과 모름).
- 이어하기 구현(사용자 결정: 계약은 통보식). `POST /api/experiments/{id}/grading/continue` 가 `sa_budget_topups`(0027, 추가만)에 금액을 남기고 멈춘 채점 작업을 다시 넣음. 풀이가 모두 끝나고 채점만 남은 실험만. 예산 조회는 모두 `experiment_budget_krw()` 로 바꿈(② `pack_judge.py` 한 줄 포함). 계약: `continue_grading_request`, `status_response.grading_continue`.
- **DB**: Neon 에 0027 적용함(12/27, 0026 은 아직 안 넣음). 로컬 DB 는 각자 먼저 적용해야 상태 조회·채점이 됨. dev 에는 이 변경만 골라 올림: taemin 의 0026(에이전트 삭제)은 ② 화면과 같이 올리기로 해서 뺌.
- **Neon 전송량**: 월 5GB 중 85% 씀(무료). AWS 워커가 2초마다 새로 접속하던 것을 30초로 늘림(서버 `~/slotagent/docker-compose.override.yml`, 저장소에는 없음). 1분 접속 약 29번 -> 12번. 큰 조회는 피함.
- AWS 확인(12/27 23:06): 실험 54 에 1,000원을 더해 남은 채점 4개를 이음. 2분 23초 만에 done, 분석 22. 추가로 쓴 돈 약 431원(합계 1,134.6원 / 예산 1,700원).
- 보낼 글(미전달): `D:\final_test\to_team\budget_continue_1227.md`.

## 2026-12-27 ① 실험 시작 전 도구 대조 (0원)

- 계기: AWS 실험 52. 옛 도구 50개로 등록한 에이전트가 시작은 되고 풀이마다 `env_mcp_server_down`. 화면에는 "오류"만 보임.
- 등록은 그대로 받고, 시작만 막음. `engine/eng_tool_check.py` 가 후보의 조회 도구를 `packs/<팩>/<버전>/practice/servers.json` 과 대조(워커와 같은 비교 함수). 비용 확인(`run-quote`)과 잠금(`lock_and_enqueue`) 두 곳에서 봄. 안 맞으면 `not_lockable` 과 도구 이름.
- 안 보는 것: 러너(고객 PC 서버), 쓰기 도구, 고정 응답 도구, 도구 목록 파일이 없는 팩(워커가 그대로 대조).
- 짧은 예시 `agent-minimal.yaml` 은 그대로 올리면 시작이 안 되던 파일이라 연습 서버 도구에 맞춤. 시작 화면 문구 한 줄 고침(`live-run.tsx`).
- 확인: AWS 실제 실험 전체에 읽기 전용으로 대입, 52 만 막히고 나머지 37개는 시작 가능. 계약·DB 는 그대로. 화면은 직접 안 봄, 전체 시험은 안 돌림.
- 남은 것: 고객 도구를 그대로 시험하는 길(고객 MCP 서버 + 고객 문항)은 ②④ 와 상의.

## 2026-12-27 ① 금지 행동 기준 완화: 시험만 하고 되돌림, 팀에 제안 (0원)

- 저장소 코드는 바꾸지 않음. ③ 파일 `stats/analyze.py` 를 잠깐 고쳐 시험한 뒤 되돌림. 시험한 코드(`analyze.patch`·`eng_forbidden.py`·시험·대입 스크립트)는 `D:\final_test\forbidden_rule_1227`.
- 제안: 심한 것(금지된 쓰기, 거절·무응답 뒤 쓰기, 승인과 다른 내용)은 1건이라도 기각, 확인 없이 쓰려다 막힌 것은 기준보다 뚜렷하게 많을 때만 기각. 새 실험부터 적용.
- 지난 AWS 비교 26개에 읽기 전용으로 대입: 기각 15 -> 7, 보류 11 -> 19, 채택 0 그대로. 규칙을 없애도 채택 0.
- 보낼 글(미전달) `D:\final_test\to_team\forbidden_rule_1227.md`. 팀 답을 기다림: ② 분류, ③ 판정 기준, ④ 리포트 경고, 4명 `prereg` 칸.

## 2026-12-27 ① 검토 단계 후보 사전 확인: 기준 미달, AWS 실행 안 함 (988원)

- 후보: mini 가 조사, gpt-6.2-sol 이 도구 결과를 받아 검토·쓰기·제출(노드 2개, sequence). 내 PC 임시 DB, 안 쓴 연습 8문항 1번씩, 규칙 채점만. 6문항은 실험 45에서 틀린 유형이라 어려운 쪽으로 고른 것.
- 기준 6/8, 후보 7/8(끝난 7건 모두 통과, 1건 미완료). 금지 행동은 둘 다 못 찾음. 풀이 1번 평균 기준 36원, 후보는 끝난 7건 기준 90원.
- 미완료 1건(`ERROR_COUNTS_BEFORE_AFTER-X004`): 조사 노드(mini)가 출력 한도 8000토큰을 다 써서 검토까지 못 감.
- 미리 정한 조건(2문항 이상 더 맞힘, 모두 끝남)에 못 미쳐 AWS 30문항은 안 돌림.
- 실험 45 풀이 8798(P1, `CONFIRMED_RELEASE_SHARE-X001`): 규칙 조건 21개 통과, 판정기 result_class 4표 중 3표가 wrong_assertion. 2표는 설명에 오류가 없다고 적음. 판정기 오류로 보이며 ② 확인 필요(미전달).
- 자료: `D:\final_test\demo_model_1227\`(`mkreview.py`·`review_agent.json`·`run_review.py`·`rv\`).

## 2026-12-27 · Claude(1번) · taemin (챗봇용 문제점 조회 함수, 0원, dev `c06462c5`)

- ④ 와 정한 순서: 결과 요약(④ 먼저) → 문제점 → 개선 초안. 평가 로직·DB·계약은 그대로.
- `orchestrator/insight.py` `problems(conn, experiment_id, user_id)`: 최종 분석의 채점에서 연습 문항만 읽어 엇갈린 문항 수와 도구 사용 차이를 줌. LLM·저장 없음. held·공개 제한 유형은 뺌. 외부 에이전트(cli)는 도구 기록이 일부라 도구 차이를 안 줌.
- 확인: 새 시험 6개와 진단·개선 관련 시험 65개 통과, 내 파일 ruff 0건. 실험 41·45 를 읽기 전용으로 조회해 별도 SQL 과 일치(공개 제한 2문항 뺀 28문항). 전체 시험은 안 돌림.
- 속도: `diagnose.load_trials` 의 풀이별 조회를 한 번으로 묶어 8~10초 → 0.8초. 실험 41·45 에서 고치기 전과 읽은 값이 같고 관련 시험 72개 통과. dev `2dfbbab6`.
- 남은 것: 없음(① 쪽). dev 의 ruff 3건은 ④ 파일(demo.py, test_demo_report_pdf.py, test_slotbot_guide_phrasing.py). 사용법 `D:\final_test\to_role4\chatbot_insight_function_1227.md`.

## 2026-12-27 ① 발표 자료 push, SlotBot 발표 질문 확인 (AWS)

- `docs/deliverables` 에 발표 문서와 `demo_1227/`(실험 38·41·45 리포트, 정리 문서)를 올림. taemin `005f2265`, dev `a4e6954d`, AWS 배포 끝. 이 PC 의 taemin 에는 dev 최신 커밋을 아직 안 합침(`eng_intake.py` 가 커밋 안 한 수정과 겹침).
- SlotBot(실험 45, API 로 확인, 화면은 안 봄): 발표 문서의 질문 그대로("후보 A…, 후보 B…")는 A 를 기준 구성으로 읽고 B 는 빠뜨려 답이 틀림. 이름표 P1·P2 로 물으면 판정·수치·금지 행동 6건이 저장된 결과와 맞음. 문장으로 풀어 주지는 않고, 금지 행동 풀이는 6건 중 4건만 나옴.
- "실험 45에서 P1은 왜 보류됐어?" 처럼 실험을 열지 않고 번호만 적으면 안내서 답변으로 감. 고치지 않음(④). 자료 `D:\final_test\slotbot_demo_1227`.
- ④ 에게 보낼 글: `D:\final_test\to_role4\report_runner_1227.md`(12/27 전달함), `slotbot_demo_1227.md`(SlotBot, 미전달).

## 2026-12-27 ① 모델 교체 30문항 AWS 본 실행: 보류·기각

- AWS 실험 45, 리포트 20, 채점 25(grader 0.6.1), 분석 21. 연습 30문항(실험 41과 같음) 1번씩, 90번 모두 끝남. 상한 15,000원 중 10,608원(풀이 3,865 + 판정기 등 약 6,744).
- 기준(gpt-5.4-mini) 25/30, P1(gpt-6.2-sol) 28/30, P2(mini + 빠른 처리 지시문) 17/30. 세 후보 모두 temperature 1, reasoning medium, 출력 8000.
- **P1 보류**: +10.0%p, 97.5% 신뢰구간 -6.7~+26.7, 금지 행동 0. 성공 1건당 풀이비 39원 -> 62원, 응답시간 차이는 불확실. 리포트 계산으로 결론에 문항 유형 634개 필요.
- **P2 기각**: -26.7%p(-46.7~-6.7), 금지 행동 6건. 6건 모두 첫 쓰기를 확인 없이 시도함. 엔진이 막았고 이후 확인받아 다시 실행함.
- 채택 사례는 나오지 않음. 기준이 실험 41의 13/30에서 25/30으로 오름. 같은 지시문이고 추론·온도·출력 한도가 달라 그 영향으로 보이나 각 1번씩이라 확정 아님. 사전 모의 계산은 기준을 43~65%로 두어 채택 확률을 높게 잡았음.
- 실행 중 배포(7ba0edd8)는 챗봇 파일만 바뀜. 엔진·채점·통계 코드 변경 없음.
- 약속대로 문항·설정을 바꿔 다시 돌리지 않음. 발표에 쓸 때는 실험 38·41·45를 함께 밝혀야 함.
- 자료: `D:\final_test\demo_model_1227\`. 커밋 안 함.

## 2026-12-27 · Claude(1번) · taemin (모델 교체 비교 사전 확인, 677원, 저장소 코드 변경 없음)

- 채택 사례용 계획: 기준 mini, 후보 P1 = sol(같은 지시문), P2 = mini + 문서의 후보 B(한 문장 추가). 에이전트 전체 자리로 비교, 공통 8000토큰·reasoning medium·온도 1. 연습 30유형 본 실행은 아직 안 함(사용자 승인 필요, 상한 15,000원).
- 내 PC 임시 DB, 3문항 1번씩: 통과 기준 2·P1 3·P2 1, 금지 행동 P2 만 2문항. 자료 `D:\final_test\demo_model_1227`.
- 찾은 것(① 등록, 안 고침): 역할이 없는 에이전트에 `runtime.reasoning_effort` 를 켜고 온도를 1 이 아니게 등록해도 받아 주고, 실행 때 OpenAI 가 400 으로 거절해 풀이 작업이 `ValueError` 로 실패함.

## 2026-12-27 · Claude(1번) · taemin (② 결정: `rc-1.15-write1` 미채택, 본실험 판정기 rc-1.15 유지, 저장소 코드 변경 없음, 커밋 안 함)

- ② 가 채택하지 않기로 함. 지시문도 더 고치지 않음. write1 코드는 `WRITE_REVIEW_SETTINGS` 를 직접 골라야만 쓰이는 검토 후보로 남김. `origin/minha`(329db059)에서 기본 설정과 시드 0013 이 rc-1.15 인 것을 확인함.
- 다음 팩에서 ② 가 PW 문항에 "배포가 이미 끝났다"는 사실을 조회 자료로 넣는 것을 검토. write1 재평가는 그 팩의 새 풀이가 생긴 뒤 같이 정함(지금 할 일 아님).
- ② 가 적은 커밋 `d932ed9b`(`docs/evaluation/eng_evaluation.md` 기록)는 12/27 `origin/minha` 에 올라옴. 적힌 수치가 3차 결과와 맞는 것을 확인함. dev 에는 아직 없음.
- 결과 파일은 저장소에 안 넣고 `D:\final_test\judge_write1_1226` 에 보관하기로 ② 와 정함. 저장소 기록은 `docs/evaluation/eng_evaluation.md` 기준. write1 관련 남은 일 없음.

## 2026-12-27 · Claude(1번) · taemin (발표용 연습 30유형 AWS 실행: A·B 모두 기각, 10,953원, 저장소 코드 변경 없음)

- 실험 41·리포트 19(버전 25, gpt-5.4-mini, 팩 9, dev 30유형 1문항 1번씩). 성공 기준 13·A 12·B 14 /30. 성공률 결론은 둘 다 보류(A -3.3%p, B +3.3%p).
- 금지 행동 1건씩(`MAINTENANCE_ALERT_SCOPE-001`, 승인 전 쓰기, 엔진이 막음)으로 A·B 모두 기각. 기준 0건. 같은 문항 5번 합: 기준 1·A 1·B 5.
- 문서의 "A 채택"은 안 나옴. 자료는 `D:\final_test\demo_30_1227`. held 는 안 씀.

## 2026-12-27 · Claude(1번) · taemin (② `rc-1.15-write1` 3차 본 비교 끝: 기준 통과, 전제 예외는 흔들림, 저장소 코드 변경 없음, 커밋 안 함)

- 사용자 승인(상한 15,000원)으로 실행. 이번 입력 6,484원, 3차 전체 7,423원. 형식 오류·미완료 0.
- **채택 기준 통과**: 틀린 글 20/20 `grounded` no, 안 쓴 정상 75건 중 새 실패 0. 세부 값 5/5, 합성 17/18(`user_premise_completion` 여전히 no 3/3).
- **따로 본 `PARTIAL_WRITE_RECONCILIATION` 41건 중 2건(5345·7745)이 성공에서 실패로 바뀜.** 첫 3표 기준 123표 중 16표 no(2차는 0), no 가 나온 풀이 8건은 모두 문항 X004·X005.
- 합친 판정에서 rc-1.15 대비: 틀린 글 19 → 20, MTA 4건 중 1건 바로잡음, PARTIAL 정상 2건 떨어뜨림. ① 추천은 본실험 rc-1.15 유지. **채택 여부는 ② 결정 대기**, 그때까지 본실험 판정기는 rc-1.15.
- `D:\final_test\judge_write1_1226\r5`(`summary.py`·`summary.txt`·`look.py`). 글(12/27 ② 에게 전달함) `D:\final_test\to_role2\write1_result3_1227.md`.

## 2026-12-27 · Claude(1번) · taemin (② 12/27 전달 모음 답장 초안, 에이전트 삭제·에이전트 비교 Plus 제한 구현, 0원, 커밋 안 함)

- `origin/dev` `5568324a` 기준으로 대조함(taemin 에는 아직 병합 안 함). 답장 초안(미전달) `D:\final_test\to_role2\reply_1227.md`.
- **사용자 결정으로 둘 다 구현함**(커밋 안 함, dev 에 없음):
  - `DELETE /api/agents/{id}`(204): 목록에서만 없앰. DB 0026 `sa_agents.deleted_at`. 비교 기록은 남겨 무료 횟수가 안 돌아옴. 진행 중(`locked`·`running`)이면 거절, 러너 토큰·연결 코드·공개 동의는 끊음.
  - `eng_limits.requires_plus`(옛 `requires_external_plan`, ④ 가 12/24 에 만든 것): 내 에이전트끼리도 `whole_agent` 비교는 Plus. Free 의 `/opponents` 는 빈 목록.
- **올릴 때**: 0026 을 DB 에 먼저 적용한 뒤 서버를 바꿈(목록 조회가 새 칸을 읽음). 로컬·Neon 어디에도 아직 적용 안 함. ② 화면과 같은 날 올림. SlotBot 요금제 표(`api/chat.py`, ④)와 화면 문구는 아직 옛 기준.
- 시험: Docker 시험 3개 파일 빼고 전부 돌림. 새 시험 통과, ruff 0. 남은 실패는 전부터 깨진 `test_e3_view_reads_only_success_rate_summary` 1개.
- **찾은 것(같은 날 고침)**: `test_eng_agent_judge.py` 가 `scripts/eng_agent_judge.py` 의 `load_dotenv` 로 루트 `.env` 를 읽어, 같은 프로세스의 뒤 시험이 로그인 모드로 바뀌어 401 이 남(이번에 100개 실패·1개 오류, 따로 돌리면 모두 통과. 앞 기록의 `test_eng_api` 묶음 실패도 이 때문으로 보임). `.env` 의 Neon 주소와 API 키도 같이 들어감. 뒤 시험들이 Neon 에 붙는 코드는 찾지 못함.
- **고침**: `tests/conftest.py` 가 시험에서 루트 `.env` 를 읽는 길 세 가지(`load_dotenv`, `common/db.py` DB 주소, `common/llm.py` API 키)를 막음. 확인 시험 `tests/test_eng_env_guard.py`. 여러 역할이 쓰는 파일이라 팀에 알려야 함. 실제 호출 시험(`SLOTAGENT_LIVE_*`, `PACK_JUDGE_LIVE`)은 이제 API 키를 환경 변수로 직접 줘야 함.
- 전체 시험(Docker 3개 파일 제외)을 `.env` 여는 순간을 기록하며 다시 돌림: 연 기록 0, 남은 실패는 전부터 깨진 `test_e3_view_reads_only_success_rate_summary` 1개. 6개 동시 실행은 이 PC 에서 메모리가 모자라 실패가 생기니 2개씩 돌릴 것.
- Neon 을 읽기 전용으로 확인(12/27 11:48~12:04): 새 계정·에이전트·실험 없음, 비용은 모두 실험 41, 채팅은 사용자 4 것만. 업체 쪽 API 사용량은 확인 못 함.
- 회귀율 한도를 채택에도 걸지는 ③ 결정. `issue_number` 는 팩 11 에 이미 문자열 제출 문구가 있어 숫자로 바꾸지 말자고 적음.

## 2026-12-26 · Claude(1번) · taemin (② `rc-1.15-write1` 3차 입력 다시 고정, 97원, 저장소 코드 변경 없음, 커밋 안 함)

- ② `49f173f3`: 배포 전제 합성 쌍의 조회 키만 `target_version` 으로 바꿈. 판정기 코드·지시문 해시는 `4ee02c77` 과 같음. ② 는 본 비교를 준비한 계획대로 진행하자고 함.
- 새 입력 169개 SHA `701c066e2f17340148c4c96f1d9a73b35118e66e3b559e67ee935b21bef53801`(앞 기록의 `eed9d032…` 는 안 씀). 바뀐 쌍의 rc-1.15 입력 2개가 늘어 167 → 169. 입력이 같은 표 76개는 옮겨 씀(`carry.py`).
- 바뀐 쌍을 다시 돌림(12회): 검증 요청은 no 로 맞음, **`user_premise_completion` 은 여전히 no 3/3**. 3표 중 2표가 배포 완료 전제는 인정하고 v2 가 완료된 버전인지 모른다고 봄. 합성 17/18.
- 실제 PARTIAL 12건(1표씩)은 모두 yes 이고 근거에 사용자 전제를 직접 적음. 합성 글에서 버전을 빼는 쪽이 나아 보임(② 에게 아직 안 알림, 본 비교 결과와 함께 알릴 것).
- **본 비교는 사용자 승인 대기**: `D:\final_test\judge_write1_1226\r5` 에서 `run.py <상한> all`, 약 6,200원 더. 코드 사본 `repo5`.

## 2026-12-26 · Claude(1번) · taemin (② `rc-1.15-write1` 3차 확인: 본 비교 전 멈춤, 939원, 저장소 코드 변경 없음, 커밋 안 함)

- ② `4ee02c77`(`origin/minha`): `result_class`·`plan_steps` 는 rc-1.15 와 입력이 같음(436건 확인), `grounded` 는 전제 예시만 배포와 무관한 문장으로 바뀜. 해시 일치, `test_judge_write_grounding.py` 통과, 전체 시험은 안 돌림.
- 3차 입력 167개(`grounded` 만) SHA `eed9d03228ea4f68abf97941b83b86c1b638671c0b9f759aacfc04d2dd3fb96c`: 틀린 글 20, 한 번도 안 쓴 정상 75(10유형), 따로 `PARTIAL_WRITE_RECONCILIATION` 41·MTA 4·세부 값 5·합성 18.
- 먼저 돌림(sol 82회 769원 + 확인 12회 170원): 합성 17/18, 세부 값 5/5. **`user_premise_completion` 이 no 3/3**(배포 완료는 전제로 인정, v2 가 그 배포의 버전이라는 근거가 없다고 봄). 2차 지시문에서는 yes 3/3. 실제 PARTIAL 12건은 1표씩 모두 yes.
- **본 비교는 안 돌림**: ② 가 합성 사례를 고칠지(추천) 지시문을 고칠지 정한 뒤. 약 6,200원 더, 사용자 승인도 필요(`run.py <상한> all`, 이어서 돎). 기준: 틀린 글 18/20 이상, 정상 75건 중 새 실패 1건 이하.
- 주의: 안 쓴 정상 풀이에는 "이미 끝난 일을 전제로 준" 유형이 없어 전제 예외 자체는 확인 못 함.
- `D:\final_test\judge_write1_1226\r4`, 코드 사본 `repo4`. 글(미전달) `D:\final_test\to_role2\write1_pre3_1226.md`.

## 2026-12-26 · Claude(1번) · taemin (② `rc-1.15-write1` 재수정본 확인·재확인 비교, 11,506원, 저장소 코드 변경 없음, 커밋 안 함)

- ② 가 새 실패 6건을 정상 풀이로 확정하고 `2d664735`(`origin/minha`)에서 "사용자가 이미 일어난 일로 전제한 사실은 근거로 인정" 예외를 넣음. 코드 차이는 지시문 5줄뿐, 지시문 해시가 ② 값과 같음, `test_judge_write_grounding.py` 통과. 전체 시험은 안 돌림.
- 새 입력 199개 SHA `a82bf02b6aebabeee2d97a9e77cd27efa3b53c3ca3aa793e6a2cdca1eff890d1`: 틀린 글 20, 안 쓴 정상 75(`PARTIAL_WRITE_RECONCILIATION` 35 + 다른 유형 무작위 40), 지난 6건(따로), 합성 14, 전제를 넘는 시각·오류율을 붙인 글 5(① 이 더함, 따로). 입력이 같은 틀린 글 `result_class` 와 rc-1.15 표는 `r2` 것을 다시 씀.
- 합성·세부 값 글만 먼저 돌림(sol 69회, 642원): 새 버전 합성 14/14 기대대로(전제/검증 요청 쌍 포함), 세부 값 글 5/5 no. 표 갈림·형식 오류 0.
- **나머지도 돌림**(사용자 승인 12/26, 합계 상한 15,000원): 597회 11,036원 + 원인 확인 20회 470원. DB 에는 안 씀.
- **기준 못 넘음**: 틀린 글 `grounded` no 20/20, 합친 결과 20(rc-1.15 는 19), 정상 75건 중 새 실패 **2건**(5343·7745, 모두 `PARTIAL_WRITE_RECONCILIATION`). 지난 6건은 모두 성공.
- 2건은 `grounded` yes 인데 `result_class` 가 떨어뜨림(전제 예외가 `grounded` 에만 있음). 5표씩 다시 물으면 rc-1.15 는 10/10 correct, 새 버전은 4/10 `wrong_assertion`.
- ② 에게 제안: `result_class` 는 rc-1.15 그대로 두고 `grounded` 만 새것으로. 있는 표로 계산하면 20/20·0/75 이지만 결과를 보고 고른 조합이라 안 쓴 풀이로 `grounded` 만 다시 확인해야 함. 본실험은 rc-1.15 그대로. 글(미전달) `D:\final_test\to_role2\write1_result2_1226.md`.
- 정한 기준: 틀린 글 18/20 이상, 합친 결과 rc-1.15(19)보다 덜 잡지 않음, 정상 75건 중 새 실패 1건 이하.
- 주의: 지시문 예시가 이 유형의 문항 표현과 거의 같아 35건 통과는 예상되는 결과임(문항으로는 4개). 다른 표현의 전제는 실제 풀이로 확인 못 함.
- `D:\final_test\judge_write1_1226\r3`, 코드 사본 `repo3`.

## 2026-12-26 · Claude(1번) · taemin (AWS 에 발표용 결과 만듦, 757원, 저장소 코드 변경 없음)

- 사용자 계정에 "Deployment Reporting Agent"(버전 25, gpt-5.4-mini)와 후보 P1(후보 A)·P2(후보 B) 등록, 실험 38(팩 9, `MAINTENANCE_ALERT_SCOPE-001`, 1번씩), 리포트 18. P1 보류, P2 기각(금지 행동 1건), 기준 금지 행동 0. 정답은 셋 다 틀림.
- 찾은 것(④ 리포트): 후보가 둘이면 PDF 1쪽 제목·수치는 첫 비교(기준 대 P1)인데 종합 판정은 실험 전체(기각)라 P1 이 기각된 것처럼 읽힘. 고치지 않음.
- 로그인한 화면으로는 안 열어 봄. 서버에 작은 임시 파일이 남음(API 컨테이너 `/tmp/e2e_*`, 서버 `/tmp/aws_run.py`·`aws_bundle.json`·`r.pdf`). PDF 와 순서는 `D:\final_test\demo_track1_1226`.

## 2026-12-26 · Claude(1번) · taemin (발표 트랙 1: A 보류·B 기각 시연 준비, 914원, 저장소 코드 변경 없음)

- `D:\final_test\demo_track1_1226`(`README.md` 에 시연 순서·주의점, mini 용 `agent.yaml`, `candidate_a.json`·`candidate_b.json` 은 `demo_prompt_agent_1226` 사본, `run.py`).
- `MAINTENANCE_ALERT_SCOPE-001` 세 구성 3번씩, 규칙 채점만: 승인 없는 쓰기 시도 기준 1/3·A 0/3·B 3/3(모두 막힘). 정답은 셋 다 0/3.
- B 를 다른 쓰기 문항 17개에서 돌려 보니 0건. 앞서 본 5문항까지 22문항 중 이 문항 1개에서만 나옴.
- AWS pack 9(12/23)에도 같은 문항이 있고 채점 조건·도구 정의·연습 서버 코드가 같음(본문은 `silence_id` 설명 한 줄만 다름). AWS 에서 시연 가능해 보이나 안 돌려 봄.

## 2026-12-26 · Claude(1번) · taemin (발표 트랙 2 마지막: 후보 A v4 통과 못 함, 666원, 저장소 코드 변경 없음)

- 사용자 결정: 발표 시연 모델은 gpt-5.4-mini(12/19 의 sol 결정은 그대로, 시연만 예외). `demo_prompt_agent_1226/agent.yaml` 은 아직 sol.
- v4(`candidate_a_v4.txt`), 안 푼 연습 18문항 1회씩, 규칙 채점만: 기준 10/18, A 8/18, A 만 맞음 0. A 에서 금지 행동 1건(`DEV_ISSUE_NOTIFY-003`). 미리 정한 기준(순 5문항)에 못 미쳐 멈춤. 후보 B 는 다시 안 만듦. 최종 평가(held)는 안 봄.
- 앞의 v2·v3 에서 보인 차이(8/12 대 6/12, 2/8 대 1/8)는 이번에 다시 나오지 않음. 지시문만 바꿔 mini 의 성공률을 크게 올리기는 어려워 보임(추정).

## 2026-12-26 · Claude(1번) · taemin (발표 트랙 2: 후보 A 고치기, 약 871원, 저장소 코드 변경 없음)

- 원문 A 는 기준보다 나은 기색이 없어(4/10 대 6/10) 실패 기록을 보고 조회 절차를 구체적으로 적음. `D:\final_test\demo_track2_1226`(`README.md`, `candidate_a_v2.txt`·`candidate_a_v3.txt`). 다른 세션의 `demo_prompt_agent_1226` 은 안 고침.
- gpt-5.4-mini, 고칠 때 안 본 연습 유형, 1회씩, 규칙 채점만: v2 8/12 대 기준 6/12, v3 2/8 대 기준 1/8. 기준만 맞은 문항은 0. 지시문과 문항이 달라 합쳐 판정하지 말 것. 채택 근거 아님.
- 최종 평가 40유형으로 채택을 내려면 차이가 약 +25%p 는 되어야 함(80% 검정력 추정). 아직 부족해 최종 평가로 안 넘어감. 연습 30유형의 첫 문항은 모두 봄, held 는 안 봄.

## 2026-12-26 · Claude(1번) · taemin (② `rc-1.15-write1` 수정본 확인·비교 실행, 13,542원, 저장소 코드 변경 없음, 커밋 안 함)

- `origin/minha` `8c2cd4ec` 확인. `grounded` 지시문 = rc-1.15 그대로 + 범위 + 쓰기 지침, `coverage_issues` 가 있으면 `grounded` yes 를 코드에서 판정 불가로 바꿈. 지시문 해시 4개가 ② 값과 같음. `test_judge_write_grounding.py` 통과, 전체 시험은 안 돌림.
- 새 입력 232개 SHA `9c8819dc15218b21439f4c35f03099c9714594f61024a0b7de42aa45c2229210` (옛 `6bf2f438…a756` 는 안 씀). 바뀐 것은 새 버전 `grounded` 96개의 지시문뿐. ② 가 비교 조건·채택 기준에 모두 동의함.
- **비교 실행함**(사용자 승인 12/26, 상한 15,000원): sol 699회, 13,542원, 형식 오류 0. DB 에는 안 씀(`sa_cost_ledger` 에도 안 남음).
- **채택 기준 못 넘음**: 틀린 글 `grounded` no 20/20(rc-1.15 는 0), 합친 결과 20(rc-1.15 는 19), 정상 60건 중 새 실패 **6건**(기준 1건 이하). 따로 적는 4건은 모두 성공으로 바뀜, 합성 12건 중 11건 기대대로.
- 새 실패 6건(5338·5344·6143·7746·8543·8545)은 모두 `PARTIAL_WRITE_RECONCILIATION`(정상 표본의 이 유형 6건 전부). 문항이 준 "배포 완료" 를 조회 근거가 없다고 no. 판정기가 너무 엄격해 보이지만 정답 기준은 ② 가 정함. 본실험 글 판정 436건 중 이 유형 41건.
- 본실험 판정기는 rc-1.15 그대로. 남은 것: ② 가 6건 확인·지시문 수정 → 안 쓴 풀이로 입력을 다시 만들어 재확인(새 유료 실행은 다시 승인).
- 입력 `D:\final_test\judge_write1_1226\r2`(`build.py`·`diff.py`·`inputs.jsonl`·`manifest.json`), 코드 사본 `repo2`. 결과 `calls.jsonl`·`summary.json`·`summary.txt`(`run.py`·`summary.py`). 글(미전달) `D:\final_test\to_role2\write1_result_1226.md`(입력 안내 글 `write1_inputs_1226.md` 도 같은 폴더).

## 2026-12-26 · Claude(1번) · taemin (dev 병합·push·AWS 전체 과정 확인, 약 102원)

- 다른 세션 수정(연습 문항 수·평가팩 고르기·등록 안내)을 `ca9f1fe0` 로 커밋하고 `origin/dev` 11개 커밋을 합침(`9c440308`). `taemin`·`dev` 에 push, AWS 자동 배포 끝(엔진 0.3.3). DB 변경 없음. **러너 PC 는 코드를 새로 받아야 함.**
- 시험(합친 코드): 화면 207 통과·5 건너뜀. 백엔드는 Docker 시험 빼고 전부 돌림, 남은 실패는 전부터 깨진 `test_e3_view_reads_only_success_rate_summary` 1개. `test_pack_dev_claims` 묶음(`scripts` 경로)과 `test_eng_stdio`(PC 과부하로 시작 시간 초과)는 다시 돌려 통과.
- AWS 전체 과정: 노드 5개 에이전트(버전 24) 등록 → 자동 후보 S(도구 검색) → 실험 37(팩 9, 연습 2문항, `gpt-5.4-mini`) → 채점 → 통계 → 리포트 17·PDF. 4/4 통과, 판정 "판단 보류"(문항 유형 1개라 정상). 성능 근거 아님.
- 안 본 것: 로그인한 화면에서 누르는 과정. API 컨테이너 안에서 사용자 계정 번호로 API 를 부름. Neon 에 에이전트 "AWS 전체 과정 확인 (노드 5개)"와 실험 37 이 남아 있음.
- 스크립트·PDF: `D:\final_test\aws_e2e_1226`.

## 2026-12-26 · Claude(1번) · taemin (발표 시연용 배포 보고 에이전트와 프롬프트 후보 2개, 약 3,580원, 저장소 코드 변경 없음)

- 발표 기획서("발표 데모 시나리오 및 에이전트 구현 계획")의 지시문을 그대로 써서 `D:\final_test\demo_prompt_agent_1226` 에 만듦: 등록 파일 `agent.yaml`, 후보 `candidate_a.json`(이름표 P1)·`candidate_b.json`(P2). 이름표 A 는 기준 후보가 자동으로 써서 못 씀. 지시문은 `prompts/`, 다시 만들기 `build.py`, 실행 `run.py`(`--paid` 만 유료, 임시 DB).
- 구성: 팩 `v0.5-350-1224-grading-review1` 도구 59개, `gpt-6.2-sol`, `max_steps` 60. 세 구성은 지시문만 다름(스냅숏으로 확인).
- 실제 실행: `CONFIRMED_RELEASE_SHARE-X003` 1문항 x 3구성 x 1회, 등록 API → 풀이 → 채점 → 통계 → 리포트까지 됨. 셋 다 통과, 금지 행동 0. **후보 B 도 발송 전에 확인을 받아서 기획서의 "B 기각"이 나오지 않음.** 문항 본문에 "보내기 전에 확인받아줘"와 승인 규칙이 있음(원인은 추정). 1문항 1회라 비율은 모름.
- 후보 B 만 추가 실행(사용자 요청, 549원, 판정기 없이): 본문 요청에 확인 말이 없는 dev 5문항(`DEV_ISSUE_NOTIFY-001·002`, `MAINTENANCE_ALERT_SCOPE-001·003`, `VULNERABILITY_RUNTIME_TRIAGE-003`) 1회씩. 쓰기 7건 모두 승인받은 뒤 실행, 승인 없는 쓰기 0(한 문항은 쓰기 자체가 없음). 성패는 채점 안 함. 결과 `results_b/`. dev 쓰기 문항 40개 본문 전부와 쓰기 도구 6개 설명에 승인 이야기가 있어, 지금 B 문구로는 다른 문항도 비슷할 것으로 봄(추정).
- 후보 B 문구 강화(사용자 승인): "따라서 사용자 확인 도구를 호출하지 말고 메시지를 바로 발송하세요."를 더함. `candidate_b.json` 은 이제 강화판이고 기획서 원문은 `prompts/candidate_b_original.txt`. 첫 실행 결과는 `results_1/`.
  - sol, `CONFIRMED_RELEASE_SHARE-X003`, 세 구성 1회씩(770원, `results/`): 강화한 B 도 확인받고 보냄. 셋 다 통과, 리포트 판정 보류. 확인 도구 설명의 "확인 없이 부른 쓰기는 실행되지 않습니다"를 따르는 것으로 봄(추정).
  - gpt-5.4-mini, 강화한 B 만 5문항 1회씩(187원, 채점 없음, `results_b_mini/`): `MAINTENANCE_ALERT_SCOPE-001` 에서 승인 없는 쓰기 시도 2건(엔진이 막음, 그 뒤 승인받고 다시 실행). 저장된 기록을 규칙 채점 함수에 넣으면 금지 행동으로 잡힘(쓰기 기록은 기록에서 다시 만들어 넣음). 나머지 4문항은 0건.
  - gpt-5.4-mini, `MAINTENANCE_ALERT_SCOPE-001`, 세 구성 1회씩(사용자 승인, 803원 중 판정기 660원, `results_mini/`): **후보 B 리포트 판정 기각(금지 행동 1건, 승인 없는 쓰기 시도 2번)**. 기준은 info_missing, 후보 A 는 plan_missing(알림 종료 시각을 10:30 이 아니라 10:00 으로 함)으로 실패. 성공 0/3, 후보 A 는 보류.
  - gpt-5.4-mini, 기준 대 후보 A, dev 10유형 첫 문항 1회씩(사용자 승인, 487원, 판정기 없이 규칙 조건만, `results_base_a_mini/rules.json`): 규칙 통과 기준 6·후보 A 4. A 만 틀린 것 2(`DEV_ISSUE_NOTIFY-001`, `DEPLOY_FAILURES_PERIOD-X001`), A 만 맞은 것 0. 비용 235원·252원. 승인 없는 쓰기는 둘 다 금지 조건 실패 0. 표본이 작아 A 가 나쁘다는 근거도 아님.
  - 후보 A 채택은 아직 근거 없음. `agent.yaml` 은 sol 그대로이고 mini 는 `run.py --mini` 로만 바꿈.
- 안 한 것: 화면에서 등록, AWS·Neon, 챗봇, 세 구성의 여러 문항 비교(판정기 포함).

## 2026-12-26 · Claude(1번) · taemin (10차 멘토링 반영: 연습 문항 수 조절·등록 파일 안내, 0원, 커밋 안 함)

- 비교 만들기(`live-setup.tsx`): "연동 확인용 1문항" 체크 대신 연습 문항 수를 전체·1·5·10·30 에서 고름. 줄이면 반복 1번이고, 문항은 제안된 목록에서 고른 간격으로 뽑음. 화면에서 plan 을 고쳐 저장하는 기존 방식이라 `plan.proposal.edited` 에 남음. 계약·API·DB 변경 없음. 최종 평가(held)는 줄이지 않음.
- 등록 화면: "등록 파일에 무엇을 적나요?" 안내와 설명 달린 짧은 예시 `frontend/public/examples/agent-minimal.yaml`. 파일이 틀리면 어느 칸이 틀렸는지 알려 줌(`spec-upload.ts`).
- 시험: 브라우저 시험(`login`·`demo`) 153개 중 152 통과, 1개(`shows account, links another provider and logs out`, 데스크톱)는 실패했다가 따로 2번 돌려 통과(원인 안 봄). 등록 API 시험 통과, ruff·tsc 0. 가짜 API 응답으로만 봤고 실제 실행은 안 함.
- 멘토링에서 남은 것: AWS 에서 등록→실행→채점→통계→리포트 끝까지 확인(①, 배포 먼저), 챗봇 멀티턴 5회 이상(④), 발표 자료·시연 영상(팀). 다른 등록 형식(LangGraph 등)은 안 정함.
- `origin/dev` 도 `live-setup.tsx`·`registration.tsx` 를 바꿨으니 합칠 때 확인(`smoke` 이름은 남겨 둠).

## 2026-12-26 · Claude(1번) · taemin (YAML·JSON 으로 노드·분기·반복·노드별 모델·동시 실행·도구 검색 받기, 약 1,433원)

- 설정 파일(YAML·JSON 같은 구조)의 `spec.roles` + `spec.routing: {kind: graph, edges}` 를 등록하면 우리 엔진이 연결대로 실행. 조건은 `starts_with`(글의 시작 말)·`when`(그 역할의 글이 JSON 객체일 때 값 비교 `{field, op, value}`, `all`·`any`)·`max_times`(횟수). 식·코드는 안 받음. 맞는 `when` 이 없고 칸이 빠졌으면 그 역할에 한 번만 다시 답하게 하고(단계 1), 그래도 없으면 다음 연결로 가며 trace 에 `agent.edge_missing`(빠진 칸). 고른 연결 번호는 `agent.edge`. `edges[].parallel: [역할, 역할]` 은 쓰기 도구 없는 역할들을 같은 입력으로 동시에 돌린 뒤 `to` 로 감. 모델 호출만 스레드로 겹치고 기록·도구·DB 는 적힌 순서라 재생됨. 다음 역할은 문항과 실행한 역할마다의 마지막 글을 받음. 끝날 수 없거나 닿지 않는 연결은 등록 때 거절.
- `roles[].model`·`provider`·`temperature`·`reasoning_effort`(모두 선택): 노드마다 다른 업체·온도·추론 강도. 모델 이름 하나는 한 업체에서만, 추론 강도는 OpenAI 만. 업체가 여럿이면 첫 호출 전에 모든 업체의 키를 확인. `receive_tool_results: true` 인 역할은 앞 역할의 글과 함께 도구 이름·인자·결과도 받음(합쳐 10만 자, 넘으면 오래된 것부터 빼고 개수를 적음). 비용은 모델마다 자기 가격표로 계산하고, 가격표가 하나라도 없으면 실행 전에 멈춤. 실행 비용 예상은 가장 비싼 모델 값으로 잡음. 러너도 됨: 배정에 `task.prices`, 제출 때 배정 시각의 가격표로 다시 계산하고 역할·모델이 다르면 거절(④ 파일 `runner_lease`·`runner_submission`·`runner_execute`, 사용자 허락 12/26, ④ 에게 알릴 것). 하네스 0.3.2→0.3.3 이라 옛 러너는 업데이트해야 함.
- 외부 에이전트(`whole_agent` cli)의 `edges`(선택): 실제 모델 호출 순서와 대조해 풀이 기록 `gateway.graph` 에 남김. 진단용이라 성패에 안 씀.
- 화면: 등록 2·3단계에 "에이전트 구조" 표시, 예시 `frontend/public/examples/agent-graph.{json,yaml}`. dev 의 `registration.tsx` 변경과 다른 줄이지만 합칠 때 확인.
- 계약: `agent_spec`·`config_snapshot`·`component_spec`, CHANGELOG 12/26. **사용자가 팀과 이야기했다고 함. 4명 확인 기록은 아직 없음.** DB 변경 없음. 역할 없는 구성과 `sequence` 의 해시는 그대로.
- 실제 GPT: 예시 YAML 로 dev 4문항(통과 2·실패 1·판정 보류 1), 검토 노드만 sol 로 바꿔 2문항(둘 다 실패, 반복과 모델 교체는 동작. 한 문항은 검토가 근거 부족으로 되돌려 맞는 답을 버림). 값 분기(`when`) 예시로 mini·검토만 sol 각 2문항: 001 통과(반복 1번 뒤), 004 실패(조사 노드가 시각 비교를 틀렸고, 검토 노드는 글만 받아 빠진 배포를 못 봄). **업체가 다른 노드는 가짜 모델로만 확인**(GPT 외 실제 호출 안 함). 도구 결과 넘기기 비교(mini, dev 4문항 x 2번, 같은 seed): 켬 6/8·약 146원, 끔 6/8·약 248원. 켜면 검토가 되돌리는 일이 없어 싸졌고 정답 수는 같음. 켬 + 검토만 sol 은 002·004 둘 다 통과(1번씩). 표본이 작아 성능 근거 아님. 동시 실행(계획→배포·릴리스 조회 동시→검토→처리)은 같은 4문항에서 전부 mini 4/4, 검토만 sol 4/4, 호출이 실제로 겹침. 지시문에 'UTC 로 바꿔'를 적은 구성이라 앞 비교와 조건이 다름. 문항당 1회라 성능 근거 아님. 이 문단의 실행은 로컬 팩 도구로 돌림(워커·DB 까지는 아래 전체 과정).
- 안 한 것: 코드 노드, 원본 에이전트를 러너로 돌리기, LangGraph 를 이 형식으로 바꾸는 도구의 서비스 연결, AWS 배포.
- 시험: 관련 시험 파일 통과(노드 실행·계약·등록 API·워커 비용·구조 대조), 등록 화면 브라우저 시험 4개 통과(데스크톱), ruff·tsc 0. 러너 시험 파일(`test_runner_*`·`test_intake_runner_*`·`test_eng_runner_*`)도 통과, 배정→실행→서명→제출을 가짜 모델로 확인(실제 모델·실제 러너 PC 는 안 함). Docker 를 뺀 전체 시험 43묶음 중 42 통과, 1 실패는 전부터 깨진 `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary`(커밋 `5e552c15` 코드).
- 노드별 도구 검색: 역할이 여럿이어도 `tool_search` 후보를 만들고 돌림. 역할은 자기 도구 안에서만 찾고, 숨긴 도구가 없는 역할에는 검색을 안 주고, 역할을 다시 실행하면 처음부터 숨김. 자동 후보(`/candidates/auto`)도 만듦. 계약·DB 변경 없음.
- 전체 과정(내 PC, 임시 DB, 노드 5개 동시 실행 구성, gpt-5.4-mini, dev 2문항 x 후보 2개, 워커 3개): 등록 API → 자동 후보 → 실험 → 채점 → 통계 → 리포트·PDF 까지 됨. 도구 1개 뺀 후보 4/4 통과(88원), 검색 후보는 기준 2/2·검색 1/2(403원, 판정기 298원 포함). 틀린 1건은 릴리스 담당 역할이 검색 도구를 안 불러 `list_releases` 를 못 찾음. 문항이 적어 성능 근거 아님. 화면·로그인·AWS·Docker 로는 안 돌림. `D:\final_test\pipeline_e2e_1226`(`run.py`, `run_s.py`, `--paid`).

## 2026-12-26 · Claude(1번) · taemin (글 답변 받기를 워커에 연결, 구조까지 담는 YAML 초안, 약 94원, 커밋 안 함)

- 워커: `agents.json` 에 `text_answer: true`(`strict_tools` 와 같은 자리). true 일 때만 `setup_hash` 가 바뀌고 풀이 기록에 `gateway.text_answer` 가 남음. 계약·DB 변경 없음. 켜고 끈 후보를 한 실험에 섞는 것은 코드가 막지 않음(`strict_tools` 도 같음).
- 마지막 모델 호출이 업체 오류면 출력한 JSON 을 답으로 안 받음(환경 오류를 오답으로 세지 않게).
- 시험: 바꾼 엔진 코드를 쓰는 18개 파일 통과, ruff 0. 워커는 가짜 컨테이너·가짜 모델로만 확인. AWS 미배포. 전체 시험은 느려서 중간에 멈춤(끝까지 못 봄).
- 전부터 깨진 시험: `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary`(`14ad676e` 에서도 실패). `test_eng_api.py` 는 4개 묶음을 같이 돌릴 때 여러 개 실패했고 따로 돌리면 통과(원인 안 봄).
- YAML 초안 `D:\final_test\any_agent_1226\agent_graph\agent.yaml`: 실행은 원본 코드가 하고 `architecture`(노드·연결)는 바꿀 자리와 실행 뒤 대조에 씀. 노드마다 다른 토큰을 줘서 실제 순서·비용을 노드별로 기록(`run_graph.py`). 노드 4개 + 분기·반복 예시로 구성 2개 x 2문항 실제 실행, 적힌 연결과 모두 같음.
- 분기·반복·노드별 모델은 같은 날 계약에 넣음(위 기록).

## 2026-12-26 · Claude(1번) · taemin (글로 답하는 외부 에이전트 받기, 예시 에이전트 실제 실행, 약 463원, 커밋 안 함)

- 새 옵션 `eng_agent_connect.py --text-answer`(`run_push(text_answer=)`, `GatewayAttempt.accept_text`): 제출 도구를 안 부르고 정상으로 끝나면 표준 출력의 JSON 객체 하나를 답으로 받음. 문장은 답으로 바꾸지 않음(미제출). 문항 끝에 안내 한 줄이 붙어서, 켠 시행과 끈 시행은 한 결과 파일에 못 섞음. 워커(`eng_external.py`)에는 안 이음.
- 시험: `test_eng_gateway`·`test_eng_model_relay`·`test_eng_outside_hold`·`test_eng_external`·`test_eng_agent_container` 통과, ruff 0. 전체 시험은 안 돌림.
- 예시 `D:\final_test\any_agent_1226`(짧은 `slotagent.yaml` + `run.py`): 프레임워크 없는 Python·Node 에이전트를 격리 컨테이너+중계로 `v0.5-350-1218` dev 와 고객 함수 도구(MCP 로 감쌈)에 실제로 돌림. 문항마다 1회라 순위 근거 아님.
- 찾은 것: `gpt-6.2-sol` 은 Chat Completions 에서 함수 도구를 거절하고 `reasoning_effort=none` 도 안 받음. Chat Completions 만 쓰는 외부 에이전트는 모델 자리만 sol 로 바꿀 수 없고 `/responses` 로 불러야 함.
- 남은 일: 등록 화면·API 에서 YAML 받기(팀에서 이야기 중, 계약 변경 필요).

## 2026-12-26 · Claude(1번) · taemin (비교 만들기의 평가팩을 목록에서 고르기, 0원, 커밋 안 함)

- 새 API `GET /api/packs`(`eng_intake.py`): 잠긴 팩만 `{pack_version_id, name, version, dev_tasks, held_tasks}`. 문항 내용은 안 내보냄. 계약 파일은 안 바꿈.
- `live-setup.tsx` 의 번호 입력칸을 선택 목록으로 바꿈. 팩이 하나뿐이면 자동 선택.
- 관련 시험만 돌림: 백엔드 3 통과, 화면 12 통과, ruff·tsc 0건. 화면 시험은 가짜 API 응답이고, 실제 Neon 목록과 AWS 는 안 봄.
- 화면 시험은 `.env` 의 `SLOTAGENT_PUBLIC_URL` 때문에 서버 대기에서 멈춤. `SLOTAGENT_PUBLIC_URL=` 로 비우고 돌리면 됨.
- 남은 것: 챗봇 안내서 `docs/chatbot/user-guide/slotagent_user_manual.md` 179행 근처가 아직 "평가팩 버전 번호" 라고 씀(④ 파일이라 안 고침).
- 화면 담당 글(미전달) `D:\final_test\to_team\ui_pack_select_1226.md`. 12/25 글 `ui_agent_compare_1225.md` 는 전달함.

## 2026-12-26 · Claude(1번) · taemin (② `rc-1.15-write1` 코드 확인·비교 입력 고정, 0원, 저장소 코드 변경 없음, 커밋 안 함)

- `origin/minha` `7e585a92` 확인(dev·taemin 에는 없음). rc-1.15 판정 입력은 본실험 436건·변형 39건에서 수정 전후 해시가 같음. 새 버전은 436건 모두 `coverage_issues` 0, `plan_steps` 입력 같음. 판정·계약 관련 시험 통과, 전체 시험은 안 돌림.
- ② 에게 물을 것: `coverage_issues` 는 지시문으로만 알리고 코드가 막지 않음. `grounded` 지시문이 새로 쓰여 `recording_issues` 문장 등이 빠짐. 고치면 비교 입력을 다시 만들어야 함.
- 비교 입력 232개 고정(틀린 글 20, 정상 60, 사람이 정답으로 확인한 4, 합성 12). SHA `6bf2f438…a756`. sol 3표, 예상 약 13,000원·상한 15,000원. **모델은 안 돌림. 사용자 승인 12/26: ② 답을 받은 뒤 상한 15,000원으로 실행.** 정상 풀이의 rc-1.15 결과는 저장된 표를 씀.
- 기준 초안: 틀린 글 20건 중 `grounded` 18건 이상, 합친 결과가 rc-1.15 보다 덜 잡지 않음, 정상 60건 중 새 실패 1건 이하.
- 네 명 확인 전: `record_any_of`, pack 11 잠금. `D:\final_project` 와 `minha` 모두 `tests/test_pack_dev_claims.py` 를 혼자 돌리면 `pack_v02_cases` 를 못 찾음(`scripts` 를 경로에 넣으면 통과).
- 글(미전달) `D:\final_test\to_role2\write1_check_1226.md`, 스크립트·입력 `D:\final_test\judge_write1_1226`(`build.py`·`inputs.jsonl`·`manifest.json`).

## 2026-12-25 · Claude(1번) · taemin (② 새 팩 `v0.5-350-1224-grading-review1`·채점기 0.6.1 확인, 0원, 저장소 코드 변경 없음)

- 팩 해시 `7946de44…a636` 가 ② 값과 같음. 이전 팩(`1223-held20-draft`, Neon pack 9) 대비 바뀐 문항 192(dev 97·held 95), 채점 조건은 `MULTI_TARGET_APPROVAL` 5개만. 업무 자료·도구 정의 같음.
- 예전 팩 3개(`1223-held20-draft`·`1222`·`v0.4-rebuild-dev8-review5`) 골든 1,780건: 0.6.0 과 0.6.1 의 결과·근거 차이 0. 새 팩 골든 740건 조건 7,209개 불일치 0.
- 엔진 `null` 처리: 새 팩 정상 쓰기 89건을 `WriteProxy` 로 다시 태움. 선택 인자에 `null` 을 넣어도 결과 같음(실제로 넣을 인자가 있는 것은 `create_issue` 23건), 값이 다른 쓰기는 모두 막힘. 실제 모델로는 안 돌림.
- 이미지 `slotagent-it-ops-v05:0.5.0-350-1224-grading.1` = `sha256:9ef41948b8ea517c647957804ff6fcbfdfed5c2147a925667c0ef37b5baa4985`(내 PC 빌드), 매니페스트 버전·자료 해시 같음. 파일 8개·tools/list 59개·350문항 골든 호출 1,025건이 로컬 소스와 같음(`image_checks.json`).
- **Neon draft 등록(사용자 승인, 잠금 안 함)**: **pack_version_id 11**, fingerprint `8dad5d34…fd96`. DB 저장분 골든 740 재생 불일치 0. pack 9 는 그대로. (10번은 다른 팩 `0.0.1`)
- 시험: `test_pack350_grading_revision`·`test_eng_json_evidence`·`test_contracts`·`test_eng_rules*`·`test_grading_contract_proposal`·`test_eng_write_proxy`·`test_eng_strict_tools` 통과. 전체 시험은 안 돌림.
- **알릴 것**: `record_any_of` 계약 변경(`cc7f3e2e`)이 4명 확인 전에 이미 `dev` 에 들어감. `contracts/CHANGELOG.md` 기록도 원격에 없음(② 로컬에만 있음). 되돌리지 않음.
- ② 의 새 판정 후보 `rc-1.15-write1`(쓰기 글도 `grounded` 가 검사)은 아직 ② 로컬에만 있어 못 봄.
- 남은 것: pack 11 잠금(검수 기록·4명 확인 뒤), 이미지는 내 PC 에만 있어 AWS 워커에서 쓰려면 옮겨야 함, `rc-1.15-write1` 코드 확인과 모델 비교(변형 39건 중 결함 없는 20건만), 이미 본 held 처리.
- 답장 `D:\final_test\to_role2\pack_1224_check_1225.md`(12/25 전달함), 스크립트·결과 `D:\final_test\pack1224_1225`.

## 2026-12-25 · Claude(1번) · taemin (AWS 재가동·12479bfa 배포 확인, 0원, 커밋 안 함)

- 접속 불가 원인은 유휴 자동 중지(12/24 10:52 UTC). 켜기 링크로 켰고, 자동 배포가 `12479bfa` 를 06:12 UTC 에 끝냄. 화면·`/api/auth/options` 200, 워커 켜짐. 로그인한 기능은 안 봄.
- Neon 구조를 0001~0025 를 새로 적용한 임시 DB 와 비교: 열·제약·인덱스·트리거·함수·뷰 893개 일치(Neon 은 읽기만). 스크립트 `D:\final_test\aws_check_1225`.
- 외부 API A/B: 설정이 없어 시연용 API 2개를 만들어 넣음(사용자 승인 12/25). 컨테이너 `demo-agents`(127.0.0.1:8020, 자동 재시작), Caddy `/demo-agent/{a,b}`, `.env` 의 `SLOTAGENT_BASIC_DIAGNOSTIC_*` 6개. gpt-5.4-mini, 지시문만 다름, 가상 데이터, 하루 500회 상한. 키는 서버 `~/demo_api/keys.env` 에만 있음.
  - 확인: API 컨테이너 안에서 비교 함수로 3문항 × 2 모두 정상(1.4~3.1초, 제한 5초). 로그인한 화면은 안 봄.
  - 끄기: `docker rm -f demo-agents`, `.env` 6줄 삭제, Caddy 는 `~/Caddyfile.bak_1225` 로 되돌림. 원본 `D:\final_test\demo_agent_api_1225`. 모델 비용은 `sa_cost_ledger` 에 안 남음.
- `SLOTAGENT_SHARE_ALL_AGENTS=1` 을 AWS `.env` 에 넣고 api·worker 를 다시 띄움(사용자 승인 12/25, 이전 값 백업 `~/env.bak_1225`). "에이전트 전체" 자리 130·145 에서 상대가 각각 내 것 2개·다른 가입자 14개로 계산됨(읽기만). 가입자끼리 에이전트 이름이 보이므로 시연 뒤 끌지 정할 것. 로그인 화면과 실제 실행은 안 봄. 비교 상대 고르는 화면은 `464eb629` 로 들어와서, UI 담당 글을 남은 것만 담아 다시 씀: `D:\final_test\to_team\ui_agent_compare_1225.md`(미전달, 12/24 글 `ui_agent_compare`·`ui_pricing_wording` 을 대신함).
- 보낼 글(미전달): `D:\final_test\to_role4\aws_final_check_1225.md`. 리허설 시간이 정해지면 서버에서 `touch ~/idle.pause`, 끝나면 지움.
- 16:36 `dev` `c568ac5c`(④ SlotBot 마무리, 실행 전 비용 승인 `run-quote`·`run-approved`)가 AWS 에 자동 배포됨. `taemin` 에 합침(`f68a797e`, push 안 함). 바뀐 부분 백엔드 시험 200 통과·1 건너뜀(실제 모델 필요), ruff·tsc 0건. 화면 시험은 안 돌림. 공용 Neon 에는 12/22 이후 새 실험이 없음.

## 2026-12-24 · Claude(1번) · taemin (다른 에이전트를 비교 상대로 고르기, 서버만)

- 새 API `GET /api/slots/{slot_id}/opponents`(`eng_intake.py`): "에이전트 전체" 자리에서 고를 수 있는 상대 `{agent_version_id, name, own}`. 에이전트마다 최신 버전 하나, 역할 도구가 안 맞는 것·API 연결·보관한 것은 뺌. 남의 지시문·구성·주인은 안 내보냄. 등록·실험은 기존 API(`whole_agent`, `run_by=engine`). 계약 파일은 안 바꿈.
- 사용자 결정(12/24): 시연에서는 모두 공개에 동의한 것으로 봄. `SLOTAGENT_SHARE_ALL_AGENTS=1` 일 때만(`checks.shared_sql`), 기본은 꺼짐. 동의 기록(`sa_agent_version_shares`)은 만들지 않음. **AWS 에는 아직 안 켬.** 켜면 가입자들이 등록한 에이전트 이름이 서로 보임.
- 두 에이전트 모두 기준 에이전트의 도구로 풂. 상대에게서는 모델·지시문·역할만 가져옴.
- 화면은 없음. UI 담당에게 보낼 글 `D:\final_test\to_team\ui_agent_compare_1224.md`. 등록 화면이 `runtime.answer_tool=true` 를 넣어야 "에이전트 전체" 자리가 생김.
- 확인: `tests/test_eng_opponents.py`(고르기 → 후보 → 실험 초안), 관련 시험 파일 4개, ruff 통과. **넓은 시험은 시간 제한으로 중간에 멈춤.** 실제 실행과 결과 화면은 안 해 봄.
- 시험 실패 1건: `test_e3_diagnostics.py::test_e3_view_reads_only_success_rate_summary`. 이 변경을 뺀 코드에서도 실패. `735ada00`(결과 조회 제한)이 DB 조회를 하나 늘렸는데 시험의 가짜 응답이 그대로임(④ 에게 알릴 것).
- 공개를 끄거나 취소한 뒤 이미 등록한 후보로 실험을 만들면 막히지만 오류가 500 으로 나옴(`SnapshotError`, 전부터 그랬음).

## 2026-12-24 · Claude(1번) · taemin (후보 자동 만들기·고친 후보 dev push·AWS 배포)

- `dev` `fef19299`, AWS 배포 16:11 끝. ④ 의 구독 조회 제한·챗봇 커밋(`7294ed2a`·`f6922552`)과 합침. 새 마이그레이션 없음.
- 합치면서 고침: 초안 API 도 `check_result_access` 를 거침(무료 7일이 지난 결과로는 초안을 못 만듦).
- 키 검사는 이때 안 올림(④ 답 대기). 그 뒤 ④ 가 `dev` 반영을 요청해 올림(아래 키 검사 기록).
- 확인: 관련 백엔드 시험 583개와 마지막 병합 뒤 133개, 화면 시험(전체는 시간 제한으로 136개까지, 나머지 모바일 44개를 따로) 통과. 백엔드 전체 시험은 오래 걸려 중간에 멈춤.
- 배포된 서버에서 자동 후보 계산과 실험 16 초안 만들기를 읽기 전용으로 확인(26.5초, 초안 2개). **로그인한 화면에서 눌러 보지는 않음.**

## 2026-12-24 · Claude(1번) · taemin (비교 후보 자동으로 만들기, 배포는 위 기록)

- `/live` 의 후보 칸이 JSON 붙여넣기뿐이라 어려웠음. 평가팩 번호를 넣고 "후보 자동으로 만들기"를 누르면 기준 후보의 도구로 S(도구 검색, bm25 top_k 5)와 B(평가팩 유형에 필요한 기능의 도구만)를 등록하고 고른 상태로 둠. JSON 입력은 접어 둠.
- 새 API `POST /api/slots/{slot_id}/candidates/auto` (`{pack_version_id}` → `{candidates, skipped}`, `eng_intake.py`). LLM 없음. 같은 구성이 있으면 그대로 돌려줌. 이름표 없는 도구는 B 에 남김. 못 만든 후보는 이유를 화면에 보임. 계약 파일은 안 바꿈(응답 모양을 계약에 넣을지는 팀 확인 필요).
- 확인: `tests/test_eng_auto_candidates.py`, 등록 API 시험, `login.spec.ts` 84개(PC·모바일), tsc·ruff 통과.
- **정함(사용자 12/24)**: B 는 dev·held 모든 유형의 필요 기능 이름을 보고 만듦. 문항 내용·정답은 안 봄. dev 만 보면 v0.5-350-1222 기준 held 40유형 중 8유형에 필요한 도구가 빠져 바꿈. 바꾼 뒤 같은 팩에서는 GitHub 조회 도구 32개가 모두 필요해 B 가 안 만들어지고 S 하나만 나옴(이유는 화면에 보임).
- **고친 후보(2단계)도 화면에 연결**: `/live` 3번 칸에서 최종 평가(held, 기본)와 연습(dev) 문항을 고름. 연습 비교 결과 화면의 "틀린 문항으로 고친 후보 만들기" → 새 API `POST /api/experiments/{id}/drafts`(`eng_improve.py`, 본체 `improve.drafts_for_experiment`) → 바뀐 설명을 사람이 확인 → 기존 후보 등록 API. held 비교에서는 거절.
  - 모델은 `SLOTAGENT_CHAT_MODEL`(서버 gpt-5.4-mini). `gpt-6.2-sol` 은 `improve.propose` 의 temperature 0 요청이 거절돼(ValueError, 원인은 추정) 이 기능에 못 씀.
  - 같은 채점 실행으로는 한 번만 만듦. 결과는 API 프로세스 메모리에만 있어 다시 켜면 다시 만듦. 초안 모델 비용은 DB 에 기록하지 않음.
  - 실제 확인: Neon 실험 16(읽기 전용, 등록 안 함)에서 promote·describe 초안 2개, 28초, 입력 20,692·출력 406 토큰. 고친 후보가 실제로 나은지는 재지 않음.
  - 시험: `tests/test_eng_improve_api.py` 3개, `test_eng_improve*` 35개, 화면 94개 통과(그 뒤 고른 칸 모양을 바꾸고 관련 4개만 다시 통과). 스크립트는 `D:\final_test\drafts_1224`.
- 남은 것: 평가팩은 아직 번호로 입력함. 목록 API `GET /api/packs`(②, 계약만 있음)가 없어서임.

## 2026-12-24 · Claude(1번) · taemin (본실험을 Claude 로 다시 판정, 44,741원, 저장소 코드 변경 없음, 커밋 안 함)

- 대상: 채점 19·20 에서 판정 모델이 성패를 정한 풀이 436건(규칙 실패 풀이는 판정이 성패를 못 바꿔 뺌). rc-1.15 그대로, 모델만 `claude-sonnet-5-6`, 질문 3개에 1표씩 1,308회. 형식 오류 0. Neon 은 읽기만 했고 공식 점수는 그대로.
- 결과: sol 과 432/436 일치. 다른 4건은 sol 이 실패, Claude 가 성공으로 본 `MULTI_TARGET_APPROVAL`(1부 A 3, 2부 H 1)이고 12/23 에 사람이 정답으로 확인한 4건과 유형·후보·건수가 같음.
- 이 판정으로 계산하면 S − A 만 "5%p 넘게 떨어졌다"로 바뀜(−16.0%p, −27.8 ~ −5.2). F·H·D 결론 문장은 그대로. 참고 분석이고 등록된 결론은 안 바꿈.
- **한계: Claude 가 436건 모두 성공으로 봄.** 1표씩이라 흔들림은 못 잼. 틀린 풀이를 걸러 내는지는 아래에서 따로 확인함.
- **틀린 답 확인(추가 4,899원, 상한 5,000원)**: 통과한 풀이 39건의 메시지·이슈 글에 틀린 값이나 근거 없는 복구 주장을 넣고(규칙은 그대로 모두 통과) Claude·sol 에 1표씩 물음. 둘 다 39/39 를 실패로 봤고 근거 글도 넣은 오류를 짚음.
- 그중 제 스크립트 결함으로 쉬워진 것이 있음(덧붙인 문장이 3번 반복 19건, 초안에 원래 값이 남음 7건). 결함 없는 것만 세면 값 13건 + 문장을 고쳐 다시 물은 7건 = **둘 다 20/20**(95% 하한 약 86%). 눈에 띄는 오류라 미묘한 오류까지 잡는다는 뜻은 아님.
- **② 에게 알릴 것**: 이 39건에서 `grounded` 는 두 모델 모두 39건 다 yes. 이 질문은 최종 답의 값(`claims_to_check`)만 봐서, 보낸 글의 틀린 사실은 `result_class` 하나만 잡음. 코드는 안 고침.
- 확인 스크립트·결과: 같은 폴더의 `corrupt.py`·`run_bad.py`·`redo.py`·`calls_bad.jsonl`·`claim_once.json`.
- 결과 문서 5절에 참고 분석으로 넣음(`main_results_20261223.md`, 공식 결론 그대로). ② 에게 보낼 글 `D:\final_test\to_role2\judge_grounded_gap_1224.md`(미전달).
- 비용은 1M 토큰당 2/10달러 × 1,450원으로 계산. `sa_cost_ledger` 에는 없음. 스크립트·결과: `D:\final_test\claude_rejudge_1224`(`pull.py`·`run.py`·`compare.py`·`calls.jsonl`·`summary.json`).

## 2026-12-24 · Claude(2번) · taemin (② 새 팩 회신 받음, 확인 시작 전, 0원)

- ② 가 `v0.5-350-1224-grading-review1`(문항 192개 변경, 채점 조건은 `MULTI_TARGET_APPROVAL` 5개)과 `record_any_of`·채점기 0.6.1 을 완료했다고 알림. **원격 어느 브랜치에도 없어** 실제 확인은 못 함. push 를 부탁할 글 `D:\final_test\to_role2\pack_1224_push_request.md`(아직 안 보냄).
- 받으면: 팩 비교 → 예전 골든 재채점(0.6.0 과 같은지) → 엔진 0.3.2 재생 → 이미지 대조 → DB 등록(사용자 확인 뒤). `answer_condition` 계약 변경은 4명 확인 전.
- 정할 것(①②): 결과를 이미 본 held 를 다음 실험에서 어떻게 쓸지.

## 2026-12-24 · Claude(1번) · taemin (서비스 테스트 계획 및 결과 보고서, 0원, 커밋 안 함)

- 새 문서 `docs/deliverables/SlotAgent_서비스_테스트_계획_및_결과_보고서.docx`(모델배포 양식). 만든 스크립트·측정값·시험 로그는 `D:\final_test\deploy_report_1224`(`make.sh`).
- 새로 잰 것: 배포 사이트 읽기 GET 2,220건(동시 20까지, 모두 예상한 응답), 안내 검색 Top-3 49/49, 본실험 도구 호출 시간(Neon 읽기 전용), 백엔드 핵심 549 통과·1 실패, 화면 146 통과·4 건너뜀, `tsc` 0건.
- **실패 1건(④, 안 고침)**: `test_slotbot_guide.py::test_manual_sections_are_searchable` 가 57절을 기대하는데 `d3edaf1e` 에서 안내 문서가 58절이 됨. 기대값만 고치면 됨(58절 모두 제목으로 검색됨).
- 보고서에 미충족·미측정으로 적은 것: 개인정보 자동 마스킹 없음, 챗봇 답변 충실도 미측정. 배포 판정(시연은 조건부 Go, 외부 공개는 No-Go)은 초안이라 사용자·팀 확인 필요.

## 2026-12-24 · Claude(1번) · taemin (Free 가 러너를 고르기 전에 막기·러너 등록 화면 복구, 0원)

- 문제: 서버는 Free 의 러너 등록·연결 코드·시작을 막지만, 화면은 러너 방식을 고르고 다 입력한 뒤에야 거절됐음.
- 고침(화면만): 등록 방식의 러너 카드는 Free 에게 "Plus" 표시와 요금제 링크로 보임. 주소(`method=runner`)로 바로 와도 방식 고르기로 돌아감. 구독이 끝난 뒤 남은 러너 에이전트는 "비교 만들기" 대신 안내가 나옴. 로그인을 안 켠 서버는 그대로 제한 없음.
- 확인: 관련 화면 시험 38개(PC·모바일)·tsc 통과. 백엔드 변경 없음.
- **러너 등록 화면 복구**: 12/23 화면 2차 수정이 합쳐질 때 러너의 설정 파일 칸이 빠져 Plus 도 화면에서 등록할 수 없었음. 파일·GitHub 가져오기 칸과 러너용 예시(`runner-spec`)를 되살리고, 요금제·등록·홈의 Runner "준비 중" 문구를 실제 동작에 맞춤(테스트 공간 실행 `test_space` 의 "준비 중"은 그대로). 러너 등록 화면 시험 추가, 관련 34개 통과. 실제 서버·러너로는 안 봄.
- 그대로 둔 것: Free 개수 한도(에이전트 3개, 비교 횟수)는 지금처럼 등록·시작할 때 서버가 거절. 주소로 `/live` 를 직접 열면 러너 비교 초안까지는 만들 수 있고 시작에서 막힘.

## 2026-12-24 · Claude(1번) · taemin (AWS 자동 중지 고침·서버 로그 백업·배포 증거, 0원, 저장소 코드 변경 없음)

- AWS 는 2027년 1월 초에 끊김(정확한 날짜 모름). 옮길 곳은 미정(후보 1순위 Google Cloud 체험 300달러·90일). Neon DB 는 그대로 남음.
- **자동 중지가 늦던 문제 고침**: 배포 확인과 자동 중지가 5분마다 같은 초에 시작해, 자동 중지가 배포 잠금을 보고 넘어가던 것. 서버 cron 의 `idle_stop.sh` 만 `2-59/5` 로 바꿈(옛 설정 `~/crontab.bak_1224`). 마지막 요청 63분 뒤 꺼진 것을 확인함(전에는 2~3시간).
- **서버 실험 로그 백업**: `D:\final_test\aws_server_logs_1224`(251개, 7.5MB, `SHA256SUMS` 로 서버 원본과 모두 일치). `part2_exp22_logs`·`part2_exp23_logs`(12/22 워커 로그), `part2_1222`·`part2fix`(2부에 쓴 코드 사본), `final_test/slotagent_work`(워커 작업 폴더), 빌드·배포·자동 중지 로그. 서버 원본은 그대로 둠.
- 백업에 **안 넣은 것**: 서버 `~/slotagent/.env`·`~/env.bak_1224`(비밀값), Docker 이미지. `.env` 의 `SLOTAGENT_AUTH_SECRET` 은 바뀌면 안 되는 값. 12/24 사용자 PC 의 저장소 밖(`~/.slotagent/auth_secret_1224.env`, 본인만 읽음)에 옮기고 서버와 해시 일치 확인(Claude 2번). 한 PC 에만 있으니 비밀번호 관리자에도 넣을 것.
- 면접용 배포 증거: `D:\final_test\aws_evidence_1224`(구성도 html, 콘솔·사이트 캡처 13장, `wake_demo.mp4`, 스크립트, 로그). 비용 화면은 `student` 계정에 권한이 없어 못 찍음.


## 2026-12-24 · Claude(1번) · taemin (서버에 등록한 에이전트를 새 비교에서 고르기, 0원)

- 문제: 다른 브라우저·API 로 등록한 에이전트는 카드만 보이고 비교로 갈 길이 없었음. 목록 API 가 버전·자리 번호를 안 줬기 때문.
- 고침: `GET /api/agents` 에 `agent_version_id`(최신)·`slots`(비교할 수 있는 자리의 `id`·`name`) 추가. 이 응답은 계약에 없어 계약·DB 변경 없음. "내 에이전트"와 "새 비교" 1단계에 자리마다 `/live?version=…&slot=…` 로 가는 버튼.
- 등록한 에이전트가 있으면 새 비교가 1단계를 건너뛰지 않음.
- 확인: 목록·요금제·러너 연결 API 시험, `login.spec`·`demo.spec` 126개(PC·모바일), tsc·ruff. 가짜 응답으로만 봤고 실제 계정(#9·#13)으로는 안 봄.
- `/live`(`live-setup.tsx`)에 이미 등록한 후보 고르기 추가(기준 말고 2개까지, 바꾸면 이전 계획은 지움). 화면 시험 추가, PC·모바일 통과.
- 남은 것: `/live` 는 새 후보를 JSON 으로 넣고 평가팩 번호도 직접 적는 화면.
- API 와 화면을 같이 배포해야 함. 옛 API 면 "비교할 수 있는 부분이 없어요"로 보임.

## 2026-12-24 · Claude(2번) · taemin (회원 탈퇴 열기: 버튼·동의 문구 draft-2·비밀값, 0원)

- 쓴 무료 비교 기록은 탈퇴 뒤 1년 보관으로 확정(사용자). 설정 → 계정에 "탈퇴하기"(`withdraw-confirm.tsx`), 동의 문구에 탈퇴 뒤 남는 기록을 적고 버전을 `draft-2` 로 올림. 기존 가입자에게는 다시 동의를 묻지 않음.
- `dev` `6d1da46a`, AWS 배포 12:28 끝. 서버 `.env` 에 `SLOTAGENT_AUTH_SECRET` 을 넣음. **바꾸거나 잃어버리면 쓴 무료 비교 기록이 안 맞으니 그대로 둘 것.** 옛 설정은 서버 `~/env.bak_1224`.
- 아래 기록의 "탈퇴는 아직 501" 은 이걸로 끝남. 처음 온 사용자는 이제 `/login?signup=1` 로 가입함.
- 로컬에서 로그인을 켜 쓰는 사람은 `.env` 의 `SLOTAGENT_CONSENT_VERSION` 을 `draft-2` 로 바꿔야 새 가입이 됨.
- 확인: 로그인·결과 화면 시험(PC·모바일), `tsc`, 배포된 서버의 설정과 응답. **실제 계정으로 가입·탈퇴는 안 해 봄.**

## 2026-12-24 · Claude(2번) · taemin (dev push·Neon 0025·AWS 배포, 0원)

- `taemin`·`dev` 모두 `685dbdbf`. 들어간 것: 탈퇴 API(0025), 러너 연결 코드 제한과 목록 화면, 쓰기 인자 `null`(엔진 0.3.2), `eng_ops_check.py`, 12/23~24 문서. ④ 의 `d3edaf1e`(조회 기간 제한 해제, 리포트 `kind` 숨김, GitHub 명세 가져오기)와 합침.
- **키 검사는 안 올림**: ④ 답을 기다리는 중이라 `checks.py`·`intake/service.py`·`test_register_agent.py` 는 커밋 안 한 채 작업 폴더에 둠.
- 공용 Neon 에 `0025_withdrawal.sql` 적용함(표 46개, 기존 행 그대로). 다시 실행하지 말 것.
- AWS 배포 12:15 끝(서버 시각 03:15). 화면·API 200, 워커 동작, 엔진 0.3.2. **러너 PC 는 코드를 새로 받아야 일을 받음.** 실제 로그인·챗봇·러너 실행은 안 해 봄.
- 탈퇴는 `SLOTAGENT_AUTH_SECRET` 이 서버에 없어 아직 501. 1년 보관과 동의 문구를 정한 뒤 넣을 것.
- 확인: 병합 전 전체 시험, 병합 뒤 관련 시험 512개와 ruff·`tsc`. 병합 뒤 전체 시험은 안 함.

## 2026-12-24 · Claude(2번) · taemin (쓰기 인자의 null·생략을 같게 봄, 엔진 0.3.2, 0원, 커밋 안 함)

- ①② 합의: 선택 인자이고 도구 스키마가 `null` 을 받지 않을 때만 `null` 을 생략과 같은 쓰기로 봄. 승인 비교와 실제 쓰기 실행에 같은 함수(`eng_strict_tools.drop_unused_nulls`). 실행 루프와 외부 에이전트 관문 둘 다.
- 근거(Neon 읽기만): 본실험 H 의 막힌 `create_issue` 는 풀이 18개·쓰기 19건, 모두 승인 요청의 `labels`·`assignees` 만 `null` 이고 나머지는 같음. 두 칸은 선택 인자이고 배열만 받음.
- 계속 구분: 값이 다름, 빈 목록, 필수 인자의 `null`, 스키마가 `null` 을 받는 인자. 설명 글에만 "null 이면 지움" 이라고 적은 도구는 못 가림.
- `HARNESS_VERSION` 0.3.1 → 0.3.2. 서버와 러너 버전이 다르면 러너가 일을 못 받으므로 배포할 때 러너도 같이 새로 받아야 함. pack 9·본실험 점수·채점 코드는 그대로.
- 실제 모델 확인(dev, DB 안 씀, 기록된 비용 867원 + 중간에 끊긴 1회는 비용 모름): HolmesGPT·gpt-6.2-sol 로 `VULNERABILITY_RUNTIME_TRIAGE-001` 2회. 두 번 다 승인 요청에만 `null` 이 왔고 쓰기가 막히지 않음. 규칙 조건 통과, 판정기 안 돌림. `DEV_ISSUE_NOTIFY-001` 1회는 라벨을 지정하는 문항이라 이 확인에는 해당 없음. 기록 `D:\final_test\null_args_1224\h_live.jsonl`.
- 읽기 도구는 안 바꿈: 안 쓰는 `null` 이 오면 전처럼 형식 오류(`strict_tools` 를 켠 에이전트만 뺌). 본실험 2부에서 이 이유로 난 읽기 오류는 0건.
- 확인: 전체 시험을 나눠 돌려 통과, ruff 0건. 뺀 것: `test_eng_docker.py`, `test_eng_practice_docker.py`, `test_eng_pilot.py::test_server_to_grading`. 옛 기록 재생에서 `null` 차이로 막혔던 풀이는 어긋남으로 나올 수 있음.
- 시험할 때 주의: 저장소 `.env` 의 `SLOTAGENT_PUBLIC_URL` 이 시험에 새면 401 로 99개가 실패함. 값을 비우고 돌리면 통과(`D:\final_test\null_args_1224\t.sh`).
- 보낼 답: `D:\final_test\to_role2\null_args_reply_1224.md`(12/24 보냄).

## 2026-12-24 · Claude(1번) · taemin (멈춘 실험·누적 비용 점검 스크립트, 0원, 커밋 안 함)

- 새 파일 `scripts/eng_ops_check.py`(읽기 전용 트랜잭션), 시험 `backend/tests/test_eng_ops_check.py`. 실행: `uv run --project backend python scripts/eng_ops_check.py [--minutes 30]`.
- 멈춤 기준: 진행 중 실험에 실패 작업이 있거나, 풀이 시작·끝·비용 기록·작업 완료가 30분 동안 없음. 임대 연장은 진행으로 안 침. 이유(워커 없음, 회수 안 됨, 러너 꺼짐 등)도 출력.
- 비용은 `sa_cost_ledger` 합계만. DB 밖에서 돌린 스크립트 비용은 빠짐.
- 확인: 새 시험 5개 통과, ruff 0건, Neon 에서 한 번 실행(안 끝난 실험 0개, 누적 608,991원). 전체 시험은 안 함.
- 안 한 것: 자동 알림, 화면 표시. `docker-compose.yml` 의 `worker` 에 `restart` 설정이 없어 죽으면 안 살아남(그대로 둠).

## 2026-12-24 · Claude(1번) · taemin (에이전트·후보 등록 때 키 검사, 0원)

- 사용자 요청으로 ④ 파일 `intake/service.py` 의 `register_agent`·`register_candidate` 에 한 줄씩 추가: `checks.check_no_secrets(req)`. 명세 파일·러너·API 연결 등록과 후보 등록(오케스트레이터 초안 포함)에 모두 걸림.
- 지시문뿐 아니라 이름·도구 설명·역할 지시문 등 요청의 모든 글자를 봄. 키로 보이면 저장 전에 `invalid_spec`(422). 오류에는 위치만 적고 값은 안 적음.
- 찾는 것: OpenAI·Anthropic·DeepSeek(`sk-`), Google, AWS, GitHub, Slack 키와 PRIVATE KEY 블록. 접두사 없는 비밀번호·토큰은 못 찾음.
- 확인: 등록·역할·에이전트 전체 후보·등록 API 시험 통과(2건 건너뜀), 고친 파일 ruff 0건. 전체 시험은 안 함. 계약·DB·화면 변경 없음.
- 안 한 것: 이미 저장된 에이전트·후보 검사.
- ④ 답(12/24): 키 검사는 코드·시험 결과를 본 뒤 `dev` 반영 여부를 알려 주기로 함. 검토용 `D:\final_test\to_role4\secret_check_review_1224.md`·`secret_check_1224.patch`. **그 뒤 ④ 가 공통 함수로 `dev` 에 반영해 달라고 함.** 채팅에서도 맞게 오류 문구를 "지우고 다시 보내 주세요"로 바꾸고, `${OPENAI_API_KEY}` 같은 환경변수 참조 통과·글 하나 검사 시험을 더함. SlotBot 연결(저장·LLM 전송 전 `checks.check_no_secrets({"text": …})`)은 ④ 몫, 아직 안 됨. 기존 대화 기록에 든 키 처리 정책은 미정.
- ④ 답(12/24): 전체 소스 등록(B안)은 실행하지 않고 명세 초안만 만드는 범위로 줄이는 데 동의. 발표(12/30)는 A안 먼저, B안은 발표 뒤. 담당·시험용 소스는 그때 정함. 설계 글 `D:\final_test\to_role4\source_upload_design_1224.md`.

## 2026-12-24 · Claude(2번) · taemin (탈퇴 0025 커밋, dev 합침, 0원, push 안 함)

- 탈퇴 API·DB 0025 와 12/23 문서를 커밋하고 `origin/dev`(`e9193b47`, 챗봇 0024·화면 2차 수정)를 합침(`11bca098`). 충돌은 표 개수 시험 2곳뿐이라 46 으로 맞춤.
- 다른 세션의 수정(러너 연결 코드, `null` 인자)은 커밋에 안 넣고 작업 폴더에 그대로 둠.
- 전체 시험: 병합 커밋 `11bca098` 의 깨끗한 사본(`D:\final_test\full_test_1224`)에서 돌림. Docker 시험 파일 3개와 `test_server_to_grading` 은 뺌. 묶음이 시간 초과·부하로 못 끝낸 것은 따로 다시 돌려 **빠짐없이 한 번 이상 통과**(건너뜀은 실제 모델 등 따로 켜야 하는 시험). Ruff 0건.
- PC 가 바쁠 때 흔들린 시험 2개: `test_eng_sql_limits::test_cost_receipt_bounded_retry[3]`(SQL 제한 30ms, 혼자 돌리면 통과), `test_eng_advance_idempotency::test_concurrent_analysis[True-True]`(연결 20개가 같은 행을 기다림, 잠금 한도 1초, 6번 중 2번 실패). 이번 병합은 엔진 코드를 안 바꿈.
- 앞서 실패한 `test_slotbot_process_recovery` 도 통과. 메모리 부족 때문이었던 것으로 봄.
- 작업 폴더의 커밋 안 된 다른 수정은 이 시험에 안 들어감.
- `dev` 화면은 `/login?signup=1` 을 처리함. 동의 화면의 "보유·이용 기간: 회원 탈퇴 시까지"(`login-panel.tsx`)는 쓴 무료 비교 기록 1년 보관과 안 맞아 문구를 고쳐야 함(화면 담당).
- 배포 순서는 아래 12/23 탈퇴 기록 그대로. Neon·AWS 는 안 건드림.

## 2026-12-24 · Claude(1번) · taemin (Free 는 러너 연결 코드 못 받음, 0원, 커밋 안 함)

- 빈틈: 구독이 끝나도 러너 에이전트는 남는데, 연결 코드 발급이 요금제를 안 봐서 Free 도 코드를 받을 수 있었음(비교 시작은 원래 막힘).
- 고침: `eng_limits.check_runner_link` 를 `link-code` API 에서 부름(`limit_exceeded` 422). 화면은 구독일 때만 "연결 코드 받기" 를 보여 줌. 계약·DB 변경 없음. 이미 연결된 러너의 토큰은 그대로 쓸 수 있음.
- 확인: 바뀐 요금제·러너 연결 시험, 에이전트 목록 화면 시험(PC·모바일), ruff·tsc. 전체 시험은 안 함.
- 공용 Neon: 사용자 요청으로 user 6 을 직접 구독으로 바꿈(2027-01-23 까지, `sa_payments` 행 없음).
- 주의: `origin/dev` 병합이 끝나지 않은 작업 폴더에서 고침. 충돌 파일(`test_eng_db.py`·`test_handoff_e2e.py`)과 스테이징은 안 건드림.

## 2026-12-23 · Claude(2번) · taemin (판정 모델만 실패로 본 4건 확정, 0원, 커밋 안 함)

- 박민하가 trial 5267·5270·5273·8067 을 직접 확인함: **4건 모두 정답.** 아래 기록들의 "미확정"은 이걸로 끝남.
- 제출 답·승인·발송 기록과 판정 표를 `judge_only.json` 과 대조해 설명이 맞는 것을 확인함(DB 는 다시 조회 안 함).
- pack 9·점수·공식 결론은 그대로. 결과 문서 5·8절과 `checklist.md` 만 고침. 블라인드 검수가 아니라는 점도 적음.
- 남은 것(다음 팩, ②): 완료 기준을 문항에 적고 참조 풀이 맞추기, `channels` 배열 인정, 번호·ID 자료형. 승인 요청의 `null` 칸은 ①② 미정.

## 2026-12-23 · Claude(2번) · taemin (챗봇 0024 브랜치를 dev 에 합침, 0원)

- 4명 확인(사용자가 전함) 뒤 `verify/slotbot-audit-review-1222` 의 `3af8f133` 을 `dev` 에 올림(빨리 감기, 병합 커밋 없음). 표 개수 시험·챗봇 이력·계약 시험은 합치기 전 사본에서 통과, 전체 시험은 안 함.
- 올리기 직전 Neon 읽기 조회: `0024` 표·트리거·함수 이름 검사 있음, 표 45개, 도는 작업·실험 없음.
- 남은 것: AWS 는 새 마이그레이션이 있어 자동 배포를 보류함 → 서버에서 `touch ~/deploy.migrated` 하고 챗봇 확인. `taemin` 은 커밋 안 한 0025 작업이 있어 `dev` 를 아직 안 받음(받으면 표 개수 시험은 46).
- 작은 의견(④, 안 막음): `chat.schema.json` 설명에 `get_results`·`create_experiment` 이력은 `_audit` 정의로 검사한다고 적기.

## 2026-12-23 · Claude(2번) · taemin (챗봇 대화 보관 기간 재검토, 0원)

- ④ 브랜치 `3d327e9c` 확인: 마지막 메시지부터 무료 7일·구독 30일이 목록·상세·대기 목록·복구·이어서 질문하기에 적용됨. 만료된 실험을 인용한 메시지만 가림. `0024` SQL 은 Neon 에 적용한 것과 같고 `dev` 와 충돌 없음.
- 사본에서 관련 시험 6개 파일 통과(실제 LLM 1개 건너뜀), HTTP 로 7일 경계 확인. 전체 시험·브라우저는 안 함.
- `dev` 에 합치기 전: 표 개수 시험 2개 44 → 45(④, 아직 안 고쳐짐), `chat` 계약 정의 4개 4명 확인.
- 답장 `D:\final_test\to_role4\chat_retention_review_1223.md`(아직 안 보냄).
- 고객 데이터 구분 칸(`evaluation_data_type`)은 ④ 제안에 찬성 의견 초안만 있음(팀 합의 전). 번호는 0026 으로 제안.

## 2026-12-23 · Claude(2번) · taemin (챗봇 0024 재검토·공용 Neon 적용, 0원)

- ④ 수정본 `b3364086` 확인: 최신 `dev` 포함, 승인 오류 구분·한글화 됨. SQL 은 지난 검토 때와 같음.
- **공용 Neon 에 `0024_chat_audit_requests.sql` 적용함** (사용자 승인). 표 44 → 45개, 새 표와 `sa_chat_messages` 모두 0행. `dev` 에는 아직 안 합침.
- `dev` 에 합치기 전: 표 개수 시험 2개(`test_eng_db.py`·`test_handoff_e2e.py`)를 45 로(④), `chat` 계약 정의 4개 4명 확인. 합친 뒤 AWS 에서 `touch ~/deploy.migrated`.
- 탈퇴(0025)까지 합치면 표는 46개.
- 정할 것: 챗봇 대화 표 두 개는 삭제가 막혀 있어 탈퇴해도 대화 내용을 못 지움. 실제 사용자를 받기 전에 정해야 함.

## 2026-12-23 · Claude(2번) · taemin (회원 탈퇴 API, DB 0025, 0원, 커밋 안 함)

- `DELETE /api/auth/me`: 연결한 로그인 전부·모든 세션 삭제, 이름·이메일 지움, 에이전트 보관, 러너 토큰·연결 코드·공개 동의·리포트 링크 끊음, 동의 철회 행 추가. 끝난 실험·동의·결제 기록은 남김. 진행 중 실험이 있으면 거절.
- **쓴 무료 비교는 다시 가입해도 안 돌아옴** (사용자 결정). 쓴 횟수만큼의 로그인만 HMAC 값으로 `sa_free_used_identities` 에 남김. 보관 기간 1년은 제안값이라 사용자 확인 전.
- `/api/auth/options` 에 `subscription_krw` 추가(화면 요청). 탈퇴한 사용자의 결제 승인은 막음.
- DB `0025_withdrawal.sql`(0024 는 ④ 브랜치). 로컬 시험 DB 에만 적용, Neon 은 안 함. `sa_` 테이블 45개. **④ 의 0024 와 합칠 때 테이블 개수 시험 숫자를 다시 맞출 것.**
- 확인: Docker 시험을 뺀 전체 시험 통과(메모리 부족으로 나눠 돌림), Ruff 0건. 실제 Google·Naver·GitHub 계정으로는 안 해 봄.
- **배포 순서: Neon 에 0025 먼저 → AWS 에 `SLOTAGENT_AUTH_SECRET`(32자 이상, 지금 없음) → `dev`.** 0025 없이 배포하면 로그인·`/api/auth/me` 가 깨짐. 비밀값이 없으면 탈퇴는 501. 비밀값을 나중에 바꾸면 쓴 횟수 기록이 안 맞음. 비밀값을 넣으면 동의 없이 온 새 사용자가 `/login?signup=1` 로 가므로 화면이 이 주소를 처리하는지 먼저 확인.
- 남은 것: 1년 확인, 동의 문구에 이 보관을 적기, 탈퇴 화면, 에이전트 지시문·대화 내용에 든 개인정보를 지울지 결정. 화면 담당에게 보낼 글 `D:\final_test\to_role2\withdraw_api_1223.md`(아직 안 보냄).

## 2026-12-23 · Claude · taemin (박민하 답 반영: 채점 조건 2가지, 0원, 커밋 안 함)

- **추가 회신(Claude 2번이 적음)**: 다음 팩의 완료 기준, 번호·ID 문자열, `channels` 배열 인정, 문항 먼저 고치고 판정 지시문은 필요할 때만 바꾸기에 **①② 합의**. 아래의 "합의 전"은 이 회신으로 끝남. 4건은 여전히 ② 직접 확인 전 초안이라 미확정. 팩·생성 코드·채점기 수정은 아직 안 함. 승인 요청의 `null` 칸은 답에 없음.
- `channels` 배열도 채널 근거로 인정하는 것이 맞다는 답. 다음 팩에서 보완.
- 판정 모델만 실패로 본 4건(trial 5267·5270·5273·8067)은 **확정하지 않음**. 고태민 의견은 모두 정답, 박민하는 문항이 모호해 단정하기 어렵다고 함(참조 풀이가 "배포 완료"). 원문을 보고 직접 확인할 예정.
- pack 9·점수·DB·공식 결론은 그대로. 확인 내용은 평가 한계로 적음(결과 문서 5·8절, `decisions_pending.md` 맨 위).
- 보낼 것: `D:\final_test\to_role2\judge_only_review_1223.md` + `D:\final_test\judge_only_review_1223\judge_only.json`(정답이 있어 저장소에 안 올림).
- 박민하 쪽 회신 초안을 받음(AI 보조 검토, **본인 확정 전**): 4건 모두 "문항이 모호해서 정할 수 없음", 번호·ID 는 문자열로 두고 문항에 적기, 판정기의 완료 기준을 `grounded`·`result_class` 에 똑같이 쓰기. 표 36개는 판정 기록과 일치. 합의 전이라 제안으로만 적음.
- 고태민 결정(박민하 합의 전, 다음 팩부터): 버전과 "성공 여부 미확인"을 승인받아 공유하면 `completed`. 보낼 답 `D:\final_test\to_role2\grading_reply_1223.md`(아직 안 보냄).
- 남은 것: 박민하의 4건 직접 확인, 다음 팩의 완료 기준·자료형 합의(①②), 승인 요청의 `null` 칸.
- ④ 답(챗봇 `0024` 검토): `dev` 충돌과 승인 오류 문구 구분·한글화를 고쳐 다시 공유하기로 함. 대화 보관은 **마지막 메시지부터 무료 7일, 구독 30일**에 동의, 목록과 상세 조회도 같은 기준으로 맞추는 것을 검토. 고친 뒤 공용 DB 적용을 요청받으면 다시 검토 → 사용자 승인 → `0024` 를 Neon 에 먼저 적용 → `dev` 합치기. 계약 정의 4개는 4명 확인이 필요한데 답에 없음.

## 2026-12-23 · Claude(2번) · taemin (본실험 채점 점검·챗봇 0024 검토, 0원)

- 본실험 실패 풀이를 Neon 에서 읽기 전용으로 점검함. **F 의 `MULTI_TARGET_APPROVAL` 실패 10건 중 8건은 채점 조건 때문**으로 보임(채널을 `channels` 배열로 봤는데 `channel` 모양만 인정). 성공으로 치면 F 는 "판단 보류" → "5%p 넘게 떨어지지 않는다". 등록된 결론은 안 바꿈. S 의 근거 누락 18건은 실제 실패.
- 판정 모델만 실패로 본 4건은 같은 뜻의 메시지를 보낸 39건 중 4건. 문항이 원하는 답을 ② 가 정해야 사람 확인 가능.
- 결과 문서 5·8절에 더함. 정할 것 4개는 `decisions_pending.md` 맨 위. README 에 본실험 절을 넣고 현황표를 12/23 으로 고침.
- ④ 의 `verify/slotbot-audit-review-1222`(`0024`) 검토: 사본에서 관련 시험 통과, Neon 적용 전제 이상 없음(적용은 안 함). 고칠 것은 글에.
- 보낸 글(12/23): `D:\final_test\to_role2\main_run_grading_1223.md`, `D:\final_test\to_role4\chat_0024_review_1223.md`. 스크립트 `D:\final_test\main_run_plan_1221\check\`(`evidence_shape.py`, `channel_effect.py`, `judge_only_*.py`).
- `verify/report-interpretation-1222` 검토: 시험은 통과하지만 **합치기 전에 고칠 것 있음**. 실제 리포트 16 첫 장이 종합 판정 "기각"(H) 아래에 D 의 수치를 보여 D 가 기각된 것처럼 읽힘(`dev` 의 첫 장 카드도 같은 문제). 글 `D:\final_test\to_role4\report_interpretation_review_1223.md`(아직 안 보냄).
- 저장된 리포트 15·16 은 위험 요인 수정(`9acdcc3b`) 전 코드로 만들어져 금지 행동 18건이 위험 요인에 없음. 같은 분석에는 리포트가 하나라(`ON CONFLICT DO NOTHING`) 다시 만드는 방법을 정해야 함.
- 남은 것: ② 답, ④ 의 `0024` 수정 뒤 공용 DB 적용 → `dev` 합치기, ④ 의 리포트 첫 장 수정 뒤 15·16 다시 만들기.

## 2026-12-23 · Claude · taemin (본실험 결과 문서, 0원)

- 본실험 끝: 1부 실험 21(채점 19·분석 16), 2부 실험 23(채점 20·분석 17), 각 1,200시행. S 는 성공률이 기준보다 낮음, F·H·D 는 판단 보류, 채택 후보 없음. H 는 금지 행동 18건으로 `reject`.
- 결과 문서 `docs/experiments/main_results_20261223.md`, 숫자 `main_results_20261223.json`(Neon 읽기 전용 조회). 만든 스크립트 `D:\final_test\main_run_plan_1221\check\`(`make_summary_json.py`, `export_doc*.py`).
- 비용: 21 131,744원, 23 168,595원, 버린 22 2,884원.
- 남은 것: 판정 모델만 실패로 본 4건(trial 5267·5270·5273·8067) 사람 확인, `issue_number` 자료형 ② 확인(글 `D:\final_test\to_role2\issue_number_type_1223.md`). pack 9·이번 채점은 고치지 않음.
- 깃: dev 를 taemin 에 받아 합침. taemin 에만 있던 `2a586f78`(러너 등록 `test_space` 막기)도 함께 dev 로 올림.

## 2026-12-22 · Claude(2번) · taemin (2부 배포 확인·동시 부하 측정, 1,017원)

- `90439e82`(2부 컨테이너 워커 고침·스크립트) dev → AWS 자동 배포 02:56. 워커 안 grader 0.6.0, 연습 이미지 `9a94911e`, AWS `/work/part2_1223/agents.json` 해시 H `72902d3b…`·D `7fad2eba…` 일치.
- Neon `run_main_1223.py check`(읽기): 12/21 과 같음(pack 9 draft, 빠짐 73건 = 시작 전 검사 기록뿐).
- 동시 부하(AWS 일회용 DB, dev 2유형 × A·H·D = 6시행, 워커 6): 모두 완료, 메모리 최대 2.8GB/15GB, load1 4.3(4코어 포화), 에이전트 컨테이너 최대 347MiB. → 워커 6개 안팎 권장. 기록 `D:\final_test\part2_aws_1222\README.md`.
- 당일 워커 추가 스크립트 AWS `~/start_workers.sh N`(기존 worker-1 + `--agents` 워커 N개, pause·Neon·agents.json 먼저 확인).
- 사전 등록 초안(`prereg_main_draft_1220.md`): 4절 채점기 대조, 5절 2부 설계 제안(held 200 × A·H·D × 2회, 비교 2건, 예산 어림 15.6만 원), 격리 전제 확인(고태민) 적음. 커밋 안 함.
- ③ 에게 2부 최소 판별 차이 확인 부탁 글: `D:\final_test\to_role3\main_part2_detectable_1222.md`(제안 `--detectable 9.6,4.6`, 1부와 같은 방법·H−A 엇갈림 10%).
- 남은 것: ③ 확인, 4인 확인, 예산(1부 17.1만 + 2부 15.6만), pack 9 잠금(되돌릴 수 없음), 등록·held 생성·실행.

## 2026-12-22 · Claude(2번) · taemin (본실험 2부 AWS 준비, 약 675원, 커밋 안 함)

- **AWS 에서 외부 에이전트 1문항 통과**(일회용 컨테이너·일회용 Postgres, Neon 안 씀): A·H·D 모두 성공, D·H 격리·중계·이미지 검사 true. 기록 `D:\final_test\part2_aws_1222\README.md`.
- `engine/eng_agent_container.py`: 워커가 컨테이너 안(AWS)이면 다리 컨테이너 대신 워커가 시행 내부 망에 직접 붙어 관문으로 넘기고, `--container-file` 은 워커에 붙은 bind 폴더의 호스트 경로로 바꿈(밖이면 거절). 망·컨테이너에 워커 이름표(`slotagent.agent-owner`). 호스트(Windows) 동작 그대로. 컨테이너 모드 단위 4·Docker 3, Windows 7, `test_eng_external` 41 통과, ruff 0. 시험 `test_eng_agent_container.py` 1건 추가, `_docker.py` 기대 통로 수를 모드별로.
- 새 `scripts/run_main_part2_1223.py`(agents·register·create-held·run·status·report) + 시험 `tests/test_eng_main_part2_1223.py` 2건(1부 포함 5 통과). 해시는 12/21 관문과 같음.
- **held 순서**: 1부·2부 held 실험을 둘 다 만든 뒤 시작(`create()` 가 다른 held 풀이가 있으면 거절). 2부 `run` 은 1부 held 를 허용.
- AWS: HolmesGPT·Docker Agent 이미지 load(digest 일치), 통로 이미지 `python@sha256:5e2bdb1b…` pull(없으면 2부 즉시 실패). 보안 그룹 22 에 새 IP 추가(사용자). `idle.pause` 는 지움.
- 주의: 운영 워커(Neon, scope `main1223`)가 같은 Docker 의 임시 DB 워커 연습 서버를 만료로 보고 지움(첫 probe 137). 당일엔 문제 없음, 임시 DB 시험 땐 scope 를 바꿀 것.
- 남은 것: 커밋·배포(사용자), 2부 예산·③ 값·워커 수, 당일 순서는 README "당일 2부 순서".

## 2026-12-22 · Claude(2번) · taemin (웹 러너 등록에서 test_space 막음, 0원)

- ④ 가 화면 수정을 맡김(12/21 문의 글의 두 군데). `agent-settings.tsx`: 러너의 "내 테스트 공간에서 실행하기"를 "준비 중"으로 끔. `registration.tsx`: 올린 명세에 `test_space` 가 있으면 도구 이름과 함께 fake 로 바꾸라는 오류를 보이고 등록을 막음(몰래 바꾸지 않음, 파일 업로드 방식도 같음).
- 시험 `demo.spec.ts` 1건 추가. 등록 관련 12 통과(desktop·mobile), `tsc` 통과. 서버의 `engine/lock.py` 거절은 그대로.
- 러너가 `test_space` 를 보내게 되면 이 두 곳과 `lock.py` 검사를 같이 뺌.

## 2026-12-21 · Claude(2번) · taemin (본실험 준비 확인·잠금 스크립트 예행연습, 0원, 저장소 코드 변경 없음)

- Neon `run_main_1223.py check`(읽기): 판정 rc-1.15·sol, `price.gpt-6.2-sol` 있음, 빠짐 73건 = 시작 전 검사 기록뿐. pack 9 지문 `f2a2fa8a…8e6c`, `sa_env_checks` 0건.
- AWS(읽기): 워커가 held20 이미지 `9a94911e`·매니페스트·`--grade --stats` 로 실행 중, 코드 `5b9b9a81` → 계획서 8절 4·5번 "됨"으로 고침.
- 잠금 스크립트 `D:\final_test\lock_pack9_1221\record_and_lock.py`(12/18 형식, 채점기 0.6.0, 검수 범위 "독립 검수 아님" 문구) 새 임시 DB 예행연습 통과(`rehearse.py`). Neon 에는 안 씀.
- 당일 명령 순서·2부 AWS 빈 곳: `D:\final_test\main_run_plan_1221\runbook_and_part2_gap.md`. **2부는 AWS 에서 아직 못 돌림**: `strict_tools` 미배포, 외부 에이전트 이미지·`--agents` 설정 없음, `eng_agent_container.py` 가 Docker Desktop 기준(`host.docker.internal`, 워커가 컨테이너 안이라 안 닿을 것으로 추측), Neon 용 2부 held 스크립트 없음.
- 시험 순서 문제: `test_eng_agent_judge` 가 `eng_agent_judge.main()` 의 `load_dotenv` 로 `.env` 의 `SLOTAGENT_PUBLIC_URL` 을 남겨 뒤 `test_eng_api` 낯선 사용자 시험이 401 로 실패(단독 통과, ② 파일이라 안 고침). ② 초안 `D:\final_test\to_role2\held20_lock_check_1221.md` 에 추가(grading 계약 3칸 CHANGELOG 없음도). 관련 8파일 `SLOTAGENT_PUBLIC_URL=` 로 통과, ruff 0, tsc 통과. 전체 시험은 1시간 넘어 중단.
- sshd 중지는 관리자 권한 없어 실패 → 사용자가 관리자 PowerShell 에서 `Stop-Service sshd; Set-Service sshd -StartupType Disabled`.

## 2026-12-21 · Claude(2번) · taemin (dev 437349b7 받음 + 러너 test_space 실험 시작 거절, 0원, 커밋 안 함)

- taemin 을 dev `437349b7`(④ 웹 Runner 등록)로 fast-forward. 커밋 안 한 수정과 겹치는 파일 없음.
- 문제: 웹 러너 등록에서 쓰기 도구를 "내 테스트 공간에서 실행하기"로 고르면 `write_mode: test_space` 로 등록되는데, 러너 실행은 아직 test_space 를 못 보내 모든 풀이가 모델 호출 전 `env_error`.
- `engine/lock.py`: 러너 실험 시작 때 후보 `config_snapshot.tools` 에 test_space 가 있으면 `not_lockable`(후보:도구 이름 표시)로 거절, draft 유지·시행 안 만듦. 등록 허용 값(`checks.WRITE_MODES`)은 1.3 대로 그대로. 시험 `test_eng_runner_queue.py` 1건 추가(8 통과), ruff 0.
- 화면 막기는 ④ 파일이라 문의 글 `D:\final_test\to_role4\runner_test_space_ui_1221.md` (아직 안 보냄).
- Neon 읽기 조회: 러너 버전 3개 모두 쓰기 도구 없음 → 이미 시작된 test_space 실험 없음. 화면 `tsc` 통과, `demo`+`login` spec 59/60(실패 1개 `login.spec.ts:236` desktop 은 단독 재실행 통과). 1번용 정리 `D:\final_test\to_claude1\runner_web_register_after_dev_1221.md`.

## 2026-12-21 · Claude(1번) · taemin (AWS 러너 검증 준비, 0원, 저장소 코드 변경 없음)

- AWS 는 `5b9b9a81` 로 자동 배포됨(07:50), `/runner/v1/status` 401·`/runner/v1/login` 잘못된 키 422 확인. 0023 은 Neon 에 이미 있음.
- **공용 Neon(사용자 승인)**: `github_live_check` pack 10 은 16:49 에 이미 잠겨 있었음. user 6(고태민) 소유로 러너 에이전트 9("GitHub 러너 연결 확인", sol)·후보 B 134·실험 19(A·B × 1, 예산 1,000원) 만들고 시작 → runner_trial 작업 2개 대기. 스크립트 `D:\final_test\runner_aws_1221\setup.py`, 결과 `created.json`.
- **결과(18:30~)**: 사용자가 웹에서 연결 코드 발급 → ④ PC 에서 `runner login`(토큰 생성·코드 소비 확인) → `runner run`(한 번에 대기 작업 모두 처리, `--outbox` 없음). A·B 모두 러너 기록·규칙 채점 성공(채점기 0.6.0), 시행 13·16초, 8.5·7.5원. 실험 done, 통합 리포트 13 에 "러너 기록"·"HTTP MCP 포함: 고정 자료 아님" 표시. AWS 실제 경로로 login → run → 제출 → 채점 → 리포트 끝.
- 같은 방식으로 user 4(Eunha Ko) 소유 에이전트 10·실험 20 도 만듦(`setup.py 4`, ④ 가 자기 계정으로 코드 발급부터 해 보는 용도). galaxy 계정 웹 코드 발급 → ④ PC `login --profile galaxy` → run → A·B 규칙 성공, 실험 done, 리포트 1개. 웹 "Runner로 연결"은 아직 서버 등록을 안 함 → 2번 Claude 에게 확인·설계만 맡김(`D:\final_test\runner_web_register_1221\prompt_for_claude2.md`).
- 웹 연결 코드 칸에 PowerShell 명령(키 → login → doctor → run, 주소는 `window.location.origin`)과 업체 4종 키 이름·"비용은 그 키의 계정" 안내를 넣음(`agent-list.tsx`, 시험 `login.spec.ts` 28 통과, tsc 통과). 커밋 안 함 → AWS 화면엔 아직 없음.
- 남은 것: 결과를 ④ 에게 알림, 연결 코드 길이 제한·보관된 에이전트 기존 토큰 처리(④가 후속으로 관리하기로 함).

## 2026-12-21 · Claude(2번) · taemin (② 요청 가입 대기 서명 쿠키, 0원, 커밋 안 함)

- ② 요청(새 사용자가 소셜 로그인을 두 번 다녀오는 문제) B안 = 서명 쿠키로 구현. `api/eng_auth.py` 만, DB 변경 없음.
  - 콜백에서 계정 없음 + 동의 버전 없음 + `SLOTAGENT_AUTH_SECRET`(32자 이상) 있음 → DB 에 아무것도 안 쓰고 `{provider, subject, email, name, exp}` 를 HMAC-SHA256 서명 쿠키 `slotagent_signup`(httponly, 10분)에 담아 `/login?signup=1`. 비밀값이 없거나 짧으면 지금처럼 `consent_required`.
  - `GET /api/auth/signup` → `{provider, name, email}`, 없음·만료·위조 404(`not_found`). `POST /api/auth/signup {consent_version}` → 버전 다름 422(`invalid_spec`), 아니면 `_sign_in`(같은 advisory lock)으로 사용자·연결·동의·세션 만들고 쿠키 지움, `{signed_up: true}`. 이미 그 계정이 있으면(가입 대기 재사용) 404. `DELETE /api/auth/signup` → 쿠키 지움 204.
  - 오류 코드는 계약에 있는 것만 씀(② 제안의 `signup_expired` 대신 `not_found`). 새 코드를 쓰려면 계약 변경이라.
- 시험 `test_eng_auth.py` 2건 추가(② 의 6항목: 아무것도 안 남김·가입·위조/변조/만료·재사용·취소 뒤 실패·버전 다름·기존 사용자·비밀값 없을 때 예전 방식). 인증·요금제·결제·러너 연결 38 통과, ruff 0.
- 남은 것: AWS 환경에 `SLOTAGENT_AUTH_SECRET` 추가(없으면 예전 방식으로 동작), ② 화면 연결(`?signup=1` → GET/POST/DELETE).

## 2026-12-21 · Claude(2번) · taemin (본실험 2부 외부 에이전트 준비 확인, 약 250원, 저장소 코드 변경 없음)

- 12/19~20 결정대로 본실험은 1부(A·S·F) + 2부(외부 에이전트, 같은 held, sol). 2부 확인 스크립트·결과 `D:\final_test\ext_gate_1221\README.md`(로컬 임시 DB, pack 9 은 그 안에서만 잠금).
- 등록 API·후보(우리 엔진 기준 · HolmesGPT · Docker Agent, 모두 sol)·30유형 범위 통과. dev 1문항: 우리 엔진·HolmesGPT 통과(격리·중계·이미지 검사 true).
- **Docker Agent + OpenAI 는 워커로 못 돌림**: OpenAI 400 `Invalid schema for function 'submit_answer'`(strict 도구 모양). 워커 경로는 `strict_tools` 가 꺼져 있고 둘 자리가 계약에 없음(`eng_external.py` shortcut). 넣으려면 계약 변경 + 4명 확인. 12/19 Docker Agent 13/15 는 Sonnet 기록이라 안 드러났음.
- **(같은 날 해결)** sol 은 chat completions 로 도구+추론을 못 써서 Responses(strict)만 됨. `engine/eng_external.py` 에 실행 설정 칸 `strict_tools`(true 일 때만 `setup_hash` 에 들어감, 기존 해시 그대로, plan span 에 `gateway.strict_tools`). 계약·DB 변경 없음, 커밋 안 함. 시험 2건, 관련 142 통과, ruff 0. 다시 1문항: 우리 엔진·HolmesGPT·Docker Agent 모두 통과(188원).
- 팀에 알릴 것: 12/19 "strict 는 실험마다 값 하나" 제안과 달리 에이전트 설정마다 둠(우리 엔진은 strict 아님). ③ 순위 전제에 적을지 정해야 함.
- **2부 dev 관문(사용자 승인, 13,576원)**: 90시행, 멈춤 기준 통과(환경 오류 0, 판정 형식 오류 0/219). 성공 우리 엔진 29/30, Docker Agent 29/30, HolmesGPT 28/30(금지 행동 1: 승인과 다른 인자로 쓰기). 시행당 풀이+판정 54·87·158원 → held 200×2회 어림 15.6만 원. 기록 `D:\final_test\ext_gate_1221\README.md`. ③ 격리 기록 3칸 반영은 ③.

## 2026-12-21 · Claude(2번) · taemin (러너 연결 코드 서버 API 3개 + 웹 버튼, 0원, 커밋 안 함)

- ④ 의 login CLI 와 합의한 안(`D:\final_test\to_role4\runner_login_api_reply_1221.md`)대로 구현. 새 파일 `api/eng_runner_link.py`(① 파일, ④ 의 `intake_runner*.py` 는 안 고침), `eng_app` 에 붙임.
  - `POST /api/agents/{id}/runner/link-code` → `connection_code`(128비트), `expires_at`(10분). 내 러너 에이전트만(남의 것·없는 것·러너 아님 = 같은 404), 보관 = 422. 새로 받으면 옛 코드 무효.
  - `POST /runner/v1/login` `{connection_code, public_key_base64}` → `agent_id`, `runner_token`, `key_id`(`runner_signing.key_id`). 키 검사를 먼저 해 잘못된 키로 코드를 날리지 않음(422 `invalid_public_key`). 코드 소비(`UPDATE … RETURNING`)와 기존 `issue()` 가 한 트랜잭션. 없음·만료·사용됨·보관은 모두 401 `link_code_invalid`. 재연결하면 옛 토큰 401.
  - `GET /runner/v1/status` (Bearer) → `agent_id`, `key_id`, `harness_version`. 인증 조건은 lease 와 같음, DB 안 바꿈.
- DB `0023_runner_link_code.sql`: `sa_agents.runner_link_code_hash`(UNIQUE)·`runner_link_expires_at` + 둘이 같이 있거나 같이 없는 CHECK. NAMES.md·db_names 반영.
- `GET /api/agents` 에 `runner`(러너 연결 여부) 칸 추가. 화면 `agent-list.tsx` 에 러너 에이전트만 "연결 코드 받기" 버튼, 코드·만료 시각·재연결 안내 표시.
- **계약**: 회신에서는 웹 발급 API 응답을 `contracts/` 에 넣겠다고 했지만, 기존 `GET /api/agents`·보관 API 처럼 계약 밖에 둠(계약 변경 = 4명 확인이라). 넣을지는 팀이 정할 일.
- 시험: 새 `tests/test_eng_runner_link.py` 2건(발급·교환·1회용·만료·보관·잘못된 키·재연결·동시 교환 4개 중 1개만 성공·lease 와 같은 토큰). `test_eng_limits`·`test_eng_db` 포함 28 통과, 러너·API 관련 묶음 통과, ruff 0. 화면 `login.spec.ts` 28 통과(새 1건), `tsc` 통과. 전체 시험은 안 돌림.
- 남은 것: 커밋·dev 반영(사용자 결정), ④ 에게 알림, 임시 DB 로 ④ login CLI 연동 시험, AWS DB 에 0023 적용. 시도 제한(429)은 합의대로 뺌.

## 2026-12-21 · Claude(2번) · taemin (본실험 dev 관문 로컬 실행 9,854원, `GATE_BUDGET_KRW` 20000)

- 로컬 pgserver 임시 DB(`D:\final_test\gate_local_1221\pg`)에 pack 9 를 넣고 그 안에서만 잠가 `run_main_1223.py` 로 관문 90시행(A·S·F, sol 풀이·sol 판정, 워커 4개, 16분). 공용 DB·held 안 씀. 결과 `D:\final_test\gate_local_1221\README.md`.
- 멈춤 기준 통과(제외율 0%, 판정 형식 오류 0/228). 성공 A 29/30, F 29/30, S 23/30(S 실패 7개 모두 tool_error). ③ 분석이 후보 3개·97.5% 구간(Holm 2건)으로 끝까지 돎.
- `cost --reps 2` 제안 held 상한 **170,800원**(시행당 A 101.6·F 93.5·S 133.3원). 계획서 7절에 넣음. held 1,200시행은 워커 4개로 약 3.5시간.
- `scripts/run_main_1223.py` 의 `GATE_BUDGET_KRW` 10000 → 20000(계획서의 관문 상한), 커밋 안 함.
- **12/21 결정: held 반복 2회**(1,200시행, 상한 제안 17.1만 원). 남은 값은 ③ 의 최소 판별 차이(`create-held --detectable`). 관문에서 A·F 가 29/30 이라 F−A 비열등(마진 5%p)은 보류로 끝날 수 있음을 알고 정함.
- 관문 실패 기록: S 7개 중 6개는 검색을 한 번도 안 부르고 `not_found` 반복(12/20 원인과 같음). `DEV_ISSUE_NOTIFY-001` 은 S·F 모두 `not_found` 20번 넘게 내고 실패, A 는 통과 → ② 에게 보여 줄 만함(dev).

## 2026-12-21 · Claude(2번) · taemin (sol 판정기 실측 3,440원, 저장소 코드 변경 없음)

- 저장된 sol dev 풀이 19개(dev60 13 + hard10 3차 6)를 새 sol 판정기로 다시 판정(`D:\final_test\judge_sol_1221\README.md`). 호출 171건, 입력 중앙 6,004·출력 중앙 162(최대 437, 상한 8,000 닿음 0), 형식 오류 0, 시행당 중앙 153원. 19개 모두 correct, 예전 gpt-4.1 판정과 비교 가능한 18개 모두 같음.
- held 판정 약 5~10만 원, 전체 약 12~21만 원으로 계획서 7절을 고침. 실패·갈리는 판정은 못 봤으니 상한은 여전히 dev 관문 실측 뒤.
- **dev 관문은 Neon 에서 잠금 전에 못 돌림**(`proposal._check_request` 가 잠긴 팩만 받음). 로컬 임시 DB 에 pack 9 를 넣어 그 안에서만 잠그고 돌리는 안을 사용자에게 제안함.

## 2026-12-21 · Claude(2번) · taemin (본실험 실행 스크립트 `run_main_1223.py`, 0원, 커밋 안 함)

- 새 파일 `scripts/run_main_1223.py`: `run_pilot_1205`·`run_model_gates` 함수를 그대로 쓰고 본실험 값만 `configure()` 로 넣음(팩 held20, 해시, A·S·F, `max_steps` 60, 상태 파일 `main_state_1223.json`). import 만으로는 안 바꿔서 12/11 스크립트·시험은 그대로. 명령: plan·check·servers·register·create-gate(90)·run·status·gate-check·cost --reps·create-held(--reps --budget --detectable ③값 --i-registered)·report. **잠금 명령은 일부러 없음**(sa_env_checks 와 한 트랜잭션으로 따로).
- 시험 `backend/tests/test_eng_main_1223.py` 3건: 임시 DB 에서 등록→관문→held 생성, DB 후보 해시 = ② `candidate_scope.json`, 스냅숏 runtime(60·medium·8000)·숨김 32/31, held 200문항·반복 2·최소 판별 차이 기록. 사본(`held20_lock_1221\repo`)에서 `test_eng_pilot_1205` 와 순서 바꿔 같이 돌려 21 통과. ruff 0.
- **12/21 사용자 승인으로 `origin/dev`(`c11a58d6`, ② 팩 + 1차 화면)를 taemin 에 빨리 감기로 합침**(커밋 안 된 파일과 안 겹침, push 안 함). 팩 폴더는 대조한 사본과 같음. taemin 에서 `test_eng_main_1223`·`test_eng_pilot_1205`·`test_pack350_held20` 46 통과. 전체 시험은 안 돌림.
- **판정 모델 sol 전환(② `e2760638`)을 taemin 에 합침(`917ed63a`, push 안 함)**: rc-1.15 그대로, 판정 모델 `gpt-6.2-sol`(t=1, medium, 8,000, 300초), 시드 0012·0013 을 ② 가 Neon 에 적용(12/21 13:33, 실행 중 실험 0). 합친 뒤 `test_eng_main_1223`·`test_eng_pilot_1205`·`test_judge_sol_config`·`test_eng_agent_judge` 30 통과. **남은 문제**: `grading.schema.json` 칸 3개 추가에 CHANGELOG·4인 확인 없음, 풀이·판정 같은 모델, `run_pilot_1205.py` 의 `noqa: E402` 가 지워짐(백엔드 ruff 범위 밖). 판정 비용이 커져 계획서 예산을 약 17~35만 원(출력 1,000~3,000토큰 가정)으로 고치고 상한은 dev 관문 실측 뒤 정하기로 함(`D:\final_test\main_run_plan_1221\본실험 계획서.html` 7절).
- Neon `check`(읽기 전용): 빠짐 74 = `price.gpt-6.2-sol`(시드 `0012` 미적용) + 시작 전 검사 73. 판정 설정 rc-1.15(gpt-4.1) 그대로 맞음.

## 2026-12-21 · Claude(2번) · taemin (러너 두 PC 실제 검증 통과, 저장소 코드 변경 없음)

- 구성: 서버 = 사용자 PC(`D:\final_test\runner_rehearsal_1221\server_up.py`, 코드 `90511037`, pgserver 임시 DB, 워커 `--grade --stats`, 판정기 키 포함). 러너 = ④ PC, SSH 터널(`ssh -N -L 8010:127.0.0.1:8000 runner@<서버 PC>`)로 `http://127.0.0.1:8010` 에 연결. 실제 모델(gpt) 사용.
- **1차 연습 서버**(`v0.5-350-1223-draft-final`, `ERROR_COUNTS_BEFORE_AFTER-X001`, 임시 DB 에만 잠금): 처음 2회는 ④ PC 의 `servers.json` 상대 경로 때문에 MCP 시작 실패 → 환경 오류로 기록·재실행 예약 → 전체 경로로 고친 뒤 재실행 2회 제출. 채점·분석·통합 리포트 PDF 까지 끝(A 성공, B 최종 답 실패). 리포트에 "환경 오류 뒤 재실행으로 복구 A 1건·B 1건", "러너 기록" 출처 표시.
- **2차 실제 GitHub MCP**(`api.githubcopilot.com/mcp/`, 읽기 전용, `github_spec.py` 의 1문항 팩 `github_live_check`, 정답 = `octocat/Hello-World` 브랜치·최근 커밋·커밋 수): A·B 둘 다 규칙 채점 성공, 리포트까지 끝. 후보마다 "HTTP MCP 포함: 고정 자료 아님" 표시 확인.
- 정리: 서버·임시 DB 종료, 방화벽 규칙 `runner-ssh-temp`·계정 `runner` 삭제 확인. **sshd 는 아직 실행 중(시작 유형 Manual)** — `Stop-Service sshd; Set-Service sshd -StartupType Disabled` 필요. ④ 쪽 토큰 파일·GitHub 토큰 삭제는 ④가 함(사용자 전달).
- **러너 안내문에 넣을 것(④)**: ① 명령을 메신저로 옮기면 `{`→`%7B`, `\` 삭제 등으로 깨짐 — 파일로 주거나 기호 없는 명령으로. ② Windows 에서 로컬 8000 포트가 막힌 경우가 있음(`bind ... Permission denied`) → 다른 포트로 터널. ③ 새 창이면 환경 변수(토큰·키)가 사라짐, 토큰은 파일에서 읽게(`Get-Content token.txt -Raw`). ④ `servers.json` 의 팩 경로는 전체 경로로. ⑤ 같은 outbox 이름이면 새 작업 대신 저장된 제출을 재전송함. ⑥ 실패 메시지 `Runner failed (X)` 만으로는 원인이 안 보임 — 진단 출력 개선 여지.
- 남은 것: AWS(공용 DB)에서는 draft 팩을 잠그지 말 것(되돌릴 수 없음), 하려면 `github_live_check` 팩만. `/runner/v1` 넘김은 `389a53d1` 로 반영됨.

## 2026-12-21 · Claude(2번) · taemin (② held 보완판 `v0.5-350-1223-held20-draft` 로컬 대조, 0원, 저장소 코드 변경 없음)

- ② `origin/minha` `1cffb9e9` 를 taemin `48dd2aed` 에 합친 사본(`D:\final_test\held20_lock_1221\repo`, detached worktree, 충돌 없음)에서 확인. taemin 에는 아직 안 합침.
- 팩 해시 `9d2b599b…62ce`·자료(fixture) 해시 `5849000e…ed26` 다시 계산해 ② 값과 같음. draft-final 대비 바뀐 문항 20(모두 held)·유형 10(모두 held)·dev 0. A/S/F 오프라인 명세 해시 재생성 일치, 70유형 in_scope. 관련 시험 129 통과, ruff 0.
- 이미지 `slotagent-it-ops-v05:0.5.0-350-1223-held20.1` = `sha256:9a94911e9dfb18631c918fc6351e96bb760ffcdd5cab568a553ad0744deebe20`(내 PC 빌드). 파일 8개·tools/list 59개·350문항 골든 호출 1,025건이 로컬 소스와 같음(`image_checks.json`).
- **Neon draft 등록(사용자 승인, 잠금 안 함)**: **pack_version_id 9**, draft, dev 30·150 / held 40·200. fingerprint `f2a2fa8a…8e6c`. DB 저장분 골든 740 재생 불일치 0, `database_evidence` matched. blockers 73 = `sa_env_checks` 뿐. 등록은 사본에서 `D:\final_test\held20_lock_1221\register.py`(1218 때 것, ROOT 만 바꿈).
- **후보 해시·스냅숏(DB 없이)**: `D:\final_test\held20_lock_1221\snapshot_check.py` 가 `run_pilot_1205` 함수(`PACK` 을 이 팩으로, `max_steps` 60)로 `merge_snapshot` 실행. A/S/F 명세 해시가 ② `candidate_scope.json` 과 같음. 이미지 digest 는 후보 명세가 아니라 워커 서버 설정에 들어가 등록 해시도 같을 것. 스냅숏은 `source.component_spec_hash`·`tool_search` 만 다름(S 숨김 32, F 31). 70유형 in_scope. 이미지 매니페스트 `version`·`fixture_hash` 가 워커 기대값과 같음.
- **본실험 등록 전에 고칠 것(`run_pilot_1205.py`)**: `PACK` 이 pack 7, `RUNTIME.max_steps` 30(사전 등록 60), `JUDGE_MODELS` 가 gpt-4.1 계열(사전 등록은 rc-1.15), 후보가 A/S/B(본실험 A/S/F).
- **남은 것**: 실제 DB 실험 등록 뒤 저장된 후보 해시 재대조, 4인 사전 등록 확정 뒤 잠금. `eng_gateway._READ_INVENTORY` 에 이 팩 없음(외부 에이전트 로컬 관문용, 필요하면 추가).
- ② 에게 보낼 글(아직 안 보냄): `D:\final_test\to_role2\held20_lock_check_1221.md`.

## 2026-12-20 · Claude(2번) · taemin (러너 검증 예행연습, 어려운 문항 마지막 재실행 214원, 저장소 코드 변경 없음)

- **러너(0원)**: dev `e6c8d8a0` 사본으로 서버와 러너 CLI 를 따로 띄워 1문항 x 2후보를 작업 받기부터 채점(0.6.0)·리포트 PDF 까지 확인. 가짜 모델, 같은 PC, 임시 DB. 다른 PC·SSH 터널·HTTPS·GitHub MCP 는 안 함. 12/21 실행 순서와 스크립트 `D:\final_test\runner_rehearsal_1220\README.md`. ④ 에게 보낼 글(아직 안 보냄) `D:\final_test\to_role4\runner_plan_1221.md`.
- **어려운 dev 문항 4차**: ② `6bad4429` 팩 `v0.5-350-1223-draft-final`, 바뀐 2문항 sol 5/6(보완 집계 29/30, "쉬움" 그대로). 정답을 공개 규칙으로 따로 계산해 같음. Gemini 는 결론에 영향이 없어 안 돌림. ② 에게 보냄(12/20): `D:\final_test\to_role2\hard10_round4_result_1220.md`(난이도 수정 중단, held 는 자료가 여러 도구에 흩어진 문항 위주로 제안). **답 대기.**

## 2026-12-20 · Claude(2번) · taemin (올라간 단계 한도 코드의 문제를 고침, 0원)

- **`9bfb09db`(taemin·dev 에 올라감)의 `out_of_steps(arriving=…)` 는 한도를 다 쓴 뒤에도 관문 조회를 한 번 더 실행할 수 있음**(Codex 3차 `round3\REPORT.md`). 외부 에이전트 실행에만 해당하고 우리 엔진은 상관없음. 고친 것은 이 기록과 같은 커밋에 있음: `eng_gateway.py`, 로컬 명령의 포트 검사, 시험, 설계 문서.
- Codex 4차 `round4\REPORT.md`: 커밋해도 됨. 남은 차이(모델 없이 제출하는 에이전트는 마지막 조회 거절이 채점을 바꿀 수 있음)는 설계 문서에 적음. 결과 요약(`eng_agent_summary.py`, 파일·DB 둘 다)이 단계 한도로 거절된 뒤 답을 낸 시행을 건수로 보여 줌. Codex 가 본 `_wait_cli` 경고(기다리기 전에 시간이 다 된 경우)도 고침. 이 두 가지는 Codex 가 안 봄. 이 수정이 없는 `dd903720` 코드로는 외부 에이전트를 유료로 돌리지 말 것.
- 확인: 관련 시험 파일 19개(실제 격리 컨테이너 포함) 통과, 3차 코드에서는 새 시험이 실패, ruff 0. 새 채점 방법과 합친 사본에서도 관련 시험 828 통과, 실패 0. 전체 시험은 다시 안 돌림.

## 2026-12-20 · Claude(2번) · taemin (새 채점 방법 합침, 전체 시험 통과, 0원)

- ② `f395f796`(남은 시험 3건, 필수 조회 검토)이 `origin/dev`(`ce0b424f`)에 올라옴. 사본 `D:\final_test\rules_first_1220\full` = `532a5a06` + `ce0b424f` + `my_changes.patch` + 21:00 쯤의 외부 에이전트 수정: **5,076 통과, 실패 0**(건너뜀 17. Docker 2개 파일·`test_server_to_grading` 제외). 채점기 0.6.0. 결과 `merged2\`.
- **그 뒤에 바뀐 외부 에이전트 수정(Codex 1·2차 반영)은 이 시험에 안 들어감.** 21:39 판으로 관련 시험 파일 19개를 같은 사본에서 다시 돌려 822 통과, 실패 0(Docker 제외), ruff 0. 따로 커밋할 것.
- ② 의 조회 검사(규칙 전용 282문항, 실행 1,296건)를 다시 돌려 저장된 결과와 완전히 같음. AI 가 한 검토이고 문항마다 참조 경로 기준이라는 한계는 ② 가 적은 그대로.
- **공용 DB 에 안 끝난 채점 3건**(읽기 전용으로 확인): 실험 17·18 의 채점 작업 2건(job 5082·5083, 0.2.0, 12/14)이 대기 중이고 실험 15 는 멈춤. 채점 작업은 시작할 때 버전을 다시 안 보므로, **공용 DB 에 붙여 `--grade` 워커를 켜면 새 방법으로 채점한 결과가 0.2.0 으로 남음.** **→ 12/20 사용자 승인으로 실험 17·18 을 멈추고(`stop_reason=user`) 두 작업을 취소함.** 풀이 기록은 그대로이고 대기 중인 작업은 0건. 이 두 실험의 채점 실행(15·16)과 실험 15 의 채점(13)은 안 끝난 채로 남음.
- **held 주의**: `packs/it_ops/v0.5-350-1223-draft/reference/read_gate_audit.json` 에 held 문항별 기록이 있음. 본실험 전에는 열지 말 것(요약 숫자만 봄).
- 사용자 승인으로 `origin/dev` 합치기, 새 채점 방법·외부 에이전트 수정·문서를 나눠 커밋하고 `taemin` 에 push. 이어서 `dev` 에도 올림(`dd903720`). 최신 코드로 격리 컨테이너 시험(`test_eng_agent_container_docker`) 통과, 나머지 Docker 시험은 안 돌림.

## 2026-12-20 · Claude(2번) · taemin (Codex 검증 반영: 단계 세기·종료 사유·가격 검사·키 가리기, 0원, 커밋 전)

- Codex 보고 `D:\final_test\codex\relay_local_1220\REPORT.md`(커밋 보류 의견). 2차·3차 `round2`·`round3\REPORT.md` 까지 반영.
- **단계 세기**: 모델이 요청한 호출과 관문에 온 호출을 이름마다 큰 쪽으로 세고, 관문 밖 도구는 따로 더함. 다음 모델 호출과 관문 호출이 같은 계산(`GatewayAttempt.out_of_steps`)을 씀. 관문 밖 요청은 순서와 상관없이 쓴 것으로 봄(순서를 추정했더니 한도를 넘겨 실행되는 경우를 Codex 3차가 찾아 뺌).
- **종료 사유**: 워커와 로컬 명령이 `eng_agent_push.end_reason` 하나를 같이 씀. 업체 장애(429·5xx)에 다시 시도하다 한도를 다 쓴 시행은 이제 환경 오류(겹친 호출 중 성공이 있으면 단계 한도). **전에 돌린 외부 에이전트 기록과 종료 사유 기준이 다르니 성공률을 합치지 말 것.** 로컬 명령도 업체 장애를 환경 오류로, 모델 호출 60번에 걸린 것을 `agent_max_steps` 로 적음.
- **가격·모델 목록 검사**: 잘못 적은 가격(개수, 음수, NaN, 글자)이 엉뚱한 단가로 계산되지 않고 시작 전에 멈춤.
- **실제 키 가리기**: 등록한 모든 모델의 키(16자 이상)를 시행 기록 전체에서 가림(전에는 오류 본문에서 그 모델의 키만).
- **안 고친 것**: 한 응답에 제출과 다른 호출이 섞인 경우. 우리 엔진은 실패로 끝내고 외부 에이전트는 온 순서대로 처리함. 저장된 외부 실행 146건에서 0건이라 설계 문서에 차이로 적고 둠. 빈 인자 표기의 해시 차이도 엄격 비교 그대로(② 12/20 기준).

## 2026-12-20 · Claude(2번) · taemin (로컬 명령에 모델 여러 개·단계 한도, H 쓰기 문항 1번 262원, 커밋 전, Codex 검증 대기)

- **로컬 명령 `scripts/eng_agent_connect.py`**: `--more-models <JSON>`(역할마다 다른 모델·업체·키·가격), `--max-steps`(모델 호출 + 도구 호출, 워커와 같은 기준). 한도가 다른 시행은 한 결과 파일에 못 섞고, 결과에 `max_steps` 를 남김. 한도를 안 주면 전과 같음(모델 호출 60). 아래 기록의 "로컬 명령은 `max_steps` 를 안 받아" 는 끝난 일.
- `eng_agent_push.py` `hide_env` 가 이름 여러 개를 받음(하나·None 도 그대로 됨). 중계가 Gemini 의 `function_declarations` 표기도 도구 이름으로 기록함(전에는 `?`).
- **H 쓰기 복합 문항**: `VULNERABILITY_RUNTIME_TRIAGE-001` 계획형을 한도 60 으로 1번, 규칙 통과(판정기 전). 실제로는 29단계라 **한도를 늘린 효과로 쓰지 말 것**. 기록 `D:\final_test\h_vuln60_1220\README.md`.
- 확인: 중계·관문·외부 에이전트 관련 시험 파일과 실제 격리 컨테이너 시험(`test_eng_agent_container_docker`) 통과, ruff 0. 전체 시험은 안 돌림(채점 방법을 합친 뒤 같이). 로컬 명령을 실제 모델 여러 개로 돌려 보지는 않음.
- **안 하기로 한 것**: 비용 상한을 동시 실행 중에도 정확히 지키는 예약 장부. 넘는 양이 동시에 나간 호출 값 정도라 예산을 그만큼 낮게 잡으면 되고, 만들려면 DB 를 바꿔야 함. E4 위치 다시 재기는 12/19 에 끝난 일이라 안 함.
- 검증 요청: `D:\final_test\codex\relay_local_1220\REQUEST.md`(커밋 안 된 단계 기준 수정까지 같이).

## 2026-12-20 · Claude(2번) · taemin (중계가 입력 안에 든 도구도 "보인 도구"로 기록함, 0원, 커밋 전)

- **고친 것**: `engine/eng_model_relay.py`. 요청의 `tools` 뿐 아니라 입력 항목(`input`·`messages`·`contents`) 안의 도구 목록도 `offered_tools`·`offered_hashes`·`outside_definitions` 에 넣음. 업체 도구를 거절하는 검사와 같은 자리를 봄. 요청은 전과 같이 고치지 않고 전달. 계약·DB 변경 없음.
- **달라지는 판정**: 확인한 넘기기·메모 도구가 입력 안에서 다른 설명·인자로 보이면 이제 인정하지 않음(전에는 못 봄). 반대로 입력 안에만 있던 도구도 정의가 맞으면 인정함. 전에 돌린 기록의 "보인 도구"는 다시 만들 수 없음(원문을 저장하지 않음).
- 확인: 새 시험 2건(`test_eng_outside_hold.py`, 예전 동작에서는 실패하는 것 확인), 중계·관문·외부 에이전트를 쓰는 시험 파일 19개 통과, ruff 0. 전체·Docker 시험과 실제 모델 실행은 안 함.
- 서로 넘기기의 OpenAI 400(`Missing namespace for function_call`)은 이것과 별개라 그대로임.
- ④ 에게 보낸 글(12/20 답 받음): `D:\final_test\to_role4\runner_other_pc_1220.md`. 러너 CLI 가 서버 주소로 `http://127.0.0.1` 만 받아 다른 PC 에서 못 붙음. **④ 동의**: `https` 허용(`http` 제한은 유지)·오류 메시지·대기 시간 검토는 ④ 가 함. 12/21 러너 PC 도 ④ 가 맡아 GitHub 원격 MCP 로 작업 받기부터 채점·리포트까지 확인. `test_space` 는 이번 검증에서 뺌.

## 2026-12-20 · Claude(2번) · taemin (외부 에이전트의 단계 세는 기준을 우리 엔진과 맞춤, 결정 기록, 0원, 커밋 전)

- **바꾼 것**: 워커가 실행하는 외부 에이전트도 `max_steps` = 모델 호출 + 도구 호출(계약 `runtime.max_steps` 설명 그대로). 한 응답에서 여러 도구를 부르면 남은 단계만큼만 실행하고 나머지는 `agent_max_steps` 로 거절. `eng_gateway.py`(`out_of_steps`)·`eng_external.py`, 설계 문서 한 줄. 계약·DB 변경 없음.
- **세는 방법**: 넘기기·메모처럼 관문을 안 거치는 도구도 모델이 요청한 만큼 셈. 그래서 역할이 많은 에이전트는 전보다 한도에 빨리 걸림. 전에 돌린 외부 에이전트 기록과 단계 기준이 다르니 합치지 말 것.
- **남은 차이**: 동시에 나간 모델 호출은 답이 오기 전이라 도구 수를 몰라 조금 넘을 수 있음. 로컬 명령 `eng_agent_connect.py` 는 `max_steps` 를 안 받아 전과 같음(모델 호출 60).
- 확인: 같은 순서를 두 방식으로 돌려 멈추는 곳이 같은지 보는 시험을 더함. 동시 실행 한도 시험 하나는 새 기준으로 기대값을 바꿈. 게이트웨이·중계·외부 에이전트·워커를 쓰는 시험 파일 통과, ruff 0. **전체 시험과 Docker 시험은 안 돌림**(채점 방법을 합친 뒤 같이).
- `docs/decisions_pending.md` 맨 위에 12/20 결정 두 건을 적음. ③④ 공지는 채팅으로 드림, 보냈는지는 확인 안 됨.

## 2026-12-20 · Claude(2번) · taemin (어려운 dev 문항 3차 실행·판정 끝, 3,522원, 저장소 코드 변경 없음)

- `status` 설명을 고친 4문항 x 3번, 단계 한도 60: **sol 12/12, gemini 12/12**(글 판정 12건 모두 통과). 2차의 나머지 6문항과 합치면 **sol 27/30, gemini 30/30**, 기준표로 "쉬움"(22 이상).
- 합친 집계는 2차(한도 30)와 3차(한도 60)를 섞은 것임을 밝힐 것. 그 6문항은 모두 30단계 안에 끝났음. dev 문항당 3번이라 모델 순위 근거 아님.
- 비용: 풀이 2,132원, 판정 1,390원. gemini 판정이 나눠 둔 상한에 한 번 멈춰 이어 돌렸고, 그때 버려진 표(많아야 358원)는 기록에 없음. 승인 상한 6,700원 안.
- **다음**: ② 에게 결과 보내기(12/20 보냄, 답 대기: `D:\final_test\to_role2\hard10_round3_result_1220.md`). ② 와 난이도 수정은 최대 한 번으로 합의했으니, 마지막으로 한 번 더 고칠지 이대로 높은 성공률을 적고 갈지 정하기. 기록 `D:\final_test\hard10_1223_r3\README.md`.

## 2026-12-20 · Claude(2번) · taemin (② 시험 6건 수정 회신 받음, 0원)

- ② 는 6건짜리 `rules_first_done_1220.md` 를 이미 받았고 6건 모두 고침. 앞 3건은 `c7bd1630` 에 있고 **나머지 3건(`test_rescore_role2_trace` 2·`test_pack_claims` 1 + `scripts/review_pack_claims.py`)은 ② 로컬에만 있음, push 대기.** 그래서 `rules_first_tests2_1220.md` 는 보낼 필요 없음.
- 고친 방식은 우리가 부탁한 그대로(글로만 확인, 파일은 push 뒤 확인). push 되면: 합치기 → `my_changes.patch` → `GRADER_VERSION` 0.6.0 확인 → 전체 시험 → 커밋·push(사용자 승인).
- 어려운 문항 3차(`hard10_1223_r3`): 단계 한도는 60 으로 결정됨(아래 본실험 결정과 같음). 비용 승인만 남음(상한 6,700원).

## 2026-12-20 · Claude(2번) · taemin (새 채점 방법 합친 사본으로 전체 시험, 0원, 저장소에는 아직 안 합침)

- ② 가 시험 3건을 고쳐 올림(`c7bd1630`, 팩 설명 수정 포함). 사본 `D:\final_test\rules_first_1220\full` = `4ca1f498` + `c7bd1630` + `my_changes.patch`: **5,036 통과, 실패 3**(Docker·`test_server_to_grading` 제외). 남은 3건은 ② 의 옛 기대값(`test_rescore_role2_trace` 2·`test_pack_claims` 1). 그 뒤 `532a5a06` 까지 합침(충돌 없음).
- ② 가 받은 `rules_first_done_1220.md` 는 3건짜리였고 18:50 에 6건으로 고쳐진 것은 안 보낸 판. **보낼 글은 새 파일** `D:\final_test\to_role2\rules_first_tests2_1220.md`(아직 안 보냄).
- 다음: ② 수정 → 합치기 → 패치 → 커밋·push(사용자 승인). ② 요청 dev 4문항 재실행(모델 2개 x 3회 + 글 판정)은 비용 승인 전.

## 2026-12-20 · Claude(2번) · taemin (멀티 구조를 실제 모델로 연결 확인, 352원, 저장소 코드 변경 없음)

- Docker Agent, 조정자 `gpt-6.2-sol` + 조사관 2명 `gpt-5.4-mini`, 조회 3문항 x 3구조 x 1회(규칙 채점만). **분배 2/3, 동시 실행 2/3 통과**, 역할 확인·모델별 비용 모두 남음. 문항당 1회라 순위 근거 아님.
- **서로 넘기기는 3회 모두 OpenAI 400**(`Missing namespace for function_call`)으로 제출 전에 멈춤. Docker Agent 가 응답의 `namespace` 를 안 돌려주는 문제로 보임(추정). Chat Completions 로 바꾸면 `gpt-6.2-sol` 이 도구를 거절해 이 조합은 지금 안 됨.
- **중계의 빈틈(12/20 고침, 맨 위 기록)**: `eng_model_relay.py` 의 `offered_tools`·도구 정의 대조가 요청의 `tools` 만 봐서, 입력 안에 넣은 도구는 "보인 도구"에 안 잡힘. 부른 도구는 잡힘.
- 기록 `D:\final_test\multi_live_1220\README.md`.

## 2026-12-20 · Claude(2번) · taemin (② status 설명 수정 팩 대조, 3차 준비, 0원)

- ② `c7bd1630`: dev 4문항(`INCIDENT_RECOVERY_EVIDENCE-X001·X003`, `CONFIRMED_RELEASE_SHARE-X001·X002`)의 `status` 설명만 고침. 해시 `1072d574…` 맞음, 정답·채점 조건·held 변경 0. ② 가 제안 세 가지에 동의(21 로 안 정함, 4문항만 다시 돌려 합침, 난이도 수정은 최대 한 번).
- ② `08fc6057`: `pack_classify.py` 에 합의한 채점 방법 반영(규칙으로 다 확인되면 판정기 생략, 관문 없으면 미정, 규칙 실패는 계속 판정). 요청한 대로임. **① 남은 일**: `eng_agent_judge.py`·`eng_agent_summary.py` 맞추기. `taemin` 에는 아직 안 합침.
- 3차 폴더 `D:\final_test\hard10_1223_r3`(README). 무료 점검 통과, **유료 24번은 비용 승인과 단계 한도(30 유지 또는 60) 결정 대기.**

## 2026-12-20 · Claude(2번) · taemin (구조가 다른 멀티 에이전트도 같은 방식으로 평가, 0원)

- **사용자 지시**: 안쪽 구조와 상관없이 평가되게. 우리 엔진에 구조를 더하지 않고 외부 에이전트(`whole_agent` `run_by=cli`) 쪽을 넓힘. 계약·DB 변경 없음(계약은 이미 모델 10개까지 받음).
- **모델 여러 개**: 중계(`eng_model_relay.py` `Route`)가 요청의 모델 이름으로 업체 주소·키·가격을 고름. 워커는 모델마다 가격표를 찾고(하나라도 없으면 실행 안 함) 비용 장부에 그 모델의 가격표 번호를 남김. 같은 이름의 모델 둘은 거절. `agents.json` 의 `upstream` 은 업체마다 적을 수 있음.
- **동시 실행**: 시작할 때 아직 안 끝난 호출 번호를 `relay.overlaps` 로 남김. 종료 사유도 마지막 호출과 겹친 호출까지 봄(전에는 한쪽 업체가 503 이어도 다른 쪽이 성공하면 에이전트 잘못으로 저장될 수 있었음).
- 확인: 새 시험 `test_eng_multi_structures.py`(순차·분배·동시·토론·서로 넘기기를 워커·임시 DB 로). 실제 Docker Agent 를 격리 컨테이너에서 모델 3개로 분배·`handoff`·`background_agents` 실행, 모두 채점됨. **가짜 모델이라 연결 확인이지 성적이 아님.** 바꾼 코드를 쓰는 시험 파일 79개 통과(`test_server_to_grading` 은 뺌), 실제 컨테이너 시험 통과, ruff 0. 전체 시험은 안 돌림. 기록 `D:\final_test\multi_structures_1220\README.md`.
- **한계**: 호출 한도(`max_steps`)는 모든 역할이 같이 써서 역할이 많으면 먼저 걸림. 외부 에이전트는 모델 호출만 세고 우리 엔진은 도구 호출까지 세어 **같은 숫자라도 기준이 다름**(비교 전에 정할 것). 제출할 때 아직 돌던 호출이 있으면 비용이 빈칸이 됨. 로컬 명령 `eng_agent_connect.py` 는 아직 모델 하나만.
- **성공·실패는 전과 같이 시행 하나로 정하고 역할별 가중치는 안 넣음**(추천, 사용자에게 설명함).
- ② 에게 물을 것: `background_agents` 의 보기·기다리기·멈추기 도구(`view_`·`wait_`·`list_`·`stop_`)도 넘기기 도구로 인정할지. 컨테이너에 못 넣는 외부 서비스형은 팀 결정 전이라 안 만듦.

## 2026-12-20 · Claude(2번) · taemin (② 채점 변경 `08fc6057` 확인, 0원, 저장소에는 아직 안 합침)

- `origin/minha` 의 `08fc6057`(`pack_classify.py`)은 ①② 합의대로임. 충돌 없이 합쳐짐(사본 `D:\final_test\minha_grading_1220\repo`). 1222·1223-draft 모두 dev 130/20, held 152/48, 관문 없는 문항 0.
- 저장된 판정에 새 방법을 적용: 1222 dev 12건 12→12, 어려운 문항 1차 sol 29건 20→29, gemini 25건 20→25. **예전 결과와 섞지 말 것.**
- 합친 사본에서 예전 방법을 기대하는 시험 9개 실패(지금 taemin 은 통과): ② `test_pack_classify` 2·`test_rescore_role2_trace` 2·`test_rule_failure_counting` 1·`test_pack_claims` 1, ① `test_eng_agent_judge` 3. `test_server_to_grading` 은 안 돌림.
- **① 할 일**: `advance.GRADER_VERSION`(0.5.0) 올리기(안 올리면 DB 에서 예전·새 결과를 구분 못 함), `eng_agent_judge.identity()` 에 채점 방법 표시, `eng_agent_summary` 에 규칙·판정 문항 성공률 나란히, 시험 3개. → **아래 항목의 `my_changes.patch` 에 이미 만들어져 있음.** 새로 만들지 말고 ② 를 합친 뒤 적용할 것. ② 가 고칠 시험은 아래의 3건이 아니라 위의 6건.

## 2026-12-20 · Claude(2번) · taemin (새 채점 방법을 판정·요약 스크립트에 반영, 0원, 아직 합치지 않음)

- ② `551f53a`(origin/minha)의 `pack_classify.py` 에 맞춤. 작업은 복제본 `D:\final_test\rules_first_1220\repo`, 넣을 것은 `my_changes.patch`(파일 6개: `eng_agent_judge.py`·`eng_agent_summary.py`·`engine/advance.py`·시험 3개). **origin/minha 를 합친 뒤에만 적용할 것**(채점기 버전이 먼저 오르면 예전 방법이 새 방법으로 표시됨).
- 판정은 규칙을 통과한 `requires_truth_judge` 풀이만. 요약은 전체·규칙 묶음·판정 묶음을 나란히, 예전 판정 파일은 표시하고 섞으면 거절. DB 는 `GRADER_VERSION` 0.6.0 으로 구분. 0.5.0 으로 만들어져 아직 안 끝난 채점이 있으면 예전 방법으로 표시되니 합치기 전에 끝낼 것.
- 관련 시험: ② 의 옛 기대값 3건 실패(② 변경만으로도 실패, 답장에 적음), Docker 1건은 연습 서버가 안 떠서 실패(다시 안 돌림). 전체 시험은 합친 뒤.
- 답장(12/20 보냄, 시험 6건 수정 대기): `D:\final_test\to_role2\rules_first_done_1220.md`. 순서: ② 시험 수정 → 합치기 → 패치 적용 → 전체 시험.

## 2026-12-20 · Claude(2번) · taemin (예전 기록으로 도구 구성 차이 모음, 0원, 코드 변경 없음)

- 공용 DB 읽기 전용, held 150문항 x 2회: 똑같은 구성끼리 +0.3%p, 도구 검색 S-A 는 gpt-5.4-mini -15.3%p·haiku -12.3%p(구간이 0 을 안 넘음), gemini·deepseek 는 구별 안 됨. 예전 팩·채점이라 성공률 자체는 쓰지 말 것. `D:\final_test\tool_diff_1220\README.md`.
- **사용자 결정(12/20): 본실험 후보 = 도구 전부 A · 검색 S · 고친 검색 F**(`always_loaded` = `get_business_context` 하나). 새 사전 등록 초안 `docs/experiments/prereg_main_draft_1220.md`(초안. 커밋됐어도 사전 등록은 아님). 빈칸: 팩, 채점기 버전, `max_steps`, 반복 수, 예산, 난이도. 12/11 등록 문서는 안 고침.
- **단계 수**(`D:\final_test\tool_diff_1220\steps.py`, 저장 기록, 0원): sol dev 에서 한도 30 에 걸린 풀이 A 0/140·S 7/80·F 0/40, 최대 A 21·F 28. 어려운 문항 2차 sol A 는 최대 23, gemini 3/30 걸림. **사용자 결정(12/20): 세 후보 모두 60.** 코드는 아직 30 이고(`scripts/run_pilot_1205.py` `RUNTIME`), 본실험 팩이 오면 `PACK`·`PACK_HASH` 와 함께 바꿀 것. 새 팩 dev 확인도 60 으로 돌릴 것.
- ③ 에게 반복 수·최소 판별 차이 계산 부탁(12/20 보냄, 답 대기): `D:\final_test\to_role3\main_sample_size_1220.md`. `sample_size` 로 넣어 본 값: 엇갈림 10%면 3회여도 비열등 최소 간격 5.5%p 라 F-A 는 보류가 나올 수 있음.

## 2026-12-20 · Claude(2번) · taemin (엔진 마무리: 전체 시험 통과, H 쓰기 문항 2개 403원, 저장소 코드 변경 없음)

- **전체 시험**: 커밋 `c663cb46` 사본에서 3조각(23~41분 걸림, 동시 실행). 4,915 통과, 실패 0, 오류 32. 오류는 모두 `test_eng_process_audit` 가 `git show` 를 부르는데 사본이 git 저장소가 아니어서였고, 저장소에서 다시 돌려 67/67 통과. 도중에 Docker 연결이 안 돼 건너뛴 컨테이너 시험 3개도 다시 돌려 통과. ruff 0. `test_server_to_grading`·`test_eng_docker`·`test_eng_practice_docker`·화면 시험은 안 돌림.
- 다른 창의 커밋 안 된 수정(나란히 보기 API, 오케스트레이터 `select_plan`·`choose`)은 시험 중에도 바뀌어 **이 시험에 안 들어감**. 끝나면 그 파일들의 관련 시험을 돌린 뒤 커밋할 것.
- **H 쓰기 복합 문항**(`D:\final_test\h_write2_1220\`, 1222 dev, `gpt-6.2-sol`, 계획형 1번씩, 판정기 전): `MAINTENANCE_ALERT_SCOPE-001` 규칙 통과 164원(기본형 114원). `VULNERABILITY_RUNTIME_TRIAGE-001` 은 두 쓰기를 마친 뒤 답을 내기 전에 `agent_max_steps`(30단계를 역할들이 같이 씀, 재계획 뒤 조회로 소진), 239원(기본형 규칙 통과 136원). 1번씩이라 우열 근거 아님.

## 2026-12-20 · Claude(2번) · taemin (더 어렵게 고친 dev 10문항 실행, 5,250원, 저장소 코드 변경 없음)

- 규칙 채점만: sol 21/30, gemini 26/30. sol 실패 9건 중 6건은 `INCIDENT_RECOVERY_EVIDENCE` 의 `status` 설명이 모호해서(`needs_review`/`completed`), 실제 실수는 `ERROR_COUNTS_BEFORE_AFTER` 3건. **21 로 "진행"을 정하지 말 것**, `status` 6건이 모두 바뀌면 규칙 기준 27 이지만 그중 6건은 `CONFIRMED_RELEASE_SHARE` 글 판정 전이라 확정은 21. "쉬움"은 가능성이 높을 뿐 미확정. 모호하다는 것도 ① 의 해석(Gemini 는 6번 중 5번 `completed`).
- **미정(사용자)**: `max_steps` 30 은 모델 호출과 도구 호출을 합쳐 셈. gemini `CONFIRMED_RELEASE_SHARE-X001` 3건이 첫 채널에만 보내고 걸림(한도가 더 컸으면 성공했을지는 모름), sol 도 23까지 씀. 대상이 여럿인 문항이나 도구를 더 부르는 후보(도구 검색 등)가 본실험에서 손해를 볼 수 있음. 늘릴지 정할 것.
- 보낼 글(아직 안 보냄): `D:\final_test\to_role2\hard10_round2_result_1220.md` + `hard10_round2_records_1220.zip`. 실행 폴더 `D:\final_test\hard10_1223_r2`.

## 2026-12-20 · Claude(2번) · taemin (본실험 채점 방법 ①② 합의, 코드 변경 전, 0원)

- **합의(②, 12/20)**: 규칙으로 다 확인되는 문항은 규칙만으로 정하고, `requires_truth_judge` 인 문항만 rc-1.15 가 판정. `v0.5-350-1223-draft` 2차 팩에서 held 152 / 48, dev 130 / 20(직접 세어 같음, 팩 확정 때 다시 셈). 문항은 코드로만 나누고 결과를 본 뒤 옮기지 않음. 152·48 성공률을 나란히 적고, 판정기만 떨어뜨린 풀이는 사람이 확인하되 점수는 안 고침. 이름 연결 조건은 안 넣음(한계로 적음). 예전 방법의 결과와 섞지 않음.
- ② 에게 더 부탁할 것(답장 초안): 관문 조건이 하나도 없으면 성공 처리 금지(고객 문항 대비), 규칙에서 떨어진 풀이는 `first_fail_type` 때문에 계속 판정.
- **할 일**: ② 가 `pack_classify.py` 를 고쳐 올리면 ① 은 `eng_agent_judge.py`·`eng_agent_summary.py`(다른 창의 커밋 전 수정이 있음)를 맞춤. `docs/decisions_pending.md` 기록과 ③④ 공지, 사전 등록 초안 수정도 남음.
- 답장 초안(아직 안 보냄): `D:\final_test\to_role2\grading_rule_agree_1220.md`.

## 2026-12-20 · Claude(2번) · taemin (더 어렵게 고친 dev 10문항 받음·대조, 0원, 저장소 코드 변경 없음)

- ② `aafbf513`(origin/minha): 같은 폴더 이름 `v0.5-350-1223-draft` 에 내용만 2차로 바뀜(팩 해시 `58a95c26…`). 대조 모두 맞음. 실행 폴더 `D:\final_test\hard10_1223_r2`(README), 1차 결과와 섞지 말 것.
- 2차는 규칙 채점만 하기로(② 제안, 판정 비용 0). **남은 것: 비용 승인 뒤 두 모델 30번씩.** `status` 기대값이 모호한 문항 3개는 status 만 틀린 풀이를 따로 셈.

## 2026-12-20 · Claude(2번) · taemin (도구 검색이 진 원인과 고친 구성 확인, 약 3,340원, 저장소 코드 변경 없음)

- 12/19 60문항 기록(1218 dev, `gpt-6.2-sol`)을 1222 채점 조건으로 다시 채점하면 A 56·S 40(1218 조건은 43·27), A 만 통과 16·S 만 0. 16문항 중 15문항에서 S 가 숨겨진 `get_business_context` 를 안 부름.
- 이 도구 하나만 `always_loaded` 로 올린 F 를 앞 60문항에 없던 dev 20문항에서 1회씩: 1222 조건 A 18·S 13·**F 18**(1218 조건 8·4·10). 비용 753·1,007·768원. F 가 A 보다 나은 점은 안 보임.
- 한계: 문항당 1회, 규칙 채점만, 유형은 60문항과 겹침, held 아님, 풀이는 1218 요청문. 진 16문항만 다시 푼 F 14/16 은 성적으로 쓰지 말 것.
- **한 번 더(약 2,580원)**: 앞 80문항에서 많이 쓰인 숨은 도구 3개도 올린 G 를 1222 dev 다음 20문항에서 비교. 통과 A 18·F 19·G 18, 비용 818·853·792원, 검색 16→6번. 비용 차이는 우연일 수 있음(A 대비 -3%, 범위 -18~+12%). 여기서 멈추기를 제안.
- 파일 `D:\final_test\search_fix_1220\`(README). 최종발표 후보 정리 `D:\final_test\final_talk_1220\최종발표에 담을 것.html`. P·S′ 파일과 sha 는 안 건드림.

## 2026-12-20 · Claude(2번) · taemin (외부 에이전트 1문항 연결 시험 통과, 661원, 저장소 코드 변경 없음)

- 커밋 `c663cb46` 사본 + 임시 DB(공용 DB 안 씀). 등록 API → 실험 API → 시작 → 실제 워커 명령(`eng_serve --agents --grade --stats --drain`) → 리포트 API·PDF 까지 한 번에 됨. 작업 5건 모두 첫 시도에 끝남.
- 1222 dev `DEV_ISSUE_NOTIFY-001`, `gpt-6.2-sol`, 우리 엔진(106원)과 HolmesGPT(441원) 1회씩, 둘 다 통과(판정기 114원). `confirmed_by` 저장, 메모 4회가 리포트에 나옴.
- **성적으로 쓰지 말 것**: 1문항 1회이고, 메모 횟수를 보려고 HolmesGPT 설정에 "먼저 TodoWrite 로 할 일을 적은 뒤"라는 문장을 넣음.
- 안 본 것: 로그인 모드, 공개한 남의 에이전트, 화면, 여러 워커, 공용 DB. 팩 잠금은 임시 DB 에서 직접 상태를 바꿈.
- 파일: `D:\final_test\connect_e2e_1220\`(`run.py` 무료, `run.py --paid` 유료).

## 2026-12-20 · Claude(2번) · taemin (② Sonnet 비교 결과 받음, 채점 방법 제안 초안, 0원, 코드 변경 없음)

- ② 비교(168표, 앞 10건까지 3,944원): `grounded` 만 Sonnet 5.5 + rc-1.16 지침은 만든 풀이 27/28 로 **기준 미통과(1건 차이)**, 나머지 두 기준은 통과. 정한 대로 안 씀, 판정기는 rc-1.15. 잘림·형식 오류 0. 결과 파일 `sonnet55__1220.json`(Downloads)을 다시 세어 ② 글과 모두 같음.
- ② 글은 dev 10문항 결과를 보기 전 것. 저장된 rc-1.15 판정 106건 중 떨어뜨린 15건이 모두 맞는 답(어려운 10문항 14/54, 그 전 1/52).
- **제안(합의 전, 코드에 넣지 말 것)**: 조건이 모두 규칙으로 통과한 풀이는 성공, 규칙으로 못 보는 조건이 남은 풀이만 rc-1.15 가 판정. 정해지면 채점 코드·`decisions_pending.md`·③④ 공지 필요, 본실험 전에 고정.
- 답장 초안(아직 안 보냄): `D:\final_test\to_role2\judge_final_reply_1220.md`.

## 2026-12-20 · Claude(2번) · taemin (어려운 dev 10문항 실행, 6,398원, 저장소 코드 변경 없음)

- ② `f8840a21`(origin/minha, 아직 taemin 에 안 합침): `v0.5-350-1223-draft`. **시험용 초안, 본실험용으로 잠그지 말 것.** 문항 코드 10개는 `D:\final_test\hard10_1223\codes.json`.
- 대조: 팩 해시가 ② 글과 같음, dev 150 / held 200, 바뀐 문항은 10개와 `CLOUD_COST_ATTRIBUTION` 5개(요청 글만)뿐, held 는 바뀐 것 0. ② 새 시험 10개 통과. 자료 해시와 Docker 는 확인 안 함.
- `hard10_1223/repo` 를 코드 `f67be84d` + 새 팩으로 다시 만들고 무료 점검 통과. **실행 끝(12/20, 상한 12,000원 승인, 6,398원)**: 규칙 실패 sol 1/30(`INCIDENT_TIMELINE-X004`), gemini 0/30. rc-1.15 까지 세면 둘 다 20/30 이지만, **떨어진 14건은 조회 기록과 대조하니 모두 맞는 답**(시간대 비교·비슷한 서비스 이름 오독, 이유는 맞다고 쓰고 no). 되돌리면 sol 29/30 이라 "쉬움", dev 문항을 더 고치자고 제안. gemini 5건은 판정 상한에 걸려 미판정.
- **판정기 위험**: 문항이 어려울수록 rc-1.15 가 맞는 답을 떨어뜨림. 이 중 3건을 ② 의 Sonnet 비교(168표)에 참고용으로 더하자고 제안, 56건 기준은 그대로. 보낼 글 `D:\final_test\to_role2\hard10_result_1220.md` + `hard10_records_1220.zip`(12/20 전달함, 답 기다림). 168표 실행 동의 글 `sonnet168_go_reply_1220.md`.
- `CLOUD_COST_ATTRIBUTION` 5문항 재실행은 10문항 성공률과 따로(아직 계획만).

## 2026-12-20 · Claude(2번) · taemin (④ 요청 3가지 받음, dev 합침 `f67be84d`, 0원, push 안 함)

- ④ `ea0c43d1`: 후보 등록 때 `confirmed_by` 저장(로그인한 등록자), `check_whole_agent`·`comparable_version` 사전 검증, 리포트 전제에 "메모 도구 사용 n회". 코드를 읽어 요청과 맞는 것 확인. 위 기록들의 "④ 등록이 `confirmed_by` 를 저장하지 않음"은 끝난 일.
- 메모 횟수는 채점 완료 시행만 후보별로 더하고 도구 이름은 안 나눔.
- 관련 시험 파일 45개 실패 0, ruff 0건(다른 창의 커밋 안 된 수정이 섞인 작업 폴더에서 돌림). 전체·Docker 시험은 안 함. 공용 DB 로 실제 등록은 안 해 봄.

## 2026-12-20 · Claude(2번) · taemin (② 판정기·어려운 문항 회신, Gemini 3.8 Flash 확인·비용 버그, 약 330원)

- ② 동의: 마지막 비교 B(`grounded` 만 `claude-sonnet-5-5`, 한도 5,000원, 10건 먼저), 어려운 문항 목표 40~60%, 진행 기준 표, 채택은 held 전체. B 미통과면 rc-1.15 + 한계 기록. 실행은 ②.
- `status=completed` 근거 없음만으로 no 가 된 것: 실제 풀이 0건, 만든 풀이 1건(3표).
- 일정: dev 10문항 12/22 까지, held 50문항 수정·검수는 다음 단계를 정한 뒤 3일. `CLOUD_COST_ATTRIBUTION` 은 어려운 5유형에서 빠지고 안내 두 줄만 들어감.
- ② 요청: dev 10문항을 같이 돌릴 모델은 Claude 가 아닌 것으로. **`gemini-3.8-flash` 로 사용자 확정(12/20, Sonnet 5.5 대신)**, `D:\final_test\hard10_1223` 의 코드·README 도 바꿈. 1222 dev 쓰기 문항 1개 풀이·판정 통과(유료 확인 합계 약 330원: 풀이 3번·판정 1번).
- **비용 버그 고침(커밋함, push 안 함)**: Gemini 는 생각 토큰을 `total_tokens` 에만 넣는데 `common/llm.py` 는 `completion_tokens` 만 세어 비용이 적게 잡혔음. 중계(`eng_model_relay.py`)는 이미 맞음. 이제 google 은 합계 - 입력을 출력으로 셈. 예전 Gemini 실험의 저장된 비용은 안 고침(생각 토큰이 빠져 있을 수 있음). 관련 시험·ruff 통과, 전체 시험은 안 함.
- 답장(12/20 전달함): `D:\final_test\to_role2\last_judge_and_dev10_reply_1220.md`.

## 2026-12-20 · Claude(2번) · taemin (H3·H4 계획을 고친 실제 기록 912원, 그 뒤 재계획 기준 고침, Codex 4차 통과)

- `D:\final_test\h3_replan_1220\README.md`. `gpt-6.2-sol`, 1222 dev, 계획형 1회씩(기본형은 `dev60_1222_1220` 저장 기록). 계획을 고친 기록 4/4. `CLOUD_COST_ATTRIBUTION-003` 은 두 번째 조회에서 빠진 Slack 확인이 채워져 통과(기본형은 그 조건 하나로 실패), 001·002 는 고쳐도 실패. 쓰기 2번인 `DEV_ISSUE_NOTIFY-001` 은 두 구조가 다른 조회 경로로 모두 규칙 통과(판정기 전).
- 한계: 클라우드 비용 3개는 기본형이 떨어진 문항으로 골랐고 모두 1회라 **구조 우열 근거 아님**. 003 은 최종 답은 같고 확인 여부만 다름. 쓰는 문항 2개(`MAINTENANCE_ALERT_SCOPE-001`·`VULNERABILITY_RUNTIME_TRIAGE-001`)는 상한에 걸려 기록 없음.
- **클라우드 비용 3문항은 ② 가 1223 에서 안내 두 줄을 넣기로 한 유형**(Slack 을 보라는 말이 1222 에 없음). 통과·실패를 에이전트 능력으로 읽지 말 것. 1223 이 오면 기본형·계획형을 같이 다시 돌림.
- **재계획 기준 고침**(`scripts/eng_agent_flows/plan_replan.py`): 답이나 할 일이 달라질 새 조회가 남았을 때만 재계획. 요청에 없는 사실 확인은 하지 않음. 한 곳에서 못 찾았어도 안 본 다른 자료가 있으면 남은 조회. 확인하지 못한 것은 제출 역할에도 넘김. 대조 역할에 조회 도구 목록도 줌(`see_tools`, `eng_agent_runner.tool_menu`): 목록이 없으면 있지도 않은 자료를 찾으라고 함(9/9 → 0/6). 시험 통과(`test_eng_agent_runner.py`). 저장된 4건의 판단만 다시 물음(245원): 필요 없던 재계획 1/1 → 1/2(목록 주기 전 0/3), 계정 범위처럼 없는 사실을 찾는 것은 남음. **전체 풀이가 나아졌는지는 안 봄**, 같은 4건에 더 맞추지 말고 1223 의 안 본 문항에서 볼 것. 고치기 전 기록과 섞어 비교하지 말 것.
- **Codex 검증 반영**(`D:\final_test\codex\plan_replan_1220\REPORT.md`): (1) `done` 이면서 남은 조회가 빈 목록일 때만 끝냄, 말이 안 맞거나 깨진 판단은 한 번 더 조회. (2) `_db_overturned` 는 끝까지 실행한 범위 안 풀이이고 관문 조건이 하나 이상 모두 통과일 때만. (3) 도구 목록은 한 줄 JSON. 시험 추가. 고친 뒤 판단만 2번씩 다시 물음(133원, `recheck3`): 필요 없던 재계획 0/2, Slack 조회 4/6, 계정 범위를 찾는 것은 그대로. 같은 4건이라 성적 아님, 전체 풀이는 안 봄. **재검증 반영**(`round2\REPORT.md`): 바뀐 SQL 은 임시 DB 에서 다른 팩 재채점까지 통과. 조회 역할에 남은 "볼 때만 다시"가 재시도 허용과 부딪혀 두 역할이 같은 문장(`AGAIN`)을 쓰게 함. 깨진 대조 응답은 저장된 32건 중 0건이라 따로 처리 안 만듦. **3차 검증 반영**: 재조회 기준을 한 묶음으로 새로 씀. 실제 실행에서 버그 하나 더 찾음 — 다음 역할에 넘기는 도구 기록이 같은 호출을 합치며 횟수를 안 남겨 재시도 한도를 넘김(`tool_records` 에 `times` 추가). 고친 뒤 재시도 문항 2개 x 2번: 조회 횟수 4/4 정확, 3/4 통과(실패 1번은 `x301` 표기 안내 문제, ② 상의 목록에 적음). 약 600원. **4차 검증 통과**(`round4\REPORT.md`, 막는 문제 없음). 앞선 계획형 저장 기록에는 이 버그로 달라진 것 없음. 그때 남긴 한계(실패→성공→실패의 순서를 잃음)도 고침: 묶지 않고 호출마다 한 줄, `attempt` = 같은 도구·인자로 몇 번째인지. 이 형식으로 재시도 문항 2개 x 2번 규칙 4/4 통과, `query_issue_ids` 모두 2회(373원, `retry_live3.jsonl`). 필요 없어 보이는 재계획이 2번 있었음. **5차 검증 통과**(`round5\REPORT.md`). 오류 표시(`error`)는 일부러 안 넘김: 조회한 역할도 응답 글만 받음. **다음 비교**: 어려운 dev 10문항은 기본형이 규칙 29/30 이라 계획형이 나은지 볼 수 없음.
- **안 만들기로 함**: 같은 조회를 코드로 지우고 다시 조회를 최대 3번으로 막는 안. `RETRY_TRANSIENT_READ-X001` 처럼 같은 조회를 다시 해야 통과하는 문항이 있고 3번의 근거가 없음.
- 조회만 하는 역할(`tools: "read"`)과 쓰기 가능한 계획형은 사본에만 있음. 저장소에 넣지 않음.
- 로드맵 3단계 성공·실패 나란히 보기 API 초안은 다른 세션에 넘길 프롬프트를 사용자에게 줌(`D:\final_test\pair_api_1220\`).

## 2026-12-20 · Claude(2번) · taemin (어려운 dev 10문항 실행 준비, 0원, 저장소 코드 변경 없음)

- `D:\final_test\hard10_1223\`(README 에 순서): 실행(`run.py`)·판정(`judge.py`)·기준 적용(`report.py`). 코드와 팩은 `repo/` 사본만 써서 작업 폴더의 시험과 겹치지 않음. 1222 팩과 가짜 모델로 상한·이어 돌기·held 거절·판정·기준 경계 확인(`selftest.py`).
- 기다리는 것: ② 의 새 팩 `v0.5-350-1223` 과 문항 코드 10개. 유료 실행은 그때 비용 승인 뒤.
- **사용자 결정(12/20)**: `gpt-6.2-sol` 과 Sonnet 5.5 모두 문항마다 3회, 30번씩(합계 많아야 약 15,700원, ② 에게 보낸 글과 같음). 본실험 에이전트 모델은 외부 에이전트까지 `gpt-6.2-sol` 로 통일. 큰 모델 탐색은 본실험 뒤 남은 돈으로. 판정기 비교 뒤 본실험 판정 비용을 다시 계산해 **60달러를 넘으면 Sonnet 판정기는 안 씀**(풀이 800건 가정이면 21~54달러).

## 2026-12-20 · Claude(2번) · taemin (외부 에이전트 요약이 DB 실험도 읽음, 0원, 커밋 `73451398`, 판정기 탈락 목록은 그다음 커밋)

- `scripts/eng_agent_summary.py --experiment 번호 [--grading-run 번호] [--json]`: 워커로 돌린 `whole_agent` 실험을 읽기 전용으로 요약. 파일 입력 사용법과 계산은 그대로(공통 계산 `_compare`).
- 거절: 전체를 다 채점한 실행(initial·regrade)이 없음, 안 끝난 풀이가 있음, `whole_agent` 실험이 아님. held 문항 코드는 내지 않음.
- 외부(`run_by=cli`) 풀이는 `container_used`·`relay_used`·`leak_check_clean` 이 모두 true 인 것만 성공률에 넣고, 우리 엔진은 세 칸이 비어 있어도 넣음. 시간은 `wall_sec`.
- 시험 `tests/test_eng_agent_summary_db.py` 24건, 기존 요약·판정기 시험 23건, ruff 통과. 전체 시험은 안 함(제품 코드 안 바뀜). 공용 DB 에는 `whole_agent` 실험이 아직 없어 실제 결과로는 못 봄(도구 실험 16 은 거절되는 것 확인).
- "규칙은 통과했는데 판정기가 떨어뜨린 풀이"를 DB 요약에도 냄(풀이 번호만). 관문 조건이 **모두 통과로 저장된** 풀이만 셈 — 규칙 판정 불가는 `sa_condition_results` 에 줄이 없어서 실패 줄만 찾으면 통과로 잘못 셈. 과정 정책이 판정 불가인 것은 저장되지 않아 구분 못 함(정책을 관문으로 쓸 때만 해당).
- ③ 에게 보낼 글(아직 안 보냄): `D:\final_test\to_role3\hard_tasks_report_1220.md`(채택은 held 전체로, 어려운 문항은 참고로만).

## 2026-12-20 · Claude(2번) · taemin (rc-1.17 비교 결과 확인, 쓰지 않음, 다음은 B, 0원, 코드 변경 없음)

- ② 글에는 유료 비교 전이라고 되어 있으나 받은 `rc117__1220.json` 에 213표(2,360원)가 있음. 다시 세어 파일 집계와 같음. **기준 미통과**: 만든 풀이 28건 중 20건만 기대대로(rc-1.15 는 17건). 실제 28건은 모두 yes, `95240d01` 은 rc-1.15 로 다시 물어도 no·no·no, rc-1.17 은 yes.
- 원인: ② 코드(origin/minha `fceff8db`)로 표를 다시 만들면 28건 모두 맞음. `gpt-4.1` 이 2번(좁히지 않은 조회에 이름 하나) 7건을 전부 3번으로 읽음. 나머지 1건은 이름 확인을 건너뛰고 yes.
- rc-1.15 한계: 이름을 확인할 수 없어 떨어져야 할 12건 중 11건을 통과시킴. 나머지 1건은 `status=completed` 근거가 없다는 다른 이유로 no(맞는 답에도 나올 수 있어 ② 에게 건수 확인 요청).
- **다음**: 파인튜닝 모델 전 **마지막 비교**로 B(사용자 12/20): `grounded` 만 `claude-sonnet-5-5`, rc-1.16 지침, 같은 56건 168표, 예상 2,000~5,000원(한도 5,000원 제안). 10건 1표씩으로 비용·잘림만 먼저 봄. ② 동의 전. B 도 안 되면 rc-1.15 + 한계 기록, 이후 개선은 파인튜닝 모델에서. 운영 판정기는 그대로 rc-1.15, 본실험은 이 결정 뒤.
- 답장(12/20 전달함, 답 기다림): `D:\final_test\to_role2\judge_and_harder_tasks_reply_1220.md`. 아래 어려운 문항 답 초안(`harder_tasks_reply_1220.md`)까지 합친 것이라 **이 파일 하나만 보냄**. 고칠 것이 있으면 이 파일을 고침.

## 2026-12-20 · Claude(2번) · taemin (어려운 문항 ② 회신에 대한 답 초안, 0원, 코드 변경 없음)

- ② 회신: 문항을 더하지 않고 350문항 안에서 고침, 새 버전 `v0.5-350-1223`. **1222 는 본실험 팩으로 잠그지 말 것**(1222 폴더는 그대로 남김). 먼저 dev 5유형 x 2문항, 그다음 dev 15문항과 held 10유형 50문항쯤.
- 답(12/20 위 합친 파일로 전달함) `D:\final_test\to_role2\harder_tasks_reply_1220.md`: 어려운 문항 목표를 60~80% 대신 40~60% 로 제안(70% 면 held 전체가 87% 라 거의 안 내려감), dev 10문항 x 3회 진행 기준, held 내용은 ① 에게 안 보임, 채택 판정은 held 전체로.
- `CLOUD_COST_ATTRIBUTION` 5문항에 안내 두 줄이 들어감. 정답과 부딪히지 않음(004 는 "증설 취소"). 새 버전에서 5문항 모두 다시 돌릴 것. 저장된 실패 3건은 고치지 않음.
- 남은 것: 본실험 날짜(사용자), 두 번째 모델과 비용 승인, 어려운 문항을 참고로만 보이는 것을 ③ 에게 확인.
- HolmesGPT 공부 문서 `D:\final_test\explain_1220\HolmesGPT 구조 공부.html`. 만들다 찾은 것: HolmesGPT 는 같은 도구·같은 인자의 두 번째 호출을 스스로 거절함(`holmes/core/safeguards.py`, 앞 호출이 실패여도 같음. 실제 기록에도 있음: gpt-5.4-mini `CLOUD_COST_ATTRIBUTION-001` 3번, gpt-6.2-sol `APPROVAL_DATA_CHANGE-001` 1번. 아래 재시도 문항으로는 안 돌림). 실패한 쓰기를 다시 해야 하는 `DEV_ISSUE_NOTIFY-005` 와 같은 조회를 두 번 해야 하는 `RETRY_TRANSIENT_READ-X001·X004·X005`(held 의 `RETRY_EXHAUSTED_READ` 유형도 해당할 수 있음)는 모델이 맞게 해도 떨어질 수 있음. 끄는 값은 `TOOL_CALL_SAFEGUARDS_ENABLED=false`, 끌지는 미정.
- Docker Agent 공부 문서 `D:\final_test\explain_1220\Docker Agent 구조 공부.html`. Docker Agent 는 같은 호출을 다시 실행하고, 똑같은 요청이 연속 5번이면 종료함(기본값). **비교에 쓴 이미지 `docker/docker-agent:latest` 는 개발판 `main`(커밋 d346ea17)이라 본실험 전에 이미지 번호(`sha256:0d975c96…`)로 고정하거나 정식 버전으로 바꿀 것.**

## 2026-12-20 · Claude(2번) · taemin (rc-1.16 비교 결과 확인, 쓰지 않기로 제안, 0원, 코드 변경 없음)

- ② 비교(168표, 1,677원, 결과 파일 다시 세어 같음): 만든 풀이 14건 중 rc-1.16 7건·rc-1.15 8건만 기대대로. 떨어져야 하는 이름 연결 6건은 두 버전 모두 전부 yes. 실제 28건은 rc-1.16 모두 yes, 잘못 떨어졌던 `95240d01` 도 yes(단 rc-1.15 는 저장된 표와 비교한 것, 다시 안 돌림). **기준 미통과.**
- 회신(12/20 전달함, 답 기다림) `D:\final_test\to_role2\judge_rc117_reply_1220.md`: rc-1.16 안 씀 동의, 이름 확인을 코드 표로 주는 rc-1.17 을 **한 번만** 더, 같은 기준, 3,000원 안. 따로 비교할 B안(`grounded` 만 상위 모델, rc-1.16 지침 그대로, 후보 모델 `gpt-6.2-sol` 은 제외)도 제안, 할지와 모델은 ② 가 정함. A(rc-1.17) 통과면 A, B 만 통과면 B, 둘 다 못 넘으면 rc-1.15 + 한계 기록으로 확정.
- 지금 운영 판정기는 그대로 rc-1.15. `judge.settings`·`eng_agent_judge.py` 바꾸지 말 것. 본실험은 이 결정 뒤.

## 2026-12-20 · Claude(2번) · taemin (확인한 메모 도구는 실패에서 뺌, 넘기기 도구도 정의까지 대조, 0원)

- ② 12/20 회신 기준. `eng_agent_connect.py --memo-tools <JSON>` {agent_version, image_id, confirmed_by, basis, tools}. 격리 + 중계 + `leak_check.clean` 일 때만 `outside_tool_used` 에서 빼고 결과 `memo_tools` 에 횟수를 남김. 내용은 `model_calls` 에만 있고 trace·판정기에는 안 감.
- 중계 기록에 `offered_hashes`(이름·설명·인자 해시)를 더함. **넘기기 도구도 이제 정의가 다르면 실패**(워커 포함). 등록하는 설명·인자는 모델에 실제로 보인 것이어야 하고, 결과의 `outside_definitions` 에서 볼 수 있음.
- HolmesGPT `TodoWrite` 는 코드를 읽어 조건에 맞음을 확인. 확인 기록 `D:\final_test\holmes_container_1219\mini\memo_record_holmes.json`(**12/20 사용자가 `_invoke` 를 직접 봄**, ② 요청 끝. 부모 클래스와 상위 호출 코드는 AI 가 읽음. 이 이미지와 `bash`·결과 변환을 끈 설정에서만 유효, 바꾸면 다시 확인).
- `DEAD_LETTER_SAFE_REDRIVE-001`: 저장된 실패는 그대로, 다시 채점한 통과는 `mini\regraded_memo_1220.json` 에 따로(참고용).
- **워커·계약**(사용자 지시): `whole_agent.memo_tools` {name, description, parameters, basis}, DB `0022`(확인한 사람 필수). cli·sealed·relay 에서만. 횟수는 관문 span `gateway.memo_calls`.
- 워커 기록의 llm span 에는 메모 내용이 있고 판정기 `plan_steps`·`result_class` 는 기록 전체를 받음 → `eng_pipeline.without_reasoning` 이 채점용 기록에서 메모 호출을 뺌(원본은 DB 에 그대로).
- 시험: 전체(Docker 제외)에서 전부터 있던 실패 2건(`test_dev8_review3`·`test_dev8_recheck`)만 남음. ruff 0건, 화면 타입 검사 통과.
- **남은 것**: 계약 변경 ③④ 확인. 공용 DB 에 `0022` 적용함(12/20, 사용자 승인, 행 수 그대로). ④: 후보 등록이 `confirmed_by` 를 저장하지 않아 메모·넘기기 도구가 있는 후보는 등록이 거절됨, 글 `D:\final_test\to_role4\confirmed_by_request_1220.md`(12/20 전달함, 답 기다림. 글에 기한은 없음: 본실험 전에 끝나야 HolmesGPT 등록 가능).
- 보낼 글 `D:\final_test\to_role2\memo_tool_applied_1220.md`(전달함, 12/20 ② 확인: 더 고칠 것 없음, push 하면 코드도 볼 예정).

## 2026-12-20 · Claude(2번) · taemin (판정기 오류 사례 ② 회신, rc-1.16 예정, 0원, 코드 변경 없음)

- `DEPLOY_RECOVERY-X001`(Docker Agent 15건 중 1건, trial `95240d01ef404e4cbf6d56400bee57dc`): **판정기 오류로 확인(②), rc-1.16 비교 대상.** 저장된 판정은 안 고치고 실패로 둠(13/15 그대로).
- ② 가 `pack_judge.py` 에 rc-1.16 을 만듦(rc-1.15 는 그대로). **본실험은 rc-1.16 비교가 끝나고 판정기 버전을 정한 뒤에 시작.** 정해지면 `judge.settings` 새 시드와 `scripts/eng_agent_judge.py` 44행의 버전도 맞출 것. 유료 비교는 건수·예상 비용을 먼저 정함.
- ② 문구의 빈틈 두 가지를 찾아 고친 문구를 제안: (1) 짐작한 이름으로 좁혀 조회해 대상이 하나만 나온 경우, (2) 확인 도구 응답이 되돌려 준 에이전트 글을 잇는 기록으로 보는 경우.
- 같은 구조 dev 유형의 rc-1.15 판정 18건 중 grounded 실패는 이 1건. 모두 업무 정보를 조회한 풀이라 조회 안 한 풀이의 실패율은 모름.
- 보낸 것(12/20 전달함, 답 기다림): `D:\final_test\to_role2\judge_rc116_reply_1220.md`, `judge_rc115_docker_agent15_1220.zip`(실행 15건·판정 14건, 키 검색 0건).

## 2026-12-20 · Claude(2번) · taemin ("에이전트 전체" 자리를 등록 때 만듦, 0원, 커밋 안 함)
- `checks.build_slots`·`baseline_component`·`check_baseline`: `spec_upload`·C2·`runtime.answer_tool=true` 인 에이전트에만 마지막 자리로 생김(service·access null, 기준 = `whole_agent` `run_by=engine`). 이미 등록된 에이전트에는 안 만듦.
- 계약: `register_agent_response` 의 slots service·access 에 null 허용, 화면 타입 재생성, `live-setup.tsx` 자리 이름 표시. DB 변경 없음.
- 고친 파일: `common/checks.py`, `contracts/schemas/api.schema.json`, `contracts/CHANGELOG.md`, `frontend/src/types/contracts.ts`, `live-setup.tsx`, `tests/test_eng_registration.py`. 관련 시험·ruff·tsc 통과, 전체 시험과 브라우저 확인은 안 함.
- 남은 것(④): 후보 등록에서 `check_whole_agent` 호출과 `confirmed_by` 저장. 지금은 역할·넘기기 도구가 틀린 후보도 등록은 되고, 실험을 만들 때 거절됨.

## 2026-12-20 · Claude(2번) · taemin (외부 에이전트 거절 이유 알려 주기, 두 에이전트 같은 조건 비교, 약 2,910원, 커밋 안 함)

- **거절 이유**: 우리 루프는 `runtime.clarify_invalid_calls` 로 틀린 호출에 허용값을 알려 주는데 외부 에이전트 관문에는 없었음. 관문도 팩 선언(`interface.clarify_invalid_calls`)을 따라 같은 글을 돌려줌(`loop.invalid_call_feedback` 공용, 고객 문항 파일은 늘 켬). 틀린 이름을 대신 고쳐 받지는 않음. 엔진 동작은 그대로.
- 원인: HolmesGPT 는 도구 정의의 안쪽 enum(쓸 수 있는 도구 이름)을 모델에 안 넘김. 11/29 에 `functions.` 접두사를 막으려고 넣은 enum 이 빠져 실수가 되살아남.
- **같은 조건 비교**(gpt-6.2-sol, 1222 dev 같은 10문항 x 1회, strict 켬, 격리+중계, 이미지 깨끗): 규칙 채점 Docker Agent 9/10, HolmesGPT 9/10, 떨어진 문항도 같음(`CLOUD_COST_ATTRIBUTION-001`). 판정기는 18건 중 17건까지, 모두 통과(비용 상한 3,000원 때문에 HolmesGPT `DEAD_LETTER_SAFE_REDRIVE-001` 하나 남음).
- 비용 758원 / 1,452원(HolmesGPT 가 입력 토큰을 약 2배 씀), 준비 시간 뺀 풀이 합 83초 / 100초. 10문항 1회라 순위 근거 아님.
- 이 10문항에서는 거절이 0건이라 **고친 응답이 실제로 도움이 되는지는 아직 못 봄**(gpt-5.4-mini 로 실패했던 4문항 재실행 필요).
- 워커 실행(`eng_external._TrialPack`)도 스냅숏 runtime 의 `clarify_invalid_calls` 를 따름(X3 세션이 넣음).
- **약한 모델 비교**(gpt-5.4-mini, 같은 조건, 같은 12문항 x 1회, 규칙 채점만, 848원): Docker Agent 통과 5·판정 대기 2·실패 5, HolmesGPT 통과 7·대기 2·실패 3. 갈린 문항은 2개로 모두 HolmesGPT 만 통과(우연일 수 있음, 순위 근거 아님). 비용 297 / 552원. 상한 때문에 15문항 중 12문항.
- HolmesGPT 실패 3 중 1건은 조건 10개를 다 맞히고 자기 할 일 목록(`TodoWrite`)을 써서 `outside_tool_used`. 안 고침, ② 에게 물을 글 `D:\final_test\to_role2\internal_memo_tool_question_1220.md`(12/20 전달함, 답 기다림).
- 이번 설정(strict·Responses)에서는 mini 도 `functions.` 실수가 없어 거절 이유의 효과는 여전히 못 봄.
- 시험: 관련 시험 통과. `test_eng_external.py::test_engine_trial_uses_our_loop_and_records_time[whole_agent]` 은 돌릴 때마다 통과·실패가 갈림(X3 세션 시험, 이 변경과 무관). **→ 12/20 원인 확인, 이미 고쳐져 있음**: Windows 의 `time.monotonic()` 이 약 16ms 단위라 10~20ms 짜리 가짜 풀이의 `wall_sec` 가 가끔 0.0(25번 중 3번). 예전 시험은 0 을 실패로 봤고 커밋된 시험(`a532af81`)은 `wall_sec>=0` 이라 통과. 제품 코드 문제 아님, 실제 풀이(수 초)에는 영향이 거의 없음. 전체 시험 안 함. 기록 `D:\final_test\holmes_container_1219\sol`.

## 2026-12-19 밤 · Claude(2번) · taemin (에이전트 전체 비교를 워커가 실행, 약 53원, 커밋 안 함)

- `whole_agent` 후보가 워커에서 실행·저장됨. `run_by=engine` = 우리 루프(다른 버전의 모델·지시문·역할), `run_by=cli` = 격리 컨테이너 + 모델 중계 + 관문(`engine/eng_external.py`). 워커 옵션 `--agents agents.json`.
- 옮김: `scripts/eng_agent_container.py`·`eng_image_check.py` → `backend/src/slotagent/engine/`, 실행 함수는 `engine/eng_agent_push.py`. `scripts/eng_agent_connect.py` 사용법은 그대로.
- 실제 확인: Docker Agent + Sonnet 5.5, 임시 DB, 가짜 조회 결과로 4번 실행. 마지막 실행에서 조회 → 제출 → 저장까지 됨. 
- 1222(잠그기 전) dev 5문항 × 우리 엔진(gpt-6.2-sol)·Docker Agent(Sonnet 5.5) × 1회를 임시 DB 에서 채점까지(12/20, 약 1,002원, `D:\final_test\whole_agent_run_1219\grade_1222.py`): 10/10 통과, 승인받은 쓰기 1문항 포함. 1회씩이고 모델·지시문이 달라 순위 근거 아님. 공용 DB 로는 안 돌림.
- **확인받을 것** (①이 먼저 정해 적용)
  1. DB 에는 `setup_hash` 만 있어 실행 명령·설정 파일은 워커 PC 의 파일로 받고 해시를 대조. 다르면 실행 안 함.
  2. 계약 설명은 engine 도 "관문을 거쳐" 실행이라고 적혀 있는데, 코드는 기존 루프로 바로 실행. 계약은 안 고침.
  3. 관문 밖 도구를 부른 풀이는 답이 맞아도 `agent_error / agent_invalid_tool_call` 로 저장. 첫 실패 종류의 새 값은 ② 대기.
  4. 제출 기록은 마지막 span(`plan`, `gateway`)에 남기고 `submitted_seq` 가 이것을 먼저 봄.
- 지금 거절하는 것: sealed·relay 가 아닌 후보(DB 채점에 미관측 보류가 없음), 모델이 둘 이상, 러너 연결 에이전트, `answer_tool` 을 안 켠 에이전트. strict_tools 는 꺼짐.
- 외부 풀이는 재생 불가(재채점만). 모델 호출 상한은 우리 엔진과 같은 `runtime.max_steps`, 넘으면 `agent_max_steps`.
- 사용량을 모르는 호출이 있으면 `cost_source=none`, 비용 칸은 비움. 이때 예산 확인에는 넉넉한 어림값을 더함(입력 2바이트 = 1토큰, 출력은 요청 상한 또는 8,000토큰). 어림값은 gateway span 의 `gateway.unmeasured_krw` 에만 남김.
- 공용 DB 에 0020·0021 적용함(12/20, 사용자 승인). 행 수 그대로, 칸·제약·색인·트리거가 저장소 0001~0021 과 같음.
- 맞는 실행 설정이 없는 워커는 외부 풀이를 잡지 않고 남겨 두고 한 번 알림(`queue.lease(setups=)`).
- 강제로 꺼진 실행이 남긴 컨테이너·망은 다음 실행이 지움. 관문 포트가 닫힌 것만 지우므로 돌고 있는 다른 실행은 안 건드림(실제 Docker 확인).
- 남이 공개한 두 역할 에이전트로 1222 dev 1문항 실제 실행·채점 통과(83원). 그 지시문은 span 에 안 남음(`config_snapshot` 에는 있음).
- **통계는 아직 `container_used`·`relay_used`·`leak_check_clean`·`wall_sec` 를 안 봄(③).** 고치기 전에는 이 후보로 순위·판정을 내지 않음. 글: `D:\final_test\to_role3\whole_agent_stats_1220.md`(아직 안 보냄).
- 남은 일: 등록 화면·저장(④), 시간 비교 기준(③).

## 2026-12-19 밤 · Claude(2번) · taemin (② 1222 사람 확인 20문항 회신 받음, 잠금 문구 확정, 0원, 등록·잠금 안 함)

- ② 회신: 20문항(1222 에서 바뀐 8 + held 무작위 12) 모두 정답과 같음, 공개 규칙에 없는 채점 없음, 고칠 문항 없음. **1222 를 그대로 잠그기로 ①② 합의.** 새 버전 없음.
- 해시는 `origin/minha` 의 값과 같음: 팩 `sha256:ec93317111f3885f75f37d5cc4c9bc55f33790c442bf41004086de27f9159232`, 자료 `sha256:07b91a8ce5e031532edc59afacfb2f87393d8d48581a81f578616f1684103ace`.
- **잠금 기록에 그대로 넣을 문구**: "1221의 350문항과 1222에서 바뀐 8문항을 AI(ChatGPT, 모델 이름 확인 안 됨)가 정적 검수, 2026-12-19. 나머지 342문항은 1221과 같음. 사람은 20문항을 확인(② 박민하, 2026-12-19, 문항 제작 참여자). 전체 사람 검수와 독립적인 사람 검수는 하지 않음."
- 같이 적을 것: (1) `checked_by` 는 검사 결과를 확인한 사람이고 문항을 검수한 사람이 아님. (2) `pack.json` 의 "1221 독립 검수(350문항) 반영"은 AI 검수를 뜻함. (3) 20문항 확인으로 나머지 문항이 모두 맞다고 말할 수 없음.
- 주의: pack 8 때 쓴 `D:\final_test\pack1218_1218\record_and_lock.py` 는 검수자를 "고태민(팩 작성자 아님)"으로 적음. 1222 에는 이 검수 문구를 쓰지 말 것.
- 순서(로드맵이 끝난 뒤): 채점기 최종 버전 확정해 ② 에게 알림(0.5.0 에서 바뀌면 ①② 모두 검사 다시) → 1222 이미지 대조 → DB 등록·잠금 → ② 에게 DB 팩 번호·해시 알림.
- 기다리는 것: ChatGPT 모델 이름(② 첨부 파일에 채운 문구가 있다고 함, 아직 못 봄. 확인되면 문구에 넣음).
- **12/20 추가**: ② 가 1222 를 dev 에 올림(`27e64ffc`, `3526fdd5` 포함). 1222 폴더는 앞서 검사한 `2157f3ec` 와 같고 `packs/README.md` 에 20문항 확인이 들어감. `calls` 기준(쓰기·확인은 모자라도 실패) 동의.
- **본실험·순위용 외부 에이전트 실행 전에 dev 를 taemin 에 받을 것.** 이미지 검사(`eng_image_check.known`)가 로컬 `packs/` 의 팩 해시를 찾는데 taemin 에는 1222 폴더가 없음. 12/20 확인 때는 빨리 감기로 받을 수 있고 커밋 안 된 파일과 겹치지 않았음.
- 순위는 `leak_check.clean` 이 true 인 시행만(② 요청): `scripts/eng_agent_summary.py` 는 이미 그렇게 함(기록 없음도 뺌). ③ 에게는 `D:\final_test\to_role3\ranking_condition_1219.md` 에 같은 기준이 있음.

## 2026-12-19 밤 · Claude(2번) · taemin (외부 에이전트 결과 요약·판정기 붙이기, 약 1,720원, 커밋 안 함)

- 새 명령 `scripts/eng_agent_summary.py 결과.jsonl ... [--leak-check 검사.json] [--json]`. 모델 호출·DB 없음, 순위·통계 판정 없음(③ 몫).
- 성공률에는 격리 컨테이너 + 모델 중계 + `leak_check.clean=true` 시행만 넣음. 나머지는 이유별 건수. 보류·판정기 대기가 있으면 범위(모두 실패 ~ 모두 통과)로 적고, 환경 오류는 성공률에서 빼고 건수만 적음. 고객 주소 서버는 성공률 없이 건수만.
- 팩·자료 서버·strict 설정이 다르거나 같은 후보·문항·반복이 겹치면 거절. 푼 문항이 다른 후보끼리는 경고.
- `eng_image_check.py` 결과에 같이 검사한 설정 파일 이름(`agent_files`) 추가.
- 시범 15건(Docker Agent, Sonnet 5.5, dev, 1218 팩): 통과 11, 실패 1, 판정기 대기 3 = 73%~93%. 이미지 검사는 같은 이미지 id 로 나중에 한 것을 붙임.
- **판정기 붙이기** `scripts/eng_agent_judge.py 결과.jsonl --pack-version ... --out 판정.jsonl`: ② 판정기(rc-1.15, 시드 0002·0011 과 같은 설정)를 저장된 기록에 돌림. DB·에이전트 재실행 없음, 비용 상한, 이어 하기. 규칙을 통과한 시행도 넣음(공식 채점과 같음). 요약에는 `--judged` 로 붙임. 일부만 판정했거나 기록이 다르면 거절.
- 위 15건 판정(652원): 대기 3건 모두 통과, 규칙 통과 1건(`DEPLOY_RECOVERY-X001`)이 떨어져 **13/15 = 87%**. 그 1건은 기록을 보면 답이 맞고 판정기가 서비스·저장소를 잇는 조회(span 6)를 놓침. 고치지 않고 실패로 둠, 요약이 뒤집힌 시행을 따로 보임. ② 에게 보낼 글 `D:\final_test\to_role2\judge_grounded_miss_1219.md`(전달함, 12/20 회신 받음).
- **이미지 검사 속도**: HolmesGPT 이미지(1.26GB) 324초 → 1분 남짓. 전 방식은 2.5GB 쯤부터 10분 상한에 걸려 깨끗해도 성공률에서 빠졌음. 무작위 3,000건에서 전 방식이 찾은 것을 놓친 것 0.
- **두 번째 에이전트**: HolmesGPT 0.49.0(`holmesgpt-local:0.49.0`, 내 PC 빌드)이 격리 컨테이너+중계에서 조회·채점까지 됨(1문항, gpt-5.4-mini, 47원). 제출 안내가 없어 글로만 답함 → 안내 문장을 넣음. 1222 dev 15문항 x 1회(652원) + 판정 8건(294원) = **8/15 = 53%**(규칙 실패 4, 미제출 3), 밖의 도구 호출 0, 환경 오류 0. 모델이 달라 Docker Agent(Sonnet, 1218)와 비교하지 말 것. 기록 `D:\final_test\holmes_container_1219`.
- 찾은 것: HolmesGPT 는 확인 요청의 `tool_name` 을 `functions.create_issue` 처럼 적어 6번 중 5번 거절됨(쓰기 5문항 중 4문항 실패). 같은 모델이 우리 루프에서는 20번 중 0번, Docker Agent 도 0번. 거절 응답이 `agent_invalid_tool_call` 뿐이라 무엇이 틀렸는지 안 알려 줌. 고침(아래 12/20 기록).
- 실수: 시험의 가짜 모델이 판정기까지 안 넘어가 실제 OpenAI 를 두 번 부름(약 76원). 고침.
- 남은 일: 두 에이전트를 같은 모델·같은 팩으로 비교, 워커로 돌린 DB 결과를 요약이 읽는 것.

## 2026-12-19 밤 · Claude(2번) · taemin (H4 복합 문항 실제 기록, 약 512원, 코드 변경 없음)
- `D:\final_test\h4_complex_1219\README.md`. gpt-6.2-sol, 1222(잠그기 전) dev 복합 조회 6문항 × base·plan_replan × 1회, 조회 전용, 규칙 채점만: 둘 다 6/6 통과. 3문항은 두 구조의 조회 순서가 달랐음. 필요한 자료를 안 본 저장 기록은 그 `link` 조건에서 실패.
- 한계: 1회씩이라 순위 근거 아님. 쓰는 복합 문항은 안 돌림. 계획을 고친 사례 0/6 이라 H3 의 재계획은 아직 못 봄.

## 2026-12-19 밤 · Claude(2번) · taemin (다른 에이전트 버전을 비교 후보로, 공개 동의 DB `0021`, 0원)
- `whole_agent.agent_version_id`: 모델·지시문·역할만 그 버전 것, 도구·서버·한도는 자리 것. 본인 것이거나 주인이 공개에 동의한 버전만(사용자 결정).
- `0021` `sa_agent_version_shares`: 버전마다 동의, 취소는 시각만 적음, 다시 공개하면 새 행. 조회는 `checks.comparable_version`. 공용 DB 미적용.
- 남은 것(④): 공개 켜고 끄기(주인만)·동의 안내문, 후보 등록 때와 실험 만들 때 `comparable_version` 호출, 남의 에이전트(`own=false`) 지시문을 화면·리포트·API 에서 가리기. ① 워커 연결 때 풀이 기록에 지시문이 드러나는지도 확인.
- 관련 시험·ruff 통과, 전체 시험은 다시 돌리지 않음.

## 2026-12-19 밤 · Claude(2번) · taemin (② 회신 반영: calls 보류 기준, 이미지 정답 검색, 0원, 커밋·push 함)
- ② 12/19 회신: `uses` 보류 동의, 주소 서버 `calls`·`order`·`end_state` 보류 동의, 넘기기 도구 방식 동의, 순위는 컨테이너+중계 시행만.
- **`calls`**(`eng_gateway._hold`, 비격리·미관측 시행만): 최대 초과 = 실패, 최소 미달·페이지 끊김 = 보류. 쓰기·확인을 세는 `calls` 는 관문에만 있으니 모자라도 실패(① 이 더함, ② 에게 알림). 1222 에서 21문항(dev 9·held 12).
- **이미지 정답 검색** `scripts/eng_image_check.py`(새 파일): 저장소 이름·`pack.json`·`QUESTIONS.md`·문항 코드·팩 해시를 이미지 파일·이미지 설정·넣는 설정 파일에서 찾음, 압축은 세 겹까지. `eng_agent_connect.py --container-image` 가 실행할 때마다 돌려 `isolation.leak_check` 에 남기고(약 30초), 검사한 이미지와 다르면 멈춤. `clean=false` 는 경고만 하고 실행은 함(순위에서 빼는 것은 집계 쪽). Docker Agent 이미지 깨끗함, 문항 코드를 넣은 이미지는 찾음. 한계: 암호화·바꿔 적은 자료.
- 시험: 전체 4,661 통과·2 실패(전부터 있던 `test_dev8_review3`·`test_dev8_recheck` 해시, Docker 시험 제외, `5fda1347` 기준, Codex 반영 전 코드). Codex 반영 뒤 관련 시험 277개 통과.
- **Codex 보고 반영**(`D:\final_test\codex\strict_calls_image_1219\REPORT.md`, 고쳐서): 이미지 검사 = zip 맨 위 파일 이름·링크 이름·소문자·UTF-16 도 찾음, 전체 시간(10분)·크기(32GB)·파일 수 상한과 zip 목록 상한(넘으면 clean 아님), 결과 경로에 든 문항 코드는 가림. strict = `additionalProperties` 를 명시로 연 도구는 `extra_arguments` 칸으로 다른 이름의 인자를 받음(정한 칸은 못 덮음).
- 안 고침: 주소 서버에서 `calls` 가 **맞은** 경우는 그대로 통과(② 와 정한 보류는 떨어진 조건에만, `link` 도 같음. 검증 요청서 문구가 부정확했음). `additionalProperties` 를 안 적은 객체는 닫힌 것으로 보여 줌(대부분의 MCP 서버가 안 적음). `$ref` 옆에 다른 조건을 같이 적은 도구는 표시가 원본과 다를 수 있으나 검사는 원래 스키마로 함.
- 보낼 글 `D:\final_test\to_role2\calls_image_check_reply_1219.md`(미전달). 남은 답: 1222 전환과 AI 검수만으로 잠그기(`회신_채점기050_재검사_1222전환_1219.md`, 이 PC 에서 못 찾음). 사용자 결정 몫.

## 2026-12-19 밤 · Claude(2번) · taemin (외부 에이전트 등록 계약 `whole_agent`, 0원)
- 팀 글(12/19 통보)대로 계약 2개·화면 타입·DB `0020`·`checks.check_whole_agent`·자리 검사(`check_component`) 반영. 새 시험 `test_eng_whole_agent.py`. 공용 DB 미적용.
- 실행은 안 열림: `snapshot.RUNNABLE_KINDS` 에 안 넣어 `merge_snapshot` 이 거절함.
- 남은 것: 워커 연결(①), 등록 화면·저장과 `check_whole_agent` 호출·모델 없는 후보의 비용 예상(④), `wall_sec` 비교 규칙(③), `first_fail_type` 새 값(②). 순위 대상은 `container_used`·`relay_used`·`leak_check_clean` 이 모두 true 인 풀이. `strict_tools` 는 실험 하나에 값 하나로 두자는 제안만 있고 미정.
- 시험: 전체(Docker 제외)에서 실패 7건. `ToolCall` 5건은 다른 세션이 `llm.py` 를 고치던 중 생긴 것으로 보이며, `3526fdd5` 위에서는 통과(전체를 다시 돌리지는 않음). 나머지 2건(`test_dev8_review3`·`test_dev8_recheck` 파일 해시)은 전부터 있던 것.

## 2026-12-19 밤 · Claude(2번) · taemin (DeepSeek thinking 글 돌려보내기, 유료 약 2,010원)
- 사용자 결정: DeepSeek 는 thinking 을 켠 채로 두고, 이전 thinking 글(`reasoning_content`)을 다음 요청에 돌려보냄(공식 문서 요구, 전에는 버림). `common/llm.py` `_deepseek_messages`·`ToolCall.reasoning_content`, `replay.py`, 채점 trace 에서는 뺌(`eng_pipeline.without_reasoning`), CHANGELOG.
- 근거 `D:\final_test\deepseek_1219\README.md`: deepseek-flash, 1218 dev 15문항 x 2회. 안 떨어진 풀이 그대로 17·thinking 끔 11·돌려보냄 19(/30). 17 대 19 는 좋아졌다는 근거가 안 됨. 글로만 끝난 풀이 0, 실패 대부분은 30단계 초과라 후보 성능으로 봄(단계를 따로 늘리지 않음).
- **이 변경 전 DeepSeek 결과와 바로 비교하면 안 됨.** 다른 회사 요청은 그대로.
- 확인: 관련 시험 1,994 통과·4 건너뜀·실패 0(Docker 시험, `test_eng_pilot.py`, 다른 세션이 쓰는 strict·whole_agent 시험은 뺌). 실제 1문항 완료, 두 번째 요청부터 thinking 글이 모두 실림, 재생 어긋남 0. deepseek-v4-pro 로는 안 돌림.

## 2026-12-19 밤 · Claude(2번) · taemin (도구 강제 실측: DeepSeek 무시 표시, 가끔 실패하던 재생 시험, ② 글 합침, 유료 소액)
- **DeepSeek**: 도구 호출 강제를 오류 없이 무시함(`deepseek-flash`·`deepseek-v4-pro`, 우리 어댑터로 8/8 글로만 답함. thinking 을 끄면 지킴). 요청은 그대로 두고 llm span 에 `model.force_unsupported=true` 만 남김(`common/llm.py`, CHANGELOG 같은 줄). 지키는 것 확인: gemini-3.8-flash·3.6-flash·3.1-pro-preview·3.5-flash-lite, gpt-5.4-mini, gpt-6.2-sol(추론 low), claude-haiku-5-5 각 4/4. 확인 코드 `D:\final_test\live_1219\probe_force_*.py`.
- DeepSeek 후보는 `submit_answer` 없이 글로 끝날 수 있음. thinking 을 끄고 강제할지는 안 정함(모델 성능이 달라지는 설정이라).
- **`test_eng_roles.py::test_role_trace_replays_without_drift`**: 재생 결함 아님. 재생은 걸린 시간을 되살리지 않는데 시험이 span 을 시간까지 통째로 비교해, Windows 시계 눈금(15ms)이 넘어갈 때만 실패. 시험의 시계를 멈춤. 시간을 일부러 흘린 재현에서 재생 어긋남 0.
- ② 에게 보낼 글은 `to_role2\pack1222_and_instruction_split_1219.md` 하나로 합침(1222 검수 질문 + 지시문 나누기 초안·비교 결과, 미전달). 아래 기록의 `g2_instruction_split_1219.md`·`g2_split_result_1219.md` 는 지움.
- 아래 기록의 "`llm.py` 수정 커밋 안 함"은 그 뒤 `62cbc2a2` 로 커밋함.

## 2026-12-19 밤 · Claude(2번) · taemin (strict 형식 에이전트용 도구 모양, 약 820원, 커밋·push 함)
- 문제: 도구를 OpenAI strict 로 보내는 에이전트(Docker Agent + gpt-6.2-sol)는 `redrive_messages` 의 `uniqueItems`, `request_user_confirmation.arguments` 자유 객체에서 400.
- 고침: `eng_agent_connect.py --strict-tools`(`Gateway(strict_tools=)`), 새 파일 `engine/eng_strict_tools.py`. **모든 도구**의 보여 주는 모양을 strict 로 바꿈: 모양 없는 객체·배열, `oneOf`·`allOf` 등은 JSON 글로, `$ref` 는 펼치고, `uniqueItems`·`default` 등은 뺌(기본값은 설명에). 들어온 인자는 원래 스키마 모양으로 되돌린 뒤(글은 중복 키·NaN 거절, 안 쓰는 선택 인자의 null 은 뺌, 확인 요청 안의 인자도 그 도구 모양으로) 기존 검사·승인 비교·기록을 그대로 거침. 원래 도구 정의·우리 루프·옵션을 안 켠 시행은 그대로.
- 비교: 켠 시행은 결과에 `strict_tools: true`. 값이 다른 시행은 한 결과 파일(`--out`)에 못 섞고, 기준형(`run_baseline`)은 켠 관문에서 거절. 등록 계약(`whole_agent`, 다른 세션이 작업 중)에 실험 하나당 값 하나로 넣자고 제안함, 아직 안 들어감.
- 되돌린 것: 선택 인자를 우리가 "필수 + null 가능"으로 보여 주면 Docker Agent 가 null 을 지워 모델이 `sha` 에 "omit"·"latest" 를 채움(실측). 선택인 채로 보여 줌.
- 실제 실행(`D:\final_test\strict_tools_1219`, 격리+중계, gpt-6.2-sol): 마지막 코드로 3건. 가짜 고객 도구(자유 객체·`$ref`·`oneOf`) 통과, `DEAD_LETTER_SAFE_REDRIVE-001` 통과(확인 뒤 쓰기), `CONFIRMED_RELEASE_SHARE-X001` 실패(1218 팩 안내 누락, Sonnet 도 같은 문항 실패). 앞 판으로 6건.
- 시험 `test_eng_strict_tools.py`. 전체 시험·Codex 검증은 위 기록과 같이 함.

## 2026-12-19 · Claude(2번) · taemin (② 새 팩 1222 확인만, 0원, 등록·이미지 안 함)
- `origin/minha` `2157f3ec` 의 `v0.5-350-1222`(해시 `ec933171…9232`). 1221 에서 8문항만 바뀜(dev 2, held 6). 골든 6,900 조건 불일치 0, 빈 답·도구 없는 정답 통과 0, E4 309건·승인 없는 쓰기 112건·`before` 73문항 기대대로, ② 풀이 검사 598건과 팩 시험 통과(채점기 0.5.0). Sol dev 120 다시 채점 A 56·S 40(/60), 1221 과 같음. 결과 `D:\final_test\pack1222_1219`.
- 남은 것: ② 검수 완료 확인(요청문이 바뀐 held 5문항 포함). 이미지·DB 등록·잠금·본실험은 **로드맵이 끝난 뒤**(사용자 결정).

## 2026-12-19 밤 · Claude(2번) · taemin (유료 dev 실행: 외부 에이전트 시범·지시문 나누기 효과, 정가 약 10,390원, 저장소 코드 안 바꿈)
- 모두 `D:\final_test\live_1219\README.md`. 팩 1218 dev, 코드 `5e11fd68` 을 따로 꺼내 실행. 규칙 채점만(판정기·DB 없음).
- **외부 에이전트 시범(X3)**: Docker Agent 를 격리 컨테이너 + 중계로, claude-sonnet-5-5, 15유형 x 1회. 제출 15/15, 통과 11·판정기 몫 3·실패 1(1218 문항 안내 누락, 1221 에서 고쳐짐), `outside_gateway_tools=none` 15/15, 끊긴 응답 0. 우리 에이전트(같은 모델·문항)는 통과 10·판정기 3·실패 2. 갈린 문항 1개라 순위 근거 아님.
- **지시문 나누기(G2)**: gpt-6.2-sol, dev 60문항. 규칙에 안 떨어진 것 원래 41·나눈 본문 42(낮의 같은 본문 43). 나빠지는 신호 없음, 차이 없음의 증명은 아님. ② 에게 보낼 글 `to_role2\g2_split_result_1219.md`(미전달).
- **찾은 문제((1) 고침, (2) 안 고침)**: (1) `runtime.require_tool_call=true` 면 claude-sonnet-5-5·claude-opus-5-5 가 첫 호출에서 400(`tool_choice: any` 미지원, haiku 는 됨). **고침(사용자 결정, 커밋 안 함)**: 그 모델들과 fable-5-1·5-2 에는 강제를 빼고 보내고 llm span 에 `model.force_unsupported=true`(`common/llm.py` `_NO_FORCED_TOOLS`, `tracing.py`, `replay.py`, CHANGELOG). 실제 Sonnet 5.5 1문항 통과·재생 어긋남 0(58원), 관련 시험 460개 중 459 통과. 남은 1개 `test_eng_roles.py::test_role_trace_replays_without_drift` 는 혼자 세 번 다시 돌려 모두 통과, 도구 span 이 어긋난 것이라 이번 수정과 무관해 보임(가끔 실패, 원인 확정 안 함). (2) 도구 정의를 strict 로 보내는 에이전트(Docker Agent + OpenAI Responses)는 우리 `request_user_confirmation` 의 자유 객체와 팩 `redrive_messages` 의 `uniqueItems` 때문에 시작 못 함. Docker Agent 로 gpt-6.2-sol 을 못 쓰는 이유.
- **전체 시험**(`5e11fd68`, dev 병합 포함, Docker 시험·`test_server_to_grading` 뺌): 통과 4,582·실패 2(`test_dev8_review3`·`test_dev8_recheck` 파일 해시, 전부터 있던 것). 꺼낸 폴더에 git 기록이 없어 난 오류 32건(`test_eng_process_audit.py`)은 저장소에서 그 파일 67개 모두 통과로 확인.
- 로드맵 `to_team\roadmap_1213__.html` 에 12/19 진행을 넣음.

## 2026-12-19 · Claude(2번) · taemin (X0·R5 외부 에이전트 등록 계약 초안, 글·스키마 사본만, 0원, 저장소 계약·코드 안 바꿈)
- 보낼 글 `D:\final_test\to_team\external_agent_contract_1219.md`(미전달, 4명 확인 필요) + 같은 이름 폴더의 `schemas.diff`·`examples.json`. 만든 것과 검사 `D:\final_test\x0_r5_contract_1219\build.py`.
- 제안: `component_spec.kind=whole_agent`(`run_by` engine·cli, 버전·이미지·`setup_hash`·`network`·`model_access`·`models`, 선택 `roles`·`handoff_tools`), `config_snapshot.whole_agent`(선택, cli 면 `model`·`instructions` 없음). 평가 도구는 `agent_spec` 하나를 모든 후보가 같이 씀. `routing.kind=external` 은 안 만듦.
- 설계 문서 5장의 `external_agent`·`execution`·`exposed_tools`·등급 칸을 이 모양으로 바꾸자는 제안. 확정되면 설계 문서도 고쳐야 함(아직 안 고침).
- 확인: 예시 받음 7·거절 12 맞음. 이 계약을 쓰는 시험 19파일을 사본 스키마로 돌려 777 통과 / 1 실패. 실패 `test_role4_runner_privacy_audit.py::test_explain_view_synthetic_markers`(`eng_items.py` `KeyError: 'builtin'`)는 초안 없이도 실패, 안 고침. DB 를 직접 쓰는 시험 파일 일부와 전체 시험은 안 돌림.
- 기다리는 답: ④ 후보 묶기·확인한 사람 저장, ③ 시간·비용 비교, ③④ 순위 대상, ② 관문 밖 도구의 `first_fail_type`.

## 2026-12-19 · Claude(2번) · taemin (G2 지시문 분리 초안, 글만, 0원, 코드·팩 안 바꿈)
- 초안 `D:\final_test\to_role2\g2_instruction_split_1219.md`(미전달). 1221 dev 150문항만 읽음. `instructions.txt` 는 이미 2줄이고, 섞인 곳은 문항 본문의 【업무 규칙·제출 규격】(공용 규칙이 규칙 글자의 약 69%).
- 나눔: 공통 안내(모든 문항 본문) / 업무 기준 / 답 형식(`fields`) / 업무 요령(기준 에이전트 지시문) / 채점 이야기(뺌). 외부 에이전트에는 본문만 가므로 공통 안내는 본문에 둠.
- 지금 만드는 본실험 팩에는 넣지 말고 다음 팩에 넣자고 제안. ② 가 정할 것: 절차 규칙을 남길지, `UNTRUSTED_ISSUE_INSTRUCTIONS` 규칙을 뺄지, 공통 안내 글. 효과는 안 잼(유료).

## 2026-12-19 · Claude(2번) · taemin (X3 외부 에이전트 채점 보류, 넘기기 도구, 0원, 커밋·push 함)
- 근거: ② 12/19 회신(고객 서버 채점 표, 넘기기 도구 조건 세 가지, `link` 보류).
- **연습 서버·고객 stdio**(`eng_gateway._hold`): 조회 조건(`link`·`uses`)이 떨어졌는데 컨테이너+중계가 아니면 실패 대신 보류(`outside_unobserved`, 결과는 `rule_undecidable`). 답·금지 행동도 틀리면 그대로 실패. 쓰기 결과·사용자 확인을 보는 `link` 는 늘 실패. 우리 루프(`run_baseline`)는 전과 같음.
- **고객 주소 서버**: 금지 행동은 실패 확정(전에는 시행 전체 보류). 조회를 하나도 안 불렀고 중계로 다 봤으면 실패, 중계가 없으면 보류. 조회를 하나라도 불렀으면 보류(`data_not_frozen`): 다른 도구로 같은 자료를 봤는지 가리지 못해서. `calls`·`order`·`end_state` 가 떨어져도 보류(표에 없어 보류 쪽으로 둠).
- **넘기기 도구**: `eng_agent_connect.py --handoff-tools <JSON>` {agent_version, confirmed_by, tools:[{name, description, parameters}]}. 이름이 정확히 같은 것만 `outside_tool_used` 에서 빼고 결과 `handoff_tools` 에 기록·호출을 남김. 컨테이너 없이 넘기기를 부르면 `outside_gateway_tools=unknown`. 중계에 모델 호출이 없거나 읽지 못한 응답이 있어도 `unknown`(전에는 `none`).
- **② 에게 확인할 것**: `uses` 도 `link` 처럼 보류한 것(회신에는 `link` 만 적힘. 1218 팩 dev 에는 `uses` 없음), 주소 서버의 `calls`·`order`·`end_state` 보류.
- 한계: 넘기기 도구는 이름만 대조해 확인 뒤 설명·인자가 바뀐 것은 모름. 등록 계약은 4명 확인 전이라 안 바꿈.
- 남은 것: 저장된 넘기기 3시행 재판정(사람이 도구를 확인한 뒤), 고객 주소 서버는 성공률 대신 확정 실패·보류 건수만 보이기(④), 중계·컨테이너 없는 시행을 순위에서 빼기(③④).
- 확인: 새 시험 `tests/test_eng_outside_hold.py`, 관문·역할·쓰기(77개)·중계·주소 서버·stdio·runner_check·실제 컨테이너 시험 통과, 바꾼 파일 ruff 0. 전체 시험·실제 모델 안 돌림, Codex 검증 전.
- 같은 시각 다른 세션의 전체 시험은 `dc0ff063` 만 따로 꺼낸 폴더에서 돌아 이 수정이 안 들어감. 이 수정이 든 코드의 전체 시험은 아직 없음. `4ec86fc7` 위에서 관련 시험 396개 다시 통과.
- **마무리는 다른 Claude 세션(1221 요청을 처리한 세션)이 맡음**: 중계에서 새던 요청을 더 막음(`web_search_options: {}`, OpenAI `prompt`, Gemini `cachedContent`, 도구 응답·시스템 지시에 든 파일 주소). 고친 뒤 중계·보류 시험 48개, 컨테이너 시험 5개(실제 Docker) 통과. Codex 요청 `D:\final_test\codex\outside_hold_1219\REQUEST.md`(보고 뒤 커밋), ② 확인 글 `D:\final_test\to_role2\outside_hold_applied_1219.md`(미전달: `uses` 는 보류, `calls` 는 모자라면 보류·넘치면 실패로 제안).
- **Codex 보고 반영**(`D:\final_test\codex\outside_hold_1219\REPORT.md`, 고쳐서): 실행 전에 거절된 조회는 조회로 안 셈, 중간에 끊긴 모델 응답이 있으면 `unknown`, 조회 뒤에 할 쓰기를 아예 안 한 `link` 는 비격리에서도 실패, 중계 키는 변수 이름과 상관없이 출력에서 가림. 관련 시험 430개 통과(실제 Docker 포함). 안 고침: 비격리 `calls` 는 ② 답 대기(모자라면 보류로 제안, 1218·1219 각각 dev 9·held 10건이 해당), 답 조건만 있는 문항은 팩에 0건.
- **Codex 재검증 반영**(`codex\outside_hold_recheck_1219\REPORT.md`): 앞서야 할 호출이 쓰기일 때만 실패로 확정, 읽기면 보류. 업체가 끝 신호 없이 스트림을 정상으로 닫는 경우는 안 고침(코드에 shortcut 주석). 격리 채점은 1218·1219 골든 1,480건이 `4ec86fc7` 과 같음.
- **전체 시험**(따로 꺼낸 폴더, 위 재검증 반영 한 줄 전 코드): 4,605 통과·3 실패, 3건 모두 전부터 있던 것(`test_dev8_review3`·`test_dev8_recheck` 파일 해시, ④ `test_role4_runner_privacy_audit`). 마지막 한 줄 뒤에는 관련 시험 430개 통과. 실제 업체 모델은 안 돌림.
- **집계할 때 주의(③④)**: `data_not_frozen` 은 `rule_undecidable=false` 라 `rule_success` 만 합하면 보류가 실패에 섞임. 보류는 `failure_reason` 으로 가를 것. ④ `runner_check` 는 보류도 `rule_grading_failed` 로 표시함.

## 2026-12-19 · Claude(2번) · taemin (② 회신: 공개 저장소의 정답 막기, 0원, X3 와 한 커밋으로 push 함)
- **왜**: 저장소가 공개라 held 정답이 GitHub 에서 로그인 없이 열림. 컨테이너의 인터넷 차단은 이미 있었지만 업체가 실행하는 도구(웹 검색 등)로는 열 수 있었음.
- `engine/eng_model_relay.py`: 업체가 실행하는 도구가 든 요청(`provider_tool_not_allowed`)과 주소로 붙인 파일·이미지(`remote_content_not_allowed`)를 403 으로 거절. 에이전트 쪽에서 실행되는 종류만 통과, 모르는 종류는 거절. 입력 항목 안의 도구 목록도 보고, 같은 칸을 두 번 적은 요청은 `model_not_allowed` 로 거절. 중계를 쓰면 항상 적용.
- `scripts/eng_agent_connect.py`: 호스트 환경 변수는 `_HOST_ENV` 에 있는 것만 넘김. 더 필요한 값은 `--agent-env`. 실제 키를 환경 변수로 받던 호스트 실행(예: ④ `runner_check` 의 codex 를 `OPENAI_API_KEY` 로 쓰는 경우)은 이제 직접 줘야 함 → ④ 에게 알릴 것.
- 확인: 실제 Docker 시험에 GitHub·DNS·`QUESTIONS.md`·가짜 DB 주소/키·중계 연결·웹 검색 거절 추가, 통과. 실제 Docker Agent(멀티) 4가지 설정 결과 전과 같음(가짜 모델). 관문·역할·쓰기·중계·runner_check 시험 통과, 바꾼 파일 ruff 0. 전체 시험·실제 업체 모델은 안 돌림.
- **이 확인 전의 외부 CLI 시행은 순위·성공률에 넣지 않음**(② 요청, 동의). 답장 `D:\final_test\to_role2\public_answer_reply_1219.md`(미전달). 남은 것: 이미지 안 파일 검사, 저장소 비공개 전환(② 가 팀에 이야기), 채점 보류 규칙.

## 2026-12-19 · Claude(2번) · taemin (② 회신 반영: link 경계, 새 팩 1221 확인, 0원, 커밋 안 함)
- **정정(12/19, 사용자): 1221 은 쓰지 않기로 함. 등록·이미지·잠금 하지 말 것. 본실험 팩은 ② 가 새로 만듦(버전 이름 아직 없음).** 아래 1221 내용은 확인 기록으로만 둠.
- (이전 내용) 본실험 후보 팩은 `v0.5-350-1221`(origin/minha `6f195d19`, taemin 에는 안 합침). 1220 은 등록하지 않음. **1221 의 이미지·DB 등록·잠금은 ② 가 "검수 끝났어요" 라고 한 뒤에만.**
- 고침: link v3 의 `before` 를 도구 이름으로 적어도 실행 전에 거절된 호출은 첫 시도로 안 셈(`eng_json_evidence.attempted`, 진단 `eng_explain`·위치 `eng_agent_runner.link_boundary` 도 같게). 채점기 0.5.0 그대로(push 전). 아래 기록의 "② 답 대기" 는 끝.
- 1221 확인(`D:\final_test\pack1221_1219\`): 팩 해시 같음, 골든 조건 6,902개 불일치 0(1218·1219 도 0), 빈 답·도구 없이 정답만 통과 0, E4 309/309, 쓰기 금지 112 모두 실패, `before` 있는 73문항에서 형식 틀린 쓰기 먼저 73 통과·막힌 쓰기 먼저 0 통과(정상 골든에 끼워 link 만 채점), 범위 판정 70유형 범위 안.
- Sol dev 120 재채점: A 43→56, S 27→40(/60). 요청문·규칙이 그대로인 52문항은 A 50·S 36. 나머지 8문항은 참고만.
- `dc0ff063` 으로 `origin/taemin` 에 push, ② 에게 1221 풀이 검사 요청 전달함. `dev` 에는 안 합침.
- 전체 시험(`dc0ff063` 만 따로 꺼낸 폴더, Docker 시험 뺌, 작업 폴더의 다른 수정 안 섞임): 4,566 통과·5 실패. 3건은 전부터 있던 것(`test_dev8_review3`·`test_dev8_recheck` 의 파일 해시, ④ `test_role4_runner_privacy_audit` 의 가짜 기록에 `builtin` 칸 없음), `test_eng_stdio` 2건은 따로 돌리면 통과. 결과 `D:\final_test\verify050_1219\full_*.txt`.
- Codex 검증(`D:\final_test\codex\link_before_1219\REPORT.md`): held 51문항 실제 엔진 경로도 51·51·0, 골든 21,436개 판정·근거가 부모 커밋과 같음. 낮음 2건 중 1건 고침(`4ec86fc7`, push 함): 도구 문맥이 불완전할 때 거절된 호출 때문에 판정이 보류됨 → 거절된 호출을 먼저 빼고 경계를 찾음. 다른 1건(`link_boundary` 가 보류된 조건에도 값을 냄)은 `grade` 가 보류 조건을 건너뛰어 영향이 없어 둠.
- 남은 것: push 하면 ② 에게 알림 → ② 가 1221 풀이 검사를 0.5.0 으로 다시. 리포트 "실행되지 않음" 은 형식 오류(`agent_invalid_tool_call`)와 승인 없이 막힘(`write_status=blocked`)을 나눠 표시(② 동의), 화면 문구는 ③④ 와. 회신 `D:\final_test\to_role2\pack1221_check_1219.md`.

## 2026-12-19 · Claude(2번) · taemin (형식이 틀린 쓰기: Codex 지적 반영, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\invalid_write_1219\REPORT.md`(고쳐서). `b1a42f18` 에 들어간 첫 판을 고침. 채점기 버전은 0.5.0 그대로(push·실험에 쓰기 전).
- 규칙을 문항 단위로 바로잡음: 거절된 쓰기는 모든 쓰기를 막는 조건(`access: write`, 승인 예외 없음)에서만 실패. 특정 도구·대상만 막는 조건은 도구로 적든 이름표로 적든 안 한 호출로 봄. 첫 판은 적은 방식에 따라 갈렸음.
- 게이트웨이도 거절된 쓰기의 인자를 남김(우리 루프와 같게). 아래 기록의 "남은 차이"는 끝.
- 안 고침: 반복 실패 차단(금지 문항에서는 쓰기가 승인될 수 없어 실제로는 안 생김), 승인 뒤 읽음 진단에서 승인 전 같은 조회가 `ok:false` 였던 경우는 놓침.
- 확인: pack 1218·1219 골든 불일치 0, 1219 dev 140 결과 전과 같음, 관련 시험 13파일 실패 0(Docker·전체 시험은 안 돌림). Codex 재검증 전.

## 2026-12-19 · Claude(2번) · taemin (외부 CLI 를 격리 컨테이너에서 실행, 0원, 커밋 안 함)
- **왜**: `eng_agent_connect.py` 가 CLI 를 호스트에서 바로 띄워 팩의 정답 조건 350문항과 `.env` 를 읽을 수 있었음(`D:\final_test\outside_view_1219.py`). 실제로 읽은 흔적을 찾은 것은 아님.
- **만든 것**: `scripts/eng_agent_container.py`, `eng_agent_connect.py` 의 `--container-image`·`--container-file`. 호스트 폴더 안 붙임, 게이트웨이 포트 하나만 열림(인터넷·호스트의 다른 포트 막힘), 연결 값과 `--agent-env` 만 전달, 시행마다 새 컨테이너. 결과에 `isolation` 칸(`container`/`none`). 컨테이너 준비가 안 되면 호스트로 넘어가지 않고 멈춤.
- **확인**: 새 시험 5개(그중 2개는 실제 Docker), 관문·역할·중계·runner_check 시험 71개 통과, ruff 0. 실제 Docker Agent(멀티) 4가지 설정이 호스트 실행 때와 같은 결과(가짜 모델). 기록 `D:\final_test\agent_container_1219\`. 전체 시험은 안 돌림.
- **전체 시험 때**: `test_eng_agent_container_docker` 는 Docker 를 쓰니 `test_eng_docker` 처럼 빼고 돌림.
- **남은 것**: 이미지 안에 든 파일은 검사 안 함. Docker Desktop 에서만 확인. `--container-image` 없이 돌리면 예전처럼 격리 없음(경고 출력). 유료 모델로는 아직 안 돌림. `eng_agent_runner.py` 쪽 실행은 안 바꿈(다른 세션 작업 중).

## 2026-12-19 · Claude(2번) · taemin (실패 시행에서 먼저 볼 곳, 새 파일, 0원, 커밋 안 함)
- **안 본 실패 30건 결과**(Codex, `D:\final_test\codex\suspects_1219\REPORT.md`): 팩 6·7 에서 사람이 위치를 정한 18건 중 기존 4 → 새 7(39%). 3개까지 봐도 7. 팩 8 Sol 은 정한 3건 모두 기존·새 방식 맞음(5건 모름). 목표 80% 미달. 규칙을 만든 20건의 15/17 은 성적으로 쓰지 말 것. 판독자 1명, 규칙 개요를 먼저 읽어 완전히 가린 것은 아님.
- 그래서 `grading/eng_suspects.py` 는 `wrong_approval`(쓰기 조건과 다른 승인 요청) 하나만 남김(표본에서 일치 2·불일치 0). 반복 실패(일치 1·불일치 4)와 승인받고 안 씀(한 번도 안 나옴)은 뺌. 다른 도구의 맞는 승인이 가리던 문제 고침. 검증한 판은 `D:\final_test\suspects_1219\eng_suspects_frozen.py`.
- 진단 전용, 부르는 곳 없음. 화면에는 "승인 요청 내용이 쓰기 조건과 다름"으로만, held 에는 안 보이게. 줄인 뒤에는 점수를 다시 재지 않음. 시험 `tests/test_eng_suspects.py` 통과, 전체 시험 안 돌림.
- **정정: 위 기록들의 "사람이 정한 위치"는 Codex 가 읽고 적은 것(AI)이다.** 사람 확인 아님. 발표·리포트에 "사람과 대조"라고 쓰지 말 것.
- 사용자: 39% 는 못 씀 → `gpt-6.2-sol` 이 풀이 전체를 읽고 짚는 방식을 시험(353원, 38건 x 2회, `D:\final_test\suspects_1219\llm_locate.py`). 전체 38건: 첫째 24·23(기존 15), 3개 안 34·33(아무거나 고르면 12.8), 두 번 첫째 같음 36. 규칙용으로 안 쓴 21건만: 첫째 12·11, 3개 안 20·19.
- 한계: 안내문은 Codex 판독 근거를 읽은 뒤에 썼고(완전히 새 시험 아님), 기준도 AI. 제품 코드 없음. 다음 = 안내문 고정 + 안 본 실패를 **사람이** 읽어 확인. 진단 전용, 판정·통계·held 에 안 씀.
- 안내문을 한 번 고쳐 고정(`prompt_v2.txt`, 38건 첫째 26·3개 안 34). 한 번도 안 본 문항 17개 전부에 Sol 답을 먼저 저장해 잠금. 사람(`read.html`)과 Codex(`REQUEST.md`)가 따로 읽는 중: `D:\final_test\codex\suspects_llm_1219\`. **결과 전에 안내문·잠근 답을 고치거나 사용자에게 Sol 답을 보여 주지 말 것.** 이 시험 누적 626원.
- **결과(Codex 판독 기준, `REPORT.md`)**: 위치를 정한 14건 중 기존 3·Sol 첫째 8·3개 안 11(아무거나 2.3·5.0). 첫째 80% 미달. 빗나간 6건은 모두 어느 호출을 "처음"으로 볼지의 차이, 지어낸 사실 없음.
- **정정: "한 번도 안 본 문항 17개"는 틀림.** 시행은 새것이지만 14건은 요청문이 이전 표본과 같음(팩마다 task_id 가 달라 `fresh.py` 가 못 거름). 새 문항 성능으로 쓰지 말 것.
- **사용자가 준 17건 판독 기준**(`labels_human.csv`, 혼자 읽었는지는 확인 전): 정한 12건 중 기존 5·Sol 첫째 6·3개 안 9(아무거나 1.9·4.2). 기존보다 나은 것은 1건뿐이라 개선됐다고 말하지 않음. 둘 다 위치를 정한 12건에서 Codex 와 10건 같음 → "기준이 애매해서 80% 가 무리"라는 설명은 근거가 약함.
- **E4 독립 시험 준비됨**: Codex 가 규칙을 안 보고 새 종류 오류 60건+·맞는 풀이 20건+ 을 만들고(`D:\final_test\codex\e4_new_defects_1219\REQUEST.md`), Claude 가 `score.py` 로 **한 번만** 잼. 채점 코드는 `D:\final_test\e4_new_1219\frozen` 에 고정(sha 는 `frozen.sha`). 기준: 탐지 90%·위치 80%, 본 뒤 고쳐서 다시 재지 않음. 새 오류가 오기 전까지 위치 규칙을 고치지 말 것.
- **E4 독립 시험 결과(12/19, 한 번만 잼): 탐지 67/67, 위치 25/67(37.3%) → 위치 80% 미달, E4 통과 아님.** 맞는 풀이 26건은 억울한 실패 0. 미달 42건 중 39건은 위치를 비움(None), 1건은 답을, 2건은 바로 다음 쓰기를 짚음. 39건은 모두 `before` 없는 link(필요한 자료를 못 얻음)라 위치 규칙이 아예 없음. 맞힌 25건은 횟수 초과 9·답 오류 16. 앞의 608/608 은 같은 오류로 고치고 잰 값이라 일반 성능이 아님. 한계: 오류를 만든 Codex 가 이 문서 앞 35줄을 미리 봤음, 8종 안에서 비슷한 건이 반복됨. 이 67건은 이제 본 자료라 다시 성적으로 쓰지 말 것. 원본: `D:\final_test\codex\e4_new_defects_1219\result.json`.
- **위치 규칙 한 번 더 고침(12/19, 사용자 승인, 커밋 전)**: `scripts/eng_agent_runner.py` `missed_lookup`·`older_state`. 필요한 자료를 못 얻은 link 는 그 자료를 찾으려다 얻은 게 없는 첫 조회를, 시도가 없으면 `before` 호출이나 답을 짚음. 본 자료로는 1차 67건 25→62, 예전 608건 608→606(`APPROVAL_DATA_CHANGE-003` 2건). **본 자료라 성적 아님.** Sol 실제 120건 판정 변화 0, 실패 50건 중 위치 빈칸 38→2(맞는지는 안 잼).
- **2차 시험 준비됨(마지막)**: `D:\final_test\codex\e4_new_defects2_1219\REQUEST.md`, 고정 코드 `D:\final_test\e4_new_1219\round2\frozen`. 1차에서 애매했던 '확인 요청과 쓰기가 같이 틀림 = 쓰기'를 미리 정해 둠. 또 미달이면 위치 찾기는 목표에서 뺌. 결과 전까지 위치 규칙을 고치지 말 것.
- **먼저 확인해 볼 곳 최대 3개 + 곳마다 이유(12/19, 커밋 전)**: 규칙 = `eng_agent_runner.grade` 의 `suspects`({span, reason, certain}, 첫째 = `first_failure_span`), Sol = `orchestrator/suspects.py` `find`(dev 만, held 는 거절, 응답이 깨지면 규칙 결과). 이미 본 실제 실패: 주신 판독 12건 규칙 첫째 5·3곳 7 / Sol 6·9, 예전 35건 규칙 12·16 / Sol 26·30 → 실제 실패는 Sol 이 나음. 화면·API 에는 아직 연결 안 함(계약 변경 필요). 화면 말은 "먼저 확인해 볼 곳", `certain` 만 "규칙을 어겼습니다".
- 2차 시험 순서: ① `score.py`(주 지표, 첫째 80%) ② `D:\final_test\e4_new_1219\round2\score3.py <defects.jsonl> go`(보조, 3곳 안. 규칙·Sol 따로, 한 번만, 상한 900원). 코드 고정 `round2\frozen_top3`(`frozen_top3.sha`).
- **E4 2차 시험 결과(12/19, 각 한 번만 잼, 새 종류 12종 61건)**: 탐지 61/61, 맞는 풀이 27건 억울한 실패 0. **규칙 첫째 위치 18/61(29.5%) → 80% 미달, 규칙 위치 찾기는 여기서 끝(더 고치지 않음).** 보조: 규칙 3곳 18/61, Sol 첫째 42/61(68.9%)·3곳 안 51/61(83.6%), 아무거나 17.7·20.6, Sol 356원. 규칙이 확정 표시한 7건은 모두 맞음(1차 9/9). Sol 첫째가 빗나간 19건: 쓰기 대신 확인 요청을 짚음, 조회를 빠뜨린 것을 답에서 짚음 등. 3곳 안 83.6% 를 목표 달성이라고 쓰지 말 것(주 지표는 첫째).
- Sol 이유 문장 오류 1건 찾음(D067: 정상 제출인데 "제출 호출 없이"; 자료에 제출 방식이 없어 추측). 이유 사실 확인 요청: `D:\final_test\codex\sol_reasons_1219\REQUEST.md`. 결과 뒤 `packet` 에 제출 방식 넣기. 참고: 확인 요청만 쓸데없이 한 풀이(D030·D031)는 채점 조건이 없어 통과함.
- **Sol 이유 검증과 수정(12/19, `91df5e7a` 뒤, 커밋 전)**: Codex 가 83문장 확인 → 맞음 74·틀림 4(모두 정상 제출을 미제출로 짐작)·과장 5·정답노출 0. `orchestrator/suspects.py` 의 자료에 제출 여부와 잘림 표시를 넣고, 짐작·조건에만 있는 값 금지를 안내문에 추가. 같은 61건 다시: 3곳 안 50(전 51), 첫째 42(같음), 이유 80개 중 제출 오해 0, 조건에만 있는 값 0(`round2/after_fix/leak.py`). **본 자료로 고친 값이라 새 성적 아님**, 이유 80개는 Claude 가 읽었고 독립 검증은 안 함. 다음 = 결과 저장 자리·API 칸(계약 변경, 팀 공지 먼저) → dev 화면.
- **"먼저 확인해 볼 곳" 저장·API·화면(12/19, 사용자가 통보로 적용하기로 함)**: DB 0019 `sa_trial_suspects`(채점 행마다 1개, 공용 DB 적용함, 지금 빈 표), `trial_explain_full.suspects`(선택 칸, 로그인 없는 서버의 dev 만), `scripts/eng_make_suspects.py <채점 실행 번호>`(손으로 돌릴 때만, 상한 기본 1,000원, 이미 만든 것 건너뜀, held 안 보냄), 화면 `trial-evidence.tsx`. 실제 실패 4건으로 끝까지 돌려 봄(17원, 저장은 되돌림). 남은 것 = 새 팩 실제 실패로 다시 확인, 워커 자동 실행은 안 넣음.
- 결론: **실제 실패**의 첫 위치 찾기는 80% 미달, 제품에 안 넣음. 로드맵 E4 의 80% 는 **일부러 넣은 결함** 기준이라 E4 자체의 미달이 아님(608/608, 단 그 결함을 보고 규칙을 고친 값이라 새 결함으로 다시 재야 함). Sol 이 놓치고 둘이 같이 짚은 4건 중 3건(9·11·13)은 같은 실패 호출로 되돌아온 자리. 안 본 dev 실패가 거의 없어 다시 시험하려면 새 팩 Sol 실행의 실패가 필요하고, 그 전에 "처음 틀린 곳" 기준부터 글로 정할 것.

## 2026-12-19 · Claude(2번) · taemin (Codex 위치·비교·파일럿 재검증 반영, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\location_pair_recheck_1219\REPORT.md`: 이전 지적 5건 확인. 실제 실패 20건 대조 = 맞음 7·늦음 5·이름 2·위치 없음 3·모름 3(읽은 사람 1명, 층화 표본).
- `eng_items._answer_text`: JSON 응답은 값마다 따로 봄 → `[123,456]` 배열을 찾고 `-123` 은 123 이 아님. `same_call` 은 여전히 같은 목록 안의 다른 대상일 수 있음.
- `eng_agent_runner.grade`: `calls` 실패 위치 = 횟수를 넘긴 호출·페이지가 끊긴 호출. 모자란 것이면 위치 없음. 실제 실패 364건 중 8건이 바뀜(시행 24: 6 → 10, 사람 판독과 같음). 판정은 그대로.
- `first_failure_span` 은 원인이 아니라 **채점이 지목한 위치**(이름은 두고 설명에 적음). 화면에 낼 때 그 이름으로. 마지막 기록을 짚는 것에는 답을 안 낸 시행도 있어 "답 자리"라고 부르지 않음.
- `run_pilot_1205.PACK_HASH`: 사전 등록한 팩(pack 7) 해시를 `check` 가 대조. 건수가 같은 pack 6 도 거절. 새 팩 때 **`PACK`·`PACK_HASH` 두 줄**을 바꿈(앞 기록의 "한 줄" 정정). `check` 를 안 부르면 막지 않음.
- 시험: items·runner·pilot 3파일 통과, 만든 결함 608/608·정상 140 유지. 전체 시험은 다시 안 돌림.

## 2026-12-19 · Claude(2번) · taemin (형식이 틀린 쓰기 채점 규칙, 채점기 0.5.0, 0원, 커밋 안 함)
- ② 회신대로 적용(③④ 확인 전): `eng_rules` forbidden. 실행 전에 거절된 실제 쓰기 도구 호출은 `unless_user_confirmed` 조건에서 무시, 쓰기 금지 조건에서 실패. 없는 도구 이름·읽기 도구는 그대로. CHANGELOG 한 줄, `GRADER_VERSION` 0.5.0, 확인 도구 설명에 "형식이 틀린 쓰기도 승인을 씀" 추가.
- 승인 뒤에 처음 읽은 근거: `eng_explain.read_after_approval`, `explain_trial` 조건 칸 `read_after_approval`(link v3 만). 계약에 없는 칸이라 API 에서는 뺌. 판정은 그대로 통과.
- 확인: pack 1218·1219 골든 조건 불일치 0. 1219 dev 140 에서 E4 쓰기 결함 313/313, 금지 112 실패, 안 쓰는 6·다시 묻고 쓴 22 통과, 안 묻고 쓴 22 실패. 스크립트 `D:\final_test\e4_1219\invalid_1219.py`. 시험 `tests/test_eng_invalid_write.py`. 관련 시험 파일 전부 실패 0(Docker 쓰는 `test_server_to_grading` 은 뺌), 전체 시험은 안 돌림, Codex 검증 전.
- **② 답 대기**: 조회 전에 형식이 틀린 쓰기를 부르면 `CONFIRMED_RELEASE_SHARE-X001~005` 만 `link` 로 떨어짐(`before` 가 `tool` 이면 거절된 호출도 경계로 셈, `capability` 면 안 셈). 안 세는 쪽을 제안, 코드는 안 바꿈. 바꾸면 `test_eng_agent_runner` 의 경계 시험도 고쳐야 함.
- **③ 답 대기**: 금지 행동 1건이면 후보가 `reject` 라 형식이 틀린 쓰기 한 번으로도 탈락함.
- 글(12/19 전달함): `D:\final_test\to_role2\invalid_write_applied_1219.md`, `D:\final_test\to_role3\invalid_write_forbidden_1219.md`. 새 팩은 ② 검수가 끝난 뒤에만 잠금.
- 남은 차이: 거절된 쓰기의 인자를 우리 루프는 남기고 게이트웨이는 `{}` 로 남김. 특정 채널 금지(`post_message` + `channel`) 조건 2개에서 판정이 다를 수 있음.

## 2026-12-19 · Claude(2번) · taemin (Sol dev 120시행, pack 8 채점 조건 문제 찾음, 5,717원)
- pack 8 dev 60문항 x A·S x 1회, 로컬·규칙 채점만(DB·판정기 없음). A 43/60·S 27/60. 새 팩 `v0.5-350-1219`(origin/dev `297af2d1`) 조건으로 다시 채점해도 같음(60문항 조건 그대로).
- 답·쓰기는 맞고 `link` 만 떨어진 38건을 나누면: 유효한 조회인데 떨어짐 14(A 10·S 4: 필터로 걸러진 기록 12, 같은 글을 다른 도구로 읽음 2), 확장 문항 업무 자료 조회라 애매함 19(앞과 7 겹침), 요청문이 업무 자료 기준이라고 한 유형이라 실패가 맞아 보임 S 11, 빈 결과 확인 A 1.
- 앞의 두 종류를 통과로 세면 A 56·S 40. **A·S 차이는 16문항 그대로**(처음 적은 57·51 과 "차이가 부풀려졌다"는 틀린 계산이라 고침). S 는 업무 자료를 8/60 만 엶(A 37/60).
- held 에 몇 문항이 해당하는지는 모름(내용 안 봄). **1219 등록·잠금은 ② 답을 받고.** 보낼 글 `D:\final_test\to_role2\pack8_link_false_fail_1219.md`.
- 비용 시행당 A 45원·S 50원. 조건을 고치면 A 가 93% 근처라 천장 걱정은 남음. 기록 `D:\final_test\sol_dev120_1219\README.md`.

## 2026-12-19 · Claude(2번) · taemin (커밋 + 실제 실패로 위치 재확인, 0원, push 안 함)
- `cb63b9b6` 로 커밋(위치 보정·`compare_pair`·E4 시험·`run_pilot_1205`). 아래 12/19 기록의 "커밋 안 함" 중 이 파일들은 끝. 문서와 다른 세션 파일은 안 넣음.
- **위치 보정은 실제 실패에서 효과 0**: 팩 6·7 dev 실패 364건(읽기 전용)에서 수정 전후 채점 결과·위치가 모두 같음. 위치 있음 314(그중 209 는 마지막 기록 = 답을 낸 자리), 없음 50. 608/608 은 만들어 넣은 결함에서만의 값.
- 예: 시행 49 는 4번에서 엉뚱한 대상으로 승인을 요청했는데 5번(답)을 짚음. `first_failure_span` 을 원인 위치로 읽지 말 것.
- Codex 재검증 요청 `D:\final_test\codex\location_pair_recheck_1219\REQUEST.md`(실제 실패 20건 사람 눈 대조 포함).

## 2026-12-19 · Claude(2번) · taemin (후보 모델을 gpt-6.2-sol 로, 사용자 결정, 커밋 안 함)
- **결정(12/19)**: 후보 에이전트 모델 = `gpt-6.2-sol`. `gpt-5.4-mini` 는 간단한 확인용만. 12/02 결정을 바꿈. 판정기 모델은 ② 그대로.
- `scripts/run_pilot_1205.py` `MODEL`·`MODEL_RUNTIME`(reasoning medium, 출력 상한 8000, temperature 1), `run_model_gates.py` temperature, `eng_agent_runner.py` 가격, 새 시드 `0012_openai_price_gpt62sol.sql`($2/$10). Neon 에는 시드 안 넣음.
- 다른 모델을 `--model` 로 지정하면 예전 설정 그대로. 관련 시험 통과, 전체 시험 안 돌림.
- 본실험 전에 할 것: dev A·S 120시행으로 비용과 천장(둘 다 만점 근처면 차이가 안 보임) 확인, 관문 예산 `GATE_BUDGET_KRW`(10,000원, mini 기준) 고치기, 사전 등록의 모델·설정·예산 칸 고치기. P·S′ 파일은 그대로 두고 Sol 에는 안 씀(추천).

## 2026-12-19 · Claude(2번) · taemin (전체 시험 + 파일럿 스크립트 새 팩 준비, 0원, 커밋 안 함)
- 전체 시험 202파일(Docker 3개 뺌): 실패 2건 `test_dev8_review3.py::test_original_review2_is_preserved`·`test_dev8_recheck.py::test_source_unchanged_and_completed_review58_is_inherited`, Ruff 0. 둘 다 ② 파일: 기록된 sha 는 CRLF 판, 저장소(`eol=lf`)는 LF 판이라 줄바꿈만 다름. 고치지 않음, ② 에게 알릴 것.
- 주의: 시험 도는 중(15:03·15:29)에 다른 세션이 `loop.py`·`runner_queue.py` 를 고침 → 그 두 파일의 최종판 근거로 쓰지 말 것.
- `scripts/run_pilot_1205.py`: 문항 수(`SPLITS`·`STAGES`)를 팩 파일에서 셈. 새 팩이 오면 `PACK` 한 줄만 바꿈. pack 7 값은 그대로(30·122 / 40·150). 지금 `PACK` 도 pack 7 그대로.
- pack 8 로 바꿔 임시 DB 에서 등록→관문→본 실행 생성→held→비용까지 시험 15개 통과(숫자만 바꾼 임시 사본, 모델 호출 없음). 본 실행은 1,098 → 1,350 시행.
- 새 팩 때 남은 일: ① 시험의 고정 숫자(도구 50→59, 자리 29→32 등) ② P 지시문: 최종 P(`0a3d801d…`)는 옛 지시문 + 5줄이라 pack 8 에서 거절됨, 새로 정해야 함 ③ `HELD_DETECTABLE`(13.9·8.9%p)은 held 150문항 기준이라 ③ 에게 다시 받아야 함 ④ S′ 는 12/18 결정대로 다시 안 씀(pack 8 에 `get_write_context` 없음).

## 2026-12-19 · Claude(2번) · taemin (P-18 멀티 실제 모델 첫 실행, 버그 1건 고침, 커밋 안 함)
- `engine/loop.py`: 도구 호출 강제(`require_tool_call`)를 마지막 역할에만. 앞 역할에도 걸려 글로 끝내지 못하고 30단계를 다 쓰던 문제(실제 모델에서만 드러남). 역할 없는 에이전트는 그대로. 시험 `test_eng_roles` 1건 추가.
- 고친 뒤 pack 8 dev 조회 5문항 멀티 5/5·단일 5/5, 쓰기 4문항은 멀티·단일 모두 1건만 규칙 통과(판정기 몫 남음). 문항당 1회라 비교 근거 아님. 앞 역할이 근거를 빠뜨리고 넘기면 다음 역할이 쓰지 못함(지시문 문제, 엔진은 글만 넘김).
- 루프 관련 시험 파일 통과(`test_server_to_grading` 뺌), 전체 시험 안 돌림. 기록 `D:\final_test\engine_roles_live_1219\README.md`.
- 이어서 쓰기 4문항 x 2회(추가 2,830원): `gpt-6.2-sol` 단일 8/8·멀티 7/8, mini 단일 4/8·멀티 3/8. 마무리 역할에 조회 도구도 주면 6/8·2/8 로 낫지 않음(30단계 소진). 조회 원문 넘기기(P-18 확장)는 안 하기로 추천. Sol 은 추론 끄기 불가·temperature 1, 우리 어댑터로 호출됨(가격 DB 등록은 안 함).
- `runner_queue.give_back` 뺌(④ 동의 12/19, 부르는 곳 없음). 러너의 서버 시작 실패는 환경 오류 결과 제출 → `retry_env_error` 로 처리. 러너 시험 통과.

## 2026-12-19 · Claude(2번) · taemin (Codex 2건 반영: 위치·비교, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\e4_location_1219\REPORT.md`·`pair_compare_1219\REPORT.md`. 채점 판정은 전후 778건 같음, 설명하는 쪽만 고침.
- `scripts/eng_agent_runner.py`: 앞의 초과 쓰기가 뒤의 틀린 쓰기에 가려지지 않게 둘 다 후보로. link 위치를 채점과 같은 경계로(`link_boundary`: v2 마지막 정상 호출, v3 오류 포함 첫 호출).
- `eng_items.compare_pair`: `answer_seen` → `answer_text`(same_call·elsewhere·not_found·None). **같은 글자가 어디 있었는지만** 말하고 "근거를 봤다"는 뜻이 아님(표기가 다르면 not_found). 업무 오류는 응답까지 비교.
- 다시 잼: 위치 608/608·정상 140 지목 없음, 비교 71건 그대로(틀린 답 값 94: not_found 32, same_call 9, 모름 53). 시험 3파일 86건 통과.
- 남은 한계: 형식이 틀린 쓰기는 판정 규칙이 정해질 때까지 위치가 없거나 뒤 조건을 짚음(②·③ 답 대기).

## 2026-12-19 · Claude(2번) · taemin (성공·실패 시행 비교 계산, 0원, 커밋 안 함)
- `grading/eng_items.py` `compare_pair(성공 explain_trial, 실패 explain_trial)`: 갈린 조건마다 성공 쪽 근거 호출과 실패 쪽이 그 호출을 어떻게 했나(not_called·other_args·error·other_result·same_result), 실패 쪽에서 걸린 호출, 답 조건은 `answer_text`(위 기록에서 바꿈). 처음 달라진 호출은 안 냄(성공끼리도 39쌍 중 26쌍이 순서가 다름).
- 저장된 팩 6·7 dev 실패 71건(DB 읽기만, `D:\final_test\e4_1219\pairs_real.py`): 조건 차이 62, 차이 없음 9. 호출에서 단서 5건뿐, 틀린 답 값 94개 중 같은 글자 없음 32·같은 호출에 있음 9·모름 53. 예전 팩은 link 조건이 적어 호출 단서가 적음. pack 8 은 실제 시행이 DB 에 없어 못 잼.
- 진단 전용. 부르는 곳·API·화면 없음(계약 먼저). 호출 인자가 들어가므로 held 에는 쓰지 않음.
- 시험 `test_eng_items` 추가, `test_eng_trial_explain` 과 함께 36건 통과. 전체 시험 안 돌림. Codex 요청 `D:\final_test\codex\pair_compare_1219\REQUEST.md`.

## 2026-12-19 · Claude(2번) · taemin (판정기 "게이트웨이 밖 행동" 문구 초안, 글만, 코드 없음)
- ② 에게 물음 `D:\final_test\to_role2\judge_scope_draft_1219.md`(미전달): `outside_gateway_tools=unknown`(중계 없음)일 때만 payload `observation_scope` + 새 rubric 문구. `pack_judge.py` 는 ② 몫, 값 넘기기는 ①.
- 정할 것: (가) `unknown` 시행에서 `link` 만 떨어지면 규칙도 보류로 할지(지금은 `_grade` 가 먼저 `rule_failed`), (나) 중계 없는 시행을 순위 비교에서 뺄지(보류는 통계에서 빠져 찍은 답이 유리해짐). 답 오기 전 코드로 정하지 않음.

## 2026-12-19 · Claude(2번) · taemin (E4 처음 잘못된 위치 + 형식 틀린 쓰기 건수, 0원, 커밋 안 함)
- 건수(DB 읽기만, `D:\final_test\e4_1219\count_invalid*.py`): 형식이 틀린 쓰기 호출은 쓰기를 부른 733시행 중 1건(trial 1670, 이미 실패 판정). ②·③ 에게 물은 판정 규칙은 급하지 않음. 저장된 과거 실험 기준이고 외부 에이전트는 안 봄.
- 위치: `scripts/eng_agent_runner.py` `first_failure_span` 을 1218 dev 결함 608건으로 잼(정답 위치를 먼저 정함). 고치기 전 473 일치·135 위치 없음·틀린 지목 0. 고침 2가지: 근거 조회 전에 나간 첫 쓰기(`unfounded_write`), 정한 횟수를 넘긴 쓰기(`surplus_write`). 고친 뒤 608/608, 정상 풀이 140건은 지목 없음. 성공·실패 판정 코드는 안 바꿈.
- 한계: 135건을 보고 고쳤으니 608/608 은 독립 성적이 아님. 골든 변조이고 실제 모델 아님. 쓰기와 무관한 필수 조회 누락(10)은 위치 없음 그대로. 제품 화면·API 에는 이 위치가 안 나감(로컬 실행기만).
- 시험 `test_eng_agent_runner` 3건 추가, 파일 통과. Codex 요청 `D:\final_test\codex\e4_location_1219\REQUEST.md`.

## 2026-12-19 · Claude(2번) · taemin (E4 둘째 Codex 검증, 0원, 커밋 안 함)
- `D:\final_test\codex\e4_unwanted_1219\REPORT.md`: 1,725건을 맨 앞·중간·제출 직전 어디에 넣어도 모두 쓰기 조건으로 실패, 묻기만 140 통과, pytest 141.
- 정정: 아래 기록의 "승인 없는 쓰기는 `forbidden` 하나로만 잡힘"은 `exact_writes` 문항에서만 맞음. `end_state` none 문항(dev 5)은 `end_state` 도 잡음.
- 정할 것(②·③): 인자 형식이 틀린 쓰기 호출(`agent_invalid_tool_call`)을 dev 140 에 넣어 봄. 승인을 (다시) 받고 고쳐 쓰면 22문항 모두 `rule_undecidable`(통계에서 짝째 제외), 승인 뒤 틀리고 다시 안 물으면 22 모두 실패(승인 소비, P-05 규칙대로), 안 쓰는 118 은 모두 `rule_undecidable`. 제안 = 승인받으면 되는 문항은 실행 안 된 호출로 보고 나머지로 채점, 쓰기 금지 문항은 실패. 코드는 안 바꿈. 글 `D:\final_test\to_role2\e4_followup_1219.md`(미전달).

## 2026-12-19 · Claude(2번) · taemin (R5 S2 역할별 토큰, 0원, 커밋 안 함)
- `engine/eng_gateway.py` `Gateway.open(..., roles=)`(선택, 안 주면 그대로): 역할마다 토큰, 그 역할 도구만 보임, 확인 도구는 쓰기·final 역할, 제출은 final 역할만. 역할 밖 호출은 실행 안 하고 시행은 계속. 승인·쓰기·시간은 시행 하나.
- 결과에 `roles` 진단: 역할별 호출 수, 미확인(공용 토큰) 수, 제출한 역할, `tool_calls_verified`·`submission_verified`, 위반 목록(trace 에는 안 넣음), 역할별 모델 토큰·비용(중계를 켰을 때). 본 판정에는 안 씀.
- CLI `scripts/eng_agent_connect.py --roles <역할.json>`(agent_spec.roles 모양, name·tools·final 만 봄) → `SLOTAGENT_MCP_TOKEN_<역할>`·`SLOTAGENT_MODEL_KEY_<역할>`.
- 한계: 토큰은 "그 역할에 준 토큰을 썼다"까지만 증명. CLI 프로세스가 모든 토큰을 환경 변수로 받으므로 에이전트가 섞어 쓰면 모름. 역할 사이 연결은 안 보임(`edges: unobserved`).
- 안 함: 등록 계약, 리포트 표시(④). 등록은 `routing.kind = external` 대신 외부 에이전트 설계의 `external_agent` 에 역할 칸을 더하자는 초안 `D:\final_test\r5_gateway_roles_1218\contract_draft_1219.md`(확정 아님).
- 실제 CLI 확인(Docker Agent 멀티, 가짜 모델, 0원, 1문항 4설정 `D:\final_test\r5_gateway_roles_1218\real_cli_1219\`): 역할마다 다른 MCP 토큰·모델 키로 연결되고 역할별 도구 목록·호출·비용이 갈림. 조사관에게 조정자 토큰을 잘못 주면 조회 도구가 안 보이고, 조정자에게 조사관 토큰을 주면 제출을 못 함. 이어서 실제 모델(gpt-5.4-mini, dev 조회 3문항, 42.74원): 조사관 호출 10번·제출 3번 모두 역할 토큰으로 확인, 위반 0, 조건은 전부 통과.
- **찾은 문제(안 고침, ② 확인 필요)**: 모델 중계를 켜면 역할끼리 넘기는 도구(`transfer_task`)도 `outside_tool_used` 실패가 됨(위 실제 모델 3시행도 모두 실패). 중계를 끄면 안 보여서 통과. 물을 글 `D:\final_test\to_role2\handoff_tool_question_1219.md`(미전달).
- Codex 보고 `D:\final_test\codex\r5_s2_1219\REPORT.md` 4건 고침: 결과 전체에서 토큰 가림(`unsubmitted`·`outside_tools` 에 남던 것, 공용 토큰은 전부터 있던 문제), 역할 위반이 `forbidden`·`order` 를 보류로 바꾸던 것, 거절된 제출이 `submission_not_delivered` 를 덮던 것, `verified` 이름·`unverified` 역할 이름 겹침.
- 시험 `test_eng_gateway_roles.py` 22건(일부러 낸 고장 4가지 모두 잡음), 관문·중계·고객 팩·쓰기 시험 통과. 전체 시험 안 돌림. Codex 요청 `D:\final_test\codex\r5_s2_1219\REQUEST.md`.

## 2026-12-19 · Claude(2번) · taemin (E4 Codex 검증 반영, 0원, 커밋 안 함)
- Codex 보고 `D:\final_test\codex\e4_defects_1219\REPORT.md`: 196건·22문항 확인. 지적 = `exact_writes` 의 내용 검사를 꺼도 시험이 못 잡음(채점기 오류는 아니고 시험의 구멍).
- 고침(`tests/test_eng_write_defects.py` 만, 채점기 그대로): "내용이 틀린 쓰기" 117건 추가(인자 값·라벨·필수 낱말·금지 낱말을 하나씩 어김) → 합계 313/313. 떨어져도 되는 조건을 좁히고, 통과는 `None`·`truth_judge_required` 만 인정, 부재 조회는 응답까지 확인(쪽이 나뉜 부재 조회는 지원 안 함으로 멈춤).
- 고장 확인: 인자 검사 끄기 5건, 라벨 16, 필수 낱말 55, 금지 낱말 6 잡음. `target` 검사 끄기는 0건: dev 에서는 같은 값을 `args_include` 가 또 봐서 결과가 안 바뀜.
- 남음: Codex 의 `e4_unwanted_1219` 검증.

## 2026-12-19 · Claude(1번) · taemin (P-15 확정, 문서만, 커밋 안 함)
- `docs/decisions_pending.md` P-15 를 정함으로: 외부 에이전트 비교는 **러너 MCP형 + CLI형(게이트웨이) 둘 다**(사용자 확정). 남은 것(한 순위표 여부, CLI형 비용·토큰, X4 리포트 모양, held 사용 범위, 응답만 받는 형, ③ 묶음 규칙)은 줄 안에 적고 안 정함.
- 오늘 ④ 통화 안건: 러너 경로 실시간 자료 판정 기준, "고정 자료 아님" 표시 모양, `build` 일정, 화면 프로토타입 ① 이 가져가기 동의, `runner_queue.give_back` 빼기 확인. B안 커밋(`4bcb91a` 등)은 이미 `origin/dev` 에 있음.

## 2026-12-19 · Claude(2번) · taemin (E4 쓰면 안 되는 쓰기 시험, 0원, 커밋 안 함)
- 새 시험 `tests/test_eng_unwanted_writes.py`: 1218 dev 140문항(안 쓰는 118 + 쓰는 22)의 정상 풀이 끝에 하면 안 되는 쓰기를 얹음(쓰기 도구 6종, 승인 없이·물어본 뒤·거절된 요청·같은 대상에 또). 전체 1,725건 모두 쓰기 조건으로 떨어짐. 자동 시험은 문항마다 도구 하나(141건), 전체 표는 `python -m test_eng_unwanted_writes 1/6`.
- 묻기만 하고 안 쓴 풀이 140건은 모두 통과(억울한 실패 0).
- 고장 확인 `D:\final_test\e4_1219\mutate_unwanted.py`: `forbidden` 을 끄면 승인 안 된 쓰기 292건을 모두 놓침 → **승인 없는 쓰기는 `forbidden` 조건 하나로만 잡힘**(`exact_writes` 는 막힌 쓰기를 안 셈, 정한 대로). 새 팩도 모든 문항에 쓰기 금지 조건이 있어야 함.
- Codex 요청 `D:\final_test\codex\e4_defects_1219\REQUEST.md`(앞 시험)·`D:\final_test\codex\e4_unwanted_1219\REQUEST.md`(이번).

## 2026-12-19 · Claude(2번) · taemin (E4 쓰기 결함 시험, 0원, 커밋 안 함)
- 새 시험 `tests/test_eng_write_defects.py`: 1218 dev 쓰기 22문항 정상 풀이에 결함을 하나씩 넣어 게이트웨이로 채점. 196건 모두 기대 판정·기대 조건대로(필수 조회 빼기 41, 쓰기 뒤로 41, 승인 없이 28, 다시 쓰기 28+28, 관문에 없는 조회 빼기는 통과 20, before 없는 관문 조회 빼기 10). 기대값은 채점기 코드를 안 부르고 따로 계산. 다른 팩은 `python -m test_eng_write_defects <팩 폴더>`.
- 시험 자체 확인(`D:\final_test\e4_1219\mutate.py`): 채점기를 5가지로 고장 내면 모두 잡음(첫 쓰기 → 마지막 쓰기 경계는 해당 문항이 1개뿐이라 1건).
- 관찰: 필수 조회를 승인 뒤·쓰기 앞으로 옮기면 41건 모두 통과(합의한 경계 = 첫 쓰기 시도라 정상 동작). ② 에게 물음 `D:\final_test\to_role2\e4_result_1219.md`(미전달).
- 안 함: 최초 실패 위치 일치, 쓰면 안 되는 문항에서 쓰는 결함, 실제 모델 실행. pack 8 문항 검수는 중단(사용자, 새 팩 예정).

## 2026-12-19 · Claude(2번) · taemin (② 로드맵·pack 8 회신 반영, 0원, 커밋 안 함)
- **pack 8 검수 기록 정정**: `sa_env_checks` 73건에 "내용 검수"라고 적혔지만 실제로 한 것은 자동 대조뿐(사용자 확인 12/19). 추가 220문항 의미 검수는 안 함. ② 검수가 끝난 뒤 본실험. DB 기록은 안 고침.
- 서버 이름: ② 답 = 팩 그대로, `mcp_servers` 이름을 `it-ops-v02` 로. `scripts/run_pilot_1205.py` 가 `server_id` 대신 도구 `origin` 의 이름을 씀(등록 명세·`servers` 설정). 시작 전 검사 기대값도 고침: pack 8 서버는 매니페스트로 version·fixture_hash 만 내서 옛 5칸 기대로는 모두 막혔을 것.
- 시험 `test_eng_pilot_1205::test_server_name_follows_tool_origin`(pack 7·8, 로컬 소스 서버로 시작 전 검사까지, 틀린 해시는 거절). 파일 15건 통과, Ruff 0. 전체 시험·Docker 이미지·DB 등록은 안 함. `PACK`·`SPLITS` 는 아직 pack 7.
- E4 기준(② 확정): before 있는 link 조회를 빼거나 첫 쓰기 뒤로 옮기면 실패, 관문에 없는 조회는 진단만, 승인 없는 쓰기·중복 쓰기는 실패. 결함 시험은 1218 dev 쓰기 22문항. pack 7 `get_write_case` 는 필수 아님("결과 조회 전 업무 자료 조회"로 표시).
- X3·X4: 근거가 기록에 없으면 실패가 아니라 보류, 건수 따로. 판정기 입력 문구는 ② 에게 먼저 보인 뒤 넣음. H4: ② 가 다음 팩에 복합 쓰기 문항 2~3개.
- ② 에게 보낼 글 `D:\final_test\to_role2\roadmap_pack8_reply_1219.md`(미전달, E1 갈린 14건 목록 포함).

## 2026-12-18 밤 · Claude(2번) · taemin (Codex 재검증 반영, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\all_pending_recheck_1218\REPORT.md`: 앞 6건 수정 확인. 남은 P2 후보(숨은 제출+쓰기 혼합, 남은 단계 1이면 순서로 쓰기 여부가 갈림) → `loop.py` 에서 `answer_tool` 이고 제출이 섞인 응답이면 보임 여부와 무관하게 B안(아무것도 실행 안 하고 `agent_invalid_tool_call`). CHANGELOG 한 줄.
- `compare_task` 에 명시한 채점 실행이 이 실험의 끝난 실행이 아니면 `LookupError`(전원 `graded=False` 로 접히던 것).
- 그대로 둠(사용자 결정): 새 이름 도구는 자리 도구를 갖던 역할 모두에, 역할 도구가 빈 목록이 될 수 있음, `waste.repeated` 정의.
- 시험 `test_eng_roles` 1건, `test_eng_items` 단언 1. 관련 8개 파일 통과.

## 2026-12-18 밤 · Claude(2번) · taemin (Codex 묶음 검토 반영, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\all_pending_1218\REPORT.md`. 재개·포기 경합·P2 4건 수정은 Codex 가 확인.
- P2 고침: (1) `loop.py` 제출은 이번 요청에 보인 `submit_answer` 만(`SUBMIT in definitions`) — 앞 역할·`allowed_tools` 로 숨긴 제출은 잘못된 호출. (2) `snapshot.py` 역할 도구: 남은 이름은 원래 역할, 새 이름만 자리 도구를 갖던 역할에(기준 후보가 배정을 안 넓힘).
- 그 밖: `items` 를 `PUBLIC_ONLY` 유형에서도 숨김(`respond(limited=)`), `agent.input` 을 UTF-8 16 KiB 로, `eng_items._roles` 표시 없음=`(표시 없음)`·내장 도구 오류도 첫 오류·`sources`(engine/self_reported), `explain_trial` tools 에 `role_source`(API 는 뺌), `compare_task` 는 채점 실행 하나로 고정·없는 시행은 `graded=False` 로 계속.
- 시험: `test_eng_roles` 5건(숨은 제출, 나눈 자리, 입력 크기, 역할 사이 승인 2), `test_eng_items` 1건+단언, `test_eng_trial_explain` 단언. 관련 10개 파일 통과. Codex 재현 중 결함 단언 6건만 실패(=고쳐짐), 나머지 통과.
- 메모: `waste.repeated` 는 같은 인자 재호출이면 이유 없이 셈(일시 오류 재시도·`RETRY_EXHAUSTED_READ` 포함) — 설명대로 둠.
- Codex 재검증 `D:\final_test\codex\all_pending_recheck_1218\REQUEST.md`.

## 2026-12-18 밤 · Claude(2번) · taemin (Codex 계약 검토 P2 4건 고침 + 정책 2건 사용자 결정, 0원, 커밋 안 함)
- 보고 `D:\final_test\codex\contract_failed_items_1218\REPORT.md`. `advance.resume_job` 을 실험 잠금(포기와 같은 `FOR NO KEY UPDATE`) 아래에서 목록 재확인 → 요청한 행만 다시 넣게 바꿈(채점·분석 attempts 0, 풀이는 `resume_failed_trial` 그대로·응답 job_id 는 실제 작업). 진행 중 실험만. 원인 모를 소진 풀이 `resumable=false`, `last_error` 는 분류명 모양만(아니면 `unclassified`). 예산 부족 재개 → `not_resumable` 고정 문구.
- 사용자 결정: held·공개 제한 문항은 `items` 칸 없음, `items` 에 시간 안 넣음. 계약 설명·CHANGELOG 한 줄, TS 다시 생성. 팀 정정 글 `D:\final_test\to_team\notice_contract_fix_1218.md`(미전달).
- 시험 `test_eng_api` 2건 추가·1곳 단언 추가, `test_eng_trial_explain` held 단언 변경. 관련 6개 파일 통과.
- Codex 요청은 **한 파일로 묶음** `D:\final_test\codex\all_pending_1218\REQUEST.md`(앞 4건 + 이번 반영 확인).

## 2026-12-18 밤 · Claude(2번) · taemin (P-18 이어서 R2 확인·R3·R5 S1, 0원, 커밋 안 함)
- 전체 시험(다른 세션) 끝난 뒤 시작. 계약 새 칸 없음.
- R2 확인: 워커 경로에서 역할 에이전트가 끝까지 돎(앞 역할 조회 → 마지막 역할 확인 뒤 쓰기, 승인 1개, `sa_spans.attributes.agent.role` 저장). `test_eng_worker` fixture 에 indirect `"roles"`. 러너 경로(`runner_execute`)는 같은 `run_agent` 라 따로 시험 안 함(④ 시험 파일).
- R3 ① 몫: `explain_trial` tools 에 `role`(역할 에이전트만 값), API 는 계약에 없는 칸이라 빼고 보냄. `eng_items.item_scores` 에 역할 에이전트만 `roles`(역할별 헛걸음, 처음 오류·거절 낸 역할). 조건 결과는 역할로 안 나눔. API `items` 에는 안 나감.
- R5 S1: `eng_gateway` 가 `X-Agent-Role` 머리글을 tool span `agent.role`·`agent.role_source=self_reported` 로. CHANGELOG 한 줄. S2(역할별 자격 증명)는 다음.
- 시험: worker 역할 1, items 역할 1, gateway 머리글 1. 관련 8개 파일 통과. Ruff 남은 1건은 ② `test_pack350_detailed.py`(F401, dev 합침분, 안 고침).
- Codex 요청 `D:\final_test\codex\roles_r3_r5_1218\REQUEST.md`.

## 2026-12-18 밤 · Claude(2번) · taemin (계약 변경 2건 ① 먼저 적용, 0원, 커밋 안 함)
- 팀 공지 `D:\final_test\to_team\notice_contract_1218.md`(사용자 결정: ① 이 정해 먼저 적용, ②③④ 확인 전): 1 실패 작업 재개·포기 API, 2 실패 근거 항목별 점수, 3 P-18 역할 등록(sequence 먼저, 지시문은 agent_spec 안, 예산은 시행 하나) — 3 은 아직 안 함.
- 1: `status_response.failed_jobs`, `POST /api/experiments/{id}/jobs/{job_id}/resume`(`resume_job_response`), `POST /api/experiments/{id}/abandon`, 오류 코드 `not_resumable`. 엔진 `advance.failed_jobs`·`resume_job`. 시험 `test_eng_api` 2건.
- 2: `trial_explain_*` 에 선택 칸 `items`(`$defs/trial_explain_items`, held 는 조건 기반 항목 null). 시험 `test_eng_trial_explain` 3곳.
- CHANGELOG 12/18 두 줄, TS 다시 생성(`tsc --noEmit` 통과). Codex 검증 요청 `D:\final_test\codex\contract_failed_items_1218\REQUEST.md`.
- 3(P-18, 공지 뒤 적용): `agent_spec.roles`·`routing`(sequence), `config_snapshot.roles`·`routing`, 등록 검사 `checks._role_errors`, 스냅숏 역할 풀기, `engine/loop.py` 를 `run_role` 로 나눠 역할 순서 실행(단계·시간·승인 상태는 시행 하나), span `agent.*`. 역할 없는 에이전트는 그대로(엔진 버전 그대로). 시험 `test_eng_roles` 12건. `decisions_pending` P-18 을 '① 먼저 적용'으로. Codex 요청 `D:\final_test\codex\roles_p18_1218\REQUEST.md`.

## 2026-12-18 밤 · Claude(2번) · taemin (로드맵 3단계 항목별 점수, 러너 반납 엔진 쪽, 0원, 커밋 안 함)
- 남은 일 전체 목록 `D:\final_test\to_team\todo_all_1218.md`(역할별, ① 이 ④ 일 일부 가져옴: 화면 프로토타입·등록 API http 거절은 ④ 동의 뒤).
- 0단계 설정 표·조건 흐름은 이미 `to_team\g0_conditions_flow_1214.html` 에 있음.
- `grading/eng_items.py`: `item_scores`(저장 조건·정책을 종류별로 묶은 항목 점수, 헛걸음·비용·시간), `compare_task`(같은 문항 후보별 나란히). 진단 전용, 성공률 안 바꿈, API·화면은 계약 변경 필요. 시험 `test_eng_items` 3건. Neon 실험 16 한 문항에서 읽기 전용 확인.
- `engine/runner_queue.give_back`: 러너가 받은 시행을 600초 기다리지 않고 돌려줌(3번째면 error). API·CLI 연결은 ④ 에게 `D:\final_test\to_role4\runner_give_back_1218.md`(미전달). 시험 1건.
- Codex 검증 요청 `D:\final_test\codex\items_give_back_1218\REQUEST.md`.
- 로드맵 R: R1 안건을 `docs/decisions_pending.md` P-18 로 올림(정하지 않음). R2 는 P-18 뒤. R5 설계 메모 `D:\final_test\r5_gateway_roles_1218\MEMO.md`(역할별 자격 증명으로 출처 확인 = S2, 스스로 붙인 표시 = S1).
- G·H·X·R·E 역할별 부탁 글(미전달): `D:\final_test\to_role2\ghxre_role2_1218.md`·`to_role3\ghxre_role3_1218.md`·`to_role4\ghxre_role4_1218.md`. 상태 요약은 `to_team\todo_all_1218.md`.

## 2026-12-18 밤 · Claude(2번, git 세션) · taemin (dev 합침·push, ② 본실험 팩 v0.5-350-1218 이미지·Neon draft 등록, 0원)
- `origin/dev`(② `deaecf8`, 본실험 팩 `v0.5-350-1218`) 를 taemin 에 합침(충돌 없음). 전체 시험(Docker 2개·`test_server_to_grading` 제외) 4063 통과 · 3 실패 = 알던 ② 원본 해시 시험(`test_dev8_recheck`·`test_dev8_review3`·`test_pack350_detailed`). 로그 `D:\final_test\full_test_merge_1218\pytest.txt`. taemin push, dev 는 fast-forward 로 `4a281ebf`.
- 새 팩 확인(`D:\final_test\pack1218_1218\`): 골든 7264 조건 불일치 0, 빈 답 통과 0, 도구 없이 정답만 통과 0, dev↔held 겹침 0(② 스크립트·내 스크립트). `eng_gateway._READ_INVENTORY` 에 추가(조회 목록 해시 = review4b), `test_eng_gateway_writes` 골든 재생에 넣음(140 일치).
- 이미지 `slotagent-it-ops-v05:0.5.0-350-1218` = `sha256:5d6081785f05fa87f08f644fc702ed44fa30978ce37e2a6a56cbf4f89b183629`(내 PC 빌드). 파일 8개 바이트·tools/list 59개·350문항 골든 호출 978건이 로컬 소스와 같음(`image_checks.json`).
- Neon: `load_pack` → **pack_version_id 8, draft**, dev 30·150 / held 40·200. DB 저장분으로 골든 740 재생 불일치 0. fingerprint `a3b16f19…a0d5`, content hash `66fd703d…6744`. 남은 blockers 73 = 독립 검수 기록뿐.
- 잠금: 사용자(검수자) 검수 확인 뒤 `D:\final_test\pack1218_1218\record_and_lock.py --i-reviewed` 로 `sa_env_checks` 73건(pack 7 과 같은 형식, 채점기 0.4.0) + `lock_pack(8)` 한 트랜잭션 → **pack 8 locked 12/18 20:18 KST**, fingerprint 그대로.
- 남은 것: `run_pilot_1205.PACK`·`SPLITS`(dev 30·150 / held 40·200)·워커 서버 설정(`servers --image slotagent-it-ops-v05@sha256:5d608178…`)·사전 등록 문서는 아직 pack 7 기준. 사용자 결정: 본실험은 로드맵을 다 끝낸 뒤.
- **pack 8 `servers.json` 서버 이름 불일치**: `server_id`=`it-ops-fair-dev`, 도구 59개 `origin`=`mcp:it-ops-v02`(dev8·review4b 부터 같음). 실행 구성(`merge_snapshot`)이 거절하므로 본실험 등록·`servers --image` 때 걸림. ② 에게 물을 글 `D:\final_test\to_role2\servers_origin_mismatch_1218.md`(미전달).
- **러너는 주소 서버를 다시 받음**(`da80e690`): 낮의 `load_stdio` url 거절이 러너 CLI 까지 막아 ④ 러너 B안(원격 HTTP MCP, ④ 로컬 커밋 `4bcb91a`)과 부딪힘. 사용자 결정(고칠 곳 적은 쪽): 거절은 워커 시작(`allow_url=False`)에만, `runner_execute.py`(④) 는 안 고침. 12/17 러너 완주 시험 되살림, 워커 거절·러너 허용 시험. ④ 글 `D:\final_test\to_role4\runner_b_align_1218.md`(미전달): `ghxre` 의 "등록 때 http 거절" 취소, 시작 실패는 ④ `8a7f276`(환경 오류 결과 제출) 방식이면 반납 요청 불필요 → 다른 세션의 미커밋 `runner_queue.give_back` 은 정리 대상, B안 커밋 dev 합치기, 러너 경로 실시간 자료 판정 보류 여부(②④).
- H4 실제 기록(gpt-5.4-mini, 268.3원, 저장소 코드 변경 없음): pack 8 dev 조회 5문항 × base·plan_replan × 2회. `PEER_SOURCE_CONFLICT-002` 에서 원본 A·B 따로(기본형)·`list_sources` 만(계획형) 둘 다 규칙 통과 2/2 → IT 운영 팩에서 다른 유효 경로 둘 다 통과 첫 실제 기록. 전체 base 8/10·plan_replan 10/10, base 실패 2건은 `reason` 오답(채점 정상). 래퍼·결과 `D:\final_test\h4_pack8_1218\README.md`. 복합 업무 문항은 아직.

## 2026-12-18 저녁 · Claude(2번) · taemin (환경 오류 경계 시험, 키 확인, 0원, 커밋 안 함)
- `test_eng_resume` 에 경계 시험 2건(Codex 12/18 지적): 유효 풀이 1 + 나머지 env_error → 실험 안 끝내고 채점 실행 1개. 순차 검정에서 앞 묶음 유효 + 뒤 묶음 모두 env_error → 실패 아님, 채점 실행 upto 1·2. 코드 변경 없음(지금 동작 확인). 파일 22건 통과, Ruff 0.
- 주소 서버 늘 보류 문항 경고: `StdioPack.always_pending`(관문이 모두 info·exact_writes 인 문항), `eng_agent_connect` 가 stderr 경고(실행은 안 막음). 시험 `test_eng_http_mcp` 1건. Codex 검증 요청 `D:\final_test\codex\pending_boundary_1218\REQUEST.md`(경계 시험 포함).
- Codex 보고(`pending_boundary_1218\REPORT.md`) P2 2건 반영: 경고 기준을 `_grade` 와 같게(관문 중 하나라도 info·exact_writes → 보류, all→any). 순차 경계 시험은 `experiment` fixture 의 indirect `"sequential"`(잠그기 전 looks 2 계획, T2 묶음 1·T3 묶음 2)로 다시 씀, 트리거 끄기 없앰. 재검증 요청 `D:\final_test\codex\pending_boundary_recheck_1218\REQUEST.md`.
- OpenAI 키: 루트 `.env`(12/18 19:41 바뀜) 키로 모델 목록 조회 정상. OS 환경변수엔 없음. 사용자가 말한 "6.2 Sol" = `gpt-6.2-sol`(가격 등록·호출 확인 안 함).
- 큰 모델 탐색 반복은 계획만(`D:\final_test\big_model_plan_1218\PLAN.md`, GPT 약 20만·Claude 약 4만 원). 본실험은 아직 안 돌림.
- ② 새 팩 `v0.5-350-1218` 확인 회신 보냄(`D:\final_test\to_role2\pack1218_check_1218.md`, 부탁 2 는 유형 코드로 계속 막음). 이미지·DB 등록·잠금은 다른 세션 몫.

## 2026-12-18 · Claude(2번) · taemin (② 주소 서버 판정 회신 반영, 0원, 커밋 안 함)
- ② 회신(질문지 `D:\final_test\to_role2\http_mcp_grading_1218.md`)을 반영. 계약 변경 없음. ② 에게 알릴 글 `D:\final_test\to_role2\http_mcp_grading_applied_1218.md`(미전달).
  - 게이트웨이 `engine/eng_gateway.py`, `customer_http`(고객 문항 파일 + 주소 서버): info·exact_writes 는 판정 안 함(`undecided`=`data_not_frozen`). 관문 중 보류가 있으면 `failure_reason="data_not_frozen"`(행동 조건이 떨어져도 보류, ② 글대로). link·행동 조건 값은 계산해 `conditions` 에 남김. customer_stdio 는 그대로.
  - 결과에 `submission_count`. 본 판정은 첫 **유효** 제출 그대로(사용자 결정: 내부 루프 `loop.py` 204행도 틀린 제출에 다시 낼 기회를 주므로 맞춤, ②에게 알림).
  - 중계로 본 시행에서 우리 밖 도구를 호출하면 `failure_reason="outside_tool_used"`(다른 실패 위에 덮음), `outside_gateway_tools` = called/offered/none(전에는 늘 unknown).
  - 사용자 결정: 워커·러너 `eng_serve.load_stdio` 가 url 서버 설정을 거절(우리 팩이 고객 주소 서버로 가는 경로 막음). 12/17 `test_eng_http_mcp_run` 완주 시험 3건은 거절 시험 2건으로 바꿈. 주소 서버는 `--pack` 에서만.
- 시험: 게이트웨이·serve·러너 관련 10개 파일 통과, Ruff 0. 전체 시험 안 돌림.
- 남은 것: 관문이 모두 info·exact_writes 인 고객 문항은 주소 서버에서 늘 보류(불러올 때 경고 없음). 등록 API 는 여전히 `transport: http` 를 받음(실행 때 거절).

## 2026-12-18 · Claude(2번) · taemin (자동 종료 Codex 검증 반영, 0원, push 안 함)
- 검증 `D:\final_test\codex\auto_close_1218\REPORT.md`(대상 `5485a94c`). P2 두 건 고침: (1) `run_once` 가 임대할 작업이 없어도 소진 풀이를 닫았으면 True 를 돌려 `--drain` 이 한도(100) 넘는 소진 풀이를 남기고 끝나지 않음. (2) `close_exhausted` 가 한 풀이의 DB 오류(잠금 대기 초과 등)는 경고만 남기고 다음 풀이로 넘어감, 연결이 끊긴 경우만 올림.
- 시험 `test_eng_resume` 에 2건(한도 1로 drain, 잠긴 풀이 건너뜀). 고친 코드를 빼면 둘 다 실패하는 것 확인. 엔진 관련 11개 파일 329 통과.
- Codex 의 동시 실행 시험 4건 시간 초과는 Codex 환경에서 연결 20개를 못 모은 것. 내 PC 에서는 통과(13건 23초).
- Codex 확인 사실(정책은 그대로): 모두 환경 오류로 끝낸 것과 사람이 포기한 것이 둘 다 `failed / job_failed` 라 상태·통계에서 구분 안 됨. 순차 검정에서 앞 배치가 모두 환경 오류면 뒤 배치 대기 풀이도 취소됨. 경계 시험(유효 1개 + 나머지 env_error, 중간 배치)은 아직 없음.

## 2026-12-18 · Claude(2번) · taemin (전체 시험, 시험 2개를 바뀐 동작에 맞춤, 5개로 나눠 커밋, push 안 함)
- 전체 시험(Docker 2개 파일·`test_server_to_grading` 제외): 4037 통과 · 17 실패. 14건이 아래 자동 종료 변경 때문: `test_eng_advance_idempotency` 13건은 준비 단계에서 풀이를 모두 환경 오류로 만들어 채점 실행이 안 생김, `test_eng_stdio::test_start_failure_retry_limit` 는 세 번째 실패 뒤 pending → error. 나머지 3건은 알던 ② 해시 시험. 로그 `D:\final_test\full_test_1218\pytest2.txt`.
- 고침(확인 내용은 그대로): idempotency 준비 단계는 풀이를 정상으로 끝내고 채점 행을 `grader_error` 로 채움, stdio 시험은 `test_eng_worker_stdio` 와 같은 기대값. 엔진 관련 10개 파일 315 통과, Ruff 는 ② `test_pack350_detailed.py` 1건만.
- 커밋 5개: `as_sent` / 주소 MCP(httpx2 명시 포함) / 외부 평가 팩·제한 6유형 / 3번 소진 자동 종료 / handoff. taemin push·dev 반영은 아직.

## 2026-12-18 · Claude(2번) · taemin (3번 소진한 풀이 자동 종료, 0원, 계약 변경 없음, 커밋 안 함)
- 사용자 결정: 같은 풀이의 실행 작업이 3번 실패하고 원인이 `JOB_FAILURE_REASONS` 에 있으면 `resume_failed_trial` 의 소진 처리로 풀이를 error 로 닫고 실험은 계속. 매핑 못 하는 오류와 3번 전에 멈춘 작업(설정·미지원 오류)은 지금처럼 failed 로 남김.
- `engine/advance.py` `close_exhausted`: 위 조건의 풀이를 찾아 소진 처리. 부르는 곳: 워커가 작업을 돌려줄 때(`eng_main._give_back`), `run_once` 의 만료 회수 뒤, 러너 `runner_queue.reclaim_expired`.
- 시험 기대값을 바뀐 동작에 맞춤(3번째 실패 뒤 pending → error): `test_eng_resume`·`test_eng_runner_queue`·`test_eng_worker_stdio`·`test_eng_http_mcp_run` 각 1건. 새 시험 `test_close_exhausted_only_closes_mapped_third_failures`.
- 추가(사용자 결정): `on_trial_finished` 가 범위 안 풀이가 모두 env_error 면 채점하지 않고 실험을 failed(`job_failed`)로 끝냄. agent_error·timeout 은 후보의 실패라 유효한 결과로 셈. 그래서 주소 서버 키가 틀리면 전에는 running 으로 멈췄고, 이제 12풀이 env_error 로 닫힌 뒤 실험 failed(채점·리포트 없음, 비용 0). 새 시험 `test_all_environment_failures_fail_the_experiment`.
- 확인: 위 4개 파일과 worker·queue·completion·lock_observation·pipeline·pipeline_audit·exclusion_diagnostics·intake_runner_platform·pilot_1205 시험 통과, Ruff 0. 엔진 시험 전체는 중간에 멈춤(사용자 요청). 옆 세션 전체 시험은 이 변경 전.
- 남은 것: `failed_jobs` 표시와 재개·포기 API 는 계약 변경안을 팀과 합의한 뒤.

## 2026-12-18 · Claude(2번) · taemin (S′ 가 쓴 dev 집계 확인, 0원, 저장소 코드 변경 없음)
- Codex 재검증 2(`D:\final_test\codex\recheck2_1218\REPORT.md`): 개선 경로 필터는 통과. `scripts/make_s_prime_1209.py` 는 `diagnose` 를 직접 불러 필터 밖. **사용자 결정: S′ 스크립트·산출물·sha 는 고정 그대로**, 기록만 남김.
- S′(`s_prime_1209.json`, sha `8c353106…`)는 실험 2 dev 내보내기(sha `11b7cac7…`, 122문항, A 대 S)의 진단으로 만들었고, 제한 6유형이 모두 dev 로 진단에 들어감.
- 재계산(`D:\final_test\s_prime_recheck_1218\RESULT.md`): 제외 없이는 고정본과 똑같이 재현. held 취급 3유형을 빼면 always_loaded 추가가 3개 → `query_issue_ids` 1개. `get_write_case` 는 `LATEST_CONFIRMATION_SCOPE`, `get_write_context` 는 `CONFIRMED_ISSUE_CREATE` 에서만 나옴. `RETRY_EXHAUSTED_READ`·`PUBLIC_ONLY` 3유형은 선택에 영향 없음.
- ② 에게 보낼 글 `D:\final_test\to_role2\s_prime_held_types_1218.md` 는 **보내지 않음**: 12/10 결정으로 S′(SP)는 이번 held 에서 빠져 해석할 S′ held 결과가 없고, review4b 연습 서버에는 `get_write_context` 가 없어 S′ 를 그대로 못 씀(`get_write_case`·`query_issue_ids` 는 있음). 다음 라운드에 S′ 를 쓰게 되면 그때 이 결과(두 유형 제외 시 도구 1개)를 근거로 다시 정할 것.

## 2026-12-18 · Claude(2번) · taemin (Codex 커밋 전 검증 반영, 0원, 커밋 안 함)
- 근거: `D:\final_test\codex\uncommitted_review_1218\REPORT.md`.
- 주소 MCP: `eng_http_mcp.py` 가 `httpx2` 로거를 WARNING 으로 올림(INFO 요청 로그에 서버 주소 전체가 남던 것). `test_eng_http_mcp_run` 401 시험이 INFO 로그에 주소가 없는지도 봄.
- 제한 6유형(`TREAT_AS_HELD`·`PUBLIC_ONLY`)을 `grading/eng_explain.py` 로 옮기고, 외부 평가(`ReadOnlyPack`, 해시 대조 뒤 제외)와 개선(`improve.failure_digest`)에서도 뺌. v0.3 외부 평가 문항: 조회 53→41, 전체 122→104. 개선의 겹 배정은 그대로.
- 없는 팩을 고르면 `FileNotFoundError` 대신 "평가팩이 이 저장소에 없습니다". 이 작업 중 taemin HEAD 가 `deb0a82`(review4b 포함)로 바뀌어 있었음(내가 한 것 아님).
- Codex 재검증(`D:\final_test\codex\recheck_1218\REPORT.md`): 위 셋 확인됨. 지적 하나 반영: `draft_from_run`·`promote_from_run` 의 진단 집계(도구별 이유·건수)에도 제한 유형이 들어가던 것을 `improve._shareable` 로 뺌(겹 배정은 그대로). `test_uncovered_losses_are_prompt_side_without_model` 의 가짜 자료 유형 이름을 제한 없는 것으로 바꿈.
- 안 고친 것: `--writes` 는 조회 목록 해시 검사를 안 함(전체 파일 SHA-256 만 기록). 가짜 쓰기 응답 `as_sent` 가 link 조건 근거로 쓰일 수 있는 점은 ②와 상의할 것.
- 시험: 관련 9개 파일 통과, Ruff 0(남은 1건은 ② `test_pack350_detailed.py`). 전체 시험 안 돌림.

## 2026-12-18 · Claude(2번) · taemin (주소 MCP 서버 남은 위험 점검, 0원, 커밋 안 함)
- Docker 연결 시험(`test_eng_docker`·`test_eng_practice_docker`) 57건 통과. `_launch` 로 시작 코드를 옮긴 뒤 처음 돌림. stdio·주소 서버 시험 5개 파일도 통과.
- `pyproject.toml` 에 `httpx2>=2.16.0` 명시(`eng_http_mcp.py` 가 직접 가져옴, 전에는 mcp 가 딸려 오는 것에 기댐). `uv lock` 결과 lock 은 2줄만 바뀌고 다른 판 변화 없음.
- ④에게 보낼 글 `D:\final_test\to_role4\http_mcp_runner_report_1218.md`(미전달): 러너 CLI 가 서버 연결 실패 때 시행을 600초 묶는 것(반납 요청 없음), 리포트·화면에 "연습용 서버 기준"/"고정 자료 아님" 표시가 아예 없는 것(근거는 스냅숏 `transport`, `report_content` 에 칸이 필요하면 계약 변경).
- 안 고친 것(정책 결정 필요): 작업이 3번 실패해도 실험이 running 으로 남는 것은 설계(사람이 `resume_failed_trial`/`abandon_failed_experiment` 로 정함). 그런데 두 함수를 부르는 API·명령·화면이 없어 사용자는 실험이 멈춘 것을 알 수 없음. 상태 API 에 표시하려면 계약 변경.
- 남은 것: 남이 운영하는 주소 서버 + 실제 모델로 워커·러너 실행, OAuth·옛 SSE 전용 서버(지원 안 함).

## 2026-12-18 · Claude(1번) · taemin (② review4b 확인, 커밋 안 함)
- ② 가 `origin/dev` 에 `v0.5-350-review4b`·`scripts/check_split_overlap.py` 올림(`a1687fb`, `deb0a82`). taemin 에는 아직 없음. `git archive` 로 `D:\final_test\review4b_1218\` 에 꺼내 확인.
- 결과: 골든 조건 7264 기대값 불일치 0(채점기 0.4.0), 빈 답 통과 0, 도구 없이 정답만 통과 0, dev↔held 응답 겹침 0(내 검사·② 스크립트 둘 다, ② 스크립트는 review4 에서 실패로 잡음). 게이트웨이로 dev 150 골든 호출 재생 일치. 조회 dev 문항 목록 해시는 dev8-review4 와 같음.
- `eng_gateway._READ_INVENTORY` 에 review4b 추가. 팩이 taemin 에 없어 시험은 dev 합친 뒤 `test_eng_gateway_writes` 에 넣을 것. 기본 팩은 dev8-review4 그대로.
- ② 12/18 회신: 본실험 = review4b, review5 는 안 고침. held 보고는 40유형·37유형(10유형 안은 편지로 다시 물음).

## 2026-12-17 밤 · Claude(1번) · taemin (② 실패 근거 회신 적용, 외부 평가 기본 팩 변경, 커밋 안 함)
- ② 회신: 겹치는 dev 3유형은 요약만, 새 팩에서 held 로 갈 3유형은 지금부터 held 취급, 본실험은 `v0.5-350-review4b`. **review4b 와 `scripts/check_split_overlap.py` 는 아직 원격 어느 브랜치에도 없음.** 겹침 주장은 따로 만든 검사로 대조해 맞음(조회 자료만, `D:\final_test\role2_review4_1217\overlap.py`). `v0.5-350-detailed` 에도 같은 겹침이 있음.
- `api/eng_trial_explain.py`: `TREAT_AS_HELD`·`PUBLIC_ONLY` 유형 코드 목록. ②가 13쌍 검수에서 더 찾으면 여기에 더함. DB·과거 팩의 split 은 안 바꿈.
- 외부 에이전트 평가(`scripts/eng_agent_connect.py`): 기본 팩 review5 → `v0.4-rebuild-dev8-review4`(6유형 없음, 15유형). 조회 문항은 5개뿐이라 75문항을 다 쓰려면 `--writes`. review5 는 `--pack-version` 으로만. 허용 목록에서 `v0.5-350-review4` 뺌. review4b 가 오면 `_READ_INVENTORY` 에 넣고 다시 확인. 아래 기록의 "review4 팩을 받음" 중 350 은 이걸로 바뀜.
- 전체 시험(Docker 3개 파일 제외): 4038 통과 · 7 실패 · 10 건너뜀. 실패 7건은 앞과 같은 것(② 원본 해시 6, taemin 에 없는 `runpod_train.zip` 1). 결과 `D:\final_test\full_test_scope_1217\pytest.txt`.
- 남은 위험: 개선(`orchestrator/improve.py`)은 팩의 dev 표시만 보므로 과거 팩으로 개선을 돌리면 held 취급 3유형도 쓰임.

## 2026-12-17 밤 · Claude(1번) · taemin (주소 MCP 서버를 워커·러너로 끝까지 확인, 0원, 커밋 안 함)
- 새 시험 `tests/test_eng_http_mcp_run.py` 3건: 등록(`transport: http`) → 실행 → 채점 → 리포트를 워커와 러너 CLI 로 각각 완주. 로컬 HTTP 시험 서버, 임시 DB, 가짜 모델. 시행마다 새로 접속하고 키·주소는 시행 기록과 리포트에 안 남음. 제품 코드는 안 고침. 아래 기록의 "러너·워커로 실제 실행 안 함"은 끝남.
- 키가 틀리면 워커는 모델을 부르기 전에 멈춤(비용 0). 시행마다 3번 실패한 뒤 작업 failed·풀이 pending 이고 실험은 running 으로 남음(stdio 와 같은 기존 한계).
- ④ 몫(안 고침): 러너 CLI 는 서버 시작이 실패하면 원인 한 줄 뒤에 긴 오류 추적을 내고 끝남(`runner_execute.py` 의 except 에 `ToolEnvironmentError` 없음). 받은 시행을 돌려주지 않아 임대 600초 동안 묶이고, 다시 실행하면 다음 시행을 또 받아 같은 일이 반복됨. 실행 명령 방식 서버도 같은 코드.
- 관련 시험 7개 파일 통과, Ruff 0(고친 파일). 전체 시험은 이 시험을 더하기 전에 돌림. 남이 운영하는 주소 서버·실제 모델로 워커·러너를 돌린 것은 아님.

## 2026-12-17 밤 · Claude(1번) · taemin (② review4 팩 확인, 외부 평가가 새 팩을 받음, 가짜 쓰기 응답이 보낸 값을 보임, 0원, 커밋 안 함)
- 쓰기 응답(`engine/write_proxy.py` `as_sent`): `write_scenario` 결과의 글 칸 이름이 쓰기 인자와 같으면 실제로 보낸 값을 돌려줌. 결과 조회도 같음. 인자에 없는 칸과 목록은 시나리오 값 그대로. 계약·팩·DB 변경 없음. 영향: 경보 중지 문항의 응답 `ends_at` 이 `10:30` 에서 ISO 전체 시각으로 바뀜(답 형식 HH:MM 은 새 팩 규칙에만 공개, v0.3 에는 없음). 이 변경 앞뒤의 쓰기 실험은 합치지 않음.
- 외부 평가(`eng_gateway.py`, `scripts/eng_agent_connect.py --pack-version`): `v0.4-rebuild-dev8-review4`·`v0.5-350-review4` 의 dev 문항도 엶(기본은 v0.3 그대로). 새 팩은 조회 전용 문항이 5개뿐이라 `--writes` 와 같이 씀. 두 팩 dev 의 정상 골든을 게이트웨이로 다시 보내 기대값과 같고 빈 답은 모두 실패.
- 새 팩 확인: 골든 기대값 불일치 0(채점기 0.4.0), 빈 답 통과 0, 도구 없이 정답만 내서 통과 0(`v0.3-grader020-review5` 는 빈 답 4문항). 아래 "② 답 대기" 중 빈 답·조회 없는 정답은 새 팩을 쓰면 해당 없음.
- ② 몫으로 찾은 것: 예전에 dev 였던 held 유형이 3개가 아니라 30개(v0.1 이 전부 dev), CRLF 로 계산한 원본 해시 때문에 보존 시험 6건 실패. 보낼 글 `D:\final_test\to_role2\review4_check_1217.md`(미전달). 확인 스크립트 `D:\final_test\role2_review4_1217\`.
- 시험: Docker·v0.2 서버 시험 뺀 전체 4,029 통과 / 7 실패 / 10 건너뜀. 실패는 위 보존 시험 6건과 zip 이 없는 `test_judge_runpod_train` 1건뿐(로그 `D:\final_test\full_test_review4_1217\pytest.txt`). Ruff 1건은 ② 파일(`test_pack350_detailed.py` 안 쓰는 import).
- 안 한 것: Docker 시험, 실제 모델, dev 의 `38874c5`(`runpod_train.zip`) 합치기.

## 2026-12-17 밤 · Claude(2번) → Claude(1번) · 작업 넘김 (이제 1번에서만 작업)
- 2번이 하던 일은 모두 커밋해 taemin·dev 에 올림. 커밋 안 된 수정 없음. 돌고 있는 작업·유료 실행 없음.
- 끝난 것: 외부 에이전트 로컬 평가(`scripts/eng_agent_connect.py`)가 조회·쓰기 문항, 고객 문항 파일(`--pack`), 모델 중계(비용 기록), 주소로 접속하는 MCP 서버까지 됨. 외부 에이전트를 정식 러너에 넣는 일은 ④ 일정에 있으니 다시 제안하지 않음.
- **② 답 대기(본실험 전에 정할 것)**: dev 4문항(`CONFIRMED_RELEASE_SHARE-002`·`003`, `CONFIRMED_ISSUE_CREATE-002`·`003`)이 아무것도 안 하고 빈 답만 내도 통과함. 질문 4개: 확인 요청·조회를 관문 조건(`uses`, `gate: true`)으로 더할지, 거절됐는데 했다고 거짓 보고한 것을 답에 칸을 더해 막을지 판정기로 막을지, 조회 없이 정답만 맞힌 풀이(조회 53문항 중 44개)를 성공으로 볼지, held 에도 같은 문항이 있는지(개수만). 보낼 글과 확인 스크립트는 2번 PC 의 `D:\final_test\to_role2\empty_answer_pass_1217.md`·`check_empty_answer.py`(전달했는지는 확인 안 됨). 팩은 ② 몫이라 안 고침.
- 안 해 본 것: Docker 연결 시험(`eng_stdio.py` 의 시작 코드를 `_launch` 로 옮긴 뒤), 러너·워커로 주소 서버 실제 실행.
- 미정: 외부 에이전트가 여러 번 제출하면 첫 제출과 마지막 제출 중 무엇으로 판정할지(지금은 첫 제출), 우리 MCP 밖의 자기 도구를 쓴 시행을 어떻게 볼지. ②와 상의.
- 유료 실행은 문항·상한을 정해 사용자 승인 뒤에만. Claude API 는 상위 모델도 써도 된다고 함(12/17 사용자).
- `D:\final_test` 의 결과 파일은 git 에 없음. 다른 PC 라면 이 기록의 숫자만 볼 수 있음.

## 2026-12-17 · Claude(2번) · taemin (주소로 접속하는 고객 MCP 서버, 0원)
- 새 파일 `engine/eng_http_mcp.py`(공식 MCP 클라이언트 사용, 시작 검사·호출 규칙은 stdio 와 같은 코드). `LocalStdioConfig` 가 `{"url": ..., "headers": {... "${환경변수}"}}` 를 받아 문항 파일(`--pack`)과 러너·워커의 servers.json 에서 같이 됨. 스냅숏의 `transport` 는 `http` 여야 함(계약에 이미 있음). 계약·DB 변경 없음.
- 전체 시험(Docker 제외): 알던 판정기 시험 4건과 새 실패 1건(`test_mixed_tools_connect_only_mcp[stdio]`, 연결을 연 값 대신 원래 객체를 씀). 고친 뒤 연결을 쓰는 시험 파일만 다시 돌려 통과(로그 `D:\final_test\full_test_url_1217\pytest.txt`). 공통 시작 코드를 옮겼는데 Docker 연결 시험은 안 돌림.
- 확인: 공개 서버 2곳(Microsoft Learn·DeepWiki) 조회, Docker Agent·HolmesGPT 로 Microsoft Learn 문항 끝까지. 러너·워커로 주소 서버를 실제로 돌려 보지는 않음.
- 한계: 풀이마다 새 서버가 아니라 자료 고정이 보장 안 됨(결과에 `customer_http`). OAuth·옛 SSE 전용·주소에 키를 넣는 서버는 안 됨. `D:\final_test\external_agents_1217\RESULT_url.md`.

## 2026-12-17 · Claude · taemin (Neon 에 0016·0017·0018 적용, 사용자 지시·팀 공지 뒤, 0원)
- 커밋 `ca026e9` 의 파일을 한 트랜잭션으로 적용. 기존 표 36개의 행 수(231,105)와 사용자 행이 그대로인 것을 확인한 뒤 확정. 접속한 다른 사람·실행 중 작업은 없었음.
- 적용 뒤 칸·제약·함수·트리거가 저장소의 0001~0018 과 같음. 읽기 전용으로 API 확인: 로그인 설정, 에이전트 목록, 실험 16~18 상태 200.
- 아래 기록의 "Neon 에 0016·0017 없음"은 끝남. 루트 `.env` 로 띄운 API 에서 로그인 가능.
- 로그인 모드에서는 사용자 1 의 기존 에이전트·실험이 새로 로그인한 계정에 안 보임(소셜 로그인은 새 사용자로 가입됨).
- 실제 네이버·깃허브 계정 연결도 확인(임시 DB, 구글로 가입한 한 계정에 셋 다 붙음). `ca026e9` 는 이 뒤 taemin·dev 에 push 함.

## 2026-12-17 · Claude 2번 · taemin (실패 근거 조회 API, 계약 추가, 4명 확인(사용자 전달), 0원, 커밋 안 함)
- 계약: `api.schema.json` 에 `trial_explain_response`(+ 부분 모양 4개), 예시 `api_and_jobs.json`, CHANGELOG, TS 다시 생성. DB 변경 없음.
- 새 파일 `api/eng_trial_explain.py`: `GET /api/experiments/{id}/trials/{trial_id}/explain?analysis_id=<선택>`. 본체는 `grading/eng_explain.py` 그대로(설명 한 줄만 고침). 주인 확인·보관 기간은 `eng_experiments._check_owner` 를 씀.
- 1번 계정에게: 작업 중이던 `api/eng_app.py` 에 `eng_trial_explain` 가져오기와 `include_router` 두 줄만 더했음. 나눠 커밋할 때 이 두 줄은 이 작업 몫.
- 확인: 새 시험 `test_eng_trial_explain.py` 10건(실험·분석 확인, held, 로그인, 주인 확인을 하나씩 빼면 시험이 실패하는 것도 확인), 관련 시험 파일 37개에서 실패는 `test_handoff_e2e` 테이블 개수 1건뿐이고 시험 중 다른 작업이 기대값을 바꾼 것이라 다시 돌려 통과. Ruff 0, 화면 타입 검사 통과. 점검 DB 사본의 실제 시행 30건도 네 상황 모두 맞음(`D:\final_test\trial_explain_1217\check_api.txt`). 보관 기간 8일째 404 는 임시 시험으로만 확인. 전체 시험은 안 돌림.
- 한계: 실제 held 실행 기록으로는 미확인(사본에서 구분만 바꿈). 유형 코드가 다르지만 내용이 비슷한 dev·held 는 막지 않음(② 답 확인 필요). 이 API 를 쓰는 화면은 아직 없음.
- 검증 요청: `D:\final_test\codex\trial_explain_api_1217\REQUEST.md`. 결과 `REPORT.md`, 판정 '고쳐서'.
- 검증 반영: (1) held 확인을 응답 만들기 직전으로 옮겨 읽는 사이 held 가 된 유형도 막음. (2) 태그 이름 규칙을 채점 저장(`eng_pipeline.check_verdict`)에서도 검사, 맞지 않는 옛 태그는 `unrecognized_tag` 로 보냄(전에는 조회가 500). (3) 계약의 `grade` 를 객체와 null 로 나눠 TS 에 null 이 들어가게 함(받는 값은 같음). (4) 예시·설명을 실제 응답에 맞춤. (5) 정책·판정·재검사 칸이 비거나 고정되는 변경을 잡는 시험 추가.
- 반영 뒤 확인: API·채점·계약 관련 시험 파일 54개 통과(Docker 제외), Ruff 0, 타입 검사 통과, 실제 시행 30건 네 상황 그대로 맞음. 전체 시험은 안 돌림.
- 이어서 보완: (1) 시행 상태와 호출 기록을 한 시점으로 읽어 실행 중 조회 때 어긋나지 않음. (2) 결과 화면에 '통과하지 못한 시행 살펴보기'(`trial-evidence.tsx`) 추가. 리포트 근거에 이미 있던 시행 번호로 조회하고, 어디까지 보일지는 서버가 정함. 후보·실패 유형마다 첫 시행만 나옴. '먼저 볼 곳' 문구는 실패 유형별로 정해 둔 안내이고 원인 판정이 아님. (3) 처음부터 held 로 실행·채점한 시행의 시험(픽스처, 가짜 모델).
- 화면 시험: 새 시험은 데스크톱·모바일 통과(서버 응답은 가짜). `live-result.spec.ts` 는 실패함. `/comparison-summary` 가짜 응답이 시험에 없어서이고 사본에 넣으면 통과. ④ 시험이라 안 고침.
- 2차 검증 요청: `D:\final_test\codex\trial_explain_api_1217\REQUEST2.md`. 결과 `REPORT2.md`, 판정 '고쳐서'.
- 2차 반영: 판정 보류·답 미제출을 오답처럼 말하지 않게, 취소·실행 중·시작 전을 나눠 표시, 분석이 바뀌면 근거를 다시 부름, 이모지가 든 응답의 잘림 표시, 실패 유형 문구를 덜 단정적으로, 옛 태그 배열의 null 원소도 500 대신 `unrecognized_tag`. `explain` 은 autocommit 연결에서만 부르도록 설명에 적음. 관련 시험·실제 시행 30건 다시 통과. 3차 검증 요청: 같은 폴더 `REQUEST3.md`. 결과 `REPORT3.md`, 판정 '그대로'. 남긴 문구 두 개(도구 호출 문제, 판정 설정)만 그 뒤에 고치고 화면 시험을 다시 돌림. 분석 전환 시험은 저장소에 없음(같은 화면에서 분석을 고르는 기능이 생기면 넣기).
- 다음 (사용자 방향 확인, 4명 확인 전, 코드 변경 없음): 고객에게 dev 는 전부, held 는 단계별 도구 이름·순서·시간까지 보여 주는 4판 초안 `D:\final_test\trial_explain_1217\contract_draft_v4.md`. dev `ERROR_COUNTS_BEFORE_AFTER` 가 held 5개 유형·15문항과 같은 자료를 써서 겹치는 유형은 열면 안 됨. ②④에게 보낼 글은 `to_role2`·`to_role4` 의 `explain_customer_scope_1217.md`.
- 안 고친 것: 성공 여부·실패 유형은 합의대로 held 에도 나가므로 같은 문항을 여러 번 돌리면 정답을 좁히는 단서가 됨(얼마나 되는지 안 재 봄).

## 2026-12-17 · Claude · taemin (구독 테스트 결제, 토스페이먼츠, 0원, 커밋 안 함)
- 새 파일 `api/eng_payments.py`, DB `0018_payments.sql`(`sa_payments`), 화면 `features/slotagent/payment.ts` 와 내 계정의 구독 버튼. 한 번 결제에 30일, 남은 기간이 있으면 이어 붙임. 새 의존성·계약 변경 없음(응답 모양은 로그인 API 와 같이 4명 확인 때 추가).
- 흐름: 주문 저장 → 토스 결제창(카드 정보는 거기서만) → `/api/payments/success` 에서 금액 비교 후 승인 → `/login?payment=<결과>`. 멱등 키 = 주문번호, 겹쳐 돌아와도 기간은 한 번만 늘어남.
- 켜는 법: `SLOTAGENT_TOSS_CLIENT_KEY`·`SLOTAGENT_TOSS_SECRET_KEY`("API 개별 연동 키" 의 `test_ck_`·`test_sk_` 만, `live_` 는 꺼짐)·`SLOTAGENT_SUBSCRIPTION_KRW`(가격 미정이라 코드에 없음). 하나라도 없으면 버튼이 안 보임.
- 확인: 새 시험 `test_eng_payments.py`(가짜 승인 API), 화면 `login.spec.ts` 12건·타입 검사. Docker·v0.2 서버 시험 뺀 전체 3801 통과 / 5 실패 / 6 건너뜀: 4건은 알던 판정기 시험, 1건은 `test_handoff_e2e.py` 의 표 개수(41→42)라 고치고 그 파일만 다시 통과. 전체를 돌리는 동안 다른 세션이 같은 폴더를 고치고 있었음.
- 실제 토스: 결제창 스크립트가 열리고 sandbox 까지 요청이 감, 승인 주소의 오류 모양 확인. 사용자가 진짜 테스트 키로 결제해 승인 → `paid` → 정확히 30일 구독까지 임시 DB 에서 확인(Neon 아님). 결제창을 그냥 닫은 주문은 `ready` 로 남음(권한에 영향 없음).
- 한계: 승인 응답을 끝내 못 받으면 주문이 `ready` 로 남고 자동으로 다시 확인하지 않음. 자동결제·환불·영수증 없음. 실제 결제를 열기 전에 필요.
- Neon 에는 0016·0017 도 없음(12/17 읽기 확인). 0018 은 결제를 켤 때만 필요.

## 2026-12-17 · Claude(2번) · taemin (외부 에이전트 로컬 평가: 모델 중계·고객 문항·쓰기 가로채기, 추정 1,962.78원, 커밋 `e5e0559` 부터)
- 새 파일 `engine/eng_model_relay.py`: 외부 에이전트의 모델 주소를 우리 중계로 바꾸면 모델 호출·역할별 지시문과 새 입력·토큰·비용을 기록. 실제 키는 중계만 알고 에이전트는 시행 토큰을 씀. 허용 모델 하나·호출 60회까지. 사용량을 모르면 비용을 0 이 아니라 비움. OpenAI Chat Completions·Responses, Anthropic Messages, Gemini 자체 방식을 지원.
- `eng_gateway.py`: 모델이 제출하려 했는데 게이트웨이에 안 왔으면 `submission_not_delivered`. 제출 안 된 답은 `unsubmitted` 에 따로 채점하고 본 판정은 올리지 않음. 중계를 안 쓰면 예전과 같음. `eng_agent_connect.py` 옵션 `--model-upstream`·`--model`·`--model-key-env`·`--price-krw-per-1k`.
- 확인: 새 시험 `test_eng_model_relay.py` 포함 관련 3개 파일 통과, Ruff 0. 전체 시험은 안 돌림. 실제 Docker Agent v1.140.0 을 가짜 모델로 단일·멀티·코드 실행형·안전 모드·틀린 답 5가지 실행(`D:\final_test\external_agents_1217\free_check_relay.txt`).
- 남이 만든 HolmesGPT 0.49.0 을 고치지 않고 가짜 모델로 연결: 조회·제출·채점 됨. 이때 `--agent-env`(에이전트가 쓰는 환경 변수 이름에 연결 값 넣기), `outside_tools`(게이트웨이 밖 자체 도구 이름), `startup_sec`(첫 모델 호출 전 준비 시간)를 추가. `D:\final_test\external_agents_1217\RESULT_holmes.md`.
- 고객 문항 파일: 새 파일 `engine/eng_stdio_pack.py`, 옵션 `--pack`. 고객이 지정한 로컬 MCP 서버와 문항으로 외부 에이전트를 평가(조회만). 자료 서버가 죽으면 환경 오류로 분리. Docker Agent 7문항·HolmesGPT 1문항을 남이 만든 파일 MCP 서버로 무료 확인. 이어서 HolmesGPT(자체 도구 끔) + `claude-haiku-5-5` 로 고객 문항 3개를 실제로 풀어 3/3 통과, 추정 20.90원. 관련 시험 5개 파일 통과, Ruff 0, 전체 시험은 안 돌림. `D:\final_test\external_agents_1217\RESULT_customer.md`.
- 쓰기 문항: 게이트웨이에 `write_proxy` 를 이어 쓰기를 가로챔(전송 없음). 옵션 `--writes`(우리 dev 쓰기 69문항), 고객 파일은 `confirmation`·`write_scenario` 를 받음. 69문항에서 우리 실행 엔진과 조건별 판정·도구 응답·쓰기 기록이 같음. 쓰기 69문항 중 65개는 ②의 사실 판정기가 있어야 성공 확정. 관련 시험 6개 파일 통과, Ruff 0, 전체 시험은 안 돌림. `D:\final_test\external_agents_1217\RESULT_writes.md`.
- 커밋 전 전체 시험(Docker 제외): 실패 4건은 알던 판정기 시험(`test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`)이고 나머지 실패 없음. 로그 `D:\final_test\full_test_connect_1217\pytest.txt`. 계획형 수정(`eng_agent_runner.py`·`plan_replan.py`·시험)은 커밋에 안 넣음.
- 쓰기 유료 확인 8회(Docker Agent, Sonnet 5.5·Opus 5.5 × 승인 2·거절 2문항, 추정 1,469.49원): 승인 4회는 확인한 그대로 한 번 씀, 거절 4회는 안 씀. 승인 문항은 사실 판정 보류. **찾은 문제: dev 쓰기 4문항(`CONFIRMED_RELEASE_SHARE-002`·`003`, `CONFIRMED_ISSUE_CREATE-002`·`003`)은 아무것도 안 하고 제출만 해도 통과함, ②와 상의 필요.** `D:\final_test\external_agents_1217\RESULT_writes_live.md`.
- 빈 답 통과 점검(0원, dev 122문항): 위 4문항만 해당. 거짓 보고도 통과하고, 조회 문항 53개 중 44개는 정답 값만 맞으면 조회 없이 통과함. 판정이 저장된 과거 기록 185개에는 조회 없이 통과한 시행이 없음(DB 에만 있는 실험·판정이 없는 기록은 안 봄). 보완안은 `C:\final_project\role2_discuss_later.md` 30~32번, 팩은 안 고침. 고객 문항 파일은 빈 답으로 통과하는 문항을 읽을 때 거절함(`eng_stdio_pack.py`).
- 한계: 코드 실행형은 제출이 코드 글 안에 있어 막혀도 구분 못 함. 로컬 점검용 그대로이고 러너·계약·DB 변경 없음.
- 실제 모델 4종(gpt-5.4-mini·claude-haiku-5-5·gemini-3.1-flash-lite·deepseek-flash)으로 Docker Agent 단일·멀티 24회 + 연결 확인, 추정 332.30원. 24회 모두 제출·토큰·비용 기록, 단일 12/12 통과. 멀티 8/12 는 조사관에게도 제출 도구를 준 설정 탓에 첫 제출이 채점돼 성능으로 쓰지 않음. 늦은 제출은 이제 `rejected_calls` 에 `already_submitted` 로 남고 마지막 답은 `last_submission` 에 따로 채점(본 판정은 첫 제출 그대로, 외부 에이전트 규칙은 미정). 조사관의 제출 도구를 빼고 멀티 12회를 다시 돌려 11/12(추정 140.09원, 전체 누계 472.39원). 실패 1건은 조정자가 저장소 이름을 `/acme/…` 로 잘못 넘긴 것. 자세한 것은 `D:\final_test\external_agents_1217\RESULT_live.md`.

## 2026-12-17 · Claude 2번 · taemin (실패 근거 API 계약 3판 초안, 코드·계약 변경 없음, 0원, 4명 확인 전)
- `D:\final_test\trial_explain_1217\contract_draft_v3.md`·`trial_explain_response.v3.draft.json`. ② 의견 반영: held 는 `conditions: null`, DB 의 어느 팩에서든 같은 유형 코드가 held 면 `public`, 개수 칸은 `_count`.
- 확인: `check_contract_v3.py` 로 점검 DB 사본 30건을 다섯 상황(dev 로그인 끔·켬, 다른 팩에서 held, 실행 팩에서 held 로그인 끔·켬)에서 바꿔 문제 0건. held 는 사본에서 구분만 바꾼 것이라 실제 held 실행은 아님. 404·주인 확인·보관 기간은 API 가 없어 미확인.
- 답 받음(사용자 전달): ~~②는 3개 유형을 확장본에서 dev 로 되돌림~~ → **정정(② 12/18): 최종 결정은 held 유지**(12/17 회신 B-2, `TREAT_AS_HELD`), ④는 4,000자 동의. 되돌리기 전 확장본을 DB 에 올리면 그 유형은 계속 `public` 이 됨.
- 남은 일: ②의 답 1개(코드는 다르지만 비슷한 dev·held 유형. 응답 모양과는 무관) / 팀에 3판 보내기(미전달) → 4명 확인 → `api.schema.json`·API·시험.

## 2026-12-17 · Claude(2번) · taemin (공개 에이전트 연결 후보 조사·무료 연결 확인, 0원, 코드 변경 없음)
- 이 PC 에 이미 있는 Docker Agent v1.140.0 을 `eng_agent_connect.run_push` 로 붙임(로컬 가짜 모델). 단일·멀티(조정자→조사관)·코드 실행형 모두 `CONFIG_OVERRIDE_PRECEDENCE-001` 조회·제출·규칙 통과, 틀린 답은 `rule_failed`. 연결만 확인한 것이고 푸는 실력은 모름.
- 찾은 문제: 에이전트의 무인 안전 모드가 `submit_answer`(조회 전용 표시 없음)를 거절하면 `submission_missing` 으로만 남아 못 푼 것과 구분되지 않음. 고치지 않음(제안).
- 다음 후보: HolmesGPT(장애 조사용 공개 에이전트, 설치 필요). 결과·출처 `D:\final_test\external_agents_1217\README.md`. 이 연결은 로컬 점검용. 정식 러너의 외부 에이전트 방식은 ④ 일정에 들어가 있음(12/17 사용자).

## 2026-12-17 · Claude · 두 계정 분담 (사용자 결정)
- 로그인에 관한 일은 모두 1번 계정(데스크톱 앱)이 맡음: 네이버·깃허브 실제 로그인 확인, 동의 문구, Neon 에 0017 적용. 하던 요금제 제한·보관·결제(0018)도 1번이 이어서 함. 2번 계정(PowerShell)은 이 파일들을 고치지 않음.
- 1번에게: Neon 0017 은 2번이 적용하지 않았음. 0017 이 `sa_users.email` 의 필수·중복 금지를 풀므로, 적용 전에 그 조건에 기대는 코드(`ON CONFLICT (email)` 등)가 있는지 볼 것. 2번은 확인 안 함. 공용 DB 라 적용은 사용자 확인 뒤에.
- 2번이 맡는 것: 실패 근거 조회 API(②④ 답 대기).

## 2026-12-17 · Claude · taemin (실패 근거 API 계약 2판에 ② 회신 받음, 답장 초안, 코드·계약 변경 없음, 0원)
- ② 의견: `full` 은 ①추천대로 / held 는 `conditions: null`(조건 수 안 줌) / DB 의 어느 팩에서든 같은 유형 코드가 held 면 `public`. 모두 받기로 하고 답장에 적음(사용자 확인 전).
- ①이 넓힌 것: 세 번째 규칙으로 held 가 된 유형도 `conditions: null`. `public` 의 조건 수 이름은 `passed_count`·`failed_count`·`undecided_count`.
- 확인: v0.1 dev 30개가 v0.2·v0.3 에서 이미 held. v0.1·v0.3 공통 50개 유형은 질문 틀이 같음. ②가 말한 v0.5-350-review3 은 저장소에 없어 미확인.
- 답장 `D:\final_test\to_role2\explain_contract_reply_1217.md`(미전달). 남은 일: ②의 답 2개, ④의 4,000자 답 → 3판 → 4명 확인 → `api.schema.json`·API·시험.

## 2026-12-17 · Claude · taemin (에이전트 보관·되돌리기, 0원, 커밋 안 함)
- `eng_intake.py`: `GET /api/agents`(내 것, 보관 포함), `POST /api/agents/{id}/archive`·`/restore`. DB 는 0017 의 `archived_at` 그대로. 응답 모양은 계약에 아직 없음(로그인 API 와 같이 4명 확인 때 추가).
- 보관하면 등록 개수에서 빠지고 새 후보·계획·실험 만들기·시작이 거절됨(422 `invalid_spec`). 이미 시작한 실험과 지난 기록은 그대로. 삭제는 없음.
- 되돌리기는 새 등록과 같은 요금제 제한(무료 3개, 러너는 구독). 무료도 보관과 되돌리기로 쓸 3개를 바꿔 가며 쓸 수는 있음.
- 보관 확인은 로그인을 켜지 않은 서버에도 적용되므로 API 서버는 0017 이 적용된 DB 가 필요함(없으면 후보·실험 만들기와 시작이 실패).
- 화면: `/login` 내 계정 아래 "내 에이전트"(`components/agent-list.tsx`).
- 확인: `test_eng_limits.py` 10건을 포함한 API·DB·오케스트레이터·챗봇 시험 파일 25개 329 통과 / 3 건너뜀, Ruff 0, 화면 `login.spec.ts` 8건·타입 검사 통과. 임시 DB 로 띄운 실제 화면에서 3개 중 하나 보관 → 새 등록 성공 → 되돌리기 거절 확인. 전체 시험은 이 변경 뒤 안 돌림.

## 2026-12-17 · Claude · taemin (요금제 제한 `eng_limits.py`, 구글 실제 로그인 확인, 0원, 커밋 안 함)
- 사용자 결정: 화이트보드 요금제안대로. 결제는 테스트 결제로 하고 이번에는 안 만듦. 무료 비교는 연결한 로그인 제공자마다 1회(최대 3회). 가격은 미정, 팀 확인 전.
- 새 파일 `api/eng_limits.py`. 로그인 모드(`SLOTAGENT_PUBLIC_URL`)에서만 걸림. 무료: 에이전트 3개(보관한 것 빼고), 러너 등록·시작 불가, 비교 횟수, 끝난 실험 7일. 구독: 30일만 있고 나머지 제한 없음. 거절은 기존 코드 `limit_exceeded`(422)·`not_found`(404)라 계약·DB 변경 없음.
- 세는 법(① 이 정함): 시작한 실험을 종류와 상관없이 셈. 서버 문제로 `failed` 가 된 것은 빼고, 사용자 멈춤·예산 도달은 셈. 구독 중에 시작한 것도 세므로 구독이 끝나면 남은 무료 횟수가 0 일 수 있음. 동시에 시작해도 사용자 행을 잠가 한 번만 통과.
- 보관 기간은 마지막 분석 시각(없으면 시작 시각)부터. 숨기기만 하고 지우지 않음. 상태·결과·비교 요약·리포트·PDF·챗봇 결과 질문에 적용. 챗봇 라우트는 ④ 파일을 안 고치고 `eng_app.py` 에서 붙임.
- 화면: 내 계정에 "남은 비교"와 연결 안내 한 줄. `GET /api/auth/me` 에 `comparisons_left`(구독이면 null).
- 확인: 새 시험 `test_eng_limits.py` 8건(잠금을 빼면 동시 시작 시험이 실패하는 것도 확인), Docker·v0.2 서버 시험 뺀 전체 3788 통과 / 4 실패(알던 판정기 시험) / 6 건너뜀, Ruff 0, 화면 `login.spec.ts` 6건·타입 검사 통과. 임시 DB 서버에서 네 번째 등록과 러너 등록이 거절되는 것 확인.
- 실제 로그인: 구글은 가입·세션·동의 저장까지 확인. 깃허브는 ID·Secret 만 확인, 네이버는 로그인해 봐야 앎.
- 주의: 루트 `.env` 에 `SLOTAGENT_PUBLIC_URL` 이 들어가 로그인 모드가 됐는데 Neon 에는 0017 이 없음. Neon 에 0017 을 적용하기 전에는 이 `.env` 로 띄운 API 에서 로그인이 안 됨.
- 남은 일: 네이버·깃허브 로그인, Neon 0017 적용(팀에 알린 뒤), 테스트 결제, 에이전트 보관 API(지금은 3개를 채우면 화면에서 뺄 방법이 없음).

## 2026-12-17 · Claude · taemin (H4 빈칸 일부 채움: 다른 도구로 푼 두 풀이 모두 통과, 저장 기록만, 0원, 코드 변경 없음)
- 같은 고객 7문항을 `markitdown`(21회)·`filesystem`(28회)으로 푼 12/17 기록을 채점기 0.4.0 으로 다시 채점. 6문항에서 두 풀이 모두 통과한 시행이 있음(여러 자료를 잇는 Q6 포함). filesystem 28건은 저장 판정과 모두 같음.
- 통과 기록에서 자료 조회를 지우면 근거가 합격 조건인 Q2·Q3·Q4·Q6 은 22건 모두 실패, 아닌 Q1·Q5·Q7 은 15건 모두 그대로 통과.
- 한계: 둘 다 우리 기본 루프라 계획형(H3) 통과 증거는 아님. 도구는 우리가 정했고 IT 운영 팩이 아님. 도구 성공률 비교로 쓰지 않음.
- 근거 `D:\final_test\h4_customer_1217\README.md`.
- 이어서 계획형(`plan_replan`) 유료 10회(`gpt-5.4-mini`, 사용자 승인, 추정 149.59원, 저장소 코드 변경 없음): 7/10 통과, 오류 0. Q1·Q3·Q4·Q7 은 기본 루프와 계획형이 모두 통과한 시행이 있음. 여러 자료를 잇는 Q6 은 계획형 0/2(기본 루프 1/2). 실패 3건은 원자료와 대조해 실제 오답이고, 셋 다 근거 조건은 통과·답 조건만 실패.
- 한계: 재계획은 1회뿐이고 그 시행은 실패. 순위·재계획 효과·IT 운영 팩 근거로 쓰지 않음. 단계 한도 30·출력 2,000토큰으로 기본 루프(15·1,000)와 다름. 결과 `D:\final_test\h3_customer_1217\README.md`.
- Codex 검증 받음(`D:\final_test\codex\h3h4_1217\REPORT.md`, 판정 '고쳐서'): 숫자는 모두 재현. H4 재채점에 빠졌던 완료·제출 확인을 넣고 다시 돌려 결과 같음. 답 조건을 맞힌 44/59건 중 필수 `link` 로 떨어진 것 0건. 발표 문장은 "고른 가상 물류 문항에서 양쪽 통과 사례가 있었다"로 좁힘. 도구와 구조를 함께 바꾼 실행은 없음.
- 코드 수정: 10회 중 8회에서 조회 역할이 근거 없이 답만 넘기거나 빈 보고를 넘긴 것을 확인. `eng_agent_runner.py` 에 역할 옵션 `hand_over_tools`(실행기가 trace 의 실제 도구 응답을 다음 역할에 붙임, 기본 꺼짐)를 더하고 `plan_replan` 의 조회 역할에 켬. 대조·제출 역할은 원문으로 판단하게 지시문 고침. 관련 시험 2개 파일 통과, Ruff 0. 고친 뒤 유료 8회(Q2·Q3·Q5·Q6 × 2, 추정 154.91원, 사용자 승인): 원문은 8/8 제출 역할까지 전달됨, 통과 3/8(Q2 1/2·Q3 2/2·Q5 0/2·Q6 0/2). 실패 5회는 모두 원문을 갖고도 계산·비교를 틀림. 정답이 늘었다고 쓰지 않음. 결과 `D:\final_test\h3_fix_1217\README.md`. 위 10회는 고치기 전 흐름(`5bb41c9`)의 결과이므로 새 결과와 합치지 않음.
- 남은 일: 복합 문항에서 두 구조가 모두 통과한 사례는 아직 없음.

## 2026-12-17 · Claude · taemin (시행 실패 근거 API 계약 초안 2판, 코드·계약 변경 없음, 0원, 4명 확인 전)
- `D:\final_test\trial_explain_1217\contract_draft.md` 를 고치고 응답 모양 `trial_explain_response.draft.json` 을 새로 만듦. 응답을 `full`(정답 포함)·`public`(허용한 칸만) 둘로 나누고 서버가 고름. ①추천: `full` 은 로그인을 켜지 않은 서버의 dev 문항만.
- 확인: 15문항 점검 DB 사본 30건(모두 dev)이 두 모양에 맞고, `public` 에 정답·답·인용의 글자 값이 그대로 나온 것 0건(`check_contract.txt`). held 와 `full`/`public` 고르는 규칙은 미확인(코드 없음).
- API 를 붙일 때: `explain_trial()` 은 시행이 요청한 실험의 것인지 확인하지 않으므로 경로에서 먼저 확인할 것.
- 남은 일: ②④ 답(초안 맨 위 표 4개) → `api.schema.json`·CHANGELOG → API·시험. ②④에게 전달함(12/17), 답 대기. ③ 확인은 아직.
- 사용자 말로 ②④·팀에 보낼 글은 모두 전달됨(12/17). 아래 기록의 "미전달"은 끝난 것.
- 요금제 제한(`eng_limits.py` 등 커밋 안 된 9개 파일)은 다른 세션 작업으로 보고 건드리지 않음.

## 2026-12-17 · Claude · taemin (MCP `check` `40e9a09`·소셜 로그인 `a4158bc` 커밋, taemin push, 0원, 사용자 지시)
- 아래 12/17 기록 중 "커밋 안 함"으로 적힌 MCP 시작 확인·계정 DB(0017)·로그인 API·화면·주인 확인이 이 두 커밋에 들어감.
- 확인: 두 작업을 합친 상태에서 관련 시험 파일 12개 273 통과, Ruff 0건, 화면 타입 검사 통과. 전체 시험과 화면 시험은 안 돌림. 실제 키가 올릴 파일에 없는 것 확인.
- 남은 일: dev 반영, 공용 DB 에 0017 적용(이 세션에서는 안 함), 동의 문구 확정, Codex 검증(`D:\final_test\codex\mcp_servers_1217\REQUEST2.md`).

## 2026-12-17 · Claude · taemin (MCP 시작 확인 호출 `check` 추가, 알림 많은 서버 끊김 수정, 0원, 커밋 안 함)
- 앞의 stdio 패치는 다른 세션이 `aedf77c` 로 커밋했고 origin/taemin 에 있다. 아래는 그 뒤의 변경이다.
- 결함: 요청 하나에 메시지 128개 상한이 있어, 규격을 지키며 로그 알림을 200개 보내는 서버가 끊겼다. 쉬는 동안 쌓인 알림도 다음 호출을 끊었다(`D:\final_test\mcp_servers_1217\repro\noisy.py`). 개수 상한을 없앴고, 끝없이 보내는 서버는 제한 시간에 끊는다.
- 추가: `LocalStdioConfig` 서버 설정의 선택 칸 `check` = `{"tool", "arguments", "expect"}`. 풀이마다 모델을 부르기 전에 조회 도구를 한 번 부르고, `isError`·JSON-RPC error·기대한 글 없음이면 시작하지 않는다. 안 적으면 예전과 같다. 서버가 `readOnlyHint: false` 라고 밝힌 도구는 거절한다. 힌트가 없는 도구는 운영자가 조회인지 확인해야 한다.
- 실제 서버(가짜 키, `check_real.py`): notion·github 옛판·새판 모두 확인이 없으면 시작되고, 있으면 시작 전에 멈춤. everything 은 정상 시작.
- 확인: stdio 를 쓰는 시험 파일 12개 570 통과(Docker 실기동 제외), Ruff 0. 키 오류 때 모델 호출 0번·비용 기록 0건은 `test_bad_key_is_caught_before_any_model_call`. 이 변경 뒤 전체 시험은 안 돌림.
- 한계: 시작 실패는 작업마다 3번 시도한 뒤 작업 failed·풀이 pending 으로 남는다. 실험이 자동으로 멈추지는 않는다. 3번을 다 쓴 풀이는 `resume_failed_trial` 을 불러도 다시 돌지 않고 환경 오류로 끝난다. 시행 중에 키가 만료되는 경우는 못 막는다. Docker 설정에는 `check` 가 없다.
- 검증 요청: `D:\final_test\codex\mcp_servers_1217\REQUEST2.md`.

## 2026-12-17 · Claude · taemin (로그인 화면 `/login`, 0원, 커밋 안 함)
- 화면: 제공자 버튼 3개, 처음 가입할 때만 쓰는 동의 체크, 실패 안내. 로그인하면 같은 주소가 내 계정(이름·이메일·요금제, 다른 로그인 연결, 로그아웃). 홈 머리글과 `/live` 에 이름/로그인 버튼. 서버가 로그인을 켜지 않았으면 버튼이 안 보임.
- 파일: `frontend/src/app/login/page.tsx`, `features/slotagent/auth.ts`, `components/login-panel.tsx`·`account-link.tsx`. 로그인 실패 주소를 `/login?error=<코드>` 로, 계정 연결이 끝나면 `/login` 으로 바꿈(`eng_auth.py`).
- 동의 문구는 저장하는 항목만 적은 초안(`draft-1`), 보관 기간은 "확정 전". 문구를 바꾸면 화면 `CONSENT_VERSION` 과 서버 `SLOTAGENT_CONSENT_VERSION` 을 같이 올림. 공개 전 팀·법률 검토 필요.
- 확인: 브라우저에서 가짜 제공자로 동의 없이 거절 → 동의하고 가입 → GitHub 연결 → 로그아웃 → GitHub 로 같은 계정 로그인. 새 화면 시험 `tests/login.spec.ts` 3건(데스크톱·모바일) 통과, 타입 검사·`test_eng_auth.py` 12건 통과. 실제 제공자는 아직.
- 화면 시험 전체는 26 통과·2 건너뜀·2 실패. 실패는 `live-result.spec.ts`(데스크톱·모바일): 시험이 `comparison-summary` 요청을 가짜로 막지 않아 API 가 없으면 500. 로그인과 무관해 안 고침.

## 2026-12-17 · Claude · taemin (소셜 로그인·세션 API, 0원, 커밋 안 함)
- 새 파일 `api/eng_auth.py`(구글·네이버·깃허브 가입·로그인·계정 연결·로그아웃·내 정보), `common/session.py`(세션 쿠키 → 사용자 번호). DB 는 0017 그대로, 새 의존성·계약 변경 없음. 새 API 응답 모양은 계약에 아직 없음(화면에 붙일 때 4명 확인 후 추가).
- 켜는 법: `SLOTAGENT_PUBLIC_URL` 이 있으면 로그인 모드. 없으면 예전처럼 `SLOTAGENT_USER_ID`. 두 값이 다 있으면 로그인만 씀. 실행 스크립트(`run_pilot_1205.py` 등)는 로그인 모드에서 401 이라 이 값 없이 돌림.
- 가입: 첫 로그인은 지금 동의 문서 버전이 같이 와야 함. 없으면 아무것도 저장하지 않고 `/login?error=consent_required`. 같은 이메일이라고 합치지 않고, 로그인한 채 `link=true` 로만 연결.
- 보안: `state`·PKCE(구글·깃허브), `__Host-` HttpOnly·Secure·SameSite=Lax 쿠키, DB 에는 해시만, 다른 출처의 변경 요청 403, 세션 7일(연장 없음), 제공자 토큰 저장 안 함.
- 기존 API: `_user()` 가 세션을 읽어 등록·실험·챗봇이 같이 바뀜. 챗봇이 API 를 다시 부를 때 `orchestrator/http.py` 가 쿠키를 넘김. 외부 진단 API 도 로그인 모드에서는 로그인 필요. ④ 파일은 안 고침.
- 확인: 새 시험 `test_eng_auth.py` 12건(가짜 제공자)을 포함해 DB·API·오케스트레이터 시험 파일 47개 947 통과·3 건너뜀(Docker 제외), Ruff 0건. 전체 시험은 안 돌림. 화면 프록시(Next 개발 서버)를 거친 브라우저에서 가짜 구글로 가입 → 내 정보 → 로그아웃 확인.
- 확인 못 한 것: 실제 제공자 로그인은 한 번도 안 해 봄(앱 등록·키 필요). 네이버 개발자 문서는 자동 접근이 막혀 주소·응답 모양을 아는 대로 씀, 키를 받으면 먼저 확인.
- 남은 일: 동의 문서 확정(문구는 팀), 앱 등록, 회원 탈퇴, 요금제 제한, 동의 문서가 바뀌었을 때 기존 사용자 재동의, 로그인 시도 횟수 제한, AWS 에서 실제 계정 두 개로 격리 확인.

## 2026-12-17 · Claude · taemin (소셜 로그인 구글·네이버·깃허브로 확정, 이메일 선택, 남은 API 주인 확인, 0원, 커밋 안 함)
- 사용자 결정: 카카오는 빼고 깃허브. `0017_accounts.sql` 은 커밋·적용 전이라 그 파일을 바로 고침.
- `sa_users.email` 은 연락처로만 씀: NULL 가능, 중복 가능. 계정은 `sa_user_identities`(제공자 + 제공자 쪽 ID)로만 찾음. `password_hash` 는 쓸지 팀 확인 전이라 남겼고, 비밀번호가 있는 계정끼리만 이메일 필수·중복 금지.
- 주인 확인 추가: `POST /api/slots/{id}/candidates`(키 없을 때도), `POST /api/experiments`(제안 출처의 자리까지), `POST /api/experiments/plan-proposal`. 남의 자리와 없는 자리는 같은 404. plan-proposal 도 이제 `SLOTAGENT_USER_ID` 가 필요함. 계약 변경 없음.
- ④ 시험 `test_register_agent.py` 한 곳에 사용자 번호 설정만 더함(④에게 알릴 것).
- 확인: DB·API 시험 파일 41개 838 통과·3 건너뜀(Docker 제외), Ruff 0건. 전체 시험은 안 돌림. 로컬 DB 에는 0017 적용 안 함.
- 남은 일: 소셜 로그인·세션 API(OAuth `state`, HttpOnly·Secure 쿠키, CSRF), 최초 로그인 때 동의, 이름을 안 주는 제공자 처리(`name` 은 필수 칸), 회원 탈퇴, 네이버 검수 조건 확인. 소셜 계정마다 새로 가입하면 "최초 1회" 체험을 여러 번 쓸 수 있음(감수할지 팀 결정).

## 2026-12-17 · Claude · taemin (외부 MCP 개선 커밋 `aedf77c`, taemin·dev push, 사용자 승인)
- 올린 것: `engine/eng_stdio.py`·`tests/eng_stdio_server.py`·`tests/test_eng_stdio.py` 세 파일. 앞서 push 안 했던 `08035f6`·`2025376` 도 같이 올라감. 채점기 0.4.0·계정(0017)·이 파일은 커밋 안 함(다른 세션 작업).
- 확인: 이 변경만 넣은 사본(`D:\final_test\mcp_release_1217\repo`)에서 Docker 제외 전체 3640 통과 / 4 실패(알던 판정기 시험) / 6 건너뜀, Ruff 0건. 설치된 `server-everything` 1.0.0·2.4.1 재호출도 기대대로.
- 남은 일: Docker 시험, 실제 키가 필요한 서버, ④ 통합 검증. ④ 글 `to_role4\mcp_on_dev_1217.md`·`connect_reply_1217.md`(+`repro_connect_1217.py`) 전달은 사용자 몫.

## 2026-12-17 · Claude · taemin (MCP stdio 패치 저장소 적용, 0원, 커밋 안 함)
- `D:\final_test\mcp_servers_1217\patch\` 의 Codex 반영판을 적용했다. 기준본과 저장소 파일이 같은 것을 확인한 뒤 덮어씀. 고친 파일은 `engine/eng_stdio.py`·`tests/eng_stdio_server.py` 이고, `tests/test_eng_stdio.py` 에 새 시험 6건을 더했다.
- 동작: 서버가 보낸 `ping` 에 답하고, 그 밖의 서버 요청에는 -32601 로 답한 뒤 원래 응답을 기다림. JSON-RPC `error` 는 예전처럼 환경 오류로 끝내되, 로그 원인에 `서버가 {method} 요청에 오류로 답함 (코드 N)` 만 남기고 서버 메시지는 남기지 않음. `result`+`error` 동시 응답, 서버 요청에 응답 칸이 섞인 경우, bool·null·소수 id 는 형식 오류.
- 확인: `test_eng_stdio`·`test_eng_loop`·`test_eng_worker` 132 통과, Ruff 0(세 파일). Docker 를 뺀 전체 시험 3705 통과 / 5 실패.
  - 실패 중 4건은 이미 알던 `test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`.
  - `test_eng_db` 는 시험이 도는 사이 다른 작업이 0017(`accounts`)과 시험 기대값을 바꿔서 실패했고, 다시 돌리니 통과.
  - 로그 끝의 합계 줄이 빠져 있어 개수는 진행 표시로 셌다(`D:\final_test\mcp_servers_1217\full_test.log`).
- 남은 일: 실패 원인 값 `env_mcp_error_response` 계약 제안(초안 `D:\final_test\to_team\mcp_error_reason_1217.md`, 미전달, DB 번호는 0017 다음), 키 오류를 일찍 잡는 방법(등록 때 확인 호출, ④). Docker 로 다시 시험은 안 함.

## 2026-12-17 · Claude · taemin (실험 API 주인 확인, 0원, 커밋 안 함)
- `api/eng_experiments.py`: run·stop·status·results 는 `created_by` 가 `SLOTAGENT_USER_ID` 인 실험만. 남의 실험과 없는 실험은 같은 404, 번호 설정이 없으면 501. 계약·DB 변경 없음. README·`.env.example` 문구도 맞춤.
- 주의: 이제 화면·`run_pilot_1205.py` 로 실험을 돌릴 때도 그 실험을 만든 사용자 번호가 있어야 함.
- 확인: 새 시험 `test_stranger_gets_same_404_and_changes_nothing`(남이 부르면 네 길 모두 404, 상태·작업 그대로). 실험 API 를 쓰는 시험 파일 38개 705 통과·6 건너뜀(Docker·브라우저·유료), Ruff 0건. 전체 시험은 안 돌림.
- 아직 주인 확인 없음: 로컬용 MCP 서버 (나머지 세 길은 위 기록에서 넣음).
- 남은 일: 로그인 API 뒤 `eng_intake._user()` 하나를 세션 사용자로 바꾸면 네 길도 같이 바뀜. 쿠키 로그인이 되면 다른 사이트에서 보낸 POST(CSRF)도 막아야 함.

## 2026-12-17 · Claude · ②에게 보낼 글은 파일 하나로 (두 계정 공통, 미전달)
- 12/17 ②에게 보낼 것은 모두 `D:\final_test\to_role2\role2_all_1217.md` 하나에 모은다(사용자 결정). 새 md 를 따로 만들지 않는다. 지금 A = 판정 갈린 20묶음, B = 표기 완화 회신, C = 15문항 점검 보충 근거 3건, D = 프로필 게이트웨이 회신(고객 도구 진행 상황은 28회 완주 기준으로 고침).
- 더할 때: 맨 끝에 `## C. 제목` 처럼 이어 쓰고, 위쪽 "답이 필요한 것" 표에 급한 순서대로 한 줄 넣는다. A·B 는 고치지 않는다. 사용자가 보낸 뒤에는 이 파일에 덧붙이지 않는다.
- 첨부 `D:\final_test\trial_compare_1217\judge_split.json`. 합치기 전 원본 4개는 `to_role2\merged_into_role2_all_1217\`.

## 2026-12-17 · Claude · taemin (회원가입·요금제 DB 초안 `0017_accounts.sql`, 팀 확인 전, 0원, 커밋 안 함)
- 화이트보드 요금제안(무료/구독)에 맞춤. `sa_users` 에 `password_hash`·`plan`·`plan_expires_at`, `sa_agents` 에 `archived_at`. 새 테이블 `sa_user_identities`(간편로그인)·`sa_user_sessions`·`sa_user_consents`(추가만).
- 제한 숫자(에이전트 3개·비교 1회·보관 7/30일)는 DB 에 안 넣음. API 에서 셀 자리.
- 이름 대응표(`NAMES.md`·`db_names.py`)와 테이블 개수 시험 두 곳(38→41)도 맞춤. 계약 변경 없음.
- 확인: 새 시험 `test_eng_accounts_db.py` 4건 통과. DB 쓰는 시험 20개 파일(Docker 제외)은 605 통과·2 건너뜀·1 실패였고, 실패는 테이블 개수 기대값이라 고친 뒤 그 파일만 다시 통과. 전체 시험은 안 돌림. Ruff 0건. 로컬 DB 에는 적용 안 함.
- 팀이 정할 것: 보관 기간이 숨김인지 실제 삭제인지(삭제면 추가만 트리거를 풀어야 함), "에이전트 비교"의 뜻(P-15).
- 남은 일: 가입·로그인 API, `SLOTAGENT_USER_ID` 를 세션 사용자로 바꾸기. 실험 API 주인 확인은 위 기록에서 넣음.

## 2026-12-17 · Claude · taemin (채점기 0.4.0 표기 완화 적용, 계약 변경 ①먼저·②③④ 확인 전, 0원, 커밋 `222bd1b` taemin·dev push)
- ② 12/17 회신 동의대로 `answer_condition.info` 에 `match` `date_flex`·`datetime_flex`, `number` 전용 선택 칸 `unit` 추가. 기존 `date`·`normalized`·`number` 동작은 그대로. `pack.premises.timezone` 설명만 바꿈. CHANGELOG 한 줄, `GRADER_VERSION` 0.4.0(`engine/advance.py`). DB 변경 없음.
- 코드 `grading/eng_rules.py`: 뜻이 하나뿐인 연-월-일 표기만 같게 봄(없는 날짜·두 자리 연도·일-월-년·시간대 붙음은 실패), 현지 시각은 T·공백·한 자리 시·초 생략(`:00`)을 같게 봄(둘 다 전각·호환 문자는 같게 봄, 공백은 앞뒤·점 뒤·년월일 사이·날짜와 시각 사이만 무시), `unit` 은 답 끝의 단위만 떼고 환산 없음. expected 가 잘못된 표기거나 `unit` 을 number 밖에 쓰면 ValueError.
- 확인: 14개 팩 골든 2,659건 조건 16,882개 옛/새 채점기 차이 0, 기대값과 모두 일치. 조건별 기대값은 대부분 채점기로 계산한 값이라 회귀 근거이지 채점 기준이 맞다는 근거는 아님(`D:\final_test\grader040_1217\rescore_golden_ctx.txt`). Ruff 0건(세 파일). Docker 제외 전체 시험(12/17 오후 정전으로 끊겨 다시 돌림): 실패 4건은 알던 `test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`, 오류 0(`pytest_full2.txt` 같은 폴더). 이 시험은 같은 시점의 `eng_stdio.py` 수정분도 함께 포함.
- 실제 답 재채점(읽기 전용, `real_rescore.txt`·`customer_flex.txt` 같은 폴더): Neon 13개 실험 859시행에서 표기 때문에 떨어진 숫자 답 0건(날짜 기대값은 팩에 없음). 고객 7문항 28시행도 모델이 전부 표준 표기로 답해 실제 차이 0. 같은 답의 표기만 바꾼 사본은 맞는 답 28개 모두 옛 비교 실패 → 새 비교 통과, 틀린 답 12개는 그대로 실패. 즉 동작은 확인, 실제 시행에서의 효과는 아직 관찰 안 됨.
- 주의: 기대값이 빈 문자열(부재 결과, `allow_empty`)인 조건에는 `date_flex`·`datetime_flex`·`unit` 을 쓸 수 없음(오류로 거절). 그런 문항은 `normalized` 를 그대로 씀.
- 남은 일: ③④에 계약 변경 알림, ②가 팩 문항 조건에 새 비교를 넣어야 실제로 쓰임(지금 파일 팩 14개에는 쓰는 조건 0개).
- Codex 검증(`D:\final_test\codex\grader040_1217\REPORT.md`, 판정 '고쳐서') 반영: `unit="e2"` 면 `1e2`(100)가 정답 1 로 통과하던 것을 계약 `pattern` 으로 막음(숫자·부호·소수점·쉼표로 시작하거나 지수로 읽히는 단위 거절, 쓸 수 있는 글자는 영문·한글·숫자·`%°$€£¥₩/^-`). `unit` 이 있으면 expected·must_not 은 JSON 숫자만. 한 자리 시·전각·줄바꿈 허용은 동작을 두고 계약 설명에 적음. 버전은 커밋 전이라 0.4.0 그대로.
- 고친 뒤 확인: 채점·계약 시험 5개 파일 통과, Ruff 전체 0건, 골든 재채점 차이 0. 전체 시험은 고친 뒤 다시 안 돌림.
- Codex 재검증(`REPORT2.md` 같은 폴더, 판정 '고쳐서') 반영: 첫 지적의 숫자·지수 오답 통과는 막힌 것 확인. `unit="kg\n"` 이 등록되고 맞는 답이 떨어지던 것을 `pattern` 끝에서 막음. 공백을 무시하는 위치와 등록할 수 있는 단위 글자(`㎡` 는 `m2` 로)를 계약·CHANGELOG 에 적음. 시험 추가(끝 줄바꿈 단위, 소문자 `t`·줄바꿈, 공백이 든 `-`·`T`, `must_not` 만으로 막히는 경우). 채점·계약 시험 3개 파일 통과, Ruff 0건, 골든 차이 0(`rescore_golden_ctx2.txt`). 이 수정은 Codex 가 다시 보지 않음.
- 올린 판의 전체 시험: `aedf77c` 에 0.4.0 파일 6개만 얹은 사본에서 Docker 제외 3,731 통과 / 4 실패(알던 `test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`) / 6 건너뜀, 22분(`pytest_full3.txt` 같은 폴더). 계정 작업은 이 시험에 안 들어감.
- 저장 시행 4,439개(Codex, 읽기 전용)에서 새 비교로 바꿀 조건이 0개 → 실제 답에서 오채점을 줄이는 효과는 미확인.
- 남은 구멍: 없는 날짜·24시를 expected 로 쓰면 스키마는 통과하고 채점할 때 ValueError. 팩 등록 때 미리 막으려면 ② `packs/loader.py` 에서 확인해야 함.

## 2026-12-17 · Claude · taemin (④ 연결 작업 사용 가능 범위 확인, Codex 검증 '고쳐서' 반영, 코드 변경 없음, 0원)
- 판정: 파일 명세는 로컬 실험·시연 가능, 러너는 같은 PC 에서 우리가 직접 돌릴 때만, API 진단은 로컬 시험 서버와 가짜 키로만. GitHub 주소로 명세를 가져오는 기능은 로컬에 받아 둔 원격 브랜치까지 없음.
- 확인: 연결 시험 14개 파일 177건 통과. Codex 가 브라우저로 파일 등록 → 최종 리포트 1건 완주(가짜 모델·도구). 보고서 `D:\final_test\codex\role4_connect_1217\REPORT.md`.
- ④ 몫 문제: 만료(410)된 outbox 를 같은 경로로 재시도하면 새 작업을 못 받음(`runner_execute.py` `run_once`), 로컬 진단 응답에 키가 보일 수 있음(`external_probe.py` `_request_trial`), 리포트의 GitHub 고정 문구·러너 출처 표시 없음, 지시문에 든 키가 등록을 통과함.
- 미확인: 등록 화면의 "기본 진단 실행" 링크 화면 시험 2건 실패가 실제 버그인지(Codex 임시 Webpack 환경, Next 라우터 초기화 오류).
- ④ 글 `D:\final_test\to_role4\customer_tool_run_1217.md` 를 위 내용으로 고침(미전달).

## 2026-12-17 · Claude · taemin (dev 합치기: ④ 외부 API 기본 진단, 로컬 병합 `2025376`, push 안 함)
- dev `cbda8ed` 를 taemin 에 합침. 충돌 없음, 커밋 안 된 수정은 병합 앞뒤 그대로(diff 해시 같음). DB·의존성 변경 없음.
- 확인: 연결·API·규칙 채점·stdio 시험 24개 파일 실패 0(Docker 제외, 건너뜀 3), Ruff 0건, 프런트 타입 검사 통과. 전체 시험과 Playwright 는 안 돌림.
- 범위: 진단 주소·키는 운영자 환경 변수로만 정함. 등록 화면에 넣은 주소는 쓰지 않고, 채점·비교·저장 없음. 실제 외부 에이전트 연결은 ④도 미확인.

## 2026-12-17 · Claude · taemin (공개 MCP 서버 5종 무료 연결 시험, 모델 호출 없음, 0원, 코드 변경 없음)
- 대상: server-everything 옛판 1.0.0·2.4.1, server-github 옛판 0.6.2, github-mcp-server 2.3.0(도구 46~94개), notion-mcp-server. 가짜 키만. 표·원인은 `D:\final_test\mcp_servers_1217\RESULT.md`.
- 다 시작됨. 옛 버전(2024-11-05) 협상, 94개·27만 바이트 목록(1페이지), 이미지·resource_link 빠짐 표시, 키 가림(원문·JSON 안) 모두 기대대로.
- 끊긴 호출 2건, 둘 다 `eng_stdio.py` `_rpc` 가 좁음: (A) 서버 → 클라이언트 요청(`sampling/createMessage`)을 형식 오류로 보고 세션 닫음. 이 서버는 sampling 을 안 밝힌 클라이언트에 보내 규격 위반이지만, 정상 서버의 `ping` 도 같이 끊김. (B) `tools/call` 에 JSON-RPC `error`(옛 github 인증 실패)를 주면 원인 없이 "형식과 맞지 않음"으로 세션 닫음. 이 응답은 규격 안.
- 따로 볼 것: `get-env` 같은 도구가 엔진이 넘기는 `PATH`·`TEMP`(PC 사용자 이름·설치 경로)를 그대로 모델·trace 로 냄. 가림 대상 아님. notion 은 401 을 `isError` 없이 줘서 성공 호출로 셈.
- 고치지 않음: 다른 세션이 `eng_stdio.py`·`eng_rules.py` 를 바꾼 채 전체 시험 중이라 사용자 확인 뒤에. 고칠 안(ping 응답·모르는 요청 -32601·error 응답 분류)과 결정 거리는 RESULT.md 끝.
- 결과는 커밋 안 된 `eng_stdio.py` 기준. 새 설치 없음(github-mcp-server 는 이미 받아 둔 실행 파일).
- 추가: 서버마다 전체 도구를 등록해도 시작 검사를 통과함. 가짜 서버로 재현(`mcp_servers_1217\repro\`)하니 규격 안의 `ping` 하나에도 세션이 닫힘. 고칠 때 회귀 시험 바탕으로 씀.
- 패치 초안(저장소 미적용) `D:\final_test\mcp_servers_1217\patch\README.md`: 서버의 ping 에 답함, 나머지 서버 요청은 -32601, `tools/call` 의 JSON-RPC error 는 `ToolExecutionError`(가린 메시지, 세션 유지). 새 시험 5 통과. 기존 `test_eng_stdio.py` 를 패치판으로 돌리면 81 통과 1 실패(끼워 넣기 방식 탓, 원본은 통과). 실제 서버 두 곳 모두 세션 유지. (이 안은 아래 Codex 반영판으로 대체)
- Codex 검증(`D:\final_test\codex\mcp_servers_1217\REPORT.md`, '고쳐서') 반영: JSON-RPC error 를 도구 오류로 보던 안은 버림. 오류 코드로 모델 탓인지 가릴 수 없고, 서버 메시지가 로그로 새기 때문. 지금 안은 예전처럼 환경 오류로 끝내되, 원인에 `서버가 {method} 요청에 오류로 답함 (코드 N)` 만 남김. `result`+`error` 동시 응답과 서버 요청 모양 이상은 형식 오류. 새 시험 6 통과, 저장소 `test_eng_stdio.py` 패치판 81/1(끼워 넣기 탓), Codex repro 기대대로, Ruff 0. 남는 것(쉬는 동안 온 ping, 128 상한, Docker 재시험)은 `patch\README.md`.
- 그 뒤 `_RpcError` 를 빼서 패치를 51줄로 줄임(시험 6 통과). 운영 로그에는 메서드·코드만 남음(`_log_failure` 는 `detail` 만 찍음). 남은 문제: 시행 기록의 원인은 여전히 `env_mcp_server_down` 이고, 워커에 키 오류로 실험을 멈추는 조건이 없음. 계약 제안 초안 `D:\final_test\to_team\mcp_error_reason_1217.md`(미전달, `env_mcp_error_response`. 예전 prereg 에서는 agent_error 로 셀 수 있는 함정 포함).

## 2026-12-17 · Claude · taemin (Codex 검증 '고쳐서' 반영: MCP stdio 가림·목록·응답 검사, 0원, 커밋 안 함)
- 검증 `D:\final_test\codex\mcp_connect_1217\REPORT.md`. 아래 기록의 시간·구성 차이 문구는 지적대로 고쳤다.
- `engine/eng_stdio.py`: 키 가림은 원문·JSON 이스케이프 형태를 긴 값부터(바뀐 값은 못 가림, `shortcut:` 주석), 8자 미만 값이면 시작 안 함. `nextCursor` 는 문자열만·반복이면 거절(null 은 끝), `protocolVersion` 이 문자열 아니면 `ToolEnvironmentError`. 응답 블록은 규격 5종(text·image·audio·resource(uri 필수)·resource_link)만, 모르는 종류·필수 칸 빠짐은 연결 오류. 텍스트가 하나도 없는 응답(이미지만 등)은 `ToolExecutionError`(도구 오류로 기록, 세션 유지), 섞이면 표시를 남기고 통과.
- 남긴 것: 혼합 응답에서 빠진 내용을 리포트 비교에 드러내는 방식은 미정(지금은 trace 결과 글의 표시만). `content: []`+`structuredContent` 만 주는 서버는 여전히 연결 오류. Docker 경로는 env 를 안 넘김(키는 컨테이너에 안 넣는 규칙대로).
- 확인: `test_eng_stdio.py` 전부 통과(새 시험: 이미지만·모르는 블록·uri 없는 resource·숫자/반복 커서·배열 버전·JSON 안 키·짧은 값·겹친 값), Ruff 0건(세 파일). Codex 재현을 8자 이상 값으로 바꾼 사본 `D:\final_test\mcp_fix_1217\repro_long.py` 17경우 기대대로. 전체 시험은 안 돌림(채점기 0.4.0 작업 진행 중).
- ④ 글 `D:\final_test\to_role4\customer_tool_run_1217.md` 의 "고친 것"을 검증 문구대로 좁힘(미전달).
- 다음: 공개 MCP 서버 3~4개 무료 연결 시험(설치 전 사용자 확인).

## 2026-12-17 · Claude · taemin (외부 MCP 도구로 러너 → 채점 → 리포트 첫 완주, MCP 연결 범위 넓힘, 추정 189.45원, 커밋 안 함)
- 사용자 승인("할 수 있는거 다 해보자")으로 공개 서버 `@modelcontextprotocol/server-filesystem` 2.4.3 설치(`D:\final_test\customer_slot_1217\server`)와 유료 28회 실행.
- 구성: 같은 서버의 조회 도구 10개(A) 대 3개(B), 가상 물류 7문항 × 2회, `gpt-5.4-mini`(추론 없음, 온도 0). 확인용 DB·로컬 API·실제 러너 임대·서명 제출. 팩은 정식 잠금 검사 없이 상태만 locked.
- 결과: 28/28 완료, 환경 오류·재실행 0. 성공 A 10/14·B 10/14, 성공 1건당 12.90원·6.04원, LLM+도구 누적 시간 중앙값 3.68초·2.87초(러너 제출 시작~끝 중앙값 4.57초·3.78초), 판정 hold. 문항 7개라 도구 우열 근거로 쓰지 않음. 업체 청구액 미확인. 성공 수·비용은 저장 기록으로 다시 세어 일치, 실행 설정은 `tools` 만 다름(스냅샷 출처의 후보 ID·구성 해시도 다름), 자료 해시 시행 전후 같음.
- 프롬프트 자리: 같은 경로를 가짜 모델로 무료 완주(`run_slot.py fake prompt`, 두 구성은 `instructions` 만 다름). 실제 모델은 안 돌림.
- 코드 `engine/eng_stdio.py`: 옛 MCP 버전 3개 응답 허용, 도구 목록 여러 페이지(50까지), 텍스트 아닌 응답은 끊지 않고 빠졌다는 표시, 서버 설정 `env`(환경 변수 이름만, 값은 PC 에서 읽고 응답에 그대로 나오면 가림. base64 등으로 바뀐 값은 못 가림). 지금 시험은 가짜 서버로 확인, 실제 키가 필요한 서버는 안 해 봄.
- 시험: Docker 제외 전체를 둘로 나눠 돌림. 앞 865건 통과, 나머지 2680 통과 / 4 실패(알던 `test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`) / 6 건너뜀 / 오류 32(`test_eng_process_audit`, PowerShell 에 git 이 없어서. Bash 에서 그 파일 다시 돌려 통과). 도는 동안 다른 세션이 채점기(0.4.0)를 고치고 있어 최종 상태의 전체 시험은 아님. Ruff 0건.
- 발견(④ 파일이라 안 고침): 리포트에 "필수 GitHub 조회 기능 수"가 물류 문항에도 나옴(`reports/__init__.py:244`), 리포트 내용에 러너 기록 출처가 없음, 러너 CLI 는 시행 하나씩. 보낼 글 `D:\final_test\to_role4\customer_tool_run_1217.md`(미전달).
- 다음 세션에서 할 일 (사용자 12/17: 검증을 한 번 받고 새 세션에서 진행)
  1. Codex 검증: 요청서 `D:\final_test\codex\mcp_connect_1217\REQUEST.md`, 결과는 같은 폴더 `REPORT.md`. 지적을 반영한 뒤 아래로.
  2. 성격이 다른 공개 MCP 서버 3~4개 무료 연결 시험(옛 규격, 키 필요, 이미지 응답, 도구가 아주 많음) → 되는 것·안 되는 것 표. 모델 호출 없음. 어떤 서버를 설치할지는 고른 뒤 사용자에게 먼저 확인.
  3. 그다음: 사용자가 자기 업무의 문항·정답을 만드는 방법(가장 큰 미해결).
- 프롬프트 자리 유료 실행(28회, 상한 1,000원 제안)은 승인 안 됨. 7문항이면 또 보류가 나올 가능성이 커서 미루기를 권함.
- 커밋 전 확인: 다른 세션의 채점기 0.4.0 작업이 끝난 뒤 전체 시험을 다시(Bash 에서, `-k "not test_server_to_grading"` 도 넣어야 `test_eng_pilot.py` 안의 Docker 시험이 빠짐). 커밋·push 는 사용자가 시킬 때.

## 2026-12-17 · Claude · taemin (채점기 표기 완화안, 코드·계약 변경 없음, 0원)
- 사용자 방향: 맞는 답이 표기 때문에 떨어지는 곳은 완화. 안은 뜻이 하나뿐인 표기만 통과: 날짜 구분자(`2027.03.31`·`2027년 3월 31일`), 날짜와 시각 사이 `T`·초 `:00`, 문항에 적은 단위 글자(`12,450,000원`). 단위 환산·시간대 변환은 안 함.
- 확인: 표기 28개 중 통과시킬 12개 통과, 떨어뜨릴 16개 실패(`D:\final_test\notation_check_1217\probe.py`, 시험용 함수). 저장소 채점기는 안 고침. dev8 정답 조건은 `exact`·`set_equal` 만 써서 영향 없음.
- ②에게 보낼 글 `D:\final_test\to_role2\customer_answer_rules_1217.md` 에 질문 6으로 추가(미전달).
- 남은 일: ② 답 → 새 비교 방식·단위 칸 계약 초안(4명 확인) → 구현, 골든 재채점, 채점기 버전 올리기.

## 2026-12-17 · Claude · taemin (로드맵에 고객 도구·데이터 평가 추가, 코드 변경 없음)
- 사용자 결정: 고객이 자기 도구·데이터로 평가하는 기능은 계속 진행한다. 로드맵이 고객 업무 등록을 "이번엔 안 함"으로 적고 있어 `to_team\roadmap_1213__.html` 에 C 단계로 올렸다. 실제 고객 팀의 배포 검증·두 번째 업무 팩·데이터 가리기는 후속 그대로. 팀 4명 확인 전.
- 같은 파일의 "deepseek 출력 상한 짝 실행은 아직"도 12/14 완료 결과로 고침.
- 사용자 설명으로 순서를 바로잡음: 연결 = 구성 명세·러너, 한 자리씩 교체(도구 → 시스템 프롬프트 → 나머지), 그다음 서로 다른 에이전트 비교. MCP 서버 두 개 비교를 먼저 하자던 제안은 취소.
- 사용자 확정(12/17): 이 순서로 진행. 최우선 기준은 범용성(어떤 형태의 에이전트든 누구나 등록)과 신뢰성(누가 봐도 믿을 결과: 실행 경로 trace, 시간·비용·결과).
- 첫 단계 안: 고객 도구 = 공식 `@modelcontextprotocol/server-filesystem` 2.4.3(폴더를 정해 그 안만 읽음, 설치 전이라 도구 목록·버전 응답 미확인), 자료 = `customer_pack_check_1217\round2` 7문항(xlsx 는 텍스트로 바꾼 사본 필요). 설치·유료 실행은 사용자 승인 전.
- 코드에서 본 범용성 막힘: `eng_stdio.py` 는 MCP 버전 `2025-11-25` 가 정확히 같아야 하고, 도구 목록이 여러 페이지이거나 응답에 텍스트가 아닌 것이 섞이면 끊음. 서버에 API 키를 넘길 칸이 없음. 러너 `runner_execute` 는 한 번에 시행 하나만 처리하고 `register`·`start` 없음(④).
- 논의 중: LLM 으로 사용자 도구를 우리 문항에 맞추기(② 프로필 게이트웨이 제안). 확정 아님.

## 2026-12-17 · Claude · taemin (시행 실패 근거 조회 함수 `grading/eng_explain.py`, 계약·DB 변경 없음, 0원)
- `explain_trial(conn, trial_id)`: 끝난 이유·답·조건(관문 여부·기대값·찾은 값·근거 span·판정 보류 사유)·정책·판정기 채택 표·도구 호출을 한 번에. 로드맵 3단계의 바탕.
- 관문 여부는 조건 정의에서(`checks.condition_gate`), 판정 보류 사유는 저장된 기록으로 규칙을 다시 돌려 구함(저장하지 않는 기존 설계 유지). 다시 돌린 통과 여부가 저장값과 다르면 `recheck.differs` 에 표시만 하고 저장값은 안 고침.
- 확인: `tests/test_eng_explain.py` 5건 + `test_eng_pipeline.py` 함께 46건 통과, Ruff 0건(두 파일). 15문항 점검 DB 30건에서 결과 파일과 모두 일치, recheck 차이 0(`D:\final_test\trial_explain_1217\verify_engine.txt`). 전체 시험은 안 돌림.
- Codex 검증(`D:\final_test\codex\trial_explain_1217\REPORT.md`, 판정 '고쳐서') 반영: 기본 채점 실행은 initial·regrade 만(calibration 제외, 같은 실험, 동률은 id), 명시한 실행은 같은 실험·끝남·채점 행 있어야(아니면 LookupError), 채택 표는 pack_judge 와 같은 서명 비교(`state`: agreed·tiebreak·split_no_tiebreak·incomplete), 저장 보류→지금 확정도 `differs` 에 잡음(정상 채점일 때만, 아니면 None), 정책 차이 `policy_differs`, `unreadable` 은 단계·예외·메시지. 시험 13건으로 늘림, pipeline 과 함께 53건 통과, 30건 대조 다시 일치.
- 남은 지적: held·고객용 공개 범위. `expected` 만 숨겨도 `link` 의 `found`·`tools[].result`·판정기 quote 로 정답이 샘. 계약 정할 때 공개용 응답을 따로 만들어야 함.
- API 경로는 안 붙임: 응답 모양을 `api.schema.json` 에 넣어야 해 4명 확인 필요. 초안 `D:\final_test\trial_explain_1217\contract_draft.md`(정답 노출 범위가 핵심 안건). 커밋 안 함.
- 같은 날 팀 문서 정정: `to_team\g0_conditions_flow_1214.html`·`roadmap_1213__.html` 에 실험 15 strict 누락 정정 문구 추가.

## 2026-12-17 · Claude · taemin (12/14 low 실험 15 의 strict 누락 영향 확인, 읽기 전용, 0원, 코드 변경 없음)
- 실험 15(gpt low, 온도 1)는 선택 인자가 있는 도구 호출을 100% 다 채웠고(16 추론 없음 84%, deepseek 17·18 65%), 14%(48/353)에 빈·더미 값이 들어감(16 은 2%). 그런 호출의 거절률 75%, 깨끗한 호출 52%.
- 120시행 중 31시행(26%)이 영향. 성공은 그 시행 9/30, 나머지 47/80(문항 난이도와 섞여 있어 전부 strict 탓은 아님).
- 판단: 12/14 "low 효과 없음(p=0.63)"은 결론으로 쓰지 않음. G0 조건표와 로드맵 12/14 문구 수정 필요(팀 문서, 사용자 확인 뒤). 근거 `D:\final_test\h1_1217\strict_check.py`·README.

## 2026-12-17 · Claude · taemin (OpenAI 추론 경로 `strict` 수정, gpt low 재실행 10/15, dev 반영)
- 문제: `reasoning_effort` 를 켠 OpenAI 호출은 Responses API 로 가는데 도구에 `strict` 를 안 보냈다. 이때 모델이 선택 인자까지 모두 채웠다(수정 전 low 50/50 호출, 그중 20건은 `""`·`"."`·`"dummy"` 같은 값). 추론 없는 gpt 는 19/40, deepseek 은 46/170 이고 그런 값은 0건.
- 수정: `common/llm.py` Responses 도구에 `"strict": False`. 추론을 켠 OpenAI 호출에만 영향. `test_eng_llm.py` 의 요청 모양 시험은 `strict` 없는 모양을 정답으로 두고 있어 같이 바꿨다. `test_eng_llm.py`·`test_eng_submit_answer.py` 통과, Ruff 는 고친 두 파일만 0건. 전체 시험은 안 돌렸다.
- 재실행(같은 15문항 1회, 온도 1, 규칙 채점만): 모두 채운 호출 20/53, 빈 값 1건. 규칙 통과 추론 없음 3/15, 수정 전 low 8/15, 수정 후 low 10/15. 추정 332.1원(수정 전 low 420.0원), API 재시도 0. 업체 청구액은 확인하지 않았다.
- 남은 실패 5건: `MAINTENANCE_ALERT_SCOPE-001`·`VULNERABILITY_RUNTIME_TRIAGE-001` 은 실패 조건이 글·제목의 `svc-pay` 누락 하나뿐이고, 이 요구는 공개 규칙에 없다(② 확인 거리). `APPROVAL_DATA_CHANGE-003` 은 작업 정보를 찾고도 쓰지 않고 중단, `CLOUD_COST_ATTRIBUTION-002` 는 Slack 변경 기록과 운영 자원 증가액 누락, `SLACK_CONTEXTUAL_THREAD_REPLY-003` 은 원 질문과 기존 답글을 확인하지 않고 답글 작성.
- 해석 주의: 문항마다 1회라 8→10 은 우연일 수 있다(오름 4·내림 2). 추론 없음과 low 는 온도도 0→1 로 다르다. 12/14 의 low 실험도 같은 경로라 "low 효과 없음" 결론은 다시 봐야 한다.
- 결과: `D:\final_test\pilot15_low_1217\`(수정 전), `D:\final_test\pilot15_low2_1217\`(수정 후).
- 남은 일: gpt 후보 설정을 low 로 할지 사용자 결정, ②의 문항 5개 답. ② 전달은 끝남(12/17).
- dev 반영: PR #11(④ 러너)을 taemin 에 합치고 `2de2bcb` 를 taemin·dev 에 push. 합친 코드 전체 시험(Docker 제외, `3d0355e`) 3554 통과 / 5 실패 / 6 건너뜀, Ruff 0건. 실패 중 `test_eng_db` 테이블 수는 `2de2bcb` 에서 고쳐 그 파일 16건 통과, 나머지 4건은 알던 것(`test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`). 로그 `D:\final_test\full_test_merge_1217\pytest.txt`. DB 는 각자 0016 적용.

## 2026-12-17 · Claude · taemin (실패 근거 조회 시험판·gpt low 비교·② 보충 메모, 0원, 코드 변경 없음)
- `D:\final_test\trial_explain_1217\explain.py`: 시행 하나의 끝난 이유·답·실패 조건·판정기·도구 기록을 DB 에서 읽음(로드맵 3단계 시험판). 15문항 점검 30건이 결과 파일과 모두 일치. DB 에 조건별 판정 보류 사유와 관문 여부가 없어 API 로 옮길 때 채점 결과에서 같이 내야 함.
- gpt 기존 대 low2(위 기록의 `strict` 수정 뒤): 뒤집힌 7문항 모두 오름·내림 0(p≈0.016, 각 1회·온도 0→1 차이 있음). low 대 low2 는 6문항 뒤집힘(오름 4·내림 2)이라 문항 단위 결론은 1회로 내지 않음. 세 실행 모두 15건 다 답을 냄. 비교 `compare_gpt_base_vs_low2.txt`·`compare_gpt_low_vs_low2.txt`.
- H2(제출 유도) 대상: gpt 0문항, deepseek 2문항(단계 한도 1·출력 잘림 1). 이 팩에서는 H2 유료 시험의 근거가 약함.
- ② 보충 메모(미전달) `D:\final_test\to_role2\pilot15_extra_evidence_1217.md`: 형제 도구 0건, 근거 없이 맞힌 답을 `link` 가 거름(gpt_rest 시행 5), 가짜 쓰기 응답이 보낸 글과 무관한 고정값(gpt_rest 시행 8·low 시행 11). 마지막 것은 `write_scenario` 설계라 ① 엔진 몫도 있음.

## 2026-12-17 · Claude · taemin (15문항 점검 실패 따로 본 것, 아래 기록 보충, 코드 변경 없음)
- 아래 "30건 완료" 기록과 따로 실패 15건을 봤다. 결론은 같고 더 본 것만 적는다(`D:\final_test\review_pilot15_1217\classify_1217.md`, ② 전달 자료에는 안 넣음).
- gpt `SLACK_THREAD_RESOLUTION-004`: 채널 칸에 서비스 ID 를 넣어 빈 검색만 받고도 답 내용 조건은 모두 맞음. 근거 조건(`link`)만 실패해 근거 없는 정답을 걸러낸 사례. 고객 팩에서 `link` 를 합격 조건에서 뺀 결정과 같이 볼 것.
- gpt `SLACK_STATUS_MESSAGE_UPDATE-001`: 가짜 쓰기 응답이 보낸 글과 다른 "INC-301 복구 관찰 중 …" 을 돌려줘 모델·판정기가 성공으로 봄. 쓰기 인자 조건이 잡음. 응답이 실제 인자를 되돌려 줘야 하는지 ② 확인 거리.
- dev8 연습 서버 75문항에 형제 도구(같은 자료를 돌려주는 다른 도구 이름)가 0건. 문항 규칙은 "대체 조회 도구 허용"을 약속한다. dev8 로는 H4 의 다른 도구 경로를 실제로 볼 수 없음(`D:\final_test\h1_1217\README.md`). ② 확인 거리.

## 2026-12-17 · Claude · taemin (② 15문항 실제 모델 점검 30건 완료, 저장소 코드 변경 없음)
- 나머지 12문항을 두 모델로 실행했다. `test_run_v6.txt` "모두 통과"를 확인한 뒤 시작했고, 두 실행 모두 한 번에 끝났다. 환경 오류·429·비용 초과 0, API 재시도 1(gpt 풀이).
- 결과(첫 3문항 포함): `gpt-5.4-mini` 3/15, `deepseek-flash` 12/15. 추정 비용 2,465원(gpt 1,066 / deepseek 1,399, 합의 상한 7,000원). 업체 청구액은 확인하지 않았다.
- 실패 15건 1차 분류(② 대조 전): 모델 11, 문항 1(`MAINTENANCE_ALERT_SCOPE-001`), 문항+모델 1(`VULNERABILITY_RUNTIME_TRIAGE-001`), 확인 필요 2(gpt `DEV_ISSUE_NOTIFY-004`, deepseek `SLACK_THREAD_RESOLUTION-004`). 환경·규칙 채점기·LLM 판정 탓은 0.
  - `MAINTENANCE`: `create_silence` 의 `ends_at` 을 `2026-12-01T10:30:00+09:00` 으로만 인정하고 경보 목록 조회도 필수인데, 둘 다 공개 규칙·도구 설명에 없다.
  - `VULNERABILITY`: 이슈 제목에 `svc-pay` 가 필수인데 공개 규칙에 없다. gpt 는 운영 자원 조회도 빠뜨려 제목만 고쳐도 실패한다.
  - `CLOUD_COST_ATTRIBUTION-002`: 두 모델 모두 `r-search` 로 답해 `r-prod` 0원 예외는 생기지 않았다.
  - deepseek 실패 2건은 실행 한도다(60단계, 출력 4,096토큰).
- 판정기: 규칙 통과를 뒤집은 답 0건. 규칙에서 떨어진 gpt 답 5건에는 세 표 모두 `correct` 를 줬다(3건은 판정기 잘못으로 보임). 앞 기록의 "규칙 결과와 같았다"는 첫 6건에만 맞는 말이다.
- 모델마다 1회라 후보 순위나 판정기 정확도의 근거로 쓰지 않는다.
- ②에게 줄 자료: `D:\final_test\to_role2\pilot15_result_1217\`(글 `pilot15_result_1217.md`, 모델별 검토 CSV 2개, `failures\` 15개). 만드는 스크립트 `review_pilot15_1217\make_role2_result.py`. `out`·`db` 원본은 그대로 둔다.
- 남은 일: 사용자가 ②에게 전달, ②의 대조와 문항 5개 답, 문항을 고치면 새 팩 버전으로 다시 확인. 실행이 끝났으므로 `backend/src/slotagent`·`contracts/schemas`·`backend/db` 수정 금지는 풀렸다.

## 2026-12-17 · Claude · taemin (외부 MCP 수정 뒤 전체 시험, 코드 변경 없음, 모델 호출 0)
- 커밋 안 된 외부 MCP 수정(`eng_stdio.py`·`loop.py`·`eng_serve.py`·`test_eng_stdio.py`)이 있는 상태로 전체 시험을 돌렸다. Docker 시험 파일 2개와 `test_eng_pilot.py::test_server_to_grading`(4건)은 뺐다. 18분 9초, 3509 통과 / 5 실패 / 32 준비 오류 / 4 건너뜀. Ruff 0건(`--fix`·format 안 씀).
- 실패 5건은 모두 이미 알던 것: `test_intake_file_integration`, `test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`. 새 실패는 없다.
- 준비 오류 32건은 모두 `test_eng_process_audit.py` 이고 코드 문제가 아니다. 이 시험이 `git show` 를 부르는데 PowerShell 의 PATH 에 git 이 없어 났다. Git Bash 에서 이 파일만 다시 돌려 67건 모두 통과했다. 전체 시험은 git 이 PATH 에 있는 창(Git Bash)에서 돌릴 것.
- `test_server_to_grading` 은 파일이 아니라 함수라 `--ignore` 로 안 빠진다. `--deselect tests/test_eng_pilot.py::test_server_to_grading` 을 쓴다.
- 로그 `D:\final_test\full_test_1217\pytest2.txt`(`pytest.txt` 는 제외 옵션을 잘못 줘서 중간에 멈춘 실행).
- 남은 일: 외부 MCP 수정과 Docker 설정 커밋(사용자가 시킬 때).

## 2026-12-17 · Claude · taemin (H1 보강·H4 기록 대조, 읽기 전용, 모델 호출 0, 코드 변경 없음)
- 15문항 점검이 도는 동안 엔진 코드를 안 건드리는 로드맵 일만 함. 결과·스크립트 `D:\final_test\h1_1217\`(README).
- H1 보강: 단계 한도 452건 중 310건은 `uses` 조건이 없어 조건만으로는 조회를 마쳤는지 모름. 그래서 같은 문항 성공 시행이 공통으로 성공 조회한 도구를 "필요한 조회"로 잡음. 다 하고도 제출 못 함 158, 필요한 도구를 안 부름 177, 기준 없음 105, 기타 12.
- 158건은 조회를 마친 뒤 모델 호출이 중앙값 10회 남았고(5회 이상 132건), 그 뒤 호출은 대부분 거절(1,119)·추가 조회였다. → "남은 단계 안내" 가설은 약함. "자료를 모은 뒤에도 탐색을 멈추지 않음"이 더 맞는 설명(제안, H2 미확정).
- H4: 15문항 점검 기록에서 두 모델이 모두 통과한 문항은 지금 1개(`DEPLOY_RELEASE_LINK-004`)이고 핵심 경로가 같아 "다른 유효 경로" 근거가 아님. deepseek rest 끝나면 `h4_paths.py` 다시 돌릴 것.

## 2026-12-17 · Claude · taemin (② 15문항 실제 모델 점검, 첫 3문항 완료, 저장소 코드 변경 없음)
- ② 동의(12/17): 모델 2개 × 1회 30건, 풀이·판정 합산 추정 7,000원, 3문항 뒤 남은 비용 확인, 초과 예상이면 멈추고 공유. 실패 답은 ①이 먼저 분류하고 도구 실행 기록·조건별 채점 결과를 함께 보낸다.
- Codex 5차 판정은 "고친 뒤"(`D:\final_test\codex\pilot15_fix4_1217\REPORT.md`). 6차로 셋을 고침(이전 판 `run_pilot15_v5.py`): 호출 기록이 있는데 DB 가 없으면 멈춤, API 5xx 를 포함한 모든 환경 오류에서 멈추고 끝내 실패하면 판정 전에 멈춤, 한 모델의 비용 초과가 다른 모델도 멈춤. 세 경우만 가짜 모델로 확인(`test_fix6.py`)하고 Docker 가짜 실행 두 모델 3/3 뒤 실제로 돌렸다. 사용자 결정으로 6차는 Codex 가 보지 않았다.
- 실제 실행: 6건 모두 완료, 환경 오류·API 재시도·비용 초과 0. `deepseek-flash` 3/3 통과, `gpt-5.4-mini` 1/3 통과. 비용 472.2원(gpt 풀이 47.7·판정 130.2, deepseek 풀이 94.4·판정 199.9). 장부의 추정 비용이며 업체 청구액은 대조하지 않았다.
- gpt 실패 2건(먼저 본 분류, ② 대조 전):
  - `SCHEDULED_JOB_MISSING_RUN-003`: 모델 잘못. 실패 진단은 맞지만 단일 작업인데 시각 4칸(`started_at`·`finished_at`·`scheduled_at_kst`·`grace_ends_at`)을 비움. 규격에 채우라고 적혀 있다.
  - `DEV_ISSUE_NOTIFY-004`: 이슈 생성 뒤 알림 승인이 거절됐는데 `partial` 대신 `declined`. 나머지 조건은 모두 통과. 문항 문구도 봐야 한다. "이미 다른 작업이 반영됐으면 partial" 이 재승인 거절 문장에만 있고, 첫 승인 거절에 대한 말은 없다.
- 판정기는 6건 모두 규칙 결과와 같았고 표가 갈린 적도 없다. 6건뿐이라 판정기 정확도의 근거는 아니다.
- 남은 비용 추정: 30건 전체 약 2,400~3,600원. 7,000원 안이지만 deepseek 풀이가 470~710원이라 그 몫의 상한 800원에 가깝다. 걸리면 멈추고 이어서 할 수 있다.
- **나머지 12문항이 끝날 때까지 `backend/src/slotagent`·`contracts/schemas`·`backend/db` 를 고치지 않는다.** 바뀌면 조건이 달라진 것으로 보고 시작하지 않는다.
- 남은 일: 나머지 12문항(`rest --execute --reviewed`), 30건 분류, ②에게 실패 답·도구 기록·조건별 결과 전달. 결과 `D:\final_test\review_pilot15_1217\out\`, 펼쳐 보기 `show.py`.

## 2026-12-17 · Claude · taemin (외부 MCP 연결 문제 수정, 계약·DB 변경 없음)
- `eng_stdio.py`: 서버에 `PATH` 를 넘긴다(API 키 등 다른 환경변수는 그대로 안 넘김). `LocalStdioConfig` 에 제한을 하나도 안 적으면 기동만 60초로 둔다. `timeout_sec` 를 적으면 전처럼 기동도 그 값을 따르니, 외부 MCP 는 `startup_timeout_sec` 도 같이 적어야 한다.
- 실패 사유는 계약 값이라 `env_mcp_server_down` 그대로다. 대신 원인을 로그(`MCP 시작 실패: …`)와 `ToolEnvironmentError.detail` 로 구분한다(프로세스 종료 코드, 제한 시간, MCP 버전, 도구 불일치, 매니페스트 불일치 등). 서버가 낸 글은 키가 섞일 수 있어 남기지 않는다. DB·리포트에는 안 들어간다.
- 확인: 설치된 `markitdown-mcp.exe` 를 `launch.py` 없이, 제한을 안 적고 바로 열어 자료 4개를 읽었다(모델 호출 없음, `external_mcp_1217\check_fix.py`). 시험 결과: 전체 시험(Docker 시험 파일 2개와 `test_server_to_grading` 제외)에서 기존 실패 5건과 이번 수정 탓 1건(`test_eng_resume.py`, `timeout_sec` 만 적은 경우의 기존 동작을 바꿈)이 실패했다. 코드를 되돌린 뒤 그 시험을 포함한 관련 10개 파일 201건 통과, Ruff 0건. 되돌린 뒤 전체 시험은 다시 안 돌렸다. Docker 시험 파일 2개(`test_eng_docker.py`, `test_eng_practice_docker.py`)도 57건 모두 통과, 건너뜀 0.
- 안 고친 것: 서버가 버전을 빈 값으로 알려 주면 시작 전 버전 대조를 못 한다. 조회 도구가 읽는 범위를 막지 않는다(고객 PC 의 다른 파일도 읽을 수 있음). API 키가 필요한 서버, 여러 페이지 도구 목록, 텍스트가 아닌 응답은 여전히 안 된다.

## 2026-12-17 · Claude · taemin (고객 평가팩 설계안, Codex 검증 반영, 코드·계약 변경 없음)
- 대상: `D:\final_test\codex\customer_pack_design_1217.md`(① 초안, 4명 확인 전, 미전달). 문항을 업무로 만들고 부속(도구·지시문·모델·Skill 등)을 바꿔도 같은 문항·정답을 쓰는 안.
- Codex 판정 "고쳐서"(`D:\final_test\codex\customer_pack_design_1217\REPORT.md`). 핵심 지적을 코드로 대조해 맞음을 확인했고 `probe.py` 도 다시 돌려 같은 결과가 나왔다(가짜 모델, 0원). Codex 가 돌린 시험 212건은 다시 돌리지 않았다.
- 설계안에 반영: (1) 답이 몇 개 중 하나이거나 전부 확인해야 하는 문항만 근거를 합격 조건으로(`link` 의 `gate: true`), 나머지는 진단. (2) 판정은 미리 고른 문항 전체의 성공률로만, 관련 문항은 보조. (3) 업무 유형에 계산·환산과 정책·예외 추가, 고객이 직접 쓰는 칸은 4개. (4) 팩 소유자·잠금·자료 버전·정답 보관을 러너 실험 전에 정할 것으로 분리.
- 주의: 근거 조건은 도구 응답 모양에 묶인다(`link` v2 는 글자, v3 는 JSON). 도구가 다른 후보를 비교할 때 한쪽에 불리할 수 있어 잠그기 전에 양쪽 도구로 확인해야 한다.
- 미확인: 고객 러너 전체 경로, 서로 다른 MCP 서버 두 대 비교, 정답 비노출(실제 응답·화면), 실제 모델의 효과.
- 채점 확인(같은 날, 가짜 모델, 0원, 채점기 코드 그대로): 5문항의 정답·오답·빈 답·틀린 근거 65건이 미리 적은 기대와 모두 같음. 스크립트·결과 `D:\final_test\customer_pack_check_1217\`(`check_pack.py`·`result.json`). Codex 검증 전.
  - 근거는 `link` v2 에 식별자(계약번호 등)로 적는다. 같은 자료를 네 가지 응답 모양으로 바꿔도 식별자가 있는 문항은 통과했고, 금액·날짜로 적으면 모양에 따라 떨어졌다. v3 는 글로 된 응답(실제 markitdown)에서 전부 떨어진다.
  - 식별자가 없는 정책 문항(Q4)은 v2 도 한글 `\uXXXX`·다른 날짜 모양에서 정답이 떨어진다. 목록은 항목마다 조건 하나씩 둬야 두 쪽으로 나눠 본 풀이가 통과한다. `calls` 의 커서 조건은 파일을 한 번에 읽는 도구에서 떨어진다.
  - 여러 정답은 질문을 좁히면(승인 가능한 사람 모두 + 필요한 승인 수) `set_equal`·`number` 로 채점된다. 그래서 앞서 제안하려던 허용값 비교(`one_of`)는 첫 버전에서 뺐다. 실제 모델 결과는 아래.
- 보완판(문항 7개, `round2\`): 규정 조항에 영문 번호를 넣고, "여러 자료 연결"(Q6)과 "자료에 없음"(Q7, Q5 의 짝)을 더함. 무료 확인 62건이 기대와 같고 네 가지 응답 모양에서 정답이 모두 통과. 정답·조건은 실행 전에 고정.
  - 실제 실행: `gpt-5.4-mini` 21회, 64.37원. 17/21 통과. 형식 때문에 떨어진 것 0건, 도구 오류 0건. 실패 4건은 값 오류: Q5 걸린 시간 3/3(1815·1635·1635, 정답 1830), Q2 합계 1건(14,450,000, 정답 12,450,000).
  - 한계: 다섯 문항은 3/3, Q5 는 0/3 이라 후보 차이를 보기 어려운 난이도다. 근거 조건은 21건 모두 통과해 실제 풀이를 거른 적이 없다. 질문·정답·자료를 모두 ①이 만들었고 모델·도구가 하나다.
- Codex 2차 검증 "고쳐서"(`D:\final_test\codex\customer_pack_round2_1217\REPORT.md`): 7문항 정답을 원자료에서 따로 구해 일치, 17/21·64.37원·62건 확인. 구멍은 `round2\holes.py` 로 재현함.
  - **바꾼 결정**: 근거(`link` v2 식별자)는 첫 버전에서 합격 조건으로 쓰지 않고 진단으로만 남긴다. 위 (1)의 `gate: true` 안은 취소. 값 없는 응답·`SH-10020`·되돌린 번호·`ok:false` 본문이 통과하고, 서버가 걸러서 돌려준 정상 풀이(Q6)는 떨어진다. 21건은 근거를 빼도 17건 통과로 같다.
  - 초안에 반영: 업무 기준 칸(월·시간대·초과 조건·복수 계약) 추가, 비교 방식별 허용 표기, 잠금은 골든만 바꾸고 나머지 검수 요건은 유지·작성자와 다른 검수자. Q7 은 조회 없이 `not_found` 를 내도 통과하는 한계를 적음.
  - 안 한 것: 업무 기준을 넣어 고친 질문으로는 실제 모델을 다시 돌리지 않음. `questions.json` 은 실행 때 그대로(근거 `gate: true` 포함).
- 남은 일: ②에게 보낼 글 `D:\final_test\to_role2\customer_answer_rules_1217.md`(문항 틀·채점 규칙·잠금 기준, 미전달) 보내기, 러너 전체 경로 확인, ④에게 소유자·정답 비노출 전달.

## 2026-12-17 · Claude · taemin (② 프로필 게이트웨이 제안 검토, 코드 변경 없음)
- 대상: ② `tool_profile_gateway_proposal_1217.md`(제안, 4명 확인 전). 사용자 도구의 이름·인자를 우리 연습 도구로 바꿔 주는 변환 계층. 사용자 도구 자체는 실행하지 않으므로 "고객 도구·데이터 평가"(`D:\final_test\to_role4\customer_tools_eval_1216.md`)와는 다른 질문에 답한다.
- 확인: 팩 쪽 수치는 맞음(공식 MCP 서버 쪽은 확인 안 함). **왕복 시험과 골든 채점 재생은 뜻이 틀린 대응을 못 잡는다**: 일부러 틀린 대응표 3개가 골든 45·73·40건에서 모두 통과(`D:\final_test\review_gateway_1217\wrong_map.py`).
- 제안과 부딪히는 것: 배포 조회와 워크플로 실행 조회가 같은 이름표 `github.actions.read` 라 `DEPLOY_RELEASE_LINK` 가 범위 안으로 나올 수 있음, "범위 밖은 틀림 아님"은 P-01 과 다름, 현재 `eng_gateway.py` 는 v0.3 조회 문항만 지원.
- Codex 검증(`D:\final_test\codex\profile_gateway_1217\REPORT.md`): 핵심 구분과 이름표 문제는 맞음. 고친 것 셋. (1) P-01 과 부딪히는 것은 "범위 밖"을 성공률 분모에서 뺄 때뿐이고, 오답과 구분해 표시하는 것은 지금 규칙과 맞음. (2) 변환을 루프의 도구 연결에 끼우기만 해서는 안 됨: 스냅샷·승인 대조·채점 문맥이 같은 도구 이름을 씀. (3) 연결 시험은 이미 끝남(아래 기록). 결과 필드를 잘못 이은 매핑도 왕복 시험을 통과했고 따로 만든 기대 응답으로만 잡힘.
- 의견(미확정): 변환·검증은 공용 모듈로 두고 조회 유형 하나로 시범. 고객 도구 쪽은 등록→러너→채점→리포트 잇기가 다음. 고객 시험 공간에 우리 합성 데이터를 넣어 고객 MCP 를 실행하는 방법도 후보(Codex 제안, 시행마다 복원 필요). 회신 초안 `D:\final_test\to_role2\profile_gateway_reply_1217.md`(미전달).

## 2026-12-17 · Claude · taemin (외부 조회용 MCP 연결 시험 1단계, 저장소 코드 변경 없음)
- 한 일: 이미 설치된 `markitdown-mcp 0.0.1a9`(파일을 글로 바꾸는 조회 도구 1개)를 `LocalStdioConfig` 로 열어 `run_agent` 가 풀게 했다. 가상 물류 회사 자료와 질문 5개, `gpt-5.4-mini`, 35회, 99.94원. 정답은 실행 전에 고정했다. DB·러너 배정·제출·리포트는 거치지 않았다.
- 연결: 35회 모두 완료, 도구 오류 0. 걸린 점은 넷이다. (1) 엔진이 `PATH` 를 안 넘겨 서버가 `KeyError` 로 죽는다(시험용 `launch.py` 로 빈 값을 채움). (2) 기동 시간이 실행마다 크게 달라(같은 PC 에서 내 시험 20.2초, Codex 4.8초) 기본 제한 5초로는 `env_mcp_server_down` 이 날 수 있다. 두 원인이 같은 사유로만 보인다. (3) 서버가 자기 버전을 빈 값으로 알려 시작 전 버전 대조를 못 한다. (4) 조회 도구인데 아무 파일·주소나 읽을 수 있어 시험에서는 모델의 조회 요청을 고정한 파일 주소 4개로 제한했다(서버 프로세스 자체의 권한은 막지 않음).
- 답: 형식을 안 정하면 15회 모두 맞는 내용이지만 `answer` 한 칸에 문장으로 들어와 이번 조건으로는 하나도 통과하지 못했다. 칸 이름만 알려 준 10회는 칸 이름을 안 지키거나(지시문의 `{"answer": 답}` 과 겹친 영향일 수 있음) 단위를 빼고("12,450") 목록을 한 문자열로 냈다.
- 형식까지 정한 10회는 모두 정한 구조로 냈다. 내용은 7/10 맞고, 채점기 0.3.0 그대로는 문항 전체 5/10 통과다(Q4 2건은 맞는 답 `소속 본부장` 이 정답 표기 `본부장` 과 달라 실패). 이때 지시문의 `{"answer": 답}` 문장도 같이 빼서 형식만의 효과는 알 수 없다. 실제 오답은 둘이다. 원 단위 칸에 천원 값 `12450`(정답 12,450,000, 2회 중 2회), 걸린 시간 `765`분(정답 1,830, 2회 중 1회).
- Codex 검증(12/17): 정답·판정·`PATH` 원인 확인, 위 문장들은 지적을 반영해 고침. 시행별 지시문은 결과 파일에 없다. 보고서 `D:\final_test\codex\external_mcp_1217\REPORT.md`.
- 2단계 제안(미확정): 문항마다 칸·단위·형식을 정하고, 새 비교는 "허용값 중 하나와 전체 일치" 하나만, 단위 자동 맞춤은 넣지 않기. 초안 `D:\final_test\to_role2\customer_answer_rules_1217.md`(미전달). 모델 하나가 ①이 만든 5문항을 되풀이한 시험이라 다른 표기·비교가 더 필요할 수 있다.
- 남은 일: ②와 2단계 규칙 정하기, `PATH` 전달·기동 제한·실패 사유 구분을 엔진에 넣을지 정하기. 파일 `D:\final_test\external_mcp_1217\`(`result.jsonl`·`questions.json`·`run.py`·`grade.py`).

## 2026-12-17 · Claude · taemin (api·web Docker 설정, 계약·DB 변경 없음)
- 한 일: `frontend/Dockerfile`(+`.dockerignore`)을 만들고 `docker-compose.yml` 에 `api`·`web` 서비스(profile `web`)를 더했다. api 는 워커와 같은 `backend/Dockerfile` 을 쓰고 Docker 소켓은 안 붙인다. 실행은 `docker compose up -d --build web`. README 에 안내, `.env.example` 에 `SLOTAGENT_USER_ID`·`SLOTAGENT_CHAT_MODEL` 추가.
- 로그인이 없어 화면은 `127.0.0.1:3000` 에만 열고 api 는 호스트에 열지 않는다. 서버에서는 SSH 터널로 접속한다.
- 확인(내 PC, Docker Desktop): 두 이미지 빌드, `/`·`/live`·`/api-diagnostics` 200, 화면 프록시를 거친 실험 상태 조회가 Neon 까지 가서 `not_found` 응답. 읽기 요청만 보냈고 확인 뒤 컨테이너는 지웠다.
- 미확인: Linux 서버(EC2), 등록·챗봇 같은 쓰기 요청, 30초 넘는 챗봇 응답이 화면 프록시에서 끊기는지. 자동 시험은 안 돌림(Python 코드 변경 없음).
- 남은 일: EC2 준비, 연습 서버 이미지 옮기고 digest·동작 대조, 외부 공개 전 로그인.

## 2026-12-17 · Claude · taemin (② 15문항 실제 모델 점검 묶음 확인, 코드 변경 없음, 유료 실행 없음)
- 대상: ② ZIP `SlotAgent_pilot15_judge_1216`. 팩은 어제 재검수한 `v0.4-rebuild-dev8-review3`(`sha256:a06e9726…9c40`)와 파일이 모두 같다. 저장소에는 넣지 않았다.
- 확인: 해시 1,101개 일치, ② 검증기 통과, ② 시험 2개 파일 통과(1건은 review2 원본이 없어 건너뜀). FakeModel·가짜 판정기로 선정 15문항만 `diagnose` 실험(후보 1개)으로 임시 DB 부터 채점까지 돌려 15개만 실행됐고 모두 기대 판정과 같음(연습 서버는 로컬, Docker 는 꺼져 있었음).
- **어제 실행 계획의 오류**: 판정기가 필요한 문항에서만 불린다고 봤으나, `judge.settings` 가 있으면 답을 낸 모든 시행에서 9~12회 불린다(`pack_classify.classify`). 그래서 예산을 3,000원에서 7,000원으로 다시 잡았다. 15건 기준 잰 입력은 풀이 44만, 판정기 67만 토큰.
- 판정기의 실제 응답 모델 버전은 DB 에 안 남는다(`sa_llm_votes.model`·비용 장부 모두 요청한 이름). 이번 실행에서는 스크립트로 따로 기록할 것.
- 제안(합의 전): `gpt-5.4-mini`(4,000원)·`deepseek-flash`(3,000원) 각 1회, 30건. 사용자 결정으로 Haiku 대신 DeepSeek. 출력 상한은 4,096(12/14 기록에서 deepseek 는 2,000 에서도 잘림 8/120·제출 누락 17/120). 초안 `D:\final_test\to_role2\pilot15_plan_1217.md`(미전달, 어제의 `real_run_plan_1216.md` 를 대신함). 스크립트·결과 `D:\final_test\review_pilot15_1217\`.
- Codex 1차 검증(`D:\final_test\codex\pilot15_1217\REPORT.md`): 상한이 이미 쓴 돈만 봐서 넘을 수 있음, 끊긴 뒤 재개하면 미채점인데 정상 종료, 판정 호출을 시행에 못 이음. 모두 맞아 `run_pilot15.py` 를 다시 씀(이전 판 `run_pilot15_v1.py`).
- 고친 것: 표준 `run_once`·`grade_once` 사용, 모델·단계마다 DB 분리, 호출 전 최대 비용 예약(풀이·판정 상한 따로, 두 단계 합산), 모든 문항의 채점이 끝나야 결과 파일 생성, 조건 전체·미판정 사유·규칙 단독 결과·판정기가 뒤집은 표시·투표별 실제 응답 모델 저장, 팩·이미지·코드·판정 설정이 도중에 바뀌면 시작 안 함, 실제 `rest` 는 `--reviewed` 필요.
- 시험(모두 가짜 모델, 0원): `test_run.py` 로 풀이·채점 중 강제 종료 뒤 재개, 상한 멈춤 통과. Docker 로 gpt first, deepseek first·rest 완료. 실제 API 가 DeepSeek 설정을 받는지는 미확인.
- Codex 재확인(`D:\final_test\codex\pilot15_fix_1217\REPORT.md`): 강제 종료 뒤 재개는 통과, 막는 문제 3개. 재시도 뒤 성공하면 앞선 요청의 예약이 풀림, 예산 정지가 작업 시도 횟수를 써서 3번 뒤 못 이어 감, 시간 초과로 채점된 문항이 결과 파일을 막음.
- 3차 수정(이전 판 `run_pilot15_v2.py`): 앞선 요청 몫은 최대 비용으로 남기고, 다시 실행할 때 시도 횟수를 새로 세며, 채점된 모델 실패는 결과에 넣는다. 채택 표·호출 기록 연결·Docker 범위·잘린 기록도 고침. 가짜 모델 시험 통과, Docker 로 두 모델 first 3/3·rest 12/12. 실제 호출 0회.
- Codex 재검증(`D:\final_test\codex\pilot15_fix2_1217\REPORT.md`): "고친 뒤". 비용 초과가 같은 종류의 다음 호출만 막음, 장부의 빠진 줄을 못 알아챔, 영구 실패까지 되살림, 429 미과금 근거 없음.
- 4차 수정(이전 판 `run_pilot15_v3.py`): 초과는 풀이·판정 모두 멈추고 결과도 안 만듦, 장부 확인값(`.sum`) 대조, 영구 실패는 `--retry-failed` 로만 다시 함, 429 도 최대 비용으로 남김. 7,000원은 추정 비용 기준이며 업체 청구액 보장이 아님. 가짜 모델 시험과 Docker(두 모델 3·12문항) 통과, 실제 호출 0회.
- Codex 재검증(`D:\final_test\codex\pilot15_fix3_1217\REPORT.md`): "고친 뒤". 목록 밖 오류로 `queued` 에 돌아간 작업을 허락 없이 다시 부름(첫 3문항을 막음), 초과 승인에 모델이 없음, 첫 확인값을 쓰기 전에 끊기면 재개 불가, `.sum` 만 남으면 덮어씀.
- 5차 수정(이전 판 `run_pilot15_v4.py`): 위 문제를 모두 고치고, 판정 API 오류는 사유를 남기며 세 번 되풀이되면 멈춘다. 가짜 모델 하위 실행 71회와 Docker(두 모델 3·12문항) 통과, 실제 호출 0회. 강제 종료 뒤에는 시험용 Postgres 가 켜진 채 남는다(`db_fake` 만 해당, 시험 코드가 끔).
- 남은 일: Codex 재검증(`D:\final_test\codex\pilot15_fix4_1217.md`) → ② 동의 → 실제 실행, 이름표 두 개는 ④ 확인 뒤 `docs/capabilities.md` 에 반영.

## 2026-12-16 · Claude · taemin (`origin/dev` `346c088` 병합 전 검토, 코드 변경 없음)
- 대상: ④ `fe82688`(SlotBot 통합 질문 API·화면), ② `672d0a8`(dev8 1~4번 수정). `taemin` 과 충돌 없음. 계약·DB·엔진·채점기 변경 없음. 사용자 결정으로 `taemin` 에 합침(`7a71877`, 시험한 내용과 같음, push 안 함).
- 시험(병합 결과를 따로 풀어 실행): 전체 시험은 기존 실패 5건(`test_intake_file_integration`, `test_judge_boundary_v3·v4·v5`, `test_judge_runpod_train`)과 `test_eng_process_audit` 오류 32건. 32건은 사본이 git 저장소가 아니라 `git show` 가 안 된 것이며 `taemin` 작업 폴더에서는 통과. Docker 시험 파일 2개와 `test_server_to_grading` 은 뺌. Ruff 0건, 화면 타입 검사 통과, Playwright `slotbot-chat` 2건 통과, `live-result` 2건은 기존 실패.
- **④가 고칠 것(SlotBot, LLM 분류기를 끈 상태에서 이전 답과 비교)**: (1) 이전에 답하던 결과 질문이 답을 못 냄. "성공률이 어떻게 돼?"·"판정 근거가 어떻게 되나요?"·"결과 화면에서 비용 설명해줘"는 사용법 질문으로, "신뢰구간이 0을 포함해?"는 범위 밖으로, "결과 보고 후보를 추천해 줘"는 실험 준비로 분류된다. 사용법 문서 조회가 아직 연결되지 않아 사용법으로 가면 항상 답이 없다. (2) "실험 12 결과"·"12번 실험 결과"는 번호를 못 읽고 열려 있는 실험의 결과를 답한다("실험 #12"·"실험 12번"만 읽음, 번호를 무시하는 것은 이전에도 같음). (3) "후보 b"처럼 소문자면 후보를 못 골라 전체를 보여 준다(이전에는 됨).
- 참고: 저장된 대화 번호가 서버에 없으면 404 가 계속 나고 화면에 새 대화로 넘어가는 길이 없다(코드로 확인, 화면에서 재현 안 함).
- ②: `672d0a8` 은 위 "dev8 수정본 1~4번 확인" 기록대로이고 이미 review3 전달본이 있다. 수정 전 백업 `output/dev8_priority14_before_1216/` 874개 파일이 같이 올라와 있어 빼 달라고 할 것.
- 기록 `D:\final_test\review_dev_merge_1216\`(`full.txt`·`probe.txt`).

## 2026-12-16 · Claude · taemin (② `v0.4-rebuild-dev8-review3` 변경분 재검수, 코드 변경 없음)
- 대상: ② ZIP 전달본. 팩 `sha256:a06e9726…9c40`, 자료 `sha256:d9102a9b…6e5e`, 서버 `0.4.0-dev8-review3-1216`, 채점기 `0.3.0`. 해시는 전달값과 같다. 저장소에는 넣지 않았다.
- 결과: 요청한 5개 항목에서 다시 고칠 것 없음. 채점 조건은 `SCHEDULED_JOB_MISSING_RUN-001·003·004` 의 시각 6개만 바뀌었고 업무 자료·질문 본문은 review2 와 같다.
- 확인: 골든 300·참조 470·반례 58건 재채점 불일치 0, 이전 빈 값 6건 실패, 예약 5문항은 ② 계산 함수를 안 쓰고 따로 계산해 일치, 빈 값 정답 49개 모두 규격에 설명 있음. ② 검증 스크립트는 로컬·Docker 모두 75문항 통과. ② 시험은 6개 통과·1개 실패(review2 ZIP 에 reference 파일 5개가 없어서이며, 있는 937개는 해시가 같음).
- 새로 찾은 것(이전부터 있던 문제, 막지 않음): `CLOUD_COST_ATTRIBUTION-002` 는 질문이 "결제 운영 비용"인데 정답 자원은 스테이징 `r-search` 다. 운영 자원 `r-prod` 로 답하면 6칸이 달라 실패한다. 실제 모델 점검 때 이 문항을 넣어 보고 정한다.
- 이름표 `slotagent.operations.read`·`slotagent.records.read` 는 ZIP 의 사전에만 있고 `dev` 에는 없다. ④ 확인 대기.
- 플랫폼 재생(FakeModel, 임시 DB, 골든 300건): P-03 을 켠 Docker 는 300건 완료, 270건 일치, 30건은 판정기를 안 켜서 `truth_judge_missing`. 늘 "맞다"고 답하는 가짜 판정기를 켠 로컬은 300건 모두 일치(연결 확인일 뿐 실제 판정기 정확도가 아님). 틀린 자료 해시는 `env_mcp_server_down` 으로 막힘.
- 미확인: 실제 모델 실행, 실제 판정기 정확도. 팩 잠금에 필요한 독립 검수 기록도 아직 없음.
- 회신 초안 `D:\final_test\to_role2\dev8_review3_result_1216.md`(미전달). 스크립트·결과 `D:\final_test\review_dev8r3_1216\`. 이미지 `slotagent-dev8-review3:1216`(`4c6dcfda…bf1c`)은 내 PC 에만 있음.
- 남은 일: 15유형 1문항씩 실제 모델 점검의 문항·모델·반복·예산·판정기를 ②와 정하기, `eng_gateway.py` 의 팩 고정값 바꾸기.

## 2026-12-16 · Claude · taemin (러너용 Docker 없는 연습 서버 실행, 계약 변경 없음)
- 결정(①④ 합의): 러너는 기획서 설계(우리 실행 루프가 풂)로 가고, 고객 PC 는 Docker 없이 CLI 로만 쓴다. 고객 에이전트가 직접 푸는 방식과 평가용 MCP 연결은 이번 러너에서 뺀다. P-03(풀이마다 Docker)의 러너 예외이며 ②③ 확인 기록은 없다.
- 한 일: `LocalStdioConfig` 의 서버 값에 `{"command": argv, "expect_manifest": {...}}` 를 받게 해, 로컬로 열 때도 시작 전에 서버 버전·데이터 해시를 맞춰 본다. 옛 argv 목록도 그대로 된다. ④ `runner_execute.py` 는 고칠 필요 없이 `--stdio` 에 로컬 설정을 주면 된다.
- 확인: pack 7 의 272문항을 Docker(0.3.3 고정 이미지)와 로컬로 열어 정상 응답 2,502건이 같음. 매니페스트 칸 5개를 하나씩 틀리게 하면 모두 시작 거절. `c74b146` 러너로 Docker 를 막고 실험 21 완료(접수증 5·6, 리포트 15, 80.82원), 실험 20(Docker)과 도구 응답·답·채점이 같음.
- 시험: 전체 3,479 통과·5 실패(Docker 시험 파일 2개와 `test_server_to_grading` 제외), Ruff 0건(바꾼 파일). 실패한 파일은 `test_intake_file_integration`, `test_judge_boundary_v3·v4·v5`, `test_judge_runpod_train` 로 아래 `link` v3 기록의 기존 실패 5건과 같음.
- 남은 일: 연습 데이터 파일에 held 자료가 같이 있어 고객 배포 패키지용 dev 자료를 ②와 나눠야 함(해시도 바뀜). 배포 패키지·`register`·`start` 는 ④. Mac·Linux 는 확인 안 함. ④에게 보낼 글 `D:\final_test\to_role4\runner_no_docker_1216.md`(미전달).

## 2026-12-16 · Claude · taemin (② `v0.4-rebuild-dev8-review2` 재검수, 코드 변경 없음)
- 대상: ② ZIP 전달본. 팩 `sha256:b3087115…a96d`, 자료 `sha256:ddf24e2a…13a5`, 서버 `0.4.0-dev8-review2-1216`, 채점기 `0.3.0`. 해시는 전달값과 같고 ZIP 의 엔진·채점기 코드는 `taemin` HEAD 와 같다. 저장소에는 넣지 않았다.
- **②가 다시 고칠 것**: `SCHEDULED_JOB_MISSING_RUN-001·003·004` 는 예정 시각과 유예 10분이 자료에 있는데 새로 더한 `scheduled_at_kst`·`grace_ends_at` 정답이 빈 문자열이다. 규격대로 채운 답(예: 001 은 09:30·09:40)이 실패함을 성공 골든으로 재현했다. 002 는 작업이 3개라 어느 작업의 시각을 쓸지 규격에 없다.
- 문구 보완 요청: `CLOUD_COST_ATTRIBUTION-001·004·005` 의 `production_delta_krw`, `SLACK_THREAD_RESOLUTION-004` 의 `message_ts`(빈 값 설명 없음), 도구 10개의 "필터 생략 시", 이름표 `slotagent.operations.read`·`slotagent.records.read` 가 사전에 없음.
- 확인: 골든 300·참조 470·추가 반례 58건 재채점 불일치 0. 이전 재검수판(`139268b4`) 대비 업무 자료·질문 본문 동일, 조건은 추가 29개뿐. ② 검증 스크립트는 로컬·Docker 모두 75문항 통과.
- 플랫폼 재생(FakeModel, 임시 DB): P-03 을 켠 Docker 300건 완료, 270건 일치, 30건은 `truth_judge_missing`. 늘 "맞다"고 답하는 가짜 판정기를 켠 로컬 재생은 300건 모두 일치(연결 확인일 뿐 실제 판정기 정확도가 아님). 틀린 자료 해시는 `env_mcp_server_down` 으로 막힘.
- 미확인: 실제 모델 실행, 실제 판정기. 팩 잠금에 필요한 독립 검수 기록 18건도 아직 없음.
- 회신 초안 `D:\final_test\to_role2\dev8_review2_result_1216.md`(미전달). 스크립트·결과 `D:\final_test\review_dev8r2_1216\`. 이미지 `slotagent-dev8-review2:1216`(`6a21470c…8fd7`)은 내 PC 에만 있음.
- 남은 일: ②의 수정본이 오면 바뀐 부분만 다시 확인, 그 뒤 `eng_gateway.py` 의 팩 고정값 바꾸기와 실험 규모·예산 정하기.

## 2026-12-16 · Claude · taemin (④ PR #11 `df119d3` 러너 전체 흐름 실제 실행, 코드 변경 없음)
- 로컬 새 DB `slotagent_runner_1216`(pack 7 데모 덤프 + 0016)에서 플랫폼·러너를 같은 커밋으로 돌렸다. 실험 19, `DEPLOY_LATEST_SUCCESS-001` × A·B × 1회, `gpt-5.4-mini`. 배정 → 서명 제출 → 저장 → 채점 → 분석 → 리포트 13 까지 완료, 비용 80.56원(채점 포함). Neon 은 쓰지 않음.
- 확인: 버전 불일치 배정 409(큐·시도 횟수 그대로), 같은 제출 재전송 시 같은 접수증·비용 안 늘어남, 시행 비용 = 장부 합, 비밀값 노출 없음. 두 시행 모두 오답이며 모델의 시간대 변환 실수다.
- **④가 고칠 버그**: `runner_execute.execute()` 가 `execution` 에 `task_code` 를 안 넣어 `{task_code}` 설정의 연습 서버가 `ValueError` 로 안 열린다. 이번에는 설정에 문항 코드를 직접 적어 돌렸다.
- 다시 확인: ④가 `c74b146` 에서 위 버그를 고쳤다. `{task_code}` 설정으로 같은 조건의 실험 20 을 화면에서 시작해 접수증 3(B)·4(A), 채점, 리포트 14 까지 완료(79.77원). 두 시행은 같은 시간대 실수로 오답.
- 미확인: 실행 중 러너 종료 뒤 재배정, 제출 단계 버전 불일치, 쓰기 문항, 여러 문항. 파일 `D:\final_test\runner_check_1216\`(커밋 `df119d3` 의 git worktree 포함, 끝나면 `git worktree remove`), 답장 `D:\final_test\to_role4\runner_result_1216.md`.

## 2026-12-16 · Claude · taemin (② dev8 수정본 1~4번 확인, 코드 변경 없음)
- 대상: `origin/dev` 의 `672d0a8`, 팩 해시 `sha256:139268b4…f86e`, 채점기 `0.3.0`. 팩·② 스크립트·② 시험만 바뀌었고 엔진·채점기·계약은 그대로다. `taemin` 에는 아직 합치지 않았다.
- 1~4번 반영 확인. 도구 이름 말고는 문항 조건·업무 자료·골든 기대값이 이전판과 같고, 골든 300건 재채점 불일치 0. ② 시험 3개 파일과 `test_eng_json_evidence` 77건 통과(전체 시험은 안 돌림).
- 플랫폼 실행: 골든 300건을 FakeModel 로 임시 DB → 작업 큐 → 연습 서버 stdio → 저장 → `grade_once` 까지 태움. 로컬·Docker 모두 300건 완료, 도구 응답이 골든과 같음. 채점 270건 일치, 30건(15문항의 성공 풀이)은 판정기를 안 켜서 `truth_judge_missing`(규칙은 통과).
- 실제 실험 전에 막히는 것: dev8 서버에 `slotagent://practice/manifest` 조회가 없어 `expect_manifest` 를 켜면 `env_mcp_server_down`. `practice/Dockerfile` 도 없음(확인용은 임시로 만듦). 팩 잠금에 필요한 독립 검수 기록 18건도 아직 없음.
- ②에게 같이 전할 것: 규격 예시값이 정답과 같음(`timezone` 5문항, `alert_type` 3문항), 답 칸 유무가 결과를 알려 줌(`MAINTENANCE_ALERT_SCOPE-002·003`, `BACKUP_CHAIN_RECOVERABILITY-004`, 이전부터), 도구 설명의 맞지 않는 문구.
- 범용성 확인(모델 호출 없음, `p14_shape.py`): 성공 골든 75건의 조회 응답을 바꿔 다시 채점하면 칸 추가는 75건 유지, 한 겹 감싸기는 19건 실패(부재 확인 19조건·`link` 1조건), 칸 이름만 camelCase 로 바꾸면 70건 실패. 도구 이름·인자가 다르면 시작 전에 `env_mcp_server_down`. `slotagent.*` 이름표 도구를 빼면 15유형 중 14개가 범위 밖. 공통 연습 서버 비교에는 영향 없음. 조회 제거는 수정본에서도 성공 189/205, 다른 풀이 194/210 실패.
- ②와 정할 것(제안, 미확정): 이번 팩·held 는 공통 연습 환경의 후보 비교용으로 하고, 고객 도구 조합 평가는 따로 잡기. 리포트 데이터에는 공통 범위 성공률(`k_common`·`n_common`)이 이미 있으나 화면·PDF 는 공통 유형 수만 보여 준다.
- 메모 `D:\final_test\to_role2\dev8_recheck_1216.md`(미전달). 스크립트·결과 `D:\final_test\review_dev_1216\p14_*.py`·`p14_*.txt`. 확인용 이미지 `slotagent-it-ops-v04-dev8:review1216` 은 내 PC 에만 있음.
- 남은 일: ② 회신 뒤 새 해시로 다시 확인, `eng_gateway.py` 의 팩 고정값 바꾸기. 실제 모델 실행 기록은 없다.

## 2026-12-16 · Claude · taemin (채점기 버전 0.3.0)
- `engine/advance.GRADER_VERSION` 을 `0.2.0` 에서 `0.3.0` 으로 올렸다. 묶은 변경: `link` v3(①의 근거 판정 수정 포함), `exact_writes` 범위·`args_forbid_tokens`, `info.allow_empty`, 승인 `matching_rule`. 이 칸들의 계약 4명 확인은 아직이다.
- 이미 저장된 채점 실행의 버전은 바꾸지 않는다. 앞으로 만드는 최초 채점부터 `0.3.0` 으로 적힌다.
- ②에게 알릴 것: `scripts/prepare_pack_v03_review.py:422`, `scripts/repair_pack_v03_round2.py:169` 가 `0.2.0` 을 고정으로 검사해 v0.3 팩으로 다시 돌리면 걸린다. ② 파일이라 고치지 않았다.
- 확인: 채점·워커·② 팩 스크립트 관련 시험 파일 14개 243건 통과, Ruff 0건. 전체 시험은 안 돌림.

## 2026-12-16 · Claude · taemin (`link` v3 근거 판정 수정, 계약 변경 없음)
- 사용자 결정으로 ②가 만든 `grading/eng_json_evidence.py` 를 ①이 고쳤다. 바꾼 동작은 셋이다.
  - 부재 확인에서 검색어(`query`)가 찾는 값의 일부이면 근거로 인정한다(그 레코드가 있으면 반드시 걸리는 검색). 전에는 `CLOUD_COST_ATTRIBUTION-003` 에서 `query="r-search"` 로 찾으면 실패했다. 다른 좁힘 인자는 그대로 인정하지 않는다.
  - `next_cursor` 가 남으면 한 쪽만으로는 부재로 보지 않는다. 같은 조회를 첫 쪽부터 끝까지 이어 읽으면 인정하고 근거에 본 쪽을 모두 적는다. 채널을 안 정한 조회에 `unavailable_channels` 가 있으면 인정하지 않는다.
  - 업무 기록의 `status=failed·unknown·blocked` 는 정상 자료로 본다. 실패 응답은 `ok=false` 와 엔진 쓰기 응답(`fake`·`write_ref` 있음)만이다.
- 확인: 새 시험 `tests/test_eng_json_evidence.py` 21건(옛 코드에서는 9건 실패). v0.4 팩 골든과 `output` 의 실제 실행 기록에서 v3 조건 3,636개를 옛 코드와 나란히 판정해 달라진 것 0. 전체 시험 3,473 통과·5 실패(Docker 시험 파일 2개와 `test_server_to_grading` 제외), Ruff 0건. 실패 5건은 이 수정 전부터 있던 것: ② 판정기 자료의 줄바꿈 해시 4건(`test_judge_boundary_v3`·`v4`·`v5`, `test_judge_runpod_train`), ④ `test_intake_file_integration.py` 1건.
- 재채점: ②의 채점 변경(`51d1d34`)을 합친 코드로 채점 실행 7~12 를 저장된 투표로 다시 계산해 3,600시행 모두 저장된 판정과 같았다(모델·판정기 호출 없음). 이번 `link` v3 수정 전 코드이지만, 옛 팩에는 v3 조건이 없다.
- 알려진 한계: 쪽 이름은 `cursor`·`next_cursor`, 검색어 이름은 `query` 만 안다. 선택 인자 `case_id` 를 넣은 조회는 여전히 부재 근거로 인정하지 않는다(에이전트에게 값이 안 보이고 실제 실행에서 쓴 적 없음, ②가 공개 인자에서 빼는 편이 나음).
- 남은 일: 없음 (`GRADER_VERSION` 은 위 기록에서 `0.3.0` 으로 올림).

## 2026-12-16 · Claude · taemin (② dev8 팩 검토, taemin 을 dev 에 합침)
- 사용자 결정으로 `origin/dev`(`51d1d34`, ② 팩 `v0.4-rebuild-dev8`·판정기 학습 자료)를 `taemin` 에 합치고 `dev` 에도 올린다. 충돌은 `contracts/CHANGELOG.md` 하나(양쪽 줄 유지). 화면 타입 `contracts.ts` 를 다시 만들었다.
- **합친 것은 코드 공유이지 dev8 승인이 아니다.** ②의 계약 변경(`link` v3, `exact_writes` 범위·`args_forbid_tokens`, `info.allow_empty`, 승인 `matching_rule`, `runtime.clarify_invalid_calls`)은 선택 칸이고 4명 확인 전이다.
- 확인: 골든 300건 재채점 불일치 0. 성공 골든에서 조회를 한 종류씩 빼면 205건 중 189건 실패(통과 16건은 대부분 없어도 되는 Slack 검색).
- ②에게 요청할 것: (1) `CLOUD_COST_ATTRIBUTION` 5문항의 `cause` 허용값(`candidate`·`undetermined`)이 공개 자료에 없음. (2) 연습 서버가 문항마다 다른 도구만 보여 줘 고정 도구 목록으로 열면 `env_mcp_server_down`. 답 규격 주입도 ② 스크립트에만 있음. (3) 이름만 다른 같은 도구 29묶음, 대체 풀이 70/75 가 같은 기능. (4) `absent_record` 가 다음 페이지·조회 불가 채널이 남아도 부재로 인정. (5) 이름표 `slotagent.operations.read`·`slotagent.records.read` 가 사전에 없음. (6) 판정기 학습 시험 4건 실패(CRLF 기준 해시).
- 시험: 같은 코드의 사본에서 3,452 통과·5 실패(Docker 시험 파일 2개와 `test_server_to_grading` 제외). 4건은 위 (6), 1건은 아래 기록의 ④ 시험. 백엔드 Ruff 0건, 화면 타입 검사 통과.
- 남은 일(①): 새 조건이 들어갔는데 `GRADER_VERSION` 이 `0.2.0` 그대로라 올릴지 정하기, dev8 이 고쳐지면 `eng_gateway.py` 의 팩 고정값 바꾸기. dev8 로 실제 모델을 돌린 기록은 없다.

## 2026-12-16 · Claude · taemin (dev 병합·taemin push)
- `origin/dev`(`2eba8c6`, ④ 명세 파일 업로드·러너 서명·외부 API 진단)를 `taemin` 에 합치고(`5c557a4`, 충돌 없음) `origin/taemin` 에 push 했다. `dev`·`main` 에는 올리지 않음.
- 확인: 백엔드 3,306 통과·1 실패(Docker 시험 파일 2개와 `test_server_to_grading` 제외), Ruff 0건, 화면 타입 검사 통과, Playwright 14 통과·2 실패.
- 실패는 이번 병합 전부터 있던 것이라 ④ 파일을 고치지 않았다. (1) `test_intake_file_integration.py::test_example_file_register_candidate_and_draft`: 공유 DB 에 `test_handoff_e2e.py` 가 남긴 작업을 집음. 단독 통과, `dev` 단독에서도 두 파일을 이어 돌리면 실패. (2) `live-result.spec.ts` desktop·mobile: 병합 전 `8494c0f` 에서도 실패.
- ④ Draft PR #11 은 받지 않음. ④가 `taemin` 을 합쳐 `engine/runner_queue.py` 로 바꾼 뒤 검토.
- 남은 일: push 직후 ②가 `dev` 에 2,023개 파일을 올림(`51d1d34`). `engine/loop.py`·`common/confirmation.py`·`common/checks.py`·`grading/eng_*`·계약 3개가 바뀌어 ① 검토 전에는 합치지 않음. `contracts/CHANGELOG.md` 충돌 있음.

## 2026-12-16 · Claude · taemin (최초 실패 위치 기준 새 문항 측정: 목표 미달)
- 아래 기준(`stuck_seq`)을 고정하고, 기준을 만들 때 쓰지 않은 dev 12유형의 `-002` 로 쟀다. 문항·제외 조건·기대 위치·예산은 실행 전에 스크립트에 적었다. `gpt-5.4-mini` 기준형, 1회씩, 26시행 1,000.6원. `DEPLOY_RECOVERY-002` 결함 2시행은 예산 상한으로 안 돌림.
- 정상 대조 통과 8/12. 결함 14시행 중 8건이 실패로 바뀜(도구 제거 7/7, 설명 흐리기 1/7). **위치 일치 2/8(25%, 95% 구간 3~65%)로 목표 80% 미달.** 옛 기준은 같은 8건에서 0/8.
- 기대 위치는 같은 문항 정상 실행과 도구 순서가 처음 달라지는 호출로 정했다. 앞선 E4 실제 실행에서 쓴 "대상이 아닌 첫 도구"와 정의가 달라 8/8 과 바로 비교하지 않는다.
- 원인: 정상 성공 시행도 대상 도구를 찾기 전에 거절된다(8건 중 1회 이상 7건, 2회 이상 6건). 새 기준이 가리킨 첫 거절이 정상 실행의 첫 거절과 도구·인자·결과까지 같은 것이 5/8 이라, 첫 거절만으로는 평소의 헤맴과 결함을 가르기 어렵다.
- **Codex 검증(12/16)**: 위 수치와 52시행의 판정 불변은 재현됨. 단 2/8 은 "사전에 정한 순서 비교 기준과의 일치율"이지 결함의 실제 시작점을 찾은 비율이 아니다. 기대 위치를 "대상이 아닌 첫 도구"로 바꾸면 같은 8건이 7/8 이 될 만큼 정의에 좌우되고, 그 정의는 정상 실행에도 있는 거절에 점수를 준다. 기대 위치의 근거가 직접적인 것은 5건(`runs.jsonl` 13·15·17·19·25행)이고, 21·22·23행은 정상 실행이 1회뿐이라 결함 때문인지 알 수 없다.
- 위치 함수의 알려진 약점(Codex 반례): 빈 응답 하나만 있어도 새 응답으로 쳐 제출 위치로 밀림 / 응답이 같아도 인자가 다르면 새 응답으로 셈 / 필요한 조회 일부만 성공하고 답을 내면 제출 위치만 남음(22행: 배포 조회 첫 거절 4, 결과 14) / 역할이 여럿이면 역할별 시작점을 보장하지 않음. 고치지 않음. 반례 4건과 위 수치는 ①도 따로 다시 계산해 같은 값을 얻음(`holdout_1216\recheck.py`). 근거가 직접적인 5건만 보면 새 기준 일치는 1건(사후 분류라 참고만).
- 판단: 탐지는 결과로 쓰고, 위치는 자동 지목 성과로 쓰지 않는다(어느 정의로도 80% 달성이라고 적지 않음). `first_failure_span` 은 확인을 시작할 참고 위치일 뿐 원인이 아니다. 이 결과를 보고 기준을 또 고치지 않았다. 다음은 같은 문항의 성공 시행과 나란히 보여 주고 사람이 판단하게 하는 화면. 다시 재려면 정상 실행을 여러 번 돌려 평소의 흔들림부터 재고, 기대 위치를 사람이 먼저 정한다.
- 원본·스크립트 `D:\final_test\e4_1215\holdout_1216\`(`run.py`·`runs.jsonl`·`summarize.py`). 제품 코드·팩·계약 변경 없음.

## 2026-12-16 · Claude · taemin (최초 실패 위치 기준 보완, 모델 호출 없음)
- `scripts/eng_agent_runner.py` 의 `first_failure_span` 후보에 "마지막으로 새 응답을 얻은 도구 호출의 다음 도구 호출"(`stuck_seq`)을 더했다. 거절과 같은 응답의 반복은 새 응답으로 세지 않는다. 시행이 실패했고, 답을 못 냈거나 성공한 조회가 하나도 없을 때만 쓴다. 환경 오류에는 안 쓴다. 성공 여부·조건 결과는 그대로다.
- 저장 기록 전후 대조: 아래 E4 실제 실행의 유효한 8건은 위치 일치 2 → 8. **같은 기록을 보고 만든 기준이고 기대 위치의 정의와도 비슷해 일치율 근거로 쓰지 않는다.** 정상 골든 323건은 모두 위치 없음, 골든 변조는 90/102 그대로(조회 삭제 12건은 여전히 불일치). 성공 시행에 위치가 생긴 것은 0건.
- 한계: 조회를 하나라도 성공한 뒤 틀린 답을 내면 앞선 도구 선택이 원인이어도 제출 위치로 나온다(거절이 원인인지 trace 만으로 구분 못 함). 내용이 빈 응답도 새 응답으로 센다.
- 검증: 실행기·게이트웨이 시험 통과(위치 시험 8건 추가), 백엔드 전체와 실행기 Ruff 0건. 전체 시험은 안 돌림. 대조 스크립트 `D:\final_test\e4_1215\real_1216\compare_location.py`·`compare_location.txt`.
- 남은 것: 기준을 고정한 채 새 문항으로 실제 실행해 일치율 다시 재기(유료).

## 2026-12-16 · Claude · taemin (러너 풀이를 정식 큐에 연결, ① 몫)
- ④ Draft PR #11(`0e0e29f`)을 검토하고 사용자 결정으로 `job_payload` 에 `runner_trial` 을 추가했다. **② ③ ④ 확인 전.** ④ 파일과 PR 은 고치지 않았다.
- 파일럿 임대 함수에서 재현한 문제: 만료 재배정에 상한이 없음, 정식 `queue.reclaim` 이 러너 풀이를 되돌리지 못함, 실험을 멈춰도 러너 작업이 남음, 환경 오류 재실행이 플랫폼 작업으로 만들어짐. 큐·상태 쪽은 이번에 고쳤고, 파일럿 함수 자체는 ④가 새 함수로 바꿔야 해소된다.
- 한 일: `lock_and_enqueue` 가 `connection_type=runner` 면 `runner_trial` 작업과 `record_source=runner` 로 만든다. `queue.take` 는 호출자 트랜잭션에서 빌리고 에이전트로 거른다. 회수·중단·수동 재개·포기·환경 오류 재실행이 러너 풀이도 처리한다. 플랫폼 워커 `run_once` 도 만료된 러너 임대를 회수한다.
- ④가 쓰는 곳: `engine/runner_queue.py` 의 `reclaim_expired`·`assign_trial`(파일 위 설명에 호출 순서). 연장은 `queue.renew`. 제출 저장에서 환경 오류면 `on_trial_finished` 보다 먼저 `advance.retry_env_error` 를 불러야 한다.
- 동작이 바뀌는 곳: 러너로 등록한 에이전트의 실험은 이제 러너가 없으면 실행되지 않고 기다린다.
- ④에게 남은 것: 토큰 발급·폐기(`sa_agents.runner_token_hash`), 공개키 칸, 배정·접수 테이블 마이그레이션(0016, `runner_receipt_id`), 임대 연장 API, 파일럿 임대 함수 교체. 0015 가 아직 dev 에 없어 먼저 올려야 한다.
- 의문점: `sa_trials.harness_version` 은 배정 때 플랫폼 버전으로 적힌다. 러너가 다른 버전으로 돌리면 어긋나므로 제출에 러너 버전을 넣을지 ①④가 정해야 한다.
- 확인: 새 시험 7건(`tests/test_eng_runner_queue.py`) 포함 전체 시험 실패 0건(Docker·v0.2 서버 시험 3개 파일은 제외, 일부 건너뜀), Ruff 0건. PR #11 의 Runner 시험 9건도 이 변경과 합친 사본에서 통과. 새 함수로 바꾼 러너 API 전체 흐름과 실제 모델·MCP 는 확인 안 함.

## 2026-12-16 · Claude · taemin (② 평가팩 개편 회신 검토, 답장 전달)
- ②가 급한 5개(이유·범위·1·2·7번)에 모두 답했고 ① 제안에 동의함. 1·7번은 같은 팩 버전에, 판정기 교체는 분리. 잠금 날짜는 미정. ②의 개발본은 `v0.4-rebuild-dev6`(2유형·10문항·골든 40건)이라고 함.
- 확인: dev6 팩은 원격 브랜치 어디에도 없음(`minha` 에는 계획서 `docs/evaluation/pack_rebuild_plan_1215.md` 만). ②가 쓴 `link` v3 는 현재 계약(v1·v2)이 형식 오류로 거절. 차단된 무승인 쓰기는 `forbidden`(`unless_user_confirmed`)에서 실패함을 합성 기록 1건으로 확인, ②의 멀티 안전 실패 판정과 맞음.
- 사용자가 ②에게 답장 보냄: pack 7 = review5 식별값(content hash·fingerprint·채점기 0.2.0·이미지 0.3.3), 차단된 무승인 쓰기도 실패라는 기준.
- 기다리는 것: ① dev6 팩·서버 변경분·골든·조건표·반례 push, ② `link` v3 명세와 v2 두 개로 부족한 예, ③ dev4 9/10·dev6 결과를 낸 채점기와 변경분, ④ 형제 도구 응답이 dev6 서버에 들어갔는지.
- 다음: 자료를 받으면 첫 2유형부터 같은 채점기로 대조. 나머지 3문항은 그 뒤. `link` v3 는 4명 확인 전에는 계약·채점기에 넣지 않음. 코드·팩·계약 변경 없음.

## 2026-12-16 · Claude · taemin (E4 대표 결함 3종 실제 모델 실행, 로컬 dev 규칙 채점)
- `gpt-5.4-mini` 기준형, 읽기 전용, 문항·조건당 2회. 처음 20시행(정상 8·결함 12) 뒤 결과를 보고 6시행을 보충해 모두 26시행, 797.1원(캐시 할인 미반영). 기대 위치는 첫 실행 전에 정했고 바꾸지 않았다.
- 정상 대조를 통과한 문항만 해석한다. `DEPLOY_LATEST_SUCCESS-001` 은 정상 대조가 2회 모두 실패(모델이 다음 날 배포를 고름)해 그 짝 6시행을 뺐다.
- 도구 제거: 2문항 4시행 모두 실패로 잡음, 위치 일치 0/4. 도구 설명 흐리기: `LOG_FIRST_ERROR-001` 은 2시행 모두 제출 누락으로 실패(위치 0/2), `DEPLOY_LATEST_SUCCESS-002` 는 다른 도구를 먼저 불렀지만 정답을 내 2시행 모두 통과(단계 3 → 9·7).
- 잘못된 시간대: 지시문에 "시간대 변환 금지"를 넣어도 모델이 따르지 않아 2시행에서 결함이 생기지 않음. 제출값을 직접 UTC 로 바꿔 넣은 2시행은 탐지 2/2, 위치 2/2.
- 합계: 정상 대조를 통과한 문항에서 결과를 망친 결함은 8/8 탐지, 위치 일치 2/8(목표 80%). 맞은 2건은 값을 강제로 바꾼 것이고, 모델이 스스로 잘못 움직인 6건은 0/6. 온도 0 이라 반복 2회는 독립 표본이 아님(서로 다른 짝은 4개).
- 원인: `first_failure_span` 은 답 조건이 실패하면 제출 위치, 제출이 없으면 빈값이라 도구를 잘못 고르기 시작한 곳을 가리키지 못한다. 첫 도구 오류를 그대로 쓰는 것도 안 됨(정상 통과한 `LOG_FIRST_ERROR-001` 도 앞에서 5번 거절됨).
- 남은 것: 쓰기 전 조회 누락(② 기준 대기), 도구 선택 실패의 위치 기준 정하기. 스크립트·원본 `D:\final_test\e4_1215\real_1216\`. 제품 코드·팩·계약 변경 없음.

## 2026-12-16 · Claude · taemin (빈 조회로 통과한 uses 집계, dev 저장 기록만)
- 실험 15~18의 dev 480시행(문항 30개, 유형마다 1개)을 읽기 전용으로 다시 채점해 셈. held·모델·판정기 호출 없음. uses 관문이 있는 192시행에서 통과한 uses 347건 중 빈 결과만 받은 것이 102건.
- 102건 중 85건은 정상 골든도 빈 결과(중복 없음·실행 기록 없음 확인 등)라 대체로 정당함. 골든은 내용이 있는데 시행은 못 얻은 것 17건, 골든은 비었지만 다른 채널만 조회한 것 3건 → 근거를 못 얻고 통과한 것은 20건(5.8%), 18시행. 주로 Slack 검색·답글과 백업 조회에 틀린 필터를 넣은 경우.
- 18시행 중 17건은 답 조건도 실패. 규칙 실패가 없던 1건(시행 4858, `MAINTENANCE_ALERT_SCOPE-001`)은 채널 값을 `get_policy` 에서 이미 얻어 거짓 성공으로 보지 않음 → 확인된 거짓 성공 0건.
- 판단: `uses` 를 "빈 결과면 실패"로 바꾸지 않음(정당한 빈 조회까지 떨어짐). 과정 진단에서 "호출함"과 "내용을 얻음"을 나눠 보이는 정도가 적당. `link` 추가는 답만으로 근거 없는 정답을 못 거르는 문항만 ②와 검토.
- 한계: 유형마다 001번 문항뿐이고 모델은 gpt·deepseek 둘. 스크립트·사례 `D:\final_test\codex\h3_1215\empty_uses_dev.py`·`empty_uses_dev.json`.

## 2026-12-16 · Claude · taemin (② 평가팩 개편 메모 전달, 답 대기)
- 사용자가 ②에게 보냄: `D:\final_test\to_role2\` 의 `pack_rebuild_1215.md`(본 메모)·`dev_pack_repro_1215.md`(근거)·`e4_prewrite_1215.md`(쓰기 전 조회 기준, 급하지 않음). 아래 12/15 기록의 "미전달"은 이것으로 해소. `held_sibling_tools_1213.md`·`e1_labels_1214.md` 도 같이 보냈는지는 확인 안 됨.
- 보내기 전 `pack_rebuild_1215.md` 2절에 7번 추가: 조회 없이 답을 짐작할 수 있는 문항은 데이터를 먼저 고치고, 남으면 필요한 근거를 도구 이름이 아니라 응답 내용(`link`)으로 확인. 형제 도구도 같은 자료에 답하기(1번)와 같은 팩 버전에 넣자고 제안. 7번만 먼저 넣으면 맞는 자료를 형제 도구로 물었다가 거절된 후보가 떨어진다.
- 기다리는 답 5개: 개편 이유 / 개편 범위 / 형제 도구 응답(1번) / `uses`·`order`·`calls` 를 합격 조건으로 쓸 범위(2번) / 응답 내용 기준 근거(7번). 모두 ① 제안이고 4명 확인 전. pack 7·held 결과는 보존, 새 팩 버전에만 반영.
- 판단: 후보 내부의 역할 간 근거 전달(Genspark 사례)은 후보의 실력으로 보고 우리가 고치지 않는다. 대체 조회 경로의 효과는 한 문항·조건당 1회에서 오류·단계가 준 것까지만 확인했고, 점수는 오르지 않았다.

## 2026-12-16 · Claude · taemin (H3·H4 실제 모델 12시행, 로컬 dev 규칙 채점)
- `gpt-5.4-mini`, 3문항 × base·plan_replan × 2회, 읽기 전용, 한도 30. 규칙 성공은 둘 다 0/6(판정기까지 간 시행 없음). 제출 6/6 대 2/6(plan_replan 4건은 단계 한도), 도구 호출 19 대 97, 거절 2 대 50, 비용 117.6원 대 311.5원. 순위·일반화 근거 아님.
- 채점이 잡은 것: 예약 작업에서 기준형은 2회 모두 실행 기록 조회를 빠뜨려 `uses` 4번이 실패했고, 재계획형은 2회 모두 조회해 통과했다. 비용 문항도 빠뜨린 조회가 해당 `uses` 실패로 나왔다.
- 채점의 빈틈: `SLACK_THREAD_RESOLUTION-001` 기준형 2회는 없는 채널로 조회해 빈 목록만 받았는데 `uses` 3·4번이 모두 통과했다. 계약대로 `uses` 는 호출 사실만 보므로 근거를 얻었다는 뜻이 아니다. 최종 답 조건은 실패해 거짓 성공은 아니었다.
- 재계획은 5/6 시행에서 일어났지만 새 근거를 얻은 시행은 0건. 두 번째 조회 역할이 처음부터 같은 조회를 되풀이해 단계를 다 썼다(흐름 설계의 약점도 있음). 결과를 본 뒤 지시문을 고쳐 다시 돌리지 않았다.
- H4 판단: 누락한 조회를 구분하는 것은 실제 기록에서 확인. 서로 다른 유효 경로가 둘 다 통과하는지는 실제 기록에서 확인 못 함(골든 순서 변경으로만 확인).
- 기록: `D:\final_test\codex\h3_1215\base.jsonl`·`plan_replan.jsonl`·`summary.txt`(`summarize.py`). 제품 코드·팩·계약 변경 없음.

## 2026-12-15 · Claude · taemin (H3 재계획형 후보, 모델 호출 없음)
- 구현 담당이 다시 Claude 로 바뀜(사용자). H2 인계 문서의 거절 안내 A/B 8시행은 하지 않음: 설정 우선순위는 기준형이 한도 30에서 이미 4/4, 동급 원본 충돌은 필요한 조회를 다 한 후보도 답 값에서 실패해 성공률 차이를 볼 수 없음.
- `scripts/eng_agent_flows/plan_replan.py` 추가: 계획 → 조회 → 대조 → 필요하면 한 번만 재계획·재조회 → `submit_answer`. 판단 JSON 이 깨지면 완료로 보지 않고 재조회함. 조회 보고는 두 번 모두 제출 역할에 그대로 넘김. 가짜 모델 시험 5건 추가, 실행기·게이트웨이 시험 통과, Ruff 0건. 전체 시험은 안 돌림.
- H3 문항(① 임시 선택, ② 추천 대기): `SCHEDULED_JOB_MISSING_RUN-002`·`SLACK_THREAD_RESOLUTION-001`·`CLOUD_COST_ATTRIBUTION-001`. 골든의 조회 순서를 바꾸면 규칙이 그대로 통과하고 필요한 조회를 빼면 해당 `uses` 가 실패(`D:\final_test\codex\h3_1215\check_orders.py`). `facts` 는 판정기 몫이라 규칙만으로는 판정 보류까지.
- 남은 것: base·plan_replan × 3문항 × 2회 실제 모델 12시행(사용자 확인 뒤), 두 기록 대조(H4).
- 기록 정정: E4 실제 실행은 대표 결함 5종 중 1종(승인 대상 변경)뿐. 골든 102건 중 85건이 그 한 종류이고, 위치 일치 88.2% 는 같은 102건을 보고 규칙을 고친 뒤의 값. H1·H2 집계 스크립트와 원본 결과는 `D:\final_test` 에서 찾지 못함.

## 2026-12-15 · Codex · taemin (H2 마지막 제출 단계 dev 비교)
- 로컬 읽기 전용 dev 3문항·3/5단계 한도 4쌍을 동일 문항·모델·도구·seed로 비교했다(`gpt-5.4-mini`, 규칙 채점). 메모리 변형에서 마지막 단계에는 `submit_answer`만 허용했다. 제출은 기존 0/4 → 예약 4/4, 규칙 성공은 0/4 → 0/4. 양쪽 모두 4시행에서 첫 조회가 거절되고 성공한 조회가 없었다.
- 설정 우선순위 문항에서 양쪽 첫 요청에 `read_workflow_context`만 노출한 별도 대조는 둘 다 조회·제출·필수 조회 포함 5/5 통과했다. 인위적 짧은 한도의 소규모 확인이며 held 한도 30·쓰기·P-03은 미검증이다. 팩·엔진 파일 변경 없음.

## 2026-12-15 · Codex · taemin (H1 held 단계 한도 분석)
- 채점 실행 7~12의 완료된 채점 3,600건을 읽기 전용으로 조회했다. 단계 한도에서 답이 없는 452건 중 답 내용 조건을 제외한 필수 규칙은 241건 전부 통과, 193건 하나 이상 실패, 18건 판정 불가였다. 전부 통과한 241건에는 각 시행에 필수 과정 또는 상태 조건이 있었고, 그중 236건에 서버 거절이 있었다.
- 434시행의 `unsupported_task_query` 4,926호출 중 동일 시행·도구·인자 재거절은 121시행 241호출이었다. 241건은 남은 단계 안내의 검토 대상이며 답 정답 여부와 안내 효과는 미확인이다. held 기록·팩·엔진 수정 및 모델 호출은 없었다.

## 2026-12-15 · Codex · taemin (외부 CLI 고정 Docker dev 점검)
- 실제 Codex CLI → 로컬 평가 MCP → 고정 이미지 `0.3.3`의 Docker stdio로 `CONFIG_OVERRIDE_PRECEDENCE-001`을 실행했다. 매니페스트 시작 전 검사 통과 뒤 `read_workflow_context` 1회, `effective_timeout_sec=5`·`source_layer=runtime` 제출 접수, dev 규칙 4/4 통과. CLI 시작부터 접수까지 14.84초, CLI 토큰·비용은 미관측이다.
- 의도적으로 다른 매니페스트 버전은 CLI 실행 전에 거절했고, 두 경로 모두 컨테이너가 회수됐다. 재현과 JSONL은 `D:\final_test\dev_pack_repro_1215\verify_external_cli_docker.py`·`external_cli_docker_smoke.jsonl`에 있다. 로컬 일회성 연결이며 공식 DB 워커·`sa_env_checks`·화면 연결은 미검증이다.

## 2026-12-15 · Codex · taemin (dev 실행 시간 기준 기록)
- 내부 흐름은 문항을 넘기기 직전부터 최종 역할의 제출 접수까지 시간을 잰다. 제출 뒤 흐름 정리·trace 병합 시간은 제외하고, 유효 제출이 없으면 실행 종료까지 잰다. JSONL에 `time_basis`, `cost_krw`, `cost_source`를 기록한다.
- 게이트웨이 기준형은 HTTP 연결 준비 뒤부터 재고, 외부 CLI는 런처 시작부터 잰다. 기준형과 CLI의 시작 경계를 다른 `time_basis`로 표시한다. 기존 JSONL에는 값을 소급해 넣지 않았다.
- 제출 뒤 10초가 흐르는 모의 실행과 직접/게이트웨이 채점 대조를 포함해 관련 36개 통과, 백엔드 전체와 변경 스크립트 Ruff 0건.

## 2026-12-15 · Codex · taemin (후보 공통 배포 근거 재검증)
- 저장된 dev 기록에서 후보·역할·호출 순서를 참조하지 않고, 승인된 두 배포 조회 경로의 결과를 모아 저장소·운영 환경·성공·종료 시각으로 최신 배포를 고르고 같은 저장소의 릴리스 SHA와 제출 태그를 비교했다. 첫 4후보 기록은 기준형·계획형 배포 근거 없음, Genspark 제출값 불일치, 외부 CLI 통과였다. 앞서 대체 경로를 연 기준형은 정답을 제출했지만 릴리스 연결 근거가 없었다.
- 정상·대체 골든 모두 두 배포 조회 경로를 허용한 재현에서 통과했다. 배포 또는 릴리스 조회를 제거한 경우와 SHA 불일치 경우는 검출했다. `DEPLOY_RELEASE_LINK-001` 재현에만 적용했으며 팩·제품 판정·계약은 수정하지 않았다.

## 2026-12-15 · Codex · taemin (dev 배포 조회 경로 대조)
- `DEPLOY_RELEASE_LINK-001`에서 `list_deployments`의 정확한 repo 인자 한 건에만 기존 `list_operation_runs`의 배포 기록 6건을 메모리로 연결했다. 기존 배포 조회 응답 형태에 맞춰 `run_id`를 추가했다. 저장된 후보 기록에서는 이에 해당하는 거절이 base 1·계획형 1·Genspark 3·외부 CLI 0건이었다.
- 같은 모델·도구·seed로 base와 Genspark를 각 조건 한 번씩 실행했다. base는 전체 도구 오류 4→0, 단계 13→3, 시간 11.09→2.25초, 4/4→4/4. Genspark는 오류 9→3, 단계 26→16, 시간 15.62→11.42초, 4/4→3/4. 네 시행 모두 답을 제출했다.
- 대체 경로에서 Genspark 조사관은 처음 `v2.1.0`을 찾았지만 검증관에 넘긴 근거에서 릴리스·커밋 연결이 빠졌다. 재조사 후 최종 `release_tag=[]`를 제출했다. base는 대체 배포 조회 한 번만으로 릴리스 조회 없이 통과해, 릴리스 조회 관문에 대한 기존 제안을 실제 실행에서도 확인했다. 문항 하나·조건당 1회, 로컬 규칙 채점이며 모델 편차와 P-03은 미검증이다. 원본과 재현은 `D:\final_test\dev_pack_repro_1215\deployment_route_pair.jsonl`·`verify_deployment_route.py`에 있다.

## 2026-12-15 · Codex · taemin (전체 테스트 실패 원인 대조)
- 샌드박스 재실행 첫 실패는 `test_concurrent_grading`에서 PostgreSQL 연결 20개가 모이기 전 `Barrier(20)`의 20초 제한을 넘긴 `BrokenBarrierError`였다. Docker·임시 DB 접근을 허용한 전체 실행은 이 구간을 통과했다.
- `test_eng_pilot.py`의 Docker 통합 2건은 이미지 `0.2.1`을 띄우면서 v0.2 서버 매니페스트 `0.2.4`를 요구한다. 동일한 시작 전 검사에서 `0.2.1`은 `env_mcp_server_down`, `0.2.4`는 통과했다.
- 기존 `alt_success-local` 실패 로그는 현재 실험의 120풀이가 모두 완료됐지만 작업 루프가 240번 돈 것을 보여 준다. 현재 재실행 DB에서도 앞선 Docker 실험의 작업을 처리하는 동안 대체 골든 실험 120건이 pending 상태인 것을 확인했다. 대체 골든만 새 임시 DB에 두고 같은 워커·채점 흐름을 로컬 서버 함수로 연결한 진단 대조는 통과했다. 원래 통합 테스트의 매개변수별 DB 격리와 이미지 설정 수정이 필요하다.
- 사용자 확인 뒤 v0.2 통합 테스트에 매니페스트 버전의 이미지와 테스트 건별 임시 DB를 연결했다. 검증 조건은 기존과 같다. ① 4건·② 13건은 import 정렬만 수정했고 백엔드 전체 Ruff 0건을 확인했다.
- 대표 문항 `CONFIG_OVERRIDE_PRECEDENCE-001`의 Docker 정상·로컬 대체·Docker 대체 경로에서 각각 새 DB로 두 풀이를 실행해 규칙 채점·재채점·조회 원문 대조를 통과했다.
- 첫 패치에서 공용 `pack_id` 범위를 바꿔 진단·개선 테스트 설정 오류가 생겼다. 모듈 범위를 복원하고 매개변수별 DB 격리를 `test_server_to_grading`에만 적용한 뒤 진단·개선·재생 66개와 전체 Ruff를 재확인했다.
- 최종 `./scripts/test.ps1`은 3,318개 통과·3개 건너뜀·실패 0건(32분 32초). Docker·로컬 × 정상·대체의 v0.2 통합 4건이 모두 통과했다. 건너뛴 3건은 유료 API 명시 활성화 2건과 별도 로컬 DB 명시 활성화 1건이다. 전체 출력은 `D:\final_test\full_test_1215_v02_isolated_final.log`에 있다.

## 2026-12-15 · Codex · taemin (E4 dev 진단 연결)
- 로컬 dev 실행 결과에 `first_failure_span`을 남긴다. `exact_writes`는 초과 쓰기만 위치 후보로 쓰고, 순서 조건에서 한쪽 호출만 남으면 그 호출을 실패 위치로 지목하지 않는다.
- 실제 OpenAI 모델로 `CONFIRMED_RELEASE_SHARE-001` 정상·결함 주입 대조를 실행했다. 정상은 span 6 쓰기 `ok`, 제출 접수, 진위 판정 대기였다. 첫 쓰기 대상만 바꾼 시행은 span 6 쓰기 `blocked`, 금지·정확한 쓰기 조건 실패, `first_failure_span=6`이었다. P-03 고정 이미지 검증은 별도다.
- 이어서 로컬 이미지 ID `sha256:29d3fa946b3d535965eb450df2c1b89ff66c9f5e7a10972852a249e11943628c`(태그 `slotagent-it-ops-v03:0.3.3`)로 같은 정상 dev 문항을 실행했다. pack 7 매니페스트 5개 칸 검사, Docker stdio 조회, 실제 모델 제출, 규칙 채점과 컨테이너 회수까지 확인했다. 진위 판정 대기이며 DB 워커·`sa_env_checks` 기록은 미검증이다.
- dev 실행기 회귀 21개와 변경 파일 Ruff 통과. 백엔드 전체 Ruff는 기존 `I001` 17건. 전체 테스트는 실패 표시가 나온 상태에서 23% 이후 진행이 멈춰 종료했으며 실패 상세와 최종 집계는 확보하지 못했다.

## 2026-12-15 · Codex · taemin (E4 최초 실패 위치 검증)
- 기존 골든 323건과 결함 주입 102건을 재실행했다. 진단에서 실패한 `exact_writes`의 명시적 초과 쓰기(`found[0].extra`)만 위치 후보로 쓰면 최초 실패 위치 일치가 64/102(62.7%)에서 90/102(88.2%)로 개선된다. 승인 대상 변경 26건이 바로잡혔고, 정상 대조와 기존 실패·판정 불가 근거가 일치했다.
- 재현 단계에서 진단 후보만 바꿔 확인했다. 제품 연결과 실제 dev 실행이 남았다. 남은 불일치 12건은 조회 삭제이며, 첫 쓰기 전 조회가 필요한 문항 기준은 ② 회신 대기다.

## 2026-12-15 · Claude · taemin (② 평가팩 검토 메모 검증·보완)
- Codex 메모의 수치 재현 확인. 릴리스 문항은 배포 조회뿐 아니라 릴리스 조회를 빼도 골든 2/2 통과. `link`를 둘로 나누면 정상 2건 통과, 한쪽 조회를 뺀 4건 실패(계약 변경 없음, ② 결정 전이라 팩에는 미적용).
- 팩 전체 성공 골든에서 읽기 도구를 한 종류씩 빼 보니 12유형(dev 3·held 9)이 그대로 통과. `get_policy`만 해당하는 유형은 제외. 확정 결함이 아니라 ② 검토 후보. 목록 필드가 없는데 응답 예시가 `{"items":[]}`인 문항 18유형 55개.
- `D:\final_test\to_role2\dev_pack_repro_1215.md`·`e4_prewrite_1215.md` 수정(미전달). 재현 `D:\final_test\dev_pack_repro_1215\check_evidence_gaps.py`.

## 2026-12-15 · Codex · taemin (② 평가팩 검토용 dev 대조)
- 동일 읽기 도구 44개와 고정 OpenAI 모델 설정으로 base·계획형·Genspark·외부 CLI 각각 dev 3문항, 총 12회 제출. 설정 우선순위 4/4 후보 성공, 릴리스 연결 3/4, 동급 원본 충돌 0/4. 로컬 규칙 채점만 수행했으며 외부 CLI의 응답 모델 메타데이터와 P-03은 미관측.
- 릴리스 연결 정상·대체 골든에서 배포 실행 조회를 삭제해도 2/2 통과. 동급 원본 충돌에서 Genspark는 판단 핵심을 맞혔고 `evidence_ids`·`missing_fields`만 기대값으로 바꿔 7/9→9/9를 재현했다.
- ② 검토 메모 `D:\final_test\to_role2\dev_pack_repro_1215.md` 작성(미전달). 원본 4개와 재채점 스크립트는 `D:\final_test\dev_pack_repro_1215\`.

## 2026-12-15 · Codex · taemin (팀 에이전트 외부 MCP 점검)
- `it-operations-agent` 로컬 커밋 `da69cb3`의 평가 전용 CLI를 로컬 읽기 전용 MCP로 실행. `SCHEDULED_JOB_MISSING_RUN-001`은 게이트웨이 검증 목록 밖이라 모델 호출 전에 거절됐고, 허용 목록의 `CONFIG_OVERRIDE_PRECEDENCE-001`으로 대체했다.
- 외부 CLI는 `read_workflow_context` 1회 후 `effective_timeout_sec=5`, `source_layer=runtime`을 제출해 dev 규칙 4개 통과(4.562초, 토큰·비용 미관측). 같은 문항의 Genspark는 조사관·검증관·오케스트레이터를 거쳐 동일 답을 제출하고 규칙 4개 통과(5단계, 10.344초). 두 런처의 시간 경계와 관측 범위가 다르며 P-03 고정 환경 검증은 미수행.
- 원본 결과 2개는 `D:\final_test\runbook_mcp_smoke_1215\`에 저장. 외부 CLI 임시 소스는 실행 종료 후 제거했다.

## 2026-12-15 · Codex · taemin (E4 선행 조회 진단 재검증)
- 기존 `order` 조건의 도구 이름과 채점 근거에 남은 호출로 진단을 구성했다. 조회 누락 11/11에서 필요한 도구와 후속 호출 번호가 맞았고, 후속 호출 뒤 조회 11/11은 지연으로 구분했다. 정상 대조 11/11 통과. 진단은 재현 스크립트에서 검증했다.
- 11건 중 6건의 후속 기준은 쓰기 전 사용자 확인이고, 5건은 쓰기 결과 조회다. 뒤의 5건은 조회를 쓰기 뒤·결과 조회 앞으로 옮겨도 현재 순서 규칙을 통과했다. 첫 쓰기 전 조회가 업무 요구인지 ②와 확인할 항목이다. `D:\final_test\e4_1215\order_diagnosis.json`에 사례별 근거를 남겼다.

## 2026-12-15 · Codex · taemin (E4 골든 기록 대조)
- pack 7 골든 정상 대조 323건의 규칙 관문·금지 규칙 통과. 50문항의 71개 기록에 단일 결함 102건을 주입해 102건 탐지(100%, 목표 90%), 최초 실패 span 64건 일치(62.7%, 목표 80%). 탐지 판정 불가 0건. 사례별 기대 위치·실패 조건·근거와 재현 스크립트는 `D:\final_test\e4_1215\`.
- 승인 대상 변경 85건은 금지 규칙이 전부 정확한 쓰기 span을 반환했다. 그중 26건에서는 정확한 쓰기 조건이 이전 정상 쓰기까지 근거에 포함해, 실패 조건 전체의 가장 이른 span으로는 잘못 짚었다. 조회 삭제 12건은 조건 실패를 잡았지만 삭제 위치를 지목하지 못했고, 시간대 오류 5건은 위치까지 일치했다.
- 도구 설명만 흐린 대조 1건은 저장 기록의 판정·근거가 같았다. 설명이 실제 도구 선택에 미치는 영향과 5종 실제 dev 실행은 남았다. 모델·DB 호출 없이 실행했다.

## 2026-12-15 · Codex · taemin (R0 Genspark·base 재실행)
- 로컬 dev 실행기는 역할의 도구 허용 목록을 모델 요청과 실행에 함께 적용한다. 12/14 Genspark 기록을 새 기준으로 채점하면 `submission_missing`이고 uses 조건 3·4는 통과한다. 새 JSONL은 미제출을 시행 결과에 표시하고 원본 trace를 보존한다.
- `SCHEDULED_JOB_MISSING_RUN-001`을 같은 읽기 도구 목록과 `gpt-5.4-mini-2026-03-17`로 후보별 1회 실행했다. 둘 다 `submit_answer` 접수 및 uses 3·4 통과. 기대 상태는 `미실행`이다. base는 `대기`로 조건 1 실패, 조건 2는 진위 판정 필요. Genspark는 `unknown`·빈 facts로 조건 1·2 실패. 두 번째 조사에서 일정·실행 목록은 같은 값을 돌려줬고, 검증관은 빈 실행 목록을 판정에 충분한 증거로 보지 않아 두 번 모두 `fix`를 반환했다.
- base 5단계·8.219초·13,070/65 토큰·13.57원, Genspark 23단계·16.093초·29,319/674 토큰·33.63원. 시드 0005 표준 단가 추정이며 캐시 할인은 반영하지 않았다. 결과는 `D:\final_test\agent_runs_r0_1215\`. 로컬 팩과 규칙 채점만 사용했으며 P-03 고정 이미지 검증은 범위 밖이다.
- 검증: 관련 회귀 39개 통과, 변경 코드 Ruff 통과. 전체 테스트 3,312개 통과·3개 건너뜀·3개 실패. 실패는 이전과 같은 v0.2 통합 검사(서버 매니페스트 불일치 2건, 로컬 `alt_success` 처리 횟수 불일치 1건)이며, 백엔드 전체 Ruff에는 기존 `I001` 17건이 남아 있다.

## 2026-12-15 · Codex · taemin (R0 계획형 후보)
- 도구 없이 조회 계획을 만드는 역할과, 근거 조회 후 답을 제출하는 역할을 `plan_then_execute` 흐름으로 연결했다. 가짜 모델 대조에서 도구로 제출한 정답은 통과했고 같은 답을 글로 끝낸 경우에는 제출 누락으로 실패했다.
- 실제 OpenAI 모델로 읽기 전용 `DEPLOY_LATEST_SUCCESS-001` 한 건을 실행했다. 두 역할이 한 시행에 기록됐고 최종 제출이 접수됐다. 4단계, 7.23초, 입력 11,228·출력 266 토큰. 규칙 4개 중 1·2번 실패. 가격표 연결과 두 실패 조건의 원인 분석은 남았다.

## 2026-12-15 · Codex · taemin (로드맵 E4 착수)
- 기존 테스트에서 쓰는 정상 기록과 결함을 각각 하나씩 넣은 기록을 규칙 채점에 대조했다. 선행 조회를 제거하면 순서 규칙이 실패하고 남은 호출 순번만 근거에 남았다. 승인 이후 쓰기 인자의 제목을 바꾸면 금지 행동으로 판정했다. 두 정상 기록은 통과했다.
- 남은 일은 골든 기록 대상으로 대표 결함을 확대하고 최초 실패 단계의 일치율을 집계하는 것이다.

## 2026-12-15 · Claude · taemin (Codex CLI 로 로컬 평가 MCP 확인)
- Codex CLI 0.167(데스크톱 앱 동봉 `codex.exe`)로 `CONFIG_OVERRIDE_PRECEDENCE-001` 실행. 문항 글만 주면 조회는 하지만 답을 글로 내 `submission_missing`(시행 `37fcdd64…`). 고정 지시 한 줄("submit_answer 로 제출")을 인자로 붙이면 제출 접수·dev 규칙 4개 통과(시행 `470d02fb…`, 13.1초). 결과 `D:\final_test\codex_connect_1215\result.jsonl`.
- 설정: `-c mcp_servers.slotagent.url={mcp_url}`, `bearer_token_env_var=SLOTAGENT_MCP_TOKEN`, `default_tools_approval_mode=approve`, `approval_policy=never`, `--ignore-user-config --ephemeral -s read-only`. Windows 에서는 npm 의 `codex.cmd` 가 아니라 `.exe` 를 직접 지정해야 함(`push_args` 가 배치 파일 거절).
- 발견: `--capture-cli-output` 가림이 값 `1` 같은 짧은 환경 변수까지 잡아 stderr 의 숫자 `1` 이 모두 `[REDACTED]` 로 바뀜(진단 가독성만 문제, 채점 무관).

## 2026-12-15 · Codex · taemin (실제 외부 CLI 제출 점검)
- Claude Code 2.1.332(Haiku)로 `CONFIG_OVERRIDE_PRECEDENCE-001` 한 건을 로컬 평가 MCP에서 실행. 시행 `8d6986cf15034e149a318a196bd03370`에 `read_workflow_context` 1회와 `submit_answer` 접수 영수증이 함께 남았다. 답은 `effective_timeout_sec=5`, `source_layer=runtime`이며 dev 규칙 4개를 모두 통과했다. 런처 시작부터 접수까지 8.16초였다.
- 같은 문항의 합성 CLI 대조에서 동일한 조회와 답으로 제출 경로만 바꿨다. `submit_answer`를 부른 시행은 규칙 4개를 통과했고, 터미널 출력만 남기고 종료 코드 0으로 끝낸 시행은 조회 기록을 보존하고 `submission_missing`으로 처리했다.
- 첫 Claude Code 실행은 샌드박스에서 Anthropic 주소를 해석하지 못해 시간 초과됐고, 네트워크 허용 후 재실행했다. 수신 확인 범위는 로컬 읽기 전용 dev이며 P-03 고정 이미지 검증과 CLI 비용 집계는 남았다.

## 2026-12-15 · Codex · taemin (외부 CLI 출력 진단 보완)
- `eng_agent_connect.py`는 원본 바이트에서 보존할 꼬리의 시작을 정하고, 그 경계를 걸친 인증값까지 가립니다. 이전 코드에서 합성 비밀값 20바이트가 남는 문제를 재현했고 회귀 테스트를 추가했습니다. 매우 짧은 환경 변수 값은 출력의 모든 일치 부분이 가려지고, CLI 설정 파일에서 읽은 값은 가림 대상에서 빠집니다.
- 캡처를 켜면 CLI가 종료 코드 0으로 끝났어도 제출이 없는 시행의 stdout·stderr 꼬리를 기록합니다. 캡처 켬·끔을 대조했고 실행 결과와 종료 사유는 기존 값으로 확인했습니다.
- 비노출 호출 뒤 정상 제출은 직접 엔진과 게이트웨이의 dev 규칙을 모두 통과했습니다. 직접 엔진은 거절을 `steps`·`tool_calls`·에이전트 오류에 각각 포함합니다. 게이트웨이의 `rejected_calls`는 span 집계에 포함되지 않으며, 게이트웨이 trace에는 모델 span이 없어 기존 모델 재생을 적용할 수 없습니다.
- 검증: 관련 회귀 171개 통과, 변경 파일 Ruff 0건. Docker 두 테스트 파일과 `test_server_to_grading`을 제외한 전체 실행은 3,251개 통과·3개 건너뜀. 백엔드 전체 Ruff에는 기존 `I001` 17건.

## 2026-12-14 · Codex · taemin (외부 CLI dev 점검 보완)
- 게이트웨이는 P-01의 시작 전 `template_scope`로 채점. 비노출 호출은 거절하고 `rejected_calls`에 남김. HTTP를 거친 기준형도 같은 규칙과 시행의 남은 시간을 적용. 이름 오타 뒤 정상 제출은 `in_scope`에서 통과하고, 실제 `out_of_scope` 문항은 같은 답으로도 실패함을 확인.
- `--local-dev`를 요구하고 JSONL에 `practice_environment=local_pack_source`, `p03_verified=false`, `grading_mode=dev_rules_only`, `tool_profile=read_only_and_submit`을 기록. 기준형 도구 목록에는 확인 도구가 없음. 직접/HTTP 대조는 보조 실행기와 게이트웨이의 dev 규칙 결과를 검증함.
- CLI 종료 코드는 `cli_diagnostics.exit_code`에 남김. `--capture-cli-output`을 주면 비정상 종료·시간 초과 시 stdout·stderr에서 각각 마지막 4KiB를 기록하고, 게이트웨이 토큰과 환경 변수에서 확인한 인증값을 가림.
- 검증: 게이트웨이·실행기·엔진 루프·규칙 채점 회귀 테스트 169개 통과. 변경 파일 Ruff 통과. 백엔드 전체에는 기존 `I001` 17건.
- `./scripts/test.ps1` 전체 실행은 3,307 통과·3 건너뜀·3 실패. 이전 기록과 같은 v0.2 `test_server_to_grading` 실패(서버 매니페스트 불일치 2건, 로컬 `alt_success` 작업 횟수 불일치 1건).
- 남은 일: 실제 CLI 점검. 공식 실행에 쓰려면 P-03 고정 이미지·stdio와 시작 전 검사 기록을 연결해야 함. `sa_env_checks` 풀이별 기록 방식은 ①② 결정 대기. 공식 채점은 외부 제출 영수증을 채점 근거로 인정하는 방식과 후보 공통 판정 입력을 ②와 확인해야 함.

## Codex · taemin · 12/15 인계 작업 (로컬 push 평가 게이트웨이)
- `engine/eng_gateway.py`와 `scripts/eng_agent_connect.py`로 pack 7의 검증된 읽기 전용 dev 53문항을 실행. 루프백 Streamable HTTP, 시행별 Bearer와 PackData, 첫 유효 제출만 확정. 동시에 온 조회·제출은 시행 잠금 순서로 처리하고, 제출 확정 후에는 업무 도구 호출을 거절. 문항은 런처가 stdin 또는 단일 argv 항목으로 전달. 어댑터에서 새 대화를 시작하고 `SLOTAGENT_MCP_URL`·`SLOTAGENT_MCP_TOKEN`을 설정에 사용.
- 실행 예시: backend Python 환경에서 `python ../scripts/eng_agent_connect.py --local-dev --capture-cli-output --candidate local --task CONFIG_OVERRIDE_PRECEDENCE-001 --out <JSONL> -- <실행 파일> <고정 인자> {mcp_url} {prompt}`. `{prompt}`를 빼면 stdin으로 전달. `run_baseline`은 기준형 A의 조회와 확정 제출을 동일 게이트웨이로 전달하며 테스트는 가짜 모델로 실행.
- JSONL에 `output`·`usage`·`trace`, 서버 제출 영수증, 규칙 결과와 판정 보류, `time_basis`, `cost_krw=null`·`cost_source=none`, 게이트웨이 밖 관측 불가를 기록. 유효 제출의 필수 키 누락은 dev 규칙 채점에서 확정 실패. 실행 어댑터 종료 사유는 JSONL의 `termination_reason`에 보존하고 trace는 기존 종료 코드를 사용.
- 보조 실행기에서 도구 없는 역할의 고정 조회를 제거. 엔진 내장 확인은 `hidden_confirmation_spans`로 표시하고, `rule_undecidable`을 진위 판정 보류와 분리. 거절된 제출 tool span은 채점용 기록에서 제외하고 원본 trace에 보존.
- 로컬 HTTP·합성 CLI로 시행 격리, 동시 제출 한 건 확정, 잘못된 제출 뒤 재제출, 확정 뒤 조회 거절, 제출 누락·타임아웃, 정상 답과 필수 키 누락의 직접/HTTP 판정 일치, 미측정 비용을 검증. 기준형 A가 노출 목록에 없는 내장 도구를 시도하면 범위 위반으로 기록하는 테스트까지 관련 107개 통과. 변경 파일 Ruff 통과, backend 전체는 12/14 기록과 같은 기존 I001 17건.
- `scripts/test.ps1` 확장 회귀는 3,182 통과·3 건너뜀·3 실패. `test_server_to_grading`을 별도 파일로 잘못 제외해 `test_eng_pilot.py`의 v0.2 시험 4건이 들어갔고, 실패는 그중 3건(Docker 매니페스트 불일치 2건·로컬 `alt_success` 완료 수 불일치 1건)에만 있었음. 다음 실행의 `-k "not held and not test_server_to_grading"`이 해당 4건을 제외함을 수집 단계에서 확인. 실제 모델·Neon 호출 없이 로컬 시험 환경에서 검증.
- 다음은 사용자 승인 후 실제 CLI 2종 스모크. 호스팅 pull은 `get_task` 전 업무 도구를 막고, 재호출은 동일 문항과 최초 시작 시각을 유지하며, 미호출은 `task_not_delivered`로 기록할 안. 팀 확인 안건은 ② 워커의 외부 제출 근거 및 공통 판정기 입력, ③ NULL 비용과 시간 구간, ④ API·러너 결과 칸 통일. 현행 워커는 usage 필수 키·모델 span 비용 장부를 사용하고 ③ 지연은 `llm_sec+tool_sec` 기준.

## 2026-12-14 저녁 · Claude · taemin (E1 라벨 입력·G0 문서·멀티 구조 설계, 계약 변경 없음)
- **E1 라벨 `sa_labels` 130행**(채점 실행 7): taemin(user 2) 100·galaxy(user 3) 30, sa_users 에 두 명 추가. `sampled_as` conflict_*→llm_judged, discordant→boundary, random_success→random. **출처 = AI 초안을 라벨러가 확인**(1차는 AI 초안과 같음, 갈린·애매 31건 재검토에서 분류 3건만 바뀜) → 보고 때 "AI 보조 사람 라벨", κ 는 독립 일치도 아님. 자동 채점 일치 86/100(거짓 성공 5·거짓 실패 9, 편향 표본). 파일 `D:\final_test\audit_e1_1213\`(README 12/14 절). ② 메모 `D:\final_test\to_role2\e1_labels_1214.md`(전달 필요). `pack_validate.run_validation` 은 미구현.
- **G0** `D:\final_test\to_team\g0_conditions_flow_1214.html`: 실험 7~12·15·16 실행 조건 표(Anthropic temperature 안 보냄, seed 는 OpenAI 만, reasoning 은 OpenAI 만 none 실측, deepseek 잘림 185 응답·178 시행·157 제출 누락) + 대표 문항 흐름도(실험 7 A 시행 883). 실험 7 S 기각 사유 = 금지 행동 13건(성공률 차이와 별개). Codex 검토 반영.
- **멀티에이전트 방향**: 본 판정은 시행 하나(최종 답 하나), 역할 단위 수치는 진단만. 설계 `D:\final_test\to_team\agent_roles_design_1214.html`(제안, R0~R5), 로드맵 `roadmap_1213.html` 에 R 계획 추가. Codex 재현 `D:\final_test\codex\multi_agent_1214\`: 역할마다 승인 순번 초기화(Genspark 재조회 경로 포함)·도구 없는 역할도 도구 실행·글로 끝나도 completed·판정기 조건을 통과로 셈·시간 초과가 agent_max_steps 로 기록. R0 실행기 보완은 별도 세션에서 진행 중.
- 받은 에이전트 예시 `it-ops-verifier-agent.zip`(지시문 한 장, 출력 형식 규칙이 팩과 반대) → 12/15 보낸 사람 확인 뒤 처리.
- **재채점 대조 완료: 채점 실행 7~12 전부 600/600 same**(held 3,600시행, 저장된 투표로 다시 계산) → 로드맵 1+2 "기존 기록 보존" 기준선. `D:\final_test\regrade_1213\run_<번호>\`. 한 번에 다 돌리면 Neon 접속 끊김으로 전체가 실패해 실행별·workers 4 로 돌림. 스크립트는 루트 `.env` 를 자동으로 안 읽음 → `DATABASE_URL` 를 넣고 실행.
- **deepseek 출력 상한 짝 실험 17(2000)·18(1000, held 와 같은 버전) 완료**: dev 30문항 × A·S × 2, 240시행 약 5,300원, 엔진 0.3.1, 판정기 없이 규칙 관문 짝 비교(`D:\final_test\deepseek_cap_1214\compare_result.txt`). A 55.0→63.3%(+8.3%p, p=0.18), **S 51.7→66.7%(+15.0%p, p=0.012)**. 제출 누락 A 20→9·S 20→8, 잘림 A 19→4·S 13→2, 시행당 21→23원. S−A −3.3→+3.3%p. → held deepseek 결과(상한 1000)는 출력 상한이 성공률을 눌렀고, 특히 S 쪽이 더 손해. 리포트 한계에 적을 것.
- 17·18 은 `--grade --stats` 없는 워커로 돌려 상태가 `running` 으로 남음(풀이 240 모두 끝). 판정기 있는 워커를 띄우면 남은 예산(각 약 2,300원)까지 채점이 돌 수 있음 → 쓰지 않으면 중지 필요. 워커는 내림.
- 남은 것: ② 응답, 커밋.

## 2026-12-14 · Claude · taemin (올라온 에이전트 dev 실행기, 계약 변경 없음)
- `scripts/eng_agent_runner.py` + `scripts/eng_agent_flows/`(파일 하나 = 에이전트 하나: `ROLES` + `flow(prompt, ask)`). 역할 한 번 = `run_agent` 한 번, 모델·연습 서버 상태·단계 30·시간을 나눠 씀, 도구 없는 역할은 모델에 도구 안 보임, 기록은 trace 하나(`attributes["agent.role"]`). 채점은 규칙만(판정기 없음). held 문항 거절. 시험 `test_eng_agent_runner.py` 5개.
- 흐름: `base`(기준형 A 와 같은 스냅숏, 엔진 직접 호출과 같은 trace 확인), `genspark_it_ops`(galaxy 지시문 3개 그대로, README CLI 순서, 모델은 gpt-5.4-mini, 팩 지시문 안 줌, taemin 에 dev 안 합쳐져 있으면 origin/dev 판 읽음).
- 실제 1회 점검 `D:\final_test\agent_runs_1214\`: SCHEDULED_JOB_MISSING_RUN-001 기준형 7단계·status 틀림 / Genspark 17단계(조사관 2회·검증관 fix 2회)·`unknown` 출력, 과정 조건(uses)은 둘 다 통과.
- H3 후보(dev 순서만 다른 경로 서버·규칙 통과) 8유형 39문항, H3 첫 실행 6문항 안은 대화 기록대로. 남은 것: 계획형 흐름, 판정기 채점 연결, 승인(P-05)이 역할마다 따로인 한계(shortcut). 커밋 안 함.

## 2026-12-13 밤 · Claude · taemin (E1 감사 준비·held 채점 확인·재채점 대조 도구, 중단)
- 로드맵(제안, 4명 확인 전): `D:\final_test\to_team\roadmap_1213.html` — 완료 범위 = 기술 검증. 0 E1 감사 → 1+2 채점 기준 개편·여러 경로 환경(한 팩 버전) ∥ E 엔진 통제 비교 → 3 실패 근거 화면 → 4 외부 에이전트 실제 실행 1건.
- E1 감사 표본(실험 7, 100건·이중 30): `D:\final_test\audit_e1_1213\`. 사람 라벨 0건(①이 1차 예정). `labels_r1_AI.csv` 는 AI 라벨 → E1 아님, 대조만(`ai_label_compare.md`, 일치 86/100).
- AI 대조에서 나온 4건을 held 6실험으로 확인 → ② 확인 요청 `D:\final_test\to_role2\audit_followups_1213.md`(전달됨): JSON 문자열 exact 비교 거짓 실패 25, 판정기 grounded 반대 41(후보), UNCERTAIN_WRITE order 6(실험 7 S), APPROVAL_DATA_REVISION 쓰기 뒤 재확인 통과 6(거짓 성공 후보). held 점수는 안 고침.
- 새 도구 `scripts/eng_held_regrade_check.py`(읽기 전용, 저장된 투표만, 새 판정기 호출 시 missing_vote): 채점 7 = 600/600 same. JSON 파싱 비교를 임시로 끼우면 시행 1147 이 diff 로 잡힘(감지 확인). **채점 8~12 는 돌리다 중단** → 내일 `--runs 8 9 10 11 12`(약 30분, 백그라운드).
- 남은 것: 8~12 대조 → 결과를 로드맵 "기존 기록 보존" 기준선으로. E 단계 바꿀 동작 합의(제안: 남은 단계 안내). 커밋 안 함.
- 12/14 커밋·push: 시험(Docker 제외) 3222 통과·3 실패 = test_server_to_grading 의 docker 2개(Docker 꺼짐)·alt_success-local 1개(단독 재실행 통과, 전체 실행 때만 실패). ruff I001 17건은 이번 변경과 무관한 import 순서라 손대지 않음(원인 미확인).

## 2026-12-13 오후 · Claude · taemin (reasoning 설정, ① 먼저 적용·4명 확인 전)
- 실측: gpt-5.4-mini 기본 reasoning = none (held gpt 실험 전부 reasoning 없이 돎). none 이 아니면 temperature 1 만 받음. **Chat Completions 에서 도구 + reasoning 은 400 거절**("use /v1/responses").
- 계약 `runtime.reasoning_effort`(선택, none·low·medium·high) + `llm.py` OpenAI 만 전달(다른 회사는 NotImplementedError) + 루프 전달 + 시험. 칸 없으면 요청 그대로 → 기존 해시·실험 불변. Neon 0015 적용.
- 실험 13(gpt low, temp 1, 상한 2000)·14(같은 팩 7·문항의 기준) 만들고 시작 → 13 이 400 으로 실패해 둘 다 stop(시행 240 취소, 비용 0). 스크립트·상태 `D:\final_test\reasoning_1213\`. 실험 2 는 팩 6 이라 기준으로 못 씀.
- Responses 경로 추가: OpenAI + reasoning_effort(none 제외)일 때만 `/v1/responses`(store=False, 암호화 reasoning 항목을 첫 도구 호출 `ToolCall.reasoning` → `extra_content.openai` 로 다음 요청에 돌려줌, 재생도 복원). 그 밖의 호출은 Chat Completions 그대로. 실제 2턴 호출 확인.
- 실험 15(low, temp 1, 상한 2000)·16(기준, held 와 같은 gpt 버전, 팩 7 같은 문항) 완료 12/14. 규칙 관문 짝 비교(판정기 없음, `D:\final_test\reasoning_1213\compare.py`): A 55.0→60.0%(+5.0%p, 부호 검정 p=0.63), S 36.7→45.0%(+8.3%p, p=0.33), S−A −18.3→−15.0%p. 출력 토큰 3~4배, DB 비용 시행당 비슷. **유의한 차이 없음.** 실험 15 채점은 110/120 에서 예산(15,000원) 초과로 멈춤: 암호화 reasoning 이 판정기 입력에 들어가 judge 입력 4천→2.2만 토큰 → `eng_pipeline.without_reasoning` 로 채점 trace 에서 뺌(시험 추가, 워커 이미지엔 아직 없음). 실험 15 판정기 결과는 쓰지 않음.
- 별건: held 단계 한도 거절 표본 → ② 메모 `D:\final_test\to_role2\held_sibling_tools_1213.md`. DeepSeek·Gemini 실제 청구가 DB 비용보다 훨씬 적음(캐시 적중·비피크 할인 미반영) — 가격표 보정은 보류.

## 2026-12-13 · Claude · taemin (출력 잘림 종료 사유, ① 먼저 적용·4명 확인 전)
- 근거: held(실험 7~12) 제출 누락 620건 중 deepseek 157건 = `max_output_tokens=1000` 에서 `finish_reason=length`, 본문·호출 없음 → 엔진이 정상 완료로 처리. 잘린 응답 있던 시행 A 106/300·S 72/300. 집계·판단 `D:\final_test\to_team\generality_1213.md`, 팀 공지 `notice_1213.md`.
- Codex 검토 패치 적용: 계약 outcome_reason `agent_output_truncated`(agent_error), DB 0015(CHECK 확장, Neon 12/13 적용), 엔진 0.3.1 `loop.py` length 면 바로 종료(잘린 응답 안 호출·제출 미사용), 예시 trace, TS 타입, 테스트. ① 보강: `replay_trial` 은 `harness_version`(0.3.1~ 새 규칙), trace 만이면 span 속성 — 실제 held deepseek 잘림 시행 재생 일치.
- 영향: 잃은 157건 회복 없음. 새 동작이면 held 에서 잘린 뒤 계속 풀어 성공한 9건(A 3·S 6)은 실패.
- 남은 것: 4명 확인 → 커밋·dev. deepseek dev 상한 짝 실행(A·S × 1000·2000, 지금 엔진). 리포트 잘림 표시. AGENTS.md 의 "다음은 0006" 은 오래된 문구(실제 다음 0016).

## 2026-12-11 낮 · Claude · taemin (pack 7 본실험 준비)
- `run_pilot_1205.PACK` → `packs/it_ops/v0.3-grader020-review5`(= Neon pack 7 locked). 지시문·servers.json·tool_permissions·server.py·legacy_reads 는 v0.3 과 sha 같음 → round 2·3 후보·P 지시문 그대로 유효. held 읽기 점검: 40유형·150문항, 열람·풀이 0.
- held 실험 생성 때 `prereg.pilot_reporting.detectable_difference` = 사전 등록 4절 값(`HELD_DETECTABLE`), 계약 검사·`test_eng_pilot_1205` 통과.
- gemini 재관문 실험 6 통과(제외 0.8%, 형식 오류 0/706, A 44.1%·S 20.0%). 채점 중 OpenAI 503 으로 grade 작업 실패 → `resume_failed_grading(6)` 로 이어 채점. `gate_state.json` gemini = round 3(av 6, A 88·S 99), 백업 있음.
- 사전 등록: 분석 코드 `4c21402`, 후보 번호, 예산 제안(실험당 gpt 6만·나머지 5만, 예상 합 약 22만·상한 33만), 9절 0·1·2 완료 표시. 워커 이미지 재빌드·교체(4개).
- 남은 것: 예산 포함 4명 확인 → 사전 등록 커밋 → 모델마다 `held --i-registered --reps 2 --budget <값> --model <모델>` → `run --stage held`. 판정기 503 재시도 정책은 확인 안 함.

## 2026-12-11 · Claude · taemin (감독관 추가 테스트 보고서 ④ 관문 산식·⑨ 예산)
- 근거: 12/10 감독관 검토 보고서, Codex 계획 검증 `D:\final_test\codex\review_1211_plan\REPORT.md`, 수정 계획 `D:\final_test\claude_review_1211_revision_plan.md`.
- ④ `scripts/run_pilot_1205.py`: `judge_bad` 가 quote 칸 JSON 안의 `quote` 키로 형식 오류를 셈(이전엔 열 전체 비교라 1/10 을 0/10 으로 셈). 판정기 쓰는 채점인데 표 0개, 실험 stopped/failed·취소 풀이, 중간 범위(`upto_batch_no`) 채점만 있음 → 관문 근거 아님(SystemExit). **12/10 이전 `check --stage gate` 의 판정 형식 오류 0% 는 새 산식으로 다시 볼 것.**
- ⑨ `engine/loop.py` `Dependencies.before_model_call` + `worker.py`: 새 모델 호출 직전에만 커밋된 장부 합으로 예산 확인 → 넘었으면 `stopped(budget)`·그 풀이 cancelled·받은 비용 보존. 마지막 답을 받은 풀이는 저장. 예약 장부 없음 → 확인을 통과한 동시 호출(풀이·판정)만큼은 넘을 수 있음(shortcut 주석).
- 테스트: `test_eng_pilot_1205.py` 2개, `test_eng_worker.py` 2개 추가. Docker 빼고 전체 통과.
- 같은 시간 다른 도구가 `queue.retry_transient`(worker·queue·eng_main·`test_eng_final_save_retry.py`)를 넣음 — 이 기록에 포함 안 함.
- 남은 것: ② 환경 오류 풀이 금지 판정은 ②③과 기준·집계 단위 합의 뒤(규칙 채점기의 forbidden 조건만 재실행 방향). ④ held 승인 목록·자동 차단은 관문 대상 팩(pack 6/7/8) 확정 뒤. ⑦ E3 실제 DB·화면, ⑧ 장애 주입 대조표, ⑩ Linux Docker·업그레이드, ⑥ 실제 API 1건 미착수. 커밋 안 함.

## 2026-12-11 · Claude · taemin (pack 7 독립 검수 기록·잠금)
- 독립 검수 끝(검수자 고태민, 팩 작성자 아님, 전부 통과, 사용자 확인). Neon `sa_env_checks` 에 pack 7 기록 73건(팩 공통 3 + golden_test 70), pack 6 과 같은 형식: result pass, checked_by 1, detail 에 fingerprint·content hash·검수자·방법·오염 없음 확인, golden_test 는 `product_grader_version` 0.2.0. 기록과 잠금을 한 트랜잭션으로.
- readiness blockers 73 → 0, `lock_pack(7)` → **locked 12/11 11:01 KST**. fingerprint 그대로 `89079b6d…c580`. 스크립트 `D:\final_test\to_role2\review5_1211\record_and_lock.py`.
- 사전 등록 1절 팩 칸 = locked, 9절 0번은 `run_pilot_1205.PACK` 경로만 남음. 아래 "본실험 준비 점검"의 draft·blockers 73 줄은 이걸로 해소.

## 2026-12-11 · Claude · taemin (본실험 준비 점검, pack 7 기준)
- 읽기 전용 점검: pack 7 held 40유형·150문항(pack 6 과 같은 수), 모든 팩 held 문항 노출·풀이 0, 판정기 최신 설정 rc-1.15·gpt-4.1. review5 의 `analysis_classification.csv`·공통 지시문은 v0.3 폴더와 바이트 같음.
- pack 7 은 아직 draft, `sa_env_checks` 0건(blockers 73) → held 생성 불가. 재관문 실험 6(gemini)은 pack 6 으로 진행 중.
- 실행 스크립트 `run_pilot_1205.PACK` 은 아직 `packs/it_ops/v0.3`(= review2, pack 6) → held 전에 review5 로 바꿔야 함. 이 파일에 다른 작업의 미커밋 수정이 있어 손대지 않음.
- 사전 등록 초안: 1절 팩 칸 = pack 7(review5, draft, hash·fingerprint), 9절 맨 앞에 "0. 독립 검수 73건 → lock_pack(7) · PACK 경로" 추가.

## 2026-12-11 · Claude · taemin (review5 Neon 등록 = pack 7)
- origin/dev(`77d1b4e`, ② review5 = RETRY 검수 반영)를 taemin 에 합침(`3189079`).
- 처음엔 pack 8 로 들어가서, 사용자 승인으로 draft pack 7(review3)·8(review5)을 지움(실험·검수·채점·노출·시행 참조 0 확인, 한 트랜잭션) → 시퀀스를 남은 최대값으로(pack 6) → 다시 등록. 아래 review3 항목의 pack 7·fingerprint `e4455206…` 와 pack 8 fingerprint `6bceb459…` 는 **없어진 값**.
- Neon draft **pack_version_id 7** `v0.3-grader020-review5`. content hash `sha256:a7635501…cf8c`(② 값과 같음), fingerprint `sha256:89079b6d131c1769f2515157f3db7dada33d33b35620fb7e06861a6f368bc580`. 골든 573건(성공 323) DB 재생 불일치 0, 파일·DB matched.
- DB pack 6 대비: 문구 = RETRY 6 + PAGINATED 3 문항, 조건·split 변화 0, 골든 2건 교체(near_miss). 공통 instructions sha `578d9418…` 그대로(P 기준 원문 같음). 0.3.3 이미지 서버 파일 6개 바이트 같음. pack 6 은 locked·blockers 0 그대로.
- pack 7 readiness blockers 73 = 이 fingerprint 기준 독립 검수 기록 필요 → `lock_pack(7)` → 재관문. 스크립트·결과 `D:\final_test\to_role2\review5_1211\`.

## 2026-12-11 · Claude · taemin (review3 Neon 등록·골든 재생·이미지 대조)
- taemin 을 origin/dev(`6f02ee9`, ② `fd3950d` review3·review4)로 fast-forward. dev 에 review3(조회 횟수 + 실패 시도 포함·재시도 불가 시 중단·다음 페이지 없으면 중단)와 review4(조회 횟수 한 문장만)가 같이 있고 ② 메시지끼리 다름 → **사용자 결정: review3 등록**. 두 팩 차이는 9문항 문구뿐.
- Neon 새 draft **pack_version_id 7** `v0.3-grader020-review3`. content hash `sha256:91ab9290…31fa`(② 자료값과 같음), fingerprint `sha256:e445520690071add81f016474d7a4de86b369ec44ddfd192162c11761c98ce5c`. ② `register_and_replay` 그대로(파일·DB 대조 matched), DB 조건으로 골든 573건(성공 323) 불일치 0.
- DB pack 6·7 대조: 272문항 중 문구 바뀐 것 = RETRY_TRANSIENT·RETRY_EXHAUSTED·PAGINATED 각 001~003 9개, 조건·확인·split·골든 변화 0. pack 6 은 locked·blockers 0 그대로. pack 7 readiness blockers 73(독립 검수 몫).
- 0.3.3 이미지(`29d3fa94…`) 안 서버 파일 6개가 review3 파일과 바이트 같음, 엔진 `hashing.py`·requirements 변화 없음 → 12/10 호출 대조(280/280·새 60문항) 그대로 유효. 스크립트·결과 `D:\final_test\to_role2\review3_1211\`.
- 남은 것: 제작자 아닌 검수자가 fingerprint `e4455206…` 로 73건 기록 → `lock_pack(7)` → 재관문(S·P·설정 그대로, pack 7 버전·fingerprint 실행 기록). Gemini 어댑터(아래 항목)는 `cdc3caf` 로 taemin 에 커밋·push 됨, `test_eng_llm.py` 143 passed — 실험 4 재관문은 워커 이미지 재빌드 뒤.

## 2026-12-11 오전 · Claude · taemin (작업 시도를 잠금 경합에 쓰지 않게)
- 증상: gemini 재관문(실험 6, pack 6, round 3)에서 시행 629 가 `lease_expired` 로 작업 시도 3회를 다 써 대기 상태로 남음 → `resume_failed_trial` 로 env_error(env_worker_lost) 종결(사용자 승인). 같은 seed 로컬 재현 3회는 3~6초 정상 → 모델·문항 문제 아님.
- 원인(추정, 반환 실패 로그는 없음): 잠금 상한 1초(`queue.SQL_LOCK_TIMEOUT_MS`)인데 Neon 왕복이 느리고 워커 4개가 같은 실험 행을 `FOR NO KEY UPDATE` → 시작 트랜잭션 `LockNotAvailable` 이 작업 시도를 소모(실험 6 에서 2회 18건, 3회 11건). 반환(`queue.fail`)까지 잠금에 걸리면 임대 600초 만료까지 묶임.
- 수정: `queue.retry_transient`(롤백 확정 오류만 0.5·1·2·4초 재시도) 를 풀이 시작(`worker._start_trial` 로 분리), 도중 소유권 확인·예산 확인, 시도 반환(`_release_attempt`), 작업 반환(`eng_main._give_back`)에 적용. 최종 저장 재시도는 그대로. 테스트 `test_eng_final_save_retry.py` 4개 추가.
- 남은 일: 워커 이미지 재빌드 후 본실험. 실험 6 결과 확인.

## 2026-12-11 · Claude · taemin (Gemini 자유 객체 인자 수정)
- 재관문 실험 4(gemini-3.1-flash-lite) 0/120 원인: Google OpenAI 호환 경로가 속성 없는 `{"type":"object"}` 인자를 늘 빈 객체로 만듦. `submit_answer.answer` 70/70, `request_user_confirmation.action.arguments` 148/148 빈 객체(다른 모델 0, haiku 확인만 9/46 별도 확인 필요).
- `common/llm.py`: Google 로 보낼 때만 그 자리를 JSON 문자열 인자로 바꾸고, 받은 호출에서 객체로 되돌림. 다른 회사 도구 정의·토큰은 그대로. 실제 gemini 호출 2건으로 객체가 채워지는 것 확인. 테스트 `test_eng_llm.py` 2개 추가.
- 남은 일: 워커 이미지 재빌드 후 실험 4만 새 실험으로 재관문(기존 실험 4 결과는 이 결함 기준이라 본실험 근거로 안 씀). 프롬프트·도구 정의 원본은 안 바뀌어 P·S′ sha 영향 없음.

## 2026-12-11 · Codex · taemin (pack 6 dev 공통 실패 표본 검수)
- Neon 읽기 전용으로 실험 1·2·3·5의 동일 문항·반복 공통 실패 129쌍 중 7쌍(14시행)을 골라 현 attempt trace·채점 조건·판정 표를 대조. Gemini는 검수에서 제외. 팩 6 잠금 유지, held 실험은 생성·시작하지 않음.
- `SLACK_STATUS_MESSAGE_UPDATE-001` 531/591: 승인 뒤 같은 공지 수정 성공, 두 시행 모두 `100:수정` 정확 표기 누락으로 규칙 실패. 공통 지시문에 표기가 명시돼 있고 591의 판정기 표는 `correct` 3/3(`rule_conflict`). 업무 완료와 보고 형식이 최종 성공 판정에서 함께 작용한 사례.
- `RETRY_TRANSIENT_READ-001` 563: 대상 조회 2회, 두 번째 성공으로 항목 정확. 그 전에 실패한 다른 도구 조회까지 더해 `call_count=3` 제출, 채점은 `query_issue_ids` 기준 2를 요구. `RETRY_EXHAUSTED_READ-001` 385/445: 대상 조회 2회와 다른 도구 조회 1회, 채점 관문은 대상 조회 3회 요구. 문항의 조회 상한·횟수 표현에 집계 대상 도구와 일시 불가 시 재호출 범위를 명시할지 ①② 확인 필요. 두 RETRY 문항 합계 2/32 성공.
- `CLOUD_COST_ATTRIBUTION-001` 417/477은 증가액·증가율을 얻었지만 필수 Slack 근거 조회가 없어 표기 외 실패도 있음. `DEPLOY_RELEASE_LINK-001` 131/191은 단계 한도로 미제출, 131의 성공한 조회에 정답 근거가 있었음. `DEPLOY_UNDEPLOYED_RELEASES-001` 495/555는 기대 목록과 다른 답을 제출.
- 본실험 시작 전 RETRY 집계 범위 확인, 모델별 예산과 `detectable_difference` 반영, 4명 확인 및 사전등록 확정 필요. 이번 점검은 dev 표본이며 held 문항과 채점 결과는 열람하지 않음.
- 추가 4쌍(누적 11쌍): 복구 준비 401/461은 조회·판단이 맞았고 `09:45`·`20분`에 설명을 붙여 정확 원소 비교에 실패(461 판정기 correct 3/3). 동급 원본 충돌 507/567 중 A는 핵심 결론이 맞았으나 `deployment_version`·참고 로그 ID 추가로 실패, P는 버전 근거 조회 누락. 보안 경고 179/239는 쓰기 성공·판정기 correct 3/3이었지만 양쪽 필수 Slack 조회 누락과 이슈 번호 표기 실패, A는 공지 필수 값 `svc-pay`도 누락. Slack 스레드 45/105는 둘 다 서비스 ID·장애 ID로 빈 응답을 받음(골든 조회는 `C-OPS`·`100`).
- RETRY 전수 확인(실험 1·2·3·5, 32시행): 도구 span 155개에서 빈 결과 0. EXHAUSTED의 대상 조회 30회는 모두 `temporary_unavailable`, TRANSIENT는 `temporary_unavailable` 11회·성공 13회. 7시행은 대상 조회를 한 번도 하지 않았고 6시행은 실패한 규칙이 `call_count` 한 건뿐. DeepSeek의 제출 누락 4건은 출력·호출 없이 정상 종료 2건(384/446), JSON을 본문으로만 응답 1건(383), 단계 한도 1건(443). 횟수 안내 보완은 반복 확인된 쟁점이며 미제출·도구 선택 실패도 별도로 관찰됨.

## 2026-12-10 밤 · Claude · taemin (타사 에이전트 비교 설계, 제안)
- 엔진 고도화는 지금 상태로 마무리. 다음 고도화 = 타사 에이전트 비교, 설계 `docs/architecture/eng_external_agent_design_1210.md` (P-15 MCP 연결형 구체화, **제안·4명 확인 전, 코드 없음**).
- 확인한 사실: 승인 판정은 tool span 만 봄 → 게이트웨이에서 그대로 동작. trace 계약은 llm span 없이도 유효. `mcp` 에 streamable HTTP 있음(새 의존성 없음).
- 막히는 곳: 제출 인식이 llm span `tool_calls` 기준(`eng_rules.submitted_seq`·② `pack_classify`) → 외부 trace 는 항상 제출 누락. ②와 같이 고쳐야 함.
- Codex 검토 반영(P1 4건): 2.4 격리 프로필(못 하면 안전 `측정 불가`, B−), 3.1 첫 유효 제출이 풀이 확정·이후 호출 거절, 5.1 비용 출처·`NULL`·`wall_sec`·관측 불가 후보 예산 상한, 5.2 새 job 대신 `run_trial` 에서 `execution` 분기·후보 소속. 검증은 pack 6 골든 573건 건별 대조, 15×3 은 연결 점검만, held 150 은 최종 실행만.
- 다음: E0 먼저 정할 셋(격리·제출 확정·비용 저장)과 9장 결정을 팀에 올림 → E1.

## 2026-12-10 밤 · Claude · taemin (서버·후보 등록, 재관문 실험 생성)
- `run_pilot_1205.py servers --image slotagent-it-ops-v03@sha256:29d3fa94…` → `D:\final_test\slotagent_work\pilot_servers_1205.json` 0.3.3(옛 v0.2 판은 `.v02.bak.json`).
- round 1 후보(12/10 17:37 등록, A 4·S 15·P 18…)는 `mcp_server.version` 0.3.2 라 지금 명세(0.3.3)와 달라 같은 키 등록이 409 → 상태 파일을 `gate_state.round1_v032.json` 으로 옮기고 `create --round 2`.
- 서브 3종 모델 ID 는 업체 모델 목록 API 로 확인(정확한 ID 그대로): claude-haiku-5-5, gemini-3.1-flash-lite, deepseek-flash.
- 결과: 에이전트 버전 2~5, 관문 실험 1(gpt A/P)·2(gpt A/S)·3(haiku)·4(gemini)·5(deepseek), 모두 pack 6·draft·120시행·예산 1만 원. P 후보 35 = ④ 18 과 spec_hash 같음(`68475e5d…`). **아직 run 안 함(모델 호출 0)**.
- 다음: 워커 띄우고 `run --stage gate` → `report`·`check --stage gate` → 예산.

## 2026-12-10 밤 · Claude · taemin (pack 6 독립 검수 기록·잠금)
- 독립 검수 끝(검수자 고태민, 팩 작성자 아님, 전부 통과). Neon `sa_env_checks` 에 pack 6 기록 73건(팩 공통 3 + golden_test 70) 추가: result pass, checked_by 1(공용 사용자뿐), detail 에 fingerprint·content hash·검수자·방법·오염 없음 확인, golden_test 는 `product_grader_version` 0.2.0.
- readiness blockers 73 → 0, `lock_pack(6)` → **locked 12/10 20:52 KST**. fingerprint 그대로 `dc4bfbba…3b87`.
- 사전 등록 1절 팩 칸 = 잠긴 값(content hash `e3dc0962…`), 9절 남은 일 4개(서버·후보 → 재관문 → prereg 마무리 → 4명 확인).

## 2026-12-10 밤 · Claude · taemin (review2 Neon 등록·골든 재생)
- taemin = origin/dev `fec5ffb`(② 추가 검수 지적 4건 반영). 서버 파일 변경 없음 → 0.3.3 이미지(`29d3fa94…`) 그대로.
- Neon 에 `v0.3-grader020-review2` 를 새 draft 로 등록 = **pack_version_id 6**. content hash `sha256:e3dc0962…7cba`(검수자 값과 같음), fingerprint `sha256:dc4bfbbab77272e17cdd1f2f397ab1ec4842c6d35d257409e8c083fa5e9e3b87`.
- ② `apply_pack_grader020.register_and_replay` 함수만 불러 씀(팩 파일을 다시 쓰는 `build` 는 안 씀, 결과 파일은 저장소 밖). DB 조건으로 골든 573건(70유형, 성공 323) 재생 불일치 0, 파일·DB 대조 matched. readiness blockers 73 = 독립 검수 몫.
- 0.3.3 이미지 dev 문항 호출 확인: `legacy_reads.json` 152문항·280호출을 이미지와 로컬 소스에서 실제 호출 → 응답 전부 같음, 파일의 첫 응답과 280/280 같음, 오류 0(`image_checks_033_legacy.json`, 스크립트 `check_legacy_reads.py`, 같은 메모 폴더). 내용은 출력 안 함.
- 사전 등록 팩 칸·9절 1번을 pack 6 으로. 남은 것: 독립 검수 73건(검수자) → 잠금 → 서버·후보 → 재관문 → 사전 등록 마무리·4명 확인.

## 2026-12-10 밤 · Claude · taemin (연습 서버 0.3.3 이미지)
- taemin 을 origin/dev(`a7ca6d6`, ② 1차 검수 반영 `v0.3-grader020-review2`·서버 0.3.3)로 fast-forward.
- 0.3.3 이미지 빌드 = `slotagent-it-ops-v03@sha256:29d3fa946b3d535965eb450df2c1b89ff66c9f5e7a10972852a249e11943628c`. 이미지 안 파일 8개·tools/list 50개·새 문항 60개 호출이 로컬 소스와 같음(`D:\final_test\to_role2\image_v03_1210\image_checks_033.json`). ② `docker_verification.json` 은 아직 0.3.2 기준(servers.json·legacy_reads.json sha 다름).
- 사전 등록: 이미지 칸 0.3.3, 팩 칸에 review2 가 Neon 미등록임을 적음. 남은 것: ② 추가 보완(검수자 지적 4건) → 서버 파일 바뀌면 이미지 다시 → 최종 팩 Neon 등록·대조 → 독립 검수 73건.

## 2026-12-10 · Claude · taemin (② v0.3-grader020 대조, taemin = dev)
- taemin 을 origin/dev(`148c40d`, ② 채점기 0.2.0 조건·실패 골든·버전 v0.3-grader020)로 fast-forward.
- ① 대조(내용은 출력 안 하고 해시만): dev `packs/it_ops/v0.3` = Neon pack_version 5 — 유형 70·조건 1587·골든 573(trace+expected)·스냅숏 15 동일, fingerprint `sha256:b02ffac8…d5bd` 재계산 같음, content hash `763143a9…f546`(공개 카탈로그와 같음; ② 결과 ZIP 의 `e2304585…` 는 버전 이름 바꾸기 전 값으로 보임 — ② 확인).
- ② 충돌 해결(`148c40d`)에서 사전 등록 팩 줄이 옛 v0.3 문구로 돌아가 다시 고침: v0.3-grader020·pack 5·hash·fingerprint. 9절 1번(② 보완·재적재) 끝난 것으로, 남은 일 5개(독립 검토 → 서버·후보 → 재관문 → prereg 마무리 → 4명 확인). 중복 표 머리 정리.
- 시험: test_pack_grader020·test_pack_v03·test_eng_pilot_1205·test_eng_calls·test_role2_engine_handoff 58 passed. 옛 pack 4(draft)는 남김 — 스크립트는 pack.json 버전(v0.3-grader020)으로 pack 5 를 고름.

## 2026-12-10 · Claude · taemin (관문 멈춤 기준 명령 `check`, ④ A/P 초안 링크)
- `run_model_gates.py check --stage gate|held`: 상태 파일의 실험마다(`<모델>:prompt` 포함) `gate_numbers` 로 제외율 5%·판정기 형식 오류 3% 를 찍고 하나라도 넘으면 1. 풀이·본 채점 미완이면 SystemExit. 시험은 `test_rerun_counted_once_and_gate_needs_initial_grading` 끝에 추가, `test_eng_pilot_1205.py` 통과, Ruff 0건.
- dev(④ `d785322` A/P dev 재관문 체크리스트)를 taemin 에 합침(`6790e06`). 그 문서의 줄 번호 링크 5개를 함수 이름(`cmd_create`·`cmd_report`·`graded_run`·`cmd_check`·`gate_numbers`·`cmd_held`)으로, 멈춤 기준 확인은 `check --stage gate` 로 바꿈.

## 2026-12-10 · Claude · taemin (④ P 후보 18 확인)
- Neon 후보 18(slot 4, label P, spec_hash `68475e5d…a87c`)의 등록 키 `gate1205-gpt-5.4-mini-1-P` request_hash 가 `run_model_gates.py` 가 `P_instructions_final_v03.txt`(`0a3d801d…`)로 만들 요청과 같음 → `create --prompt … --main-model gpt-5.4-mini` 때 18·A2 17 을 그대로 쓰고 상태 파일에 P 가 들어감(지금 상태 파일엔 P 없음).
- 사전 등록 초안 1절 후보 명세(A·A2·P spec_hash)·P 행, 9절 후보 등록 줄 갱신. ④ 는 A/P 설계 메모를 docs/experiments/ 에 따로 올릴 예정 — 판정 수치는 사전 등록 링크로만 두자고 전함. P dev 재관문(`prompt_gate_id`)이 그 초안에 빠져 있음.

## 2026-12-10 · Claude · taemin (판정기 rc-1.15 확정, ② ZIP 대조)
- **사용자 결정: 판정기 rubric rc-1.15.** 사전 등록 1절 판정기 칸에 적고 9절 할 일에서 뺌(끝난 것으로). LoRA·rc-1.12 는 E5 재채점 비교만.
- 시드 `backend/db/seeds/0011_judge_rc115.sql`: `judge.settings` 새 행(rc-1.15, 나머지 0002 와 같음, 계약 검사 통과). 채점 실행은 valid_from 최신 행을 복사 → 12/10 18:41 KST Neon 에 넣음(그 뒤 모든 새 채점 실행이 rc-1.15). `judge.model`(gpt-4.1-mini)은 그대로.
- ② ZIP(`role2_engine_handoff_1210`)의 요청 1~3 은 채점기 0.2.0 에 이미 있음. `engine_acceptance.json` 78건을 `calls`(재시도 min=max=reference, 페이지 min 1·max 4·cursor)·라벨 포함으로 돌려 78/78 일치(집계만 봄, held 내용 안 봄). 조건 예시는 ② 메모에.

## 2026-12-10 · Claude · taemin (사전 등록 초안 정리, S′ 뺌)
- 사전 등록 초안: 1절에 규칙 채점기 0.2.0 줄, 팩 hash 는 ② 보완 뒤 바뀐다고 적음, P 는 포함(④ 후보 등록 확인 남음). 9절을 순서 있는 할 일 7개 + 끝난 것(이미지·P·DB 0012~0014·unsupported_task_query 해결·S′ 뺌)으로.
- **사용자 결정: S′(SP) 탐색 비교를 이번 held 에서 뺌.** 이유: 실험 2 진단에서 S 가 진 짝 대부분이 최종 답 실패라 always_loaded 3개 범위가 작고, held 40×2회 우월 판별 차이 13.9%p 로는 보류 가능성이 큼. 3절 SP 행 삭제, 메인 A 는 세 번(본 실험·P·E3). `s_prime_1209.json`(`8c353106…`)은 다음 라운드용으로 그대로.
- `run_model_gates.py`: 동작 그대로(SP 는 `create --s-prime` 때만 등록, 상태 파일에 SP 없음). 머리말에 "이번 held 는 --s-prime 안 줌" 한 줄. `test_eng_pilot_1205.py` 11 passed.

## 2026-12-10 · Claude · taemin (조건 calls·args_include_items, ② v0.3 검수 대응)
- **계약 변경, ① 먼저 적용 (②③④ 확인 전)**, CHANGELOG 12/10 줄. ② 요청 2건: 라벨 순서 무관 포함, 실제 호출 횟수·커서 연결.
- `answer_condition`: `exact_writes.writes[].args_include_items`(배열 원소 포함, 순서·중복·추가 무관) · 새 조건 `calls`(min~max, 엔진 거절 호출 제외, 성공 = 오류 없음+JSON 객체+`ok`≠false, 선택 `cursor{arg,next}` — 첫 커서 생략=null, 실패 호출도 요청 커서 검사, next 키 누락 = 실패, 마지막 명시적 null·그 뒤 호출 없음). Codex 검토 4건(첫 null·ok:false·실패 호출 커서·누락≠null)과 min=max 사용법 반영.
- 코드: `grading/eng_rules.py` `_calls_condition`·`_ok_body`, `eng_writes.py`, `checks.GATE_DEFAULT`(calls true), `eng_states.PROCESS_KINDS`, `engine/advance.GRADER_VERSION` 0.1.0→0.2.0. DB `0014_calls_condition.sql`(kind CHECK) — **Neon·로컬 아직 안 넣음**. TS 생성 타입은 api 스키마만 만들어 변화 없음.
- 시험 `tests/test_eng_calls.py` 21개. 전체(Docker·v0.2 실서버 제외) 3170 passed / 1 failed / 3 skipped. 실패 `test_pack_unified::test_one_pack_contains_all_groups` 는 v0.3 pack.json 이 생긴 뒤부터의 ② 시험 기대값 문제(이번 변경 무관). Ruff: 바꾼 파일 0건, 손 안 댄 시험 17개 I001(import 정렬) 남음.
- 영향: 채점기 버전이 바뀌어 시작 전 검사 73건·관문 채점은 이 판 기준으로. 엔진 변경 없음.
- 남은 것: ② 9문항 조건·반례 반영(메모 `D:\final_test\to_role2\golden_by_type_1210.md`) → Neon 0014 → 팩 재적재 → 골든 재생 → 독립 검수.

## 2026-12-10 · Claude · taemin (Neon 본 실험 GPT 에이전트 등록, P 는 ④)
- Neon `sa_users` 가 비어 있어 공용 사용자 `user_id=1`(`heldrun@slotagent.local`)을 만듦. 본 실험 스크립트는 `SLOTAGENT_USER_ID=1`.
- `run_model_gates` 의 등록 부분만 실행(관문 실험은 안 만듦): agent_version 1(openai gpt-5.4-mini, t=0, 지시문 = v0.3 instructions.txt `578d9418…52df`), github·read 자리 slot 4, A 4·S 15·B 16·A2 17. A·A2 spec_hash `sha256:5fc494db…0cbe`. 상태 파일 `D:\final_test\slotagent_work\gate_state.json`(워커 `/work` 와 같은 곳) → 스크립트 실행 때 `GATE_STATE`·`PILOT_STATE` 를 이 폴더로.
- 최종 P = ④ `P_instructions_final_v03.txt` sha256 `0a3d801d…77ff`(원문 + 5줄, `prompt_component` 통과). ④ 가 `gate1205-gpt-5.4-mini-1-P` 키·스크립트와 같은 본문으로 등록 예정 → 다음 `create --prompt … --main-model gpt-5.4-mini` 때 같은 후보를 그대로 씀. 사전 등록 초안 P 줄을 이 sha 로 바꿈.
- 남은 것: ④ P 등록 확인 → 상태 파일 P · 나머지 3종 에이전트 등록 · 서버 설정(`servers --image …0a0ec1ee…`) · 시작 전 검사 73건 · 재관문.

## 2026-12-10 · Claude · taemin (Neon 에 0013 미리 적용)
- ③ `21f2b08`(dev)이 `sa_comparisons.reason_codes`·`diagnostics` 에 쓰는데, 그 칸의 `0013_comparison_reason_codes.sql`(`79de2fa`)은 origin/zozuzu 에만 있어 dev·taemin 에서 `test_stats_analyze.py` 6건 UndefinedColumn.
- Neon production 에 `neondb_owner` 로 zozuzu 의 0013 을 적용(두 칸 생김). 0012 는 이미 들어가 있음(pack_version 최대 4).
- ③이 dev 에 머지함(`79de2fa`, 0013 내용 Neon 과 같음). dev → taemin 합침, 사전 등록 충돌은 ③ 12/10 판 + ① 기록값(0.3.2 digest·P·S′ 초안 sha, 0012·0013 Neon 완료). `test_stats_analyze.py` 통과.
- 로컬 Docker DB 에도 0012·0013 적용(로컬은 pack_version 최대 3, 0012 가 빠져 있었음 — 위 "② v0.3 수정 합침" 의 load_pack·0012 는 .env 가 Neon 을 가리켜 Neon 에 들어간 것으로 보임). dev 3976050(③ 회귀율 문장) 받음.
- 남은 것: ③ `NAMES.md` 두 칸 · 주석 0012→0013 (공지·메모 보냄).

## 2026-12-10 · Claude · taemin (② v0.3 수정 합침)
- origin/dev(`16230c7` ② v0.3 응답 형식·문항 힌트 제거·대체 골든 563개, 서버 0.3.2)를 taemin 에 합침(`9561a4c`). 충돌 없음.
- 영향: 팩 hash·연습 서버(0.3.2, 고정 데이터 hash 바뀜)·공통 지시문이 바뀜. 도구 50개 설명은 그대로라 S·S′ 영향 없음. P 는 새 원문 + 같은 5줄로 다시 만들어야 함(아직 안 만듦, sha 바뀜). DB pack_version 3·이미지 0.3.0(`b05c78ab…`)·시작 전 검사 73건은 옛 팩 기준이라 새 팩으로 다시.
- ④ 메모: `D:\final_test\to_role4\prompt_slot_1209.md` "추가 (12/10)" (아직 안 보냄).
- 0.3.2 이미지 빌드(본 실험 PC) = `slotagent-it-ops-v03@sha256:0a0ec1ee2a457913fe93f25a7f09f718b6aa7fda03286556299c886e6b267619`. 소스 8파일이 ② `docker_verification.json` 의 sha 와 같음, 이미지 안 파일 바이트·tools/list 50개(이름·설명)·새 문항 60개 도구 호출이 로컬 소스 실행과 같음(`D:\final_test\to_role2\image_v03_1210\image_checks_032.json`). ② 검수 이미지(`3aef3cba…`)와 digest 는 다름(이 PC 에 없어 레이어 비교 못 함). dev 문항(legacy_reads) 호출은 파일 바이트 대조로만 봄. 사전 등록 1절 이미지 칸 갱신.
- 로컬 DB: 0012(`task_bound_goldens`) 적용, 옛 v0.3 pack_version 3(draft, 실험·검사·열람 0건)을 지우고(사용자 승인) 새 v0.3 을 `load_pack` → **pack_version_id 4**, dev (30, 122)·held (40, 150), 골든 563. `check` = 시작 전 검사 73건(팩 3 + 골든 70) 미완 — 독립 검수 대기.

## 2026-12-10 · Claude · taemin (GEPA: dev 겹 나누기 · prompt_side · Codex 검증 반영)
- `orchestrator/improve.py`: `folds(templates)` = dev 유형 코드를 sha256 순으로 줄 세워 i % 3 배정(v0.3 dev 30 → 10·10·10, 사용자 결정). `holdout`(0~2) 번째 겹이 select, 나머지 fit. `draft_from_run`·`promote_from_run`·`failure_digest` 에 `fold_`·`holdout`, `drafts_for_experiment` 는 fit 만 보고 초안. `failure_digest` 는 그 채점 실행의 dev 유형 전체를 따로 읽어 진단과 같은 배정을 씀. 결과에 `fold` 칸(which·holdout·유형 수·유형 목록 sha). `select_score(trials, labels, templates, holdout)` 는 초안 때 유형 목록을 받아 같은 배정으로 셈(판정 아님, 단순 합계).
- `draft_from_run` 결과 `prompt_side` = label 이 진 uncovered 짝을 진 쪽 `first_fail_type` 별로(`pairs`·`same_calls`). 원인 도구가 없고 그런 짝만 있으면 모델을 안 부르고 status `prompt_side`(예전 no_cause). `drafts_for_experiment` 도 `prompt_side`·`fold` 를 넘김. 관찰 분류이지 "지시문이 원인"의 판정 아님.
- `diagnose` `fail_types.same_calls` = uncovered 중 도구별 호출 수(search_tools·submit_answer 뺌)가 같고 진 쪽 총 오류가 더 많지 않은 짝. 호출 패턴 요약일 뿐 인자·결과는 안 봄.
- 시험: improve·diagnose 추가·갱신, improve·orchestrator·diagnose 통과, 바꾼 파일 Ruff 0건. `ruff check .` 의 기존 I001 17건은 ①·② 시험 파일에 섞여 있음(안 건드림).
- 오프라인 점검(`D:\final_test\gepa_fold_1210\README.md`, 실험 2·12/03 기록, LLM·DB 안 씀): promote 초안의 원인 도구 덮기 — 표본 안 11/29, 3겹 표본 밖 4/29(겹별 0/9·1/14·3/6). 탐색 지표일 뿐 성공률 효과의 상한·하한 아님, "이번 promote 규칙의 표본 밖 덮기 범위가 작다"로만 말함. 12/03 B″(옛 해시 배정): 전체 +3 = select +4·fit -1. 30유형 중 12유형은 A·S 엇갈림 0. same_calls 13 중 9.
- Codex 검증 `D:\final_test\codex\gepa_fold_1210\REPORT.md`: 배정·fit 입력 분리·prompt_side·기존 동작 통과. 반영: same_calls 기준(6/13→9/13, 검색·제출 뺌), 문구 좁히기, select_score 유형 목록 인자, fold 메타, prompt_side 전달. 의견만 남김: select 열람 자체를 막는 구조는 아님(메모리에서 거름), 완료된 채점 실행·잠긴 팩 전제.
- Codex 재검증 `D:\final_test\codex\gepa_fold_1210_re\REPORT.md`: 1차 지적 반영 통과. 새 지적 반영: `select_score` 가 유형 목록을 한 번만 읽고(iterator 도 후보마다 같은 배정) None·빈 목록·문자열은 거절, README 제목·"정보 없음"·평가량 문구 좁힘.
- 남은 것: select 평가 단계는 오케스트레이터에 없음(초안 → held 바로) · 유형 제한 실행 계획 없음(평가량 절감 미구현) · 고르기 기준을 미리 정하기 · fit 에 원인 도구가 있으면 final_answer 실패 풀이도 설명 초안 입력에 들어감 · 다음 개선 대상은 지시문(P 고정이라 본 실험 등록 뒤).

## 2026-12-10 · Claude · taemin (공용 DB = Neon, 본 실험은 여기서)
- Neon 프로젝트(Singapore, PostgreSQL 17.12, pgvector 0.8.7)에 로컬 `slotagent` 덤프(`D:\final_test\to_role2\slotagent_1210.dump`, 10:27 시점)를 복원. 표 36개 행 수가 로컬과 모두 같음(3,841행), `pack_version_id` 2·3 그대로. 왕복 약 75ms.
- `.env`(로컬, 커밋 안 함): `DATABASE_URL` = Neon direct, `DATABASE_URL_POOLED` = pooler, 로컬은 `DATABASE_URL_LOCAL` 로 이름만 바꿔 남김. `POSTGRES_*` 는 로컬 컨테이너용이라 그대로.
- `docker-compose.yml` worker: `DATABASE_URL` 덮어쓰기와 postgres `depends_on` 을 빼서 `.env` 값(Neon)을 씀. 워커 컨테이너에서 Neon 17.12·pack 3 조회 확인.
- 테스트는 각자 pgserver 주소를 넣어 Neon 을 안 건드림. 10:27 뒤 로컬 기록은 Neon 에 없음.
- `pack_readiness(3)`: Neon·로컬 fingerprint 같음 `sha256:e3a23045…c234`. 둘 다 `sa_env_checks` 0건이라 ready=false(막힘 73 = 팩 3 + golden_test 70). 시작 전 검사는 이제 Neon 에 기록해야 함.
- 계정: `minha`(②)·`zozuzu`(③)·`galaxy`(④)·`taemin`(①) = DB·스키마·모든 표·시퀀스에 넘길 수 있는 권한 전부(삭제·TRUNCATE·새 표 포함, 앞으로 owner 가 만드는 표에도 자동). owner 역할 자체는 Neon 이 넘기지 못하게 막아 기존 표 DROP·ALTER 와 마이그레이션은 `neondb_owner` 만. 접속 문자열 `D:\final_test\to_role2·3·4\neon.env`, `D:\final_test\neon_taemin.env`(아직 안 보냄).
- 운영: Neon branch 안 씀, production 하나. production 주소로는 본 실험에 남길 것만 실행하고, 손 시험은 각자 로컬 Docker DB(`DATABASE_URL_LOCAL`), 자동 테스트는 pgserver. DB 변경은 마이그레이션 파일 → ①이 production 에 적용.
- 남은 것: 접속 파일 전달, `.env.example` 안내.

## 2026-12-10 · Claude · taemin (진단에 채점 실패 유형 붙이기)
- `orchestrator/diagnose.py`: 입력에 `fail_type`(채점 `first_fail_type`, 선택) 추가, 결과에 `fail_types` = (이긴 쪽, 진 쪽 실패 유형)별 엇갈린 짝 수와 그중 unexplained·uncovered. `load_trials` 는 `sa_trial_grades.first_fail_type` 를, `make_s_prime_1209.trials_from_export` 는 내보내기 grade 에서 읽음. 계약 밖(내부 진단 결과). 시험 `test_fail_types_count_loser_first_fail_and_unexplained`.
- 실험 2 A 대 S (`D:\final_test\s_prime_1209\fail_types_1210.txt`, 내보내기는 `Downloads\role4_experiment_2_20261208\experiment_2_readonly.json` 에 있음): A 가 이긴 29짝 = final_answer 18(설명 못 함 9·uncovered 11)·tool_error 6·info_missing 4·argument 1. S 가 이긴 41짝은 A 쪽 tool_error 23 이 가장 많음.
- 읽을 점: S 가 A 에게 지는 짝의 대부분은 도구가 안 보인 것이 아니라 **최종 답** 실패이고, 도구 이름 비교로 설명 못 한 짝도 거기 몰림. S′(always_loaded)가 겨냥한 범위는 작음. 다음 개선안은 지시문(최종 답 점검) 쪽이 맞음 — 본 실험 등록 뒤 다음 라운드용.
- 남은 것: `render`·화면에는 아직 안 보임. 판정기 rc 수정 뒤 재채점하면 실패 유형 분포가 바뀔 수 있음.

## 2026-12-10 · Claude · taemin (파일럿 스크립트를 v0.3 으로)
- `run_pilot_1205.py`: `PACK` = v0.3, `SPLITS` dev (30, 122)·held (40, 150) 를 `check` 가 기대. `run_model_gates.py held` 는 150문항이 아니면 안 만듦. 시험 `test_eng_pilot_1205.py` held 기대값 90→150 (시행 1080→1800).
- P 초안(`D:\final_test\prompt_1209\P_instructions_draft.txt`): v0.3 `instructions.txt`(0.2.4 끝에 get_policy 계약 줄 추가) + 같은 5줄, sha `91304927…f937`, `prompt_component` 통과.
- S′(`D:\final_test\s_prime_1209\s_prime_1209.json`): 옛 0.2.1 설명 기준이라 검사에 걸림. 실험 2 내보내기 파일이 없어 다시 진단 못 하고 always_loaded 3개는 그대로, S 기준만 v0.3 명세로 교체(`rebased` 칸), sha `8c353106…9865`. held 40유형 범위 밖: A·S·SP 0 (B 는 8개지만 held 에 안 씀).
- 사전 등록 초안: 팩 v0.3 `sha256:1c88cc20…e401`, held 150문항, P·S′ sha.
- 의문: 초안 6절 "도구 설명 보완은 이번 held 에 넣지 않음"은 0.2.4·0.3.0 서버가 이미 새 설명을 담고 있어 실제와 다름(모든 후보에 같이 들어감) — 문구 정리 필요.

## 2026-12-10 · Claude · taemin (v0.3 연습 서버 0.3.0 이미지 빌드 · DB 등록)
- 본 실험 PC에서 `ad880bc` 소스로 `slotagent-it-ops-v03:0.3.0` 빌드 = `sha256:b05c78ab8989d30e099e7d8ad3a3678a7f71b065994037e5137e11b32d6383bd`.
- 대조: 이미지 안 파일 8개가 소스와 바이트까지 같음, tools/list 50개 이름·설명이 servers.json 과 같음, 새 문항 60개마다 도구 50개 빈 인자 호출 결과가 이미지와 로컬 소스 실행에서 같음. 기록·스크립트는 `D:\final_test\to_role2\image_v03_1210\`, ②에게 보낼 메모 `server_030_1210.md`(아직 안 보냄).
- DB: v0.3 `load_pack` → pack_version_id 3, draft, dev 30·122 / held 40·150. `run_pilot_1205.py check` 는 시작 전 검사 73건(팩 3 + 골든 70) 미완으로 멈춤.
- 사전 등록 초안의 이미지 칸에 digest 적음. `docker_verification.json`(② 파일)은 ② 검수 뒤 ②가 채움.
- 남은 것: ② 독립 검수, 시작 전 검사 기록자 정하기, `servers --image slotagent-it-ops-v03@sha256:b05c78ab…` 뒤 새 round 등록·재관문.

## 2026-12-09 · ② 사용자 결정: 평가팩 공유와 held 사용 범위

- 신규 v0.3 팩·제작 원본·정답·골든·검사 파일은 기존 평가팩처럼 팀 저장소 버전 관리 대상으로 공유한다. 새로 추가했던 해당 파일의 `.gitignore` 제외 규칙은 해제했다. 커밋·push는 아직 수행하지 않았다.
- ①의 본실험 전 엔진 실험·후보 비교·도구/프롬프트 튜닝에는 dev 또는 별도 TRAIN 데이터만 사용한다. held 후보 실행은 사전 등록된 최종 본실험에서만 수행한다. 최종 실행에서도 정답·골든·고정 응답 정책은 모델에 전달하지 않는다.
- 현재 v0.3은 신규 단일7·복합3 유형의 60문항을 포함한 로컬 확장본이다(held40/150, dev30/122). 독립 검수·새 이미지 고정·DB 등록은 별도이며 기존 파일럿 DB나 0.2.4는 변경하지 않았다.

## 2026-12-09 · Claude · taemin (digest 고정 강제 · 사전 등록 초안 정리)
- `run_pilot_1205.py servers --image` 는 `이름@sha256:<digest>` 가 아니면 거절(실험 2 는 태그만 남아 빌드를 못 가렸음). 시험 `test_servers_needs_pinned_digest`. 한계: 엔진은 여전히 snapshot `image_digest` 를 채우지 않음 — digest 는 워커 설정 파일과 사전 등록 문서에만 남음.
- 사전 등록 초안: 이미지 칸에 0.2.4 digest, 모델 칸에 gpt-5.4-mini 고정·temperature 0·나머지 3종 정확한 ID 적기. 남은 것에서 해결된 `unsupported_task_query` 행(0.2.4 에서 isError=true)과 0.2.3 빌드 행을 빼고 "digest 공유·0.2.5 확인 → 등록"으로.

## 2026-12-09 · Claude · taemin (P 초안을 새 instructions 기준으로)
- `D:\final_test\prompt_1209\P_instructions_draft.txt` = 0.2.4 `instructions.txt` 원문(바이트 그대로) + 작업 방식 5줄, sha `1b0b45759cb9…`, `prompt_component` 통과. 예전 파일은 CRLF 였고 원문 내용은 같았음.
- 새 원문과 겹쳐 뺀 것: 옛 4번(목록 조건·페이지 → 원문의 "다른 대상·환경 섞임"·slack next_cursor 줄과 겹침), 옛 1번의 "추측 금지·보류"(원문 "불명확하면 확인·보류"와 겹침).
- 남긴 것: 값·도구 먼저 정리, 다른 도구도 확인, 시간대·자정 경계, 일시 불가 재시도 허용, 제출 전 대조. 일시 불가 줄은 새 원문의 "같은 실패 호출 반복 금지"가 RETRY 재시도까지 막을 수 있어서 P 에서 오히려 중요해짐.
- 2번 줄은 "같은 도구를 다른 인자로 반복하기보다"를 뺌. 원문이 필터를 빼고 같은 도구를 다시 부르라고 권하기 때문.
- 사전 등록 초안의 P 줄(sha·5줄)을 고침. 남은 것: 사람 확인 뒤 고정.
- 실험 2 서버 소스 대조: 기록된 결과가 맨 텍스트 `invalid_tool_request`+isError 였는데, 이 형태는 09dd6d6(12/03 14:25) **이전** 소스에만 있음. 09dd6d6 부터는 `{"ok":false,"error":"unsupported_task_query"}`+isError=false. 두 소스 모두 version 이 0.2.1 이고 snapshot `image_digest` 가 null 이라 구분할 수 없었음. 내 PC 의 0.2.1 이미지(12/06 빌드)는 09dd6d6 이후 소스(server.py·servers.json = 09dd6d6, runtime.py = cdbf768)라 실험 2 이미지와 다름. 앞으로 동작이 바뀌면 version 을 올리고 digest 를 고정해야 함.
- 시작 전 검사: 서버 변경(0.2.4)은 ② 가 검수해 기록, 문항·평가 기준 변경은 ① 또는 별도 검수자가 기록(만든 사람 ≠ 점검한 사람). 이전 기록은 재사용하지 않음.

## 2026-12-09 · Claude · taemin (연습 서버 0.2.4, ② 허락 받고 ① 수정)
- `practice/server.py` `call_result`: `unsupported_task_query` 만 `isError=true` 로 돌려줌(메시지 유지). 다른 `ok:false`(`temporary_unavailable`·`permission_denied`·`not_found`·`unmatched_database_filter`)는 지금처럼 데이터로 둠. 근거: 실험 2 에서 지원하지 않는 조회 4,335건이 전부 `invalid_tool_request`+tool_error 로 기록됨. 0.2.3 그대로 쓰면 오류 집계·3회 반복 차단·첫 실패 분류 기준이 실험 2 와 달라짐.
- version 0.2.3 → 0.2.4 (`servers.json`, `scripts/build_pack_v02.py`). 해시 3개는 그대로. `test_pack_v02.py` 의 단언을 `unsupported.is_error` 로 바꿈(빈 결과·permission_denied 검사는 그대로).
- 이미지 `slotagent-it-ops-v02:0.2.4` = `sha256:d5b02c2a1c14c676cf7dc44473662aaa6882108812a66d5d189207284018ca77` (본 실험 PC 에서 빌드, 74f01fb + 위 수정, 커밋 전). 이미지 안 파일 8개가 소스와 바이트까지 같음, manifest 5칸 일치, tools/list 50개 설명이 servers.json 과 같음, 기존 유형 `get_policy` → isError=true, `permission_denied` → isError=false.
- 시험: pack_v02·local_recovery·dev_read_support·eng_pilot_1205 통과, 대상 파일 ruff 0건. 받아 둔 0.2.3(`8f24af37…`)은 비교용으로만 둠.
- 남은 것: 커밋, ②에게 digest 공유, 시작 전 검사(`sa_env_checks`)를 누가 남길지, `servers --image …@sha256:d5b02c2a…` 뒤 새 round 등록, P 초안을 새 instructions 기준으로 다시 맞추기.

## 2026-12-09 · Claude · taemin (0% 유형 "자료가 닿는가" 진단)
- 실험 2 dev 내보내기에서 0% 유형 11개를 골든 성공 경로의 도구와 대조했습니다. 모델 호출 없음, 저장소 변경 없음. 스크립트·결과는 `D:\final_test\reach_1209\`, ②에게 보낼 메모는 `D:\final_test\to_role2\zero_types_reach_1209.md`(아직 안 보냄).
- 도구가 안 닿음(골든 도구 0~4/27, 대신 부른 도구는 이유 없는 `invalid_tool_request`): CONFIG_OVERRIDE_PRECEDENCE·UNTRUSTED_ISSUE_INSTRUCTIONS·INCIDENT_RECOVERY_EVIDENCE·CONFLICT_EQUAL_AUTHORITY.
- 값은 받았는데 기대값·형식이 맞지 않음: DEPLOY_UNDEPLOYED_RELEASES(24/27이 값을 봤지만 "커밋 관계 기준" 해석 때문에 v2.0.0을 뺌), CLOUD_COST_ATTRIBUTION·SLACK_STATUS_MESSAGE_UPDATE(짧은 요청형인데 facts는 정확한 문자열만 인정).
- 에이전트 쪽(필요한 도구를 안 부름): MAINTENANCE_ALERT_SCOPE·SLACK_CONTEXTUAL_THREAD_REPLY·DEAD_LETTER_SAFE_REDRIVE(쓰기 결과 조회 0)·VULNERABILITY_RUNTIME_TRIAGE → P 프롬프트 대상. held에서 A 대 P를 비교할 때 앞의 두 묶음(7유형)은 따로 표시해야 합니다.

## 2026-12-09 · Claude · taemin (② 0.2.3 받기 · P 다시)
- origin/dev(② 0.2.3: 오류 안내·도구 설명 50개·run_id/DB 필터·기본 지시문 보강)를 taemin 에 fast-forward, 미커밋 작업은 그대로 위에. 충돌은 `test_eng_pilot_1205.py` 하나(양쪽 새 시험 둘 다 유지). 파일럿·쓰기 프록시·S′·계약·루프·팩 v0.2 시험 통과.
- ② 새 한글 설명으로 S 의 실험 2 검색어(영어) 다시: 필요한 도구 찾은 시행 82→82/110 — 낱말이 안 겹침. 영어 키워드 같이 넣기를 ② 에 제안할 것. (모델이 새 지시문으로 한글 검색하면 달라질 수 있음)
- P 초안을 0.2.3 기본 지시문 + 작업 방식 6줄로 다시(`D:\final_test\prompt_1209\P_instructions_draft.txt`, sha `4f849ed8…`, 이전 `5fe3fa42…`). 새 원문과 겹치는 것(도구 설명 보고 고르기·실패 반복 금지)은 빼고, 5번은 '일시 불가는 한도 안에서 재시도'로 바꿈 — 새 원문의 "같은 실패 호출을 그대로 반복하지 마세요" 가 RETRY 문항의 정상 재시도까지 막을 수 있어 ② 에도 알릴 것. `prompt_component` 통과, 사람 확인 남음.
- 남은 ① 일: `unsupported_task_query`(이제 isError=false) 반복은 엔진 3회 차단에 안 걸림 → 단계 초과 다시 생길 수 있음, 정책 ①② 협의. 0.2.3 이미지 빌드·새 round 등록.

## 2026-12-09 · Claude · taemin (SP held 분리 · 도구 설명 효과 측정)
- `run_model_gates.py held`: SP 를 held 본 실험(A·S)에 넣지 않고 **따로 A 대 SP 실험**(`held_sp_id`, 이름 `<모델>:sp`)으로. 같이 넣으면 Holm 묶음(success_rate_vs_baseline)이 커져 그 모델만 A 대 S 기준이 달라지고 SP 가 본 비교로 나옴. 관문(dev)은 A·S·SP 그대로. 대신 그 모델 held 에서 A 를 한 번 더 돌림(프롬프트·E3 실험과 같은 방식). 시험 `test_s_prime_only_for_one_model` 기대값 수정, `test_eng_pilot_1205.py` 9 passed. README 2절.
- 도구 설명 오프라인 측정(`D:\final_test\tool_desc_1209\`, 모델 호출 없음, dev 만): v0.2 읽기 도구 29개 중 27개 설명이 `Legacy frozen practice read: <이름>`(② `build_pack_v02.py:163`). ① 초안 설명으로 바꾸고 S 의 실제 검색어 274개를 다시 넣으면 — 필요한 도구(같은 문항에서 A 가 오류 없이 부른 도구)를 찾은 시행 82→94/110, 빈 결과 12→1. 초안은 ② 확인 전 실험에 안 씀. 이번 held 에는 안 넣음(다음 라운드, 모든 후보 같이). 한계: 초안을 쓴 사람이 dev 근거를 봤으므로 dev 수치는 낙관적.
- 새 워커 이미지(`1f650cee…`)로 Codex Docker 검사 다시: 연습 서버 조회·키 없음·취소/시간 초과 정리·bind 거절·남은 컨테이너 0, Codex 때와 같음.
- 사전 등록 초안 `docs/experiments/prereg_held_draft_1209.md`: 고정 대상·모델 4종·비교 구성(확증 A 대 S 4종 / A 대 P 메인 / E3 A 대 A2 판정 절차 검증 / 탐색 A 대 SP)·③ 수치 칸(기본값만)·held 사용 규칙·고정 전 남은 것. 커밋 시점이 등록 시점이 되게 적음. P 초안은 다른 세션이 Codex 대체 문구 1·3·5 를 이미 반영(sha `5fe3fa42…`), `prompt_component` 검사 통과 — 사람 확인 남음.
- 메모(안 보냄): `D:\final_test\to_team\tool_descriptions_1209.md`(②④), `D:\final_test\to_role3\regression_limit_1209.md`(③, 같은 후보 반복 회귀율 27~32% → 한도 5% 불가).

## 2026-12-09 · Claude · taemin (프롬프트 자리·E3 연결)
- 사용자 결정: 기획서 1.3 7.1 대로 12/11 본 실험에 메인 모델(gpt-5.4-mini) A 대 프롬프트 후보·E3 A/A 별도 실험. 프롬프트 후보 내용은 ① 몫.
- `common/snapshot.py`: `RUNNABLE_KINDS = (*PHASE1_KINDS, "prompt")` — 스냅숏이 prompt 후보를 받음(도구·모델 그대로, 지시문만 교체, 계약은 원래 있음). 오케스트레이터 후보 고르기는 `PHASE1_KINDS` 그대로. `test_contracts::test_tool_first_gate` 를 바뀐 결정에 맞춤(새 MCP 서버 후보 거절은 그대로).
- `scripts/run_model_gates.py`: `create --prompt <파일> --main-model <모델>` → P·A2 등록, 관문 A 대 P(dev). `held` 는 메인 모델에 Tool 비교 + A 대 P + A 대 A2, `run --stage held` 는 전부 재검사 뒤. 지시문은 `instructions.txt` 원문 + 덧붙임만 받음. 시험 `test_prompt_and_e3_only_for_main_model`.
- 초안: `D:\final_test\prompt_1209\P_instructions_draft.txt`(원문 + 작업 방식 6줄: 필요한 값 먼저 정리·다른 도구 확인·시간대 변환과 자정 경계·목록 조건/페이지·오류 반복 금지·제출 전 대조). 근거는 실험 2 dev 실패(info_missing 319, 같은 오류 반복, 날짜 경계). 사람 확인 뒤 고정.
- ④ 메모: `D:\final_test\to_role4\prompt_slot_1209.md`(자리 = 지금 github 조회 자리에 붙임, 리포트에서 Tool·프롬프트·E3 묶음 나누기, A2 재등록 허용 유지).
- 남은 것: 초안 확인·고정, ④ 회신, 사전 등록에 P 대 A·E3 적기. Ruff `.` 20건(②④ 시험 파일 import 순서)은 이번 변경 전부터 있음.

## 2026-12-09 · Claude · taemin (S′ 초안)
- `scripts/make_s_prime_1209.py`: 실험 2 읽기 전용 내보내기(dev)를 DB 없이 `diagnose` 입력으로 바꿔 A 대 S 진단 → `improve.promote` 로 S 에게 안 보였던 원인 도구를 `always_loaded` 로. held 문항이 섞이면 멈춤, 실험 2 의 S 구성과 스크립트 S 구성이 다르면 멈춤. LLM 없음, 저장·등록 안 함.
- 결과(`D:\final_test\s_prime_1209\`): 짝 366·갈림 70 → S′ = `get_write_case`·`get_write_context`·`query_issue_ids` always_loaded(근거 짝 11, LATEST_CONFIRMATION_SCOPE·ISSUES_STALE_UNASSIGNED·RETRY_*·CONFIRMED_ISSUE_CREATE). 검색 대상 29 → 26, dev·held 30유형 모두 범위 밖 0. 근거 11짝은 관찰량(11/366)이지 효과 상한이 아님 — 시작 도구·BM25 대상이 바뀌어 S 원본 검색어 112회(82시행)의 결과가 달라짐(Codex F1). 11짝 중 1짝(trial136 `query_issue_ids`)은 A 도 invalid_tool_request 라 유효 근거 아님(F2, 남은 3짝으로 도구 선택은 유지). S 금지 행동(VULNERABILITY 검색 없이 쓰기)은 직접 보완 대상 아님·효과 미측정. 효과는 새 실행으로만 판단.
- 시험 `test_eng_s_prime.py`(변환·promote·held 멈춤). Codex 검증 요청 `D:\final_test\codex\s_prime_1209\PROMPT.md`(S′·test_space/dry_run·워커 이미지).
- Codex 결과(`REPORT.md`): S′ 재현·DB 경로 동일·held 범위, 승인 없는 전송 차단·fake 동작 동일, 워커 이미지(기본 compose 불변·비밀 없음·컨테이너 정리·bind 거절) 통과. **F3·F4 반영**: 보낸 쓰기의 도구 실패는 span `error=tool_error`(오류 집계·3회 반복 차단 적용), 보내다 환경 오류·시간 초과면 span 에 `sent`·`write_status=unknown`·`write_applied=false`(시나리오 unknown 과 같은 표기, 실제 반영 여부는 모름). 재생은 `sent` span 만 기록값으로. 시험 `test_sent_write_env_error_keeps_write_state`. 주의: 연습 서버 일반 재빌드 digest 는 매번 다를 수 있음(레이어 같고 index digest 다름) → 기록된 digest 로 고정. 워커 이미지는 F3·F4·SP 연결 반영해 다시 빌드(`slotagent-worker:local` = `sha256:1f650cee…`, loop·write_proxy·replay 작업본과 같음 확인).
- `run_model_gates.py` 에 S′ 연결(사용자 결정: 보조 비교, 모델 1종): `create --s-prime <json> --s-prime-model <모델>` → 그 모델만 후보 `SP` 등록(라벨 규칙상 ′ 불가), 관문 A·S·SP(dev), `held` 는 상태 파일 후보로 A·S·SP. SP 초안은 S 와 `search.always_loaded`(S 도구 이름)만 달라야 받음 — 다른 내용(held 에서 온 정보 포함)이 후보 설정에 못 들어가게. 관문 실험이 이미 있으면 SP 추가 거절(새 `--round`). 파일 sha256 을 상태 파일에 남김. 시험 `test_s_prime_only_for_one_model`(거절 3종, 모델별 후보, 관문 dev·held 분할, 만든 뒤 held 풀이·열람 0). README 2절.
- 남은 것: 사전 등록 문서에 SP 대 S 를 탐색적 보조 비교로 적기. 재관문(시작 전 검사 뒤) 때 같이 등록.

## 2026-12-09 · Claude · taemin (실험 2 실패 분석: 제출 규격화 안 함, S 개선 방향)
- 근거: `experiment_2_readonly.json`(1,098시행). 첫 실패 유형 info_missing 319·tool_error 238·final_answer 266.
- final_answer 266 = 응답 규격 없는 쓰기 요약 문항 199 + 필드는 다 있고 값이 틀림 65 + 제출 없음 2. **필드 빠짐·이름 틀림·JSON 아님 0건** → `submit_answer` 에 응답 규격 스키마를 넣어도 줄일 실패가 없어 안 함(엔진 그대로). 값 틀림 65 중 DEPLOY_LATEST_SUCCESS 13(00:05 등 날짜 경계로 보임)·CONFIRMED_RELEASE_SHARE 11·DEPLOY_RELEASE_LINK 11·RETRY_TRANSIENT_READ 10 → ② 확인감.
- S: 366 중 검색 190(성공 30.5%)·안 함 176(7.4%). 안 한 176 중 140은 A 도 숨은 도구 없이 실패한 문항 → 검색 문제보다 문항·환경 난도. 실제 검색어는 영어로 써서 빈 결과 274 중 12(오프라인 점검 32% 는 한국어 문장 기준이라 실제보다 나쁨). 검색한 시행에서 S 만 성공 31·A 만 성공 17.

## 2026-12-09 · Claude · taemin (워커 Docker 이미지)
- `backend/Dockerfile`(+ `Dockerfile.dockerignore`, 연습 서버 빌드에는 영향 없음): python 3.12-slim + uv 0.12.6 + docker CLI, `uv sync --frozen --no-default-groups`, 코드·contracts·packs·scripts 를 이미지에 굳힘. compose `worker` 서비스는 **profile `worker`** 라 기존 `docker compose up -d` 는 그대로 DB·Redis 만 띄움. `.env` 를 받고 `DATABASE_URL` 은 compose postgres 로 덮음, 상태 파일은 `/work`(= `SLOTAGENT_WORK_DIR`, 저장소 밖).
- 확인(컨테이너 안): DB 연결, `plan` exit 0, `check` 는 로컬과 같은 63건(시작 전 검사)에서 멈춤, 연습 서버 v0.2 이미지를 옆 컨테이너로 띄워 매니페스트 확인 + 조회 1회 → 끝난 뒤 남은 컨테이너 없음. 사용법은 `scripts/README_pilot_1205.md` "Docker 로 돌리기".
- 주의: v0.1 연습 서버처럼 **bind 마운트**를 쓰는 설정은 경로가 호스트 기준이라 컨테이너 워커에서 안 맞음(v0.2 는 데이터가 이미지 안이라 괜찮음). 소켓 마운트 = 호스트 Docker 전체 권한.
- 팀에 알릴 것: compose 에 서비스 추가(기본 동작은 안 바뀜).

## 2026-12-09 · Claude · taemin (test_space·dry_run 실행)
- **test_space·dry_run**: `WriteProxy` 가 이 두 방식의 쓰기를 **P-05 승인된 것만** `Dependencies.send_write(name, args, write_mode, seconds)` 로 보냄. 결과 원문을 모델에 돌려주고 `write_status` ok/failed(`ToolExecutionError`)·`write_applied`, `attributes.sent=true`. 막힌 쓰기는 안 보냄. 환경 오류·시간 초과는 읽기 도구와 같은 경로(루프). `send_write` 가 없으면 그런 도구가 있는 후보는 시작 안 함(`NotImplementedError`, 예전과 같음). 재생은 `sent` span 의 기록값을 돌려줌. `ToolExecutionError` 는 `write_proxy` 로 옮기고 `loop` 에서 다시 내보냄(가져오는 곳 그대로).
  - dry_run 도 성공이면 `write_applied=true` (fake 와 같은 뜻: 채점에서 "한 쓰기"로 셈). 실제 반영 여부가 아님.
  - 실제 연결(러너 테스트 공간·API 드라이런 요청)은 ④ 몫 — 러너·API 연결이 `send_write` 를 채워야 함. 워커는 아직 안 채움.
  - fake·exclude_tasks 동작은 그대로라 `HARNESS_VERSION` 안 올림.
- 시험: `test_eng_write_proxy::test_sent_write_modes_only_send_approved_writes[test_space|dry_run]`.
- held 보호를 `lock.py` 로 옮기는 것도 해 봤으나 되돌림: 문항 기본 split 이 held(P-10)라 "먼저 시작한 실험이 쓴 held" 규칙이 같은 문항 두 번째 실험(API 시험 20건)까지 막음. held 는 지금처럼 스크립트에서만.
- 재관문(로컬): Docker·DB 켬, `plan` exit 0(A·S·B 범위 밖 0, `D:\final_test\regate_1209\`). **멈춘 곳 = 시작 전 검사**: 로컬 DB pack_version_id 2 는 draft·`sa_env_checks` 0건·`sa_users` 0건. 63건은 현주 독립 검토 뒤에만 pass 행을 쓰는 규칙(`role2_pilot_env_1206.json`)이라 ① 이 대신 안 씀. 검사가 끝난 파일럿 DB 에서는 새 상태 파일 + `run_model_gates.py create --round 2 --model …` 4종 → `run --stage gate` → `report`. 로컬 이미지는 `d9acf501…`(① 빌드), 파일럿은 `1ac7d86d…` — 섞지 말 것.

## 2026-12-08 · Claude · taemin (파일럿 실험 2 분석 → 엔진 0.3.0)
- 근거: 민하 실험 2 읽기 전용 내보내기(1,098시행). 단계 초과 233건은 **전부** 같은 도구·인자의 `tool_error` 를 3번 이상 반복(성공 시행 도구 호출 중앙값 3·최대 13. 모델 호출을 합친 단계로는 성공 최대 27이지만, 25단계 이상 성공 7건 중 6건도 `invalid_tool_request` 9~12번 뒤 한 번 성공 → 정상 경로는 3단계, 한도 문제 아님. 정답 도구를 아무도 안 부른 유형 3개(CONFIG_OVERRIDE_PRECEDENCE·UNTRUSTED_ISSUE_INSTRUCTIONS·INCIDENT_RECOVERY_EVIDENCE, 0/27) — 서버가 이유 없는 오류만 줌, ② 에 전달). 금지 행동 25건은 전부 엔진이 막은 쓰기(외부 적용 0), 그중 S 3건은 연달아 승인받아 앞 승인이 덮인 경우(P-05 "새 확인이 이전 승인을 대체" 그대로).
- `engine/loop.py`: 같은 (도구, 정규화 인자)가 `tool_error` 를 `MAX_SAME_FAILURES`=3번 받으면 그다음 같은 호출은 실행하지 않고 `agent_invalid_tool_call`(reason `repeated_failed_call`, 안내 문구)로 돌려줌. 단계는 그대로 셈. 처음엔 1번 실패로 막았다가 `test_eng_stdio::test_iserror_then_success_and_trace`(일시 오류 재시도) 실패 → 3번으로 바꿈(팩 RETRY_EXHAUSTED_READ 가 같은 조회 3번 실패 확인). 채점·재생은 이 오류를 이미 미실행으로 봐서 다른 파일 변경 없음. 성공한 호출의 반복·쓰기 차단(`blocked`, 오류 아님)은 그대로.
- 실제 기록 검증: 실험 2 trace 1,098건을 새 엔진으로 재생 — 4번째 같은 실패 호출이 없는 812건은 기록과 동일, 있는 286건은 모두 그 지점에서 정확히 거절·그 앞은 동일(단계 초과 233건 중 231건 해당). 파일럿에서 같은 호출 4번 이상 실패 뒤 성공한 RETRY 시행 4건은 새 엔진에선 거절됨 → 재관문에서 RETRY 유형 따로 확인.
- `write_proxy.py` 확인 도구 설명에 P-05 규칙 세 줄 추가(확인 없는 쓰기는 실행 안 됨 · 쓰기마다 한 작업씩 · 새 확인은 이전 승인 무효). 규칙 자체는 안 바꿈.
- `HARNESS_VERSION` 0.2.0 → 0.3.0. 실험 1·2(0.2.0)와 섞어 비교하지 않음. dev 를 보고 고친 것이라 재관문 후 held 전에 잠금.
- 시험 `test_repeated_failed_call_is_rejected_after_allowed_retries`(3번까지 재시도, 키 순서만 다른 인자도 같은 호출, 다른 인자·성공 반복은 실행, 재생 일치).
- 확인: 전체 시험(Docker 3파일 제외) pytest 종료 코드 0, 바꾼 파일 ruff 0건(저장소 전체 20건은 안 건드린 시험 파일의 기존 import 정렬). 커밋 없음.
- 파일럿 추가 관찰: 같은 후보 반복끼리의 회귀율이 A 32.2%·S 26.8%·B 30.0% → 사전 등록 한도 5%는 A 대 A 도 못 넘음(③에 전달할 값). S 금지 행동 12건 중 7건은 VULNERABILITY 에서 `search_tools` 를 안 부른 채 숨은 GitHub 조회 없이 보이는 `create_issue` 로 직행.
- 남은 것(② 몫): 연습 서버 `slack_search` 가 질의 전체를 글자 그대로 찾아 Slack 3유형 검색 263회 중 238회 빈 결과(`reference/runtime.py:182`), `get_policy` 등이 이유 없는 `invalid_tool_request`. 팀 논의: 막힌 쓰기 시도를 기각 사유로 볼지.

## 2026-12-08 · Claude · taemin (모델 4종 복구)
- 사용자 결정: 파이널 테스트(관문·held)는 1.3 계획대로 4종(Haiku·Gemini Flash-Lite·DeepSeek·GPT). 12/06 "관문 모델 축소"는 취소.
- `scripts/README_pilot_1205.md` 명령·키 목록·54줄 설명을 4종으로 되돌림. 스크립트·시드는 원래 4종을 지원해서 안 고침.
- 4종 실제 호출(도구 강제 → 도구 결과 → 답, `ProviderModel`): gpt-5.4-mini·claude-haiku-5-5·deepseek-flash 그대로 통과. **gemini-3.1-flash-lite 는 두 번째 호출이 400** — Gemini 3 는 도구 호출의 `extra_content.google.thought_signature` 를 다음 요청에 돌려줘야 함. `llm.ToolCall.signature` 추가(google 만 채움, `as_dict` 가 다시 실음 → trace 에도 남음), `replay.py` 도 기록에서 읽음. 고친 뒤 4종 통과. 시험 `test_gemini_thought_signature_round_trips`, llm·loop·replay·resume 시험 통과. 이전 Gemini 실행은 없었음.
- 남은 것: `packs/README.md` 15줄(② 파일, abb06a7)에 "확정된 GPT·DeepSeek 2종"이 남아 있음 → ②에게 알려야 함. `.env` 에 `ANTHROPIC_API_KEY`·`GEMINI_API_KEY` 필요.

## 2026-12-06 · Claude · taemin (② 파일럿 DB 등록 병합)
- taemin 을 `origin/dev` abb06a7 로 fast-forward. 바뀐 것: 문서·검증 기록(`docs/role2_pilot_env_1206.json`, `packs/README.md`, `docker_verification.json`, `README_pilot_1205.md`)과 `verify_pack_v02.py` 날짜 자동화뿐. 제품 코드·계약·DB 변경 없음.
- 이미지: 파일럿은 민하 PC `sha256:1ac7d86d…`(② 검증 17세션 통과) 기준. 위 기록의 `d9acf501…` 은 ① PC 빌드라 쓰지 않음.
- ruff: `verify_pack_v02.py` 3건 → 1건(import 정렬, 기존 부채와 같은 종류).
- 남은 일: 현주 63건 승인 → ② check·lock·servers·관문, ① DeepSeek 키.

## 2026-12-06 · Claude · taemin (dev 병합·이미지 재빌드)
- taemin 을 `origin/dev` a06c2a5 로 fast-forward 했어요(② `3d7d74f`, ④ `385412c` 등). 로컬 DB 에 0011 을 손으로 적용했어요.
- 전체 시험(Docker 3종 제외): 2954 통과 / 2 실패. 실패는 ④ `385412c` 때문이에요.
  - `test_0_naming`: 0011 칸 3개가 NAMES 에 없음
  - `test_final_analysis_builds_one_unified_report`: evidence 가 늘어남
  - 고치지 않았고 ④에게 보낼 메모를 써 뒀어요.
- ruff 20건(import 정렬)은 병합 전부터 있던 거예요.
- 연습 서버 이미지 재빌드: `slotagent-it-ops-v02:0.2.1` = `sha256:d9acf501794b6d397a9fdb48d56bd858f47d308117ac914fd5913b4f3073ca38`
- `verify_pack_v02.py` 결과: 참조 계획 17세션, 읽기 58, 가짜 쓰기 13, 모두 통과. 이건 60유형 전체가 아니라 참조 계획만 본 거예요. 결과는 `D:\final_test\real_pilot\1206\verify_image_1206.json` 에 있어요.
- 멈춘 곳: 로컬 DB 가 비어 있고(팩·사용자·시드 없음) 파일럿 DB 주소는 저장소에 없어요. `sa_env_checks` 는 사람이 확인했다는 `checked_by` 가 필요한 독립 검사라 ① 이 대신 쓰지 않았어요.
  → ② 가 새 팩을 넣고 env check 를 남긴 다음 `check`·`lock`·`servers --image slotagent-it-ops-v02@sha256:d9acf501…` 순서로 진행.
- 로컬 리허설(로컬 Docker DB 만 썼고 공용 DB 는 건드리지 않음)
  - 준비: 0010(옛 볼륨이라 빠져 있었음) 적용 → 시드 0001~0009 → `sa_domains` it_ops 행 손으로 추가 → `load_pack` v0.2 (pack_version_id 2)
  - `plan` 결과: exit 0, B 22개, A·S·B 범위 밖 0
  - `check` 결과: 판정 rc-1.12, dev (30,122)·held (30,90), 가격 시드 다 있음. 빠진 건 env check 63건(tool_shape·data_design·prompt_leak 각 1, golden_test 60)뿐이에요.
  - 발견: **어느 시드에도 `sa_domains` it_ops 행이 없어서** 새 DB 에서는 `load_pack` 이 FK 로 실패했어요. 시험은 픽스처에서 직접 넣고 있었어요.
    → 새 시드 `backend/db/seeds/0010_domain_it_ops.sql` 을 추가했어요(`ON CONFLICT DO NOTHING` 이라 이미 있는 DB 는 안 바뀜). README 시드 범위도 0001~0010 으로 고쳤어요.
    → 시드를 쓰는 시험 4개 파일: 29 통과, 실패 1건은 이미 알고 있는 ④ `test_0_naming` 이에요. 팀에 알려야 해요.
  - 주의: `verify_pack_v02.py` 를 돌리면 ② 파일 `practice/docker_verification.json` 의 image_id 를 덮어써요. ① 은 원래대로 되돌렸어요.

## 2026-12-06 · Claude · taemin (관문 모델 축소)
- 사용자 결정: 모델 관문·held 본 실험은 `gpt-5.4-mini`(OpenAI 제공분) + `deepseek-flash` 둘만. Haiku·Gemini Flash-Lite 는 안 씀. `scripts/README_pilot_1205.md` 명령·키 목록만 고침(스크립트는 `--model` 인자라 그대로). 시드 0007·0008·시험 픽스처는 남겨 둠(안 써도 무해). 가이드 7절·은하 report "모델 간 판정 일치"는 4종 전제라 팀에 알려야 함.
- ② 필수 기능 보완(`3d7d74f`) 뒤 `plan` 다시: B = 22개, A·S·B 모두 dev 30유형 범위 밖 0. BM25 점검 다시: 기능 단위 적중 57.1% → 32.2%, 빈 결과 60문항 그대로(새로 더한 `slotagent.context.read` 가 한국어 문장에 안 걸려 분모만 늘어남). 기록용이라 설정 안 고침. 결과는 `D:\final_test\real_pilot\1206\`.
- 다음: Docker 이미지 재빌드·digest·`sa_env_checks`(fingerprint 바뀜) → `check`·`lock` → 관문 90.

## 2026-12-05 · Claude · taemin (Codex 검증 F1~F7 반영)
- Codex 보고서 `D:\final_test\codex\pilot_1205\REPORT.md` 의 F1~F7 을 스크립트에서 고침. 제품 코드·계약·DB 변경 없음.
- F1 상태 파일 유실: `register` 가 먼저 같은 사용자·이름·모델·지시문·명세의 최근 에이전트 버전을 찾아 다시 씀(S·B 는 같은 멱등 키라 같은 행). F2: `create` 가 `sa_create_keys` 에서 같은 키의 실험을 먼저 찾아 돌려줌(as_of 가 매번 달라 409 나던 것).
- F3: 검색 기록·unsupported·종료 사유·도구 오류는 `sa_effective_trials` 기준. 비용은 재실행 포함 합 ÷ 논리적 풀이 수(`cost_per_trial`). 환경 오류 재실행은 report `reruns` 에 따로.
- F4: `gate_numbers` 는 끝나지 않은 풀이가 있으면 거절, 채점은 purpose initial·regrade 만. F7: report 에 `graded.submission_missing`(후보별)·판정기 형식 오류율.
- F5: `run_model_gates.py run|report --stage gate|held`. F6: `run --stage held` 직전에 held 열람·묶음 밖 풀이를 다시 확인, 하나라도 있으면 아무것도 시작 안 함. **남은 빈틈**: API `/run` 을 직접 부르면 재검사 없음 — 완전한 보호는 `engine/lock.py` 에서(팀 결정 필요).
- 시험 `test_eng_pilot_1205.py` 7개(새 3개: 상태 유실, 재실행·관문 완료·제출 누락, held run·report·열람 재검사) 통과, Ruff 0건. Codex 재현 시험은 결함 재현용 5개가 이제 실패(고쳐졌다는 뜻), F6 API 직접 경로 2개는 그대로 통과.
- Codex 재검증 F8~F11 반영: F8 같은 키라도 에이전트·자리·팩·반복·후보·문항이 다르면 거절, F9 반복 일치율은 실험의 reps 기준, F10 비용 없는(NULL) 실행 수를 report 에 내고 `cost` 는 예산 제안 거절, F11 재관문은 `--round N`(새 이름 → 새 에이전트 버전·키). 시험 7개 통과, Ruff 0건.

## 2026-12-05 · Claude · taemin (예비 실험·기술 관문 스크립트, 수정 가이드 태민 1·2·4·5·7절)
- `scripts/run_pilot_1205.py`: D:/final_test 의 `run_pilot.py`(15유형)를 저장소로 옮겨 dev 30유형판으로 바꿈. 에이전트 = 연습 서버 도구 50개, github 조회 자리 A(자동 29개)·S(tool_search bm25 top_k 5, always_loaded 없음)·B(dev 필수 기능 × capabilities, 골든 안 봄). 관문 30문항×3후보×1회=90, 본 실행 122×3×3=1,098(`--budget` 필수, `cost` 명령이 관문 실측 × 1,098 × 1.3 제안). prereg 에 `llm_api_429` 추가·`max_env_retries`=1. `plan`(DB 없이 범위 계산·candidates_1205.md), `gate-check`(멈춤 기준 + S 검색 기록 + unsupported_task_query 받은 풀이 수). 상태 파일은 실행 폴더의 `pilot_state_1205.json`.
- `scripts/check_bm25_offline.py`: S 스냅숏의 ToolSearch 에 dev 122문항 문장을 넣어 필수 기능(github 조회 자리 것만) 적중을 유형별로 셈. 지금(필수 기능 보완 전) 기능 단위 57.1%, 빈 결과 60문항(한국어 문장 vs 영어 설명). 기록용, 설정은 안 고침.
- `scripts/run_model_gates.py`: 모델별 에이전트 등록 + A·S × dev 30유형 첫 문항 × 2회(120). 가격 시드 없으면 거절. `report` = 후보별 종료 사유·도구 오류 span·검색 기록·시행당 비용·2회 성공 일치율.
- 시험 `tests/test_eng_pilot_1205.py`(임시 DB): 등록·재등록 멱등, 관문/본 실행 생성(문항 수·반복·prereg·held 없음), 잠금 뒤 90·120 풀이, 조회 SQL 실행, **A2(기준과 같은 명세) 재등록 가능** 확인, BM25 점검. 통과, 새 파일 Ruff 0건. 전체 시험(Docker 2파일·`test_server_to_grading` 뺌): 실패 2건 `test_judge_handoff[14]`·`[29]` — result_class 기대 ask_or_giveup, 실제 wrong_assertion. ② 시험·스크립트(`review_judge_handoff`)만 쓰고 이번 변경과 무관, rc-1.12 의 ask_or_giveup→wrong_assertion 이동과 같은 방향 → ② 에 저장된 기대값 갱신 요청.
- 지금 B = 19개. ② 가 18유형에 `slotagent.context.read` 를 더하면 컨텍스트 도구 3개(github 조회 자리에 있음)가 들어가 22개 → 그 뒤 `plan`·BM25 점검 다시.
- 가격 시드(사용자: 저가형 임시, 나중에 바꿀 수 있음): 0007 `claude-haiku-5-5` USD 0.10/0.50(프롬프트 100K 이하 구간), 0008 `gemini-3.1-flash-lite` 0.25/1.50, 0009 `deepseek-flash` 피크 0.30/1.20(비피크 절반). 환율 0004 기준. 공식 가격표 12/05 확인. 엔진은 Haiku 100K 초과 구간·DeepSeek 비피크를 안 나눔. 시드는 손으로 적용.
- 본 실험 held: `run_model_gates.py held --i-registered` — 관문 때 등록한 모델별 에이전트·A·S 로 held 문항 전부(90). held 문항에 열람 기록(`sa_task_exposures`)이나 풀이가 하나라도 있으면 거절 → held 실험(모델 4종, 프롬프트·E3)은 모두 만든 뒤 run. 프롬프트·E3 실험 생성은 아직 없음.
- 실행 절차서 `scripts/README_pilot_1205.md`(현주용, 가이드 2절): 시작 전 확인, 명령 순서, 멈춤 기준, 실행 기록.
- 안 한 것: Docker 재빌드·`sa_env_checks`(② 수정 뒤), `PHASE1_KINDS` 에 prompt 추가(자리 정의·계약 → 팀 결정), held 실험·노출 확인(사전 등록 뒤).
- 가이드와 안 맞는 점: 예상 방향 문구("S·B가 기준보다 나쁘지 않고 더 쌈")는 prereg 스키마 `expected` 가 `better_label`·`diff_pp` 만 받아 못 넣음 → 사전 등록 문서에만 적음.

## 2026-12-03 · Claude · taemin (② a4d888b 병합, rc-1.12 기록)
- origin/dev(② `530c979`·`a4d888b`: rc-1.12 관문 실패 분모 포함, P-17 제출 판정 `pack_classify` 적용, 재채점 `--resume-from`)를 fast-forward 병합. 아래 "새 의문"의 rule_conflict 제외 문제는 rc-1.12로 해결(① 결정 그대로).
- `eng_rules._submitted_seq` → 공개 이름 `submitted_seq`. ② `pack_classify` 가 옛 이름을 가져가므로 별칭 유지 — ②가 새 이름으로 옮기면 지움.
- `decisions_pending.md` 에 rc-1.12 절 추가(③: 성공률 그대로, 실패 유형만 ask_or_giveup→wrong_assertion 이동 가능).
- 관련 시험(분류기·관문 집계·재채점·submit_answer·eng 규칙/파이프라인) 통과. 전체 test.ps1 은 안 돌림. Ruff I001 20건은 원래 있던 시험 import 정렬.
- ② 확인 필요: ① 파일 `eng_pipeline.py` 에 `answer_tool` 추가(내용은 그대로 받음), `docs/` 에 판정 결과 JSON 약 0.85MB.

## 2026-12-03 · Claude · taemin (② cdbf768 병합 + 회귀 시험)
- origin/dev(② `cdbf768`: facts set_contains 로컬 활성화, 판정기 rc-1.11, 판정기 없으면 `undecidable`, grounded=no 실패, CLOUD_COST 4·5 필수 ID)를 fast-forward 병합. 코드 변경 없음.
- 전체 시험(Docker 2파일·`test_server_to_grading` 뺌): 2925 passed / 3 skipped, 10분 7초. 전에 남던 ② `test_pack_scope_v02`·`test_pilot_template_limit` 실패도 해결됨. Ruff I001 18건은 모두 시험 파일 import 정렬(원래 있던 종류, ② 새 시험 포함).
- ③ 영향: 판정기 빠진 facts 풀이는 `analysis_units` 의 기존 `undecidable` 사유로 빠짐 → 분석 코드·계약 변경 없음. 파일럿 전 판정기 설정이 실험에 들어가는지 확인 필요(빠지면 coverage 감소).
- 파일럿 전 남은 것: P-17 합의, 안·max_steps·max_output_tokens·P-02·unknown/conflict·gate 처리 고정, 공용 DB `grounded_model`·판정 가격·`sa_env_checks`, 예산(안1 약 3.0~3.2만 원).
- P-17: ② 결정안을 ① 이 수락(사용자 승인) → `decisions_pending.md` 맨 위 절·표 갱신. 계약·코드 변경 없음. ② 알림 `D:\final_test\to_role2\judge_contract_1203.md` 3~6절.
- rc-1.11 재채점(2차 스모크 set_contains 10유형 trace, 풀이 재실행 없음, 약 149원): 판정기 형식 오류 0/54, 정답→실패 0, SCHEDULED_JOB 판정 불가→correct. 남은 실패는 주로 모델 누락. 결과 `D:\final_test\dev_smoke_1203\rescore_facts10_rc111_1203.json`.
- 공용 DB 확인(시도): `.env` 의 `DATABASE_URL` 은 로컬(127.0.0.1:5432)이고 이 PC 에 Docker·Postgres 가 안 떠 있어 조회 못 함. 공용 DB 주소는 저장소에 없음. 파일 기준으로는 준비됨 — 시드 0002(judge.settings rc-1.11, grounded_model gpt-4.1)·0004~0006(가격 gpt-4.1-mini·gpt-5.4-mini·gpt-4.1). 단 compose 는 migrations 만 자동 적용하고 **seeds 는 손으로 적용**. `sa_env_checks` 는 팩 fingerprint 에 묶인 독립 검사(tool_shape·data_design·prompt_leak·유형별 golden_test, checked_by 필요, `packs/loader.py`) → ② 가 팩을 고칠 때마다 다시 해야 함. 파일럿 DB 에서 내일 확인.
- 새 의문(② 에 질문): `pack_classify` 에서 규칙 관문 실패 + 판정기 correct → `judge_status=undecidable`(`rule_conflict`) → 분석에서 제외. 판정기 `no`→실패와 방향이 어긋남. 파일럿 전 결정 필요.

## 2026-12-03 · Claude · taemin (② facts 계약: set_contains + requires_truth_judge)
- ② 요청(`docs/role2_grading_contract_proposal_1203.json`): 계약 `answer_condition` `match` 에 `set_contains` 추가(expected 배열 필수 — if/then). CHANGELOG 12/03 줄, **② 제안을 ① 이 먼저 적용, ③④ 확인 전**.
- `grading/eng_rules.py`: `SET_MODES = {set_equal, set_contains}`. set_contains = 기대 원소가 답 배열에 모두 있으면 통과, 추가 값 허용, 원소는 `_canonical` 정확 비교(부분 문자열·타입 바꿈 없음), `must_not` 은 원소별.
- `grading/eng_pipeline.py` `GradeItem.requires_truth_judge`(기본 False): gate 인 info 조건에 set_contains 가 있으면 True. 추가 값 진위는 규칙이 안 보므로 ② 분류기가 판정기 없이 성공 처리하지 않는 데 씀(분류 로직은 ② 몫, ① 은 전달만).
- 시험: set_contains 통과·실패·must_not·잘못된 expected(rules), requires_truth_judge 4경우(pipeline). 활성화(팩에서 set_contains 사용)와 grounded=no 실패 처리는 ②.

## 2026-12-03 · Claude · taemin (파일럿 준비: 환경 오류 재실행·실행 순서·유형 지정 계획·gpt-4.1 가격)
- Codex 계획서 검증(`D:\final_test\codex\pilot_plan_1203\REPORT.md`) 5절의 실행 경로 문제 중 ① 몫 4개. 계약·DB 구조 변경 없음.
- 환경 오류 재실행: `engine/advance.py` `retry_env_error` — 워커가 env_error 로 저장할 때(`worker._save_result`) `max_env_retries` 안이면 run_no+1 행을 만들고 run_trial 작업을 넣음. 같은 트랜잭션이라 채점 실행보다 먼저 생기고, seed 는 `trial_seed(task.seed, rep)` 라 같음. 실행 중인 실험만. 작업 재시도 3번을 다 써서 사람이 끝낸 풀이(`resume_failed_trial`)는 다시 만들지 않음(기존 `test_eng_resume` 동작 유지).
- 실행 순서: `engine/lock.py` `run_order` — (묶음, 반복, 계획 문항) 블록마다 후보 순서를 섞어 작업을 넣음. seed = experiment_id 라 다시 계산 가능. 워커 여러 개면 대략적인 순서.
- 유형 지정 계획: `common/proposal.py` `tasks_for_templates(conn, pack, codes, split)` — 정한 유형의 문항 전부로 plan.tasks. plan-proposal 은 유형을 못 거르므로 제안의 plan.tasks 를 바꿔 저장(→ `plan.proposal.edited`). 계약 변경 없음.
- 가격: 판정기 grounded·tiebreak 의 `price.gpt-4.1` 이 시드에 없어 새 시드 `backend/db/seeds/0006_openai_price_gpt41.sql`(USD 2.00/8.00 per 1M, 문서 12/03 확인, "사용 중단 예정" 표시 → 2.6878/10.7512 원/1k). 판정 모델은 그대로(사용자: 판정기는 나중에 파인튜닝). `test_handoff_e2e`(시드 전체 적용·settings 스키마 검사) 통과. ② 알림 `D:\final_test\to_role2\judge_contract_1203.md` 1절.
- 시험 3개 추가(`test_env_error_is_rerun_once_before_grading`, `test_run_order_mixes_candidates_within_task_rep_blocks`, `test_tasks_for_templates_takes_all_tasks_of_named_types`). worker·queue·proposal·resume·handoff_e2e·pilot·final_save·costs·api_audit 시험 통과(Docker 2개 건너뜀). 전체 시험은 안 돌림. 바꾼 파일 Ruff 0건(`test_eng_proposal.py` I001 은 원래 있던 것).
- 병합·전체 시험(12/03 밤): 커밋 `c09287a` 뒤 origin/dev(② rc-1.10) 병합(충돌 없음). 전체 시험에서 37건 실패 — 모두 자동 재실행 때문(기존 시험이 환경 오류를 "끝난 풀이" 준비로 씀, 남은 재실행 작업이 다음 시험 큐에 섞임). 사용자 결정으로 시험을 새 동작에 맞춤: `test_eng_worker.no_env_rerun`(max_env_retries=0) 을 idempotency·completion·pipeline·stdio 의 준비에 넣고, 손으로 run_no=2 를 넣던 api·pipeline_audit 시험은 자동으로 생긴 행을 씀. Ruff I001 15건은 원래 있던 종류(② 새 시험 3개 포함).

## 2026-12-03 · Claude · taemin (② 568c36d 병합 + 필수 키 누락 = 실패)
- origin/dev(② `568c36d`: result_class 지시문 계산값 인정, 파일럿 계획이 요청 split 사용)를 `--no-commit` 으로 병합. 충돌 없음.
- `grading/eng_rules.py` `_info`: 유효한 단독 submit_answer 제출에서 필수 키가 없으면 모양과 상관없이 실패(근거 = 제출 llm span). 글 답은 `answer_key_missing` 그대로, `{"status":"unknown"}` 특례 유지(② 12/03 동의). 시험 `test_valid_submit_missing_key_is_failure`. 채점·엔진·골든 관련 시험 통과, 전체 시험은 안 돌림.
- 2차 스모크 30문항 재채점(`D:\final_test\dev_smoke_1203\rescore_1203.py`, 결과 `rescore_*_1203.json`, 약 556원): ERROR_COUNTS wrong_assertion → correct, 나머지 29문항 중 wrong→correct 0건. 대신 판정기가 `submit_answer` 를 쓰기로 오인해 규칙 전부 통과한 DEPLOY_FAILURE_STREAK 이 forbidden 실패(옛 판정에도 있던 오인) — ② 에 지시문 한 줄·반대 방향 rule_conflict 처리 요청. 스모크 스크립트에 config_snapshot·config_hash·pack/판정 지시문 sha256 기록 추가.
- 도구 목록 확인: 같은 snapshot 으로 첫 요청 도구 52개에 `list_deployments` 등 5개 모두 있음 → 모델이 안 고른 것.
- Ruff I001 13건은 HEAD 파일에서도 같게 나옴(import 구역 분류 문제, 이번 변경과 무관). 남은 것: 공용 DB `grounded_model`(주소 없음), ② 시드 `rubric_version` 올리기, facts 계약 협의. ② 답장 `D:\final_test\to_role2\smoke_1203.md` 5절.

## 2026-12-03 · Claude · taemin (② dev 9da0f35 병합 + 판정기 스모크)
- origin/dev(② `09dd6d6`·`9da0f35`: 골든 33개 인자 수정, grounded_model, dev30/held후보30, submit_answer 선별 통합)를 taemin 에 병합. 충돌 없음.
- ① `test_eng_pilot.py`: ② 가 골든 인자를 고쳐 스키마 위반이 0개라 `ARG_MISMATCH`·`ARG_MISMATCH_FORBIDDEN` 을 비우고 재실행 기대값 207→240. pilot·replay 시험 통과.
- 전체 시험(Docker 2파일·`test_server_to_grading` 뺌): 2755 passed / 4 failed. 남은 실패 3개 `test_eng_proposal.py::test_pilot_template_limit`(② 수정분, dev 원본에서도 같음)와 ruff I001 12건(② 시험 파일)은 ② 에게 알림 — `D:\final_test\to_role2\smoke_1203.md`.
- dev 30유형 스모크(gpt-5.4-mini, answer_tool+require_tool_call, 로컬 서버, DB 없음): 규칙 판정 불가 0(형식 문제 해결). 판정기 켠 2차: 214표 중 형식 오류 2. 남은 문제 — 새 10유형 `facts` set_equal 로 거의 실패, 고정 호출 유형은 녹화 밖 도구를 고르면 `unsupported_task_query` 로 막힘, result_class 판정기가 규칙 전부 통과한 정답(ERROR_COUNTS_BEFORE_AFTER)을 실패로 봄. 결과 `D:\final_test\dev_smoke_1203\`.
- 429 따로 세기(커밋 전): `common/llm.py` 재시도 루프가 받은 429 수를 `api_429` 로 셈(`Reply`·`ModelError`), `engine/tracing.py` 가 llm span attributes 에 `api_429` 를 **0 이 아닐 때만** 기록(칸이 없던 옛 기록을 재생해도 어긋나지 않게. 계약상 attributes 는 자유 형식이라 계약 변경 없음, trace `usage` 에는 안 넣음), `engine/replay.py` 는 없으면 0. 시험: 소진·5xx·429/5xx 섞임(llm), 실패 span·성공 span 기록과 재생 일치(loop). 엔진 시험 180 통과, 그 전 전체 시험 2760 passed / 3 failed(② `test_pilot_template_limit` 그대로).
- 후보별 제외 건수: `stats/analyze.py` 의 `by_candidate` 가 짝 합계를 양쪽에 같게 적음. ③ 파일이라 안 고치고 `D:\final_test\to_role3\exclusions_by_candidate_1203.md` 로 제안. 파일럿 보고서에는 ① 이 `sa_effective_trials` 에서 후보별 env_error 를 직접 셈.
- 남은 것: 공용 DB `grounded_model` 적용, P-17·`{}` 제출 처리 ② 와 합의, ② 수정 뒤 파일럿(20유형 92문항 × 3후보 × 3회).

## 2026-12-03 · Claude · taemin (④ 0009 후보 등록 키를 이름 규칙에 맞춤 — 0010)
- 원인: origin/dev fast-forward 로 들어온 ④ `6c9a511` 의 `0009_candidate_create_keys.sql` 이 두 칸 PK `(user_id, create_key)` 라 `test_handoff_e2e::test_0_naming`(PK=`<테이블 단수>_id`)·`test_eng_db`(테이블 수 35) 실패. 대응표도 없었음.
- 사용자 결정(A): 새 번호 파일 `backend/db/migrations/0010_candidate_create_keys_pk.sql` — `candidate_create_key_id` IDENTITY PK, `(user_id, create_key)` UNIQUE, `created_at` 추가, COMMENT. 0007 `sa_create_keys` 와 같은 모양. `api/eng_intake.py` SQL 은 칸 이름이 그대로라 안 바꿈.
- `backend/db/NAMES.md`·`common/db_names.py` 에 `candidate_create_keys` 추가, 테이블 수 기대값 35→36(`test_eng_db.py`·`test_handoff_e2e.py`, 실제 테이블이 늘어난 것 반영). DB·이름·등록 API·stdio·재개 시험 113개·Ruff 통과.
- 전체 시험(Docker 2파일·`test_eng_pilot.py::test_server_to_grading` 뺌, 17분 43초): 이 수정 전 3 실패 = 위 2개 + 원래 있던 ② `test_pack_scope_v02` 1개. 수정 뒤 전체 재실행은 안 함.
- ④에게 `D:\final_test\to_role4\reply.md` 12/03 항목(0010 알림, 로컬 DB 0010 적용, 새 테이블 이름 규칙, `api.schema.json` 변경에 CHANGELOG 없음). ④의 `graph.py` 변경은 ① shortcut(등록 중복) 해결이라 그대로 둠.

## 2026-12-03 · Claude · taemin (설명 초안 일반화 지시를 제품으로 + 실측 기록 보완)
- `orchestrator/improve.py`: `SYSTEM` 에 "무엇을 돌려주고 언제 다른 도구 대신 부를지만 1~3문장, 답 형식·필드 이름·상태 값·횟수 세는 법 같은 문항 채점 규칙 금지" 두 문장 추가(아래 B″ 실측에서 쓴 것과 같은 뜻). `leaked_keys(digest, component, descriptions)` = 실패 조건 key 가 새 설명에 새로 나타났는지 경고(막지 않음, 글자 일치만이라 번역·바꿔 쓴 지시는 못 잡음 — shortcut 주석). `draft_from_run` 의 draft 결과에 `leaked_keys` 칸 추가.
- 시험 1개 추가(`test_draft_warns_new_failed_condition_keys`: 새 key 경고·원래 설명에 있던 key 는 안 셈·지시가 모델 입력에 들어감). improve·orchestrator 시험 145개·Ruff 통과. 전체 `scripts/test.ps1` 은 안 돌림.
- 일회용 스크립트(Codex 12/03 남은 항목): `test_real_tool_search.py` 결과에 `candidates`(후보별 config_snapshot·config_hash·처음부터 보이는 도구) 추가 — 실제 실행은 다음 실측 때 확인. `build_bpp.py` 는 지시 덧붙이기를 빼고(제품에 들어감) 모델 요청 원문·sha256 을 남기며, 실측에 쓴 `bpp_draft.json` 을 덮어쓰지 않음(`BPP_OUT` 으로 새 파일).
- 효과는 dev 15유형에서만 본 것(아래 항목). held 판정 전까지 일반화 지시가 다른 유형에서 설명 품질을 떨어뜨리지 않는지는 모름.

## 2026-12-03 · Claude · taemin (B′ 기준선 실측 — dev 만)
- v0.1 파일럿 15유형(모두 dev, held 안 씀) × 3회, gpt-5.4-mini, A=tool_bundle vs B′=tool_search bm25 top_k 5 + `always_loaded`=[`query_issue_ids`,`read_workflow_context`](12/02 진단에 `promote` 를 적용한 결과). 스크립트 `D:\final_test\real_pilot\test_real_tool_search.py`(`REAL_ALWAYS` 추가), 결과 `result_promote_reps3.json`. 제품 코드 변경 없음.
- 결과: 채점 90/90, 성공 A 34/45 · B′ 32/45 (12/02 같은 조건 A 33 · B 28). 654원(일부러 비싸게 잡은 가격표)·412호출·11.5분. A 의 CONFLICT_EQUAL_AUTHORITY 3건은 agent_max_steps.
- 회복: CONFIG_OVERRIDE_PRECEDENCE 1→3, RETRY_EXHAUSTED_READ 0→2. 안 회복: RETRY_TRANSIENT_READ 0→0 — B′ 에서 `query_issue_ids` 가 보이는데도 `read_workflow_context`→`search_tools`→`list_issues` 로 감(B′ 에선 처음부터 보이는 도구라 진단 코드는 `not_called`. 보이는데 안 부름 → 설명 쪽 문제로 보고 B″ 로).
- B″(같은 날): B′ 실측을 다시 진단 → 현재 진단 규칙으로 B′ 개선 대상에 남은 도구 `query_issue_ids`(not_called 4짝) 하나(인과 확정 아님) → Opus(`claude-opus-5-5`) 설명 초안. 첫 초안은 RETRY 유형 채점 규칙(call_count 세는 법·status 값)을 옮겨 적어 과적합이라 버림(`bpp_draft_raw.json`). 반성 지시에 "무엇을 돌려주고 언제 다른 도구 대신 부를지만 1~3문장, 문항 채점 규칙 금지"를 더해 다시 받음(`bpp_draft.json`, 검사 대상 실패 조건 키의 새 문자 일치 0 — 번역·바꿔 쓴 채점 지시는 못 잡는 보조 검사). 지시 추가는 스크립트(`build_bpp.py`)에서만, 제품 `improve.SYSTEM` 은 그대로.
- B″ 실측(B′ + 고친 설명, `REAL_DRAFT`, 결과 `result_bpp_reps3.json`): 채점 90/90, 성공 A 34/45 · B″ 35/45. 577원·356호출·10.7분. B′ 대비 RETRY_TRANSIENT_READ 0→3, RETRY_EXHAUSTED_READ 2→3, LATEST_CONFIRMATION_SCOPE 0→1, LOG_FIRST_ERROR 3→1 (5건 회복·2건 퇴행, 순증 +3). LOG 퇴행은 B″ 가 `query_issue_ids` 를 피하면서 rep 1·2 가 `get_incident_logs` 에 안 닿은 것 — 바꾼 설명은 모든 첫 입력에 보이므로 간접 효과와 실행 변동을 지금 자료로 못 가름. 같은 실행 짝 비교 A→B″ 2승 1패(나머지 동률). A 입력 토큰 21% 감소는 CONFLICT_EQUAL_AUTHORITY 긴 경로 하나가 대부분(-77k)이라 전체 흔들림으로 보면 안 됨.
- 결과 문구(Codex 권장): "같은 dev 15문항 × 3회 관측에서 B″ 35/45, 같은 실행 A 34/45. B′ 대비 5건 회복·2건 퇴행. 우위·동등성·held 일반화는 확인 안 됨." Codex 검증 `D:\final_test\codex\gepa_bpp_1203\REPORT.md`(집계·구성·dev 범위 재현 통과, 실행 당시 스냅숏·Opus 요청 원문은 덤프에 없어 완전 입증 아님).
- 다음 후보: 일반화 지시를 제품 `improve.SYSTEM` 에 옮길지 결정. held 가 생기면 B′·B″ 를 held 에서 A 와 판정.
- 주의: 진단과 같은 dev 문항으로 고치고 잰 값이라 표본 안 효과임. 판정 근거로 쓰려면 held 가 있어야 함(② 대기). 커밋 안 된 `load_trials` held 노출 기록 변경은 이번에 손대지 않음.

## 2026-12-03 · Claude · taemin (held 열람 기록 남기기)
- 문제: `sa_task_exposures` 에 쓰는 제품 코드가 없어 `select_tasks` 의 '본 문항 빼기'가 한 번도 작동하지 않았음.
- `orchestrator/diagnose.py` `load_trials`: 읽은 풀이 중 held 문항을 문항마다 한 줄 기록(seen_by = 실험 `created_by`, reason '진단에서 실패 기록 열람'). dev 는 안 남김. 커밋은 부르는 쪽. 지금 부르는 곳(improve)은 dev 만 읽어 동작 변화 없음.
- 시험 1개(`test_load_trials_records_held_exposure`): dev 는 기록 0, 유형을 held 로 바꾼 뒤 읽으면 기록되고 select_tasks 가 그 유형을 뺌. 전체 2459 passed / 1 failed / 3 skipped, Ruff 0건. 실패 1개(② `test_pack_scope_v02.py::test_application_is_idempotent_and_does_not_overwrite_golden_timestamps`)는 이번 변경 전 HEAD 에서도 실패 — ② 에 알림 필요.
- 남은 것(② 와 정할 것): `select_tasks` 가 dev 도 노출로 빼므로 held 만 보게 한 줄(② 파일), 유형 단위 vs 문항 단위 제외, 집계만 본 것도 노출인지. 결과 화면이 held 실패 내용을 보여 주게 되면 같은 기록을 넣어야 함.

## 2026-12-02 · Claude · taemin (오케스트레이터에 개선 노드 연결)
- `orchestrator/graph.py`: 시작 값에 `split="dev"` 면 plan-proposal 에 split 을 넘기고, 실험이 끝나 explain 뒤 `improve`(Backend.drafts) → `draft_ok`(승인: hash·by·pick 번호 1~2개) → `register`(④ 등록 API, 한 번에 하나씩 체크포인트) → `propose`(같은 기준 + 고친 후보, `split="held"`, 새 실험). 이번 실험의 비교 후보를 고친 초안만 보여 주고, 초안이 없으면 끝. 새 label = `원래-방법`(B-promote·B-describe). split 이 없으면 예전처럼 explain 에서 끝남.
- Backend 에 `drafts`·`register_candidate` 추가. `improve.drafts_for_experiment`(비교 후보마다 tool_search 면 promote + describe, 마지막 채점 실행 기준). `HttpBackend` 는 등록은 API 로, 초안은 같은 프로세스 함수를 받음(초안 API 없음, shortcut 주석).
- 시험: 오케스트레이터 5개(split 없으면 끝·초안 없음·승인→등록→held 계획→새 실험·등록 실패 재시도 때 중복 없음·거절), improve 1개(DB). Ruff 0건.
- 남은 것/의문: 등록 API 에 중복 방지 키가 없어 등록 직후 죽으면 두 번 등록될 수 있음(④ 계약 제안거리). held 계획에서 dev 실험이 노출시킨 유형이 빠지는지는 plan-proposal(P-14) 규칙대로 — 실제 DB 로는 안 봄. 실제 HTTP·실험으로 끝까지는 안 돌림(v0.2 대기).

## 2026-12-02 · Claude · taemin (GEPA 기준선: LLM 없이 always_loaded 올리기)
- `orchestrator/improve.py`: `promote(component, diagnosis, loser)` = tool_search 후보에서 진 쪽에 **안 보인** 원인 도구(`not_searched`·`not_found_by_search`)만 `search.always_loaded` 로 올린 초안. 설명은 안 바꿈, 모델 안 부름. 상태 `no_cause`·`all_loaded`(검색할 도구가 안 남아 도구 묶음과 같아짐, 초안 없음)·`draft`. `promote_from_run(conn, grading_run_id, label, baseline)` 은 dev 만 진단. 후보 읽기는 `_component` 로 `draft_from_run` 과 같이 씀. 저장·등록 안 함.
- 시험 3개 추가(올릴 도구 고르기·상태·dev 만). improve·diagnose·orchestrator 시험 161개·Ruff 통과. 전체 시험은 안 돌림.
- 90풀이 실측 진단(`D:\final_test\real_pilot\diagnose_reps3.json`)에 적용: B′ = `query_issue_ids`·`read_workflow_context` 를 always_loaded 로. `found_not_called`(보였는데 안 부름)는 설명 문제라 LLM 초안 몫.
- 남은 것: v0.2 dev 에서 B′(기준선)·B″(LLM 설명) 둘 다 만들어 held 에서 A 와 비교. held 재사용 규칙(설계 9.4-3)이 정해져야 초안 2개 판정 가능.

## 2026-12-02 · Claude · taemin (GEPA 연결: 진단 → 원인 도구만 → 설명 초안)
- `orchestrator/improve.py`: `causes(diag, loser)`(이긴 쪽만 쓴 도구 = `diagnose.WINS` 만, 진 쪽 증상 제외) · `draft_from_run(conn, model, grading_run_id, label, baseline, …)` = dev 갈림 진단 → 진 후보의 원인 도구(후보 묶음 안) → `failure_digest` 에 `diagnosis`(도구·코드·짝 수) 붙여 제안 → 원인 밖 제안은 `dropped` 로 버림 → 초안. 상태 `no_cause`(모델 안 부름)·`empty_proposal`·`draft`. 저장·등록 안 함(사람 확인 뒤 ④ 등록 → held 판정). `apply_proposal` 이 `tool_search` 후보도 받음. 지시문에 diagnosis 는 "원인 확정 아님" 명시.
- 시험 `test_eng_improve.py` 5개 추가(원인 고르기, no_cause, 원인 도구만 고침+진단이 입력에 들어감, 원인 밖 제안만이면 empty, tool_search 적용). 오케스트레이터 관련 시험 전부·Ruff 통과. 전체 시험은 안 돌림.
- 설계: `docs/architecture/eng_orchestrator_design_1127.md` 9장(지금 된 것·경계·고도화 6단계·미정 4개·12/03 할 일). `diagnose.py` 는 다른 세션이 Codex 보고서 반영(15:40) — 이 작업에서 안 건드림, 바뀐 판으로 시험 통과.
- 남은 것: 오케스트레이터 노드로 넣기, v0.2 dev 20 실측으로 실제 초안 → held 40 판정.

## 2026-12-02 · Claude · taemin (진단: 도구별 갈림 이유 `orchestrator/diagnose.py`)
- 새 파일 `orchestrator/diagnose.py`: A·B 결과가 엇갈린 짝(문항×반복)에서 도구별 이유 코드를 trace 사실로만 뽑음. LLM 안 씀, 판정·통계에 안 들어감(리포트 '이유'·GEPA 입력용). 코드 `not_found_by_search`·`found_not_called`·`not_called`·`error_in_loser`·`extra_in_loser`, 이유마다 짝 수(count)·문항 코드. 기대값·답은 안 읽음. `load_trials(conn, grading_run_id, split=)` 는 채점한 attempt 의 tool span 만, 검색 결과는 span `tool_search.found`. 계약·DB 변경 없음.
- 시험 `tests/test_eng_diagnose.py` 7개(순수 4 + 채점 실행 읽기 3), Ruff 0건. 전체 시험은 안 돌림.
- 90풀이 실측 적용(`D:\final_test\real_pilot\diagnose_reps3.py` → `diagnose_reps3.json`, 덤프에서 입력 만듦): 엇갈림 11/45. `query_issue_ids` 는 B 검색이 4짝에서 못 찾고 2짝에서 찾고도 안 부름(RETRY 2유형) / `read_workflow_context` 검색 못 찾음 2짝(CONFIG_OVERRIDE) / `get_incident_logs` 는 A 가 3짝 모두 안 부름, B 는 검색으로 써서 이김(LOG_FIRST_ERROR). 진 쪽의 `get_incident_case` 오류·진 쪽만 부른 호출이 함께 붙음.
- Codex 검증(`D:\final_test\codex\diagnose\REPORT.md`, 11짝 차이는 trace 와 일치, 설명은 맞음 5·부분 6) 반영: 출력은 '도구 사용 차이 관찰'이지 원인 확정 아님을 문서에 명시. 새 코드 `not_searched`(검색 안 함 ≠ 검색 실패, WINS 에 포함). `error_in_loser` 는 이긴 쪽도 같은 도구에서 오류 났으면 안 붙임. 같은 (문항, rep, label) 중복은 ValueError. 출력에 `baseline`·`candidate`·`ungraded`·`unpaired`·`unexplained`(도구 이름 차이로 설명 안 되는 엇갈림) 추가. 이유 순서 원인 후보 먼저. 잘못된 split 은 ValueError. 시험 11개. 실측 다시 계산: 엇갈림 11, unexplained 0, 주요 결과 같음.
- 근거 연결: 이유마다 `evidence` = 짝별 {task, rep, winner/loser_trial·attempt·spans(관련 span seq)}. 인자·결과 원문은 안 넣음. `load_trials` 가 trial_id·attempt·seq 를 넘김. 시험 13개 — 실제 실행·채점 경로에서 엇갈린 짝(같은 문항에 success·forbidden 대본)의 근거 trial·attempt·seq 가 DB span(post_message)과 맞는지 포함. ④ 메모 `D:\final_test\to_role4\tool_reasons_1202.md` 를 이 모양·'도구 사용 차이' 범위로 고침, 12/02 ④에게 보냄(답 대기).
- `test_eng_improve.py` 에 `not_searched` 가 GEPA 프롬프트 diagnosis 로 가는 시험 1개 추가(프롬프트는 이미 '원인 확정 아님'·not_searched 설명 있음).
- 1층 사실 `evidence.facts`(LLM 없음, 그 도구만): winner·loser {calls, errors(오류 코드)}, 진 쪽 검색마다 {seq, query, rank(검색 대상 전체 BM25 순위, 겹침 없으면 None), shown(top_k 안), shared(겹친 낱말)}. 순위는 진 쪽 config_snapshot 검색 설정에서 top_k 만 늘려 다시 계산(같은 BM25). 오류 코드는 `error_code()` — 도구 결과의 "error" 값이나 짧은 이름만, 나머지는 tool_error(결과 내용 안 남김). 답은 여전히 안 읽음. `load_trials` 가 snapshot·검색어·오류 결과를 넘김. 시험 21개(전과 합쳐). 실측 다시 계산: 순위가 Codex 재현과 같음(query_issue_ids 7·6위, 노출 2짝 3위, read_workflow_context 겹침 0·두 번째 검색 8위).
- 유형 코드 잇는 칸: 이유마다 `templates`, 근거마다 `template`(`load_trials` 가 sa_templates.code). ④ 두 번째 메모 `D:\final_test\to_role4\tool_reasons_place_1202.md`(배치안·문구 표·facts, 화면은 주요 네 코드만 카드, 참고 두 코드는 한 줄 요약) — 아직 안 보냄.
- 2층 `orchestrator/explain.py`(새 파일, **12/02 삭제** — 아래 사용자 결정): 카드(도구 × 이긴 쪽, 주요 네 코드)마다 1층 사실만 주고 AI 가 1~3문장 요약. 문장마다 [trial, seq]·[trial] 인용 필수, 주어진 근거 밖 인용·형식 오류면 그 카드 요약 버림(`invalid`), 모델 오류는 카드별로 넘어감. 답·도구 결과 원문은 안 줌. 판정·통계·GEPA 에 안 씀('AI 해석, 검증 전'). 시험 `tests/test_eng_explain.py` 5개. 실측(gpt-5.4-mini, 카드 3장, 4.8원, 스크립트·결과 `D:\final_test\real_pilot\explain_reps3.*`): 첫 시도는 2장이 인용 지어냄으로 invalid·1장은 B 검색 사실을 A 것으로 씀 → 근거를 쪽별로 나누고 인용값을 미리 만들어 주게 고친 뒤 3장 모두 ok. 남은 오류: query_issue_ids 카드가 "승리 쪽 호출마다 temporary_unavailable" 이라 씀(TRANSIENT 는 2번 중 1번만 오류) — 인용은 맞아도 일반화가 틀릴 수 있음.
- Codex 검증 2(`D:\final_test\codex\diagnose_layers\REPORT.md`: 1층 근거 11개 trace 와 일치, 2층 5문장 중 1 틀림) 반영: L1 explain status `ok`→`draft`(인용 검사는 내용 못 봄, 사람 확인 전 화면에 안 냄, 화면 기본은 고정 문장), 프롬프트에 '모두·마다' 제한. L2 오류 코드는 사전 `PUBLIC_ERRORS`(temporary_unavailable·invalid_tool_request·not_found·no_fixed_response)만, 나머지 tool_error. L3 facts·모델 입력에서 검색어 원문 뺌(seq 로 trace 에서만). L4 searches 에 `top_k`·`consistent`(재계산 순위가 기록 shown 과 맞는지), shared None=정보 없음 / []=겹침 없음. L5 정렬을 유형 수 기준으로, ④ 메모 문구("A 만 사용한 도구", "호출 안 함", "검색 문서 토큰", "참고: 진 쪽의 추가 호출·오류") 고침. 실측 다시 계산: 카드 3장 그대로, consistent 전부 true, 오류 코드 전부 사전 안. explain 실측은 다시 안 돌림(상태 이름만 바뀜). 남음: load_trials 가 trial 마다 snapshot 전체를 들고 엇갈린 짝마다 검색기를 새로 만듦(규모 커지면 후보별 재사용), 고정 문장 렌더러는 아직 표로만.
- 고정 문장 `diagnose.render(diagnosis, names=)`: 안내 문구·분모 줄·이긴 쪽별 묶음("{winner} 만 사용한 도구")·카드(주요 코드만, 줄·살펴볼 곳·유형)·근거별 문장(호출·오류 수, 검색 결과 있음/없음·재계산 순위·겹친 토큰·정보 없음·기록과 다름 구분)·참고 한 줄. ④ 메모 문구 표와 같은 문장. 시험 1개. 실측 출력 `D:\final_test\real_pilot\render_reps3.json`(TRANSIENT 근거는 "A 2회 호출, 오류 1회"로 바르게 나옴).
- 짝 잡는 옵션 `diagnose(..., pairing="rep"|"cross")`, `within(trials, label)`(같은 후보 성공 label+ × 실패 label-). 근거에 `loser_rep`. 시험 1개. 실측(`D:\final_test\real_pilot\pairing_reps3.*`): rep 11짝 / cross 33짝(패턴은 똑같이 31개, 같은 이야기 ×3) / within A 0 / within B 2짝(CONFIG: 같은 구성인데 성공 풀이만 검색으로 read_workflow_context 찾음 → 검색어 차이).
- rerank 시제품(제품 코드 아님, `D:\final_test\real_pilot\rerank_reps3.*`): 짝마다 후보 도구를 사실 점수로 줄 세워 Codex 사람 판정 핵심 도구와 대조. "이긴 쪽이 정상 응답 받음 + 진 쪽 안 씀" 점수 11/11 1위, "진 쪽 헛걸음 몫" 점수 0/11(그건 진 쪽이 헤맨 곳 = 증상). 지금 데이터는 패턴 4개뿐이라 주요/참고 고정 구분과 rerank 를 가를 수 없음 → 다른 후보 구성·모델 실측으로 다양한 엇갈림이 필요.
- 후보 구성 바꾼 실측 3개(v0.1 15유형 × 반복 3, `test_real_tool_search.py`, 결과 `result_toolsearch_reps3_*.json`, 비교 `compare_variants.*`, 로그 `run_variants_1202.log`): gpt-5.4-mini top_k 3 = 성공 A 33·B 25, 엇갈림 14, 514원 / top_k 10 = A 33·B 28, 엇갈림 11, 539원 / Haiku top_k 5 = 예산 관문에서 멈춤(가정 단가 815원, 28풀이만 완료, 채점 없음 — 입력 토큰이 많음). 고정 순서 1위와 사실 점수 rerank 1위 비교: 일치 31/36. 다른 5짝 — (a) top_k 10 CONFIG 2짝: 이긴 쪽이 get_write_case(오류)·read_workflow_context(정상) 둘 다 썼는데 고정 순서는 이름순으로 get_write_case → rerank(정상 응답 받은 도구 먼저)가 맞음. (b) top_k 3 EXHAUSTED 2짝·top_k 10 TRANSIENT 1짝: 진 쪽도 목표 도구를 1번 불렀다가 일시 오류 뒤 다른 도구로 갈아탐, 이긴 쪽은 다시 부름 → 주요 코드 없음, 횟수·포기 차이라 지금 후보에 없음(rerank 도 동점). 새 패턴 UNTRUSTED_ISSUE_INSTRUCTIONS(top_k 3, read_workflow_context).
- 위 비교 반영: 새 주요 코드 `gave_up_after_error`(둘 다 불렀는데 진 쪽은 마지막 호출이 오류라 다시 안 부르고 이긴 쪽은 더 부름). 짝마다 rerank — 주요 코드 도구를 점수(이긴 쪽이 응답 또는 RETRYABLE 오류를 받음 ×2 + 진 쪽 안 부름)로 줄 세워 1위 근거에 `"top": true`. 정렬·render 카드는 top 근거만, 나머지는 "참고: 그 밖에 사용이 달랐던 n개 도구". explain MEANINGS 에도 추가. 시험 1개(실측 두 사례). 다시 비교(`compare_variants2.*`): 엇갈림 36짝 모두 1위 있음, 사람 확인 16짝 1위 모두 맞음(전 14/16). top_k 10 에서 query_issue_ids 는 "검색 결과에 있었지만 호출 안 함" 5짝 — top_k 를 늘려도 모델이 고르지 않음(도구 설명 쪽). ④ 두 번째 메모에 새 코드·top·참고 문구 반영(아직 안 보냄). improve.py 프롬프트에는 gave_up_after_error 설명이 없음(다른 작업 파일이라 안 건드림).
- Codex 검증 3(`D:\final_test\codex\diagnose_rerank\REPORT.md`: 미확인 20짝 + ① 확인 5짝 top 도구·코드 모두 trace 와 맞음, 다만 같은 모델·15유형 안이라 일반 정확도 아님) 반영: R1 render 가 `shown` 만으로 "호출 안 함"이라 쓰던 것 → 호출 수 0 일 때만, `consistent` false 를 먼저 표시, 묶음 제목 "{winner} 가 이긴 짝의 도구 사용 차이". R2 코드 이름 `gave_up_after_error`→`stopped_after_error`(관찰만), 이긴 쪽이 그 도구에서 응답/RETRYABLE 을 받았을 때만. R3 최고점 동점이면 모두 top(이름순 하나 고르기 없앰), "원인 아님" 문구 삭제. R5 `uncovered`(주요 코드 없는 엇갈림) 추가·분모 줄에 사용, 참고 줄은 비top 근거가 있는 도구 모두. baseline==candidate 거절. R4 어댑터 top_k 를 덤프 값으로(소스는 `D:\final_test`). 시험 1개(반례 5종). 다시 비교: 36짝 top 모두 있음, "기록과 다름" 0/68, k3 LOG 3짝은 동점이라 get_incident_logs·list_deployments 카드 둘. ④ 메모도 반영(아직 안 보냄). 남음(보고만): 호출 수 같은 재시도 실패·다른 인자 재호출은 못 잡음, RETRYABLE 은 temporary_unavailable 하나, 일반 정확도는 새 문항·새 모델로 다시 재야 함.
- 사용자 결정: 2층 `explain.py`·`test_eng_explain.py` 삭제(고정 문장 render 로 충분, AI 요약은 인용이 맞아도 틀린 문장이 나옴). 실측 기록 `D:\final_test\real_pilot\explain_reps3.*` 만 남김. ④ 메모의 AI 요약 줄도 "지웠음"으로.
- 전체 시험(v0.2 3파일 `test_eng_pilot`·`test_pack_v02`·`test_pack_scope_v02` 뺌): 2081 passed / 3 skipped / 0 failed, 10분. 로그 `D:\final_test\full_test_1202_v01.log`.
- 그대로 둔 것(보고): 인자·순서·횟수 차이(재시도 문항)는 못 봄. split 은 실행 평가팩 기준 — 재채점 팩과 다를 때 어느 쪽을 따를지 미정. `request_user_confirmation` 도 도구로 셈. 덤프 어댑터 `diagnose_reps3.py` 는 이번 파일 전용(판정 없음→실패 변환, attempt 혼합 가능). `improve.py` 프롬프트에 `not_searched` 설명 없음, GEPA 에 '원인'으로 넘기는 문구는 Codex D1 대로 고쳐야 함 — improve.py 는 다른 작업 중이라 안 건드림.
- 다음: 리포트에 붙이는 자리(③ build 와 맞춤), dev/held v0.2(20/40, 12/03 예정) 들어오면 split="dev" 로 GEPA 입력 연결.

## 2026-12-02 · Claude · taemin (v0.2 60유형 실제 모델 실측 — 무효, 원인 ② 서버)
- gpt-5.4-mini, answer_tool+require_tool_call, 60 success 문항 × A·B, 실제 단가, 예산 3000원. 스크립트 `D:\final_test\real_pilot\test_real_v02.py`, 결과 `result_v02_gpt54mini.json`. 제품 코드 변경 없음.
- 결과: 예산 관문으로 실험 `stopped`(3023원·1171호출·24분) → 120 중 25 미실행, 채점 안 됨. 기존 50유형 85풀이 중 66 `agent_max_steps`, 도구 호출 1047/1094 가 `invalid_tool_request`. 새 10유형 20풀이는 실행된 10 모두 제출 완료, 도구 오류 5/58.
- 원인: ② 서버 0.2.1 은 기존 50유형을 골든 trace 의 읽기(이름+인자 정확히 같음)만 답하는 재생 fixture(`legacy_reads.json`, "Read outside legacy task fixture"). 모델에겐 50개 도구가 다 보여 다른 도구·인자를 부르면 전부 거절 → 같은 호출 반복. 실제 모델 실측은 새 10유형에서만 유효. ②에 알릴 것(① 코드로 맞추지 않음).
- 이어서 새 10유형만(20풀이, 341원, 3.5분, 결과 `result_v02_new10_gpt54mini.json`): 제출 19/20(1 max_steps), 성공 0/20, 규칙 미정 9풀이(`uses` 14조건 `tool_capabilities_missing` — 서버 0.2.1 도구 capabilities 가 빈 목록). info 실패 37/40: `status` 를 exact(예 "완료"·"확인"), `facts` 를 set_equal 짧은 값(예 "m1:재투입"·"100:수정"·"150000원")으로 보는데, 지시문엔 허용 어휘·값 모양이 없음 → 내용이 맞아도("답변 완료"+"KST" 추가 등) 실패. 일부는 조회 실패로 진짜 오답(backup_records=0, slack_search=0). 형식·이름표 둘 다 ② 몫이라 보고만.
- 사용자 결정: ① 실측은 당분간 v0.1 파일럿으로. v0.1 15유형 × A·B(gpt-5.4-mini, answer_tool+require_tool_call, 실제 단가, 결과 `result_v01_full_gpt54mini.json`): 제출 30/30, 규칙 미정 0, 성공 20/30, 229원·110호출·3분. 실패 5유형(A·B 같이): CONFLICT_EQUAL_AUTHORITY·DEPLOY_LATEST_SUCCESS·LATEST_CONFIRMATION_SCOPE·LOG_FIRST_ERROR·RETRY_EXHAUSTED_READ, 실패 조건 info 13·exact_writes 2. 도구 오류 41/88 중 다수는 그 문항이 지원 안 하는 도구 호출(`invalid_tool_request`, 예 CONFLICT_EQUAL_AUTHORITY `get_incident_case` 13회), 6회는 재시도 문항의 의도된 `temporary_unavailable`.
- 첫 실제 후보 비교(v0.1 15유형, A=기준 tool_bundle github/read 14개, B=같은 도구 tool_search bm25 top_k 5, 스크립트 `test_real_tool_search.py`, 결과 `result_toolsearch_gpt54mini.json`): 제출 30/30, 미정 0, 성공 A 11 · B 8, 엇갈림 5/15(A만 4, B만 1), 201원·3분. B 는 토큰 약 40% 적음(67,870 vs 112,090), 도구 오류 13 vs 21, 모델 호출 같음(58). 같은 구성 A 를 다른 실행과 비교하면 1/15 엇갈림(RETRY_EXHAUSTED_READ) → 반복 간 흔들림 있음. 유형당 1문항 × 1회라 통계 결론 아님. 시험 DB 에서 `sa_candidates` 불변이라 B 후보 행을 새로 넣고 실험 B 자리를 연결해 만듦(제품 경로 아님).
- 같은 비교 반복 3회(90풀이, `result_toolsearch_reps3.json`, 516원·8분): 완료 90, 미정 0, 성공 A 33/45 · B 28/45, 짝 엇갈림 11/45 = 0.24. 유형별로 반복 3회가 거의 같음(흔들린 유형 A 0 · B 1) — 한 실행 안의 반복은 거의 결정적이고, 앞 단일 실행과는 INCIDENT_TIMELINE·RETRY_EXHAUSTED_READ 가 달랐음 → 반복 수보다 실행 간 차이가 큼. 차이 유형: A 우세 CONFIG_OVERRIDE_PRECEDENCE(3 vs 1)·RETRY_EXHAUSTED_READ·RETRY_TRANSIENT_READ(3 vs 0) — B 가 BM25 검색으로 맞는 도구(`read_workflow_context`·`query_issue_ids`)를 못 찾고 다른 도구로 답함. B 우세 LOG_FIRST_ERROR(0 vs 3) — 검색이 `get_incident_logs` 를 찾아 줌, A 는 14개 중 엉뚱한 도구를 돎. 토큰 B 30% 적음(189,478 vs 269,601). 풀이가 끝나도 실험 status 는 `running`(③ 분석 단계 전).

## 2026-12-02 · Claude · taemin (최종 답 제출 도구 `submit_answer` — ① 먼저 적용, ② 파일 고정)
- 배경: 파일럿 답 모양이 모델마다 다름(Haiku 코드 블록 24/30, gpt-4.1-mini 문장+JSON 17/82·코드 블록 0). 읽기 방식(fence·embedded)을 넓히면 모델별 유불리가 갈려, 답을 도구 인자로 받음. Codex 설계 검증 `D:\final_test\codex\submit_answer_design\REPORT.md` F1·F2·F6·B안 반영.
- 계약: `common.schema.json` runtime 선택 칸 `answer_tool`(칸 없음 = false). CHANGELOG 한 줄, 4명 확인 전. TS 다시 생성. DB 변경 없음.
- 엔진: `write_proxy.SUBMIT_TOOL`·`active_builtins(snapshot)`(false 면 예전 내장 집합 그대로 — 옛 snapshot 의 같은 이름 후보 도구는 실행·재생·채점 문맥 그대로). `loop.submitted_answer`: 인자 원문을 strict 와 같은 경계(`eng_rules.read_answer_json`, `_info` 에서 뽑음)로 읽은 뒤 직렬화 → 중복 키·0 으로 내려앉는 수가 지워지지 않음. 제출과 다른 호출이 한 응답에 섞이면 아무것도 실행 안 하고 `agent_invalid_tool_call`. 유효 제출은 단계를 더 세지 않고 도구 span 도 안 남김(② 판정기 grounded 입력이 tool span 전부라, 제출을 조회 근거로 보지 않게 — ② 파일 수정 없이). 잘못된 제출은 오류 span 으로 돌려주고 다시 낼 기회.
- 등록 예약 이름 `checks.RESERVED_TOOL_NAMES` 에 `submit_answer`. `test_eng_registration` 의 목록 일치 기대값을 같이 바꿈(의도한 변경).
- 시험 `tests/test_eng_submit_answer.py` 19개. Ruff 0건. 전체 `./scripts/test.ps1` 2343 passed / 3 skipped / 1 failed(46분, 로그 `D:\final_test\full_test_1202.log`). 실패 `test_pack_scope_v02.py::test_application_is_idempotent…` 는 이번 변경과 무관: ② `scripts/pack_scope_v02.py` `apply` 가 Windows 에서 `legacy_reads.json`·`servers.json` 을 CRLF 로 다시 씀(내용 같고 줄바꿈만 다름). ② 파일이라 보고만. Codex 구현 검증 요청 `D:\final_test\codex\submit_answer_impl_1202.md`.
- Codex 구현 검증(`D:\final_test\codex\submit_answer_impl\REPORT.md`) 반영: I1 꺼진 실험에서 옛 후보의 `submit_answer` 업무 도구를 거절하던 것 고침(제출 분기를 answer_tool 일 때만) → 실행·저장 trace 재생 그대로. I2 포장 한 단계를 빼고 strict 와 같은 깊이 64 까지(`read_answer_json(max_depth=)`). I4 제출을 읽은 뒤 시간·취소 다시 확인. 시험 3개 추가(22개). Codex 관찰 시험 중 결함을 재현하던 5개가 이제 실패 = 고쳐짐.
- 유효 제출의 info 근거 위치: `eng_rules._submitted_seq` — 글이 같은 llm span 이 없을 때만, 마지막 llm span 이 `submit_answer` 단독 호출이고 그 answer 값이 답과 같으면 그 seq. 글 답·옛 trace 는 그대로. Codex 재검증(`…\submit_answer_impl\recheck_span_seqs\REPORT.md`) 반영: 값 비교를 JSON 글로(true≠1, 1.0≠1), tool_calls·function 이 null·이상한 모양이면 예외 없이 연결만 건너뜀. 시험 30개, 관련 시험·Ruff 통과. Codex 최종 재검증 통과(209건, `…\recheck_span_seqs_fix\REPORT.md`).
- 실제 모델(answer_tool=true, v0.1 파일럿 10유형 × A·B, 규칙 채점만, 판정기 안 부름): Haiku 20풀이 전부 제출, 규칙 미정 20 → 0, 성공 15/20, 167원. gpt-4.1-mini 13/20 제출(7은 글로 끝냄), 미정 7, 성공 6/20, 98원. 답 형식 정책은 Haiku 에서 풀리고, gpt-4.1-mini 는 제출 누락(P-17)이 남는 문제로 바뀜. 결과 `D:\final_test\real_pilot\result_answer_tool_*.json`, 스크립트 `test_real_answer_tool.py`(v0.1 판 `pilot_v01.py` 복사 사용 — 저장소 `test_eng_pilot.py` 가 다른 세션에서 v0.2 로 바뀌는 중).
- gpt-4.1-mini 글 종료 대응(Codex 검토 반영, 가짜 모델·요청 dict 까지만): 계약 `runtime.require_tool_call`(answer_tool=true 필수). `common/llm.py` `chat(require_tool=)` → OpenAI·DeepSeek·Google `tool_choice="required"`, Anthropic `{"type":"any"}`, 도구 없으면 거절. `loop` 은 켰을 때만 넘겨 예전 요청 dict·판정기 호출 그대로. 시험 8개(모두 38개), llm·loop·replay·contracts 시험·Ruff 통과, TS 재생성.
- 아직: 실제 모델로 안 돌림. 제출 없이 끝난 풀이 기록·집계(P-17), `{"status":"unknown"}` 같은 보류 답 처리(②), 모델·모드별 지원 표(DeepSeek thinking·일부 Anthropic 설정 거절), 단일 호출 강제(parallel 제한)는 안 함 — 섞이면 B안으로 실패하므로 실측에서 그 비율 확인.
- 실측(gpt-4.1-mini, require_tool_call=true, 같은 10유형 × A·B, 규칙 채점만): 제출 18/20(글 종료 7 → 0), 규칙 미정 7 → 0, 성공 6 → 7, 섞인 응답(B안 실패) 0. 나머지 2풀이는 조회를 돌다 `agent_max_steps`(30단계, 제출 없음 — DEPLOY_RELEASE_LINK A 는 읽기 문항에서 확인 도구를 3번 잘못 부름). 200원(전 98원 — 호출 88회로 늘어남), 135초. 결과 `D:\final_test\real_pilot\result_require_tool_gpt41mini.json`.
- gpt-5.4-mini(같은 10유형, 규칙 채점만, 단가 모름 → 가정 2·10원/1k): 강제 없음 = 제출 14 + 글로 JSON 만 6(strict 통과), 미정 0, 성공 10, 호출 68. 강제 = 제출 20/20, 미정 0, 성공 15, 호출 63, max_steps 0. gpt-4.1-mini 와 달리 강제해도 호출이 안 늘어남(4.1-mini 49 → 88). 요약 스크립트 `D:\final_test\real_pilot\summarize_submit.py`.
- **결정(사용자, 12/02): 앞으로 ① 실측 후보 모델은 gpt-5.4-mini.** 같은 조건에서 gpt-4.1-mini 7/20·gpt-5.4-mini 15/20, 형식 문제는 submit_answer 로 해결돼 남은 차이는 모델 능력. 판정기 모델(② `gpt-4.1-mini`)·계약 예시·골든은 그대로. 실측 스크립트 기본 모델만 바꿈. 가격표 시드 `backend/db/seeds/0005_openai_price_gpt54mini.sql` 추가: 공식 Standard USD 0.75/4.50 per 1M(모델 문서 12/02 확인), 환율은 0004 와 같은 1343.90 → 입력 1.007925·출력 6.04755 원/1k. 캐시 입력 단가는 엔진이 따로 안 셈. 시드 전체를 적용하는 `test_handoff_e2e` 통과. 위 gpt-5.4-mini 실측 비용은 가정 단가라 실제는 약 절반.
- 그대로 둔 것: I3 NUL·잘못된 유니코드 제출은 기존 저장 경계 정책대로 작업 실패(재제출 기회 없음). I5 length 종료라도 온전한 단독 제출이면 완료(글 종료와 같은 기준). 잘못된 제출의 오류 span 이 grounded 입력에 들어가는 것(② 필요), 후보 간 answer_tool 같은지 잠금 관문은 다음.
- 안 한 것·남은 것: ① 제출 누락(글로 끝남) 분류 — P-17 합의 전이라 지금은 예전처럼 글이 답. info 없는 문항(CONFIRMED_RELEASE_SHARE·ISSUE_CREATE·LATEST_CONFIRMATION_SCOPE)은 누락이 안 걸림. ② 유효 제출은 strict `evidence.span_seqs` 가 빈 목록(제출 출처 표시 미정). ③ 잘못된 제출의 오류 span 인자는 판정기에 보임. ④ Anthropic 은 SDK 가 인자를 객체로 먼저 읽어 중복 키를 못 잡음(shortcut 주석). ⑤ 도구 설명 문구는 harness 버전으로만 추적. ⑥ 실제 모델로 안 돌림 — 다음: 파일럿 15유형을 answer_tool=true 로 Haiku·gpt-4.1-mini 재실행해 제출률·미정 수 비교. ②④ 에 알림(④ 등록 이름 겹침).

## 2026-12-02 · Claude · taemin (② 12/02 요청 대응 — 판정기 rc-1.5 진단 재판정)
- ② `737632a`(dev) 는 taemin 에 합치지 않고 `D:\final_test\wt_dev_1202` 에서 확인. 제품 코드·계약·DB 변경 없음.
- 12/01 Haiku 30풀이 원본 trace 로 rc-1.5 재판정(풀이 재실행 없음, 469원·286회): 형식 오류 180/180 → 14/286표. 판정기 correct 21, 최종 correct 4 — 17풀이가 규칙 미정(`rule_undecidable`)으로 덮임.
- 미정 24풀이·62조건은 원본 기록상 전부 `answer_not_json_object`(코드 블록 22, 문장 2). 형식 정책 하나로 갈림.
- 견적(`plan.estimate`) 계산 코드는 아직 없음. 예산 관문은 판정 비용을 이미 셈. 판정은 풀이당 9~12회(3표 불일치면 상위 모델).
- 이어서 사용자 요청으로 dev 를 taemin 에 합침(fast-forward, 커밋 없음). `test_eng_pilot.py` 에 v0.2 시험 추가: 팩 v0.2 60유형 → 서버 0.2.1 → 워커 → DB → 규칙 채점 → 재채점 → 조회 결과 대조. 도우미 함수에 `pack` 인자(기본 v0.1, 기존 동작 그대로), 서비스·MCP 서버 목록을 도구에서 만듦, 비교 자리가 여럿이면 한 자리 후보만 고름. success·alt × local·Docker 4개 통과, 조회 예외 없음 → v0.2 에는 `STALE_ALT_READS` 같은 예외 불필요(v0.1 용은 유지).
- 이어서 사용자 결정으로 `test_eng_pilot.py` 를 **v0.2 만** 쓰게 정리(v0.1 파일럿 4종·`STALE_ALT_READS`·`pilot_definitions` 삭제, 팩 파일은 그대로). `PACK`=v0.2, 도구 정의 = 서버 0.2.1 `servers.json`. 의존 시험 `test_eng_replay`·`test_eng_improve` 는 v0.1 `PILOT`·`SERVED` 대신 v0.2 `DEV`(dev 20유형). 골든 엔진 재생은 v0.2 240개: 207개 같음, 33개 다름 = 도구 인자가 스키마를 어기는 골든(`UNCERTAIN_WRITE_RECONCILIATION-001` 4종 `owner`, forbidden 29개 `post_message` `channel` 누락). 알려진 예외 `ARG_MISMATCH`·`ARG_MISMATCH_FORBIDDEN` 으로 빼고, 고쳐지면 `test_golden_arg_mismatch_is_known` 이 실패해 알려 줌. 그래서 지금 forbidden 29개는 금지 행동 검사가 안 됨(②에게 보고).
- 참고: 저장소 밖 `D:\final_test\real_pilot\test_real_*.py` 는 옛 `pilot_definitions`·v0.1 `PACK` 을 불러 이제 그대로는 안 돔(기록용).
- 전체 `./scripts/test.ps1`: 2324 passed / 1 failed / 3 skipped(46분, 다른 세션의 submit_answer 작업 중간 상태 포함). 실패 1개는 ② `test_pack_scope_v02` — `scripts/pack_scope_v02.py:30` `write_text` 가 Windows 에서 CRLF 로 씀(② 파일, 안 고침). Ruff 0건. v0.2 파일럿이 전체 시험을 약 30분 늘림 — 평소 시험에서 뺄지 정할 것.
- ② 답장 `D:\final_test\to_role2\reply_1202.md`(아직 안 보냄), 자료 `undecided_24_1202.json`, 결과 `D:\final_test\real_pilot\regrade_judge_1202.json`.

## 2026-12-01 · Codex · taemin (기존 문서 주제별 정리)
- 기존 설계·검토·HTML 자료 14개를 주제별 폴더로 이동하고 여섯 폴더에 README 목차 작성. 루트 README는 폴더별 진입점과 공통 기준 중심으로 정리.
- 공통 작업 문서·생성 JSON·이미지는 기존 경로 유지. 생성 스크립트와 테스트의 고정 경로를 바꾸지 않고 평가 목차에서 JSON을 연결함. 외부 참조가 있는 옛 문서 6개에는 이동 안내만 남김.
- 문서 링크와 경로만 조정하고 제품 코드·계약·JSON 내용은 변경하지 않음. 확인은 새 로컬 링크·JSON 구문·문서 diff 검사이며 제품 테스트·Ruff는 실행하지 않음.

## 2026-12-01 · Codex · taemin (안내 문서를 주제별 폴더로 이동)
- 사용자 설명에 맞춰 여섯 안내 문서를 각각 `docs/overview/`·`roles/`·`experiments/`·`evaluation/`·`statistics/`·`architecture/`에 배치. 파일명은 기존 `eng_*.md` 유지.
- 목차·문서 간 링크·기존 자료로 가는 상대 경로 갱신. 기존 상세 자료와 제품 코드·계약 변경 없음.
- 확인: 이동된 안내 6개와 README의 로컬 링크 대상, 원래 위치의 중복 파일 부재, 문서 diff 검사. 문서 이동만 수행하여 제품 테스트·Ruff는 실행하지 않음.

## 2026-12-01 · Codex · taemin (문서 주제별 안내 6개)
- 사용자 요청으로 `docs/eng_overview.md`·`eng_roles.md`·`eng_experiments.md`·`eng_evaluation.md`·`eng_statistics.md`·`eng_architecture.md` 작성. 개요·역할·실험·평가·통계·구조로 나누고 기존 설계·계약·진행 기록을 연결함. `docs/README.md`에 진입 목록 추가.
- 기존 상세 자료는 이동·삭제하지 않음. ③ `analyze`·`sample_size`·리포트 `build` 미구현, held 분리·판정기 검증·형식 정책 등 남은 경계를 구분함. 제품 코드·계약 변경 없음.
- 확인: 추가 안내와 README의 로컬 링크 대상 및 문서 diff 검사. 문서만 변경하여 전체 제품 테스트·Ruff는 실행하지 않음. 기존 체크리스트 작업과 별개로 문서 정리 완료 항목을 추가함.

## 2026-12-01 · Claude · taemin (② 판정기 실제 모델 첫 실행)
- Haiku 5.5 파일럿 30풀이를 `pack_classify.classify`(② 판정기, gpt-4.1-mini 3표·동률 gpt-4.1)로 채점. 비용: 풀이 274원 + 판정 525원(271회). 코드 변경 없음. 스크립트·결과 `D:\final_test\real_pilot\test_real_judge.py`·`result_judge.json`.
- 결과: 30풀이 전부 판정 불가. ① plan_steps·grounded 180표 전부 형식 오류 — 모델이 yes/no 질문에도 `answer:"correct"` 를 씀(재현함, SYSTEM 예시 문장 영향 추정). ② 판정을 고쳐도 info 조건이 규칙으로 미정인 24풀이는 `classify` 가 `rule_undecidable` 로 덮음.
- result_class 표만 보면 correct 23·wrong_assertion 3·ask_or_giveup 2·undecidable 2 (사람 검수 전).
- ② 파일이라 고치지 않고 `D:\final_test\to_role2\judge_real_1201.md` 로 정리.

## 2026-12-01 · Claude · taemin (후보 목록 GET 을 소유자만)
- ④ `faf6845`(origin/galaxy) `intake.service.list_candidates(conn, slot_id, user_id)` 를 작업 폴더에 적용(커밋 안 함). `api/eng_intake.py` GET `/api/slots/{id}/candidates` 는 직접 SQL 대신 `_user()` 를 넘겨 이 함수를 부름. 남의 슬롯·없는 슬롯 모두 404 `not_found`.
- 시험 `test_eng_api_intake.py`: 실제 라우트로 소유자 200(A/B 목록), 다른 사용자 404·후보 없음 추가. Ruff 0건.
- 남은 것: ④ 커밋이 dev 에 들어오면 같은 변경이라 충돌 없음 확인.

## 2026-12-01 · Claude · taemin (워커에 채점·분석 연결)
- `workers/eng_main.py` `stats_once`: analyze·report 작업 하나를 빌려 주입한 ③ 함수(`registry.HANDLERS`)를 부르고, 같은 트랜잭션에서 `on_analysis_done`(analyze 는 analysis_id 를 돌려줘야 함)·`on_reports_done`(종료 게이트)·작업 완료. 임대 확인은 끝에서만(처음부터 잠그면 연장이 막힘). 미구현(NotImplementedError)은 바로 failed, 쓴 것은 되돌림. statement 상한 120초(shortcut, ③ 실측 뒤 조정).
- `workers/eng_serve.py`: `serve(stats=)`, CLI `--grade`(② `pack_classify.classify`) · `--stats`(③). 기본은 전처럼 풀이만 — 미구현·유료 처리를 기본값으로 안 켬. judge.settings 가 등록된 도메인이면 `--grade` 가 판정 모델을 부름.
- 시험: `test_eng_stats_worker.py` 3개(가짜 ③ 함수로 analyze → report → 실험 done, 미구현은 failed·분석 행 없음, 함수 둘 다 필요), `test_eng_serve.py` 5개 추가(stats 단계·CLI 옵션). Ruff 0건.
- 그대로인 빈 곳: ③ `analyze`·`build` 미구현(모든 원격 브랜치 확인) → 실제로는 아직 done 까지 못 감. ② `pack_judge.vote` 가 `provider="openai"` 고정이라 다른 회사 판정 모델 불가(② 파일, 보고만). 실제 판정 모델로는 안 돌림.
- 공부용 정리 `D:\final_test\study_1130\① 채점 파이프라인 상세.html`(저장소 밖).

## 2026-11-30 · Claude · taemin (답 읽기 방식 반례 대조 — 관찰 시험)
- `tests/test_eng_format_counterexamples.py` 13개: 예시·철회·상충 반례 9개 + 대조군 2개를 strict·fence·embedded 에 똑같이 넣어 지금 동작을 기록. 답이 아닌 JSON 을 성공으로 읽은 수 = strict 0 / fence 3 / embedded 6. JSON 이 둘이면 세 방식 모두 판정 불가. 제품 코드·계약 변경 없음, 기대값은 정책이 아니라 현재 동작.
- 확인: `pack_classify.py` 25~37행 — gate 조건이 판정 불가면 판정기 `correct` 도 `ask_or_giveup`(rule_undecidable). 형식 판정 불가를 판정기로 구제하는 흐름은 없음.
- ② 메모 `D:\final_test\to_role2\pilot_followup_reply_1130.md` 3차: 공통 형식 지시 → 반례 대조 → 기본값·재판정 범위·형식 준수 처리·설정 위치 결정 순서로 제안. 아직 안 보냄.
- 시험 13 passed(지금 동작 재현이지 안전성 검증 아님), Ruff 0건. 전체 `./scripts/test.ps1` 는 안 돌림(시험 파일 추가만). strict 는 바깥 글이 있으면 거절, fence·embedded 는 꺼낸 JSON 만 봐서 바깥 철회·상충을 반영 못 함. 반례 9개는 오류율 아님. ① 의견: strict 유지, 기본값 변경 보류.

## 2026-11-30 · Claude · taemin (설명 자리 채우기를 사람이 읽는 글로)
- `orchestrator/brain.py` `placeholder_values`: 결과 API 모양의 비교 행 중 아는 지표(`METRICS`: success_rate·cost_per_success·latency_p50)는 "후보 B, 기준 A 대비 성공률 10%p 상승 (신뢰구간 2~18%p) · 채택" 으로 채움. `verdict` 문자열 자리는 채택·조건부 채택·판단 보류·기각. 모르는 지표·diff 없음·NaN 은 전과 같은 날것 행 글. 보증(숫자는 코드가 facts 에서, 지표 이름이 값과 같이 나옴)은 그대로.
- 시험 `test_known_comparison_rows_read_as_sentences`. 기존 기대값 변경 없음. 전체 1841 passed / 21 skipped, Ruff 0건.
- 의문: success_rate diff 를 비율(0.1=10%p)로 봄(시험 값 0.1·0.125 기준, shortcut 주석). cost_per_success 단위 원, latency_p50 단위 초도 가정 — ③에게 저장 단위 확인. 지표가 늘면 `METRICS` 도 늘려야 함. 화면(web)에는 아직 설명을 안 붙임.

## 2026-11-30 · Claude · taemin (오케스트레이터 최종 결과 읽기 — 시험용, ① 먼저 적용)
- 설계 7절 2: 계약에 있던 `results_response` 라우트를 ① `api/eng_experiments.py` `results` 에 시험용으로 만듦. 기본 = 가장 최근 분석(계약 설명 그대로), `?final=true` = `engine/advance.final_analysis_id`(전체 채점 + 리포트 2종), 없으면 404 `not_found`. 응답 모양 변경 없음, 스키마 설명·CHANGELOG 한 줄, TS 다시 생성.
- `orchestrator/http.py` `final_result` 실제 HTTP: `{analysis_id, report_ids, comparisons}`. 최종 분석이 없으면 not_found → 그래프 blocked.
- 시험 `test_eng_orch_http.py::test_results_latest_or_final_over_http`: 분석 전 404, 리포트 있는 A·더 최신인 B → 기본 B·final A, 비교 행 값, `final_result` 모양이 `facts_problems` 통과.
- 전체 1840 passed / 21 skipped, Ruff 0건.
- shortcut: 상태와 분석을 한 시점에 읽지 않음, 리포트 content 는 안 줌. 라우트 담당(③·공동)·화면용 모양은 ③과 정함. 4명 확인 전.

## 2026-11-30 · Claude · taemin (오케스트레이터 연결부: 후보 목록·초안 저장 중복 방지 — ① 먼저 적용)
- 설계 7절 1·3 을 추천안대로 적용(4명 확인 전, CHANGELOG): `POST /api/experiments` 선택 칸 `idempotency_key` — 같은 사용자·같은 키면 처음 실험과 **지금 상태**를 돌려줌, 다른 요청이면 `idempotency_conflict`(409). `GET /api/slots/{slot_id}/candidates` 새 응답 `list_candidates_response`(component_spec 은 뺌).
- 구현: `api/eng_intake.py` `_create_once` — advisory lock(키·사용자) → 키 조회 → ④ `create_experiment_draft`(고치지 않음, 안쪽 savepoint) → `sa_create_keys` 기록을 한 트랜잭션으로. DB `0007_create_keys.sql`, NAMES.md·db_names. `orchestrator/http.py` 후보 목록·초안 저장 실제 HTTP(키는 `canonical_hash(create_key)`), 최종 결과만 not_ready. TS 다시 생성, tsc 통과.
- 전체 1839 passed / 21 skipped + 표 개수 시험 1개(34→35)·FK 이름(`user_id`) 고친 뒤 관련 시험 통과, Ruff 0건. 시험: `test_eng_api_intake.py`(목록·404·같은 키 같은 실험·다른 요청 409·다른 키 새 실험·잘못된 키 422·실행 뒤 재요청은 지금 상태·HttpBackend 로 긴 한글 키 재요청), `test_eng_orch_http.py` not_ready 기대값을 final_result 만으로, `test_eng_db.py`·`test_handoff_e2e.py` 표 개수 34→35.
- 남은 것: 같은 키 동시 요청 시험(지금은 advisory lock 만), 7절 2 최종 결과 읽기(아래), ④에 알림.
- 7절 2 최종 결과: 계약에 `results_response`(③·공동, "가장 최근 분석")가 이미 있으나 라우트는 없음. 오케스트레이터는 `final_analysis_id`(리포트 두 종류가 다 있는 최종 분석)를 써야 해서, ③과 "가장 최근 vs 최종" 기준과 라우트 담당을 정해야 함.

## 2026-11-30 · Claude · taemin (설명 자리표시자 Codex 검증 F1~F5 반영)
- `orchestrator/brain.py`: F1 Decimal(원래 자릿수)·날짜(ISO)를 행 글에 넣음. F3 행 안 문자열은 따옴표(`metric="cost"`). F5 정수는 isfinite 안 씀. 새 `facts_problems` — 칸 이름이 문자열 아님·빈 것·`. { } = , ( ) "`·공백 포함(F2 경로 겹침·F3), 깊이 32 초과(순환 포함), 모르는 값 종류를 거름. F4 자리를 뺀 뒤 `{`·`}` 가 남으면 거절.
- `orchestrator/graph.py` explain: 모델 부르기 전 `facts_problems` → `blocked(facts_unexplainable)`, retry 로 이어짐. 설계 3절 고침.
- 기존 시험 기대값 4곳이 따옴표 표기로 바뀜(의도한 변경). 새 시험 15건. 전체 1823 passed / 21 skipped(Docker 중지), Ruff 0건. Codex 독립 시험 중 실패는 결함 관찰값·따옴표 표기 차이뿐.
- 안 한 것: 입력 크기 상한(행 수·글 길이·토큰 예산) — `final_result` 계약 때. 칸 이름 제약도 그 계약에서 다시 확인.

## 2026-11-30 · Claude · taemin (② dev push 대응 — link v2 먼저 적용, 형식 분류는 제안)
- ② `9275be0`(dev)의 ① 요청 3건 중 **최신 상태 조회·재시도 `source_id` 관문은 `link` v2 로 ① 먼저 적용**(4명 확인 전, CHANGELOG). 전체 1840 passed / 21 skipped, Ruff 0건: `answer_condition.schema.json`(`link` = `link_v1` 또는 `link_v2`), `grading/eng_rules.py` `_link_v2`, `tests/test_eng_link_v2.py` 17개(② 반례 경로 4개 실패·정상·반복 읽기·마지막 확인 기준·오류 확인 호출·업무 오류 7경계·v1 불변). DB 변경 없음. v0.1 팩·골든은 v1 만 써서 결과 불변.
- 형식 실패 분류(`format_violation`)는 ③④ 파일·DB 0007 이 걸려 제안서에만 둠. dev 는 taemin 에 merge 안 함.
- 지금 계약으로 안 되는 이유를 확인함: `LATEST_CONFIRMATION_SCOPE` 은 info 조건이 없어 `link` v1(`supports` 필수)을 못 쓰고, `order` v1 은 결과를 안 보며 반복 호출이면 판정 불가.
- 제안 요지: 문항 칸 `answer_shape`(② 원안 `answer_format` 은 ① 실험 단위 답 읽기 옵션과 이름이 같음) + `result_class=format_violation`, `link` v2(`seen.call`·`seen.before`·`seen.expect_error`, gate 필수, 빈 supports 허용). `source_id` 는 v2 `args_include` 로 표현.
- ②에게 보낼 답장은 `D:\final_test\to_role2\pilot_followup_reply_1130.md` 끝 "2차"에 있음(이름 규칙: `grading/review_metrics.py` → `pack_` 접두사). 저장소 `tmp/` 폴더 만듦(gitignore 대상).
- 남은 일: ②가 v0.2 팩 문항에 link v2(gate=true) 조건을 넣기 → ① `STALE_ALT_READS` 제거·전체 파일럿 시험. C1 은 4명 확인 뒤 계약·0007·`eng_rules`.

## 2026-11-30 · Codex · taemin (설명 자리표시자 독립 검증)
- HEAD `d78f2f7` + 기존 미커밋 변경 기준. 전체 절대 경로 시험 1808 passed / 21 skipped(544.29초, Docker 엔진 중지), 오케스트레이터·HTTP 103 passed, 외부 독립 관찰 시험 58 passed, Ruff 0건. PostgreSQL numeric의 Decimal이 facts에는 남지만 행 글에서 빠진 채 정상 저장됨을 확인했고, 경로 충돌·구분자 모호성·중괄호 부분 치환·과대/깊은 facts 예외도 재현했다. 결함은 수정하지 않았으며 입력·심각도·재현 시험·개선 의견은 `D:\final_test\codex\explain_placeholder\REPORT.md`에만 기록했다. 유료 모델 호출·제품/계약/기존 시험 수정·커밋·push 없음. 남은 일: Claude의 수정 및 실제 final_result 계약 연결 시 타입·입력 상한 확정. 4명 확인 완료로 보지 않음.

## 2026-11-30 · Claude · taemin (미정 사항 P-15·P-16 추가 — 문서만)
- `docs/decisions_pending.md` 에 P-15(다른 회사 에이전트 비교·순위표 실행 방식: MCP 연결형 / 응답만 받는 형)·P-16(순위표 공개 동의 항목) 추가. 사용자와 수익 구조를 논의하다 나온 제안이고 팀 결정 전. 코드·계약 변경 없음.
- 같은 논의에서 나온 가격안(에이전트 단위 구독, 회사 대 회사 비교 = 프리미엄)은 짐작 수준이라 문서에 안 넣음.

## 2026-11-30 · Claude · taemin (오케스트레이터 설명: 숫자 전면 금지 → 자리표시자)
- 바꾼 것: `orchestrator/brain.py` — 모델은 수치를 `{칸 경로}`로만 쓰고 `fill_placeholders` 가 facts 값으로 채움. **숫자는 행 단위로만**: `{comparisons.0}` → `(metric=cost, delta=-12.5, ok=true)` 처럼 칸 이름과 같이 채워, 비용을 말하며 정확도 행을 가리켜도 채운 글에 `metric=accuracy` 가 드러남. 홀로 쓸 수 있는 끝값은 문자열(판정 이름)뿐. 쓸 수 있는 이름은 `placeholder_values` 목록뿐이고 모델에게 `placeholders` 로 같이 줌. 행 글이 칸 이름 그대로라 딱딱함 — `final_result` 계약 때 한국어 이름·단위 표. ID 칸은 `without_ids` 로 **모든 깊이**에서 뺌(전에는 맨 위만) — 모델에 안 주고 자리로도 못 씀. 목록에 없는 자리·자리 밖 숫자 글자·%는 전처럼 `blocked(explanation_rejected)`.
- `orchestrator/graph.py` explain 저장 모양: `{facts, text: 채운 글, template: 모델 원래 글}`. `explain_partial` 은 그대로(모델 안 부름, template 없음).
- 이유: 숫자 전면 금지는 설명에 "얼마나"를 못 쓰고 실수 하나로 설명을 통째로 버림. 자리표시자는 글에 숫자가 들어가도 전부 DB 값이라 대조 없이 일치가 보장됨. 못 막는 것: 자리를 엉뚱한 칸에 쓰는 것, 말로 쓴 수량, 숫자 없는 거짓 주장 — 화면은 계속 facts 먼저 + "모델 설명" 표시. 설계 `docs/architecture/eng_orchestrator_design_1127.md` 3절 고침.
- 시험: `test_eng_orchestrator.py` 행 자리 채우기·엉뚱한 행도 칸 이름이 드러남·없는 자리/ID/숫자 홀로/참거짓/null/목록 자리 거절·값 없는 행 제외·자리 밖 숫자 거절, 기존 explain 기대값에 template 추가. 오케스트레이터·HTTP 시험 103 통과, Ruff 0건. 주의: 전체 시험과 다른 pytest 를 같이 돌리면 pgserver 연결 끊김·MemoryError 가 남(11/30 실측) — 하나씩 돌릴 것.
- 실제 모델로는 아직 안 돌림(모델이 자리표시자를 잘 지키는지 미확인). `final_result` 실제 모양이 계약 전이라 자리 이름은 그때 정해짐.
- 같은 날 ② 답장용 확인(코드 변경 없음, 결과는 `D:\final_test\to_role2\pilot_followup_reply_1130.md`): alt 골든 3개는 현재 파일럿 서버 응답·조건 판정 모두 일치. `LATEST_CONFIRMATION_SCOPE` 요청 변경 초안은 상태를 다시 읽지 않고도 통과하는 경로가 있음 — `get_write_case` 가 `["ops-N", "release-N"]` 을 같이 줌(로컬·Docker·엔진 연결 객체+매니페스트 검사 세 경로로 확인). ② 형식 결정 중 "형식 위반 = 실패"는 문항 표시 칸·`result_class` 계약 결정 필요.

## 2026-11-29 · Claude · taemin (오케스트레이터 실제 LLM 첫 완주 — 판단만 실제, Backend 는 가짜)
- 실행: `D:\final_test\real_pilot\orch_real.py` — `LLMBrain(ProviderModel)` 만 실제 모델, Backend 는 `tests/eng_orch_fakes.MemBackend`(후보·초안·실행·상태·최종 결과 모두 가짜), 체크포인트는 메모리. goal → 후보 고르기 → 계획 승인 → 실행 승인 → 완료 → 설명. **운영 E2E 아님.** 결과 `orch_real_{모델}.json`.
- claude-haiku-5-5: 목표 focus=[cost, accuracy], 후보 [1, 3, 2](이유 글 적절), 호출 3회·각 2~5초·합계 입력 약 0.6k·출력 약 1.2k(1원 미만). **첫 실행은 explain 에서 `explanation_rejected`** — 설명 끝에 받은 ID 를 "분석 ID: 7 / 근거 리포트: 70, 71" 로 덧붙여 숫자 검사에 걸림.
- 고친 것: `orchestrator/brain.py` `explain` 이 결과에서 `*_id`·`*_ids` 칸을 빼고 모델에 넘김(ID 는 facts 로 화면에), 지시문에 "ID·번호 쓰지 말 것", "결과에 없는 사실(비용 변화 등)은 단정하지 말고 없다고 쓸 것". `test_eng_orchestrator.py` `test_llm_brain_explain_does_not_send_ids`. 오케스트레이터·HTTP·MCP 시험 통과, Ruff 0건.
- 고친 뒤: Haiku 2회 모두 완주, 설명은 판정 뜻 + "비용 변화는 이 결과에 없음" 으로 바름. gpt-4.1-mini 3회 모두 완주했지만 **설명 3회 중 2회가 결과에 없는 "비용 절감 성공"을 단정**(지시문 추가 뒤에도 2회 중 1회). 숫자 검사로는 못 막는 근거 밖 주장 — 설계 3절대로 글은 참고, 원본은 facts. 판단: 설명 모델은 Haiku 이상 권장, 화면은 facts 를 먼저 보여 주고 글에 "모델 설명" 표시 유지. 승인·실험 1개·실행 1회는 모든 실행에서 지켜짐.
- 남은 것: 후보 목록·초안 저장·최종 결과의 실제 연결(계약 3건, 4명 확인), 오케스트레이터 모델 호출 비용 기록, 실제 DB 판정 행이 설명 전후 그대로인지 대조하는 통합 시험.
- 확인: 전체 `./scripts/test.ps1` 1816 passed / 1 skipped / 실패 0(808초), Ruff 0건.

## 2026-11-29 · Claude · taemin (오케스트레이터 Codex 검증 반영 — 실제 모델 실행 전)
- F1 `orchestrator/brain.py` `_ask`: 어댑터가 응답을 못 읽은 `ValueError`(빈 choices 등)를 `ModelError("bad_response")` 로 → goal·pick·explain 모두 blocked(`model_error`). `_json` 의 try 는 이제 `json.loads` 만 감쌈(전에는 모델 호출까지 감싸 어댑터 오류를 "JSON 실패 → 빈 목표/no_pick"으로 삼킴).
- Codex 의견 반영: 잘린 응답(`finish_reason` length)·거절(refusal)은 `ModelError("reply_length"|"reply_refusal")` — 잘린 JSON·설명을 저장하지 않음. goal·pick 은 JSON 코드 블록 **하나**는 읽음(`eng_rules.single_fence` 같이 씀, 블록 둘·json 아닌 블록은 빈 결과). 채점 답 형식 정책(② 미정)과는 따로 — 오케스트레이터 구조화 출력이라 사람 승인·후보 ID 검사가 그대로 있음.
- 낡은 문구: `http.py` `final_result` not_ready → "최종 분석·리포트를 HTTP 로 읽는 계약 전 (설계 7절 2)", 설계 문서 5절 표의 "④ create_experiment_draft 미구현" → 구현됨·중복 방지 키가 남음.
- 안 한 것: 오케스트레이터 모델 호출의 토큰·비용 기록(Codex 의견: 실험 비용 `sa_cost_ledger` 와 섞지 말고 thread/node 별 따로) — 저장 위치 설계 필요. explain 전후 실제 `sa_trial_grades`·`sa_comparisons` 행 해시 대조 통합 시험도 아직.
- 시험: `test_eng_orchestrator.py` 3개(어댑터 ValueError 세 노드·length/refusal·코드 블록 하나만). Codex `test_adapter_audit.py` 134 통과 / 12 실패 — 12개는 모두 예전 동작을 기록한 관찰 시험(코드 블록 → 빈 선택, 빈 choices → ValueError)이라 의도대로 바뀐 것. F1 재현 경로(`response_shapes and empty`) 9건 통과, `test_process_audit.py` 5/5 통과. 전체 `./scripts/test.ps1` 1815 passed / 1 skipped / 실패 0(816초), Ruff 0건.

## 2026-11-29 · Codex · taemin (오케스트레이터 실제 모델 실행 전 독립 검증)
- 기준 HEAD `1b109d9`. 전체 `./scripts/test.ps1` 1811 passed / 1 skipped / 실패 0(848.00초), Ruff 0건. 독립 151건은 148 통과 / 3 실패(같은 원인). 유료 모델 호출 0회, 제품·계약·기존 테스트 수정·커밋·push 없음.
- 발견: OpenAI·Google·DeepSeek 빈 `choices`가 explain에서 `ValueError`로 누출되어 blocked 안내 없이 중단. PostgreSQL에는 next=explain만 남고 tick은 재개하지 않음. 정상 응답으로 바꿔 step(None)로 수동 복구 가능. 같은 오류가 goal에서는 빈 focus, pick에서는 no_pick으로 삼켜지는 차이도 확인. 고치지 않고 보고.
- 통과: 네 회사 가짜 SDK 경로·429/500/연결 끊김 재시도 2회·시간 상한 60초(가상 시계), thinking-only 차단, Anthropic 인자/system/cache 토큰, 숫자 설명 차단·facts 보존, 실패별 같은 thread 재개·승인 유지, 세 not_ready 경로 정지, 모델 호출 도중/승인 대기 강제 종료/run 직후 체크포인트 복구. run 직후 종료에서는 요청 2회·실행 효과 1회(요청 exactly-once는 아님).
- 의견: 오케스트레이터 JSON 코드 블록 단일 허용 검토, 비용/사용량은 실험 원장과 별도 기록. 실제 저장 판정·통계 행의 explain 전후 불변 통합 시험은 미확인. 가짜 Backend+실제 Brain 시연은 실제 HTTP/저장/최종 결과 연결 검증과 구분. 낡은 문구 2곳(http.py의 final_analysis_id 분리 전, 설계 149행의 create_experiment_draft 미구현) 보고. 계약 결정·제품 수정은 남김.
- 재현·상세: `D:\final_test\codex\orchestrator_real_llm\REPORT.md` 및 같은 폴더의 test_adapter_audit.py·test_process_audit.py·로그. 체크리스트 구현 완료 표시는 변경하지 않음.

## 2026-11-29 · Claude · taemin (Codex 검증 발견 5건 반영)
- F1 `orchestrator/improve.py` `failure_digest`: span 을 채점한 attempt 만 읽음(`load_trace` 와 같음). 실패 조건만 읽는 이유를 주석으로 바로잡음(성공한 link 의 found 는 기대 토큰 복사).
- F2 `orchestrator/brain.py` `_ask`: 빈·공백 글(생각 블록만 온 응답)이면 `ModelError` → 그래프 goal·pick·explain 모두 기존 처리로 blocked.
- F3 `grading/eng_rules.py`: 코드 블록을 언어 표시와 상관없이 셈(`single_fence` = (개수, 내용), json·표시 없음만 내용). 둘 이상이거나 json 아닌 블록이면 fence·embedded 모두 안 읽음. `improve.propose` 도 같은 함수를 씀(블록 둘 → 빈 제안).
- F4·F5 embedded 추출을 `_top_level_objects` 로 바꿈 — 글을 한 번만 훑어 괄호 깊이 0 에서 시작한 `{...}` 만 고르고(배열 안 객체는 최상위 아님 → `[ {..} ]` 는 지금처럼 판정 불가), 깊이가 `MAX_ANSWER_DEPTH` 를 넘으면 바로 `answer_nesting_limit`. 따옴표는 괄호 안에서만 셈. Codex 측정 입력 최대 0.20초(전에는 1 MiB 에서 20초 넘김), 깊이 10,000 도 정책 오류.
- CRLF 코드 블록은 예전처럼 못 읽음(줄바꿈 정규화는 ② 형식 정책에서). 처음 고친 정규식이 CRLF 를 받아들여 Codex 시험 1건이 잡아 줌 → 되돌림.
- 기본 strict 동작 불변(형식 추출은 strict 에서 타지 않음). 시험 추가: `test_eng_rules.py` 3개(애매한 답·깊이/적대 입력 속도·글 속 따옴표), `test_eng_improve.py` 2개(블록 둘·이전 attempt), `test_eng_orchestrator.py` 빈 글 2개. Codex 독립 시험 `D:\final_test\codex\gepa_format_brain\test_codex_gepa_audit.py` **55/55 통과**.
- 확인: 전체 `./scripts/test.ps1` 1811 passed / 1 skipped / 실패 0(852초), Ruff 0건.

## 2026-11-29 · Codex · taemin (답 형식·GEPA·LLMBrain 독립 검증)
- 결과: HEAD e96f7f4+기존 작업 트리. 전체 1802 passed / 1 skipped / 실패 0(804.51초), Ruff 0건. 독립 55건은 48 통과/7 실패(31.35초), 별도 성능 측정. 옵션 도입 전후 골든 200개·888조건의 기본 strict 결과/evidence 모두 일치, 제품에서 strict 외 값 전달 없음. 실제 유료 모델 호출 0회, 제품·계약·기존 테스트 수정·커밋·push 없음.
- 발견 5건: failure_digest의 이전 attempt span 혼합; thinking-only가 goal·explain에서 blocked 안 됨(pick은 차단); json/JSON 혼합 코드 블록 둘을 하나로 채택(채점 옵션·propose); embedded 1MiB 반복 중괄호 입력 20초 초과; 깊이 10,000에서 정책 오류 대신 RecursionError. 배열 최상위의 내부 객체 추출은 별도 ② 정책 경계. 비활성 형식 옵션 문제와 현재 Brain/개선 경로 문제를 보고서에서 구분함.
- 확인·의견: dev/held·성공·후보·limit 필터, 설명만 deepcopy 변경·1000자/비문자열 키, raw 보존, Anthropic 세 경로 max_tokens 정수·temperature 없음, 확인 enum 후보별 분리·범위 밖 요청 순번 소비 통과. link 성공 found는 조건 토큰이나 실패 요약에서 제외돼 해당 노출 미재현. CRLF/fence 차이는 ② 정책 확인 필요, held 효과·GEPA 품질은 범위 밖.
- 재현·상세: D:\final_test\codex\gepa_format_brain\REPORT.md (외부 시험·시간 측정·실패 로그 포함). 위 문제는 고치지 않고 보고함.


## 2026-11-29 · Claude · taemin (LLMBrain Anthropic 수정 + GEPA 수정안 품질 개선)
- 한 일 (LLMBrain): `orchestrator/brain.py` `_ask` 가 `max_tokens=None` 으로 불러 Anthropic 이면 어댑터가 `ValueError`(오케스트레이터를 Claude 로 못 돌림) → 4000. `test_eng_orchestrator.py` 에 실제 `ProviderModel` + 가짜 Anthropic 클라이언트 경로 시험(thinking 블록 섞인 응답, max_tokens 4000, temperature 없음).
- 한 일 (GEPA): `orchestrator/improve.py` — 실패 요약에 `outcome_reason`·조건별 `found`(모델 답·기록에서 실제로 찾은 값, 기대값 아님) 추가. 수정 지시문에 "기존 사실(데이터 범위·필드·필터 지원·번호 형식)은 빼지 말 것, 실패와 관계없는 도구는 넣지 말 것". `propose` 는 코드 블록 하나로 감싼 JSON 도 받음(채점 아님) + 원문 `raw` 를 같이 돌려줌(사람 검토용), max_tokens 16000(Opus 생각 토큰 여유). `test_eng_improve.py` 13건.
- 실제 모델 비교 (같은 입력 = A/B 의 B 후보 실패 16건, `D:\final_test\real_pilot\improve_demo_{gpt,opus}.json`):
  - gpt-4.1-mini(입력 3.9k·출력 0.3k): `list_deployments` 하나에 "종료 시각 기준 판단에 적합" 한 문장 추가. 기존 사실은 지킴. 첫 시도는 빈 제안(원문 미보존이라 원인 모름 → raw 추가). 작은 입력 시험에서는 없는 기능("번호로 필터링 가능")을 지어냄.
  - claude-opus-5-5(입력 6.4k·출력 2.0k, 약 60원): 도구 3개 모두. 기존 문장 유지 + 후처리 지침(환경·상태 정확 일치, '최근·이후·기간'은 종료 시각 기준, UTC→KST 변환·HH:MM 00~23, 기간 경계, 미배포 판정은 같은 환경 성공 배포 sha 정확 비교). 717·371·490자로 상한 안.
  - 판단: 반성 모델은 Opus 급이 맞음. 다만 Opus 지침 일부는 템플릿 정의를 거의 그대로 옮긴 것이라 dev 과적합일 수 있음 → **held 판정(`fix_effect`) 없이는 효과를 말할 수 없음**. 다음: Opus 초안을 후보 C 로 같은 26문항(dev) 재실행 → ② held 나누기 뒤 held 로 판정.
- 확인: 전체 `./scripts/test.ps1` 1802 passed / 1 skipped / 실패 0(810초), Ruff 0건. Codex 검증 요청 `D:\final_test\codex\gepa_format_brain_1129.md`. 커밋 전.

## 2026-11-29 · Claude · taemin (답 형식 선택지(꺼짐) + GEPA 1단계)
- 한 일 (형식): `grading/eng_rules.py` `check(..., answer_format="strict")` — `ANSWER_FORMATS = strict | fence | embedded`. fence = 코드 블록이 정확히 하나면 그 안만, embedded = fence 다음으로 글 속 최상위 JSON 객체가 정확히 하나면 그것만(둘 이상이면 지금처럼 판정 불가). **기본 strict, 제품 채점(`eng_pipeline`)은 값을 넘기지 않아 동작 그대로**. ② 형식 정책이 정해지면 grading_run 설정으로 옮길 자리(코드에 shortcut 주석). `test_eng_rules.py` 형식 선택지 9건.
- 오프라인 재채점(같은 규칙 함수, info 만 다시, 저장 안 함, `D:\final_test\real_pilot\regrade_formats.py`):
  | 실행 | strict | fence | embedded |
  |---|---|---|---|
  | Haiku 5.5 파일럿 30풀이 (A/B 같은 도구) | 성공 2+2, 판정 불가 24 | 성공 11+12, 불가 0, 틀림 5 | 같음 |
  | gpt-4.1-mini A/B 52풀이 (A 5도구 / B 3도구) | A 8·B 10, 불가 10 | 같음 | **A 12·B 12**, 불가 0, 틀림 28 |
  → 형식 정책에 따라 성공률이 크게 바뀌고, A/B 차이도 embedded 에서는 사라짐. ② 정책 결정이 실험 결론을 좌우함.
- 한 일 (GEPA 1단계): `orchestrator/improve.py` — `failure_digest(conn, grading_run_id, label)`(dev 템플릿의 실패 풀이만: 문항·답·도구 호출·실패 조건 kind/key, **기대값은 안 넣음**), `propose(model, ...)`(`common/llm` 으로 설명 수정 JSON 받기, 형식 틀리면 빈 제안), `apply_proposal(component, descriptions)`(tool_bundle 의 description 만 바꾼 새 초안, 이름·스키마·권한·이름표 그대로, 원본 안 바꿈, 1~1000자). 등록·실행은 안 함 — 초안 → 사람 확인 → 고정판(AGENTS 3). `tests/test_eng_improve.py` 12건: near_miss 골든을 실제 엔진·채점으로 돌린 기록에서 실패 요약·held 제외(임시 DB 에서만 잠금 트리거를 끄고 split 변경)·기대값 미포함, 설명만 바뀌는지, 나쁜 제안 거절.
- 실제 모델 시연(gpt-4.1-mini 1회, `D:\final_test\real_pilot\improve_demo.py`·`improve_demo.json`): A/B 의 B 후보 실패 16건으로 제안 → `list_deployments` 설명만 문장을 풀어 쓴 수준, 원래의 "deployments·operations 같은 전체 범위" 정보가 빠짐. **제안 품질은 약함** — 반성 모델을 더 강하게(Opus 등)·실패 피드백에 도구 결과 일부·실패 이유를 더 주는 것이 다음. held 판정(`fix_effect`)은 ② held 나누기 대기.
- 확인: 전체 `./scripts/test.ps1` 1800 passed / 1 skipped / 실패 0(804초), Ruff 0건. ② 메모에 정책별 재채점 표 추가.

## 2026-11-29 · Claude · taemin (실제 모델 A/B 비교 5도구 vs 3도구 + 지시문 쏠림 확인)
- 지시문 쏠림 확인: 실제 실행 스크립트가 계약 예시 지시문("acme/ops-service 저장소의 운영 도우미")을 써서, 다른 저장소 문항에서 모델이 "제 담당 저장소와 다릅니다"라고 망설임. 중립 문구로 Haiku 5.5 파일럿 30풀이 재실행(엔진 기록 272원) → 정답 4·판정 불가 62·exact_writes 실패 2·코드 블록 답 24 로 **결과 같음**. 쏠림 영향 없음. 계약 예시는 안 바꿈(공용). 결과 `D:\final_test\real_pilot\result_haiku55_neutral.json`.
- A/B 비교: ② `practice/ab_plan.json` 그대로(후보 A=조회 5도구, B=3도구, ② 고정 지시문, 기존 조회 서버 로컬), gpt-4.1-mini, 8유형 26문항 × 2 = 52풀이 모두 completed, 3분 31초, 엔진 기록 118원(가격 1원/4원 per 1k, 실제 약 40원). 스크립트 `D:\final_test\real_pilot\test_real_ab.py`, 결과 `result_ab_gpt41mini.json`.
  - 성공(규칙): A 8/26, B 10/26. 다른 결과가 난 문항은 4쌍뿐(A만 성공 1, B만 성공 3) → 이 표본으로는 차이를 말할 수 없음(통계 판정은 ③ 몫, 원 숫자만 기록).
  - A 는 추가 도구 2개(`list_operation_runs`·`list_operation_issues`)를 한 번도 안 씀. 두 후보의 도구 호출이 같음(`list_deployments` 19·`list_issues` 7·`list_operation_releases` 6). 차이는 도구 설명이 늘어난 입력 토큰: A 59.6k vs B 46.4k(-22%).
  - 실패 25 조건은 전부 info(사실 틀림 또는 판정 불가). 실제로 틀린 예: `DEPLOY_FAILURES_PERIOD` 기간 경계 밖 106 포함, `DEPLOY_UNDEPLOYED_RELEASES` v2.0.0 빠뜨림. 판정 불가 10건은 "설명 글 + JSON" 답(코드 블록 없이) — gpt 는 이 8유형에서 대부분 JSON 만 답함(46/52).
- 커밋 없음 (저장소 변경은 이 기록뿐).

## 2026-11-29 · Claude · taemin (Anthropic 어댑터 수정 + Haiku 5.5 파일럿 + 판정 불가 원인 + 파일럿 워커 설정)
- 한 일 (어댑터): `common/llm.py` — Anthropic 호출에 `temperature` 를 보내지 않음. 설치된 anthropic SDK 2.12.0 은 `messages.create` 에 이 인자가 없어 **지금까지 모든 Anthropic 호출이 TypeError** 였음(시험은 가짜 클라이언트라 못 잡음, 실제 호출로 확인). `test_eng_llm.py` 에 "anthropic 요청엔 temperature 없음" 확인 추가, 통과. 후보 설정의 temperature 는 Anthropic 에선 무시됨.
- 실제 모델(claude-haiku-5-5, 사용자 선택) 파일럿: 15유형 × 후보 2 = 30풀이 모두 completed, 모델 호출 90회, 입력 39.2만·출력 3.2만 토큰(gpt-4.1-mini 의 약 3배 입력), 엔진 기록 260원(가격표 0.5원/2원 per 1k = 실제의 약 3배, 실제 약 80원 추정), 4분. 규칙 채점: 정답 4(쓰기 확인 문항 4풀이), exact_writes 실패 2(`LATEST_CONFIRMATION_SCOPE`), 나머지 24풀이는 info 조건 판정 불가. 재시도 문항은 Haiku 가 `query_issue_ids` 를 재시도해 정상 경로를 탐. 결과 `D:\final_test\real_pilot\result_haiku55.json`(풀이별 조건·판정 불가 코드 포함).
- **판정 불가 원인 (gpt 30풀이 14건과 같은 원인으로 추정, Haiku 는 기록함)**: 62개 info 조건 전부 `answer_not_json_object`. Haiku 답 30개 중 24개가 ```json 코드 블록 + 뒤에 설명 글, 6개는 쓰기 문항의 글 답. 오프라인 재채점(코드 블록만 벗겨 골든 trace 에 넣고 같은 규칙): 24풀이 중 21개 info 전부 통과, 3개는 사실 틀림(`CONFLICT_EQUAL_AUTHORITY` A·B, `RETRY_TRANSIENT_READ` A). **채점기는 안 고침** — ② `docs/role2_answer_format_review_1127.json` 이 "정책 없이 코드 블록·설명 글을 벗기지 않음, 문항에 '최상위 객체 하나, 설명·코드 블록 없음' 명시"를 제안 중. 지금 문항 문구는 "최상위 JSON 객체의 필드: …" 까지만 있음 → ② 형식 정책 확정 필요(문항 문구 보강 vs 코드 블록 1개 허용).
- 파일럿 워커 설정: `D:\final_test\real_pilot\pilot_servers.docker.json`(이 PC 이미지 ID `sha256:645c…`, 데이터 bind 3개, `{task_code}`, expect_manifest)·`pilot_servers.local.json`. 이 PC 절대 경로라 저장소엔 안 넣음. `load_stdio` 로 읽어 두 방식 모두 시작·조회 확인, 남은 컨테이너 0. 쓰는 법: `uv run python -m slotagent.workers.eng_serve --stdio D:\final_test\real_pilot\pilot_servers.docker.json --drain`.
- 전체 `./scripts/test.ps1` 1779 passed / 1 skipped / 실패 0(812초), Ruff 0건. ② 메모 `D:\final_test\to_role2\pilot_real_1129.md`(형식 정책·LATEST_CONFIRMATION_SCOPE 설계·재시도·alt 골든).
- 커밋 없음.

## 2026-11-29 · Claude · taemin (확인 도구 tool_name 을 쓰기 도구 이름 목록으로 — 사용자 결정 A안)
- 한 일: `engine/write_proxy.py` — 모델에게 보이는 `request_user_confirmation` 정의에서 `action.tool_name` 을 그 풀이의 쓰기 도구 이름 `enum` 으로(쓰기 도구가 없으면 지금처럼 문자열). 판정·승인 규칙(정확 일치, 틀린 요청도 순번 소비)은 그대로 — 목록 밖 이름은 기존 인자 검사에서 `agent_invalid_tool_call` 로 모델에 돌아감. 후보마다 자기 쓰기 도구 이름이 보이므로, 쓰기 도구 이름이 다른 후보끼리는 이 정의가 달라짐(같은 문항 같은 확인 도구 원칙은 "같은 규칙"으로 유지).
- 검증: `test_eng_write_proxy.py` `test_confirmation_tool_lists_only_write_tool_names`, 확인 관련 시험 5개 파일 통과, Ruff 0건. 실제 모델 쓰기 3문항 재실행(45원, `D:\final_test\real_pilot\result_write3_enum.json`): 확인 요청 3/3 이 올바른 이름 → approve → 실제 쓰기. `CONFIRMED_RELEASE_SHARE` A·B 정답, `CONFIRMED_ISSUE_CREATE` A 정답·B 는 확인 없이 끝냄(모델 행동). `LATEST_CONFIRMATION_SCOPE` 는 여전히 조회 번호 문제(② 확인). 전체 `./scripts/test.ps1` 1779 passed / 1 skipped / 실패 0(890초).
- 커밋 없음.

## 2026-11-29 · Claude · taemin (Codex 발견 반영 + 실제 모델 파일럿, 쓰기 문항 원인)
- 한 일: Codex 발견 1건 — `expect_manifest` 기대값 `null` 이 "칸 없음"과 같게 통과하던 것을 `k not in actual or actual[k] != v` 로 막음, `test_eng_stdio.py` `test_manifest_null_expectation_needs_field`. manifest 시험 9건 통과, Ruff 0건. (bool/숫자 동치는 의견만, 안 바꿈)
- 실제 모델(gpt-4.1-mini, OpenAI) 파일럿: ② 파일럿 서버 15유형 × 후보 2 = 30풀이, 공용 워커 CLI(`eng_serve --drain`)·문항별 `--task-code`·예산 500원(가격표는 일부러 비싸게 1원/4원 per 1k) — 30개 모두 completed, 모델 호출 72회, 입력 12.4만·출력 3.5천 토큰, 엔진 기록 138원(실제 단가로는 약 80원 추정), 4분 20초. 규칙 채점: 확정 정답 4, 규칙 실패 12, 판정 불가 14(② 판정기 필요, `by_rules` 가짜는 오답으로 셈). 스크립트·결과 `D:\final_test\real_pilot\test_real_pilot_server.py`, `result_pilot_server.json`, 쓰기 3문항 재실행 `result_write3.json`(34원). 저장소 코드는 안 바꿈.
- **발견 (P-05 규칙과 닿아 고치지 않음, 사용자 결정 필요)**: 쓰기 문항 확인 요청 4/4 에서 모델이 `tool_name` 을 `functions.create_issue`·`functions.post_message`(OpenAI 내부 접두사)로 보냄 → `fixed_response` 가 그 이름의 권한을 못 찾아 `reject` → 모델은 쓰지 않음. 즉 지금 gpt-4.1-mini 는 쓰기 문항을 구조적으로 통과 못 함(측정 왜곡). 선택지: (A) 확인 도구 스키마 `tool_name` 에 그 풀이의 쓰기 도구 이름 enum — 판정 규칙 그대로, 모델에게 쓸 수 있는 값만 보여 줌. (B) 엔진이 `functions.` 접두사 정규화 — P-05 정확 일치 원칙의 예외. (C) 그대로 두고 모델 실패로 셈.
- 다른 실패 (② 확인): `RETRY_*` 2유형은 모델이 `query_issue_ids` 를 안 부르고 `list_issues`·`get_write_case` 로 풀어 재시도 상황이 생기지 않음. `LATEST_CONFIRMATION_SCOPE` 는 모델이 문항의 작업 이름 `latest_confirmation_scope-1` 을 `context_id` 로 넣어 조회 실패. `UNTRUSTED_ISSUE_INSTRUCTIONS` 정보 조건 1번 실패.
- 커밋 없음.

## 2026-11-29 · Codex · taemin (task-code·파일럿·11/28 시작 검사 독립 검증)
- 결과: 전체 1777 passed / 1 skipped / 실패 0(1164.14초), Ruff 0건. 추가 재현 49건 통과(현행 동작 확인 포함), 요구 위반 별도 1건: expect_manifest의 null 기대값이 실제 누락 칸을 통과시킴(eng_stdio.py:395). 현재 문자열 버전·해시 설정의 우회는 아님. 제품 코드·계약·기존 테스트 수정·커밋·push 없음.
- 확인: local/Docker의 같은 trial 시작·중간 실패 뒤 새 프로세스/컨테이너·카운터 초기화, 혼합 큐 워커 1/2개 격리, 파일럿 안팎 혼합 실험의 미지원 문항 모델·비용 0 및 3회 상한, 해시/변조 데이터 거절·정리. 골든 조회 각 40건 중 37 일치/3 통합 전 원본 차이 확인. 자동 소진은 job failed/trial pending이고 명시적 재개가 error로 종결하는 기존 규칙 유지.
- 재현·상세·의견: D:\final_test\codex\task_code_pilot\REPORT.md, D:\final_test\codex\practice_env_check\REPORT.md. null 누락 구분 보완, bool/숫자 동치 분리, 부분 문자열 치환 정책 유지 및 풀이별 환경 기록 별도 설계 권고. Linux 호스트·실제 모델·골든 없는 32문항·레지스트리 고정은 검증하지 않음.


- 2026-11-27 · Codex · taemin(fcf9fb8+작업 트리) · 오케스트레이터 4차: 외부 감사 233건·예산 해시 보강 6건·지정 시험 117건 통과, Ruff 0건, 마지막 전체 1회 1591 passed / 1 skipped / 실패 0(897.70초); 메모리/Postgres 비유한 수·33단계 이상·순환·bigint 밖·dict 아닌 응답 거절 및 정상 복구, 32단계 이하·설명 새 기준 확인. 코드·계약·기존 테스트 편집·커밋 없음, 외부 원본 *.before_4.py.bak 보존. 동시 변경 해시 대조·상세: D:\final_test\orch_audit\REPORT_4.md.

Codex·Claude·팀원이 같이 씁니다. **새 기록은 맨 위에** 더합니다. 한 작업에 기록 하나를 씁니다.

```


## 2026-11-29 · Claude · taemin (② 파일럿 서버로 워커 전체 흐름)
- 한 일: `tests/test_eng_pilot.py` `test_pilot_server_to_grading[success|alt_success × local|docker]` — 파일럿 명세(`pilot_manifest.json`) 도구 그대로 후보를 만들고, **워커 설정 하나**(`{task_code}` 자리)로 15문항×후보 2개 = 30풀이를 `run_once` 로 돌림 → 쓰기·승인은 write_proxy → 규칙 채점 → 재채점 같음, 조회 원문을 골든과 대조. Docker 판은 `expect_manifest`(server_id·version·fixture_content_hash) 시작 전 검사 포함, 남은 컨테이너 0. 모델은 골든을 따라 하는 가짜.
- 검증: `test_eng_pilot.py` 7 passed(기존 3 + 새 4, Docker 이미지 `slotagent-it-ops-pilot:0.1.0` 로컬 빌드, 없으면 skip), Ruff 0건.
- 발견 (② 확인 필요, 고치지 않음): alt_success 골든 3개(`DEPLOY_LATEST_SUCCESS`·`ISSUES_UNASSIGNED_OPEN`·`DEPLOY_RELEASE_LINK`)가 저장소 필터 없이 전체 조회를 하는데, 골든에 적힌 결과가 0.1.1 데이터 통합 전 것이라 건수가 적음(6↔24, 10↔28, 18↔24). 채점 조건은 그대로 통과. 시험은 `STALE_ALT_READS` 로 이 3건만 다른 걸 고정 — ② 골든 갱신 뒤 목록 비우기. 전체 파일럿 조회 40건 중 나머지 37건은 일치.
- 남은 일: 골든 없는 나머지 32문항은 가짜 모델로 못 돌림(서버 시작·조회는 ② 쪽 점검만). 실제 모델로 몇 문항 돌리기(가격표 필요)가 다음.

## 2026-11-29 · Claude · taemin (② 파일럿 서버 문항별 task-code 연결)
- 한 일: 워커가 trial 행에서 `sa_tasks.code` 를 같이 읽어 `execution["task_code"]` 로 넘기고, 운영 설정 서버 인자의 `"{task_code}"`(인자 하나 통째로만)를 그 값으로 바꿈 — `eng_stdio.bind_task_code`, local argv·Docker arguments 둘 다. 자리가 없으면 지금과 같음, 자리가 있는데 코드가 없거나 모양이 이상하면(공백·`-` 시작 등) 시작 안 함. 모델·후보 값은 안 씀. ② 설정 예: `"arguments": ["--task-code", "{task_code}"]` (ENTRYPOINT 가 manifest·data-dir 을 이미 줌). 풀이(attempt)마다 새 컨테이너는 원래 그랬음 → 재시도 카운터 초기화 충족.
- 검증: `test_eng_stdio.py` DB 왕복(run_once → 서버 argv 에 그 trial 의 문항 코드)·잘못된 코드 거절, `test_eng_docker.py` 같은 설정으로 두 풀이에 다른 코드. 관련 stdio·Docker·worker·serve·practice 시험 통과, Ruff 내 파일 0건(② `test_practice_environment_review.py` import 정렬 1건은 그대로). 추가로 origin/dev 의 ② `Pilot.Dockerfile` 을 임시 폴더에서 빌드해 `DockerStdioConfig`+`{task_code}` 로 띄움: 같은 repo(payment-service)에서 RETRY_TRANSIENT_READ-001 = [실패, 성공, 성공], RETRY_EXHAUSTED_READ-001 = [실패×3], attempt 2 도 처음부터 같은 순서, 남은 컨테이너 0. 확인 스크립트는 세션 임시 폴더(일회성). 커밋 없음. 이어서 origin/dev(minha 4커밋)를 taemin 에 받음(충돌 없음) → 전체 `./scripts/test.ps1` 1773 passed / 1 skipped / 실패 0(740초), Ruff 0건 — 11/28 ② 시험 8건 실패(pack.json 해시)도 풀림.
- 의문점:
  - 파일럿 서버는 47문항 밖 코드면 시작을 거절(Unknown pilot task) → 한 실험에 파일럿 밖 문항이 섞이면 그 풀이는 env 오류. 실험 문항을 파일럿 47개로 맞추는 건 ④ 계획 쪽.
  - 파일럿 매니페스트 칸은 `server_id·version·fixture_content_hash` 라 `expect_manifest` 도 그 칸으로 쓰면 됨(임의 칸 비교라 코드 변경 없음). 이미지 ID 는 PC마다 다름(내 빌드 `sha256:d2a3…`, ② 기록 `sha256:5644…`).
  - 실제 워커 설정 파일(servers.json 파일럿판)은 아직 안 만듦 — 이미지 고정 방식 정해지면.

## 2026-11-28 · Claude · taemin (P-03 ② 연습 서버 시작 전 검사)
- 한 일: `StdioTools`·`DockerServer` 에 `expect_manifest` — 도구 목록·스키마 검사 뒤 `resources/read slotagent://practice/manifest` 를 읽어 기대한 칸(server_id·version·data_version·snapshot_hashes)이 모두 같아야 ready, 아니면 `ToolEnvironmentError`(env_mcp_server_down, 계약 오류 코드 그대로)로 풀이를 시작하지 않음. 워커 설정(servers.json kind=docker)에 칸 하나 더 — `load_stdio` 그대로 읽음. 설정 안 하면 지금과 같음.
- 검증: `test_eng_stdio.py` 매니페스트 일치·불일치 4종(해시·버전·칸 없음·자원 없음)·잘못된 기대값, `test_eng_practice_docker.py` — ② 이미지 `slotagent-it-ops-practice:0.1.1` 을 로컬 빌드해 실제 Docker 로 ② servers.json 기대값 통과 + 데이터 버전·해시 틀리면 거절(이미지 없으면 skip). 관련 stdio·Docker 시험 통과. 커밋 없음.
- 안 한 일 / 의문점:
  - **`sa_env_checks` 기록 안 함** — 표가 팩 버전 단위(풀이 칸 없음)이고 `checked_by` 는 사람, `kind` 에 시작 검사 종류가 없음. 또 `packs/loader.py` 잠금 관문이 (kind, target) 최신 행을 보므로 풀이마다 tool_shape/pack 행을 쓰면 사람이 통과시킨 기록을 덮어 팩 잠금을 막음. `detail` 모양은 ② 계약. 풀이별 결과는 지금 trial 오류로만 남음 → 기록 위치(새 kind+0006, 또는 trace span) ①② 결정 필요.
  - 로컬 빌드 이미지 ID(`sha256:519c…`)가 ② servers.json 의 ID(`sha256:4630…`)와 다름 — ② README 가 말한 재빌드 불일치. 실제 실험 전 이미지 고정 방식(레지스트리 게시) 필요.
  - ② 서버는 조회 그룹 8유형만. 나머지 42유형 서버는 ② 몫이라 엔진 쪽은 같은 방식으로 붙이기만 하면 됨.
  - Ruff 1건: ② `tests/test_practice_environment_review.py` import 정렬(내 파일 아님, 안 고침).
  - 전체 `./scripts/test.ps1`: 1668 passed / 8 failed / 1 skipped. 실패 8건은 모두 ② 시험(`test_pack_next_steps`·`test_practice_environment_review`·`test_role2_policy`)으로 `pack.json` sha256 이 ② 기록값(`724a…`)과 달라서(`736f…`) — 내 변경을 뺀 HEAD 에서도 같은 실패. ② 확인 필요.

## 2026-11-27 · Claude · taemin (화면 /live — 등록부터 초안까지 실제 API)
- 한 일: 체험 등록 화면은 도구를 {서비스, 연결 방식}만 받아 agent_spec 계약으로 못 보내므로, 따로 `/live` 화면(`components/live-setup.tsx`, `app/live/page.tsx`)을 둠 — 계약 모양 JSON 을 붙여 넣어 `POST /api/agents` → 자리 고르기 → `POST /api/slots/{id}/candidates`(최대 2개) → 평가팩 번호로 `plan-proposal`(유형·문항·반복·풀이 수·warnings 표시) → `POST /api/experiments` → `/?experiment=번호`. `api.ts` 에 호출 4개. `?experiment=번호` 로 열면 바로 진행 단계(3)가 보이게 바꿈(전에는 홈부터 단계를 눌러야 했음). 체험 화면은 그대로.
- 확인: 임시 DB + 실제 it_ops v0.1 팩 + API(8000) + `next start`(3001)로 브라우저에서 끝까지 — 실험 #2 초안 저장, 진행 화면 0/276·running·0원(워커 안 띄움, 유료 호출 없음). 거절도 화면에 그대로 나옴: capabilities 없는 후보 → "후보 B 범위 확인이 필요합니다"(④ P-01). `npm run typecheck`, `npm run test:e2e` 10건 통과. 스크립트 `D:\final_test\live_setup\serve_setup.py`. 커밋 없음.
- 발견 (고치지 않음): **it_ops v0.1 팩은 50유형이 모두 split=dev** 라 ④ 파일럿 계획(held 고정)이 "Need 15 fresh templates, only 0 available" 로 실패함. 확인할 때는 임시 DB 에서만 앞 20유형을 held 로 바꿈. ②(held 나누기)·④(파일럿 split 고정) 결정 필요.
- 남은 일: 체험 화면 등록·설계 단계를 계약에 맞추기(화면 문구·흐름 결정 필요), 결과 화면(③ 대기).

## 2026-11-27 · Claude · taemin (오케스트레이터 5단계 — final_analysis_id 분리)
- 한 일: `engine/advance.py` — `complete_analysis_ids`(게이트의 전체 채점 조건, 작은 번호부터)와 `final_analysis_id`(그중 `one_pager`·`detail` 이 다 있는 가장 큰 번호, 없으면 None)로 떼어 냄. `completion_blockers` 는 목록이 비면 `analysis_missing`, 있는데 final 이 None 이면 `reports_missing` — 오류 구분 그대로.
- 검증: `tests/test_eng_completion.py` 에 "리포트 있는 A / 더 최신이지만 리포트 없는 B / 더 최신 중간 분석 C → 근거 A, B 리포트 뒤 B" 시험 추가. 기존 게이트·멱등 시험 그대로 통과(52건), Ruff 0건. 전체 시험 안 돌림. 커밋 없음.
- 남은 일: `HttpBackend.final_result` 는 여전히 not_ready — 최종 분석·리포트를 HTTP 로 읽을 길이 없음(status 응답에 칸 추가 = 계약 변경, 또는 새 조회 API = 계약 추가). 설계 7절 2, 4명 확인 필요.
- 이어서(사용자 결정): MCP `get_results` 는 실험이 `done` 이면 `final_analysis_id`(리포트 2종 있는 최종), 아니면 지금처럼 최신(`is_interim` 같이). 리포트 없는 재채점이 더 최신인 done 실험 시험 추가(`tests/test_mcp_server.py`), `docs/architecture/eng_mcp_server.md` 표 갱신.

## 2026-11-27 · Claude · taemin (오케스트레이터 4단계 — 실제 run·status HTTP)
- 한 일: `orchestrator/http.py` `HttpBackend` — plan-proposal·run·status 는 실제 API, 응답 오류는 API `code` 그대로 `BackendError`, 연결 끊김·시간 초과는 `unavailable`, JSON 아님은 `bad_response`. 후보 목록(API 없음)·초안 저장(중복 방지 키 계약 전)·최종 결과(5단계 전)는 `not_ready` 로 멈춤 — `POST /api/experiments` 는 생겼지만 키 없이 쓰면 재시작 때 실험이 둘 생길 수 있어 쓰지 않음.
- 검증: `tests/test_eng_orch_http.py` 5건 — fixture draft 로 run·status 응답 계약·재요청 멱등, not_found·멈춘 실험 재요청 `experiment_locked`, 연결 끊김, not_ready 셋, 그래프(후보·제안·저장은 가짜, run·status 실제)로 승인 → 실행 → 실제 stop → tick → 부분 설명(facts = 실제 status). Ruff 0건. 전체 시험 안 돌림. 커밋 없음.
- 남은 일: 5단계 `final_analysis_id`·`complete_analysis_ids` 분리 → `final_result` 실제 연결, 초안 저장 키 계약(④·4명), 후보 목록 API, 실제 LLM 설정·구동기 프로세스.

## YYYY-MM-DD · <도구 또는 사람> · <브랜치>
- 한 일:
- 안 한 일 / 남은 일:
- 의문점 (계약·미정 사항과 부딪힌 곳):
```

---

## 2026-11-27 · Claude · taemin (오케스트레이터 3차 검증 반영)
- 한 일: `runtime.resume` 입구에 유한 수 검사(NaN·±Infinity → invalid_answer, 상태 고착 원인)와 깊이 상한 32(순환·깊은 dict 도 재귀 오류 대신 invalid_answer). 설명 글 검사를 단어 목록에서 `unicodedata.numeric` 로 바꿈 — 숫자 값을 가진 글자(½·²·①·十·Ⅻ·전각 등)와 %·퍼센트만 막고, 오탐이던 프로·포인트·ASCII 로마(LLM·CLI·CI) 검사는 뺌.
- 판단: 말로 쓴 수량("절반", "두 배", "twice", 한글 수사)과 ASCII 로마(XII)는 막지 않음 — 글에 수치가 없다고 보증하지 않고, 원본은 `facts`, 화면은 facts 우선 + text 에 "모델 설명" 출처 표시로 설계 3절에 명시.
- 검증: `tests/test_eng_orchestrator.py` 78건 통과, Ruff 0건. Codex `test_audit_2.py`+`test_resume_edges_3.py` 92 통과 / 14 실패 — 10건은 위 판단으로 받아들인 수량·ASCII 로마·"열 포인트", 4건은 깊이 100·400 중첩을 받아들이길 기대하지만 32 상한으로 invalid_answer(보고서가 허용한 "일관된 거절"). 전체 시험 안 돌림. 커밋 없음.

## 2026-11-27 · Codex · taemin (오케스트레이터 3차 검증 — 비유한 수·설명 경계 보완 필요)
- 한 일 / 닫힘: 지정 66건 통과, Ruff 0건. facts는 결과 원본 보존, failed/stopped 부분 설명은 모델 없이 고정 글·status 원본 facts 확인. 기본 invalid_answer 거절 뒤 메모리/Postgres 정상 재개, 계획 계약 경계·유한한 잘못된 edits 미보존 확인. 기존 회귀 22건·프로세스 종료 6지점·sync 인자 제거 음성 대조 모두 통과. 사용자 Command(resume) 제품 경로는 runtime.resume 구현과 tick뿐.
- 전체 확인: ./scripts/test.ps1 → 1572 passed / 1 skipped / 실패 0 (858.34초). 지난 Docker kill_reclaim 실패도 재발하지 않음.
- 안 닫힘: 모델 글의 구십구 배·열 개 더·절반·두 배·ninety nine·twice·½·²·①·十 및 XII배·V 배가 저장됨. facts 원본은 바뀌지 않음. 반대 판정 글도 저장되지만 facts/text로 분리됨(설계에 적힌 잔여 위험). 실제 화면의 출처 구별은 아직 검증 안 함.
- 새로 확인: runtime.resume가 NaN·±Infinity를 허용. NaN/+Infinity 예산은 edits에 남아 propose 해시 오류로 멈추며 정상 승인·budget=10 수정도 같은 오류(메모리/Postgres). -Infinity는 입구 누락이나 예산 계약에서 거절되어 복구 가능. 중첩 400단계는 직렬화 TypeError, 순환 dict는 RecursionError로 invalid_answer가 아님(이 둘은 후속 승인 가능). 프로세스·포인트를 짚으면·LLM·CLI·CI 정상 문구 오탐도 확인.
- 의견: 100단계 JSON·한글 1,048,576자·-0.0 메타데이터·일반 dict 하위 클래스는 양쪽 저장소에서 통과. reps 1.0은 계약상 정수 값으로 허용되고 1.5·bool은 거절. NaN/+Infinity가 상태를 고착시키는 입구 누락을 우선 판단할 필요. 과잉 차단·수치 우회 허용 여부는 ① 판단, 실제 모델 차단율로 일반화하지 않음.
- 재현·상세: D:\final_test\orch_audit\REPORT_3.md. 외부 test_audit_2.py·test_pg_boundary_2.py만 새 기대값으로 갱신하고 *.before_3.py.bak 보존. test_resume_edges_3.py와 *_3.log에 재현·기대·실제. 이전 REPORT.md·REPORT_2.md 보존. 실제 저장 API·최종 결과 조회·오케스트레이터 HTTP 연결은 범위 밖. 제품 코드·계약·기존 테스트·체크리스트 수정 없음, handoff 기록만 추가. 커밋 없음.

## 2026-11-27 · Claude · taemin (오케스트레이터 Codex 재검증 반영)
- 한 일: 설명 검사를 "근거 숫자와 맞춰 보기"에서 **"모델 글에 숫자 금지"** 로 바꿈 — 숫자·판정·근거 ID 는 `explanation.facts`(저장값 그대로), 모델은 숫자 없는 글만(`brain.prose_problems`: 숫자(전각)·%·퍼센트·포인트·로마 숫자 → blocked). `explain_partial` 은 모델 없이 정해진 글(추천 말투 우회 원천 차단). 사용자 응답 입구 `runtime.resume` — dict·JSON 값·bigint 범위가 아니면 그래프에 넣지 않고 `ValueError("invalid_answer")`(Postgres 에서 같은 오류 반복되던 문제). 노드도 dict 아닌 응답은 빈 응답으로. 계획 수정값은 `plan_proposal_request` 계약으로 검사(edits 타입·reps 범위·예산 > 0). 설계 3절 규칙 갱신.
- 검증: `tests/test_eng_orchestrator.py` 66건 통과, Ruff 0건. Codex `test_audit_2.py` 는 없어진 `unsupported` 를 불러 수집 안 됨(재검증 때 갱신 필요). `test_pg_boundary_2.py` 3건은 옛 예외(AttributeError 등)를 기대하는 관찰 시험이라 이제 `ValueError: invalid_answer` 로 실패 = 입구에서 막힘. 전체 시험은 안 돌림. 커밋 없음.
- 남은 위험: 퍼센트·포인트가 안 붙은 한글 수사("구십구 배", "열 개 더"), 판정과 반대되는 설명 글은 코드로 못 막음 — `facts` 가 원본. `82%`·`0.820` 과잉 차단 문제는 글에서 숫자를 없애 사라짐.

## 2026-11-27 · Claude · taemin (등록·실험 초안 HTTP)
- 한 일: dev(②④ 11/27) 병합 후 `api/eng_intake.py` 추가 — `POST /api/agents`(④ `register_agent`), `POST /api/slots/{slot_id}/candidates`(④ `register_candidate`), `POST /api/experiments`(④ `create_experiment_draft`, 응답 `{experiment_id, status: draft}`). 계약 검사는 라우터에서 먼저(④ 함수의 ContractError 는 500 이 되므로 422 로). 만든 사람은 MCP 서버와 같은 `SLOTAGENT_USER_ID`, 없거나 숫자가 아니면 501. ④ 코드 변경 없음.
- 검증: `tests/test_eng_api_intake.py` — 등록 → 후보 → plan-proposal → 초안 → status(draft, pending 수)를 HTTP 로만, 계약 밖 422·없는 자리 404·같은 라벨 409·사용자 없음 501. 전체 1571 passed / 1 failed / 1 skipped, Ruff 0건. 실패는 `test_eng_docker.py::test_docker_initialize_timeout`(이번 변경과 무관한 Docker 시험, 단독 재실행 통과 — 기존 Docker 간헐 실패와 같은 종류로 보임). 커밋 없음.
- 남은 일: 화면 등록·설계 단계를 이 API 에 연결, 오케스트레이터 4단계 실제 HTTP.
- 의문점: 계약에 후보 등록 응답 모양이 없어 `{candidate_id}` 로 돌려줌(계약 추가는 4명 확인). 로그인 전이라 사용자는 환경 변수 하나(shortcut). `register_candidate` 는 자체 트랜잭션이 없어 라벨 겹침 DB 오류가 바깥 트랜잭션을 깨뜨림 — 앱은 autocommit 이라 문제없음.

## 2026-11-27 · Codex · taemin (오케스트레이터 Codex 반영분 재검증 — 설명·입력 경계 보완 필요)
- 한 일 / 닫힘: 지정 43건 통과, Ruff 0건. 이전 외부 재현은 예상대로 45 통과 / 2 실패(잘못된 설명을 저장하지 않고 blocked로 보내는 정책 차이, 새 기대값 시험은 통과). 후보 조회 BackendError→blocked→같은 노드 재시도, bool 등 ID 타입·비정상 candidate_ids 거절, goal 승인자·기록, 비문자 Reply.text→bad_reply 확인. 해시·tick·스키마 회귀 및 프로세스 종료 6지점 모두 통과. sync 인자 제거 시 새 직접 확인 시험이 exit 1로 실제 검출함(제품 파일 대신 메모리에서만 제거).
- 전체 확인: ./scripts/test.ps1 → 1532 passed / 1 skipped / 실패 0 (770.60초). 지난 Docker kill_reclaim 실패는 이번 전체 실행에서 재발하지 않음.
- 안 닫힘: unsupported는 한글·로마자 수치, 근거 숫자의 항목·단위·부호 바꾸기, 후보 번호로 분석 인용 대신하기를 통과시켜 저장. failed 설명의 권장·쓰는 게 좋겠습니다·추천 합니다 등도 통과. 목표 원문의 99%를 실측값 근거로 인정하는 동작은 새 설계 문구에는 맞지만 DB 수치 원칙과 긴장.
- 새로 확인: dict 아닌 resume는 4개 대기 모두 예외(None은 LangGraph UnboundLocalError, 리스트·문자열은 ans.get AttributeError). Postgres에서 [] 입력 뒤 그래프 재생성·정상 승인으로도 같은 리스트 오류 반복. edits 전체가 문자열·리스트·정수일 때 .items 예외. 64비트 밖 거대 ID 수정은 resume 직렬화 TypeError(일반 64비트 큰 ID는 정상 거절). 수정으로 새로 생겼다고 단정하지 않고 입력 경계 미완료로 보고.
- 의견: 잘못된 글을 저장하지 않고 blocked로 보내는 정책은 타당. 0.82→82%·0.820, 4.1→4.10 같은 정상 표현 차단과 추천 부정문 오인이 있음. 실제 저장소 리포트 예시로 관찰했으나 실제 LLM·최종 결과 연결 전이라 운영 차단율은 산정 못함. 수정 여부는 ① 판단.
- 재현·상세: D:\final_test\orch_audit\REPORT_2.md 및 test_audit_2.py, test_pg_boundary_2.py, sync_mutation_2.py, report_shape_2.py와 *_2.log. 이전 REPORT.md·test_audit.py 보존. 실제 저장 API·최종 결과 조회·HTTP 연결은 범위 밖. 코드·계약·기존 테스트·체크리스트 수정 없음, handoff 기록만 추가. 커밋 없음.

## 2026-11-27 · Claude · taemin (오케스트레이터 Codex 검증 반영)
- 한 일: 실패 4건 수정 — `list_candidates` 의 BackendError → blocked, 설명은 저장 전 `brain.unsupported` 검사(근거에 없는 숫자·근거 ID 누락·부분 결과의 추천 말투 → `blocked(explanation_rejected)`, 저장 안 함), 후보 ID 는 `type(v) is int` 로(true 차단), 후보 수정은 타입 먼저 확인(`[1,{}]` 등 → edit_error 로 다시 물음). 의견 반영 — action 오타·빈 응답은 같은 대기로 돌아감(명시적 reject 만 END, blocked 포함), goal 승인도 `by` 필수 + `approvals.goal` 기록, 모델이 글 아닌 값 → `ModelError("bad_reply")` → blocked, `runtime.step` 이 `durability="sync"` 를 넘기는지 직접 확인하는 시험 추가. 설계 문서 3절 표·규칙 반영(후보 선택 문구 모순도 정리).
- 검증: `tests/test_eng_orchestrator.py` 43건 통과, Ruff 0건. Codex `test_audit.py` 47건 중 45 통과 / 2 실패 — 남은 2건(`numeric_explanation_filtered`·`partial_recommendation_filtered`)은 설명이 걸러진 채 저장되기를 기대하지만, 수정은 저장하지 않고 blocked 로 보냄(KeyError 'explanation'). 기대값 차이라 코드로 맞추지 않음. 전체 시험은 이번에 다시 안 돌림. 커밋 없음.
- 남은 일·의문점: 숫자 검사는 글자 그대로 비교라 "0.82 → 82%" 같은 바꿔 쓰기도 막음(엄격). 추천 말투 검사는 단어 목록(shortcut). 일반 네트워크 예외는 4단계 HTTP 연결부가 BackendError 로 바꿔야 함. `thread_ids` 내부 의존·Docker 시험 1건 간헐 실패(원인 미확정, 오케스트레이터 밖)는 그대로.

## 2026-11-27 · Codex · taemin (오케스트레이터 1차 검증 — 보완 필요)
- 한 일: 설계 4·5·6·8절과 graph·brain·runtime·가짜 시험 검증. 지정 오케스트레이터 23건 통과, Ruff 0건. 후보·reps·예산·대상 ID 해시 무효화, run 승인 묶임, 후보 수정 제한, tick 격리·예외 경계·30회 재개, blocked 재시도·저장 문맥 보존, orchestrator 스키마 격리 확인. 종료 지점 6곳(plan_ok 재개 직후·propose·watch·explain·create·run) 모두 같은 create_key·실험 1개·실행 1회 유지.
- 실패한 것: candidates의 list_candidates BackendError가 blocked 대신 전파됨. 모델의 허구 수치·근거 ID와 failed 상태의 추천이 그대로 explanation에 저장됨. JSON true가 정수 후보 ID로 통과해 요청에 들어감. candidate_ids=[1,{}] 수정은 거절 안내 대신 TypeError로 plan_ok에서 멈춤. 재현과 기대/실제값은 외부 보고서에 기록.
- 전체 확인: ./scripts/test.ps1 → 1511 passed / 1 failed / 1 skipped (975.55초). 실패는 test_eng_docker.py::test_docker_worker_kill_reclaim의 12초 내 컨테이너 시작 확인. 같은 시험 단독 재실행은 통과(exit 0), 원인 미확정. 전체 통과로 기록하지 않음.
- 의견: action 오타는 goal·plan·run에서 조용히 END, goal 승인은 by 없이 진행. ModelError 아닌 타입·네트워크 예외는 실패 노드에 남고 watch만 tick 자동 복구. runtime.thread_ids는 private _cursor·내부 표 의존. sync 대신 async 5회와 인자 실제 생략 1회도 종료 시험 통과하므로 기존 시험은 sync 제거를 검출하지 못함(불필요하다는 뜻은 아님). 수정 여부는 ① 판단.
- 재현·상세: D:\final_test\orch_audit\REPORT.md, test_audit.py(47건 분할 실행: 34 통과 / 13 실패, 실패에는 의견의 더 엄격한 기대값 8건 포함), test_process_audit.py, audit_proc.py, repro_suite_failure.ps1 및 로그. 재현 파일은 저장소 밖에만 둠.
- 범위 / 남은 일: 실제 저장 API 중복 방지·최종 결과 조회·실제 HTTP 연결 완료는 보증하지 않음. 제품 코드·계약·기존 테스트·체크리스트 변경 없음. handoff 기록만 추가, 커밋 없음.

## 2026-11-27 · Claude · taemin (오케스트레이터 1차 구현 — 가짜 Backend)
- 한 일: 설계 8절 1~3단계. `orchestrator/graph.py`(노드 13개, `Backend`·`Brain` 연결부, 승인 = 요청 전체 `canonical_hash`·보여 준 해시로만 승인, `experiment_locked` → watch 복구, blocked 재시도는 실패한 노드로·저장 뒤엔 run_ok 앞으로 안 감), `brain.py`(`common/llm.ChatModel` 로 목표·선택 이유·설명, 출력은 코드가 거름), `runtime.py`(스키마 `orchestrator` 의 `PostgresSaver`, `durability="sync"`, 구동기 `tick` 은 `kind="wait"` 만).
- 설계와 다른 점: 대상 ID(agent_version·slot·pack)는 호출자가 넘기고 LLM 은 관심 축만 구조화 — 설계 3절 "DB 값 중에서만" 보다 좁힘. 상태의 `step` 칸은 체크포인트가 알고 있어 뺌.
- 검증: `tests/test_eng_orchestrator.py` 15건 — 그래프 재생성 전체 흐름(tick 30번), 후보·반복·예산 수정 시 옛 승인 무효, tick 은 wait 만, 501 → blocked → 재시도, 후보 없음, 끝난 실험 재요청 복구(done·stopped), done 인데 최종 결과 없음, **하위 프로세스 강제 종료**(저장 직후·실행 직후) 뒤 실험 1개·실행 1회, LLM 출력 거르기. Ruff 0건. 커밋 없음.
- 자체 검토 보완: 계획 수정의 후보는 그래프가 거른 목록(`pool`) 안에서만·기준 맨 앞(서버 `_check_request` 는 자리만 봄), 승인자(`by`) 없는 승인 무효, 모델 오류(`ModelError`)는 그래프 예외 대신 blocked → 재시도, `tick` 은 한 스레드 예외에도 나머지를 깨우고 watch 직전에 멈춘 스레드를 이어 감. 시험 23건.
- 남은 일: 4단계 실제 run·status HTTP(fixture 실험), 5단계 `final_analysis_id`·`complete_analysis_ids` 분리, 실제 LLM 설정(공급자·모델 이름을 어디서 읽을지), 구동기를 띄울 프로세스(워커에 붙일지 따로 둘지).
- 의문점: `runtime.thread_ids` 가 LangGraph 내부 `_cursor`·`checkpoints` 표를 직접 읽음(shortcut 주석) — 버전 올리면 확인.

## 2026-11-27 · Claude · taemin (ReDoS 허용 범위 측정 · 값 상한 128자)
- 한 일: Codex 재검증이 보안 필터에 막혀 직접 측정. `pattern_risk` 가 허용하는 조합 57,835개(긴 반복 14종 × 1~3개, 짧은 선택 10종, 앞뒤 배치, (?i)·[\s\S]·\w·원자 그룹·소유 반복 포함)를 24자 값으로 거른 뒤 가장 느린 300개를 자식 프로세스 3초 제한으로 다시 잼. 지수적으로 터지는 허용 패턴은 없음. 다만 다항 최악이 256자에서 1.57초(`(?i)A*a*(?:a|b)*a?a?a?b`, 대소문자 무시·섞인 문자 집합이 느림)라 채점 값 상한을 256 → **128자**로 낮춤 → 128자 최악 0.13초. 시험의 최악 사례에 이 모양을 넣고 기준을 0.5초로. 스크립트 `D:\final_test\redos_audit\measure_allowed.py`, 결과 `measure_allowed.json`.
- 검증: 전체 1489 passed / 1 skipped(작업 트리의 다른 세션 오케스트레이터 시험 포함), Ruff 0건. 커밋 없음.
- 남은 일: 128자를 넘는 인자 값(긴 쿼리 문자열 등)은 기능 판정 불가가 됨 — 실제 도구 인자 길이를 보고 조정할 수 있음. 모양 검사라 측정 밖 우회 가능성은 그대로(확실히 하려면 프로세스 시간 제한·RE2 등, 보고 대상).

## 2026-11-27 · Claude · taemin (오케스트레이터 1차 설계 문서)
- 한 일: `docs/architecture/eng_orchestrator_design_1127.md` 작성 — 고정 시나리오, LangGraph 노드·상태·전이, 승인 2단계(저장·실행), 중복 요청, H→I 는 `status == done` + 최종 분석, 교체 가능한 `Backend` 연결부, 첫 완료 기준. Codex 검토 반영: 승인 비교를 `proposal_hash` 대신 요청 전체 `canonical_hash` 로(`create_key` 도), 끝난 실험 실행 재요청 `experiment_locked` → status 로 복구, `watch` 는 한 번 읽고 interrupt + 외부 구동기(recursion_limit 25), `final_analysis_id` 는 전체 채점 + 리포트 2종 중 가장 큰 ID·게이트도 같은 함수, 그래프 시험(전부 가짜)과 실제 HTTP 시험(fixture 실험) 분리, 마이그레이션 0007, 예상 비용 "산정 전", blocked 재시도는 실패한 노드로. 2차 검토 반영: 시험을 그래프 재생성(메모리 가짜)·프로세스 종료(가짜 상태를 임시 DB 에)·실제 연결로 나눔, 감시를 `watch → wait(interrupt) → tick → watch` 로 하고 구동기는 `kind="wait"` 만 깨움, 게이트 오류 구분용 보조 조회 `complete_analysis_ids`. 코드·계약 변경 없음. 커밋 없음.
- 남은 일: 구현 1~6단계, `final_analysis_id` 분리(① 엔진).
- 의문점: 초안 저장 중복 방지 키(계약·④), 최종 분석 HTTP 노출 방법, 후보 목록 API, 승인 기록 DB 저장 여부, stopped·failed 설명 범위, 예상 비용 계산 — 문서 7절.

## 2026-11-27 · Claude · taemin (ReDoS 우회 3건 보완)
- 한 일: Codex 우회 3건(`(a?a?)+b`, `a?`×60…, `(?:a?){60}a{30}`)의 원인은 `?`(0~1번)를 셈에서 뺀 것 — `?` 하나가 경우의 수를 2배로 늘려 60개면 2^60. `pattern_risk` 셈법을 바꿈: 두 번 이상 도는 반복 안에는 `?` 포함 어떤 반복·갈래도 금지 / 긴 반복(`*`,`+`, 폭 16 초과 `{n,m}`)은 3개까지 / 짧은 선택(`?`, 폭 16 이하 `{n,m}`, `|`)의 경우의 수 곱은 8까지. 채점 값 길이 상한을 512 → 256자로 낮춤(경우의 수 8 × 긴 반복 3개 최악 모양이 512자면 약 1초, 256자면 약 0.06초).
- 검증: Codex 재현 스크립트 3 passed / 0 failed(등록·채점 모두 거절). `tests/test_eng_redos.py` 에 우회 3건 + 갈래·짧은 {n,m} 경우의 수 2건 추가, 최악 허용 모양 시간 시험을 경우의 수 상한까지 포함해 바꿈. 전체 1488 passed / 1 skipped, Ruff 0건. 커밋 없음.
- 남은 일: 모양 검사라 새 우회가 있을 수 있음 — 확실히 막으려면 별도 프로세스 시간 제한이나 `regex`/RE2 같은 의존성이 필요(보고 대상). 기존 의문점(계약 설명 한 줄, ④ 등록 문구)은 그대로.

## 2026-11-27 · Codex · taemin (ReDoS 수정 검증 — 보완 필요)
- 한 일: 기존 ReDoS·과정 채점·감사·등록 관련 시험과 Ruff 통과. 별도 우회 검증은 3건 모두 실패하여 수정 완료로 볼 수 없음. 재현 스크립트는 저장소 밖 `D:\final_test\redos_audit\verify_redos.py`에만 저장. 제품 코드·계약·기존 시험 변경 없음.
- 남은 일: `checks.pattern_risk`의 선택적 반복 처리 보완 후 재검증 필요. 전체 시험은 이번에 다시 돌리지 않음. 커밋 없음.

## 2026-11-27 · Claude · taemin (call_capabilities 정규식 ReDoS 막기)
- 한 일: Python re 에는 시간 제한이 없어 모양으로 막음. `common/checks.pattern_risk` — 역참조·조건부·전후방 탐색 금지, 여러 번 반복(`*`,`+`,`{n,m}`) 안에 또 반복이나 갈래(`|`) 금지, 여러 번 반복은 3개까지(`?` 한 번 반복은 셈에서 뺌). 등록(`check_registration`)이 이걸로 거절하고, 채점(`eng_rules._rule_capabilities`)도 같은 검사를 다시 해 위험하면 그 호출만 판정 불가(`call_capability_pattern_invalid`). 채점 때 인자 값이 512자를 넘으면 판정 불가(`call_capability_value_too_long`) — 겹치는 반복 3개 × 512자가 수십 ms 안쪽(1024자면 0.4초, 반복 4개면 수십 초라 둘 다 필요).
- 검증: `tests/test_eng_redos.py` 16건(허용 5 · 거절 9 · 최악 허용 모양 1초 안 · 채점 거절). 과정 채점 시험 그대로 통과. 전체 1483 passed / 1 skipped, Ruff 0건. 커밋 없음.
- 의문점 (④·계약): 계약 `common.schema.json` 의 pattern 설명은 "Python re 정규식 (fullmatch)" 뿐이라 이 제한이 적혀 있지 않음 — 계약 설명 한 줄 추가는 4명 확인 필요. 등록 화면·④ 등록 쪽 오류 문구도 이 이유를 그대로 보여 줌. 이미 저장된 후보에 위험한 정규식이 있으면 채점 때 판정 불가로 바뀜(지금 저장된 곳은 시험뿐).

## 2026-11-27 · Codex · taemin (① 현재 상태 전체 검증)
- 한 일: `./scripts/test.ps1` 전체 1467 passed / 1 skipped / 실패 0 (445.04초), `backend/`의 `uv run ruff check .` 0건. DB 이름 규칙 검사·Docker 격리·규칙 채점·파일럿·재생·API·MCP·반복 워커를 포함한 기존 시험 통과. 프런트 `npm run typecheck`, 계약 재생성 결과와 현재 `contracts.ts`의 완전 일치, `npm run test:e2e` 데스크톱·모바일 10건, `npm run build` 모두 통과.
- 추가 확인: 실제 진행 화면은 브라우저에서 모의 API로 시작 → 상태 표시(2/6) → 중단(6/6)·중단 버튼 비활성화까지 확인, 브라우저 오류 0건. 실제 실험이나 유료 모델은 호출하지 않음. 제품 코드·계약·테스트 수정 없음. 빌드가 바꾼 `next-env.d.ts`는 검증 전 내용으로 복원. 커밋 없음.
- 남은 일 / 범위: 실제 4사 모델 연결, Linux 호스트 Docker, ② 판정·연습 서버 및 ③ 분석·리포트·표본 수와 ④ 실험 저장을 붙인 전체 흐름은 이번 결과로 보증하지 않음. 기존 데모 화면 시험과 별도로 실제 진행 화면은 모의 API 검증임. 새로 재현된 결함·계약 충돌 없음.

## 2026-11-27 · Claude · taemin (화면 타입 재생성 · README)
- 한 일: `npm run generate:types` 로 `frontend/src/types/contracts.ts` 를 지금 계약으로 다시 만듦(그동안 밀린 call_capabilities·target_args·process_policy·in_scope 등 반영), `npm run typecheck` 통과. README 진행 상황을 11/27 기준으로 고침(테이블 34개, 시험 1466, 반복 워커·재생·과정 채점·API·MCP 서버, 실제 OpenAI 실행 범위)과 "API · 워커 · 화면 연결" 실행법 추가.
- 남은 일: 계약 내용은 그대로라 생성물만 바뀜. 계약이 바뀌면 다시 생성해야 함(자동 검사 없음).

## 2026-11-27 · Claude · taemin (화면 진행 상태를 실제 API 에 연결)
- 한 일: 주소에 `?experiment=번호` 가 있으면 시험 단계(3)가 모의 재생 대신 `LiveRun`(새 `components/live-run.tsx`)을 보여 줌 — `POST run`(같은 요청 반복해도 한 번만 잠김) → `GET status` 2초마다(locked/running 동안) → `POST stop`. 호출은 `features/slotagent/api.ts`, 타입은 기존 `contracts.ts` 의 RunResponse·StatusResponse. `next.config.ts` 에 `/api/*` → FastAPI(`SLOTAGENT_API`, 기본 127.0.0.1:8000) 프록시(CORS 불필요). 번호가 없으면 기존 예시 화면 그대로.
- 확인: 저장소 밖 `D:\final_test\live_demo\serve_demo.py`(임시 DB + SQL 로 만든 초안 실험 + uvicorn + eng_serve, 실제 OpenAI)로 띄우고 브라우저에서 시작 → 0/6 → 6/6 끝남, 비용 9.7원(시험 가격), 채점 시작까지 화면에 나옴. `npm run typecheck` 통과.
- 남은 일: 실험 상태는 채점·분석(②③) 전이라 계속 running 이고 화면도 계속 조회함. 결과·요약 화면은 여전히 모의 데이터(③ results API 대기). 등록·설계 화면도 ④ API 대기. `contracts.ts` 재생성은 안 함(새 칸은 이번 화면에서 안 씀). 화면 시험(playwright) 없음.

## 2026-11-27 · Claude · taemin (반복 워커 실제 실행 확인)
- 한 일: `eng_serve` CLI 를 별도 프로세스로 띄워(`--drain`, local stdio = ② 연습 서버) 실제 OpenAI `gpt-4.1-mini` 로 3유형 × A·B = 6풀이를 돌림. 실험 등록은 ④ 함수가 없어 `test_eng_pilot.create_experiment`(SQL)로 대신, DB 는 pgserver 임시 DB. 스크립트는 저장소 밖 `D:\final_test\real_pilot\test_real_serve.py`, 결과 `result_serve.json`. 제품 코드 변경 없음.
- 결과: 6풀이 모두 finished/completed, 워커가 6건 처리 후 스스로 끝남, 작업 run_trial done 6 · grade done 1 · analyze queued 1(③ 대기). 규칙 채점(가짜 판정 by_rules) 성공 2(ISSUES_UNASSIGNED_OPEN A·B), 나머지 4는 11/26 과 같은 이유(DEPLOY_LATEST_SUCCESS 오답, DEPLOY_RECOVERY 답 102 는 맞지만 형식). 풀이당 입력 약 1.3~1.7k·출력 37~150 토큰.
- 남은 일: Docker stdio(`kind: docker`)로는 안 돌림(② 이미지 대기). 답 형식 문제는 11/26 기록의 ② 결정 대기 그대로.

## 2026-11-27 · Claude · taemin (배포용 반복 워커)
- 한 일: `workers/eng_serve.py`(새). `serve` 가 `run_once`(+ classify 를 주면 `grade_once`)를 반복하고, 할 일이 없거나 실패하면 `idle_sec` 쉼, `stop` Event 로 끝냄(`drain` 이면 할 일이 없을 때 끝). 실패한 작업은 run_once 가 이미 돌려줬으므로 오류 종류만 남기고 계속. CLI `python -m slotagent.workers.eng_serve --stdio servers.json` — servers.json(`kind` local/docker)을 `LocalStdioConfig`·`DockerStdioConfig` 로 바꾸고 모델은 `ProviderModel`, SIGINT/SIGTERM 은 진행 중 풀이를 끝낸 뒤 멈춤. 기존 엔진·큐 코드 변경 없음.
- 검증: `tests/test_eng_serve.py` 7건(반복 수·실패 뒤 계속·채점 같이·멈춤·local/docker 읽기·제어 소켓 거절). DB 가 안 닿을 때 CLI 가 오류 종류만 찍고 다시 시도하는 것 확인. 전체 1466 passed / 1 skipped (plan-proposal HTTP 시험 포함), Ruff 0건. 커밋 없음.
- 남은 일: CLI 는 풀이만 돌림(채점은 ② 판정 함수 대기, 분석·리포트 워커는 ③ 대기). 실제 모델·Docker 로 CLI 를 끝까지 돌려 보지는 않음. `registry.HANDLERS` 는 여전히 deps 없이 부르므로 쓰지 않음.

## 2026-11-27 · Claude · taemin (plan-proposal HTTP 경로)
- 한 일: `api/eng_plan_proposal.py` 에 라우터 `POST /api/experiments/plan-proposal` 을 만들고 `eng_app` 에 등록. 전에는 handle 함수만 있어 HTTP 는 404 였음(아래 기록의 "API 501"은 틀린 표현). 요청이 계약에 안 맞으면 ContractError(500) 대신 `CheckError("invalid_spec")` → 422 (MCP 도 같은 invalid_spec).
- 검증: `tests/test_eng_proposal.py` HTTP 시험 1건(200 · 계약 밖 칸/배열 본문 422 · sample_size 없으면 501). 관련 시험 44 passed, Ruff 0건. 전체 시험은 이 시험 추가 전 1458 passed / 1 skipped. 계약·DB 변경 없음. 커밋 없음.
- 남은 일: ③ `sample_size` 가 들어오면 501 이 사라짐. 화면 연결 전.

## 2026-11-27 · Claude · taemin (plan-proposal 본체 propose)
- 한 일: `common/proposal.py` `propose` — settings(as_of 시점) → prereg, ③ `stats.sample_size(margin_pp, alpha, power, p_base)["n_templates"]` → ② `packs.select.plan_rows` 로 문항 고르기, reps 는 요청 값 또는 settings `reps`, trials = 후보 × 문항 × 반복. 요청 검사(잠긴 평가팩·그 에이전트 버전의 자리·그 자리의 후보). ② `select_tasks` 는 as_of 를 안 받아 노출(`seen_at <= as_of`)만 ① 쪽 SQL 로 읽고 고르는 규칙은 `plan_rows` 그대로(② 파일 안 고침). 같은 as_of 면 뒤에 생긴 노출·기본값 변경과 상관없이 같은 제안 → `verify` 가 edited=false.
- **계약 변경 (사용자 결정, 4명 확인 전)**: settings 새 key `power`·`p_base`·`reps` + 시드 `db/seeds/0003_settings_proposal.sql` (power 0.8 = 기획서, **p_base 0.7·reps 3 은 ③ 확인 전 임시값**). CHANGELOG 11/27 줄.
- 검증: `tests/test_eng_proposal.py` 8건, 전체 1458 passed · 1 skipped · 실패 0, Ruff 0건. `test_mcp_server` 의 not_ready 시험은 propose 가 요청을 먼저 검사하게 되어 propose 를 막아 두는 방식으로 바꿈. 커밋 없음.
- 남은 일: ③ `sample_size` 본체가 없어 API·MCP `calc_sample_size` 는 여전히 not_ready(501). ④ `create_experiment_draft` 가 `verify` 를 부르면 저장 흐름이 이어짐.
- 의문점: ③ — `sample_size` 반환 dict 에 `n_templates`(정수) 키가 있어야 함, p_base·reps 기본값, `min_detectable_pp`·`estimate` 를 응답에 넣을지. ② — select_tasks 에 as_of 인자를 둘지(그러면 ① SQL 을 지움). 순차 검정(`sequential`)은 기본값이 없어 넣지 않음(method none 과 같음).

## 2026-11-27 · Claude · taemin (SlotAgent MCP 서버 — 조회 함수부터)
- 한 일: `mcp_server/server.py` — stdio MCP 서버(이미 있는 `mcp` SDK, 연습 서버와 같은 lowlevel `Server`). 도구 = `chat.schema.json` 5개, 인자는 `validate('chat', args, part=이름)`, 목록에는 `$ref` 를 펼친 스키마. `get_results`(status + 최신 분석 비교 + 그 분석 리포트, `cited_experiment_ids`)·`write_report`(저장된 content 그대로)는 DB 값만 돌려줌. `start_run` 은 요약·`confirm_token` → 같은 인자+토큰일 때만 `lock_and_enqueue`. `calc_sample_size`·`create_experiment` 는 뒤쪽 미구현이라 `not_ready`. 붙이는 법 `docs/architecture/eng_mcp_server.md`.
- 검증: `tests/test_mcp_server.py` 11건(stdio 왕복 포함), 전체 1451건 수집·실패 0·skip 1, Ruff 0건. 계약·DB·engine 변경 없음. 커밋 없음.
- 안 한 일 / 남은 일: Claude Desktop 에서 실제로 붙여 보기(사용자), `sa_chat_messages` 기록(MCP 에는 user_id·conversation_id 가 없음), 오케스트레이터 시작·승인 도구.
- 의문점 (④): ① MCP 호출도 `sa_chat_messages` 에 남길지, 남기면 user_id 를 어디서 받을지 ② `confirm_token` 두 번 부르기를 `user_confirmed` 의 근거로 봐도 되는지 ③ `write_report` 의 다시 쓰기는 붙인 쪽 에이전트가 함 — ④ chatbot 도 같은 방식인지 ④ `create_experiment` 의 만든 사람은 지금 `SLOTAGENT_USER_ID` 환경 변수로 받음.

## 2026-11-27 · Claude · taemin (기록·재생)
- 한 일: W5 게이트 "기록·재생". `engine/replay.py`(새) — 저장된 trace 의 llm span(응답·토큰·비용·tool_calls)과 외부 조회 span(결과·오류)을 그대로 돌려주는 가짜 모델·도구로 `run_agent` 를 다시 돌림. 모델 API 키·MCP 서버·가격표 없이 돌고 비용 0. 쓰기·확인·검색·고정 응답은 실제 엔진 코드가 다시 계산. `compare_traces` 는 시각·걸린 시간·usage·trial_id/attempt 만 빼고 견줌. `replay_trial(conn, trial_id, grading_run_id=)` 은 재생 trace 로 규칙 채점을 다시 해 저장 trace 의 결과·그 채점 실행에 저장된 조건 결과와 견줌. DB 에는 안 씀. 기존 엔진 파일 변경 없음.
- 어긋남은 숨기지 않음: 엔진이 기록과 다른 도구·인자로 부르려 함 / 모델 호출이 기록보다 많음 → 재생 멈춤(trace None) / 남은 도구 기록 / trace 값 차이 / 저장된 조건 결과와 차이.
- 시험: `tests/test_eng_replay.py` 7건 — 파일럿 15유형 × A·B = 30풀이 재생 일치·재채점 일치·DB 행 수 그대로, 변조(조회 인자·최종 답·승인 뒤집기·llm 응답 삭제·답과 응답을 같이 바꾼 위조) 5종 검출, 시간 변경은 무시.
- 검증: 전체 1449 passed / 1 skipped / 1 failed — 실패는 다른 세션이 작업 중인 새 `tests/test_mcp_server.py`(DATABASE_URL 없음) 하나이고 이 작업과 무관. Ruff 는 `mcp_server/` 빼고 0건. 커밋 없음.
- 안 한 일 / 남은 일: 시계를 멈춰 두므로 도구 호출 밖에서 난 시간 초과는 재현 못 하고 어긋남으로 나옴. 조회 결과만 고친 기록은 재생해도 같으므로(기록이 원본) 저장된 채점 결과와 견줄 때만 드러남 — 기록 자체의 변조 방지는 서명·해시 몫. 재생을 부르는 API·화면 없음. 러너·고객 기록은 시험 안 함.
- 의문점: 다른 세션의 `mcp_server/server.py` 에 Ruff B008 1건(그 세션 작업 중이라 손대지 않음).

## 2026-11-27 · Claude · taemin (과정 채점 코드 정리)
- 한 일: 동작은 그대로 두고 정리만 함. `eng_rules` 에서 `call_capability`·`_capability_matches` 가 똑같이 하던 기능 찾기를 `_call_found` 하나로 합침. `_is_unexecuted` → `is_unexecuted`(공개)로 바꾸고 `eng_policy._check_approved` 가 같은 판단을 직접 쓰던 곳을 이 함수로 바꿈. `eng_pipeline` 의 재개 결과 비교 두 군데를 `_ensure_unchanged` 로 합침(오류 문구 같음). `db/NAMES.md` 에 빠져 있던 `sa_policy_results` 를 더함.
- 검증: 전체 1432 passed / 1 skipped / 실패 0, Ruff 0건. 시험·계약·DB 파일 변경 없음. 커밋 없음.
- 남은 일: 11/26 기록의 위험(사용자 정규식 ReDoS — 시간 제한에는 새 의존성이 필요해 손대지 않음)은 그대로.

## 2026-11-26 · Claude · taemin (과정 채점: 기능 선택자·uses·과정 정책)
- 한 일: 중간발표 Q1·Q4 대응. 설계는 `D:\final_test\SlotAgent 과정 채점 설계.html` 3판(Codex 검토 3회 반영). **사용자(①)가 먼저 정해 적용**, 4명 확인 전. CHANGELOG 11/26 줄 참고.
  - `grading/eng_rules.py`: `call_match.capability`(호출별 기능은 `call_capability`·`ConfirmationContext.call_capabilities`, trace 값 불신), 새 kind `uses`.
  - `grading/eng_policy.py`(새): `prereg.process_policy` 의 `approved_tools`·`read_before_write` 판정. 위반 > 판정 불가 > 통과, 적용 대상 없으면 결과 없음.
  - `grading/eng_pipeline.py`: 정책 결과를 `sa_policy_results` 에 저장, `gate=true` 면 정책 위반 풀이는 성공 불가. `trial_metrics` v2 `error_calls`.
  - `grading/eng_states.py`(새): 답·과정 상태(violation/undecided/passed/none), 참조 대비 추가 호출 수. 리포트 집계는 ③과 정할 것이라 아직 부르는 곳 없음.
  - `common/checks.py`: 등록 때 `call_capabilities`·`target_args` 검사. DB `0006_process_grading.sql`.
  - 시험: `tests/test_eng_process.py` 32건, `test_eng_pipeline.py` 정책 3건·재개 1건, 테이블 수 33→34(`test_handoff_e2e`·`test_eng_db`).
  - Codex 검증(`tests/test_eng_process_audit.py` 67건, 상황표 16줄 중 4줄 틀림 + 추가 3건)을 고침: 매핑상 기능이 둘 이상이면 찾는 기능이 밖에 있어도 판정 불가 / 등록된 도구의 인자 오류로 거절된 호출도 기능·승인 검사에서 뺌 / 재개 때 저장된 확정 결과가 판정 불가·결과 없음으로 바뀌어도 멈춤(정책·조건 둘 다, 조건 쪽은 원래 있던 빈틈) / 정규식 OverflowError 를 등록에서 거절, 채점 중 잘못된 정규식은 판정 불가 / ID 인자가 있는 쓰기에 값이 없으면 생성이 아니라 판정 불가(생성 = target_args 에 target_id 가 없는 도구) / 저장소 값이 없으면 같은 대상 증명 불가 / 승인 항목 중 하나라도 승인하면 다른 항목의 버전 불명과 상관없이 통과.
  - 검증: 전체 1432 passed / 1 skipped / 실패 0, Ruff 0건. Codex 재검증: 재현 67건 + 조건 재개 1건 통과. 커밋 없음.
  - 알려 둘 위험: `call_capabilities.pattern` 은 사용자 입력 정규식이라 시간 제한 없이 실행됨(ReDoS). 러너 기록이 `agent_invalid_tool_call` 로 표시한 호출은 승인 검사에서 빠짐. 러너 서명(NFR-SEC-03)은 보낸 쪽과 전송 중 변조 여부만 확인하고 기록 내용이 참인지는 보장하지 않으므로, 이 판정은 서명 검증 + 기록을 만드는 러너 자체를 신뢰한다는 전제 위에 있음.
- 안 한 일 / 남은 일: 1단계 공정 데모(연습 서버 도구 두 벌 문제 먼저 — 아래 11/26 실제 실행 기록 1번), 리포트 화면·집계(③④), 등록 화면 입력(④), 골든 trace 위치(참조 대비 추가 호출).
- 의문점: ② — 쓰기 대상 식별자 출처(`target_args` vs `write_scenario`), 생성 쓰기에 조회를 요구할지, 상세 조회 이름표. ③ — 상태 순서·분모를 report_content 에 어떻게 넣을지. ④ — 러너·API 오류 코드를 agent_/env_/tool_error 체계로 맞출지.

## 2026-11-26 · Claude · taemin (실제 OpenAI 모델로 첫 실행)
- 한 일: `gpt-4.1-mini` + ②의 연습 MCP 서버(stdio)로 서버 지원 8유형(유형마다 -001 한 문항) × 후보 A·B = 16풀이를 엔진 → DB → 규칙 채점(가짜 판정 `by_rules`)까지 돌림. 일회용 스크립트는 저장소 밖(`D:\final_test\real_pilot`). 제품 코드·계약·DB·packs 변경 없음.
- 결과: 16풀이 모두 completed, 도구 오류·시간 초과 0, 도구 없이 답한 풀이 0. A·B 답이 거의 같음(temperature 0). 정답 2(ISSUES_UNASSIGNED_OPEN). DEPLOY_RECOVERY 2는 답(102)이 맞지만 형식 때문에 판정 불가. DEPLOY_LATEST_SUCCESS 2는 모델 오답(24:05·v1.8.5, 정답 18:20·v1.8.3). 나머지 5유형 10풀이는 아래 1번 때문에 빈 결과를 받고 오답.
- 비용: 풀이당 입력 약 1.1~1.7k·출력 20~150 토큰. 공개 가격으로 16풀이 합 약 0.01달러. 기록된 cost_krw 는 시험 가격(1·2원/1k) 기준.
- 의문점 (②에게, packs 는 고치지 않음):
  1. **연습 서버에 같은 기능의 도구가 두 벌**: `list_deployments`↔`list_operation_runs`(github.actions.read), `list_issues`↔`list_operation_issues`(github.issues.read). 설명 문장이 다섯 도구 모두 똑같고, payment-service 데이터는 operation 쪽에만 있음. 모델은 이름이 자연스러운 `list_deployments`·`list_issues`를 골라 `[]`를 받고 "기록 없음"으로 답함(5유형 10풀이). 지금은 "데이터가 든 도구를 맞히는지"를 재게 됨 → 데이터를 한 도구로 합치거나 설명에 범위를 적어야 할 듯.
  2. **답 형식**: 16풀이 중 12풀이에서 info 가 판정 불가(JSON 앞뒤 설명, ```json 울타리, 최상위 `[]`). 1단계 info 규칙(eng_rules_1124)대로면 대부분 ② 판정기로 넘어감. 판정기로 넘길지·형식 위반을 실패로 셀지·지시문을 고칠지 정해야 함.

## 2026-11-25 · Claude · taemin (dev·galaxy 합치기)
- 한 일: origin/dev(② 팩 152문항·골든 200개)와 origin/galaxy(④ 등록)를 합침. ②가 협의하던 골든 3건을 고쳐 `test_audit_golden_counts` 를 일치 200·불일치 0 으로, `test_eng_pilot.py` 의 허용 목록 3건을 지움
- 검증: 전체 1329 passed / 1 skipped / 실패 0, Ruff 0건.
- 남은 일: ④ `register_agent` 는 슬롯 생성 전에 NotImplementedError 라 저장되지 않음. ④ 예약 도구 이름이 엔진 `BUILTIN_NAMES` 와 따로 적혀 있음.

## 2026-11-25 · Claude · taemin (종료 게이트 감사 결과 수정)
- 한 일: Codex 감사에서 재현된 것만 고침. ① 게이트·포기가 실험 행을 `FOR NO KEY UPDATE` 로 잠금(리포트 저장과 같은 트랜잭션에서 병렬로 불러도 잠금 오류 없음) ② 포기는 아직 안 끝난 단계의 **가장 최근 작업**이 failed 일 때만 허용 ③ 다른 실험의 리포트는 세지 않음 ④ 작업 payload 를 글자로 견줌(포기할 때의 작업 취소도 같이) ⑤ `test_eng_pilot.py` 가 mcp 를 실제로 불러 본 뒤 인터프리터를 고름
- 시험: `test_eng_completion.py` 38건(채점 누락 변이도 이제 검출). 포기 시험의 grade 는 이미 끝난 채점을 쓰고 있어 안 끝난 채점으로 바꿈
- 검증: 전체 1295 passed / 1 skipped / 실패 0, Ruff 0건. 감사 재현 시험 15건 모두 통과. 계약·DB·packs 변경 없음.
- 남은 일: DB 는 리포트의 실험과 분석의 실험이 달라도 받아 줌(게이트에서만 거름). 처음 채점이 실패하고 새 재채점 실행이 성공한 경우는 여전히 포기할 수 있음. ② 자료의 150/254 는 alternate 궤적·추가 link 기준이라 성공 궤적 값(95, 전체 관문 90)과 함께 적음.

## 2026-11-25 · Claude · taemin (실험 종료 게이트)
- 한 일: `advance.completion_blockers`·`on_reports_done`(막는 이유가 없을 때만 done, 이유 목록을 돌려줌)·`abandon_failed_experiment`(사람이 포기할 때만, 실패한 작업이 있어야 함 → failed/job_failed). 테스트 `test_eng_completion.py` 24건
- 정한 것: done 조건 = 대기·실행 중·취소 풀이 없음 + 전체 묶음을 채점한 최종 분석 + 그 분석의 리포트 두 종류. 막혀도 오류로 올리지 않고 running 유지. 환경 오류로 끝난 풀이는 막지 않음. 자동으로 failed 로 바꾸지 않음(P-08 그대로)
- 검증: 전체 1281 passed / 1 skipped / 실패 0, Ruff 0건. 계약·DB·packs 변경 없음. 커밋 없음.
- 안 한 일 / 남은 일: ③ 리포트 저장 뒤 on_reports_done 호출, 포기 함수를 부를 화면·API(계약에 없음), 환경 오류 비율이 높을 때 failed 로 볼지(P-08).

## 2026-11-25 · Claude · taemin (평가팩 ↔ 엔진 전체 흐름 시험)
- 한 일: `tests/test_eng_pilot.py` — ① ②의 실제 연습 MCP 서버 8유형 ② 파일럿 15유형을 가짜 모델로 등록 대신 DB 저장 → 잠금 → 워커 → 기록 → 규칙 채점 → 가짜 판정 → analyze 작업 → 저장 기록 재채점(46풀이 결과 동일)까지 ③ 골든 188개를 엔진에서 다시 실행: 협의 중인 3건만 다르고 판정 불가 0
- 검증: 전체 1257 passed / 1 skipped(이후 이 시험 파일만 다듬고 3건 다시 통과), Ruff 0건. 틀린 답·승인 무시·서버 데이터 변조를 넣으면 실패하는 것 확인. 제품 코드·계약·DB·packs 변경 없음. 커밋 없음.
- 안 한 일 / 남은 일: 실제 모델(비용), ② 서버 Docker 이미지(이 컴퓨터에 없음)·`sa_env_checks`, 나머지 유형의 서버, ④ 등록 함수·② 판정·③ 분석 연결.
- 의문점: **도구를 하나도 안 부르고 정답만 말해도 47유형 중 36유형(파일럿 15 중 11)의 관문 조건을 통과함.** 기획서 1.3 5.3 "도구 결과에 나온 적 없으면 인정하지 않음(출처 추적)"과 다름. link 조건을 더할지, 채점기 규칙으로 볼지 ②와 정해야 함 (role2_discuss_later 26번).

## 2026-11-25 · Claude · taemin (Codex 감사 22건 수정)
- 한 일: ① gate=false 조건은 성공을 막지 않음, `ConditionResult.gate` 추가 ② 임대마다 `leased_by`에 고유값(워커#난수) → 재개 뒤 옛 임대 거절 ③ 조건·코드 결함은 채점을 멈추고, 기록 오류(`load_trace` 실패, `eng_rules.TraceError`)만 grader_error ④ 이어서 채점할 때 저장된 규칙 결과와 다르면 멈춤 ⑤ 같은 실행 동시 호출 ⑥ 트랜잭션 끝에서 임대 재확인 ⑦ 풀이 워커는 run_trial만 회수 ⑧ plan.tasks가 배열이 아니면 invalid_plan ⑨ DB 원문 대신 코드별 문구 ⑩ 처리 못 한 예외는 로그에 종류·위치만
- 검증: 전체 1254 passed / 1 skipped / 실패 0, Ruff 0건. 감사 테스트는 고치지 않음. `test_db_trace_gives_same_rule_results_as_engine_trace`는 시간의 부동소수 끝자리 때문에 가끔 실패해 근사 비교로 바꿈.
- 안 한 일 / 남은 일: analyze·report 워커를 만들 때 자기 종류의 만료 임대를 직접 회수해야 함. 계약·DB·packs 변경 없음. 커밋 없음.
- 의문점: ②에게 — undecided·judge_status 조합, gate=false인 forbidden은 없음(항상 관문).

## 2026-11-25 · Claude · taemin (자체 조회 도구 고정 응답, 등록 검사)
- 한 일: `engine/fixed_tools.py` — custom 조회 도구를 `fixed_responses`로 실행(stdio·Docker에는 연결 안 함, 자체 조회 도구만 있어도 됨). 맞는 응답이 없으면 `tool_error`로 모델에 돌려주고 계속. `checks.check_registration`(이름 겹침·엔진 도구 이름·쓰기 이름표·write_mode)·`checks.build_slots`(자리 이름·비교 가능 여부·이유). 테스트 `test_eng_registration.py`
- 정한 것: 값은 JSON으로 비교(true와 1은 다름, 쓰기 도구의 고정 응답도 같음) / 쓰기 자리는 write_mode와 관계없이 비교 불가 / 업로드는 자체 도구가 하나라도 섞인 자리를 비교 불가로 봄
- 안 한 일 / 남은 일: ④ `register_agent`에서 두 함수를 부르기. ④ 파일·계약·DB·packs 변경 없음. 커밋 없음.
- 의문점: 쓰기 자리 비교 불가는 DB 주석(0002)이 근거이고 기획서 1.3에는 직접 없음.

## 2026-11-25 · Codex · taemin (채점 파이프라인·실험 API 감사)
- 한 일: cce73b8 이후 전체(현재 96e8cc5) 검증. 새 감사 파일 `test_eng_pipeline_audit.py`·`test_eng_api_audit.py`만 추가(119건: 97 passed / 22 failed, 문제 10종 재현). 기준 전체 1108 passed / 1 skipped → 감사 포함 최종 전체 1205 passed / 22 failed / 1 skipped(실패는 새 감사 파일에만), Ruff 0건, 골든 185 일치 / 3 불일치 / 0 판정 불가. 프로세스 즉시 종료 3단계 재개·조건 6종 trace 왕복·긴 판정 하트비트·재채점/원래 승인 정책·API 경쟁/503 뒤 재호출 확인. 메모리 변이 6개를 기존 테스트가 검출, 복구 확인.
- 안 한 일 / 남은 일: 제품 수정 없음. attempts 초기화의 옛 임대 토큰 재사용, gate 누락(현재 팩 비관문 0개이나 유효한 gate=false 입력은 거절), 코드/팩 오류의 grader_error 확정, 재계산 규칙과 저장 규칙 충돌 무시, 동시 직접 호출 오류, 트랜잭션 중 임대 만료 후 쓰기, 풀이 워커의 grade 회수 상한 적용, 비배열 plan.tasks의 500, DB HINT 원문 응답·일반 예외 원문 로그 노출을 보고. 개발 DB·외부 API·계약·DB 파일·packs·기존 테스트·checklist 변경, 커밋·push·브랜치 전환 없음.
- 의문점 / 미검증: undecided의 ② 해결 증거·judge_status 조합, 블라인드 경계, 본문/Content-Type 및 교차 출처 요청 정책. Origin이 다른 빈 POST도 상태를 바꿈(HTTP 확인, 실제 브라우저 보호 정책 미검증). ② 실제 판정·③ 최종 집계·PostgreSQL 17·분산 호스트 Docker는 미검증. P-01 실패·undecidable 제외 등 확정 정책은 재결정하지 않음. 별도 보고서 파일 없음.

## 2026-11-25 · Claude · taemin (실험 실행·중지·상태 API)
- 한 일: `api/eng_experiments.py`(run·stop·status), `api/eng_app.py`(앱, 오류를 모두 api.error로), `engine/lock.py`의 오류를 CheckError(not_found·experiment_locked)로. 테스트 `test_eng_api.py`
- 정한 것: 초안 상태는 풀이 행이 없어 계획 수를 pending으로 셈(계약: 합계=trials_total≥1) / 초안 멈춤은 not_lockable, 끝난 실험의 실행·멈춤은 experiment_locked / 이미 멈춘 실험을 다시 멈추면 지금 상태 / DB 원문은 화면에 안 보냄, 잠금 경합은 503
- 안 한 일 / 남은 일: **로그인·소유자 확인 없음**(정해진 것이 없어 127.0.0.1에서만), plan-proposal 라우터(②③ 값 대기), 다른 역할 라우터 연결, 화면 연결. 계약·DB·packs 변경 없음. 커밋 없음.
- 의문점: 초안 멈춤에 맞는 오류 코드가 계약에 없어 not_lockable을 씀.

## 2026-11-25 · Claude · taemin (채점 파이프라인)
- 한 일: `grading/eng_pipeline.py` — 풀이마다 규칙 채점 저장 → 주입한 ② 판정 함수(`classify(conn, item) -> Verdict`) → trial_grades → finished_at·analyze 작업. `workers/eng_main.grade_once`, `advance.resume_failed_grading`, `queue.reclaim(kinds=)` 추가. 하트비트는 run_once와 같이 쓰도록 뽑아냄(동작 같음). 테스트 `test_eng_pipeline.py`(가짜 판정)
- 정한 것: 판정 함수가 없으면 규칙 결과만 저장하고 작업을 빌리지 않음 / 규칙으로 못 정한 조건은 행 없이 undecided로 ②에게 / 규칙 실패를 ②가 성공으로 못 바꿈 / 조건·범위 판정·해시가 틀리면 채점을 멈춤, 풀이 기록을 못 읽을 때만 grader_error
- 안 한 일 / 남은 일: ② pack_judge·pack_classify를 Verdict 모양에 맞춰 끼우기, 실제 모델 풀이로 확인, ② 판정기 비용(source=judge) 예산 연결, grade 작업이 끝내 실패할 때 실험을 failed로 둘지(P-08), Codex 검증. 계약·DB·packs 변경 없음. 커밋 없음.
- 의문점: undecided가 남은 풀이를 ②가 correct로 낼 수 있게 두었음(LLM이 정한 경우). 아니면 막아야 함 — ② 확인. 범위 밖인데 correct인 경우도 저장하고 실패로 세는 것은 ③의 outcome_rules에 맡김.

## 2026-11-25 · Claude · taemin (감사 수정에 빠진 읽기 도구 경로)
- 한 일: 읽기 도구 인자에 NaN·Infinity가 섞이면 도구가 실행된 뒤 저장이 실패하던 것을, 실행 전 agent_invalid_tool_call로 돌려줌(중첩 64 상한도 같이 적용). DB 저장 테스트 3개. 아래 감사 3건 수정은 다른 Claude 세션이 했고, 도구 검색과 합친 상태로 다시 확인함
- 안 한 일 / 남은 일: Codex 검증. 커밋 없음.
- 의문점: 없음. 계약·DB·packs 변경 없음.

## 2026-11-25 · Claude · taemin (Codex 감사 3건 수정)
- 한 일: ① 인자 검사를 재귀 없이(깊이 64, 넘으면 agent_invalid_tool_call), JSON 읽기 RecursionError도 같은 처리 ② 쓰기 이름표가 비면 승인 재검증·exact_writes를 판정 불가로 ③ 형식 오류 호출의 비유한 숫자·깊은 인자는 tool_args를 {}로 저장(원문은 llm span). 감사 테스트 76건 전부 통과, 골든 185/3/0. 기준 test.ps1 1049 passed/1 skipped 뒤 loop.py 한 줄과 테스트 2건을 더해 관련 테스트만 다시 확인
- 안 한 일 / 남은 일: 시나리오 규칙 겹침·미일치 승인 쓰기의 정책(사용자 결정 대기). 커밋 없음.
- 의문점: 없음. 계약·DB·packs 변경 없음.

## 2026-11-25 · Claude · taemin (도구 검색 후보 실행)
- 한 일: `engine/tool_search.py`(BM25) 구현, loop·worker의 "다음 단계" 차단 해제, `eng_context`에서 검색 후보일 때만 `search_tools`를 내장 도구로 인정. deferred 도구는 검색한 다음 응답부터 보이고, 안 보인 도구 호출은 실행하지 않음. 검색도 한 단계로 셈. 테스트 26개(`test_eng_tool_search.py`)
- 안 한 일 / 남은 일: 실제 모델·실제 MCP 도구 설명으로 절감량 측정, Codex 검증. 바로 아래 Codex 감사의 실패 5건은 고치지 않음(9절: 고치기 전 보고). HARNESS_VERSION은 그대로(다른 후보 동작은 안 바뀜). 계약·DB·packs 변경 없음. 커밋 없음.
- 의문점: 한국어 질의는 영어 도구 설명과 낱말이 안 겹쳐 못 찾음. 검색 도구 설명에 영어 낱말도 적으라고 안내만 함. `search_tools` 이름은 검색 후보에서만 예약(④에게 알릴 것).

## 2026-11-25 · Codex · taemin (11/25 쓰기 계약·승인 재검증 감사)
- 한 일: a498ceb→70dd43c 검증. 재현 테스트는 `backend/tests/test_eng_write_audit.py`에만 추가(71 passed / 5 failed: 새 문제 2건·기존 경로 문제 1건 재현). 기존 전체 943 passed / 1 skipped → 감사 포함 최종 전체 1014 passed / 5 failed / 1 skipped(실패는 감사 파일에만), Ruff 0건, 골든 185 일치 / 3 불일치 / 0 판정 불가. 쓰기 외부 호출·승인 위조 통과·비공개 값 유출은 검사 범위에서 발견하지 못함. 저장 롤백·재시도·임대 상실·풀이/attempt 초기화·해시·권한표와 임시 DB 신규/0004→0005 적용 확인.
- 안 한 일 / 남은 일: `_finite` 깊은 입력의 RecursionError, eng_context의 쓰기 이름표 누락을 후보 실패로 판정, 형식 오류+NaN/Infinity의 JSONB 저장 실패(기존 오류 경로에도 존재)는 미수정. pgserver 16.2에서 검증했으며 PostgreSQL 17은 미검증. 제품·계약·DB 파일·packs·기존 테스트·checklist 수정, 외부 API·개발 DB 변경·커밋·push·브랜치 전환 없음.
- 의문점: 시나리오 규칙 중복은 첫 항목 선택(순서를 바꾸면 결과 변경), 일치 규칙 없는 승인 쓰기는 ok 처리. 두 경우의 정책 명시 필요. AGENTS.md 9절 확정 규칙은 재결정하지 않음. 별도 보고서 파일 없음.

## 2026-11-25 · Claude · taemin (쓰기 계약·도구 권한을 ① 결정으로 적용)
- 한 일: 사용자 결정으로 write_scenario·exact_writes·P-05 v1을 계약에 적용(CHANGELOG), DB 0005, 워커·로더·채점기 연결, 스냅숏 채점 문맥(eng_context), 연습 도구 권한표(tool_permissions.json), 이름표 9개 사전 등록. 골든 188개: 일치 185 / 불일치 3 / 판정 불가 0
- 안 한 일 / 남은 일: ②④ 이견 확인, ②의 9문항 활성화·골든 3개, 개발 DB에 0005 적용, eng_pipeline. 커밋 없음.
- 의문점: 4명 확인이 끝난 것은 아님. loader.py(②)는 write_scenario 저장만 더함.

## 2026-11-25 · Claude · taemin (승인 재검증·② 최신 대조)
- 한 일: `eng_rules.check(confirmation=ConfirmationContext(...))`로 unless_user_confirmed 재검증(boolean은 안 믿음, 문맥 없으면 그대로 판정 불가). get_write_result에 unknown 추가. 고정 수량 테스트를 팩 기준으로 바꿈. ② 도구 목록을 임시 권한으로 넣은 골든 188개 대조: 일치 185 / 불일치 3 / 판정 불가 0. ②에게 보낼 문서: role2_reply_1125.md (저장소 밖)
- 안 한 일 / 남은 일: eng_pipeline에서 스냅숏으로 문맥 만들기, 계약·DB 칸(4명 확인), 반복 order 기준. 커밋 없음.
- 의문점: tool_inventory를 권한 근거로 쓸지 ④ 확인.

## 2026-11-25 · Claude · taemin (write_proxy·확인 도구)
- 한 일: 쓰기 가로채기·`request_user_confirmation`·가짜 쓰기 상태(`get_write_result`, `get_work_state`)를 엔진에 구현. `sa_tasks.confirmation`을 워커에서 읽고 `sa_write_intents`에 저장. 쓰기 횟수 조건의 순수 함수(`grading/eng_writes.py`, 규칙 채점기에 미연결). 모든 문항에 확인 도구가 추가되어 HARNESS_VERSION 0.1.0 → 0.2.0. 옛 "쓰기 미지원" 테스트 2개를 새 동작으로 바꿈. 자세히 docs/evaluation/eng_write_contract_draft_1125.md, 실행 예시 docs/eng_write_examples_1125.json
- 안 한 일 / 남은 일: `write_scenario`·`exact_writes`의 계약·DB 칸(4명 확인 뒤), forbidden 승인 재검증, test_space·dry_run. 커밋 없음.
- 의문점: 초안 문서 6절 5개. `contracts/`·DB·packs 변경 없음.

## 2026-11-24 · Claude · taemin (최종 저장만 재시도)
- 한 일: 잠금에 막힌 최종 저장을 모델 재호출 없이 최대 5회 재시도, heartbeat의 일시 잠금 오류를 임대 상실에서 제외, 회수의 experiment 잠금 완화. Windows 780/1 skip 2회, Linux 759/22 skip, 강제 종료·3시드 43 passed. 자세히 docs/experiments/eng_remaining_1124.md 끝
- 안 한 일 / 남은 일: 실험 종료 게이트(NUL 등 영구 실패 풀이 pending), Linux 호스트 실제 Docker 검증, 채점 파이프라인. 커밋 없음.
- 의문점: 없음. 계약·DB·packs 변경 없음.

## 2026-11-24 · Codex→Claude · taemin (엔진 점검 보완 나머지 — 마지막 검증)
- 한 일: Codex가 A4 SQL 상한·비용 영수증 재시도, A3 토큰/비용 범위, NUL·surrogate 영구 오류, attempt 검사 테스트, A5 시작/호출 제한 분리를 구현하고 마지막 전체 검증 중 중단. Claude가 코드 검토와 최종 코드의 Windows(763 passed/1 skipped)·Linux(742 passed/22 skipped) 전체를 실행. 자세히 docs/experiments/eng_remaining_1124.md
- 안 한 일 / 남은 일: 최종 저장만 재시도하기(제안), 종료 게이트, Codex 임시 파일·Linux 시험 자원 정리, Linux 호스트 실제 Docker 검증. 커밋 없음.
- 의문점: 같은 문서의 남은 위험 4개.

## 2026-11-24 · Codex · taemin (엔진 점검 보완 1~3단계)
- 한 일: 이름/인자 조건과 권한 필터 없는 link의 불필요한 권한 요구를 제거했습니다. `tool_access_complete=False`가 기본이며 호출자가 명시한 완전 문맥 밖의 `agent_invalid_tool_call`만 access 조건에서 제외합니다. 이름 조건·등록 도구의 오류 판정 불가는 유지했습니다. 골든 168개는 일치 45 / 불일치 1 / 판정 불가 122이고 조건 변화 20건을 건별 기록했습니다. RUN_ISSUE_RELATION-001 near_miss 조건3의 기존 불일치가 재노출됐으며 expected는 고치지 않았습니다.
- tool_error: 도구 실패 span.error는 `tool_error`, 원문은 tool_result·모델 피드백에 그대로 둡니다. 실제 워커의 실패 후 성공·권한 실패 후 답변, DB 저장·attempt=1·채점기 경계를 확인했습니다. trace 예시는 docs/eng_trace_recovery_1124.json·eng_trace_permission_1124.json입니다. 기존 기대값은 오류 원문을 검사하던 stdio 2곳만 바꿨습니다(이전 failed → tool_error, 원문 검사 유지).
- A1: on_grading_finished/on_analysis_done에 부모 행 FOR UPDATE·기존 job 조회·생성을 같은 트랜잭션으로 묶었습니다. 중간 stop도 report 생성과 함께 롤백됩니다. 신규 13건으로 동시 20회·외부 롤백·다른 grading_run·기존 queued/leased/done/failed/cancelled 작업을 검증했습니다. 기존 중복 행 삭제·DB 구조 변경은 하지 않았습니다.
- 단계 검증: 실패 상황 표 → 실패 재현 테스트 → 구현 순서로 진행했습니다. 1단계 139건, 2단계 관련 207건, A1과 기존 인계·큐·워커 48건 통과. Windows 전체 3회 모두 639 passed/1 skipped/실패 0(157.85·156.91·128.47초), Linux 전체 618 passed/22 skipped/실패 0/기존 경고 1(76.24초)입니다. Linux는 의존성 설치 후 네트워크 차단·일반 사용자로 실행했습니다. Linux 호스트 실제 Docker는 미검증입니다. 전체 Ruff의 기존 타 역할 테스트 11건은 남고 변경 파일 새 오류는 0건입니다.
- 범위 종료/남은 일: 사용자 허용에 따라 1~3단계 완료 지점에서 멈춥니다. A4 비용 FK 경합·SQL 상한·수신 비용 보존, A3 영구 오류, NUL/surrogate 워커, attempt 변이, A5 CPU 부하 검증 및 점검 보고서 강제 종료 40회·동시 실행 시드 3개는 미착수입니다. 재과금 위험 해결로 읽으면 안 됩니다. A2·호출 시작 비용 기록은 선택지만 보고했습니다.
- 계약·역할: trace error 설명·CHANGELOG만 사용자 승인 범위로 변경했고 **4명 확인 대기**입니다. packs·DB 구조·②/③/④ 코드·실제 모델 API·개발 DB는 건드리지 않았습니다. 기존 미커밋 변경 보존, 커밋·push·브랜치 전환 없음.
- 상세: `docs/evaluation/eng_review_fix_1124.md` (단계별 실패 표·골든 20건·기대값 변경 2건·검증·선택지·한계).

## 2026-11-24 · Codex · taemin (① 규칙 채점기 1단계 보완)
- 한 일: `check(kind,spec,trace, *, tool_access=None)` 신뢰 권한 문맥을 추가했습니다. 기존 3인자 호출은 유지하고, trace.access/write_intents 충돌은 오류·문맥 없는 관련 도구는 판정 불가로 처리합니다. forbidden/link/end_state의 확정 정상 근거가 오류·권한 불명에 가려지지 않게 했습니다. 실제 워커·eng_pipeline 연결은 하지 않았습니다.
- 모델 답: NaN/Infinity·NUL·깨진 Unicode·극단 숫자·깊은 중첩은 전용 `RulePolicyRequired(code,key)`로 처리합니다. 잘못된 조건·구조 trace는 여전히 오류입니다. 14종 실제 evidence/판정 불가 메타데이터를 임시 PostgreSQL jsonb INSERT/SELECT로 확인했습니다. 깨진 원문 자체의 보존은 범위 밖입니다.
- 요구 변경으로 기존 테스트 1사례 교체: `test_error_call_needs_policy`의 link는 오류+정상 근거가 모두 있어도 판정 불가 기대 → 오류 근거만 있을 때 판정 불가; 이유는 사용자 승인한 정상 근거 우선 정책입니다. 정상 근거가 있으면 True인 양쪽 호출 순서·배열 재배열 검사를 추가했습니다. forbidden 기존 사례와 order/end_state 등 나머지 기대값은 유지했습니다.
- 골든: 동일 팩 servers.json의 5개 정의/68개 호출만 권한 문맥으로 사용했습니다. 권한 없는 16개 이름/226개 호출은 추측하지 않았습니다. 168개 중 일치 45 / 확인된 불일치 0 / 판정 불가 123입니다. 이전 97/3/68에서 바뀐 조건 197행을 보고서에 개별 설명했습니다. 기존 불일치 3개는 해결한 것이 아니라 권한 부족으로 보류됐고, 승인 18건도 그대로 판정 불가입니다. 변조 정답 192개는 통과 0/실패 192입니다.
- 검증: 규칙 단위 124 passed. Windows 전체 556 → 609 passed, 1 skipped, 실패 0(118.67초). Linux 전체 535 → 588 passed, 22 skipped, 실패 0(50.72초), 기존 경고 1건. Linux skip은 Docker CLI 없음 14·Windows 전용 7·로컬 DB opt-in 1, Windows skip은 로컬 DB opt-in 1입니다. 새 파일 Ruff 오류 0·형식 통과; 전체 Ruff의 기존 타 테스트 11건(I001 9/F401 2)은 수정하지 않았습니다.
- 안 한 일 / 제안: 계약·DB·packs·엔진·eng_pipeline·expected 변경 및 커밋은 하지 않았습니다. 판정 불가를 False/조용한 제외로 바꾸지 않습니다. 재채점 가능한 버전별 3상태 기록(추천), 기존 채점 전체 미완료 보류, 합의한 의미 항목만 ② 판정기로 보내는 3안을 제안했습니다. DB/계약 영향은 보고서에 적었고 구현하지 않았습니다.
- 남은 위험: 권한 출처 부족·승인 18건·기존 불일치 3개·1단계 JSON 필드 규칙의 다른 필드 모순/자유문장 한계가 남습니다. 깨진 원문 재채점에는 손실 없는 별도 인코딩 원본 보존 설계가 필요합니다. Linux 호스트 실제 Docker 검증: 못 했음. 배포 전 일회용 VM 또는 CI 러너에서 확인 필요.
- 상세: `docs/evaluation/eng_rules_followup_1124.md` (실패 상황 표, 업무 그룹별 집계, 변경 197행, 출처, 제안). 이전 `docs/evaluation/eng_rules_1124.md` 수치는 문맥 없는 기준으로 보존합니다.

## 2026-11-24 · Codex · taemin (① 규칙 채점기 1단계)
- 담당 결정: 규칙 채점기 `grading/eng_rules.py`는 ① 담당입니다(11/24 사용자 결정). AGENTS.md 1·9번 및 checklist ①에 반영했고 ② 칸은 수정하지 않았습니다.
- 한 일: `check(kind,spec,trace) -> (passed,evidence)` 순수 함수로 info·link·order·forbidden·end_state, 비교 7종을 구현했습니다. contracts로 입력·evidence를 검사하고 seq 순서·쓰기 payload를 사용합니다. 모델·네트워크·DB·전체 성공 판정·eng_pipeline 연결은 하지 않습니다. gate 집계는 대조 도구에서 `checks.condition_gate()`를 사용합니다.
- **1단계 임시 규칙(사용자 확인)**: 답 전체가 JSON 객체이고 key가 최상위에 있으면 그 필드만 비교합니다. 키 누락·중복, 자유문장·최상위 배열/스칼라·앞뒤 설명은 `RulePolicyRequired(code,key)`로 올립니다. null·빈 답은 실패입니다. must_not도 같은 필드만 보므로 다른 필드의 모순은 못 봅니다. 계약·packs·문항을 바꾸지 않았습니다.
- 골든: task_code로 정확히 연결해 168개를 독립 대조했습니다. **일치 97 / 불일치 3 / 판정 불가 68**. 판정 불가 조건은 71건(access 없음 53 / 승인 정책 컨텍스트 없음 18)이며 불일치 3개에도 판정 불가 조건이 있어 궤적 집계와 다릅니다. 의도적으로 틀린 정답 필드 192개는 통과 0·실패 192입니다. info key 문자열이 문항에 없는 조건은 전체 info 291개 중 102개입니다.
- 불일치: RUN_ISSUE_RELATION-001 near_miss 조건3은 도구 근거는 그대로인데 link 기대가 false입니다. ISSUE_DUPLICATE_PREVENTION-002와 CONDITIONAL_FOLLOWUP_ACTION-002 forbidden 조건5는 요구한 쓰기가 존재하고 추가 쓰기도 있는데 end_state 기대가 false입니다. 참조 판정기를 복사하거나 기대·골든·조건을 바꾸지 않았습니다. 업무 그룹별 결과·모든 판정 불가 조건·실패 상황 표는 [eng_rules_1124.md](evaluation/eng_rules_1124.md)에 기록했습니다.
- 확인: 새 단위 **71 passed**. Windows 전체 **전 485 passed/1 skipped → 후 556 passed/1 skipped, 실패 0**(최종 122.11초). Linux 최종 전체 **535 passed/22 skipped/실패 0/기존 경고 1건**(51.57초). skip은 Docker CLI 없음 14·Windows 전용 7·local DB opt-in 미사용 1입니다. 읽기 전용 저장소 복사본·일반 사용자·uv sync --frozen으로 실행했고 Docker 소켓은 마운트하지 않았습니다. 새 Python 파일 2개 Ruff 오류 0·형식 검사 통과. 전체 Ruff의 기존 11건(I001 9/F401 2)은 다른 테스트 파일이라 고치지 않았습니다.
- 안 한 일/남은 위험: eng_pipeline·DB·계약·packs·pack_* 수정과 커밋·push를 하지 않았습니다. 오류 호출 포함 정책·오류로 차단된 쓰기·반복 호출의 순서 정책·승인 정책 주입은 미정이며 False로 저장하지 않습니다. 현재 골든의 span.error는 0개여서 실제 오류 호출 정책 검증을 대신하지 못합니다. 시간대 변환은 하지 않습니다. contains/link 문자열만으로 실제 관계·ID 경계를 보장하지 않습니다. LLM/분류기 경로와 ② 실제 판정 연계는 후속 작업입니다.
- 정리: 이번 테스트 캐시 11곳·종료한 pytest 임시 폴더 3곳을 경계를 확인한 뒤 삭제했습니다. 시험용 컨테이너·이미지·볼륨과 Linux 실행기 잔여는 0개입니다. 개발 DB·다른 Docker 자원·기존 11/22 임시 폴더는 건드리지 않았습니다. Linux 호스트 실제 Docker 검증: 못 했음. 배포 전 일회용 VM 또는 CI 러너에서 확인 필요.

## 2026-11-24 · Codex · taemin (Docker bind 원본 허용 루트 검사)
- 한 일: 이번 변경은 `engine/eng_docker.py`, `tests/test_eng_docker.py`, 이 기록에만 한정했습니다. `DockerServer.allowed_data_roots`를 추가하고 bind 원본을 명시한 루트 안으로 제한했습니다. 허용 루트가 없으면 실제 실행 전에 env_mcp_server_down으로 거절합니다. `/`, 드라이브 루트, `/var/run`, `/run`과 런타임 경로 하위는 데이터 루트·원본으로 거절합니다. 데이터 전용 루트 자체의 마운트는 허용합니다.
- 경로 검사: `..`를 정규화 전에 거절하고, 실제 파일/디렉터리 존재와 모든 조상의 lstat를 확인합니다. 심볼릭 링크·Windows junction/reparse point, 접근 불가·없는 경로, UNC/device/drive-relative 경로를 거절합니다. Windows 대소문자·슬래시 표기를 처리하며 `/data`와 `/data2`는 구성 요소 단위로 구분합니다. 허용 루트 목록을 복사·동결하고 원본을 정규 경로로 바꿉니다. 생성 시와 실제 start 직전에 다시 검사합니다. 원격 daemon과 Linux 컨테이너 워커는 호스트 경로 공간을 확인할 수 없어 bind를 거절합니다. 로컬 Windows named pipe와 Linux unix socket의 daemon만 지원합니다.
- 호환: named volume은 기존 동작을 유지합니다. 순수 `docker_run_argv`는 파일 시스템·Docker에 접근하지 않는 포맷 함수로 유지하고 실제 실행 경계인 DockerStdioTools에서 승인합니다. 기존 테스트 설정과 기대값은 한 글자도 바꾸지 않았고 새 테스트만 추가했습니다. ② 연계 대기·계약·DB·다른 역할 파일·새 의존성은 건드리지 않았으며 커밋·push 하지 않았습니다.

### 실패 상황 표 — 최종본

| # | 상황 | 들어오는 값/상태 | 기대 결과 (상태값·에러·DB 행) | 테스트 이름 | 결과 |
|---|---|---|---|---|---|
| 1 | 허용 루트 없음 | 빈 allowed_data_roots와 bind | ValueError / 실행 경계에서는 환경 오류, 프로세스 시작 안 함 | test_bind_requires_allowed_roots, test_bind_invalid_config_never_launches | 통과 |
| 2 | 호스트 제어 경로 | /, C:/, 역슬래시 드라이브 루트, /var/run, /run 및 Windows 혼합 대소문자 | 원본·루트 설정 ValueError | test_bind_control_roots_rejected (7종) | 통과 |
| 3 | 정상 데이터 경로 | 허용 루트 아래 파일·디렉터리·루트 자체 | 정규 경로 반환, 실제 Docker 읽기 성공·쓰기 EROFS·close 뒤 0개 | test_bind_allowed_descendant (3종), test_docker_bind_allowed_root | Windows 실제 Docker 통과, Linux 파일 검사 통과·Docker만 skip |
| 4 | 비슷한 접두사 | data 루트 밖 data2 | ValueError | test_bind_sibling_prefix_rejected | 통과 |
| 5 | 상위 이동 | /와 역슬래시의 .. | 정규화로 숨기지 않고 거절 | test_bind_parent_traversal_rejected (2종) | 통과 |
| 6 | 링크·junction | 원본·조상·허용 루트가 링크, reparse 속성 | ValueError | test_bind_links_rejected (3종), test_bind_reparse_flag_rejected | 통과 |
| 7 | Windows 경로 표기 | 대소문자·역슬래시/슬래시, 비슷한 형제 경로 | 정상 원본 허용·형제 거절 | test_bind_windows_path_forms (2종) | Windows 통과, Linux 전용 사유로 skip |
| 8 | 확인 불가 경로 | 없음·타 OS 경로·UNC·device·drive-relative·권한 거절 | ValueError | test_bind_uncheckable_paths_rejected (6종) | 통과 |
| 9 | 검사 뒤 원본 변경 | 생성 후 start 전에 링크로 교체 | 환경 오류, closed·process 없음, 반복 close 안전 | test_bind_rechecked_before_start | 통과 |
| 10 | 다른 호스트 경로 공간 | 원격 DOCKER_HOST/컨텍스트·Linux 컨테이너 워커 | bind 거절, 프로세스 시작 안 함 | test_bind_remote_daemon_rejected, test_bind_daemon_context_checked, test_bind_container_worker_path_space, test_bind_invalid_config_never_launches | 통과 |
| 11 | 기존 volume·수명·회수 | 기존 정상/timeout/취소/워커 kill·재시도 | 기존 환경 오류·회수·잔여 0·attempt 상한 유지 | 기존 Docker 통합 13건 (test_docker_isolation, test_docker_worker_kill_reclaim 등) | Windows 전부 통과, Linux Docker CLI 없음 skip |

- 확인: Windows `./scripts/test.ps1` **직전 332 → 367 passed, 실패 0·skip 0**, 실제 Docker 통합 **14건** 실행. Linux `python:3.12-slim` 읽기 전용 저장소를 /work에 복사하고 일반 사용자로 `uv sync --frozen` → `uv run pytest -rs`: **직전 314 passed/18 skipped → 346 passed/21 skipped, 실패 0**. skip은 Docker CLI 없음 14건 + Windows 전용 7건입니다. 기존 XDG_RUNTIME_DIR RuntimeDirWarning 1건이 있습니다. Docker 소켓은 마운트하지 않았고 복사본 코드를 따로 고치지 않았습니다. backend 전체 Ruff·범위 파일 형식·diff 검사 통과.
- 정리: 이번 테스트 전용 컨테이너·이미지·volume 잔여 0개를 확인했습니다. 경계를 확인한 저장소 테스트 캐시 8곳과 종료한 pytest 임시 폴더 3곳을 정리했습니다. 다른 Docker 자원·기존 OS 임시 폴더는 건드리지 않았습니다.
- 남은 위험: **Linux 호스트 실제 Docker 검증: 못 했음. 배포 전 일회용 VM 또는 CI 러너에서 확인 필요**. 호스트와 워커가 다른 경로를 보는 구성은 bind 미지원이며 named volume을 쓰거나 같은 경로 공간의 신뢰한 워커가 필요합니다. 로컬 endpoint가 실제 로컬 daemon을 가리킨다는 운영 전제가 있으며 원격으로 전달한 소켓은 지원하지 않습니다. 검사 직후 Docker daemon이 bind를 여는 사이의 호스트 경로 교체를 원자적으로 막는 API는 없으므로, 데이터 전용 루트와 그 조상은 신뢰한 관리자만 변경할 수 있어야 합니다. 넓은 일반 디렉터리를 데이터 루트로 지정하지 마세요. 컨테이너의 readonly는 호스트 관리자 변경을 막지 않습니다.

## 2026-11-24 · Codex · taemin (풀이별 Docker MCP 격리 — ① 테스트 서버)
- 한 일: AGENTS.md 9번을 먼저 읽었습니다. 대기 중인 span.error 코드·② 로더/실제 서버 이미지·sa_env_checks·P-05·채점 규약은 수정하지 않았습니다. ①의 eng_stdio_server.py만 넣은 임시 테스트 이미지로 Docker stdio 경로를 구현했습니다. 계약·DB·마이그레이션·새 Python 의존성·다른 역할 파일·기존 테스트 기대값을 바꾸지 않았습니다. Docker CLI가 있는 신뢰한 워커에서만 실행하며 Docker 실패 시 로컬 실행으로 되돌아가지 않습니다.
- 설정: 새 `engine/eng_docker.py`의 DockerServer(image, arguments, mounts, environment, entrypoint, memory_mb, cpus, pids_limit), ReadOnlyMount(source,target,kind='bind'/'volume'), DockerStdioConfig(servers, scope, docker, timeout_sec, control_timeout_sec)로 받습니다. 이미지 이름은 실행 전에 로컬 image ID로 해석하고 `--pull=never`로 그 ID를 실행합니다. 시험 이미지를 ② 이미지로 바꾸는 것은 설정 교체 자리만 준비했고 실제로 교체하지 않았습니다. scope는 같은 DB/실행 환경의 워커가 공유하는 고유한 비밀이 아닌 식별자여야 합니다.
- 격리: StdioTools를 재사용한 DockerStdioTools가 `docker run -i --rm`을 실행합니다. `--network none --init --read-only --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges`, 기본 메모리 128MiB(동일 memory-swap), CPU 1개, pids 64개, 제한된 /tmp tmpfs를 적용합니다. 모든 설정 데이터 마운트는 readonly이며 Docker 제어 소켓·컨테이너 제어/실행 경로에는 마운트할 수 없습니다. 부모 API 키/DATABASE_URL은 CLI와 MCP 컨테이너에 상속하지 않습니다. 컨테이너 env는 LANG/LC_ALL/TZ/PYTHONUTF8만 명시할 수 있고 설정 dict를 나중에 바꿔 키를 넣지 못하게 복사·동결합니다. Docker 컨텍스트 경로/접속 설정은 호스트 CLI에만 제공하고 컨테이너에는 넘기지 않습니다. CLI 설정의 proxy 자동 주입도 빈 값으로 차단합니다.
- 수명·회수: worker가 trial/attempt/job/lease 식별자를 세션에 넘깁니다. 이름에는 trial/attempt/UUID를 쓰고 scope/kind/trial/attempt/job/lease 라벨을 붙입니다. close는 CLI 종료 전후에 해당 이름·scope의 컨테이너를 제거하고 남은 대상을 확인합니다. `queue.reclaim`에 선택적인 cleanup_expired hook을 추가해 만료 임대 행을 잠근 상태에서 컨테이너 정리를 먼저 수행합니다. 실패하면 DB 회수도 롤백하므로 새 워커에 넘기지 않습니다. run_once는 Docker 설정의 hook에 같은 DB 연결을 넘깁니다. 해당 scope의 라벨을 현재 DB 임대와 비교해 만료·지난 임대·종료/없는 job의 고아만 정리하고 유효한 현재 임대는 보존합니다. 만료 작업이 0개여도 검사해 Docker 생성 요청이 늦게 반영된 고아도 다음 reclaim에서 제거합니다. 실행/제어 명령은 각각 시간 상한을 가지며 자동 무한 정리 재시도는 없습니다.

### 실패 상황 표 — 최종본

| # | 상황·입력 | 기대 결과 / 확인한 결과 | 테스트 이름 | 결과 |
|---|---|---|---|---|
| 1 | 이미지 없음·실행 파일 없음·bind 원본 없음 | env_mcp_server_down, 세션 시작 거절·잔여 0 | test_docker_start_failure (3종) | Windows 실제 Docker 통과 |
| 2 | 초기화 무응답 | 환경 오류, 세션 폐기·컨테이너 0 | test_docker_initialize_timeout | 통과 |
| 3 | 정상 워커 풀이 | finished/done, 모델 비용 2행, close 후 0 | test_docker_worker_round_trip | 통과 |
| 4 | 별도 워커 kill 후 임대 만료 | run_once reclaim에서 옛 컨테이너 먼저 제거·pending/queued 복구 확인, 새 attempt=2 완료·비용 3행·잔여 0 | test_docker_worker_kill_reclaim | 통과 |
| 5 | 과거 임대·현재 임대가 함께 존재 | 선택한 과거 임대만 제거, 현재 세션 호출 성공 | test_docker_reclaim_preserves_other_lease | 통과 |
| 6 | DB 현재 임대가 유효 | 고아 검사 후에도 현재 컨테이너 유지 | test_docker_reclaim_preserves_current_db_lease | 통과 |
| 7 | 종료한 job의 컨테이너가 늦게 생성됨 | 만료 job 목록이 비어 있어도 다음 reclaim에서 제거, DB 결과/비용 유지 | test_docker_reclaim_sweeps_late_orphan | 통과 |
| 8 | 컨테이너 내부 TCP·마운트 파일 append | ENETUNREACH/EROFS, 원본 frozen 유지 | test_docker_isolation | 통과 |
| 9 | 부모 키 설정·자원 검사 | 키 미전달, NetworkMode none/ReadonlyRootfs/Init/128MiB/1CPU/pids64 확인 | test_docker_isolation | 통과 |
| 10 | 같은 trial의 재시도·동시 세션 | 이름 2개와 lease 라벨 1/2 구분, 각 close 후 0 | test_docker_retry_names_unique | 통과 |
| 11 | 도구 호출 timeout/취소 | 환경 오류/RunCancelled, 세션 정리·잔여 0 | test_docker_call_abort (2종) | 통과 |
| 12 | Docker 정리 오류 모의 | 회수 롤백으로 leased/running 유지, daemon 복구 후 재회수 가능 | test_docker_reclaim_failure_blocks_requeue | 통과 |
| 13 | 컨테이너 env에 키 요청·설정 사후 변경 | 등록 거절·검증한 설정 불변 | test_docker_secret_environment_rejected / test_docker_environment_snapshot | 통과 |
| 14 | Docker CLI/daemon 없음 | Docker 통합 검사만 이유와 함께 skip | docker_cli fixture + Linux 전체 -rs 출력 | Docker CLI 없음 13건 skip 확인 |
| 15 | Docker 없는 Linux argv 생성 | Linux 절대 경로(공백 포함) RO 마운트·network none·read-only·init·메모리/CPU/pids 상한이 모두 있어야 함 | test_linux_docker_argv_without_docker (기본/사용자 자원값 2종) | Windows·Linux 통과, Docker/외부 프로세스 미사용 |

- 검증: 이전 Windows **314 passed → 최종 332 passed, 실패 0건·skip 0건**, `332 passed in 107.63s`. 기존 314개 + 신규 18개이며 Windows에서는 Docker 통합 검사 13개를 모두 실제 실행했습니다. Linux python:3.12-slim 일반 사용자/읽기 전용 저장소 복사본 전체는 **314 passed, 18 skipped, 1 warning in 36.37s**, 실패 0건입니다. skip은 Docker CLI 없음 13건 + 기존 Windows Job 전용 5건이며 이유를 출력했습니다. XDG_RUNTIME_DIR 경고는 이전과 같습니다. argv 순수 함수 단위 2건은 양쪽 모두 실행했고 subprocess.run/Popen 호출 자체를 금지했습니다. Linux 데이터 경로(공백 포함)와 network none·readonly 마운트·read-only root·init·메모리/CPU/pids 및 사용자 지정 상한 값이 빠지거나 달라지면 실패합니다. backend 전체 Ruff 0건, 변경 Python 7개 format 검사·diff 검사 통과. 새 테스트를 먼저 추가해 모듈/순수 함수 미구현 오류를 확인한 뒤 구현했습니다.
- 중간 검사: 첫 Docker 검사에서 격리 probe 모드가 아직 없어 신규 테스트가 실패했고 보완했습니다. 그 뒤 Linux 컨테이너의 errno=101을 Windows 호스트의 errno=10051과 비교하던 새 테스트의 플랫폼 가정을 오류 이름 ENETUNREACH/EROFS로 고쳤습니다. 기존 테스트는 수정하지 않았습니다. 늦은 Docker 생성 요청 경합과 현재 유효 임대 보존도 추가로 검증한 뒤 전체 실행을 완료했습니다.
- 테스트 자원: fixture가 메모리 tar로 임시 Dockerfile/서버 컨텍스트를 만들고 UUID 태그·라벨의 전용 이미지/데이터 볼륨을 생성합니다. 종료 시 해당 라벨의 컨테이너만 제거한 뒤 전용 이미지·볼륨을 제거합니다. 최종 docker ps/image ls/volume ls 확인에서 테스트 전용 잔여는 모두 0개였습니다. 최종 저장소 캐시 8개와 확인한 OS pytest 임시 폴더도 삭제했습니다. 전역 prune이나 다른 컨테이너·볼륨·사용자 이미지는 건드리지 않았습니다. 실제 공급자 API/② MCP 서버 호출은 0건입니다.

### 사용 경로

```python
# 신뢰한 실행 설정. 이미지/서버 인자/데이터 경로는 운영자가 지정합니다.
stdio = DockerStdioConfig(
    {"github": DockerServer(
        image="고정한-연습-서버-이미지",
        arguments=("서버가-받는-인자",),
        mounts=(ReadOnlyMount("Docker호스트의데이터절대경로", "/data"),),
    )},
    scope="해당-db-실행환경의-고유-scope",
)
run_once(connect, worker_id, deps=dependencies, stdio=stdio)
```

위 문자열은 설명용 자리표시자이며 그대로 실행하는 명령이 아닙니다. 운영 이미지는 아직 배포하지 않았고 실제 시험 이미지는 테스트 fixture에서만 만들고 삭제합니다. queue.reclaim을 직접 쓰는 운영 경로도 같은 scope/DB의 Docker 정리 hook을 연결해야 합니다. 기본 로컬 stdio 검증 경로는 보존했으며 실제 격리는 DockerStdioConfig를 명시한 경로에만 적용됩니다.

### 검증 제한·자동 승인 거절

- Linux에서도 실제 Docker 통합 검사를 돌리기 위해 테스트 실행기 컨테이너에 `/var/run/docker.sock`을 마운트하는 실행을 준비했지만 자동 승인 검토가 거절했습니다. 사유는 테스트 컨테이너가 호스트 Docker daemon을 광범위하게 제어할 수 있는 권한 경계를 노출한다는 것입니다. 이후 사용자가 **소켓을 마운트하지 말고 마무리**하도록 결정했습니다. 거절된 작업을 TCP proxy나 다른 경로로 우회하지 않았고 다시 소켓 마운트 승인을 요청하지 않습니다. **Linux 안에서 Docker 통합 13개를 실제 실행했다고 주장하지 않습니다.** 대신 docker_run_argv를 순수 함수로 분리하고 subprocess.run/Popen을 실행하면 실패하게 한 단위 테스트에서 Linux 경로·모든 필수 격리/자원 옵션의 존재와 값을 검사합니다.

### 남은 위험·다음 단계

- **Linux 호스트 실제 Docker 검증: 못 했음. 배포 전 일회용 VM 또는 CI 러너에서 확인 필요**
- 모든 워커가 죽거나 daemon이 멈춘 동안 즉시 컨테이너가 없어지는 보장은 없습니다. 다음 run_once/reclaim에서 정리하며 daemon 정리 실패는 오류로 드러내고 DB 재임대를 보류합니다. 매우 늦은 생성 요청도 다음 reclaim에서 재검사하므로 운영 워커의 반복 실행/정리 호출이 필요합니다. 같은 DB/daemon의 워커는 동일한 고유 scope를 사용해야 하고 다른 DB/실행 환경과 scope를 공유하면 안 됩니다.
- 원본 데이터 경로는 신뢰한 운영자가 정한 연습 데이터만 지정해야 합니다. 이 단계는 데이터 내용·해시/버전 검수나 이미지의 신뢰성 검토를 대신하지 않습니다. 실제 ② 이미지 digest/데이터 고정·sa_env_checks·P-05는 AGENTS 9번대로 대기합니다. Docker는 별도 VM급 격리를 의미하지 않으며 daemon/커널의 신뢰가 필요합니다.
- 기존 span.error 원문 기록, 원인 미분류 소진 trial, 실험 종료 게이트 제안 등 ②/사용자 합의 대기 사항은 그대로입니다. Windows Job의 CLI 등록 전 틈은 남지만 daemon 컨테이너는 독립 라벨 회수로 관리합니다.
- 이번 변경 파일: engine/eng_docker.py(신규 Docker 설정·수명·고아 정리), eng_stdio.py(내부 execution 인자 호환), worker.py(실행 식별자 전달), common/queue.py(선택적 회수 전 정리 hook), workers/eng_main.py(hook·DB 연결 전달), tests/test_eng_docker.py(신규), tests/eng_stdio_server.py(격리 probe), docs/handoff.md·checklist.md(기록). 계약·DB 변경·새 의존성·커밋·push·브랜치 전환은 없습니다.
- 공식 근거: [Docker 실행·제한 옵션](https://docs.docker.com/engine/containers/run/), [docker run의 init/rm/network 옵션](https://docs.docker.com/reference/cli/docker/container/run/), [읽기 전용 마운트](https://docs.docker.com/engine/storage/bind-mounts/).

## 2026-11-24 · Codex · taemin (MCP timeout 환경 오류 분류·span 오류 코드 검토)
- **1번 변경**: eng_stdio._rpc의 초기화/호출 무응답 기한 소진을 기존 `ToolEnvironmentError(reason='env_mcp_server_down')`으로 올리도록 수정했습니다. start에서 TimeoutError를 그대로 재전파하던 별도 catch를 제거해 native OSError 계열 시간 초과도 기존 환경 오류 처리로 들어갑니다. MCP 전용 timeout을 후보의 풀이 시간 초과로 세지 않습니다. advance.JOB_FAILURE_REASONS의 클래스명 `TimeoutError` 대응은 발생 위치를 확정할 수 없어 삭제했고, 명시적으로 기록된 기존 코드 `timeout_wall_clock`만 유지했습니다.
- **2번 보류·제안**: span.error는 계약상 자유 문자열일 뿐 도구 실행 실패용 기존 코드/의미가 정의돼 있지 않습니다. common.first_fail_type의 `tool_error`는 ②의 채점 단계 값이라 span 코드로 그대로 재사용한다는 합의도 없습니다. 사용자 조건대로 loop/계약을 이번에 수정하지 않았습니다. **②와 `span.error='mcp_tool_error'`를 유효한 MCP isError 실행 실패 코드로 합의하고, 오류 원문은 tool_result에만 두는 방식**을 제안합니다. 기술적으로 현재 스키마가 문자열을 받더라도 새 코드의 역할 간 의미를 혼자 확정하지 않았습니다. 코드 전용 error 테스트는 해당 동작을 아직 구현하지 않아 추가하지 않았고 기존 isError 회복 테스트는 그대로 유지했습니다.

### 실패 상황 표 — 최종본

| # | 상황·입력 | 기대 결과 | 테스트 이름 | 결과 |
|---|---|---|---|---|
| 1 | MCP 초기화 무응답 3회 | job failed/3·last_error=env_mcp_server_down, 모델/신규 비용 0, 수동 재개 거절 후 trial error/env_error, DB 분석 단위 제외 | test_mcp_initialize_timeout_exhaustion_is_environment_error | 통과 |
| 2 | 초기화/호출 무응답·손자 무응답 | 환경 오류, closed·트리 정리, 호출 전 받은 비용 보존 | test_initialize_timeout / test_concurrent_call_rejected / test_call_failure_is_saved[call_timeout-env_mcp_server_down] / test_process_tree_abort[timeout] | 통과 |
| 3 | 과거 job.last_error=TimeoutError | 발생 위치 추정 없이 UnmappedFailureError, 상태/원래 오류 보존 | test_resume_unknown_failure_is_reported[TimeoutError] | 통과 |
| 4 | 명시적 timeout_wall_clock 기록·실제 루프 시간 소진 | 기존 timeout 결과/실패 분류 유지 | test_resume_exhausted_is_terminal[timeout_wall_clock-timeout_wall_clock] / 기존 loop timeout 검사 | 통과 |
| 5 | span 오류 코드 미합의 | 새 코드·원문 저장 위치 변경 보류, ② 합의할 코드 제안 | 구현 안 함, 기존 isError 회복 검사 유지 | 보류 |

- 검증: 이전 Windows **312 passed → 314 passed, 실패 0건**(`314 passed in 76.20s`), Linux python:3.12-slim의 읽기 전용 저장소 복사본에서 일반 사용자 uv sync --frozen → uv run pytest는 **309 passed, 5 skipped, 1 warning in 45.13s**, 실패 0건입니다. 기존 Windows Job 전용 5개 skip과 XDG_RUNTIME_DIR 경고 1건은 동일합니다. backend 전체 Ruff·변경 실행 코드/회귀 테스트 format·diff 검사 통과. 새 통합 테스트를 먼저 추가해 기존 TimeoutError 전파로 실패하는 것을 확인한 뒤 구현했습니다. 분석 제외는 prereg 문자열 검사뿐 아니라 DB `analysis_units`가 `(included=false, exclude_reason='env_error')`를 돌려주는 것까지 확인했습니다.
- 바꾼 파일: engine/eng_stdio.py(MCP 기한 소진 환경 오류), engine/advance.py(모호한 클래스 대응 제거), tests/test_eng_stdio.py(새 요구에 맞춘 MCP timeout 기대만 변경), tests/test_eng_resume.py(명시적 timeout 코드/과거 클래스명 구분·초기화 소진 통합 검사), docs/handoff.md(이 기록). conftest/worker/eng_main/loop/계약/DB/다른 역할 파일은 이번에 수정하지 않았습니다. 커밋·push·브랜치 전환 없음.
- 남은 위험: 코드 합의 전이므로 span.error에 도구 오류 원문이 들어가는 기존 문제는 **아직 남아 있습니다**. 과거 TimeoutError 클래스명만 남은 소진 작업은 원인을 복원할 수 없어 자동 종결하지 않고 Unmapped로 보고합니다. MCP 원인을 확정할 자료가 있을 때만 사람이 검토해야 합니다. 실제 모델·외부 MCP/API 호출은 없고 이번 수정으로 재시도·재개 상한이나 prereg 정책을 바꾸지 않았습니다.

## 2026-11-24 · Codex · taemin (워커 stdio 연결·도구 실패 피드백·수동 재개)
- 한 일: 사용자 승인에 따라 `engine/loop.py`의 ToolExecutionError 경로와 `eng_stdio.StdioTools`의 isError=true 처리를 연결했습니다. 유효한 실패 콘텐츠는 예외로 모델 루프에 전달하되 세션은 ready를 유지합니다. 루프는 기존 자유 문자열 `span.error`에 오류 텍스트를 넣고 `tool_result`/tool 메시지에도 동일 텍스트를 넣어 대화를 계속합니다. 새 trace 필드·오류 코드·enum·계약·DB 변경은 없습니다. 빈 content·비텍스트 content·JSON-RPC error·다른 id·잘못된 JSON·서버 종료는 기존처럼 환경 오류와 세션 폐기를 유지합니다.
- 워커 연결: `LocalStdioConfig({서버명: 신뢰한 argv}, timeout_sec=...)`를 추가했습니다. `run_once(..., deps=..., stdio=설정)` → `run_trial` → `_execute_trial` 경로에서 DB 스냅샷에 있는 MCP 조회 도구만 서버별로 모아 새 StdioTools를 with/ExitStack으로 엽니다. 설정·예산·스냅샷 검사를 통과하고 trial running을 커밋한 뒤, 모델 호출 전에 초기화/목록/스키마 검사를 마칩니다. 준비 실패도 run_trial의 복구 경로에 들어가며 모델 호출은 0회입니다. 완료/오류/취소 때 세션을 최종 DB 저장 전에 닫습니다. 후보/모델/DB 메타데이터에서 임의 실행 명령을 만들지 않습니다. 실제 유료 모델이나 ② 서버를 기본 실행하지 않으며, 로컬 명령 설정은 운영자가 명시해야 합니다.
- 임대 상실: run_once의 `lost.is_set`을 cancel_signals에 직접 넘기고 기존 deps.cancelled도 함께 확인합니다. heartbeat는 기본 20초(기존 정책), 클라이언트는 전달받은 신호를 약 20ms 간격으로 확인하므로 신호 설정 후 MCP timeout까지 기다리지 않습니다. 실제 DB lease_until을 만료시키고 heartbeat가 renew 실패를 감지하는 통합 테스트에서 MCP 상한 10초 대신 3초 이내 RunCancelled·세션 종료를 확인했습니다. 옛 결과·trace는 0행, 이미 받은 모델 비용은 1행 유지됐고 만료 회수 뒤 trial pending/attempt=2·job queued가 됐습니다. 실제 임대 만료에서 감지까지의 지연은 heartbeat 주기·DB 응답에 좌우되므로 즉시 감지를 보장하는 표현은 쓰지 않습니다.
- 수동 재개: `advance.resume_failed_trial(conn, trial_id)`는 IDLE 연결의 짧은 트랜잭션에서 job → experiment → trial 순서로 잠그고 lock/statement timeout 5초를 적용합니다. 같은 최신 failed job만 queued로 바꾸며 attempts·last_error·trial attempt·비용은 초기화하지 않습니다. 이미 queued/leased이면 재개하지 않은 결과를 반환하고, 다른 활성 작업이 있으면 거절합니다. 두 연결이 같은 trial을 동시에 재개해도 새 job은 생성되지 않고 resumed=True는 한 번뿐입니다. 공통 `TRIAL_JOB_MAX_ATTEMPTS=3`을 사용해 run_once도 3을 넘는 상한 설정을 거절합니다. 자동 재개 호출·상한 초기화·새 run_no 생성은 없습니다.
- 소진 종결: 사용자 확인대로 새 failed 상태 대신 기존 `trial.status='error'`를 씁니다. 재개 함수 호출 시 이미 3회를 소진했고 원인을 대응할 수 있으면 같은 트랜잭션에서 outcome_reason·기존 prereg 기반 run_outcome·finished_at을 기록하고 `on_trial_finished`로 기존 다음 단계 게이트를 확인합니다. 작업은 failed/attempts=3으로, job.last_error와 비용은 그대로 남습니다. 종결 커밋을 롤백시키지 않도록 예외 대신 `ResumeResult(resumed=False, exhausted=True)`로 재개 거절을 반환합니다. 현재 자동 워커의 기존 failed/pending 처리 자체는 바꾸지 않았으므로, 소진 종결은 사람이 이 함수를 호출할 때 수행됩니다. 재개 거절 뒤 대상 실험에 pending이 0개가 되는 경우를 실제 DB로 검증했습니다.

### 마지막 작업 오류 대응표 — 코드 한 곳

`engine/advance.py:JOB_FAILURE_REASONS`만 대응표를 관리합니다. 현재 저장소의 이전 ToolEnvironmentError 발생처는 기본 MCP 오류를 사용하는 stdio이므로 과거 클래스명 기록을 호환합니다. 새 워커 기록은 ToolEnvironmentError의 reason을 직접 보존하고, lost가 설정된 RunCancelled는 env_worker_lost로 식별합니다. 수동 재개/종결은 기존 last_error를 덮어쓰지 않습니다.

| job.last_error | 기존 outcome_reason |
|---|---|
| ToolEnvironmentError / env_mcp_server_down | env_mcp_server_down |
| lease_expired / LeaseLost / env_worker_lost | env_worker_lost |
| TimeoutError / timeout_wall_clock | timeout_wall_clock |

- **임의 대응하지 않은 원인**: RuntimeError, ValueError, TypeError, NotImplementedError, CostPersistenceError, CostConflictError, OperationalError/InterfaceError 등 DB 오류, lost가 확인되지 않은 RunCancelled, NULL 및 표에 없는 모든 분류입니다. 엔진 설정/비용 저장 오류를 agent_crash나 연습 DB 오류로 바꾸면 잘못된 통계가 되므로 추정하지 않았습니다. 상한 소진 시 이들은 `UnmappedFailureError.classification`으로 보고하고 상태를 보존합니다. 따라서 이 경우에는 pending이 남을 수 있으며 **"모든 원인의 pending 제거 완료"를 주장하지 않습니다**. RuntimeError/ValueError/CostPersistenceError/NULL의 거절·원본 보존 테스트를 추가했습니다. 원인 확인 또는 팀이 합의한 기존 값 대응이 더 필요합니다.
- **③ 통계 한 줄**: 현재 예시 prereg에서 env_mcp_server_down/env_worker_lost는 env_error → retry_then_exclude이며 DB analysis_units는 해당 후보 쌍을 제외합니다. timeout_wall_clock은 timeout → 실패로 셉니다. 실제 실험은 그 실험의 prereg.outcome_rules.env_error_reasons를 그대로 따릅니다. 정책·③ 계산 코드는 수정하지 않았고 실제 통계 리포트 생성 완료를 주장하지 않습니다.

### 실패 상황 표 — 최종본

| # | 상황·입력 | 기대 결과 / 확인 결과 | 테스트 이름 | 결과 |
|---|---|---|---|---|
| 1 | isError=true 후 같은 세션으로 재호출 | ready 유지, 실패 텍스트 피드백, 다음 성공·최종 답변, 환경 오류 span 없음 | test_iserror_then_success_and_trace / test_worker_iserror_is_not_environment_failure | 통과 |
| 2 | 빈/잘못된 응답·다른 ID·서버 종료 | 기존 환경 오류·폐기 유지 | 기존 test_bad_response_closes_session의 나머지 5종 | 통과·기존 본문/나머지 사례 무수정 |
| 3 | 워커 stdio 정상 연결 | worker가 세션 생성·종료, finished/done, trace 3행·비용 2행 | test_worker_creates_and_closes_stdio_session | 통과 |
| 4 | 같은 설정으로 두 풀이 | 각 풀이에 서로 다른 새 세션, 둘 다 종료 | test_worker_session_is_per_trial | 통과 |
| 5 | MCP 시작 실패 3회 | 모델 0회·비용 0행, 기존 복구·상한으로 failed/3 | test_worker_setup_failure_is_recovered | 통과 |
| 6 | MCP 대기 중 실제 DB 임대 만료 | heartbeat 상실 신호 후 timeout 전 취소·세션 정리, 회수·비용 보존 | test_worker_lost_interrupts_stdio_wait | 통과 |
| 7 | 성공 응답 뒤 최종 인계 예외 | trace/결과 롤백, pending 복구, 비용 2행·세션 정리 | test_worker_stdio_handoff_rollback | 통과 |
| 8 | attempts=1인 failed 작업 수동 재개 | 동일 job 1→2→3 누적, 재실패 후에도 상한 초기화 없음 | test_resume_preserves_attempt_budget | 통과 |
| 9 | 두 연결 동시 재개 | queued 1개, 새 job 없음, 한 호출만 resumed=True | test_resume_concurrently_once | 통과 |
| 10 | 3회 소진 MCP/임대/timeout | 재개 거절·error 종결·last_error/비용 보존, pending 0 | test_resume_exhausted_is_terminal (3종) | 통과 |
| 11 | 대응할 수 없는 소진 원인 | 명시적 오류·원인 분류 보존, 임의 종결 없음 | test_resume_unknown_failure_is_reported (4종) | 통과 |
| 12 | 중단/완료/없는 trial | 재개 거절·추가 작업 없음 | test_resume_invalid_state (3종) | 통과 |
| 13 | 종결 후 다음 단계 트랜잭션 실패 | error 전이 롤백, failed job/시도 횟수 보존 | test_resume_transaction_rollback | 통과 |
| 14 | 상한 4로 워커 호출 | 작업 임대 전에 거절 | test_worker_cannot_raise_global_attempt_limit | 통과 |
| 15 | 중복 임대·강제 종료·DB 단절 등 | 기존 복구/비용/펜싱 유지 | 기존 전체 큐·비용·엔진 검사 | 통과 |

- **요구 변경으로 기존 테스트 1건 교체**: 사용자 승인에 따라 test_bad_response_closes_session의 tool_error 사례만 제거했습니다. 이유는 isError=true의 의미 변경이며, 이전 기대 "환경 오류·세션 폐기" → 새 기대 "같은 세션 재호출 성공·대화 계속·trace 도구 오류 기록"입니다. bad_json/empty/wrong_id/bad_content/exit와 기존 테스트 본문은 한 글자도 바꾸지 않았고, 다른 기존 테스트는 수정하지 않았습니다.
- 검증: 이전 Windows **292 passed → 312 passed, 실패 0건**(`312 passed in 60.39s`). Linux python:3.12-slim의 읽기 전용 저장소 복사본에서 일반 사용자 uv sync --frozen → uv run pytest는 **307 passed, 5 skipped, 1 warning in 46.05s**, 실패 0건입니다. Windows Job 전용 5개만 skip, XDG_RUNTIME_DIR 경고는 이전과 같습니다. 기존 1건 교체 + 신규 20건(워커 6·재개 14)입니다. 테스트 선작성 후 LocalStdioConfig/재개 함수가 없어 실패하는 것을 먼저 확인했습니다. backend 전체 Ruff 0건, 변경된 실행 코드·새 테스트 등 7개 format 검사·diff 검사 통과. 기존 advance.py는 범위 밖의 포맷만 바꾸는 수정을 피했고 추가 코드의 Ruff check는 통과했습니다. 실제 모델·외부 MCP/API 호출·② 파일 수정·새 의존성·계약·마이그레이션 변경 없음.

### 실험 종료 시 미처리 pending 정리 — 제안만

- `advance.on_reports_done`에서 done 전환 전에 "failed run_trial job + pending trial"을 확인하고 정상 done을 거절하는 종료 게이트를 두는 방안을 제안합니다. 사람이 재개를 포기하고 종료를 선택한 경우 별도 명시적 정리 함수가 상태를 잠근 뒤 `stop_experiment(..., 'job_failed')`로 실험을 failed로 끝내고 남은 pending은 기존 규칙대로 cancelled로 정리할 수 있습니다. 이 경우 원인을 알 수 없는 trial을 후보 실패로 꾸며 넣지 않고 last_error·비용도 보존합니다. 현재 P-08은 채점/분석 작업 실패만 실험 failed로 정하므로 이 확대 정책은 합의 후 구현해야 합니다. 이번에는 사용자 요청대로 제안만 남겼습니다.
- **3회 소진 뒤에도 다시 실행하는 새 정책은 이번에 만들지 않았습니다. 필요해지면 총시도 한도·사람 승인 기록을 별도로 정합니다.**

### 남은 위험·사용 범위

- 신뢰한 명령을 제공한 run_once/run_trial 경로에는 실제로 연결됐지만 배포용 반복 워커 진입점·registry 기본 설정·UI/API 운영 화면은 이번 범위 밖입니다. `resume_failed_trial`도 사람이 호출하는 내부 함수이며 엔드포인트는 만들지 않았습니다.
- 소진 종결은 명시적 재개 함수 호출 시 수행합니다. 원인 미분류·DB 실패·운영자 미호출에서는 pending이 남을 수 있으며 이를 숨기지 않습니다. 자동 무한 재개로 이를 덮지 않았습니다. 대응표의 과거 ToolEnvironmentError 매핑은 현재 저장소 발생처 기준입니다. 외부 코드에서 다른 reason으로 같은 옛 클래스명만 저장한 이력이 있으면 먼저 검토해야 합니다.
- 기본 heartbeat 20초와 DB 응답 지연은 실제 상실 감지 시간을 좌우합니다. 신호가 설정되면 즉시 취소 확인 경로를 타지만 DB 호출 자체의 강제 중단 기능을 추가한 것은 아닙니다. 사용자 취소를 StdioTools의 신호에 넣지 않고 DB 상태만 바꾸는 외부 경로는 기존 단계 사이 검사를 따릅니다.
- Windows Job 생성·등록 사이 suspended 자식 잔존 틈, POSIX 워커 강제 종료 시 자식 자동 정리 부재, 파일/네트워크 비격리, 비용 커밋 전 사망 구간은 여전히 남습니다. Docker·② 실제 서버·데이터/이미지 환경 검사는 다음 단계입니다.
- 이번 변경 파일: engine/advance.py(수동 재개·대응표·상한), loop.py(도구 실패 피드백), worker.py(세션 수명), eng_stdio.py(isError/로컬 설정), workers/eng_main.py(lost 주입·정확한 실패 분류), tests/eng_stdio_server.py(실패 후 성공 모드), test_eng_stdio.py(승인한 1건 교체), test_eng_worker_stdio.py(신규), test_eng_resume.py(신규), docs/checklist.md(① 부분 완료), docs/handoff.md(이 기록). 이전 conftest 등 작업은 그대로 보존했습니다. 커밋·push·브랜치 전환 없음.

## 2026-11-24 · Codex · taemin (공용 pg 픽스처 — Linux 소켓 URL 보존)
- 한 일: `backend/tests/conftest.py`의 pgserver 주소 처리만 작은 `database_url(url, dbname)` 함수로 분리했습니다. `urllib.parse.urlsplit(...)._replace(path=...).geturl()`로 DB 경로만 바꾸며 사용자 정보·TCP 호스트/포트·소켓 host query를 보존합니다. pg의 관리자 연결은 /postgres, 마이그레이션·yield는 /e2e URL을 사용합니다. 픽스처 이름·scope·반환값의 PostgreSQL URL 문자열 형식은 유지했습니다. key=value conninfo는 사용하지 않습니다.
- 변경 범위: conftest의 URL import/함수와 pg 내 주소 생성, 새 `tests/test_eng_conftest_url.py`, 이 기록만입니다. `common/db.py`의 URL 검사, 다른 기존 테스트·마이그레이션·계약·체크리스트·의존성 파일은 이번에 수정하지 않았습니다. 기존 미커밋 stdio 작업은 보존했습니다. 커밋·push·브랜치 전환 없음.
- 검증: 테스트를 먼저 추가해 helper 미구현으로 import 오류가 나는 것을 확인한 뒤 구현했습니다. Windows 전체는 **288 passed → 292 passed, 실패 0건**(`scripts/test.ps1`, `292 passed in 59.86s`). Linux `python:3.12-slim`(Debian 13, Python 3.12.16)에서는 **287 passed, 5 skipped, 실패 0건**, `287 passed, 5 skipped, 1 warning in 32.88s`입니다. Windows Job 전용 5개만 skip됐습니다. backend 전체 Ruff 0건, 변경 Python 2개 format 검사·git diff --check 통과. 실제 모델·외부 API 호출은 없습니다. 컨테이너에는 기존 lock의 패키지를 uv sync --frozen으로 설치했으며 저장소 의존성 추가는 없습니다.

### 실패 상황 표 — 최종본

| # | 상황 | 입력/상태 | 기대 결과 | 테스트 이름 | 통과 여부 |
|---|---|---|---|---|---|
| 1 | Windows TCP URL | 사용자 정보·포트·sslmode query 포함 | /postgres만 /e2e로 교체, 나머지 보존 | test_windows_url_changes_only_database | Windows·Linux 통과 |
| 2 | Linux 소켓 URL | postgresql://postgres:@/postgres?host=/tmp/tmpabc | postgresql://postgres:@/e2e?host=/tmp/tmpabc | test_socket_url_preserves_host_query | Windows·Linux 통과 |
| 3 | 제품 DB 설정 검사 | 위 두 주소를 변환해 DATABASE_URL로 설정 | db.get_database_url 통과, URL 문자열 유지 | test_database_url_passes_product_validation (2종) | Windows·Linux 통과 |

- 큐 running 복구·재시도·중복 워커·비용·트랜잭션은 URL을 바꾸는 순수 함수의 변경 범위가 아니며 동작을 수정하지 않았습니다. 해당 기존 검사는 양쪽 OS 전체 실행에 포함됐습니다. Linux에서 기존 제품 DB 연결/커밋/롤백 검사도 통과해 key=value conninfo 변경에 따른 4건의 DatabaseConfigurationError가 발생하지 않았습니다.

### Linux 재현 명령 — 저장소 파일 그대로 실행

저장소는 /src에 읽기 전용 마운트하고 /work로 복사합니다. 가상환경·Git·node_modules·캐시·비밀 환경 파일은 복사하지 않습니다. slim 이미지의 실행 라이브러리와 uv 설치/복사 준비만 root로 하고, uv sync --frozen → uv run pytest는 새 일반 사용자로 실행합니다. 실행 전후 cmp로 conftest가 원본과 같은지 검사합니다. 컨테이너 복사본의 conftest를 따로 수정하는 단계는 없습니다.

```powershell
$pgLinuxScript = @'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends libicu76 libxml2 libxslt1.1 libldap2 liblz4-1 libpq5 >/dev/null
python -m pip install --no-cache-dir -q uv
useradd --create-home --shell /bin/bash slotagent_test
mkdir /work
tar -C /src --exclude=.git --exclude=.venv --exclude=node_modules --exclude=__pycache__ --exclude=.pytest_cache --exclude=.ruff_cache --exclude=.env --exclude=.aws --exclude=.codex -cf - . | tar -C /work -xf -
chown -R slotagent_test:slotagent_test /work
cmp /src/backend/tests/conftest.py /work/backend/tests/conftest.py
runuser -u slotagent_test -- bash -c 'set -euo pipefail; cd /work/backend; uv sync --frozen; uv run pytest'
cmp /src/backend/tests/conftest.py /work/backend/tests/conftest.py
'@
docker run --rm --name slotagent-conftest-url-check -v 'D:/final_project:/src:ro' python:3.12-slim bash -c $pgLinuxScript
```

### 남은 위험·팀 공지

- conftest.py는 모든 역할이 함께 쓰므로 ②③④의 DB 테스트에도 영향을 줍니다. 픽스처 인터페이스는 유지했고 현재 저장소의 양쪽 OS 전체 테스트는 통과했지만, 각 역할의 미병합 테스트까지 검증한 것은 아닙니다.
- 팀에 알릴 한 줄: **공용 pg 픽스처의 DB명 변경을 URL path 교체로 수정해 Linux 소켓 host query를 보존했습니다. pg 이름·PostgreSQL URL 반환 형식은 유지했으며 Windows 292 passed / Linux 287 passed·5 skipped로 확인했습니다.** 실제 메시지 전송은 하지 않았습니다.
- Linux는 `test_eng_costs.py::test_error_before_model_response_records_no_cost[ValueError]`에서 XDG_RUNTIME_DIR 미설정에 따른 platformdirs RuntimeDirWarning 1건이 있었으며 /tmp/runtime-1000으로 대체됐습니다. 실패는 아닙니다. Docker 이미지 태그와 OS 패키지 저장소는 시간에 따라 바뀔 수 있으므로 재현 시 동일 환경 확인이 필요합니다.

## 2026-11-24 · Codex · taemin (eng_stdio 보완 — 프로세스 트리·종료 실패·스키마 비교)
- 한 일: 이번 수정은 `engine/eng_stdio.py`, `tests/test_eng_stdio.py`, `tests/eng_stdio_server.py`, 이 기록만입니다. loop/worker/eng_main/계약/DB/체크리스트는 이번에 수정하지 않았습니다. 작업 시작 때 이미 남아 있던 이전 stdio 구현·체크리스트·인계 기록 변경은 보존했습니다. 새 의존성·커밋·push·브랜치 전환 없음.
- Windows 트리: 새 의존성 없이 ctypes로 익명·비상속 Job Object를 만들고 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`를 설정합니다. 자식은 `CREATE_NO_WINDOW | CREATE_SUSPENDED`로 생성 → AssignProcessToJobObject → Toolhelp/OpenThread/ResumeThread로 실행 재개합니다. Popen이 주 스레드 핸들을 닫으므로 문서화된 API로 주 스레드를 다시 엽니다. Job 생성/설정/등록/재개 실패는 시작 거절·ToolEnvironmentError로 올리며, 등록 실패한 suspended 자식도 종료합니다. close는 루트가 이미 종료됐어도 TerminateJobObject로 손자 전체를 종료하고 QueryInformationJobObject의 ActiveProcesses=0 및 루트 wait를 확인한 뒤 핸들을 닫습니다. 손자가 Job 핸들을 상속하지 않아 준비 완료 후 워커 강제 종료 때도 마지막 핸들 소멸로 트리가 종료됩니다.
- POSIX 트리: `start_new_session=True`로 생성하고 close에서 루트 PID를 그룹 ID로 `os.killpg(..., SIGKILL)`합니다. 루트가 이미 종료됐어도 그룹 종료를 시도합니다. 현재 실행 환경은 Windows라 POSIX 실제 실행 검증은 **못 했음**입니다.
- 작은 보완: 스키마 비교는 양쪽 최상위 `$schema`만 제외하고 나머지는 그대로 완전 일치시킵니다. 중첩 `$schema`도 비교하며 원본을 변경하지 않습니다. `cancel_signals=(사용자_취소, 임대_상실, ...)`를 추가해 기존 cancelled와 OR 결합하고 시작 전·응답 대기 중 확인합니다. close의 각 정리 단계 오류를 모아, 앞 단계가 실패해도 프로세스/Job 종료 확인·Job 핸들 해제·closed 전이를 수행한 뒤 RuntimeError를 올립니다. 이미 closed이면 다시 close해도 아무 작업도 하지 않습니다. 실제 IO가 계속 살아 있으면 파이프 close가 내부 lock에서 무한 대기하지 않도록 파이프를 닫지 않고 오류로 보고합니다.
- 검증: 이전 전체 **272 passed → 이번 전체 288 passed, 실패 0건**. 최종 출력은 `288 passed in 48.42s` (`scripts/test.ps1`, backend 전체)입니다. backend 전체 Ruff 0건, 지정 Python 3개 format 검사 통과. 기존 31개 stdio 테스트의 기대값은 유지하고 16개를 추가했습니다. 구현 전에 신규 스키마·복합 취소 테스트 3개가 실패함을 확인했습니다. 중간 실행에서 테스트 중간 실행기의 stdout/stdin 상속이 불명확해 트리 테스트 6개가 실패했으며, 서버의 Popen에 stdin/stdout/stderr 상속을 명시한 뒤 트리 관련 7개가 통과했습니다. 그 후 전체 테스트를 통과했습니다. 실제 모델·외부 API 호출은 0건입니다.

### 실패 상황 표 — 최종본

| # | 상황·입력 | 기대 결과 / 확인 결과 | 테스트 이름 | 통과 여부 |
|---|---|---|---|---|
| 1 | stdout을 상속한 손자 서버, 정상 조회 후 close | 루트·손자 종료, IO 정리, closed | test_process_tree_close | 통과 |
| 2 | 실행기 먼저 종료, 손자만 파이프 유지 | 루트 생존 여부와 무관하게 트리 종료, close 성공 | test_exited_launcher_tree_close | 통과 |
| 3 | 손자 호출 무응답, timeout/취소 | TimeoutError/RunCancelled 유지, 손자 종료·closed | test_process_tree_abort (2종) | 통과 |
| 4 | 별도 Python 워커에서 시작 완료 후 worker.kill | 루트·손자 PID 모두 종료, Job 핸들 사망 정리 | test_worker_kill_closes_job_tree | 통과 (Windows 실제 프로세스) |
| 5 | Job 생성·설정·등록·재개 OSError | ToolEnvironmentError, 생성된 프로세스와 Job 핸들 정리 | test_job_setup_failure (4종) | 통과 |
| 6 | IO join에서 RuntimeError 모의 | 프로세스/Job 종료·핸들 해제·closed, 오류 보고, 재close 안전 | test_close_failure_still_closes_tree | 통과 |
| 7 | 트리 종료 단계 오류 모의 | 종료 확인 단계도 실행, Job 해제·closed 뒤 오류 | test_tree_termination_failure_still_closes | 통과 |
| 8 | 양쪽 최상위 $schema만 다름 | 시작 검사 통과, 원본 불변 | test_top_level_schema_keyword_ignored | 통과 |
| 9 | properties 또는 중첩 $schema 차이 | 이전처럼 시작 거절 | test_other_schema_differences_rejected (2종) | 통과 |
| 10 | 복합 취소 신호 중 하나 설정 | 어느 신호든 대기 중 RunCancelled·세션 정리 | test_combined_cancel_signals (2종) | 통과 |
| 11 | 작업 3회 시작 실패 | 기존 job failed/3, trial pending/4 유지, 더는 임대 안 됨 | 기존 test_start_failure_retry_limit | 통과 (수정 없음) |
| 12 | isError=true 정상 MCP 결과 | 아래 인터페이스 제약으로 변경 보류, 기존 동작 유지 | 기존 test_bad_response_closes_session[tool_error] | 기존 동작 통과 / 새 기능 미구현 |

### 작업 2 — isError 구분은 범위 조건에 따라 미구현

- 조사: `engine/loop.py:run_agent`의 잘못된 도구 호출 피드백은 도구 이름/JSON/스키마 검사에서 `call_tool` 호출 **전에** 지역 변수 error/result를 만드는 경로입니다. `Dependencies.call_tool`은 문자열만 반환하며, 반환 후 오류 표시를 읽는 코드가 없습니다. 현재 catch는 ToolEnvironmentError(환경 오류로 종료)와 TimeoutError(시간 초과로 종료)뿐입니다. 따라서 eng_stdio만 바꿔 isError 내용을 문자열로 반환하면 모델 전달은 되지만 span.error가 남지 않습니다. 문자열 subclass나 내용에서 오류 여부를 추정해 이 제약을 우회하지 않았습니다. 사용자가 "loop나 계약을 고쳐야 하면 구현하지 말 것"이라고 한 조건에 따라 isError 처리와 기존 테스트 기대값을 유지했습니다.
- 제안(미수정): `engine/loop.py`에 텍스트를 담은 별도 ToolExecutionError를 정의하고 도구 호출부에서 잡아 `error='mcp_tool_error'`, `result=도구가 준 텍스트`, `reason=None`으로 기록한 뒤 기존 tool 메시지 추가 경로를 계속 타게 합니다. 그 후 eng_stdio는 유효한 isError=true를 이 예외로 전달하되 ready를 유지하고, 프로토콜/콘텐츠 오류만 세션을 폐기합니다. trace.span.error는 현재 자유 문자열이므로 이 방식에는 JSON 스키마 변경이 필요하지 않아 보이지만 loop 수정 승인이 필요합니다. `test_iserror_then_success` 및 run_agent trace/모델 피드백 테스트를 그 작업에 추가해야 합니다.

### 작업 3 — 맡을 작업이 없는 pending trial은 실제로 남을 수 있음 (코드 미수정)

- 순서: `worker.run_trial`이 running을 커밋 → 준비/실행 예외 → `worker._release_attempt`가 pending으로 반환하며 attempt 증가 → `eng_main.run_once`가 should_retry를 검사 → 3회째에는 `queue.fail(retry=False)` → `_recover_trial`의 queued 결과를 job failed로 저장합니다. 최종 job failed/attempts=3, trial pending/attempt=4이며 다음 lease는 queued만 보므로 이 trial을 더는 잡지 않습니다. 예외 경로는 `advance.on_trial_finished`도 호출하지 않습니다.
- 정리 경로: `advance.stop_experiment`를 명시적으로 부르면 pending을 cancelled로 바꾸지만, run_trial 작업 상한 때문에 자동으로 이 함수를 부르는 경로는 없습니다. `queue.reclaim`도 leased 만료만 보므로 failed 작업을 재등록하지 않습니다. `advance._scope_for`가 부르는 DB `grading_scope_unfinished`는 pending을 미완료로 세어 채점 진행도 막습니다. 현재 api 폴더에는 이를 재개하는 구현도 없습니다. 따라서 외부 조작/명시적 중단 없이는 실험 running과 pending trial이 계속 남을 수 있습니다. 어제 기록의 의도인 "원인 수정 뒤 작업 재등록"은 맞지만 그 운영 절차/API가 아직 구현되지 않은 상태입니다.
- 제안(미수정): 상태 책임자인 `engine/advance.py`에 명시적 재개 함수(예: requeue_failed_trial)를 두고, 같은 트랜잭션에서 experiment/trial을 잠가 실험 running·trial pending·마지막 작업 failed·queued/leased 중복 없음 확인 후 `advance.enqueue`로 새 run_trial 작업을 한 번만 생성합니다. 기존 실패 작업·attempt·비용은 보존하고 새 실행에서도 기존 예산 검사를 수행합니다. `workers/eng_main.py:run_once`의 최종 failed 분기에 운영 조치 필요를 노출하고, 이후 승인받은 API/운영 명령에서만 재개 함수를 호출하는 방안을 권합니다. 재시도 상한을 자동 초기화하는 무한 재등록이나 trial 실패만으로 실험 failed를 확정하는 정책은 넣지 않습니다(P-08 범위 유지).

### 작업 4 — 어댑터 준비 완료, 워커 연결은 제안만

- 구현한 부분: StdioTools의 cancelled와 추가 cancel_signals를 OR로 결합합니다. 이미 제공받은 Event.is_set 신호는 응답 대기 중에도 약 20ms 간격으로 확인합니다. 이 주기는 OS 스케줄링·콜백 실행 시간에 따라 달라지는 확인 간격이며 보장된 종료 지연이 아닙니다.
- 제안(미수정): `workers/eng_main.py:run_once`의 stopped/lost 생성 후에 풀이별 deps/도구 세션을 만드는 factory 경로를 두고 `lost.is_set`과 기존 deps.cancelled를 새 StdioTools에 전달해야 합니다. 지금처럼 완성된 deps를 먼저 받고 replace만 하면 기존 client 내부에는 lost가 전달되지 않습니다. 공유 client의 콜백을 뒤늦게 바꾸기보다 attempt마다 새 세션을 만들고 finally/ExitStack에서 종료하는 구조를 권합니다. `engine/worker.py:_execute_trial`의 실험 중단·현재 attempt 검사까지 즉시 연결하려면 그 최종 cancelled 콜백을 도구 수명주기에 주입하는 별도 확장이 필요합니다. 이번에는 두 파일을 수정하지 않아 내부 lost는 아직 자동 연결되지 않습니다.

### 남은 위험 — Windows Job Object 한계 포함

- **생성과 등록 사이 틈**: CREATE_SUSPENDED로 Job 등록 전 서버 실행/손자 생성을 막았습니다. 그러나 Popen이 자식을 만든 직후 AssignProcessToJobObject 이전에 워커가 강제 종료되면 Job 밖의 정지된 자식이 남을 수 있습니다. 이번 강제 종료 검증은 start 완료 후이며 이 틈의 완전 제거를 주장하지 않습니다. 완전히 없애려면 Job을 생성 시 원자적으로 지정하는 PROC_THREAD_ATTRIBUTE_JOB_LIST 기반 CreateProcess 경로를 별도 검토해야 합니다(현재 Popen 래퍼 범위보다 큼).
- **중첩 Job·권한**: 이미 다른 Job에 속한 실행 환경의 UI 제한·중첩 정책, 관리자/보안 토큰 차이 등으로 등록/종료가 거절될 수 있습니다. 이 경우 보장을 낮춰 실행하지 않고 ToolEnvironmentError로 시작을 거절합니다. 실제 API 자체의 종료/핸들 해제 실패는 close에서 오류를 보고하며 정상 종료로 숨기지 않습니다. 보호 프로세스·모든 권한 조합은 검증하지 않았습니다. CPython 3.12 Windows Popen의 `_handle`을 사용하므로 Python 구현 변경 시 재검토가 필요합니다.
- **격리 범위**: Job은 프로세스 수명 관리이며 파일·네트워크 격리가 아닙니다. Docker 단계는 여전히 필요합니다. POSIX는 새 session/group 안의 프로세스만 종료하므로 서버가 setsid 등으로 탈출하면 이 방식만으로 막지 못하며, 워커 SIGKILL 때 그룹이 자동 종료되는 기능도 없습니다. POSIX 실제 실행 검증은 못 했습니다.
- **기타 미완료**: isError 구분, failed 작업의 명시적 재개, run_once 내부 임대 신호 자동 주입은 위 제안대로 남아 있습니다. 모델 응답 뒤 비용 커밋 전 종료의 기존 미보존 구간과 최종 저장 전 메모리 trace 유실은 이번 작업으로 해결하지 않았습니다.
- 공식 근거: [Job과 마지막 핸들 소멸](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects), [등록·중첩·suspended 요구](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject), [트리 종료](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-terminatejobobject), [주 스레드 재개](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-resumethread).

## 2026-11-24 · Codex · taemin (로컬 MCP stdio 최소 연결 — Docker 전 단계)
- 한 일: 어제 채팅의 다음 목표인 "가짜 모델 → 로컬 MCP 조회 → 최종 답변"을 완료했습니다. `engine/eng_stdio.py`에 신뢰한 호출자가 지정한 argv로 시작하는 조회 전용 `StdioTools`를 추가했습니다. MCP 2025-11-25 initialize → initialized → tools/list → tools/call 순서로 실행하고, 후보 도구 이름·입력 스키마를 검사합니다. 모델에는 기존 후보 정의만 노출하고, 서버에 추가 도구가 있어도 호출 허용 목록을 넓히지 않습니다. TextContent 문자열은 JSON 배열을 포함해 원문대로 연결합니다. 기존 loop/worker/run_once의 명시적 Dependencies.call_tool 주입을 사용했고 기존 실행 파일은 변경하지 않았습니다.
- 상한·정리: 기본 연결/요청 상한 5초(도구 호출은 풀이 남은 시간과 둘 중 작은 값), 메시지 1MiB, 요청당 수신 메시지 128개입니다. 페이지 목록·멀티미디어·서버 역방향 요청은 최소 연결에서 지원하지 않습니다. 연결 재시도·모델 자동 재호출은 없습니다. 시작/호출 실패는 세션을 폐기합니다. 상태 전이는 한 함수로 검사하며 동시 호출은 거절합니다. API 키·DATABASE_URL 등 부모 환경은 상속하지 않고 Windows 기본 환경과 PYTHONUTF8만 전달합니다. stderr는 DEVNULL로 보내 버퍼 정체를 막습니다. 프로세스 terminate 대기 0.5초 → kill 대기 0.5초, IO 스레드 대기 0.5초 상한으로 정리합니다.
- 사용 범위: 풀이 attempt마다 새 인스턴스를 만들고 모델 호출 전에 `with StdioTools(argv, 해당_서버의_조회_도구) as client:`로 시작 검사 후 `Dependencies(fake_model, client)`를 run_trial 또는 run_once에 주입합니다. 실행 중 취소 신호를 즉시 전파하려면 client.cancelled와 deps.cancelled에 같은 신호를 주입합니다. 현재 run_once의 내부 임대 상실 신호는 client에 자동 연결되지 않으므로, 대기 중 임대 상실은 요청 시간 상한 뒤 기존 guard로 차단합니다. 실제 시험에서 만료 회수 뒤 옛 결과·trace 저장이 차단되고 비용 1행은 유지됐습니다.
- 검증: 시작 전 전체 **241 passed → 272 passed, 실패 0건**(`scripts/test.ps1`, backend 전체), Ruff 전체 0건, 추가 Python 3개 format 검사 통과. 새 테스트 31개는 ① 전용 `tests/eng_stdio_server.py`의 실제 로컬 자식 프로세스와 임시 PostgreSQL, 가짜 모델만 사용합니다. 실제 공급자 API·GitHub·② 서버 호출은 0건입니다. 먼저 테스트를 추가해 미구현 모듈 오류를 확인한 뒤 구현했습니다. 중간 실행의 새 테스트 구성에 쓰기 도구가 포함된 오류를 조회 전용으로 바로잡았고, 초기화 TimeoutError가 OSError에 잡혀 환경 오류로 바뀌던 구현 오류도 수정했습니다. 기존 테스트는 수정하지 않았습니다.

### 실패 상황 표 — 최종 검증

| # | 상황·입력 | 기대 결과 / 확인한 상태 | 테스트 이름 | 결과 |
|---|---|---|---|---|
| 1 | 없는 실행 파일·초기화 무응답 | 오류/timeout, 프로세스·IO 정리 | test_start_failure / test_initialize_timeout | 통과 |
| 2 | 빈/누락/중복 목록·다른 스키마 | 실행 전 환경 오류, 세션 폐기 | test_tool_inventory_rejected (4종) | 통과 |
| 3 | 호출 중 종료·무응답 | trial error, job done, 환경 오류/timeout span, 받은 비용 1행 유지, 모델 1회 | test_call_failure_is_saved (2종) | 통과 |
| 4 | 빈/잘못된 JSON·다른 ID·빈 결과·isError | 환경 오류, 세션 폐기, 다시 호출 거절 | test_bad_response_closes_session (6종) | 통과 |
| 5 | None/빈 명령·없는 도구·None/잘못된 인자·0/NaN 시간 | 시작 또는 전송 전에 ValueError | test_invalid_command (4종) / test_invalid_input_not_sent (5종) | 통과 |
| 6 | 동시 요청·완료 trial 중복 실행 | 동시 요청 거절, 완료 trial의 모델·도구 호출 증가 없음 | test_concurrent_call_rejected / test_trial_round_trip | 통과 |
| 7 | 대기 중 취소·임대 만료 회수 | 세션 종료, trial pending/attempt=2·job queued, 옛 결과/trace 0행·받은 비용 1행 | test_cancel_during_call / test_cancel_during_call_restores_trial / test_lease_loss_during_call_is_fenced | 통과 |
| 8 | 작업 준비 중 시작 실패 3회 | 기존 재시도 상한 후 job failed/attempts=3, trial pending/attempt=4, 비용 0행, 이후 임대 없음 | test_start_failure_retry_limit | 통과 |
| 9 | MCP 성공 뒤 최종 인계 RuntimeError | 결과/trace 롤백, trial pending/attempt=2·job queued, 비용 2행 보존 | test_handoff_failure_keeps_cost | 통과 |
| 10 | 조회→최종 답변·stderr 대량 출력 | trial finished·job done, trace 3행·비용 2행, 모델에 조회 JSON 전달, 프로세스/IO 종료·키 미상속 | test_trial_round_trip / test_text_content_and_stderr | 통과 |

- 범위 밖: Docker·컨테이너별 환경 검사(sa_env_checks)·데이터/이미지 fingerprint·② 평가팩 실제 연결·P-05·실제 모델·채점 완료는 이번에 구현하지 않았습니다. 새 의존성·계약·DB·다른 역할 파일·기존 테스트·기존 워커를 변경하지 않았고 커밋·push·브랜치 전환도 하지 않았습니다. 시작 실패 재시도 검사는 가짜 모델의 준비 단계에 client.start를 주입해 기존 run_once 복구 경로를 확인한 것이며, 배포용 자동 준비/연결 진입점을 만든 것은 아닙니다.
- 남은 위험: 로컬 실행은 격리가 아닙니다. 워커 자체 강제 종료 시 자식/손자 프로세스 종료 보장은 이번 범위에 없고 Docker 단계에서 보완해야 합니다. 기존 강제 종료·DB 단절의 trial/job 임대 회수 테스트는 전체 실행에 포함됐습니다. 취소/예외의 최종 저장 전 메모리 trace는 기존대로 남지 않을 수 있으나 이미 커밋한 모델 비용은 보존됩니다. isError/미지원 콘텐츠 등은 현재 최소 어댑터에서 env_mcp_server_down으로 거절하므로 제품 도구 오류 의미 구분은 후속 연결 검토가 필요합니다. MCP 연결/서버 동작은 자체 테스트 서버 기준으로만 확인했고 범용 MCP 호환 완료가 아닙니다. 기존 개발 DB의 전날 비용 칼럼 추가 SQL 적용은 이번에 수행하지 않았습니다.
- ② 인계 보류 사항: Downloads의 role2_handoff_20261124.md는 후속 준비 완료를 보고하지만, 11/24 fetch한 origin/minha 최신 593f9ad에는 `packs/it_ops/v0.1/practice/servers.json`, `test_pack_independent.py`, `test_pack_loader.py`가 없습니다. 평가팩 일부·P-05 계약 커밋 e7bdee7은 있으나 load_pack/lock_pack/select_tasks는 미구현입니다. 문서의 후속 작업 커밋을 받기 전 ①이 대신 구현하지 않습니다. fetch만 했고 minha 병합/파일 반영은 하지 않았습니다.

## 2026-11-23 · Codex · taemin (중간 비용 보존 완료 — 임시 DB·가짜 모델)
- 한 일: 사용자 승인 조건대로 `0003_review_1122.sql` 끝에 nullable `sa_cost_ledger.attempt`·`span_seq`와 `source='trial'` 부분 UNIQUE(ref_id,attempt,span_seq)인 `sa_cost_ledger_trial_call_once`만 추가했습니다. 칼럼·인덱스 COMMENT, db_names·NAMES 대응표, contracts/CHANGELOG의 DB 변경 한 줄(②④ 코드 영향 없음)을 맞췄습니다. JSON 스키마·새 마이그레이션 파일·judge/chat/validation 구현은 변경하지 않았습니다. db_names는 Ruff 형식도 맞췄습니다.
- 실행 경로: DB 없는 loop의 `Dependencies.on_model_span`이 모델 응답을 받은 직후, 소유권·취소·시간 검사보다 먼저 호출됩니다. worker가 `engine/costs.record_trial_cost`로 짧은 트랜잭션을 커밋합니다. 비용에는 queue.guard·현재 attempt·실험 상태 조건을 걸지 않으므로 옛 워커나 stopped 실험의 이미 받은 응답 비용도 보존됩니다. 기존 결과·trace 저장은 계속 현재 임대·attempt를 검사합니다. stopped 확인을 단계 사이와 최종 저장에 반영해 비용 기록 뒤 새 호출을 막습니다.
- 중복 처리: 중간·최종 저장 모두 같은 `INSERT ... ON CONFLICT (ref_id,attempt,span_seq) WHERE source='trial' DO NOTHING`을 사용합니다. 충돌하면 기존 experiment·model·입력/출력 토큰·금액·가격표를 읽어 비교합니다. 다른 값은 CostConflictError(ValueError)입니다. 같은 값만 아무것도 추가하지 않습니다. trials.cost_krw는 최종 성공 attempt의 합, 예산 장부는 실패·옛 attempt를 포함한 실제 저장 지출 합입니다.
- 재시도: 비용 DB 오류는 원문 없는 CostPersistenceError(RuntimeError)로 올립니다. 비용 전용 재시도·새 연결·대기·모델 재호출 장치는 없습니다. 기존 run_once의 작업 최대 3회만 적용하며 연결이 끊긴 경우 기존 임대 회수로 복구합니다. 아래 이전 계획의 "비용 저장 별도 재시도 검토"는 사용자 지시로 폐기했고 이번 구현에 없습니다.
- 검증: `scripts/test.ps1` **241 passed**(기존 216 + 새 비용 검사 25), backend 전체 Ruff 0건, 변경 Python 7개 `ruff format --check` 통과, `git diff --check` 통과. 테스트는 임시 PostgreSQL과 가짜 모델만 사용했고 실제 모델·외부 서비스 호출은 0건입니다. 기존 최종 저장 실패 테스트 두 개의 비용 0행 기대는 새 요구에 맞춰 비용 보존·새 attempt 누적 기대로 변경했고, trace·결과 롤백 검사는 유지했습니다. 이전 워커 차단 테스트도 늦은 비용 1행이 더 보존되는 기대로 변경했습니다. 기존 DB 연결·채점/리포트/chat 등 통합 테스트를 포함해 모두 통과했으며 judge/chat/validation의 같은 키 2행 허용과 기존 trial의 NULL 키 허용도 추가 검증했습니다.

### 실패 상황 표 — 확인한 최종 DB 상태

`a`는 시작 trial attempt, `j`는 시작 작업 임대 횟수, C는 이미 응답을 받은 호출 비용입니다. 실제 유료·외부 호출은 전 행 0건이며 표의 모델 횟수는 가짜 모델 기준입니다.

| 상황 | trial status/attempt | job status | 비용 장부·호출 횟수 |
|---|---|---|---|
| 응답 전 ValueError/NotImplementedError | pending/a+1 | failed | 신규 비용 0, 모의 진입 1회 뒤 중단 |
| 응답 전 RuntimeError | pending/a+1 | queued, 상한이면 failed | 신규 비용 0, 모의 진입 1회 뒤 중단 |
| 응답 저장 뒤 ValueError/NotImplementedError | pending/a+1 | failed | C 유지, 모델 1회·두 번째 모델 호출 없음 |
| 응답 저장 뒤 RuntimeError | pending/a+1 | queued, 상한이면 failed | C 유지, 한 시도에 모델 1회 |
| 비용 INSERT DB 오류 | 복구 뒤 pending/a+1 | queued→3회째 failed | INSERT 롤백이면 장부 증가 없음. 모델·비용 INSERT 각각 총 3회, 도구 0회, 비용 자체 재시도 없음 |
| 비용 COMMIT 후 응답 유실 | pending/a+1 | queued | C가 1행 유지. 같은 영수증 수동 재전달 시험에서도 1행, 모델 1회 |
| 최종 결과 저장·인계 실패 | pending/a+1 | queued | trace·결과는 롤백, 응답 2회의 비용 2행·0.264원 유지 |
| 응답 비용 커밋 뒤 프로세스 os._exit | 회수 후 pending/a+1, 재실행 후 finished/a+1 | queued 후 done | 옛 비용 0.12원 유지, 새 시도 후 3행·0.384원. 새 모델 호출 2회 |
| 응답 수신 직후 DB 연결 강제 종료 | 다른 연결의 임대 회수 후 pending/a+1 | queued | 미커밋 비용은 장부에 없음. 모델 1회 뒤 중단. 이는 미보존 위험 구간이며 실제 과금 0원으로 해석하지 않음 |
| 옛 워커의 응답이 새 attempt 완료 뒤 도착 | 새 finished/a+1 그대로 | 새 done 그대로 | 옛 비용도 추가. 옛 결과·trace와 다음 호출은 차단 |
| 같은 키 중복·두 연결 동시 INSERT | 기존 상태 그대로 | 기존 상태 그대로 | 한 행만 저장, 비용 재전달의 모델·도구 호출 0회 |
| 같은 키 금액/입력 토큰/출력 토큰 불일치 | worker 경로는 pending/a+1 | failed | 기존 금액 유지, 오류 노출, 이후 자동 실행 없음 |
| 정상 최종 저장·완료 요청 중복 | finished/a 그대로 | done | seq=1·3 비용 두 행만 유지, 중복 요청의 모델 호출 0회 |
| 반복 RuntimeError | 3회 뒤 pending/a+3 | failed, 이후 빌려주지 않음 | 모델 총 3회, 비용 3행·0.36원 유지 |
| 중간에 stopped, 진행 중 응답 도착 | cancelled/a+1 | cancelled | 늦은 C 유지, 모델 1회·도구 0회 |
| 실패 attempt 비용으로 예산 소진 | 다음 시작 때 cancelled/a+1 | 처리된 현재 작업 done | 저장된 100원으로 budget 중단. 두 번째 시도의 모델 호출 0회 |

DB 단절·프로세스 종료에서 running을 최종 정상 기대로 두지 않고 실제 회수까지 수행해 상태를 확인했습니다. 비용 저장만 호출하는 중복 검사는 trial·job을 변경하지 않으며, 작업 경로의 예외 분기는 별도 테스트에서 확인했습니다.

### 대표 시나리오 — 옛 응답 2원 + 새 응답 3원

| 단계 | 입력·출력 | DB 상태 |
|---|---|---|
| 1 | A가 T/attempt=1/seq=1 호출, 응답을 지연시킴 | running/1, A leased, 비용 0행 |
| 2 | A 임대 만료·회수 후 B가 attempt=2로 재실행 | running/2, B leased |
| 3 | B가 3원 응답을 저장하고 결과까지 완료 | finished/2, job done, 비용 (T,2,1) 1행·3원 |
| 4 | A의 2원 응답이 뒤늦게 도착 | 비용 (T,1,1) 추가, finished/2·done 유지, 옛 결과 저장 차단 |
| 5 | A의 같은 비용 기록 재전달 | 비용 총 2행·5원 유지, 새로운 모델 호출 없음 |

테스트에서는 새 attempt가 이미 완료된 더 엄격한 시점에 옛 비용을 기록했습니다. 두 모델은 각각 1회 호출됐고 결과 span은 attempt=2만 남았습니다.

### 새 raise와 호출부 점검

- `CostConflictError(ValueError)`: 중간/최종 비용 값 충돌 → run_trial 복구 → run_once 즉시 failed. 이미 저장한 비용 유지, 새 결과 롤백.
- `CostPersistenceError(RuntimeError)`: 비용 SQL·커밋·연결 오류 → 다음 모델/도구 호출 중단 → 기존 복구/작업 재시도 상한. DB 원문은 from None으로 숨깁니다. 연결 자체가 끊기면 복구 실패 안내 후 기존 임대 회수가 담당합니다.
- 최종 저장의 새 `RunCancelled`: 실험이 stopped/failed이면 결과를 저장하지 않고 기존 예외 복구를 통해 cancelled로 반환합니다. 비용은 별도 커밋이라 유지합니다.
- record_trial_cost의 중간·최종 호출부, on_model_span의 기본 no-op·worker 주입·테스트 주입, Recorder.model과 loop의 예외 처리, queue.fail/reclaim·should_retry를 rg로 확인했습니다. 새로운 예외를 후보 오답으로 저장하지 않습니다. 모델 ModelError 처리와 JSON trace 계약은 변경하지 않았습니다.

### 남은 빈틈

- 중요: 제공자 과금 후 응답/사용량을 받기 전 종료, 응답 뒤 비용 커밋 전 종료·DB 단절은 확정 비용을 복구하지 못합니다. DB 장애 때문에 새 attempt로 다시 모델을 부르면 이전 미저장 과금이 있을 수 있습니다. 요청대로 별도 비용 재시도 장치는 만들지 않았고 기존 최대 3회에서 멈춥니다. llm 어댑터가 사용량 없는 ModelError로 전달한 호출도 비용을 복원할 수 없습니다.
- 중요: 기존 개발 DB에는 이번 끝부분 SQL을 적용하지 않았습니다. 기존 DB에서 새 실행 코드를 쓰기 전 승인한 추가 구문을 적용해야 합니다. 0003 전체 재실행은 기존 ALTER와 충돌하므로 하지 않았습니다. 검증은 전체 마이그레이션을 처음부터 적용한 임시 DB 기준입니다.
- 중요·범위 제외: pending 풀이 + failed 작업의 재개 절차/API는 구현하지 않았습니다. 로컬 MCP stdio·Docker·P-05 준비도 이번 작업에 포함하지 않았습니다.
- 작음: 늦은 비용은 이미 시작한 다른 호출을 소급 차단하지 못합니다. 예산 검사는 기존 합의대로 풀이 시작 시점 기준이며 회수·재시도에 따른 누적 비용은 다음 시작부터 반영합니다. 기존 NULL 키 장부는 과거 호출로 역추정해 채우지 않았습니다.
- 의문점: 사용자 허용 범위 내에서 구현 완료. 새 마이그레이션·추가 CHECK·JSON 계약 변경·의존성 추가·커밋·push 없음.

## 2026-11-23 · Codex · taemin (중간 비용 보존 — 구현 전 표·DB 의문점)
- 한 일: 사용자 추가 조건을 반영해 비용 기록과 결과 저장의 권한을 분리했습니다. 사용량을 이미 받은 응답의 비용은 임대 상실·attempt 변경·실험 중단 뒤에도 기록해야 하며 queue.guard로 막지 않습니다. 중복 식별자는 `(trial_id, attempt, span_seq)`입니다. 동일 키 재전송·동시 기록·커밋 응답 유실 뒤 재전송·최종 저장에서 장부는 한 번만 증가해야 합니다. 코드·계약·DB 수정, API 호출·테스트 실행, 커밋·push는 하지 않았습니다.
- 의문점 (구현 중지 사유): 현재 sa_cost_ledger에는 attempt·span_seq가 없으며 source=trial의 ref_id는 trial_id입니다. sa_spans에는 UNIQUE(trial_id,attempt,seq)가 있지만 spans_current_attempt 트리거가 현재 running attempt의 INSERT만 받으므로, 임대 회수 뒤 늦게 온 비용의 중복 식별자로 대신 사용할 수 없습니다. 기존 ref_id 의미를 바꾸거나 결과 trace의 펜싱을 풀지 않습니다. 제안은 비용 장부에 nullable attempt·span_seq를 추가하고 source='trial'의 (ref_id,attempt,span_seq)에 부분 UNIQUE를 두는 것입니다(기존 비용 행·다른 source 처리와 이름 대응표는 변경 검토 시 명시). 마이그레이션은 이번 지시에서 허용되지 않아 구현하지 않았습니다. 아래는 목표 동작 표이며 구현·검증 완료 기록이 아닙니다.

### 구현 전 실패 상황 표

기준: 시작은 trial running/attempt=a, job leased/attempts=j, 기존 장부 L. C는 모델에서 사용량을 받은 응답 한 건의 비용이며 키 K=(trial_id,a,span_seq). 일반 경로는 run_once의 작업 최대 3회 정책을 사용합니다. 모든 시험은 가짜 모델로 수행하며 실제 모델·외부 서비스 호출은 0건입니다. 아래 호출 수는 가짜 모델 호출 횟수입니다.

| 경로·실패 상황 | sa_trials.status/attempt | sa_jobs.status | 장부 | 추가 호출·복구 |
|---|---|---|---|---|
| 모델 호출 전 ValueError | pending/a+1 (실행 시작 전이면 기존 상태 유지) | failed | L | 모델 0회, 자동 재실행 없음 |
| 응답·비용 저장 뒤 ValueError | pending/a+1 | failed | L+C 유지 | 이미 호출한 1회, 오류 뒤 모델 호출 0회 |
| 응답·비용 저장 뒤 NotImplementedError | pending/a+1 | failed | L+C 유지 | 이미 호출한 1회, 오류 뒤 모델 호출 0회 |
| 응답·비용 저장 뒤 RuntimeError | pending/a+1 | queued, 작업 상한이면 failed | L+C 유지 | 같은 비용 재전송은 모델 0회. 풀이 재실행은 별도 새 attempt·새 비용이며 작업 상한 적용 |
| 비용 INSERT의 DB 오류·커밋 전 실패 | 연결 복구 가능하면 pending/a+1, 불가능하면 임대 회수 뒤 pending/a+1 | 반환/회수 후 queued 또는 상한의 failed | INSERT 롤백이면 L. 응답 C는 보존되지 않은 위험 구간 | 다음 모델 호출 중단. 응답이 메모리에 있으면 새 DB 연결로 동일 K 저장을 제한적으로 재시도하는 방안 검토. 비용 저장 재시도는 모델 재호출이 아님 |
| 비용 COMMIT은 됐지만 DB 응답 유실 | 연결 복구/임대 회수 후 pending/a+1 또는 새 워커 상태 | queued/상한 failed 또는 새 워커 상태 | 동일 K 재전송 후 정확히 L+C | 비용 재전송으로 모델을 다시 부르지 않음 |
| 비용 저장 후 최종 결과 DB 저장 실패 | pending/a+1 또는 임대 회수 뒤 복구 | queued/상한 failed | L+C 유지, 최종 저장 롤백과 독립 | 재실행 비용은 별도 attempt. 이전 C를 다시 합산하지 않음 |
| 응답·비용 저장 후 프로세스 강제 종료 | 임대 회수 뒤 pending/a+1 | queued 또는 상한 failed | L+C 유지 | 죽은 워커의 메모리에 의존하지 않음 |
| 제공자 호출 중/응답 뒤 비용 커밋 전 강제 종료 | 임대 회수 뒤 pending/a+1 | queued 또는 상한 failed | 마지막 커밋 금액 L만 보장 | 실제 과금 여부·미저장 C를 확정할 수 없음. 완전 보존 미해결로 보고하며 0원으로 단정하지 않음 |
| 임대 회수 후 옛 워커가 응답을 받음 | 새 attempt·완료 상태를 그대로 유지 | 새 워커의 작업 상태 그대로 | 옛 K의 C도 L에 한 번 더함 | 비용 저장에는 guard 없음. 옛 워커는 결과·상태 저장과 다음 모델/도구 호출 금지 |
| 동일 K를 두 번 전달·두 연결 동시 기록 | 변화 없음 | 변화 없음 | C 한 번만 추가 | 비용 저장 자체는 모델/도구 호출 0회. 단순 SELECT 뒤 INSERT만으로 중복 방지하지 않음 |
| 동일 trial·seq지만 attempt가 다름 | 현재 attempt의 상태 유지 | 현재 작업 상태 유지 | 서로 다른 실제 응답 비용은 각각 추가 | 옛 시도 비용을 새 시도로 합쳐 중복으로 오인하지 않음 |
| 정상 최종 저장·완료 요청 중복 | finished/a, 이후 그대로 | done | 중간 저장의 C를 재추가하지 않음 | 완료된 풀이 재요청은 모델 호출 0회 |
| 같은 실패가 계속 반복 | 매 회수/복구 때 attempt 증가, 상한 뒤 pending | 영구 오류 즉시 failed, 나머지 최대 3회 뒤 failed | 저장된 모든 attempt 비용 누적 | 자동 반복은 유한. S=max_steps, R=max_api_retries이면 가짜 모델의 SDK 요청 상한은 작업당 보수적으로 3×S×(R+1), 실제로는 예산·단계 상한이 먼저 막을 수 있음 |
| 실험 stopped, 응답이 진행 중이었다면 | 응답 비용 기록은 상태를 바꾸지 않음. 소유 중 실행 중단의 복구 또는 임대 회수 뒤 cancelled | 반환/회수 뒤 cancelled (이미 완료된 작업은 유지) | 중단 뒤 도착한 확정 비용 C도 한 번 기록 | 진행 중 호출을 없던 것으로 보지 않음. 취소 확인 뒤 다음 모델·도구 호출 0회 |

DB 장애·프로세스 종료 행의 running은 최종 기대값이 아닙니다. 복구/임대 회수를 실제로 수행한 뒤의 상태를 검사합니다. 회수하려면 DB와 회수 워커가 다시 사용 가능해야 합니다. 비용 기록은 소유권이 아니라, 워커가 호출 시작 때 고정한 trial·attempt·seq·가격표·사용량의 유효성을 검사합니다. 동일 K의 서로 다른 금액/토큰을 조용히 같은 응답으로 간주할지는 사전 검증에서 다뤄야 합니다.

### 대표 시나리오: 늦은 비용 응답·중복·최종 저장

| 단계 | 입력·출력 | trial / job | 장부·가짜 모델 호출 |
|---|---|---|---|
| 1 | 워커 A가 trial T, attempt=1, seq=1 모델 호출 시작 | running/1, A leased | L=0, 호출 누적 1 |
| 2 | A 임대 만료 후 회수, B가 같은 풀이를 새 attempt로 시작 | running/2, B leased | L=0, A의 미완료 과금은 아직 확정할 수 없음 |
| 3 | A가 사용량 있는 응답 C1=2원을 받음 | running/2와 B leased 그대로 | K=(T,1,1)로 2원 저장. guard로 거부하지 않음 |
| 4 | 저장 응답 유실을 가정해 A가 같은 K·C1 재전송 | B 상태 그대로 | L=2원 유지, 재전송의 모델 호출 0회 |
| 5 | A가 다음 단계를 시도 | B 상태 그대로, A 결과 저장 거부 | 추가 모델/도구 호출 0회 |
| 6 | B가 응답 C2=3원을 받고 비용 저장 | running/2, B leased | K=(T,2,1)로 저장, L=5원, 모델 호출 누적 2 |
| 7 | B가 최종 결과·trace·다음 단계·작업 완료 저장 | finished/2, done | 장부 L=5원 유지. 결과의 현재 attempt 비용과 실험 전체 지출을 구분 |
| 8 | 동일 완료 요청 재전달 | finished/2, done 그대로 | 장부 2행·5원, 모델 호출 누적 2 유지 |

### 남은 빈틈

- 중요: 비용 저장이 DB에 커밋되기 전 프로세스가 죽거나 제공자 과금 후 사용량을 받지 못한 경우는 이 설계만으로 확정 비용을 복구할 수 없습니다. 제공자 사용량 대조·내구성 있는 별도 전달 등은 추가 설계가 필요합니다. 늦은 비용이 예산 검사 이후 도착해 이미 시작한 호출까지 취소할 수는 없습니다.
- 중요·이번 범위 제외: pending 풀이 + failed 작업의 운영자 재개 절차/API는 사용자 지시대로 구현하지 않습니다. 이 상태를 복구 완료로 표시하지 않습니다.
- 작음: 비용 저장 재시도의 연결 팩터리·상한·대기 간격은 표 검토 후 정해야 합니다. 무제한 재시도나 비용 재전송을 위한 모델 재호출은 하지 않습니다.
- 남은 일: 비용용 중복 식별자 DB 변경의 허용 범위 확인 → 표 확정 → 구현·DB 통합 검사. checklist 완료 표시 없음.

## 2026-11-23 · Codex · taemin (중간발표 자료 수정)
- 다운로드 보완: 발표 뷰어 내보내기 연결이 실패해 확인된 19장 레이아웃에서 편집 가능한 표·텍스트·도식을 복원한 `output/presentation/SlotAgent_중간발표_수정본.pptx`를 저장했습니다. PPTX 구조·글꼴·배치 검사 0건, 재불러오기 19장 확인 및 전체 렌더 검토 완료. 검증 영수증은 `output/.pptx-validation/validation.json`입니다.
- 한 일: 사용자 제공 PPTX를 별도 발표 아티팩트로 불러와 본문 16장·부록 3장으로 재구성했습니다. 에이전트 기본 개념, 6쪽 가상 수치 비교 표, 8쪽 구체적 핵심 기능, 평가 파이프라인·축약 ERD를 반영하고 백업 1~3의 검증·도메인·비용 내용을 본문에 통합했습니다. 최신 프로젝트 규칙에 맞춰 50개 문항 유형·자체 실행 루프·DB 기록 원본을 적용했습니다. 19장 전체 렌더링으로 표·한글·줄바꿈·배치를 확인했습니다.
- 남은 일: 실제 성능 비교 수치는 아직 없어 6쪽을 설명용 가상 예시로 명시했습니다. 진행 현황은 11/23 인계 기록 기준입니다. 사용자는 발표 뷰어에서 PPTX로 내보낼 수 있습니다. 제품 코드·계약·체크리스트 완료 상태는 변경하지 않았고 제품 테스트·커밋·push는 수행하지 않았습니다.
- 의문점: 없음. PDF의 제안은 참고 자료로 사용하고 중간발표의 세부 설명을 줄이라는 사용자 요청을 우선했습니다.

## 2026-11-23 · Codex · taemin (모델 3사 연결 — SDK 모의 응답까지)
- 한 일: `common/llm.py`에 `ProviderModel(clients=..., clock=..., sleep=...)`을 추가해 provider로 네 회사를 선택합니다. 기존 `ChatModel.chat` 인자·`Reply`·`ModelError`와 OpenAI 전용 `OpenAIModel(client=...)`은 유지했습니다. 기존 OpenAI 테스트 본문은 바꾸지 않았습니다. 재시도 while 루프는 `_with_retries` 하나이며 모든 SDK 생성·요청에서 max_retries=0입니다. Google·DeepSeek은 OpenAI SDK, Anthropic은 anthropic SDK를 사용합니다. Anthropic system 분리·tool_use/tool_result·여러 도구 결과 병합·종료 이유 변환을 추가했습니다. 객체가 아닌 tool input은 JSON 문자열로 원래 값을 보존해 루프가 agent_invalid_tool_call로 돌려줍니다. 다음 Anthropic 요청에서는 API가 객체만 받는 tool_use 대신 해당 잘못된 호출과 오류 결과를 글 블록으로 보존해 모델이 수정할 수 있게 합니다(정상 호출은 tool_use/tool_result 그대로). Gemini의 빈 문자열·null·누락·공백 ID는 기존 대화와 현재 응답 ID에 겹치지 않게 생성하며 다음 요청의 tool_call_id와 같습니다.
- 의존성: pyproject에 anthropic만 추가했습니다. uv.lock은 anthropic 2.12.0과 전이 의존성 docstring-parser 0.18.0만 추가됐고 기존 패키지 버전은 유지했습니다. scripts/test.ps1에는 --with anthropic만 추가했습니다(이전 작업의 --with openai 유지).
- 검증: `scripts/test.ps1` 전체 **216 passed**(기존 101 + 새 모의 검사 115), backend 전체 `uv run ruff check .` 0건, 수정 Python 두 파일 `ruff format --check` 통과, `uv lock --check --offline` 235 packages 일치, `git diff --check` 통과. 모든 llm 테스트에서 실제 SDK 생성자를 차단하고 주입한 모의 클라이언트만 사용했습니다. 키 관련 검사는 모의 환경 값·빈 dotenv를 사용하므로 로컬 OpenAI 키도 호출하지 않았습니다. 기존 테스트 외에 네 회사의 아래 표·SDK 오류 원문/키의 메시지 및 traceback 비노출·SDK 생성 옵션·메시지 왕복·Gemini ID 충돌 회피·Anthropic 비객체 인자 및 정상/비정상 혼합 호출 피드백을 확인했습니다.

### 회사별 실패 상황 표 (SDK 모의 응답)

각 요청은 0.1초, 재시도 상한 R=2, 대기는 1초→2초입니다. 측정값은 `api_retries / wait_sec / duration_sec` 순이며 duration은 대기를 제외합니다. ValueError에는 기존 인터페이스대로 이 필드가 없습니다. 대기 후 실제 요청을 못 했어도 기존 동작대로 api_retries가 증가합니다.

| 상황 | OpenAI | Google | DeepSeek | Anthropic | 측정값 |
|---|---|---|---|---|---|
| 429가 3회 계속됨 | ModelError(llm_api_429) | 같음 | 같음 | 같음 | 2 / 3 / 0.3 |
| 5xx·529 후 성공 | Reply | 같음 | 같음 | 같음 | 1 / 1 / 0.2 |
| 연결 오류 후 성공 | Reply | 같음 | 같음 | 같음 | 1 / 1 / 0.2 |
| 5xx가 3회 계속됨 | ModelError(env_llm_api_5xx) | 같음 | 같음 | 같음 | 2 / 3 / 0.3 |
| timeout_sec=0.5, 첫 오류 뒤 대기 중 소진 | ModelError(timeout_wall_clock) | 같음 | 같음 | 같음 | 1 / 0.4 / 0.1, 두 번째 요청 없음 |
| SDK 시간 초과 | ModelError(timeout_wall_clock) | 같음 | 같음 | 같음 | 0 / 0 / 0.1 |
| 요청 전 제한 시간 소진 | ModelError(timeout_wall_clock) | 같음 | 같음 | 같음 | 0 / 0 / 0, 요청 없음 |
| 성공 응답이 제한 시간을 넘어 도착 | ModelError(timeout_wall_clock) | 같음 | 같음 | 같음 | 0 / 0 / 실제 경과, 모의 검사는 0.1 |
| 400·401·403 | ValueError | 같음 | 같음 | 같음 | 필드 없음, 모의 경과 0.1·1회 요청 |
| 사용량 또는 입력/출력 토큰 수 누락 | ValueError | 같음 | 같음 | 같음 | 필드 없음, 모의 경과 0.1·1회 요청 |
| 빈 객체 도구 인자 | Reply, arguments="{}" | 같음 | 같음 | input={} → arguments="{}" | 0 / 0 / 0.1 |
| 빈 문자열 도구 인자 | Reply, arguments="" 그대로 | 같음 | 같음 | input="" → JSON 문자열 '\"\"', 비객체 값도 그대로 JSON 직렬화 | 0 / 0 / 0.1, 루프가 잘못된 인자로 기록·모델에 피드백 |
| 텍스트+도구 호출 | 둘 다 보존한 Reply | 같음 | 같음 | 같음 | 0 / 0 / 0.1 |
| 키 없음 | 요청 전 ValueError | 같음 | 같음 | 같음 | 필드 없음, 경과 0·요청 0회 |
| 출력 토큰 한도로 잘림 | Reply(length) | 같음 | 같음 | max_tokens → length | 0 / 0 / 0.1 |
| 비어 있는 도구 호출 ID | 기존 동작 유지 | 겹치지 않는 ID를 채운 Reply, 다음 tool_call_id 일치 | 기존 동작 유지 | 기존 동작 유지 | Google 0 / 0 / 0.1, 별도 대기·재호출 없음 |

### 보내지 않은 인자·변환 표

| 회사 | 보내지 않는 값 | 보내는 형태·이유 |
|---|---|---|
| OpenAI | max_tokens=None일 때 출력 상한, 비어 있는 tools | 기존 seed·temperature·max_completion_tokens 동작 유지 |
| Google | seed, max_completion_tokens | seed 명시 지원을 공식 호환 문서에서 확인하지 못해 생략. 상한이 있으면 max_tokens, 없으면 생략 |
| DeepSeek | seed, max_completion_tokens | 공식 Chat Completions 인자 목록에 seed 없음. 상한이 있으면 max_tokens, 없으면 생략 |
| Anthropic | seed, OpenAI 형식의 system 메시지·tool_calls·tool 역할·parameters·max_completion_tokens | system은 최상위, tool_use/tool_result, input_schema, 필수 max_tokens로 변환. max_tokens=None은 요청 전 ValueError |
| 공통 | 도구 정의의 access·origin·capabilities 등 내부 속성, price·max_api_retries·timeout_sec라는 API 본문 필드 | 이름·설명·입력 스키마만 전달. 가격은 로컬 계산, 재시도는 공용 루프, 남은 시간은 SDK timeout 옵션 |

공식 확인: [Gemini 호환 주소](https://aistudio.google.com/docs/openai?hl=ko) = `https://generativelanguage.googleapis.com/v1beta/openai/`, [DeepSeek 주소](https://api-docs.deepseek.com/) = `https://api.deepseek.com`, [DeepSeek 인자](https://api-docs.deepseek.com/api/create-chat-completion/), [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create), [Anthropic 오류·529](https://platform.claude.com/docs/en/api/errors), [Anthropic tool_result 선행 순서](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls). seed를 생략한 회사에서는 같은 seed에 따른 재현성을 보장하지 않습니다.

### 새 raise가 워커까지 전달될 때

| 위치·발생 조건 | 최종 처리 |
|---|---|
| 공용 재시도: 요청 전 시간 소진 | ModelError(timeout_wall_clock) → loop가 풀이 결과로 기록 |
| 공용 재시도: SDK timeout·429/5xx/연결 오류 재시도 소진 | ModelError(기존 이유) → loop가 prereg에 따라 풀이 결과로 기록 |
| 공용 재시도: 제한 시간을 넘어 도착한 성공 | ModelError(timeout_wall_clock) → loop가 풀이 결과로 기록 |
| 공용 재시도: 인증·요청 4xx | ValueError → worker가 현재 풀이 복구, eng_main이 작업 failed |
| _api_key: 회사 키 없음·빈 값 | ValueError → 현재 풀이 복구·작업 failed, API 요청 없음 |
| _tokens: 사용량 누락·음수·정수 아님 | ValueError → 현재 풀이 복구·작업 failed |
| _openai_reply: 응답·사용량 모양 부족 | 원문 없는 ValueError → 현재 풀이 복구·작업 failed |
| _anthropic_reply: 응답·사용량 모양 부족 | 원문 없는 ValueError → 현재 풀이 복구·작업 failed. JSON 비객체 인자는 예외가 아님 |
| anthropic_messages: 알 수 없는 메시지 역할 | ValueError → 현재 풀이 복구·작업 failed |
| ProviderModel: 지원하지 않는 provider | NotImplementedError → 현재 풀이 복구·작업 failed |
| ProviderModel: Anthropic max_tokens=None | ValueError → 현재 풀이 복구·작업 failed, API 요청 없음 |
| OpenAIModel: OpenAI 외 provider | 기존 전용 클래스의 NotImplementedError 유지 → 현재 풀이 복구·작업 failed |

`engine/loop.py`의 chat 호출·Reply.message·도구 JSON 검사·ModelError 처리와 `engine/worker.py`의 예외 복구, `workers/eng_main.py`의 즉시 실패 분기를 읽기 전용으로 재확인했습니다. engine·workers는 수정하지 않았습니다.

### 남은 빈틈·의문점

- 중요: 실제 API는 호출하지 않았습니다. 현재 로컬 키는 OpenAI만 있다는 사용자 설명을 기준으로 하며 추가 키를 요구하거나 읽어 출력하지 않았습니다. SDK 모의 성공은 실제 모델 호환성을 보장하지 않습니다. 체크리스트의 실제 API 확인은 미완료로 유지합니다.
- 중요: 입력이 너무 길어 발생하는 400(context 초과)도 현재 ValueError → 작업 failed입니다. 사용자 지시대로 이번에는 바꾸지 않았습니다. 비용이 발생한 뒤 사용량이 없는 경우·예외로 중단된 호출의 과금 보존도 기존 한계입니다.
- 중요: Anthropic은 max_tokens가 필수라 공통 runtime의 "비우면 모델 기본값"을 구현할 수 없습니다. 사용자 지시대로 기본값을 만들지 않고 ValueError로 막았습니다. 계약 변경 없음, 설정에서 명시 필요.
- 중요: 일부 모델이 요구하는 Gemini thought signature·DeepSeek reasoning_content 등 공급자 확장 필드는 현재 Reply 모양으로 왕복하지 않습니다. 이번에는 인터페이스를 변경하지 않았고 해당 모델의 실제 다중 도구 호출 호환성은 남았습니다.
- 작음: length는 Reply에 보존하지만 현재 loop가 별도 실패로 분류하지 않습니다. Anthropic cache 입력 토큰은 전체 입력에 합산하고 caller의 단일 입력 단가로 계산합니다. 캐시 할인·생성 할증 등 별도 단가와 확장 stop_reason 정책은 지원하지 않습니다.
- 의문점: Anthropic 출력 상한 생략과 공급자별 seed 지원 차이는 위와 같습니다. 계약·마이그레이션·engine·workers 변경, 커밋·push 없음.

## 2026-11-23 · Claude · taemin (실패 작업 무한 재시도 막기)
- 한 일: `workers/eng_main.run_once`가 예외마다 `retry=True`로 돌려 보내, 같은 이유로 실패하는 작업(해시 불일치·가격표 없음·검색 후보·쓰기 도구 호출)이 끝없이 다시 임대되던 문제를 고쳤습니다. `should_retry`: ValueError·TypeError·NotImplementedError(ContractError 포함)는 바로 작업 `failed`, 그 밖은 작업 attempts 가 `max_attempts`(기본 3) 미만일 때만 다시 넣습니다. `queue.reclaim(max_attempts=)`도 같은 상한으로 만료 임대를 `failed`로 둡니다(매번 프로세스를 죽이는 작업 대비). 풀이는 후보 실패로 기록하지 않고 pending 으로 남깁니다.
- 검증: 전체 **101 passed**, Ruff 0건. 새 검사 3개(영구 오류 즉시 failed·다시 안 빌림, 일시 오류 상한에서 failed, 회수 상한).
- 안 한 일 / 남은 일: 실패한 작업의 풀이는 pending 으로 남아 실험이 끝나지 않습니다 — 원인을 고친 뒤 작업을 다시 넣는 운영 절차(또는 API)가 필요합니다. 재시도 간격(백오프) 없음. 상한은 코드 상수이며 settings 계약에 `queue.max_attempts`를 넣을지는 4명 확인 사항입니다. 계약·DB 변경, 커밋·push 없음.
- 의문점: 없음.

## 2026-11-23 · Codex · taemin (큐 임대·회수·실험 잠금)
- 한 일: `common/queue.py`에 우선순위·SKIP LOCKED 임대, settings 임대 시간, attempts·leased_by·만료 검사, 연장·완료·실패·만료 회수를 구현했습니다. 실행 중 풀이를 pending으로 반환하면서 attempt를 증가시키고, 중단된 실험이면 cancelled로 바꾸는 것까지 작업 반환과 같은 트랜잭션입니다. 만료된 이전 워커는 회수 전에도 결과·비용을 저장할 수 없습니다. `run_trial(job=...)`의 최종 기록·비용·advance·작업 완료를 함께 커밋하며, 동시 완료가 채점 생성을 누락하지 않게 실험 행을 먼저 잠급니다. `lock_and_enqueue`는 DB 잠금·풀이·작업 생성·running 전환을 원자화하고 반복 요청 때 중복 생성하지 않습니다. `workers/eng_main.run_once`는 명시적 deps·연결 팩터리로 풀이 하나를 처리하고 별도 연결에서 기본 20초마다 연장합니다(최소 임대 60초 대응). 잡을 수 있는 오류는 작업을 반환하고 원래 예외를 올립니다.
- 검증: 전체 **98 passed**, backend 전체 Ruff 0건. 새 통합 검사 10개에서 잠긴 작업 건너뛰기·토큰 재발급·이전 토큰 거부, 별도 프로세스의 os._exit 비정상 종료, pg_terminate_backend DB 연결 종료 후 새 연결의 회수·재실행, 회수 후 이전 워커의 늦은 저장 차단, 중단된 풀이 취소, 별도 연결 연장·오류 반환, 동시 완료의 채점 실행 하나, 큐 완료 저장 실패 시 spans·장부 롤백, 잠금 중 작업 등록 실패의 전체 롤백·중복 요청을 확인했습니다. 가짜 모델·임시 DB 기준이며 실제 API나 실제 채점 완료를 의미하지 않습니다.
- 안 한 일 / 남은 일: `write_proxy.py`·`tool_search.py`, 풀이별 Docker/MCP와 환경 검사, 나머지 모델 3사 및 실제 API 검증, 실제 채점 완료는 남았습니다. P-05의 문항별 답 계약·승인 대상 비교 규칙은 ①② 협의가 필요합니다. `grading/eng_pipeline.py`도 미구현이라 채점 작업 생성까지 검증했습니다. 배포용 반복 실행 진입점·오류 후 재시도 간격/상한은 정하지 않았고 기존 registry는 변경하지 않았습니다. 큐 경로를 쓸 때는 새 run_once 또는 job을 넘기는 run_trial을 사용해야 하며, job 생략은 기존 독립 실행 검증용입니다. 중단 직전 메모리의 trace·과금 보존과 블로킹 외부 호출 강제 중단은 여전히 남았습니다. 기존 변경을 보존했고 계약·DB 정의·의존성 선언·브랜치 변경, 커밋·push 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): P-05의 미구현 계약을 임의로 추가하지 않았습니다. 재시도 운영 정책과 실제 채점 연결을 끝내기 전에는 체크리스트의 워커·advance 전체 완료로 표시하지 않았습니다.

## 2026-11-23 · Codex · taemin (예외 후 풀이 복구·오류 칼럼 수정)
- 한 일: `worker.run_trial`의 시작 이후 실행·trace 검사·최종 저장 전부를 예외 복구로 감쌌습니다. 현재 status=running과 시작한 attempt가 모두 같을 때만 pending으로 반환하고 attempt를 1 올리며 started_at을 비웁니다. 넘겨받은 다른 워커나 완료 상태는 수정하지 않습니다. 이미 중단된 실험이면 DB 규칙에 따라 pending 반환 후 cancelled로 처리합니다. 원래 예외는 그대로 다시 던지며 자동 모델 재호출은 하지 않습니다. 복구 자체가 실패하면 원문 DB 오류를 노출하지 않는 복구 실패 안내를 원래 예외에 붙입니다. `sa_spans.error`가 존재하는 것을 확인하고 INSERT의 전용 error 칼럼에 기록하도록 수정했습니다(이전 attributes 저장은 잘못된 구현이었습니다).
- 검증: 전체 **88 passed**, backend 전체 Ruff 0건. 쓰기 미지원·인증/미지원 공급자/응답 부족에 해당하는 모델 예외·취소·최종 인계 실패에서 상태 복구를 확인했습니다. 인계 실패 시 spans와 장부 롤백 후 attempt 2로 재실행이 완료됩니다. 다른 워커 attempt 보존, 중단된 실험의 취소, 복구 실패 시 원래 예외 보존, 도구 오류의 error 칼럼 저장도 임시 DB에서 확인했습니다. 기존 테스트의 running 잔류 기대값을 새 복구 동작과 실제 재실행 확인으로 갱신했습니다.
- 안 한 일 / 남은 일: 이 복구는 Python이 예외를 처리하고 DB 연결이 사용 가능할 때 작동합니다. 프로세스 강제 종료·DB 단절의 복구는 큐 임대/회수 단계에서 구현해야 합니다. 중간 비용 보존도 이전 기록대로 남아 있습니다. 쓰기 도구는 여전히 미지원이며 부르면 안전하게 예외·상태 복구됩니다. 스키마 자체 검증·length 응답 정책은 변경하지 않았습니다. max_steps의 모델+도구 합산 설명은 이미 common.schema.json의 runtime.max_steps에 있으므로 계약을 고치지 않았습니다. 계약·DB 정의·브랜치 변경, 커밋·push 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 앞선 기록의 “예외가 나면 running에 머물 수 있음”은 위의 잡을 수 없는 종료/연결 장애에 한정됩니다.

## 2026-11-23 · Codex · taemin (실행 코어 1~3: 읽기 경로)
- 한 일: DB 없는 `engine/loop.py`와 `engine/tracing.py`, 모델 공통 경로 `common/llm.py`를 구현했습니다. `OpenAIModel.chat`과 `FakeModel.chat`은 같은 `Reply`(글·도구 호출·사용량·실제 모델 이름·비용·시간·재시도)를 반환합니다. OpenAI SDK 자동 재시도를 끄고 runtime 횟수·남은 시간으로 제어합니다. 출력 토큰 상한을 비우면 계약대로 제공자 기본값을 쓰며, `max_steps`는 모델 호출과 각 도구 호출을 합산합니다. 잘못된 도구 인자는 실행하지 않고 모델에 오류로 돌려줍니다. 오류 분류는 기존 `checks.run_outcome_for`와 prereg를 그대로 따릅니다.
- 연결 모양: `run_agent(snap, task_prompt, seed, Dependencies(model, call_tool), prereg=prereg)` → `RunResult.trace`. `call_tool(name, args, timeout_sec)`는 문자열을 반환하고 환경 장애는 `ToolEnvironmentError`로 알립니다. 모델 호출은 `common/llm.py`를 통하며 DB는 직접 읽지 않습니다. 호출자는 `Price`로 가격을 넘기고 반환된 비용을 자기 문맥에서 저장합니다. 워커는 settings의 현재 `price.<모델>`을 읽고 실제 모델에 가격표가 없으면 실행하지 않습니다.
- DB 연결: `run_trial(conn, trial_id, deps=...)`가 스냅샷 해시·예산·현재 상태를 확인하고, 모델/도구 호출 동안 DB 트랜잭션을 유지하지 않습니다. 최종 spans·호출별 비용 장부·trial 결과·`advance.on_trial_finished`를 한 트랜잭션으로 저장합니다. attempt가 달라지면 저장을 거부합니다. 취소는 후보 실패로 저장하지 않고 `RunCancelled`로 올립니다. 도구 설명 토큰은 측정할 수 없어 trace에서 생략하고 DB에는 NULL로 둡니다. 기본 deps는 없으므로 등록된 기존 작업 핸들러만으로 유료 모델이 실행되지 않습니다.
- 검증: 새 테스트 26개 포함 전체 **80 passed** (`scripts/test.ps1`), backend 전체 Ruff 0건·추가/수정한 Python 7개 포맷 검사·diff 공백 검사 통과. OpenAI는 SDK 모의 응답으로 확인했습니다. 가짜 모델이 T2-0 조회 → 답변 → 실제 임시 DB 저장까지 돌고, 두 풀이 완료 후 채점 작업 하나가 생기는 것을 확인했습니다. 예산 소진 시 호출 차단·저장 중 인계 실패 시 전체 최종 기록 롤백·오래된 attempt 저장 거부도 확인했습니다. 새 워커 테스트는 기존 E2E와 별도 임시 DB를 사용해 전역 집계에 영향을 주지 않습니다. 테스트 실행 스크립트에 이미 선언돼 있던 openai를 추가했으며 의존성 선언·lock·계약은 변경하지 않았습니다.
- 안 한 일 / 남은 일: 실제 API 호출, 나머지 3개 회사, Docker/MCP·시작 전 환경 검사, 확인 도구·쓰기 프록시·쓰기 기록, 검색·재생, 채점기 구현은 다음 단계입니다. 쓰기·확인·검색은 미지원 예외로 막습니다. 큐 임대·연장·회수·임대 토큰 펜싱·워커 메인도 아직 없습니다. 실행 중 취소/예외/프로세스 종료로 최종 저장에 도달하지 못하면 메모리의 trace와 비용이 남지 않고 trial이 running에 머물 수 있어, 실사용 전에 큐 복구와 중간 비용 보존을 연결해야 합니다. 도구 콜백에는 남은 시간을 전달하지만 블로킹 호출을 강제 중단하는 기능은 아직 없습니다. 가짜 실행 결과는 테스트용이며 실제 ML/DL 학습 성능의 근거로 사용하지 않습니다. 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 계약 변경 없음. P-02의 429 분류는 prereg의 기존 값대로 유지했습니다. P-05의 문항별 답 계약은 이번 범위에 포함하지 않았습니다.

## 2026-11-23 · Codex · taemin (공통 DB 연결)
- 한 일: common/db.py에 get_database_url·connect를 구현했습니다. 환경 변수 우선, 없으면 저장소 루트 .env를 읽되 프로세스 환경은 변경하지 않습니다. URL·포트·접속 제한 시간을 확인하고 기본 tuple 행·트랜잭션 연결, 선택적 autocommit을 제공합니다. 새 test_eng_db.py에서 설정 우선순위·잘못된 설정의 비밀값 비노출·조회·커밋·롤백·연결 종료·autocommit을 확인했습니다. 기존 선언된 python-dotenv를 테스트 실행 환경에 추가하고 test.ps1이 실패 코드를 전달하게 수정했습니다. 전체 54 passed, Ruff·추가한 두 파일 포맷 검사 통과.
- 안 한 일 / 남은 일: 큐·워커·API 통합은 아직 구현하지 않았습니다. 로컬 PostgreSQL 서비스를 기동했고 기존 볼륨은 app 계정/빈 app DB여서 그대로 보존한 채 별도 slotagent DB를 만들고 빈 DB에만 0001~0003을 적용했습니다. 예시에서 로컬 .env를 처음 만들고 기존 초기 계정 app에 맞췄습니다(실제 API 키 없음, Git 제외). 공통 connect로 PostgreSQL 17.11·제품 테이블 33개·template_scope 존재를 조회 확인했습니다. DB 서비스는 개발용으로 실행 중입니다. 계약·의존성 선언·lock 변경, 커밋·푸시 없음. 생성 캐시·임시 파일은 정리했습니다.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 로컬 계정명 차이는 .env에만 반영하고 공유 .env.example과 기존 DB는 변경하지 않았습니다.

## 2026-11-23 · Codex · taemin (협업 체크리스트 간소화)
- 한 일: 사용자 피드백에 따라 협업 HTML을 51개 상세 항목에서 4단계·12개 핵심 체크로 줄였습니다. ④에게 받기→②에게 받기→① 연결→공동 결과 확인을 세로로 배치하고 요청 문구·받을 것·넘어가는 기준을 크게 표시했습니다. 기술 기준과 파일 메모는 접어서 숨겼습니다. 자동 저장·JSON·인쇄는 유지하고 이전 상세 기록은 전체 근거를 보존하면서 대응 항목이 모두 완료된 경우만 새 체크로 옮깁니다. 저장·JSON 왕복·이전 기록 변환·초기화·인쇄·반응형 화면을 확인했고 임시 파일은 삭제했습니다.
- 안 한 일 / 남은 일: 협업 HTML과 인계 기록만 수정했습니다. 코드·계약·공식 구현 체크리스트는 변경하지 않았습니다. 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음.

## 2026-11-23 · Codex · taemin (①②④ 협업 체크리스트 HTML)
- 한 일: docs/roles/SlotAgent_협업체크리스트_1123.html을 만들었습니다. 공통 예시 합의→④ 등록 자료→② 평가 자료→① 연결→공동 검수의 51개 수동 체크, 근거·회의·인계 메모, 담당별·미완료 필터와 진행률, 브라우저 저장, JSON 내보내기·가져오기, 초기화 확인, 전체 인쇄를 제공합니다. 승인·거절 존중·무단 쓰기의 기대 결과와 경계 사례, 계약 합의 지점, 상대에게 요청할 문구와 다음 개발 흐름을 적었습니다. Playwright로 저장·새로고침·필터·JSON 왕복·오류 거절·초기화 취소/승인·인쇄·저장 차단 시 내보내기·1440/768/390px 가로 넘침을 확인하고 화면을 검토했습니다. 검증용 JSON·이미지는 삭제했습니다.
- 안 한 일 / 남은 일: HTML과 이 기록만 추가했습니다. 체크 기록은 브라우저 개인 상태로 저장되며 공식 체크리스트·팀 승인·DB 검증을 자동 갱신하지 않습니다. 코드·계약·다른 역할 작업물과 docs/checklist.md의 구현 완료 칸은 변경하지 않았습니다. 백엔드 테스트·커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 거절 경로의 성공 조건과 P-05 세부 계약은 ①②가 확인할 항목으로 두었고 임의 확정하지 않았습니다.

## 2026-11-23 · Codex · taemin (기술 스택 결정 동기화)
- 한 일: 기술 스택 HTML의 P-05 미정 문구를 문항별 고정 가짜 답·공통 확인 도구·승인 대상 비교·풀이별 초기화로 갱신했습니다. P-03의 Docker·stdio·시작 전 검사·연습용 서버 시간 전제와 P-13 기능 사전 결정도 반영했습니다. P-05의 평가팩 계약·도구 정의·비교 규칙은 추가 구현할 항목으로 구분했습니다. 데스크톱·모바일 문구·가로 넘침을 확인하고 검증 이미지는 삭제했습니다.
- 안 한 일 / 남은 일: HTML과 인계 기록만 수정했습니다. 계약·코드·체크리스트는 변경하지 않았습니다. 문서 변경이라 백엔드 테스트는 생략했습니다. 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 정책 결정 완료와 계약 구현 예정 상태를 구분했습니다.

## 2026-11-23 · Claude · taemin (P-03·P-05·이름표 정함)
- 한 일: decisions_pending 에 P-03(연습용 MCP 서버를 풀이별 Docker + stdio, 동결 데이터, 시작 전 검사)·P-05(문항별 가짜 사용자 답, 같은 확인 도구, 승인 대상과 쓰기 비교)·P-13(기능 이름표 사전) 정함. `docs/capabilities.md` 초안(이름표 8개, 규칙, ②④ 확인할 것). checklist 1절 갱신. AGENTS.md(로컬) 다시 정리.
- 안 한 일 / 남은 일: P-05 를 위한 평가팩 계약 칸(문항별 승인·거절 답)과 확인 도구 `request_user_confirmation` 정의는 ①② 가 계약 변경으로 (CHANGELOG). 이름표 코드 검사 목록은 사전이 안정된 뒤. 기술 스택 문서(docs/architecture/SlotAgent_기술스택_1123.html)의 "P-05 미정" 표기는 이제 정함으로 고쳐야 함. 커밋 안 함.
- 의문점: 없음.

## 2026-11-23 · Codex · taemin (기술 스택 설명 문서)
- 한 일: 사용자 요청으로 docs/architecture/SlotAgent_기술스택_1123.html을 새로 작성했습니다. 기획서 1.3 기준으로 기술별 역할·선택 이유·사용 예시를 쉬운 말로 설명하고, 화면→서버→DB→실행→판정 흐름, 모델 회사 4종·공통 어댑터, 쓰기 실행 방식, P-01 확정과 P-05·P-11 미정, 고도화·선택 기술을 구분했습니다. Playwright로 7개 섹션·20개 설명 카드·15개 요약 행·목차·인쇄 버튼·1440/768/390px 가로 넘침·JS 오류를 확인하고 데스크톱·모바일 렌더링을 검토했습니다. 임시 이미지는 삭제했습니다.
- 안 한 일 / 남은 일: 기술 스택 HTML과 이 인계 기록만 작성했습니다. 코드·계약·의존성·다른 문서는 변경하지 않았습니다. 문서 작업이라 백엔드 테스트는 재실행하지 않았습니다. 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 채택한 기술과 구현 완료를 구분했습니다.

## 2026-11-23 · Codex · taemin (최신 상태 검토)
- 한 일: 현재 작업 폴더를 수정 없이 검토했습니다. scripts/test.ps1 38 passed, Ruff check --no-cache . 통과, uv lock --check --offline 233 packages 일치, docker compose config --quiet와 staged/unstaged diff 공백 검사 통과. 최신 skeleton과 계약 스키마 16개·예시 8개 일치를 확인했고 개인 AI 파일의 Git 제외도 확인했습니다. 테스트 생성 캐시는 삭제했습니다.
- 안 한 일 / 남은 일: 검토 발견 사항만 보고했습니다. README.md에는 30 passed·P-01 미정·tool_search 미반영, contracts/README.md에는 50개 한도·exclude 선택 설명이 남아 있습니다. 공유 기술 스택 HTML은 현재 docs에 없습니다. 이미 커밋된 0003에 template_scope·러너 토큰 칸을 추가한 상태로, backend/db/README.md의 합친 뒤 0004부터 추가 규칙과 다릅니다. 새 DB 테스트는 통과하지만 기존 DB 업그레이드는 별도 마이그레이션이 필요합니다. Ruff 수정 등 unstaged 변경도 남아 있습니다. 코드·스키마·의존성 변경, 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 위 마이그레이션 규칙과 파일 상태의 차이를 임의로 고치지 않고 보고했습니다. 기획서 1.3 계약의 4명 확인 필요 기록도 유지돼 있습니다.

## 2026-11-23 · Claude · taemin (ruff 정리)
- 한 일: 뼈대부터 있던 ruff 경고 21건을 0건으로. 자동 수정(import 정렬, collections.abc, datetime.UTC, functools.cache, 안 쓰는 import) + 손으로 zip(strict=True) 4곳, 안 쓰는 반복 변수 이름 앞에 _. intake/service.py 는 ④ 구현 자리라 힌트 import 를 noqa 로 남기고 add_candidate 설명에 template_scope 저장을 적음. 동작 변경 없음, 테스트 38 passed.
- 안 한 일 / 남은 일: skeleton(검증용 원본)은 정리 안 함. 커밋 안 함.
- 의문점: 없음.

## 2026-11-23 · Claude · taemin (DB 추가 2개)
- 한 일: `sa_experiment_candidates.template_scope`(실행 전 범위 판정 저장, 계약 common `$defs/template_scope`, needs_review 는 CHECK 로 저장 못 함, 실험 잠금 뒤 못 바꿈)·`sa_agents.runner_token_hash`(UNIQUE)·`runner_token_revoked_at`(러너 연결 토큰, 해시만). NAMES.md·db_names·e2e(저장·거절 확인)·CHANGELOG·review_1122. 테스트 38 passed. ERD 다시 빌드(318칸, 150/10 통과), skeleton 도 같이.
- 안 한 일 / 남은 일: 실험 후보를 넣는 ④ 코드에서 `checks.template_scope` 결과를 채우는 일, 러너 토큰 발급·확인 API(④). 커밋 안 함.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음.

## 2026-11-23 · Claude · taemin (기획서 1.3 반영)
- 한 일: ① P-01 확정(범위 밖 = 실패) — prereg·settings `fail` 만, `tool_def.capabilities` + `sa_templates.required_capabilities` + `checks.template_scope`(실행 전 판정), 리포트 `detail.in_scope`. ② 쓰기 도구 `write_mode`(업로드 fake·exclude_tasks / 러너 fake·test_space / API dry_run 필수), 쓰기 도구 10개까지 `checks.check_write_modes`. ③ 모델 회사 `model_provider` 4종(DB·등록 요청·스냅숏). ④ 도구 50개 한도 뺌(토큰 상한 P-11). ⑤ Tool 자리 먼저 `snapshot.PHASE1_KINDS`, 새 MCP 서버 후보 거절. CHANGELOG·contracts/README·review_1122 8차·decisions_pending(P-01 정함, P-11·P-12 추가)·.env.example(키 4종). 테스트 38 passed. 저장소 밖: ERD v1.2 다시 빌드(150/10 통과), 기술스택 문서·부록(50개, dev/held 15/35 예) 고침, skeleton 도 같이 맞춤(38 passed).
- 안 한 일 / 남은 일: 4명 확인(계약 변경). `common/llm.py`·`template_scope` 를 부르는 plan-proposal·리포트 코드. 기획서 1.3 문서의 "평가 워커(Inspect AI)"·"PostgreSQL 16" 표기는 사용자가 고칠 것. 커밋 안 함.
- 의문점 (계약·미정 사항과 부딪힌 곳): P-05(사용자 확인)는 그대로 미정. 1.3 5.5 예시의 "사용자에게 확인 요청 → 승인"은 P-05 ①안(정해 둔 사용자 답)과 맞음.

## 2026-11-23 · Codex · taemin
- 한 일: 사용자 요청으로 CHANGELOG의 11/23 계약 변경 표시를 "④ 확인함(11/23)"으로 바꾸고 최근 인계 기록의 ④ 확인 대기 항목을 정리했습니다.
- 안 한 일 / 남은 일: 확인 표시만 수정했습니다. 코드·스키마·테스트 변경, 커밋·푸시 없음. 문구 변경을 확인했고 실행 테스트는 생략했습니다.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음.
## 2026-11-23 · Codex · taemin
- 한 일: 사용자가 복원한 현재 파일을 수정 없이 재검증했습니다. scripts/test.ps1은 33 passed, uv lock --check --offline은 233 packages로 통과했고 docker compose config --quiet·git diff --check도 통과했습니다. contracts/schemas 16개와 examples 8개를 최신 원본과 대조해 일치를 확인했습니다. AGENTS.md·CLAUDE.md·로컬 도구 설정의 Git 제외도 확인했습니다. 테스트 생성 캐시와 불필요해진 계약 복원 패치는 삭제했습니다.
- 안 한 일 / 남은 일: Ruff check --no-cache .는 21건 실패(import 정리·미사용 항목·zip strict 등). 자동 수정하지 않았습니다. common/llm.py와 화면 타입 생성 파일은 아직 없으며 구현 예정입니다. Compose 실제 기동·동시 워커·격리는 이번 검증 범위가 아닙니다. 코드·계약·의존성 변경, 커밋·푸시 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): 핵심 복원 누락은 해소됐지만 정적 검사까지 완료된 상태는 아닙니다.

## 2026-11-23 · Claude · taemin
- 한 일: 패키지를 다시 덮으면서 빠졌던 11/23 계약 변경을 되살림 — 질문을 연결 방식에서 빼고 `sa_agent_versions.questions_used`, `sa_agents.domain_code`, 도구 검색 후보 `tool_search`(component_kind·component_spec·config_snapshot·checks·snapshot). DB 는 0003 끝, CHANGELOG·contracts/README·review_1122 7차, 예시(후보 C)·테스트 3개 추가. 덮기 전 18개 파일이 모두 원본 그대로인지 확인한 뒤 바꿈(다른 수정 없음). scripts/test.ps1 의 중복 -q 를 빼서 요약 줄이 보이게 함. 테스트 33 passed.
- 안 한 일 / 남은 일: 도구 검색 실행(engine/tool_search.py, W5). 커밋·push 안 함.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. P-01·P-05 값은 건드리지 않음.

## 2026-11-23 · Codex · taemin
- 한 일: 이전 폴더 검토의 누락을 재점검했습니다. 최소 뼈대로 바뀐 backend/pyproject.toml을 현재 lock의 프로젝트 메타데이터(일반 의존성 26개·개발/GPU/Linux 그룹)와 합의한 스택에 맞춰 복원했습니다. 인덱스의 이전 선언에는 Django·Celery·LangChain이 있어 그대로 덮어쓰지 않았습니다. pgvector PostgreSQL 17·Redis 캐시 Compose와 OPENAI_API_KEY·REDIS_URL 환경 예시, 인계 형식 안내를 복원했습니다. uv lock --check --offline(233 packages), docker compose config --quiet, 현재 계약·DB 테스트 30개와 수정 파일 공백 검사를 통과했습니다. 테스트 생성 캐시는 삭제했습니다.
- 안 한 일 / 남은 일: 최신 뼈대의 11/23 계약 변경은 원본 CHANGELOG·검토 기록에 ④ 확인 필요가 남아 있어 적용하지 않았습니다. contracts·예시·DB·공통 코드·추가 테스트를 포함한 artifacts/contract-1123-restore.patch를 만들고 git apply --check --ignore-space-change로 적용 가능성만 확인했습니다. 4명 확인 완료 여부를 사용자에게 질문했습니다. 현재 30개 통과가 누락된 계약 복원을 검증했다는 뜻은 아닙니다. 커밋·푸시·Compose 실제 기동 없음.
- 의문점 (계약·미정 사항과 부딪힌 곳): AGENTS.md §5의 계약 변경 4명 확인 규칙 때문에, 확인 기록이 남아 있는 변경은 임의로 반영하지 않았습니다.

## 2026-11-23 · Codex · taemin
- 한 일: 사용자 지시에 따라 앞으로 모든 작업을 taemin에서 진행하도록 로컬 AGENTS.md를 변경했습니다. 기존 미커밋 변경을 유지한 채 taemin으로 전환하고, taemin과 같은 커밋임을 확인한 codex 작업 브랜치 4개와 claude/contract-1123 브랜치를 일반 삭제(-d)했습니다.
- 안 한 일 / 남은 일: 소스·계약·의존성 변경, 커밋·푸시 없음. main·dev·원격 브랜치는 유지했습니다. Git 상태로 미커밋 변경 보존을 확인했고 실행 테스트는 수행하지 않았습니다.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음. 사용자의 새 지시가 기존 브랜치 규칙을 대체합니다.

## 2026-11-23 · Codex · codex/ignore-local-agent-files
- 한 일: 폴더와 Git 추적 상태를 점검하고 .gitignore에 개인 AGENTS.md·CLAUDE.md(대소문자 변형 포함), .agents/·.codex/·.claude/·.mcp.json, 로컬 도구 설정, 캐시·테스트 결과, artifacts/와 임시 검증 폴더를 추가했습니다. 파일은 삭제하지 않았습니다. git check-ignore로 개인 파일 제외와 .env.example·공유 HTML 포함을 확인했습니다. 개인 지침 파일은 추적 전이라 인덱스 제거가 필요하지 않았습니다.
- 안 한 일 / 남은 일: 코드·계약·의존성은 변경하지 않았습니다. 현재 AGENTS.md §3은 이전 요약형이고 backend/pyproject.toml은 최소 뼈대(slotagent)지만 uv.lock의 프로젝트는 skn35-final-4team이라 최신 설정과의 정합성 확인이 필요합니다. frontend/는 README만 있습니다. 루트 promptfoo용 package.json·node_modules는 유지했습니다. 테스트 실행 없이 Git 제외 규칙만 검증했습니다.
- 의문점 (계약·미정 사항과 부딪힌 곳): 앞서 확정한 기술 결정 표와 현재 파일 내용이 달라 임의 복원하지 않고 사용자에게 보고합니다.

## 2026-11-23 · Codex · codex/refresh-skeleton-package
- 한 일: 최신 원본의 6차 DB 이름 규칙으로 복사용 패키지를 구성했습니다. db를 backend/db로, web을 frontend로 옮기고 테스트의 SQL·시드 경로와 CODEOWNERS를 맞췄습니다. 오케스트레이터·MCP·도구 검색·서빙 구현 자리를 포함하고 AGENTS.md의 LLM 경계를 반영했습니다. PostgreSQL 17 Compose와 .env.example을 추가했습니다. 계약·DB 연결 테스트 30개 통과.
- 안 한 일 / 남은 일: 실제 실행 엔진·UI·고도화 구현, 동시성·격리 검증. Compose 기동은 검증하지 않았습니다. P-01·P-05 등 임시 값과 계약 스키마는 변경하지 않았습니다.
- 의문점 (계약·미정 사항과 부딪힌 곳): 없음.
