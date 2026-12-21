# 실제 LLM을 이용한 SlotBot 가이드 RAG 통합 검증 (2026-12-21 KST)

## 환경
- 검증 코드 기준: 4ee1f4bc, verify/slotbot-guide-rag-1220.
- OpenAI gpt-5.4-mini, 기존 로컬 프로젝트 설정의 키를 프로세스 내에서만 사용. 키/인증 헤더는 기록하지 않음.
- 실제 SlotBot /api/chat/ask를 FastAPI TestClient로 호출. ExperimentStore 및 InMemorySaver를 사용하고 실제 DB·고객 자료·실험 결과 조회를 금지.
- 질문은 공개용 매뉴얼 안의 세 질문과 범위 밖 한 질문으로 제한. 생성기는 한 호출당 max_tokens=900, 최대 재시도 0, timeout 25초. 첫 공급자 오류 후 중단.

## 관측 결과
| 질문 | HTTP/경로 | BM25 | 실제 모델 호출 | 판정 |
|---|---|---|---|---|
| 양자컴퓨터 가이드 사용법 | 200 / guide | found=false | 0회 (0.08초 전체) | 통과: 범위 밖 질문 생성 생략 |
| Runner란? | 200 / guide | Runner란 무엇인가요?, Runner는 원격 MCP도 연결할 수 있나요? | 1회 시도, env_llm_api_5xx (3.25초) | BM25·오류 시 원문 fallback 통과, 실제 LLM 생성은 실패 |
| API A/B 비교 결과로 응답시간과 오류를 볼 수 있나? | 미실행 | 미실행 | 0회 | 공급자 오류로 중단 |
| 신뢰 구간이 뭐야? | 미실행 | 미실행 | 0회 | 공급자 오류로 중단 |

- Runner 호출의 실제 모델 입력 필드는 question/documents뿐이며 tools=0. 생성 결과 대신 extractive 상태를 반환.
- Python getaddrinfo: api.openai.com과 github.com 모두 gaierror 11001. git fetch 역시 DNS 실패. env_llm_api_5xx는 SDK 연결 오류도 포함하는 포괄적 코드이며, 공급자 서버 장애로 단정하지 않음.
- 실제 생성 성공/답변의 의미적 근거 검증/토큰 비용 실측은 완료하지 못함.
- 별도 opt-in test_slotbot_guide_live.py 추가. 기본 실행은 skip. 동일 네 질문, 정상 생성·검증 인용·예상 문서·범위 밖 무호출 확인, 첫 실패 시 종료.
- 모의 포함 회귀: 139 passed, 1 skipped (새 opt-in live), 2 deselected (기존 실제 DB/LLM). Ruff 새 테스트 통과.

## 재현 방법
네트워크 접속이 가능한 PC에서 해당 브랜치의 backend 디렉터리로 이동하고 기존 API 키 설정을 안전하게 사용한다. API 키를 명령어, Git, 메신저에 직접 입력하지 않는다.

    $env:SLOTAGENT_LIVE_GUIDE_MODEL = "gpt-5.4-mini"
    $env:SLOTAGENT_CHAT_PROVIDER = "openai"
    python -m pytest -o addopts="" tests/test_slotbot_guide_live.py -q -s
    Remove-Item Env:SLOTAGENT_LIVE_GUIDE_MODEL

실제 API 최대 3회 호출하며, 성공 후 사람이 답변과 매뉴얼의 의미적 일치도까지 확인한다. 최신 dev 동기화, galaxy 통합, push 및 실제 브라우저 테스트는 아직 완료되지 않았다.
