# SlotAgent

> **바꾸기 전에, 먼저 시험해 봐요.**
>
> 업무용 AI 에이전트의 구성 요소를 변경하기 전에 동일한 평가 조건에서 성공률·비용·시간을 비교하고, 통계적 근거로 교체 여부를 판단하는 대화형 데이터 분석 및 자동 리포팅 플랫폼

**SK네트웍스 Family AI 캠프 35기 · 최종 프로젝트 4팀**

[서비스 바로가기](https://15-164-85-50.sslip.io/) · [GitHub 저장소](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM) · [사용자 매뉴얼](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/user-guide/slotagent_user_manual.md)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-37664A)

## 목차

1. [프로젝트 소개](#1-프로젝트-소개)
2. [프로젝트 개요](#2-프로젝트-개요)
3. [핵심 기능](#3-핵심-기능)
4. [기술 스택 및 ERD](#4-기술-스택-및-erd)
5. [시스템 아키텍처](#5-시스템-아키텍처)
6. [핵심 기술 및 구현 방법](#6-핵심-기술-및-구현-방법)
7. [서비스 화면 및 사용 흐름](#7-서비스-화면-및-사용-흐름)
8. [Repository 구조](#8-repository-구조)
9. [설치 및 실행 방법](#9-설치-및-실행-방법)
10. [테스트 및 검증 결과](#10-테스트-및-검증-결과)
11. [프로젝트 산출물](#11-프로젝트-산출물)
12. [팀원 및 역할](#12-팀원-및-역할)
13. [향후 발전 방향](#13-향후-발전-방향)
14. [프로젝트 회고](#14-프로젝트-회고)

## 1. 프로젝트 소개

![SlotAgent 최초 실행 인트로](docs/images/slotagent_intro.gif)

AI 에이전트는 모델뿐 아니라 프롬프트, 도구의 종류와 노출 방식, 실행 환경에 따라 서로 다른 결과를 낸다. 도구가 늘어날수록 성능이 좋아진다는 보장은 없으며, 일부 샘플의 결과나 단순 성공률만으로 운영 환경에서 구성 요소를 교체하기는 어렵다.

SlotAgent는 기존 에이전트를 기준으로 변경할 후보를 등록하고, 같은 평가팩과 반복 조건으로 실행하여 성능과 비용의 차이를 측정한다. 결과가 충분하지 않으면 판단을 보류하고, 안전성과 불확실성까지 고려한 리포트를 제공한다.

| 기존 문제 | SlotAgent의 해결 방법 |
|---|---|
| 경험에 의존한 도구 선택 | 동일 문항의 대응 비교와 구성 고정 |
| 최종 답변만으로 성능 판단 | 모델·도구 호출 Trace, 실패 유형 및 비용 기록 |
| 단순 성공률로 교체 결정 | 신뢰구간, 우월성·비열등성, 안전 조건을 반영한 판정 |
| 평가 결과 활용이 어려움 | 결과 대시보드, 자동 PDF 리포트, ChatBot 질의응답 |

### 개발 배경을 확인한 사전 실험

2026-11-18, 같은 gpt-4.1-mini와 합성 업무 데이터에서 GitHub 도구 구성만 달리한 사전 실험을 수행했다.

| 구성 | 정답률 | 1회 평균 비용 | 평균 입력 토큰 |
|---|---:|---:|---:|
| 자체 도구 1개 | 72/92 (78.3%) | 0.69원 | 1,021 |
| 전체 도구 26개 | 76/92 (82.6%) | 2.15원 | 3,580 |
| 필요한 도구 8개 | 91/92 (98.9%) | 1.46원 | 2,335 |

필요한 도구만 노출한 구성은 전체 노출 구성보다 관찰 정답률이 높고 평균 비용이 약 32% 낮았다. 문항 46개를 두 번 반복한 관찰 결과이며, 제품 엔진이 아닌 별도 사전 실험에서 얻은 수치이고 운영 데이터에 대한 일반화 근거는 아니다. 이 실험을 바탕으로 체계적으로 비교하는 평가 플랫폼을 개발했다.

## 2. 프로젝트 개요

| 항목 | 내용 |
|---|---|
| 프로젝트명 | SlotAgent |
| 프로젝트 유형 | AI 에이전트 비교 평가·대화형 데이터 분석·자동 리포팅 |
| 공식 개발 기간 | 2026.11.06 ~ 2026.12.31 (8주, WBS 기준) |
| 최종 발표 | 2026.12.30 |
| 팀 구성 | 4명 (실행 엔진 / 평가팩·판정기 / 통계 / 에이전트 연결·ChatBot) |
| 대상 사용자 | 에이전트를 개발·운영하는 개발자, AI 서비스 운영팀, 전담 평가 인력이 부족한 팀 |
| 평가 도메인 | IT 운영(IT Ops) |
| 서비스 | https://15-164-85-50.sslip.io/ (AWS 배포 주소, 운영 일정에 따라 접속 제한 가능) |

## 3. 핵심 기능

| 기능 | 구현 내용 |
|---|---|
| 에이전트 연결 | 구성 명세 업로드(JSON/YAML), Runner(CLI 실행 프로그램형 또는 설정 파일형), API A/B 응답 비교 |
| 자리 교체 비교 (Tool·프롬프트·에이전트 전체) | 기준·후보 등록, 도구 묶음/검색 구성, 지원되는 프롬프트 또는 전체 에이전트 비교 |
| 평가 실험 | 평가팩·문항·반복·예산 및 판정 조건의 사전 등록, 실행 추적 |
| 실행 엔진 | 모델 어댑터, MCP 도구 호출, Docker 격리, 작업 임대·재시도·복구 |
| 평가팩 및 채점 | 문항·정답 명세·골든 궤적, 규칙 우선 채점, 필요시 LLM 판정 |
| 통계 분석 | 군집 부트스트랩 신뢰구간, 우월성·비열등성 판정, 다중 비교 보정(Bonferroni), 필요 표본 계산 |
| 결과 분석 및 상세 리포트 | 후보별 결과, 조건별 판정 근거, 실패 상세, PDF 다운로드 |
| ChatBot | 가이드 Hybrid RAG, 멀티턴, 권한 기반 실험 조회 및 분석, 승인 후 초안 생성 |
| 사용자 및 권한 | 소셜 로그인, 사용자별 데이터 접근 제한, Free/Plus 요금제, 테스트 결제 연동 |

### 3.1 연결 방식

| 연결 | 실행 환경 | 결과 |
|---|---|---|
| 구성 명세 업로드 | 플랫폼이 지원하는 정의와 환경에서 실행 | 정식 채점·통계·리포트 |
| Runner (내 PC에서 실행) | CLI 실행 프로그램형: 이름·실행 명령 등록 후 PC에서 설치 및 1회용 코드 연결. 설정 파일형: 구성 명세 등록 후 PC·CI에서 실행하고 서명된 Trace 제출 | CLI는 연습 문항·도구 호출·답 기록 기반 채점 및 버전·도구 비교 참고 결과(채택 판정 없음); 설정 파일형은 정식 채점·통계·리포트 |
| API 연결 | 두 외부 HTTPS API에 동일 질의를 전달하여 A/B 비교 | 응답·시간·오류 중심의 참고 비교, 정식 채점·순위·교체 판정 없음 |

**구현 기준 (2026-12-29):** dev `24b7140b` 기준으로 Runner 카드 통합, CLI 이름 등록·Python/uv 설치 명령·1회용 연결 코드 및 모델 키 환경 변수 선택을 지원한다. CLI는 서버 기능 활성화 및 Plus 조건에서 이용할 수 있다. API 기본진단 화면·메뉴·백엔드 라우트는 제거되었으며, 기존 경로는 A/B 비교 화면으로 이동한다. A/B 비교는 운영자가 서버에 설정한 두 API를 대상으로 하며, 화면에서 비교 대상 주소·인증 키를 직접 입력하지 않는다. AWS 최신 커밋 배포 여부는 접속 시간 초과로 확인하지 못했다.

파일 명세는 전체 소스 코드의 임의 실행이 아니며, 지원 스키마와 실행 환경을 충족해야 한다. Runner의 서명은 제출 주체와 내용의 무결성을 검증하며 관측 값의 사실성까지 보증하지 않는다. 외부 HTTP MCP 또는 외부 API는 자료·환경을 완전히 고정할 수 없으므로 해당 전제를 결과에 표시한다.

### 3.2 요금제

| 항목 | Free | Plus |
|---|---|---|
| 에이전트 등록 | 최대 3개(보관 제외) | 제한 없음 |
| 비교 시작 | 연결된 로그인 제공자별 1회 | 제한 없음 |
| Runner | 미지원 | 지원 |
| 에이전트 전체 비교(다른 등록 에이전트 및 외부 에이전트) | 미지원 | 지원 |
| 실험·리포트 조회 | 최초 최종 분석 후 7일 | 활성 구독 중 기간 제한 없음 |

구독 결제는 테스트 결제 연동이며 실제 상용 결제를 완료한 것으로 표시하지 않는다. 근거: [요금제 권한 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/src/slotagent/api/eng_limits.py), [사용자 매뉴얼](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/user-guide/slotagent_user_manual.md).

## 4. 기술 스택 및 ERD

| 영역 | 기술 | 적용 |
|---|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, TanStack Query | 반응형 웹·상태·API 연동 |
| Backend | Python 3.12, FastAPI, Uvicorn, psycopg 3, uv, JSON Schema | API·계약 검증·업무 로직 |
| AI / LLM · Orchestration | LangGraph, PostgreSQL Checkpointer, OpenAI/Anthropic/Google/DeepSeek 어댑터; 본실험 에이전트 풀이·판정 모델: gpt-6.2-sol, 판정 지침: RC-1.15 | ChatBot·실험 추천/승인 흐름, 모델 호출 및 규칙·LLM 판정 |
| RAG | rank-bm25, 공개 문서 임베딩(text-embedding-3-small), Hybrid 검색 | ChatBot 사용법 검색·관련성 보호·fallback |
| Database | PostgreSQL 17, JSONB, Neon(공용 DB), pgvector 이미지, Redis(선택 캐시) | 상태·실험·Trace·대화·작업 큐 |
| 통계 | NumPy, SciPy, statsmodels, pandas | 대응 비교 및 통계 분석 |
| 실행·Infra | MCP stdio/제한된 HTTP, Docker Compose, AWS EC2, Caddy HTTPS | 실행 격리·API와 워커 배포 |
| 리포트 | ReportLab | PDF 생성 |
| 테스트·협업 | pytest, pgserver, Ruff, Playwright, Git/GitHub | 단위·통합·브라우저 시험, 협업 |

PostgreSQL 작업 큐(sa_jobs)가 실행 작업의 기준이며 Redis 기반 큐를 사용한다고 표기하지 않는다. 별도의 운영 벡터 DB/GraphDB 구축은 하지 않았으며 ChatBot의 공개 문서 벡터는 전용 검색 구현과 문서 벡터 아티팩트를 활용한다.

### ERD

dev의 0001부터 0029까지 마이그레이션을 기준으로 확인한 ERD다. 0029는 CLI 연결 유형과 원격 관문 기록 출처를 허용하고 CLI 구성의 모델·온도·지시문 NULL 제약을 조정한다. 신규 테이블·컬럼·외래키는 없으므로 0028 관계도 이미지를 그대로 사용한다. 기존 카탈로그 ERD(0001부터 0027까지의 47개 테이블과 76개 FK)에 0028 대화 메타데이터 테이블과 사용자 외래키를 반영하여 전체 **48개 테이블, 77개 외래키**를 확인했다. 운영 DB에는 마이그레이션을 새로 실행하지 않았다. 상세 관계: [0028까지 반영한 ERD](docs/architecture/eng_erd_0028.md).

<details open><summary>계정·결제·ChatBot 대화 메타데이터 (0028 추가 테이블 강조)</summary>

![계정·결제 ERD](docs/deliverables/erd_0028_account.png)

</details>

<details><summary>에이전트 등록·후보 ERD</summary>

![등록·후보 ERD](docs/deliverables/erd_0028_registration.png)

</details>

<details><summary>평가팩·문항 ERD</summary>

![평가팩 ERD](docs/deliverables/erd_0028_pack.png)

</details>

<details><summary>실험·실행·Runner ERD</summary>

![실험·실행 ERD](docs/deliverables/erd_0028_execution.png)

</details>

<details><summary>채점·통계·리포트 ERD</summary>

![채점·통계·리포트 ERD](docs/deliverables/erd_0028_grading.png)

</details>

0028은 사용자별 대화 제목 및 삭제 표시를 관리하는 `sa_chat_conversation_metadata` 테이블을 추가한다. `user_id`는 `sa_users`를 참조하며 `(user_id, conversation_id)`는 유일해야 한다. 기존 메시지·감사 기록·체크포인트는 변경하지 않는다.

## 5. 시스템 아키텍처

~~~mermaid
flowchart TB
    U[사용자] --> UI[Next.js 웹]
    UI --> API[FastAPI · 계약 및 권한 검증]
    API --> DB[(PostgreSQL · 실험 / Trace / 작업 큐)]
    API --> BOT[ChatBot / LangGraph]
    BOT --> RAG[매뉴얼 Hybrid 검색]
    BOT --> READ[권한 기반 결과 분석 및 승인된 초안 API]
    READ --> DB
    DB <--> W[실행 워커]
    W --> LLM[모델 어댑터]
    W --> MCP[Docker 격리 · 연습 MCP · 승인/가짜 쓰기]
    W --> EXT[외부 에이전트 CLI 게이트웨이]
    RN[사용자 PC Runner] <-->|작업 임대·서명 제출| API
    CLI[사용자 PC CLI 에이전트] <-->|연결 코드·연습 문항·관문 기록| GATE[원격 CLI 관문]
    GATE --> API
    API --> DIAG[독립 외부 API A/B 비교]
    DIAG --> EAPI[외부 에이전트 HTTPS API]
    DB --> G[규칙 우선 채점 · LLM 판정기]
    G --> S[통계 분석 · 판정]
    S --> REPORT[리포트 및 PDF]
    REPORT --> DB
    REPORT --> UI
~~~

- 사용자 요청과 실험·결과의 원본은 API 및 PostgreSQL을 통해 일관되게 관리한다.
- 실행 워커는 고정된 실험 스냅샷을 기반으로 작업을 임대하고 지원되는 모델과 도구를 호출한다.
- 평가팩의 연습용 MCP와 SlotAgent 자체 기능을 노출하는 MCP 서버는 서로 다른 역할이다.
- LangGraph는 추천·승인·대화 흐름을 담당하며 개별 문항의 모델·도구 반복은 자체 엔진이 수행한다.

상세: [시스템 구조](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/architecture/eng_architecture.md) · [AI 시스템 아키텍처](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_AI_%EC%8B%9C%EC%8A%A4%ED%85%9C_%EC%95%84%ED%82%A4%ED%85%8D%EC%B2%98.md) · [데이터 계약](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/contracts/README.md)

## 6. 핵심 기술 및 구현 방법

### 6.1 에이전트 구성 명세 및 연결

- 구성 명세 업로드: JSON/YAML의 모델·프롬프트·도구·스키마·capabilities를 해석하고 입력 계약에 따라 검증한다. 로컬 업로드 및 공개 GitHub 단일 파일 가져오기를 지원한다. 노드·분기·반복·동시 실행·노드별 모델의 지원 명세를 등록할 수 있다. 임의 코드 노드나 자동 LangGraph 소스 변환을 지원한다고 주장하지 않는다.
- 기존 설정 파일 기반 Runner: 구성 명세 등록 후 1회용 연결 코드(login), 사전 점검(doctor), 작업 실행(run) 순서로 진행한다. 작업 임대·만료·제출 권한을 검사하고 Ed25519 서명 및 중복 접수 방지, outbox 재제출을 지원한다. 로컬 stdio 및 제한적 읽기 전용 원격 HTTP MCP를 지원한다.
- Runner CLI 실행 프로그램형: 등록 화면에서 이름을 입력하고 실행 프로그램형을 선택한다. Python 또는 uv에 맞는 설치 명령으로 Runner를 설치한 뒤, 실제 서비스 도구를 끄고 로컬 터미널에서 발급된 1회용 연결 코드 및 `slotagent-runner agent` 명령으로 사용자 에이전트를 실행한다. 등록 자체에는 JSON/YAML 명세 업로드가 필요하지 않다(자체 도구 평가 등 별도 기능에는 도구 설정이 필요할 수 있다). 모델 회사 또는 키 불필요 옵션을 선택하며 키 값은 로컬에 유지하고 필요한 환경 변수 이름만 명령에 지정한다. 원격 관문은 연습 문항·도구 호출·답을 기록하고 버전·도구 비교의 차이를 보여 주되 채택 판정은 하지 않는다. 실제 CLI 설치·운영 연결 및 0029 운영 DB 적용 여부는 별도 확인이 필요하다.
- API 연결: 서버에 지정된 후보 API A·B에 동일 질의를 전달하고 응답·지연·오류를 비교한다. 기본진단은 제거되었다. 주소 기록 기능은 브라우저에 주소를 보관할 뿐 실제 요청을 전송하지 않으며, A/B 비교 대상 주소와 인증 키는 운영자가 서버에 설정한다. 조회 질문 또는 테스트용 API에 대한 확인 후 실행하고, 결과는 응답 참고용으로 정식 채점·교체 판정과 구분한다.
- 전체 에이전트 비교와 외부 CLI 진단: 지원되는 외부 에이전트를 게이트웨이와 격리 환경으로 실행한다. 독립 로컬 CLI check 결과는 정식 평가와 구분한다.

근거: [등록 예시](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/tree/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/frontend/public/examples/) · [Runner](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/runner/README.md) · [CLI 연결 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/scripts/eng_cli_runner.py) · [CLI 관문](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/src/slotagent/engine/eng_cli_gateway.py) · [외부 에이전트 설계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/architecture/eng_external_agent_design_1210.md)

### 6.2 재현 가능한 실험 엔진

- 비교 대상 슬롯 외의 조건을 가능한 한 고정하고 동일 문항과 반복 수로 비교한다.
- 작업 큐의 임대, 상태 전이, 재시도, 재개 및 중복 방지 구조를 구현했다.
- 풀이별 Docker 격리, 연습용 MCP, 쓰기 프록시, 사용자 확인 시뮬레이션으로 실제 외부 시스템의 쓰기를 방지한다.
- 모델·도구 호출, 시간, 토큰, 비용, 결과를 Trace로 기록하여 오류 유형 및 병목 분석에 활용한다.
- 도구 검색은 BM25를 활용하며 ChatBot의 Hybrid RAG와 별개다.

### 6.3 평가팩 · 규칙 우선 채점

본실험에 사용한 IT Ops 팩은 총 350문항·70유형으로 구성되며 dev 150문항과 held 200문항을 나눠 사용했다(본실험 잠금 버전 v0.5-350-1223-held20-draft). 정답 명세·기준 쿼리·골든 궤적·승인 분기·금지 행동 등을 설정한다.

1. 규칙으로 검증 가능한 조건을 우선 평가한다.
2. 규칙만으로 판단하지 못하는 계획, 근거 및 결과 분류는 LLM 판정기를 이용한다.
3. 실행 오류·채점 불가·범위 밖·금지 행동 등 구분된 증거를 남긴다.
4. 결과와 통계 계산은 저장된 실행·채점 기록을 사용한다.

[평가팩](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/packs/README.md) · [평가 구조](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/evaluation/eng_evaluation.md)

### 6.4 통계 분석과 4단계 판정

사전 등록한 검정 방식, 비열등성 마진(기본 5%p), 2차 지표, 예산을 바탕으로 대응 비교를 수행한다. 반복을 독립 표본으로 부풀리지 않고 유형 → 문항 2단계 군집 부트스트랩으로 신뢰구간을 계산한다. 복수 후보 비교에는 Bonferroni 보정(비교별 신뢰수준 1 − α / 비교 수)을 적용하며, 우월성·비열등성 판정과 필요 표본 계산을 지원한다.

| 판정 | 의미 (현재 코드 기준) |
|---|---|
| 채택(adopt) | 사전 등록 방식에서 우월성을 입증하고 안전·완전성 조건을 충족 |
| 조건부 채택(conditional) | 비열등성 입증 + 사전 등록된 2차 지표 개선 + 회귀율 및 기타 조건 충족 |
| 판단 보류(hold) | 근거 부족, 불완전한 실험, 조건 미충족 등으로 채택·기각 확정 불가 |
| 기각(reject) | 금지 행동이 기각 기준 이상이거나 성공률 차이 신뢰구간 상한이 허용 마진보다 낮음 |

12/28 현재 금지 행동 기각 기준의 기본값은 3건이다. 1~2건은 채택·조건부 채택을 막지만 별도 기각 조건이 있으면 기각된다. 실제 적용값은 사전 등록 → 잠금 시 설정 → 코드 기본값 순서로 결정하며 과거 분석은 당시 기준으로 해석한다. 성공률 통계 결론과 최종 채택 판정은 별도로 기록한다.

순차검정은 통계 연구·설계 범위이며, 최신 신규 실험 등록 경로는 고정 표본 방식만 허용한다(비-none 방식 거절). 구현된 시험 경로와 웹 서비스 지원 범위를 구별한다.

[통계 판정 문서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/statistics/eng_statistics.md) · [판정 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/src/slotagent/stats/analyze.py) · [순차검정 입력 보호 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/experiments/role4_sequential_guard_20261228.md)

### 6.5 상세 리포트 및 진단

통계 분석 결과로 후보별 성공률·비용·시간, 기준 대비 차이, 신뢰구간, 금지 행동, 판정 사유와 평가 전제를 구성해 화면과 PDF로 제공한다. 저장된 결과를 조회·해석하며 임의 점수 변경 없이 기록 기반 설명을 제공한다. 외부 API 진단에는 정식 판정·순위를 부여하지 않는다.

### 6.6 ChatBot: Hybrid RAG · 멀티턴 · 대화형 분석

~~~mermaid
flowchart LR
    Q[사용자 질문] --> R[대화 문맥 복구 및 의도 분류]
    R --> G[가이드: BM25 + 임베딩]
    R --> A[결과: 권한 및 대상 실험 조회]
    R --> P[실험 준비: 후보·계획]
    R --> F[범위 밖 / 추가 질문]
    G --> V[관련성 검증 / fallback]
    A --> V
    P --> C[명시적 승인]
    C --> D[초안 저장]
    V --> O[근거 기반 답변]
    D --> O
    O --> H[(대화 이력 / Checkpoint)]
    H --> R
~~~

- 가이드 검색: 공개 사용자 매뉴얼, BM25와 임베딩 점수의 순위 결합, 관련성·비밀정보 보호 검사, 검색 실패 시 안전한 fallback. Compose API 기본값은 C2 및 routing V2이며 별도 프로세스 기본값 A(BM25)와 구분한다.
- 멀티턴: LangGraph·PostgreSQL 체크포인트와 대화 ID를 통해 실험·후보·직전 주제를 유지한다.
- 결과 분석: 사용자 소유권·조회 가능 여부를 먼저 확인하고, 공식 통계 결과와 연습 기록의 문제 분석을 구분하여 설명한다.
- 실험 준비: 실행 전 승인과 초안 인계, 실제 실험 시작은 사용자 실행 단계로 분리한다.
- 대화 관리: 이력 복원, 제목 변경, 삭제, 시각 표시. 0028에서 사용자 표시용 대화 메타데이터를 관리하며 원본 메시지·감사·체크포인트를 직접 변경하는 기능은 아니다.
- 로그와 비밀정보: 검색·생성 단계의 보호 장치를 적용하나 포괄적 개인정보 자동 마스킹을 보장하지 않는다.

[ChatBot 설계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/slotbot_design.md) · [Hybrid RAG 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/slotbot_hybrid_prototype_1226.md) · [분석 기능](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/slotbot_insight_integration_1227.md)

## 7. 서비스 화면 및 사용 흐름

기존 홈·비교·리포트·ChatBot 화면은 2026-12-28 dev (`181b2504`)와 동일한 프론트에서 직접 캡처했다. 예시 비교는 기존 사전 실험 기록을 재생하며, ChatBot 화면은 합성 회원으로 촬영했다. 실제 운영 실험과 구분한다.

### 7.1 에이전트 연결

구성 명세 업로드, Runner, API 연결의 세 가지 방식 중 환경에 맞는 방식을 선택한다. 데스크톱에서는 왼쪽부터 구성 명세, Runner(CLI 실행 프로그램형·설정 파일형), API 카드 순서로 배치된다.

**최신 dev 화면 (24b7140b, 로컬 합성 Plus 회원으로 재현)**

![연결 방식 선택](docs/images/readme_connection_dev_24b7140b.png)

**Runner CLI — 이름 등록 및 터미널 설치·연결**

![CLI 이름 등록](docs/images/readme_cli_name_dev_24b7140b.png)

[CLI 설치·연결 명령 화면 (예시 코드)](docs/images/readme_cli_terminal_dev_24b7140b.png)

**API A/B 비교 — 서버 지정 두 API 응답 비교**

![외부 API A/B 비교](docs/images/readme_api_compare_dev_24b7140b.png)

기본진단 버튼은 제거되었으며, 비교 화면에서는 동일 질문의 답변·응답 시간·오류를 나란히 확인한다. 위 화면들은 동일 커밋의 로컬 UI 재현이며, 실제 CLI 설치·연결 또는 운영 API 호출을 의미하지 않는다.

[홈 화면](docs/images/readme_home.png) · [구성 명세 등록 화면](docs/images/readme_file_spec.png)

### 7.2 비교 후보 및 평가 조건 설정

기준 에이전트와 후보를 등록하고 평가팩, 문항, 반복 횟수, 예산과 판정 조건을 설정한다.

![비교 후보 선택](docs/images/readme_candidates.png)

[기준·예산 설정 화면](docs/images/readme_plan.png) · [실험 진행 예시](docs/images/readme_running.png)

### 7.3 결과 분석 및 상세 리포트

결과 화면에서 성공률·비용·시간·판정 근거를 확인한 뒤 PDF 리포트를 다운로드한다.

![비교 결과와 판정](docs/images/readme_result.png)

[전체 상세 결과 화면 (확대 보기)](docs/images/readme_result_full.png)

### 7.4 ChatBot

서비스 사용 방법, 실험 결과 근거, 후보 비교, 개선 방향을 질의하고 후속 실험 초안을 승인할 수 있다.

![ChatBot 초기 화면 (합성 회원)](docs/images/readme_chatbot.png)

## 8. Repository 구조

~~~text
SlotAgent/
├── frontend/                   Next.js 웹, 공개 예제, Playwright
├── backend/
│   ├── src/slotagent/
│   │   ├── api/                FastAPI, 인증·권한, 결과/연결 API
│   │   ├── common/             DB, 큐, 공통 모델 어댑터·계약
│   │   ├── engine/             실행 루프, MCP, Docker, 게이트웨이
│   │   ├── workers/            작업 실행 및 상태 전이
│   │   ├── grading/            규칙·LLM 채점
│   │   ├── packs/              평가팩 적재 및 문항 선택
│   │   ├── stats/              표본 수·통계 분석·판정
│   │   ├── intake/             에이전트/후보 등록 및 실험 초안
│   │   ├── chatbot/            ChatBot 검색·라우팅·결과·이력
│   │   ├── orchestrator/       추천·승인·재개 그래프
│   │   ├── reports/            결과 문서 및 PDF
│   │   ├── mcp_server/         SlotAgent 기능 MCP 연동
│   │   └── runner*.py          Runner 연결·실행·서명·진단
│   ├── db/                     마이그레이션·시드·테스트 DB
│   ├── ml_failure_risk/        오답 위험 예측 연구
│   └── tests/                  pytest 테스트
├── contracts/                  JSON Schema 및 예시 계약
├── packs/                      IT Ops 평가팩·평가 데이터
├── agents/                     에이전트 관련 자료
├── runner/                     Runner 실행 문서
├── scripts/                    실험 및 검증 스크립트
├── fixtures/                   테스트용 자료
├── serving/                    모델 서빙 관련 자료
├── docs/                       설계·평가·검증·산출물
└── docker-compose.yml           로컬 DB·API·웹·워커 구성
~~~

## 9. 설치 및 실행 방법

### 개발 환경

- Python 3.12 및 uv
- Node.js 20.9 이상, npm
- Docker 및 Docker Compose
- PostgreSQL 17(로컬 또는 접근 권한 있는 시험 DB)
- 실제 모델 호출에는 해당 모델 제공자의 API 키 필요

~~~bash
git clone -b dev https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM.git
cd SKN35-FINAL-4TEAM
~~~

### UI 데모 (API 키 없이 예시 화면)

~~~bash
cd frontend
npm ci
npm run dev
~~~

http://127.0.0.1:3000 에서 확인한다.

### 로컬 API 및 DB

저장소 루트에서 .env.example을 복사한 뒤 로컬 DB 연결 정보와 필요한 설정을 채운다. 실제 키·토큰·개인키는 Git에 커밋하지 않는다.

~~~powershell
Copy-Item .env.example .env
docker compose up -d postgres redis
~~~

새 볼륨에는 마이그레이션이 최초 1회 적용된다. 실제 실험에는 평가팩·시드·연습 환경이 필요하므로 [DB 초기화 안내](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/db/README.md) 및 [평가팩 안내](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/packs/README.md)를 따라 준비한다. 기존 볼륨에는 필요한 신규 마이그레이션만 적용하며 DB 초기화 또는 삭제를 하지 않는다.

별도 터미널에서:

~~~powershell
cd backend
uv sync
$env:PYTHONPATH = "src"
uv run uvicorn --factory slotagent.api.eng_app:create_app --host 127.0.0.1 --port 8000
~~~

워커용 MCP 설정은 실제 지원 도구와 실행 환경을 구성한 후 별도 터미널에서 실행한다.

~~~powershell
cd backend
$env:PYTHONPATH = "src"
uv run python -m slotagent.workers.eng_serve --stdio servers.json
~~~

웹은 기본적으로 127.0.0.1:8000의 API로 전달한다. 로그인 없는 개발 모드는 로컬에서만 사용한다. 서버에서 Compose로 실행할 때는 컨테이너에서 접근할 수 있는 DB 주소를 사용한다.

~~~bash
docker compose up -d --build web
docker compose --profile worker up -d
~~~

로그인 방식, 외부 OAuth 및 테스트 결제는 .env.example과 [사용자 매뉴얼](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/user-guide/slotagent_user_manual.md)을 참고한다.

### 테스트 실행

~~~bash
cd backend
uv sync
uv run pytest
~~~

~~~bash
cd frontend
npm ci
npm run typecheck
npm run test:e2e
~~~

일부 백엔드 격리 시험에는 Docker, 브라우저 시험에는 Playwright 브라우저가 필요하다. 실서비스·유료 모델을 호출하는 별도 시험은 명시적 설정과 승인 후에 실행한다.

## 10. 테스트 및 검증 결과

> **검증 기준:** 기존 테스트 산출물의 수행일·커밋·환경을 함께 기재한다. 아래 수치는 서로 중복될 수 있어 단순 합산하지 않는다. 기능 검증, 연구 성능, 실제 실험 결과를 구분한다. 2026-12-28 dev 확인 시점에 전체 테스트를 새로 실행한 결과는 아니다.

### 10.1 기능별 테스트 기록

| 검증 구분 | 결과 | 근거 / 해석 |
|---|---|---|
| 평가팩·실행·채점 | 본실험 2,400시행 완료, 환경 오류·채점 불가 제외 0건 | 12/22~23 실제 본실험, held 200문항 × 후보3 × 2회 × 2부 |
| 상태 복구 및 MCP | 재시도한 풀이 28건 처리 완료; 14,533회 MCP 호출, 5초 초과 0회 | 연습 서버 기록, 고객 서버 속도 아님 |
| 통계·순차검정 가드 | 262 passed / 7 deselected; 별도 통계·표본수 48 passed / 10 deselected | 12/28 순차검정 신규 등록 거절 및 기존 회귀, 임시 DB 없이 수행 |
| 플랫폼 신뢰성 검증 | 검증 실험(E1~E6): E1 채점 오류 감사(거짓 성공·거짓 실패), E2 근소 차이 판별, E3 동일 구성 A/A 비교, E4 결함 탐지, E5 재현성, E6 채점기 편향 | 검증 체계 및 개별 수행 기록 기반. E1 AI 보조 사람 라벨 100건에서 일치 86건·거짓 성공 5건·거짓 실패 9건(편향 표본). E4 독립 결함 시험 탐지 67/67·위치 일치 25/67(37.3%, 기준 80% 미달). E2·E3·E5·E6를 포함한 전체 기준 충족 여부는 별도 확인 필요. [인계 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/handoff.md) · [검증 범위](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/statistics/role4_report.md) |
| Runner CLI (dev) | 379 passed, 1 deselected; 등록·설치 명령·연결 화면 재현 | 12/29 CLI/가이드 회귀 기록(오프라인·mock 포함), dev 24b7140b 로컬 합성 회원 화면 확인. [회귀 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/runner_cli_regression_20261229.md); 실제 설치·운영 연결은 미검증 |
| API A/B 비교 (dev) | 기본진단 링크 제거·기존 페이지 리디렉션·비교 화면 로컬 검증 통과 | dev 24b7140b의 등록·비교 화면 및 리디렉션 확인. 별도 이전 검증 브랜치 우선 회귀 94 passed(12/29); 최신 전체 회귀 및 운영 외부 API 호출은 미검증 |
| 에이전트 연결·리포트·권한·계약 | 284 passed, 1 skipped, 1 deselected | 12/24 c6b565b9 기준, 임시 PostgreSQL·mock LLM/GitHub; 화면 9개 개별 성공(전체 프로세스 종료코드 미확인) |
| 오케스트레이터 | 177/177 통과 | 12/17 23c752e 기준, 가짜 Backend/Brain 포함, 임시 PostgreSQL |
| 가이드 검색 | 49/49 Top-3, 47/49 Top-1, 범위 밖 질문 12/12 거절 | 12/24 보고서, 기준 조정에 사용된 고정 질문 |
| Hybrid RAG C2 | 163/182 (89.56%), 범위 밖 28/28, 멀티턴 26/26, guard 12/12 | 12/26 공개/합성 질문·캐시 벡터, 기준 조정 포함, 최종 답변 전체 정확도 아님 |
| ChatBot Hybrid DB 회귀 | 272 passed, 4 skipped, 1 deselected | 사용자 PC의 임시 PostgreSQL 실행 기록, AWS/운영 DB 아님 |
| ChatBot 분석·컨텍스트 | 42/42 기존 구조화 응답 회귀 일치; 188 passed, 6 deselected | 12/28 오프라인, 42건은 변경 전후 동일성 검증이며 정답률 아님 |
| Backend 전반 및 UI | 5,432 passed·21 skipped(12/22, 4개 시험 제외); 146 passed·4 skipped(12/24 UI) | 기존 README와 서비스 시험 보고서, 해당 시점 기록 |
| 배포 및 접근 | 12/21~24 배포 13회 모두 화면/API 200 | 서비스 테스트 보고서, 최신 dev 빌드의 현재 배포 완료는 별도 확인 필요 |

12/24 보고서의 핵심 백엔드 재시험은 549/550 통과(1 실패), 개인정보 자동 마스킹은 미구현, 생성 답변 전체 충실도는 미측정으로 기록되었다. 이후 코드 변경이 있어도 해당 항목의 재검증 근거 없이 통과로 변경하지 않는다.

근거: [서비스 테스트 보고서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%84%9C%EB%B9%84%EC%8A%A4_%ED%85%8C%EC%8A%A4%ED%8A%B8_%EA%B3%84%ED%9A%8D_%EB%B0%8F_%EA%B2%B0%EA%B3%BC_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) · [멀티 에이전트 시험 보고서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EB%A9%80%ED%8B%B0_%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8_%ED%85%8C%EC%8A%A4%ED%8A%B8_%EA%B3%84%ED%9A%8D_%EB%B0%8F_%EA%B2%B0%EA%B3%BC_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) · [연결/리포트 회귀](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/experiments/role4_final_regression_20261224.md) · [순차 입력 보호](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/experiments/role4_sequential_guard_20261228.md) · [ChatBot 회귀](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/slotbot_demo_polish_1228.md) · [Hybrid RAG](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/slotbot_hybrid_prototype_1226.md).

### 10.2 실제 본실험 결과 (2026.12.22~23)

- 모델 gpt-6.2-sol, 평가팩 held 200문항(40유형), 각 부 후보 3개 × 문항 200개 × 2회 = 부별 1,200시행.
- 유형 → 문항 2단계 대응 부트스트랩 10,000회, 각 부 확증 비교 2건으로 97.5% 신뢰구간을 사용했다.
- 1부(도구 노출 방식)와 2부(에이전트 전체)는 비교 대상과 시간 측정 방식이 달라 합치지 않는다.

| 비교 | 기준 성공률 | 후보 성공률 | 차이 (97.5% CI, %p) | 성공률 결론 | 최종 판정 |
|---|---:|---:|---|---|---|
| 도구를 숨기고 검색 | 93.5% | 78.25% | -15.2 [-26.8, -4.8] | 기준보다 낮음 | 판단 보류 |
| 검색 + 핵심 도구 항상 노출 | 93.5% | 93.0% | -0.5 [-6.5, +4.8] | 판단 보류 | 판단 보류 |
| HolmesGPT | 95.0% | 87.0% | -8.0 [-19.0, +1.0] | 판단 보류 | 기각 |
| Docker Agent | 95.0% | 94.0% | -1.0 [-5.2, +3.0] | 판단 보류 | 판단 보류 |

| 후보 | 성공 1건당 풀이 비용 | 시간 중앙값 |
|---|---:|---:|
| 1부 기준 A | 55.3원 | 5.5초 |
| 1부 검색 S | 82.9원 | 8.1초 |
| 1부 핵심 도구 F | 58.6원 | 7.7초 |
| 2부 기준 A | 54.6원 | 17.6초 |
| 2부 HolmesGPT H | 172.2원 | 20.2초 |
| 2부 Docker Agent D | 86.3원 | 9.1초 |

채택을 권고한 후보는 없었다. 판단 보류는 차이가 없다는 의미가 아니며, 당시 HolmesGPT는 승인 요청과 실제 쓰기의 선택 인자 표기 차이로 차단된 기록 18건 때문에 기각되었다. 실제 외부 쓰기가 발생했다는 의미는 아니다. 비용은 풀이비만 포함하고 판정 비용은 별도다. 공식 결과는 당시 사전 등록 기준을 유지한다.

[본실험 상세](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/experiments/main_results_20261223.md)

## 11. 프로젝트 산출물

기획부터 배포·발표에 이르는 산출물은 아래 저장소 문서 및 제출 원본 링크를 제공한다. 원본의 열람 권한은 공유 설정에 따른다.

[전체 산출물 및 원본 URL 목록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/README.md)

| 번호 | 단계 | 시기 | 산출물 | 원본 | 저장소 |
| 1 | 기획 | 2주 | WBS | [원본](https://docs.google.com/spreadsheets/d/1T3KgAi0324EIfP72GPkiZyH1G2Yu73eu/edit) | [WBS](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_WBS.md) |
| 2 | 기획 | 2주 | 프로젝트 기획서 | [원본](https://docs.google.com/document/d/1j3jNlTHOKCagOFuf__D26GGX-nh5CRex/edit) | [기획서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%ED%94%84%EB%A1%9C%EC%A0%9D%ED%8A%B8_%EA%B8%B0%ED%9A%8D%EC%84%9C.md) |
| 3 | 기획 | 2주 | 요구사항 정의서 | [원본](https://docs.google.com/spreadsheets/d/1vvLr7mRdKJ6ji-Skb0Y-x-OpnQSy8Afa/edit) | [요구사항 정의서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%9A%94%EA%B5%AC%EC%82%AC%ED%95%AD_%EC%A0%95%EC%9D%98%EC%84%9C.md) |
| 4 | 데이터 수집 및 저장 | 2주 | 수집 데이터 보고서 | [원본](https://docs.google.com/document/d/1R9pD4gvrPPS3OJ71ctD8EoMDCIE3r3lk/edit) | [보고서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%88%98%EC%A7%91_%EB%8D%B0%EC%9D%B4%ED%84%B0_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) |
| 5 | 데이터 수집 및 저장 | 2주 | 데이터베이스/저장소 설계 문서 | [원본](https://docs.google.com/document/d/1QLpOhG4DKdZoUeh2Ly2JR44K4HmjvqXq/edit) | [설계 문서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EB%8D%B0%EC%9D%B4%ED%84%B0%EB%B2%A0%EC%9D%B4%EC%8A%A4_%EC%A0%80%EC%9E%A5%EC%86%8C_%EC%84%A4%EA%B3%84_%EB%AC%B8%EC%84%9C.md) · [ERD (0028)](docs/architecture/eng_erd_0028.md) · [DB 이름 규칙](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/db/README.md) |
| 6 | 데이터 전처리 | 3주 | 데이터 전처리 결과서 | [원본](https://docs.google.com/document/d/16ziuKQwnlUf0WBVgwXTE47QToFnWpdtw/edit) | [전처리결과서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/ml_failure_risk/reports/%EC%A0%84%EC%B2%98%EB%A6%AC%EA%B2%B0%EA%B3%BC%EC%84%9C.md) |
| 7 | 데이터 전처리 | 3주 | 머신러닝/딥러닝 학습결과서 | [원본](https://docs.google.com/document/d/16BHEr1kcrHiKwO4L_Lvmz3yzjoPtF6QK/edit) | [학습결과서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/ml_failure_risk/reports/%ED%95%99%EC%8A%B5%EA%B2%B0%EA%B3%BC%EC%84%9C.md) |
| 8 | 데이터 전처리 | 3주 | 학습한 ML/DL 모델 | [원본](https://docs.google.com/document/d/1uXKSKjoGGSzJ3_7CqOnNtGpuI6fxvo-K/edit) | [학습한 모델](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%ED%95%99%EC%8A%B5%ED%95%9C_ML_%EB%AA%A8%EB%8D%B8.md) · [학습 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/ml_failure_risk/README.md) |
| 9 | 모델링 및 평가 | 5주 | 벡터DB/GraphDB 구축 결과서 | [원본](https://docs.google.com/document/d/1QmoRQNxGajjcOxABD9uUcuIci4dOsHoL/edit) | [결과서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EB%B2%A1%ED%84%B0DB_GraphDB_%EA%B5%AC%EC%B6%95_%EA%B2%B0%EA%B3%BC%EC%84%9C.md) |
| 10 | 모델링 및 평가 | 5주 | AI 시스템 아키텍처 (멀티 에이전트 아키텍처) | - | [AI 시스템 아키텍처](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_AI_%EC%8B%9C%EC%8A%A4%ED%85%9C_%EC%95%84%ED%82%A4%ED%85%8D%EC%B2%98.md) |
| 11 | 모델링 및 평가 | 5주 | 멀티 에이전트 테스트 계획 및 결과 보고서 (소스코드, sLLM 파인튜닝 평가 결과 포함) | [원본](https://docs.google.com/document/d/1Of6RtyE3n8EQFq13yFnyHCW1cqYVxDqT/edit) | [보고서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EB%A9%80%ED%8B%B0_%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8_%ED%85%8C%EC%8A%A4%ED%8A%B8_%EA%B3%84%ED%9A%8D_%EB%B0%8F_%EA%B2%B0%EA%B3%BC_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) |
| 12 | 모델링 및 평가 | 5주 | 자체 sLLM 인공지능 | [원본](https://docs.google.com/document/d/1vfLVLBykErvA2-AZpkxGPsDr7Up3TGPL/edit) | [모델링 및 평가](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%9E%90%EC%B2%B4_sLLM_%EB%AA%A8%EB%8D%B8%EB%A7%81_%EB%B0%8F_%ED%8F%89%EA%B0%80.md) (v5 까지) |
| 13 | 모델 배포 | 5주 | 요구사항 정의서 (업데이트 ver) | [원본](https://docs.google.com/spreadsheets/d/1q6qV0fcfBXg4JHh5zxlX4ltA5pSAq8Qx/edit?gid=1153128012#gid=1153128012) | [요구사항 정의서 업데이트](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%9A%94%EA%B5%AC%EC%82%AC%ED%95%AD_%EC%A0%95%EC%9D%98%EC%84%9C_%EC%97%85%EB%8D%B0%EC%9D%B4%ED%8A%B8.md) |
| 14 | 모델 배포 | 5주 | 화면설계서 | [원본](https://docs.google.com/spreadsheets/d/1pmGDlphpQI4FBuBsOtEDX053XtdxS2OIw2q6CsPJEUE/edit?gid=1556088432#gid=1556088432) | [화면설계서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%ED%99%94%EB%A9%B4%EC%84%A4%EA%B3%84%EC%84%9C.md) · [화면 이미지](docs/images/) |
| 15 | 모델 배포 | 7주 | 개발된 LLM 연동 웹 애플리케이션 | [원본](https://docs.google.com/document/d/1-k_zUo1T3W3aDnMUpcMw9tZazexkt8swDLqdfmWbmgk/edit?tab=t.0) | [웹 애플리케이션 문서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_LLM_%EC%97%B0%EB%8F%99_%EC%9B%B9_%EC%95%A0%ED%94%8C%EB%A6%AC%EC%BC%80%EC%9D%B4%EC%85%98.md) · [화면 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/tree/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/frontend/) · [API 코드](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/tree/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/backend/src/slotagent/api/) · [사용자 매뉴얼](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/user-guide/slotagent_user_manual.md) |
| 16 | 모델 배포 | 7주 | 시스템 구성도 | [원본](https://docs.google.com/document/d/1nu8myPqKVv5dNCODEQ5Wwdh8dQhP_XIk/edit) | [시스템 구성도](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%8B%9C%EC%8A%A4%ED%85%9C_%EA%B5%AC%EC%84%B1%EB%8F%84.md) · [시스템 구조](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/architecture/eng_architecture.md) · [기술 스택](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/architecture/SlotAgent_%EA%B8%B0%EC%88%A0%EC%8A%A4%ED%83%9D_1123.md) |
| 17 | 모델 배포 | 7주 | 서비스 테스트 계획 및 결과 보고서 | [원본](https://docs.google.com/document/d/1FM7mstEc59HyCtboEKzU8xuvpDvAqSzT/edit) | [보고서](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%84%9C%EB%B9%84%EC%8A%A4_%ED%85%8C%EC%8A%A4%ED%8A%B8_%EA%B3%84%ED%9A%8D_%EB%B0%8F_%EA%B2%B0%EA%B3%BC_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) |
| 18 | 발표 및 시연 | 3주 | 중간 발표 PT 자료 | [원본](https://docs.google.com/presentation/d/1FJ-9IiOr9UoZIQ69x27dBENj53B-ZrTB/edit) | [중간 발표](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EC%A4%91%EA%B0%84_%EB%B0%9C%ED%91%9C.md) |
| 19 | 발표 및 시연 | 8주 | 최종 발표 PT 자료 | - | [발표 데모 시나리오](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/SlotAgent_%EB%B0%9C%ED%91%9C_%EB%8D%B0%EB%AA%A8_%EC%8B%9C%EB%82%98%EB%A6%AC%EC%98%A4_1227.md) · [발표용 실험 정리](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/deliverables/demo_1227/README.md) |
| 20 | 발표 및 시연 | 8주 | 프로젝트 개발 소스코드 | - | [저장소 README](README.md) |
| 21 | 발표 및 시연 | 8주 | 시연영상 | - | - |

추가 참고: [사용자 매뉴얼](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/chatbot/user-guide/slotagent_user_manual.md) · [본실험](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/experiments/main_results_20261223.md) · [통계 설계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/24b7140b1951e4b92b0b11fe0c66cdf47c96c5ae/docs/statistics/eng_statistics.md)

## 12. 팀원 및 역할

| 담당 | 책임 범위 |
|---|---|
| 실행 엔진 (고태민) | 격리 실행과 가짜 쓰기 도구, 작업 큐와 워커, 모델 호출 어댑터, MCP 연결, 규칙 채점기, 실험 실행, API 서버, 로그인·요금제, 외부 에이전트 평가, 오케스트레이터, 중간 발표 발표자 |
| 평가팩 (박민하) | 평가팩(템플릿 생성기, 정답 명세, 골든 궤적, 연습용 서버와 고정 데이터, dev·held 잠금), LLM 판정기와 사전 보정, 라벨링 도구, 판정기 LoRA, 예비 실험과 모델별 관문 실행 |
| 통계 (조현주) | 실험 설계와 사전 등록, 표본 계산과 검정력, 신뢰구간과 판정 규칙, 채점 오류율 추정, E1~E6, 사용자 에이전트 등록 방법 3가지 설계, 최종 발표 발표자 |
| 등록·연결·Report·ChatBot (고은하) | 구성 명세 해석과 도구 탐지, 읽기·쓰기 구분, 후보 생성, 비용·시간 계산, 사용자 에이전트 등록 방법 3가지 연결 구현, Report, ChatBot(Hybrid RAG 구현) |
| 공동 (화면) | 팀원 전원이 화면 UI·UX 제작 |

## 13. 향후 발전 방향

### 13.1 평가팩 도메인 확장

현재 IT 분야 중심의 평가 환경을 다양한 산업 및 업무 분야로 확대하여 더 많은 에이전트를 평가할 수 있도록 한다.

### 13.2 구성 요소 비교 범위 확대

현재 Tool, Prompt, 외부 Agent 검증에서 나아가 Skill 및 MCP의 비교 평가 범위를 확장한다. 지원되는 구성과 실행 환경을 체계적으로 고도화한다.

### 13.3 CI/CD 파이프라인 연동

에이전트의 구성 요소가 변경될 때 자동 평가를 수행하고 기존 대비 성능 저하 여부를 확인할 수 있도록 CI/CD와 연동하는 방향을 검토한다.

SlotAgent를 일회성 평가 도구에서 에이전트의 지속적인 개선과 품질 관리를 지원하는 플랫폼으로 발전시키고자 한다.

## 14. 프로젝트 회고

### 고은하

Python을 처음 접하고 수업을 따라가는 것조차 쉽지 않았지만, 프로젝트에서 담당한 기능을 직접 구현하면서 수업 시간에 충분히 이해하지 못했던 RAG와 멀티턴 등의 기술을 이해하고 실제 서비스에 적용할 수 있었습니다. 포기하고 싶은 순간도 있었지만, 팀원들과 강사님, 멘토님의 도움 덕분에 끝까지 완수할 수 있어 감사했습니다.

프로젝트 주제를 정하는 데만 약 한 달이 걸렸지만, 서로 다른 의견을 하나로 모아가는 과정에서 효과적인 의사 전달과 소통의 중요성을 체감했습니다. 미처 완성하지 못한 부분에 대한 아쉬움도 남지만, 기술적 역량뿐만 아니라 협업 측면에서도 한 단계 성장할 수 있었던 값진 경험이었습니다.

### 고태민

이번 프로젝트에서 실행 엔진을 중심으로 격리 실행, 작업 큐와 워커, 모델 및 MCP 연동, 규칙 채점기, API 서버 등 서비스의 핵심 기능을 설계하고 구현했다. 외부 에이전트 평가와 오케스트레이터까지 개발하면서 개별 기능의 구현뿐만 아니라 시스템 전체의 연결성과 안정성을 고려하는 설계의 중요성을 배웠다. 실제 평가 실험을 진행하며 예상하지 못한 예외 상황을 해결하고, 신뢰성과 재현성을 확보하기 위한 검증 과정의 중요성도 체감했다. 제한된 시간 안에 다양한 기능을 구현하면서 일부 기능을 충분히 고도화하지 못한 점은 아쉽지만, 복잡한 시스템을 설계부터 구현, 검증까지 주도적으로 경험할 수 있었다는 점에서 의미 있는 프로젝트였다.

### 박민하

처음에는 문항이랑 정답만 잘 만들면 되는 줄 알았는데, 막상 해 보니 문항 하나 고치면 골든이랑 연습 서버 데이터까지 같이 손봐야 해서 생각보다 훨씬 손이 많이 갔다. 예비실험을 돌려 보니 모델들이 거의 다 맞혀서 허탈했고, 문제를 다시 어렵게 고치면서 "맞는 문제"랑 "쓸 만한 문제"는 다르다는 걸 알게 됐다. LLM 판정기는 맞는 답도 꽤 많이 틀렸다고 해서 계속 지시문을 고치다가, 결국 규칙으로 되는 건 규칙으로 채점하자고 정하고 나서야 좀 마음이 놓였다. 판정기 LoRA는 v9까지 붙잡고 있었는데 하나 고치면 다른 데가 터져서 끝내 못 쓴 게 제일 아쉽고, 언제 멈출지 미리 정해 두는 게 얼마나 중요한지 몸으로 느꼈다. 최종 프로젝트를 하면서 내 파트만 잘하면 되는 게 아니라, 실행 엔진을 맡은 팀원이랑 계속 맞춰 보고 서로 기준을 정해 가야 결과가 나온다는 걸 많이 느꼈다. 마감 안에 다 못 한 부분도 있지만, 결과를 그럴듯하게 포장하기보다 어디까지 됐고 뭐가 부족한지 솔직하게 정리할 수 있었다는 점에서 의미 있는 프로젝트였다.

### 조현주

IT 분야에서 가장 뜨거운 주제인 AI Agent를 단순히 만들어 보는 데서 그치지 않고 더 나아가 "만든 에이전트를 어떻게 믿고 바꿀 수 있을까"를 직접 기획했습니다. 그 과정에서 기술보다 문제를 먼저 정의하는 것이 가장 중요하다는 것을 느꼈으며, 이번 프로젝트는 처음으로 비전공자 팀원들과 함께한 프로젝트였습니다. 같은 내용도 어떻게 설명해야 모두가 이해할 수 있을지 고민하면서 어려운 개념을 쉬운 말로 풀어 대화를 하였습니다. 팀원분들의 다른 배경에서 나온 시선 덕분에 저혼자 생각했던 서비스를 다시 보게 되었고, 전공 지식만큼 함께 일하는 방식도 중요하다는 것을 배운 의미 있는 시간이었습니다.
