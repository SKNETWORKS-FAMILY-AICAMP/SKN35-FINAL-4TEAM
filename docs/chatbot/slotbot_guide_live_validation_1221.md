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

## 사용자 PC 실제 API 재검증 및 보완 (2026-12-21)

- 최신 dev 48dd2aed + 실모델 smoke test b586b364에서 사용자 PC PowerShell로 실행. 패키지 환경(검증 venv) 및 테스트 로그인 설정을 맞춤. 실제 서비스 로그인/DB 변경 없음.
- Runner: 생성 성공, 원문 정확 인용, 521 input / 135 output tokens, 2.578초.
- API A/B: 생성 성공, 원문 정확 인용 2개, 694 input / 122 output tokens, 1.734초.
- 매뉴얼 밖 질문: found=false, 모델 호출 없음. 신뢰구간: 실제 LLM 성공(stop), 답변은 매뉴얼과 일치하나 동일 문서의 서로 다른 두 원문 인용을 중복 문서 ID로 판단하여 extractive fallback. 재현 호출 404 input / 226 output tokens, 2.031초.
- 수정: 문서 ID만으로 중복을 판단하지 않고 (문서 ID, 원문 인용문) 쌍을 기준으로 정확히 동일한 근거의 반복을 거부. 인용 길이, 원문 일치, 최대 3개 근거 등 기존 안전 검증 유지.
- 실제 신뢰구간 모델 응답을 모의 모델로 그대로 재생하는 회귀 테스트 추가(서로 다른 인용 허용, 동일 인용 반복 및 원문 없는 문구 거부). 모의 전체 142 passed, 3 skipped(실모델 개별 사례), 2 deselected, Ruff 통과.
- 실제 API 스모크 테스트 질문별 분리 및 검토용 인증 모드 독립. 수정 후 신뢰구간 실모델 재실행은 아직 필요. 실제 비용은 실측하지 않음.

## 수정 후 실제 LLM 재검증 — 최종 백엔드 smoke 결과

- 사용자 PC에서 수정 커밋 99b39072 적용 후 confidence 단독 재실행: **1 passed, 2 deselected in 5.33s**.
- gpt-5.4-mini 생성 성공, 원문에 일치하는 동일 섹션의 서로 다른 인용 2개, 404 input / 226 output tokens, 모델 호출 2.203초. 신뢰구간 답변의 개념과 해석 주의사항이 제공 문서와 일치함.
- 이전 실모델 실행의 Runner 2.578초, API A/B 1.734초와 수정 후 confidence 2.203초를 합쳐 세 대표 시나리오에서 실제 생성과 출처 검증 성공 확인. Runner/API A/B는 수정 직전 실행 결과이고, 최신 코드에서 재생성하지 않음. 수정 후 142개 모의 회귀 통과.
- 범위 밖 질문은 각 실제 호출 테스트에서 생성 생략. 고정 소규모 smoke 테스트로 전체 사용자의 질문 정확도를 일반화하지 않는다. 정확한 비용이나 운영 성능은 측정하지 않음.
- GitHub connector 재조회: 원격 dev 48dd2aed 기준 동일. 실제 브라우저 UI 시연 및 최종 브랜치 병합/push 별도 진행.
