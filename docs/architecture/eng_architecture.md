# SlotAgent 시스템 구조

화면과 API가 실험을 등록하고, DB 작업 큐의 워커가 실행·채점·분석·리포트로 넘긴다. 역할 사이 데이터 형태는 `contracts/`, 실행 상태와 호출 기록의 원본은 PostgreSQL이다.

## 주요 구성

| 구성 | 책임 | 위치 |
|---|---|---|
| Next.js 화면 | 등록·설계·진행·결과 표시 | `frontend/` |
| FastAPI | 계약 검사와 사용자 요청 처리 | `backend/src/slotagent/api/` |
| DB·작업 큐 | 상태·임대·결과·호출 기록 저장 | `backend/db/`, `sa_jobs` |
| 자체 실행 엔진 | 모델·도구 반복, 쓰기 가로채기, 기록·재생 | `backend/src/slotagent/engine/` |
| 공통 모델 어댑터 | 4개 공급자 호출과 사용량·비용 정규화 | `backend/src/slotagent/common/llm.py` |
| 채점·통계·리포트 | 실행 기록에서 판정과 근거 생성 | `grading/`, `stats/`, `reports/` |
| 연습 MCP 서버 | 고정 데이터에 대한 도구 제공 | `packs/`의 연습 환경 |
| 오케스트레이터 | 후보 조회·계획·승인·감시·설명 | `backend/src/slotagent/orchestrator/` |
| 고객 PC 러너 | 고객 PC 에서 풀이를 받아 실행하고 결과를 제출 | `runner/`, `backend/src/slotagent/intake/runner*.py` |
| 외부 에이전트 실행 | 다른 에이전트를 격리 컨테이너에서 돌리고 도구·모델 호출을 관문으로 기록 | `engine/eng_external.py`, `engine/eng_gateway.py` |
| SlotBot | 사용법과 실험 결과 질문에 답함 | `backend/src/slotagent/chatbot/` |
| 로그인·결제 | Google·네이버·GitHub 로그인, 구독 테스트 결제(토스페이먼츠) | `api/eng_auth.py`, `api/eng_payments.py` |

위의 `grading/`·`stats/`·`reports/`·`engine/`·`api/`는 `backend/src/slotagent/` 아래에 있다. 구성별 구현 상태는 [인계 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/handoff.md)을 따른다.

## 실행 데이터 흐름

1. API가 `contracts.validate()`와 `checks.*`로 요청과 구성의 조건을 검사한다.
2. DB에 고정한 실험 구성으로 `sa_jobs`에 작업을 만들고 워커가 임대한다.
3. 워커가 공통 어댑터로 모델을 호출하고 풀이별 컨테이너와 MCP stdio로 통신한다.
4. `write_proxy`가 쓰기를 가로채고 승인·대상·가짜 결과를 기록한다.
5. DB의 `sa_spans`를 근거로 채점·분석·리포트를 만든다. OpenTelemetry로 내보내는 기능은 아직 없다(패키지만 설치됨).

## 격리와 모델 호출

컨테이너 안에는 도구 서버와 연습 데이터를 두고, 실행 루프·모델 호출·쓰기 프록시는 워커에 둔다. API 키는 컨테이너에 전달하지 않는다. 회사별 SDK를 각 기능에서 직접 호출하지 않고 공통 어댑터를 사용한다.

DB는 PostgreSQL 17과 psycopg 3를 사용하고 접속 설정은 `DATABASE_URL` 하나로 관리한다. 표와 관계는 [DB 관계도](eng_erd.md)에 있다. 작업 큐는 `sa_jobs`다. Redis는 `docker-compose.yml`에 있지만 지금 코드에서 쓰지 않는다. 워커는 기본 4개를 띄운다(`SLOTAGENT_WORKERS`). 테스트 DB는 `pgserver`를 사용한다.

## 계약과 코드 생성

JSON 스키마의 원본은 [contracts](../../contracts)다. 화면 타입은 `frontend/src/types/contracts.ts`로 생성한다. 계약과 겹치는 Pydantic·TypeScript 타입을 수동으로 따로 정의하지 않는다.

DB 테이블은 `sa_` 접두사를 쓰고 PK·FK는 [NAMES.md](../../backend/db/NAMES.md)를 따른다. 이미 배포한 마이그레이션을 수정하지 않고 새 번호 파일로 변경한다.

## 고도화와 외부 연결

LangGraph 오케스트레이터는 API로 실험을 요청하며 실행 루프 안에 들어가지 않는다. 체크포인트는 별도 `orchestrator` 스키마에 저장한다. 에이전트의 도구 검색은 rank-bm25를 사용하며 임베딩 검색은 후속 범위다. SlotBot의 사용법 검색은 따로 임베딩을 함께 쓸 수 있다(`SLOTAGENT_GUIDE_SEARCH_MODE`).

[SlotAgent MCP 서버](eng_mcp_server.md)는 외부 클라이언트에 실험 기능을 제공한다. 풀이 컨테이너 안에서 문항 도구를 제공하는 연습용 MCP 서버와 용도가 다르다. 상세 흐름은 [오케스트레이터 설계](eng_orchestrator_design_1127.md)를 참고한다.
