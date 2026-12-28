# SlotAgent 시스템 구성도

12월 24일 제출본을 옮긴 것이다. [구글 드라이브 원본](https://docs.google.com/document/d/1nu8myPqKVv5dNCODEQ5Wwdh8dQhP_XIk/edit)

제출 뒤 12월 26일에 SlotBot 가이드 검색에 임베딩 검색이 더해졌다([guide_hybrid.py](../../backend/src/slotagent/chatbot/guide_hybrid.py)). 아래의 검색 설명은 12월 24일 기준이다.

SK 네트웍스 Family AI 35기 : 4팀 시스템 구성도

| 산출물 단계 | 모델배포                                                      |
|-------------|---------------------------------------------------------------|
| 제출 일자   | 2026. 12. 24.                                                |
| 깃허브 경로 | https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM |
| 작성 팀원   | 박민하                                                        |

## 1. 전체 서비스 구조 (Service Architecture)

![SlotAgent 전체 서비스 구조](시스템_구성도.png)

아키텍처 설계 설명 (SlotAgent: MCP 도구 교체 비교·판정 플랫폼)

- 계층형 분리 구조: 프런트엔드(Next.js 16, web 컨테이너)와 백엔드(FastAPI, api 컨테이너)를 분리했다. 백엔드는 사용자 요청을 받는 REST API·LangGraph 그래프(에이전트 제어)와, 실험을 실제로 실행하는 워커(worker 컨테이너)로 나뉜다. 외부 연동 MCP는 두 갈래다. 외부 클라이언트에 기능을 주는 SlotAgent MCP 서버와, 풀이 컨테이너 안에서 평가 도구를 주는 연습용 MCP 서버다.

- LangGraph State Schema: SlotBot은 RouterState(text·intents·scope·pending·current·sections·reply)를 공유하며 restore_context → classify → resolve → dispatch → ask_result / ask_status / ask_guide / handoff → compose 순으로 전이한다. 계획 오케스트레이터는 OrchState(goal·candidate_ids·proposal·approval_hash·experiment_id·analysis_id·explanation)를 공유하며 goal → candidates → propose → plan_ok(사용자 승인 interrupt) → start_run → watch → explain → improve 순으로 진행한다.

- 비동기 처리 구조: 실험 하나는 수백~수천 번의 모델 호출이라 오래 걸린다. API는 PostgreSQL의 sa_jobs 작업 큐에 작업만 넣고 바로 응답한다. worker 컨테이너 N개가 작업을 임대(lease)해 처리하고, 워커가 죽으면 임대가 만료된 뒤 다른 워커가 이어받는다. 화면은 상태 API(/status)로 진행률과 비용을 조회한다.

- MCP Host-Server 관계: 실행 워커가 MCP Host(클라이언트)다. 풀이마다 새로 띄운 Docker 컨테이너 안의 연습용 MCP 서버와 stdio로 통신한다. 모델은 워커의 공통 어댑터를 거쳐 도구 목록을 받고 도구 호출을 요청하며, 쓰기 도구 호출은 쓰기 프록시가 가로채 가짜 결과를 돌려준다. 외부 MCP 클라이언트(Claude Desktop 등)는 SlotAgent MCP 서버의 도구 5개로 실험을 조회·생성·시작한다.

서비스 설계 목표 및 전략:

- 상태 보존형 워크플로우: SlotBot과 계획 오케스트레이터는 LangGraph PostgresSaver 체크포인트에 대화·승인 상태를 저장해 서버가 재시작돼도 이어서 진행한다. 실험 실행은 sa_jobs 임대·복구로 워커가 강제 종료돼도 남은 풀이부터 다시 처리하고, 비용은 중복 집계하지 않는다.

- 확장 가능한 도구 연동: 비교할 도구를 MCP 서버 단위로 등록한다. 연습용 MCP 서버(Docker 이미지), 고객 PC의 러너, 원격 HTTP MCP(GitHub MCP 등)를 같은 실행 루프에 연결해 코드 수정 없이 후보 도구를 바꿔 끼운다.

- 공정한 비교와 재현성: 모델·프롬프트·데이터 버전을 고정하고 도구 한 자리만 바꾼다. 평가팩과 연습 이미지는 해시(digest)로 잠그고, 판정 기준(비열등 마진·유의수준·예산)은 실행 전에 사전 등록한다.

## 2. 시스템 구성 요소 상세 (System Components)

#### 2.1 배포 환경 (Deployment)

- 클라우드 인프라: AWS EC2(Linux) 한 대에 Docker Compose로 web·api·worker 컨테이너를 띄운다. DB는 관리형 서버리스 PostgreSQL인 Neon을 공용 DB로 쓴다. dev 브랜치에 반영하면 EC2에 자동 배포된다.

- 컨테이너화: backend/Dockerfile(python:3.12-slim) 하나로 api·worker 이미지를, frontend/Dockerfile(node:24-slim, 2단계 빌드)로 web 이미지를 만든다. 평가팩의 연습용 MCP 서버는 버전별 이미지로 만들고 digest를 고정한다.

- 확장·운영: 워커는 docker compose --scale worker=N으로 늘린다. 12/22 부하 측정(4코어·15GB)에서 워커 6개 동시 실행 시 메모리 최대 2.8GB, CPU는 포화여서 워커 6개 안팎을 권장한다. 워커를 멈출 때는 최대 5분(stop_grace_period) 동안 하던 풀이를 마친다.

#### 2.2 서버 구성 (Server)

- 백엔드 API 서버: FastAPI + Uvicorn. 에이전트·후보 등록, 계획 제안, 실험 실행·중지·상태·결과 API, 러너 API(/runner/v1), 소셜 로그인과 요금제 제한을 맡는다. LangGraph 그래프(SlotBot, 계획 오케스트레이터)를 이 프로세스에서 실행하며, 요청은 JSON Schema 계약으로 검사한다.

- 실행 워커 (eng_serve): DB 작업 큐에서 풀이를 임대해 모델↔도구 반복을 실행하고, 호출 기록(sa_spans)·토큰·비용을 저장한 뒤 채점·통계·리포트로 넘긴다. Docker 소켓으로 풀이별 컨테이너를 만들고 지운다.

- MCP 서버: ① SlotAgent MCP 서버: 외부 MCP 클라이언트에 get_results·calc_sample_size·create_experiment·start_run·write_report 5개 도구를 제공한다(쓰기 도구는 사용자 확인 토큰 필수). ② 연습용 MCP 서버: 평가팩의 IT 운영 도구를 고정 데이터 위에서 제공하며 풀이마다 새 컨테이너로 뜬다.

- 고객 러너 CLI: 고객이 자기 PC에서 자기 API 키·자기 MCP로 풀이를 실행하고, 서버에서 작업을 받아 기록만 제출한다(login·doctor·run, 서명 토큰).

#### 2.3 데이터 저장소 (Storage)

- 정형 데이터베이스 (PostgreSQL 17, Neon): sa\_ 접두사 테이블에 사용자·에이전트·후보·평가팩·실험·풀이·호출 기록(sa_spans)·채점·분석·리포트·결제를 저장한다. 작업 큐(sa_jobs)도 같은 DB에 둔다. 스키마는 SQL 마이그레이션 24개(0001~0024)로 관리하고, 접속은 psycopg 3와 DATABASE_URL 하나로 한다.

- LangGraph 상태 저장소: 같은 PostgreSQL의 체크포인트 테이블(langgraph-checkpoint-postgres)에 SlotBot·오케스트레이터의 그래프 상태를 대화(thread) 단위로 저장한다.

- 평가팩·연습 데이터: 문항(pack.json)·골든 궤적·고정 데이터는 Git으로 관리하고, 실험 전 DB에 적재해 해시로 잠근다. 연습 데이터는 컨테이너 안에 읽기 전용으로 둔다.

- 벡터·그래프·캐시 저장소: 쓰지 않는다. 사용 안내 검색은 문서 수가 적어 rank-bm25 키워드 검색으로 충분했다. DB 이미지(pgvector)는 벡터 확장을 포함하지만 지금은 임베딩을 저장하지 않으며, Redis는 로컬 Compose에 선택 캐시로만 정의돼 있다(코드에서 미사용).

#### 2.4 모델 서빙 (Model)

- 평가 대상 모델 (외부 API): OpenAI·Anthropic·Google Gemini·DeepSeek 4개 공급자를 공통 어댑터 한 곳에서 호출하고 토큰·비용을 같은 형식으로 기록한다. SlotBot의 답변 문장도 외부 API 모델(SLOTAGENT_CHAT_MODEL)이 쓰지만, 판정·수치는 서버가 확정한 값만 보여 준다.

- LLM 판정 모델: gpt-6.2-sol(판정 설정 RC-1.15, 질문당 3표 + 불일치 시 결정표). 규칙으로 확인할 수 없는 항목만 판정하며, 통계 판정에는 LLM을 쓰지 않는다.

- 자체 파인튜닝 모델 (sLLM): Qwen3-4B-Instruct-2507에 LoRA(r16, TRL)로 판정기를 학습했다(RunPod A40 48GB). 운영 판정기를 대체할 만큼의 정확도를 확인하지 못해 운영에는 적용하지 않았고, vLLM 서빙 환경(serving/)만 준비했다.

- 보조 ML 모델: 오답 위험 예측 LightGBM(사전 실험 기록으로 학습). 채택·기각 판정에는 쓰지 않는 참고 지표다.

#### 2.5 외부 연동 (External Integration)

- MCP(Model Context Protocol): 비교 대상 도구는 MCP 서버로 연결한다. stdio(풀이별 Docker 컨테이너)와 원격 HTTP MCP(예: GitHub MCP, 읽기 전용으로 확인)를 지원한다. SlotAgent 자체도 MCP 서버로 외부 에이전트에 기능을 제공한다.

- LLM 공급자 API: OpenAI·Anthropic·Google·DeepSeek. Gemini·DeepSeek는 OpenAI 호환 주소로 호출한다. API 키는 서버 .env에만 두고 풀이 컨테이너에는 전달하지 않는다.

- 소셜 로그인·결제: Google·Naver·GitHub OAuth 로그인, 토스페이먼츠 구독 결제(테스트 키로만 검증).

## 3. 연결 관계 및 데이터 흐름

#### 3.1 데이터 이관 흐름 (평가팩 → DB)

1.  평가팩 작성: IT 운영 업무 시나리오로 문항 유형·문항·고정 데이터·골든 궤적을 만든다(본실험 팩: dev 30유형 150문항, held 40유형 200문항).

2.  검증: 골든 궤적을 제품 채점기로 재생해 기대 판정과 일치하는지 확인하고(불일치 0건), 연습용 MCP 서버 이미지를 빌드해 도구 응답과 digest를 대조한다.

3.  적재·잠금: load_pack으로 PostgreSQL에 draft로 적재하고 검수 기록을 남긴 뒤 잠근다(fingerprint 고정). 잠근 팩은 고치지 않고 새 버전으로 바꾼다.

4.  Migration: DB 스키마는 번호 붙은 SQL 마이그레이션으로 관리하고, 배포한 파일은 고치지 않고 새 번호로 변경한다. 로컬 개발 DB(Docker postgres)에서 확인한 뒤 공용 Neon DB에 적용한다.

#### 3.2 실시간 요청 처리 흐름

1.  사용자 요청: 화면에서 에이전트와 비교할 도구 후보를 등록하거나, SlotBot에 자연어로 목표·질문을 입력한다.

2.  그래프 진입: FastAPI가 요청을 계약으로 검사하고 LangGraph 초기 State(user_id·text·context)를 만들어 체크포인트 thread에 연결한다.

3.  의도 분석 및 계획: SlotBot 라우터가 질문을 결과·진행·사용 안내·실험 상담으로 분류해 해당 노드로 보낸다. 실험 상담이면 계획 오케스트레이터가 문항 수·반복·예산을 제안하고 사용자 승인(interrupt)을 기다린다.

4.  실험 실행 (비동기): 승인되면 실험 구성을 DB에 고정하고 sa_jobs에 풀이 작업을 만든다. 워커가 작업을 임대해 풀이마다 새 컨테이너의 MCP 서버와 모델을 반복 호출하고 모든 호출을 기록한다.

5.  채점·판정: 규칙 채점기가 먼저 판정하고 규칙으로 못 보는 항목만 LLM 판정기에 묻는다. 통계 모듈이 문항 단위 신뢰구간으로 채택·조건부 채택·판단 보류·기각을 판정한다.

6.  응답 합성: 한 장 요약 리포트(PDF)를 저장하고, SlotBot은 서버가 확정한 판정·수치를 그대로 보여 주며 이유와 한계를 설명한다.

#### 3.3 멀티 에이전트 협업 구조

| 에이전트 명칭 | 주요 책임 (Responsibility) | 공유 상태<br>(Graph State / DB) | 출력 (Output) |
|---|---|---|---|
| SlotBot Router | 질문 의도 분류 후 결과·진행·안내·상담 노드로 분기 | intents, scope | 다음 노드(current)·답변 섹션 |
| Plan Orchestrator | 목표 구조화, 후보 선택, 실험 계획 제안·승인 처리 | goal, proposal | 승인된 실험 초안(experiment_id) |
| Execution Worker | 격리 컨테이너에서 모델↔︎MCP 도구 반복 실행, 쓰기 가로채기 | sa_jobs, sa_spans | 풀이 기록·토큰·비용 |
| Judge & Stats | 규칙+LLM 판정 채점, 통계 판정, 리포트 생성 | grading, analysis | 판정·한 장 요약 리포트 |

## 4. 기술 스택 및 버전 명세 (Tech Stack & Versions)

| 구분 | 기술 명칭 | 버전(Version) | 용도 및 비고 |
|----|----|----|----|
| Language | Python / TypeScript | 3.12 / 5.9.3 | 백엔드·워커 / 웹 화면 |
| Frontend | Next.js / React / Tailwind CSS | 16.4.6 / 19.3.1 / 4.3.5 | 웹 화면, Playwright 화면 시험 |
| Backend | FastAPI / Uvicorn | 0.165.0 / 0.54.0 | 비동기 API 서버 |
| Framework | LangGraph / checkpoint-postgres | 1.2.20 / 3.2.1 | SlotBot·계획 오케스트레이터와 상태 저장 |
| Database | PostgreSQL (Neon) | 17 | 업무 데이터·작업 큐·호출 기록 |
| DB 접속 | psycopg (ORM 미사용) | 3.3.8 | SQL 직접 작성, sa\_ 테이블 |
| 검색 | rank-bm25 (Vector·Graph DB 미사용) | 0.2.2 | SlotBot 사용 안내 키워드 검색 |
| Protocol | MCP Python SDK | 2.3.0 | 연습용·SlotAgent MCP 서버 연동 표준 |
| LLM SDK | openai / anthropic | 3.46.0 / 2.12.0 | 4개 공급자 공통 어댑터 |
| Statistics·ML | NumPy / SciPy / statsmodels / LightGBM | 2.5.4 / 1.18.1 / 0.15.0 / 4.7.0 | 통계 판정, 오답 위험 예측 |
| sLLM | Qwen3-4B-Instruct-2507 · TRL · vLLM | TRL 1.20.0 | 판정기 LoRA 실험 (운영 미적용) |
| Infrastructure | Docker Compose · AWS EC2 | python:3.12-slim / node:24-slim | 컨테이너 배포·풀이 격리 |
