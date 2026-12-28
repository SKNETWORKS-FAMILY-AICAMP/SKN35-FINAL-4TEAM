<div align="center">

# SlotAgent

### 바꾸기 전에, 먼저 시험해 봐요

업무용 LLM 에이전트의 **도구를 바꿔 끼웠을 때** 성능·비용·속도가 어떻게 달라지는지<br/>
**같은 문항**으로 비교하고, 그 차이를 **통계로 판정**하는 평가 플랫폼

![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js_16-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_17-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-5054DB?style=flat-square)

SK네트웍스 Family AI 캠프 35기 · 최종 프로젝트 4팀

[왜 만들었나](#왜-만들었나) · [사전 실험](#사전-실험-도구만-바꿔도-결과가-달라진다) · [본실험](#본실험-도구를-숨기면-성공률이-떨어진다) · [동작 방식](#동작-방식) · [설계 원칙](#핵심-설계-원칙) · [진행 상황](#진행-상황) · [실행 방법](#실행-방법)

<img src="docs/images/ui_result.png" width="860" alt="SlotAgent 비교 결과 화면. 조건부 채택 판정과 정답률·비용·시간 변화를 보여 준다" />

<sub>비교 결과 화면 (UI 데모, 사전 실험 기록 재생)</sub>

</div>

## 왜 만들었나

MCP 서버 하나가 도구를 수십 개씩 내놓으면서, 같은 일을 하는 도구가 여럿 생겼습니다. 하지만 지금은 **몇 번 써 보고** 고릅니다.

| 지금의 문제 | SlotAgent의 답 |
|---|---|
| 도구를 고를 정량적 근거가 없다 | 한 자리만 바꾸고 나머지를 고정한 **대응 비교 실험** |
| 최종 답만 보고 평가한다 | 모든 모델·도구 호출을 기록해 **처음 틀린 단계**와 도구별 비용·시간을 분해 |
| 결과를 통계로 해석할 사람이 없다 | 사전 등록한 기준으로 **채택 · 조건부 채택 · 판단 보류 · 기각** 판정 |
| 결과를 결정 근거로 쓰기 어렵다 | 판정·수치·위험·전제를 담은 **한 장 요약서** |

**대상 사용자**: 업무용 에이전트를 직접 만들고 운영하지만 전담 평가 인력이 없는 개발자와 소규모 팀

## 사전 실험: 도구만 바꿔도 결과가 달라진다

본 개발 전에, 같은 에이전트(`gpt-4.1-mini`)에서 **GitHub 도구만** 바꿔 시험했습니다. (2026-11-18)

| 후보 | 정답 | 정답률 | 1회 평균 비용 | 평균 입력 토큰 |
|---|---:|---:|---:|---:|
| A. 직접 만든 도구 1개 | 72 / 92 | 78.3% | 0.69원 | 1,021 |
| B. GitHub MCP를 본뜬 전체 26개 | 76 / 92 | 82.6% | 2.15원 | 3,580 |
| **C. B에서 필요한 8개만** | **91 / 92** | **98.9%** | **1.46원** | **2,335** |

- **필요한 도구만 남긴 C**는 전체를 켠 B보다 정답률이 높고 1회 비용이 **32% 낮았습니다.**
- **A의 실패 20건 중 18건은 도구 범위 밖**이었습니다. 합계 점수만 보면 놓치는 내용입니다.
- **도구의 작은 설계가 결과를 바꿉니다.** 사람 이름을 부분 일치로 찾게 한 수정 하나가, 이 수정이 겨냥한 12문항의 정답률을 **+81.9%p** 올렸습니다. (세 후보 합계, 95% 구간 +66.7 ~ +94.4)

<details>
<summary><b>실험 조건과 한계</b></summary>

- 문항 유형 11개 · 문항 46개 · 2회 반복 = 후보당 92회. 수정 효과를 따로 재려고 6개 설정으로 총 1,656회 실행했고, 위 표는 수정을 모두 켠 설정의 결과입니다.
- 가설·겨냥 문항·판정 규칙은 **실행 전에** 문서로 고정했습니다.
- 실제 GitHub가 아닌 **연습용 데이터**이고 모델은 1종입니다. 환율과 단가는 가정값입니다.
- 위 표의 후보 차이는 관찰값입니다. +81.9%p의 구간은 문항 단위 부트스트랩이며, 문항 유형까지 묶으면 구간이 더 넓어질 수 있습니다.
- 제품 엔진이 아닌 별도 실험 코드로 얻은 결과입니다.

처음에는 같은 문항의 반복을 독립으로 세어 p값이 과장됐고, 문항 단위로 다시 계산하니 "확실한 차이" 일부가 **판단 보류**로 바뀌었습니다. 이 경험이 아래 통계 설계의 출발점입니다.

</details>

## 본실험: 도구를 숨기면 성공률이 떨어진다

제품 엔진으로 개발에 쓰지 않은 200문항을 후보마다 2번씩 풀게 했습니다. (2026-12-22~23, `gpt-6.2-sol`, 2,400시행)

| 비교 (기준은 도구를 모두 보여 준 우리 엔진) | 기준 | 후보 | 차이 (97.5% 구간) | 성공률 결론 |
|---|---:|---:|---|---|
| **도구를 숨기고 검색하게 함** | 93.5% | 78.3% | −15.2%p (−26.8 ~ −4.8) | **기준보다 낮다** |
| 검색 + 핵심 도구 하나는 항상 보여 줌 | 93.5% | 93.0% | −0.5%p (−6.5 ~ +4.8) | 판단 보류 |
| 에이전트를 HolmesGPT로 교체 | 95.0% | 87.0% | −8.0%p (−19.0 ~ +1.0) | 판단 보류 |
| 에이전트를 Docker Agent로 교체 | 95.0% | 94.0% | −1.0%p (−5.2 ~ +3.0) | 판단 보류 |

- **교체를 추천할 후보는 없었습니다.** 성공 1건당 비용이 줄었다고 확인된 후보도 없습니다.
- 판단 보류는 "차이가 없다"는 뜻이 아닙니다.
- HolmesGPT의 채택 판정은 기각이지만 승인 없이 쓴 것은 아닙니다. 승인 요청과 실제 쓰기의 빈 칸 표기가 달라 막힌 것입니다.
- 모델 하나와 연습용 서버에서 잰 결과입니다. 채점 조건의 한계까지 적은 자세한 내용은 [본실험 결과](docs/experiments/main_results_20261223.md)에 있습니다.

## 동작 방식

아래는 전체 설계입니다. 구현된 범위는 [진행 상황](#진행-상황)에 정리했습니다.

```mermaid
flowchart TB
    subgraph P1["준비"]
        direction LR
        A["1. 등록<br/>명세 · 러너 · API"] --> B["2. 구조 분석<br/>도구 · 토큰 · 범위"] --> C["3. 후보 만들기<br/>기준 포함 최대 3개"] --> D["4. 실험 설계<br/>예산 · 사전 등록"]
    end
    subgraph P2["실험과 판정"]
        direction LR
        E["5. 격리 실행<br/>같은 문항 · 반복"] --> F["6. 채점<br/>규칙 우선"] --> G["7. 통계 판정<br/>신뢰구간"] --> H["8. 리포트<br/>원인 · 한 장 요약"]
    end
    P1 --> P2
```

| 판정 | 조건 (차이 = 후보 − 기준, 95% 신뢰구간) |
|---|---|
| **채택** | 신뢰구간 하한이 0보다 위 |
| **조건부 채택** | 하한이 −5%p보다 위 + 미리 정한 비용·속도 지표 개선 + 회귀율 한도 이내 |
| **판단 보류** | 어디에도 해당하지 않거나 예산 소진 → 더 필요한 문항 수와 비용을 안내 |
| **기각** | 금지 행동 1건 이상, 또는 구간 전체가 0보다 아래이면서 비열등도 입증하지 못함 |

<sub>판정은 기각 → 채택 → 조건부 채택 → 판단 보류 순서로 적용합니다.</sub>

### 화면

| 바꿔 볼 후보 고르기 | 시험 계획과 예산 |
|:---:|:---:|
| <img src="docs/images/ui_candidates.png" alt="비교할 도구 후보를 고르는 화면" /> | <img src="docs/images/ui_plan.png" alt="문제 수와 반복, 예산을 정하는 화면" /> |
| **홈** | **한 장 요약** |
| <img src="docs/images/ui_home.png" alt="SlotAgent 홈 화면" /> | <img src="docs/images/ui_summary.png" alt="교체 판단 한 장 요약 화면" /> |

## 시스템 구조

```mermaid
flowchart TB
    UI["웹 화면<br/>Next.js · TypeScript"] --> API["API<br/>FastAPI"]
    API --> DB[("PostgreSQL 17<br/>33개 테이블 · 작업 큐")]
    DB <--> W["실행 워커<br/>실행 루프 · 기록 · 비용"]
    W --> LLM["모델 어댑터<br/>Claude · GPT · Gemini · DeepSeek"]
    W <-->|MCP stdio| BOX
    subgraph BOX["풀이마다 새 Docker 컨테이너"]
        MCP["연습용 MCP 서버"] --- DATA[("고정 데이터<br/>읽기 전용")]
    end
    DB --> G["채점<br/>규칙 + LLM 판정기"]
    G --> S["통계 판정"]
    S --> R["리포트 · 챗봇"]
```

| 영역 | 기술 |
|---|---|
| 프런트엔드 | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Playwright |
| 백엔드 | Python 3.12, FastAPI, psycopg 3, uv |
| 데이터 | PostgreSQL 17 (pgvector 이미지), DB 작업 큐, JSON Schema 계약 |
| 실행·격리 | 자체 실행 루프, MCP stdio, Docker |
| 통계 | NumPy, SciPy, statsmodels |
| 모델 학습·서빙 (예정) | LoRA, TRL, vLLM |

## 핵심 설계 원칙

**1. 공정한 비교** — 모델·프롬프트·나머지 도구·데이터 버전을 고정하고 한 자리만 바꿉니다. 모든 후보가 같은 문항을 같은 횟수로 풉니다.

**2. 결과를 보기 전에 기준을 잠근다** — 1차 지표, 비열등성 마진(기본 5%p), 유의수준(기본 0.05), 예산을 사전 등록합니다. 나중에 바꾸면 "탐색적 결과"로 표시합니다.

**3. LLM 채점은 최소로** — 규칙으로 검사할 수 있는 것은 규칙이 판정하고, 못 보는 항목만 LLM 판정기를 씁니다. 통계 판정에는 LLM을 쓰지 않습니다.

**4. 표본을 부풀리지 않는다** — 반복 풀이를 독립 표본으로 세지 않고, 문항과 문항 유형을 묶음으로 다룹니다. 구별할 수 없는 차이는 "판단 보류"라고 말합니다.

**5. 안전한 실행** — 도구는 풀이마다 새 컨테이너에서 돌고 API 키는 컨테이너에 넣지 않습니다. 쓰기 도구는 외부 시스템에 직접 쓰지 않습니다.

**6. 평가 방법도 평가한다** — 채점 정확도(E1), 근소 차이 판별(E2), 같은 구성 비교(E3), 고장 탐지(E4), 재현성(E5), 채점기 편향(E6)을 통과 기준과 함께 검증할 계획입니다.

## 진행 상황

> 2026-12-23 기준 · 본실험까지 끝났습니다. 평가팩 상세는 [평가팩 안내](packs/README.md)를 봅니다.

| 영역 | 상태 | 내용 |
|---|:---:|---|
| DB · 데이터 계약 | ✅ | 테이블 44개, JSON Schema 18개, 역할 간 전달 테스트 |
| 실행 엔진 | 🔄 | 작업 큐 임대·복구, 반복 워커(`eng_serve`), MCP stdio·Docker 격리, 승인·가짜 쓰기, 기록·재생 / test_space·dry_run 남음 |
| 모델 어댑터 | 🔄 | 4개 회사 어댑터, 본실험은 OpenAI 모델로 실행 |
| IT 운영 평가팩 | 🔄 | 본실험 팩: 문항 유형 **70개** · 문항 **350개** (dev 150 · held 200) / 독립 검수와 본실험에서 찾은 채점 조건 보완 남음 |
| 규칙 채점기 | ✅ | 규칙으로 확인되는 문항은 규칙만으로, 나머지는 LLM 판정기까지 써서 채점 (채점기 0.6.0) |
| 오답 위험 예측 | 🔄 | 11/18 사전 실험 기록 전처리·3개 모델 교차검증·LightGBM 선정·최종 평가 1회 완료 / 오답50·정답50 사람 검수 남음. [결과서](backend/ml_failure_risk/reports/학습결과서.md). 채택·기각 판정에는 사용하지 않음 |
| 웹 화면 | 🔄 | 등록·진행·결과 화면과 소셜 로그인 연결 / 화면 다듬기 남음 |
| API · MCP 서버 | 🔄 | 등록·실행·상태·결과·리포트 API, AWS 배포 / MCP 서버 일부 도구 남음 |
| 통계 판정 · LLM 판정기 | 🔄 | 본실험의 판정과 신뢰구간 계산에 사용 / 판정기의 사람 라벨 대조와 경량 모델 채택 결정 남음 |
| 에이전트 등록 · 챗봇 · 러너 | 🔄 | 설치형 CLI Runner 및 설정 파일형 Runner 구현 / CLI 연습·버전·도구 비교 참고 결과, 자체 도구 결과는 PC에만 저장 |
| 추천 오케스트레이터 · 도구 검색 | 🔄 | 도구 검색은 본실험에서 비교함, 외부 에이전트 비교 실행 / 개선 후보의 자동 재판정 남음 |

<sub>✅ 완료 · 🔄 진행 중 · ⏳ 예정</sub>

**자동 테스트: 5,432 passed · 21 skipped** (2026-12-22, Windows, 30조각으로 나눠 실행, 시험 4개 제외). 작업 큐 경합, 강제 종료 후 복구, 컨테이너 격리, 비용 중복 방지, 규칙·과정 채점, 기록 재생, 평가팩 저장 후 롤백을 확인합니다.

## Runner 설치 및 연결 (Plus)

저장소 복제 없이 Python 또는 uv가 있는 PC에 Runner를 설치할 수 있습니다. 웹의 Runner 카드에서 필요한 경로를 선택합니다.

| 방식 | 준비물 | 결과 |
|---|---|---|
| 실행 프로그램이 있어요 | 에이전트 이름, 실행 명령, 필요 시 본인 모델 키 | 연습 문항·버전·도구 구성 비교(참고용; 교체 권고·순위 없음) |
| 설정 파일만 있어요 | SlotAgent JSON/YAML, MCP 설정, 본인 모델 키 | 서명된 실행 기록을 제출하여 정식 평가 및 웹 리포트 |
| 실제 도구 자체 시험 | CLI 및 승인된 로컬 시험 문항 | PC에만 결과 저장; 웹 리포트 제외 |

1. 웹에서 등록하고 **설치 명령 받기**를 선택합니다. Plus 전용 설치 주소는 10분간 유효합니다.
2. Python 또는 uv로 설치 명령을 실행하고 새 터미널에서 `slotagent-runner --help`를 확인합니다.
3. 실행 프로그램 방식은 웹이 생성한 `slotagent-runner agent` 명령으로 연결합니다. 실제 서비스 도구는 끄고 연습 도구만 사용하며 문항 실행 중 터미널을 닫지 않습니다.
4. 설정 파일 방식은 `slotagent-runner login` → `slotagent-runner doctor` → `slotagent-runner run`을 사용합니다.

키 값, 연결 코드와 설치 URL은 공유하지 마세요. 모델 호출 비용은 사용자 키 계정에서 발생합니다. 자세한 내용은 [사용자 매뉴얼](docs/chatbot/user-guide/slotagent_user_manual.md)을 참고하세요.

## 실행 방법

### 화면 데모

Node.js 20.9 이상이 필요합니다. 백엔드나 API 키 없이 예시 화면을 볼 수 있습니다.

```bash
cd frontend
npm ci
npm run dev
```

브라우저에서 <http://127.0.0.1:3000> 을 엽니다.

### 백엔드 테스트

Python 3.12와 [uv](https://docs.astral.sh/uv/)가 필요합니다. 테스트용 PostgreSQL은 임시로 실행됩니다. 일부 격리 테스트에는 Docker가 필요합니다.

```bash
cd backend
uv sync
uv run pytest
```

### 오프라인 워커의 도구 토큰 캐시

실행 기록에서 도구 설명 토큰을 따로 얻을 수 없어 `tiktoken`으로 모델에 전달하는 도구 정의의 토큰 수를 정적으로 계산합니다. OpenAI 계열은 모델별 인코딩을 사용하고, 다른 제공자의 결과는 근사치로 표시합니다.

인터넷에 연결된 환경에서 `backend` 디렉터리의 의존성을 설치한 뒤, 사용할 모델명에 맞춰 캐시를 준비합니다.

```powershell
$env:TIKTOKEN_CACHE_DIR = Join-Path $PWD "tiktoken-cache"
uv run python -c "import tiktoken; tiktoken.encoding_for_model('gpt-5.4-mini'); tiktoken.get_encoding('o200k_base')"
```

다른 OpenAI 모델을 사용하면 해당 모델명으로도 같은 명령을 실행합니다. 생성한 캐시 디렉터리 전체를 오프라인 워커로 복사하고, 워커 시작 전에 `TIKTOKEN_CACHE_DIR`에 복사한 경로를 지정합니다.

### API · 워커 · 화면 연결

`DATABASE_URL` 과 모델 API 키는 저장소 루트 `.env` 에 둡니다. 로그인을 켜지 않으면(`SLOTAGENT_PUBLIC_URL` 없음) 누구나 같은 사용자로 쓰게 되므로 127.0.0.1 에서만 띄웁니다.

```powershell
cd backend; $env:PYTHONPATH = "src"
uv run uvicorn --factory slotagent.api.eng_app:create_app --port 8000                  # API
uv run python -m slotagent.workers.eng_serve --stdio servers.json                     # 반복 워커
```

`servers.json` 은 운영자가 정한 MCP 서버 설정입니다 (`{"kind": "local", "servers": {"github": ["python", "-u", "server.py"]}}`, Docker 는 [`eng_serve.py`](backend/src/slotagent/workers/eng_serve.py) 설명 참고). 화면(`npm run dev`)은 `/api` 요청을 FastAPI 로 넘기고 (`SLOTAGENT_API`, 기본 `http://127.0.0.1:8000`), `http://127.0.0.1:3000/?experiment=<번호>` 로 열면 시험 단계가 그 실험을 실제로 시작하고 진행 상태를 보여 줍니다. MCP 서버로 붙이는 법은 [docs/eng_mcp_server.md](docs/eng_mcp_server.md) 를 봅니다.

웹 챗봇 파일럿은 API 프로세스에 `SLOTAGENT_USER_ID`, `SLOTAGENT_CHAT_MODEL`, 해당 모델 제공자의 API 키를 설정한 뒤 `/live`에서 에이전트·후보를 등록하고 평가팩 버전을 입력해 사용할 수 있습니다. `SLOTAGENT_CHAT_PROVIDER`의 기본값은 `openai`입니다. API 포트를 바꾸면 `SLOTAGENT_CHAT_API_URL`에도 해당 로컬 API 주소를 설정하세요. 챗봇에서 계획을 승인하면 초안을 저장하고, 실행 화면 링크를 열면 시험을 시작합니다.

### Docker로 API · 화면 띄우기 (서버용)

루트 `.env` 의 `DATABASE_URL` 을 컨테이너에서 닿는 공용 DB 주소로 두고 실행합니다 (`127.0.0.1` 은 컨테이너 자신이라 안 됨). 에이전트 등록, 실험 실행·중지·상태·결과, 챗봇에는 `SLOTAGENT_USER_ID` 도 필요합니다 (실험을 만든 사람의 번호가 아니면 404). 워커는 따로 띄웁니다.

```bash
docker compose up -d --build web     # api 도 같이 뜸. 멈추기: docker compose stop web api
```

소셜 로그인은 `.env` 에 `SLOTAGENT_PUBLIC_URL`, `SLOTAGENT_CONSENT_VERSION`, 제공자별 `SLOTAGENT_<GOOGLE|NAVER|GITHUB>_CLIENT_ID`·`_SECRET` 을 넣고 DB 에 `0017_accounts.sql` 을 적용하면 켜집니다. 로그인 모드에서는 `SLOTAGENT_USER_ID` 를 API 에서 쓰지 않으므로, 이 값으로 API 를 부르는 실행 스크립트는 `SLOTAGENT_PUBLIC_URL` 없이 돌립니다. 화면은 `/login` 이고, `SLOTAGENT_PUBLIC_URL` 에 적은 주소 그대로 열어야 합니다(`localhost` 와 `127.0.0.1` 은 다른 주소). 동의 문구는 초안입니다. 로그인 모드에서는 요금제 제한(`backend/src/slotagent/api/eng_limits.py`)도 걸립니다. 구독 테스트 결제는 `SLOTAGENT_TOSS_CLIENT_KEY`·`SLOTAGENT_TOSS_SECRET_KEY`(테스트 키만)·`SLOTAGENT_SUBSCRIPTION_KRW` 를 넣고 `0018_payments.sql` 을 적용하면 켜집니다.

HTTPS 주소와 동의 문구가 정해지기 전이라 화면은 그 서버의 `127.0.0.1:3000` 에만 열립니다. 다른 컴퓨터에서는 SSH 터널을 연 뒤 <http://127.0.0.1:3000> 으로 들어갑니다.

```bash
ssh -N -L 3000:127.0.0.1:3000 <사용자>@<서버 주소>
```

### 로컬 개발 DB

저장소 루트에서 실행합니다. 새 볼륨을 처음 만들 때 마이그레이션이 자동 적용됩니다.

```powershell
Copy-Item .env.example .env
docker compose up -d
```

이미 만든 볼륨에는 새 마이그레이션 파일이 자동으로 들어가지 않습니다. 볼륨을 지우지 말고 새 파일만 직접 넣습니다 (파일 이름만 바꿔서).

```powershell
docker compose exec -T postgres psql -U slotagent -d slotagent -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/0011_comparison_absolute_values.sql
```

기존 볼륨에서 `0011`이 아직 적용되지 않았다면 새 분석을 실행하기 전에 위 명령을 실행합니다. 후보별 절대값은 새 분석부터 채워집니다.

## 저장소 구조

```text
├─ frontend/        웹 화면 (Next.js)
├─ backend/
│  ├─ src/slotagent/
│  │  ├─ engine/    실험 잠금 · 실행 루프 · MCP · Docker · 비용
│  │  ├─ grading/   규칙 채점 · LLM 판정
│  │  ├─ packs/     평가팩 적재 · 문항 선택
│  │  ├─ stats/     통계 판정
│  │  ├─ intake/    에이전트 · 후보 등록
│  │  └─ common/    DB · 작업 큐 · 모델 어댑터 · 계약 검사
│  ├─ db/           마이그레이션 · 시드 · 연습 DB
│  └─ tests/
├─ contracts/       역할 사이 데이터 계약 (JSON Schema)
├─ packs/           IT 운영 평가팩 (문항 · 정답 · 골든 궤적)
├─ runner/          고객 환경 실행 러너
├─ serving/         모델 서빙 (예정)
└─ docs/            결정 기록 · 설계 문서
```

| 더 보기 | |
|---|---|
| [데이터 계약](contracts/README.md) | 역할 사이에 오가는 JSON과 예시 |
| [DB 설계와 이름 규칙](backend/db/README.md) | 테이블·제약·마이그레이션 |
| [평가팩 안내](packs/README.md) · [전체 문항](packs/QUESTIONS.md) | 문항 구성과 검증 상태 |
| [화면 안내](frontend/README.md) | UI 데모의 구현 범위 |
| [팀 결정 기록](docs/decisions_pending.md) | 정한 것과 남은 것 |

## 팀

역할 사이는 **DB 테이블과 `contracts/` 스키마로만** 연결해, 네 명이 독립적으로 개발하고 합칠 수 있게 했습니다.

| 역할 | 담당 | 맡은 일 |
|---|---|---|
| 실행 엔진 | 고태민 | Docker 격리 실행, 가짜 쓰기·사용자 확인 도구, 작업 큐·워커, 실험 단계 진행, 모델 어댑터·MCP 연결, 실행 기록·재생·재시도, 규칙 채점, 골든 궤적 회귀 테스트, 결함 주입·E4·카나리아, FastAPI·SlotAgent MCP 서버, 도구 검색·오케스트레이터·진단 및 개선 |
| 평가팩 · 판정기 | 박민하 | 템플릿 생성·검사, 정답 명세·기준 쿼리·골든 궤적, 사용자 확인 답·쓰기 시나리오, 연습용 MCP·DB와 환경 검증, 진단용·확인용 과제 분할 및 평가팩 잠금, LLM 판정기·실패 분류·첫 실패 단계, 사람 라벨링·판정기 보정·LoRA, 오답 위험 예측 별도 사전 실험(채택·기각 판정과 분리) |
| 통계 · 러너 · API | 조현주 | 실험 설계·사전 등록, 예비 실험 집계와 본 실험 과제 수와 필요 템플릿 수 산정, 신뢰구간·판정 규칙·Holm 보정, 순차 검정·조기 종료, 채점 오류율 추정·보정, 검증 실험 E1·E2·E3·E5·E6, 러너(CLI)·API 연결 |
| 에이전트 연결 · 챗봇 · 리포트 | 고은하 | 구성 명세 해석, 도구 자동 탐지·읽기/쓰기 구분, 쓰기 실행 방식 선택, 슬롯 탐색·후보 생성(프롬프트·Skill·MCP 슬롯 포함), 도구 범위 밖 판정, 등록 한도, 비용·시간 계산과 비용 한도, SlotBot·통합 리포트 |
| 공동 · 화면 | 팀원 전원 | 웹·결과 화면과 UI·UX를 함께 개발하고 각 역할의 결과를 화면에 반영 |
