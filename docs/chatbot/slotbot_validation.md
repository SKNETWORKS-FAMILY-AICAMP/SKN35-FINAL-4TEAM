# SlotBot 검증 결과 모음 (2026-12-20~27)

날짜별 검증 기록 10개를 발표에 필요한 결과, 근거, 재현 방법 위주로 합친 문서다. 숫자는 각 기록을 쓴 시점의 값이며, 합치면서 다시 실행하지 않았다. 원래 기록은 Git 이력(`a23324d9`)에서 볼 수 있다.

관련 문서: [설계](slotbot_design.md) · [고도화 설계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_upgrade_design_1214.md) · [DB·API 구조](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_db_api_asis_1223.md) · [Hybrid RAG 비교](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_hybrid_prototype_1226.md) · [분석 기능 연결](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_insight_integration_1227.md) · [통계 조회](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_statistics_1222.md)

## 1. AWS 멀티턴 검증 (12/27)

AWS 로그인 화면에서 7개 시나리오를 6턴씩, 모두 42턴 질문했다. 시나리오는 Runner, 파일 명세, 실험 초안, 결과 해석, 리포트, 구독, 의도 전환이다. 사람이 통과·부분 통과·실패로 판정했다.

| 시점 | 통과 | 부분 통과 | 실패 | 판정 기준 |
|---|---:|---:|---:|---|
| 개선 전 | 10 | 9 | 23 | 처음 기준 |
| 1차 보완 뒤 | 39 | 1 | 2 | 처음 기준 |
| 답변 품질 보완 뒤 | 37 | 4 | 1 | 엄격한 기준(범위·사실·맥락) |
| `5568324a` 뒤 | 41 | 1 | 0 | 기록에 따로 적혀 있지 않음 |

- 기준이 도중에 엄격해졌으므로 위아래 줄을 그대로 빼서 개선 폭으로 쓰지 않는다.
- 중간에 핵심 의도와 맥락만 본 확인에서는 42/42였다. 답변 품질 점수가 아니어서 표에 넣지 않았다.
- 배포된 커밋을 화면에서 직접 확인하지는 못했다. PDF는 다운로드 버튼이 나오는 것까지만 봤다.
- 남은 1건은 Runner 연결 요청이 연결 코드 발급에서 끝나던 문제다. 코드 발급, 로그인, doctor PASS까지 안내하도록 고쳤지만, 고친 뒤 42턴을 다시 돌린 기록은 없다.

### 개선 전에 확인한 문제와 고친 것

| 문제 | 고친 것 |
|---|---|
| 앞에서 말한 주제를 잊음 | 공개 연결 주제를 대화 단위로 유지하고 후속 질문을 다시 구성 |
| 내 실험을 물어도 가이드로 답함 | 완료된 최근 실험과 결과 질문을 가이드보다 먼저 처리 |
| 실험 번호를 계속 요구함 | 본인 소유이고 최종 분석이 있는 최근 실험을 선택 |
| 전체 결과를 물어도 후보를 요구함 | 후보를 지정하지 않은 전체 질문은 그대로 답함 |
| 관계없는 결과 카드를 함께 보여 줌 | 요청한 지표와 보류 이유만 표시 |
| 구독 정책 질문에 실험 번호를 요구함 | 조회 기간·구독 조건 질문은 가이드로 보냄 |

## 2. 가이드 RAG

### 동작과 안전 경계

- 검색 대상은 공개 매뉴얼 `user-guide/slotagent_user_manual.md` 하나다. 내부 문서, 평가팩, 정답 자료, 시행 원문, 인증정보, DB는 검색하지 않는다.
- 생성 모델에는 현재 질문과 검색 결과 최대 3개만 보낸다. 실험 데이터, 사용자 ID, 대화 기록은 보내지 않고 도구도 주지 않는다.
- 답변에는 매뉴얼 원문과 글자가 같은 인용(8~300자)이 있어야 한다. 인용이 맞지 않거나 모델 오류가 나면 검색한 원문을 대신 보여 준다.
- 인용문이 원문에 있다는 것만으로 답변 전체가 사실이라고 보장할 수는 없다.

### 검색 정확도 (12/20, BM25)

| 질문 | 결과 |
|---|---|
| 매뉴얼에 답이 있는 질문 36개 | 1위 적중 35개(97.2%), 3위 안 적중 36개(100%) |
| 매뉴얼 밖 질문 12개 | 12개 모두 거절 |

같은 질문으로 조정했으므로 처음 보는 질문의 성능으로 해석하지 않는다. 이후의 검색 방식 비교는 [Hybrid RAG 비교](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/chatbot/slotbot_hybrid_prototype_1226.md)를 본다.

### 실제 모델과 화면 확인 (12/21, gpt-5.4-mini)

실제 `/live` 화면에서 4개 질문을 확인했고 4개 모두 통과했다.

| 질문 | 결과 | 원문 인용 수 | 모델 호출 시간 |
|---|---|---:|---:|
| Runner란? | 생성 | 1 | 2.578초 |
| API A/B 비교 결과로 응답시간과 오류를 볼 수 있나? | 생성 | 2 | 2.312초 |
| 신뢰 구간이 뭐야? | 생성 | 3 | 2.610초 |
| 양자컴퓨터 가이드 사용법 | 찾지 못함으로 안내 | 0 | 호출 없음 |

공용 DB와 고객 데이터는 쓰지 않았다. 질문 4개의 확인이라 전체 질문의 정확도로 넓혀 해석하지 않는다.

## 3. 실험 준비 대화 개선 (12/27)

실제 gpt-5.4-mini로 같은 6턴 대화를 개선 전후에 한 번씩 돌렸다. 오류는 양쪽 모두 0건이었다.

| 항목 | 개선 전 `03aa7c57` | 개선 후 `3da3383a` |
|---|---:|---:|
| 모델 호출 | 4회 | 1회 |
| LLM 토큰 | 4,217 | 1,225 |
| 6턴 전체 시간 | 10.55초 | 2.06초 |
| 임베딩 호출 | 4회 | 0회 |

대화 하나를 한 번씩 비교한 값이라 일반적인 속도나 비용 절감률로 쓰지 않는다. 목표, 후보 수, 지표는 대화 동안 유지됐다. 전체 조건과 실험 준비 버튼은 사용자가 요약을 요청할 때만 나온다.

## 4. 결과 화면을 열 때의 요약 (12/27)

로그인한 사용자가 실험 화면의 SlotBot을 열면 저장된 결과를 읽어 첫 네 줄을 보여 준다. 모델 호출, 새 계산, DB 변경은 없다. 최종 분석이 없으면 아직 준비되지 않았다고 안내한다.

## 5. 회귀 시험 근거

| 날짜 | 범위 | 결과 |
|---|---|---|
| 12/24 | 구독 정책 질문, 권한, 결과에서 초안까지, 파일 명세에서 리포트까지(임시 PostgreSQL) | 179 통과, 1 건너뜀, 1 제외 |
| 12/27 | 멀티턴 보완 `febea62a`(PC의 독립 PostgreSQL) | 54 통과, 1 건너뜀, 1 제외 |
| 12/27 | 일반 연결·실험 준비 질문(DB·실제 LLM 제외) | 362 통과, 7 제외 |
| 12/27 | 멀티턴 마지막 보완(DB 제외) | 324 통과, 3 건너뜀, 11 제외 |

구독 기준은 다음과 같다. 무료 회원은 최초 최종 분석이 끝난 뒤 7일 동안 결과와 리포트를 볼 수 있다. 재분석이나 리포트 재생성으로 늘어나지 않는다. Plus 구독이 활성화된 동안에는 기간 제한이 없다.

## 6. 재현 방법

`backend/`에서 실행한다. 아래 명령은 DB와 유료 모델을 쓰지 않는다.

```powershell
python -m pytest -o 'addopts=' tests/test_slotbot_public_workflow.py tests/test_slotbot_deployed_multiturn.py tests/test_slotbot_guide.py tests/test_slotbot_guide_phrasing.py tests/test_slotbot_guide_hybrid.py tests/test_slotbot_router.py tests/test_slotbot_guide_answer.py tests/test_slotbot_answer_quality.py tests/test_slotbot_guide_runtime.py tests/test_slotbot_statistics.py tests/test_slotbot_answers.py tests/test_slotbot_api.py -k 'not postgres and not answers_from_saved_report_and_recovers_candidate' -q -p no:cacheprovider
```

실제 모델 확인은 최대 3회 호출하며 비용이 든다. 키는 명령어에 직접 적지 않고 기존 설정을 쓴다.

```powershell
$env:SLOTAGENT_LIVE_GUIDE_MODEL = "gpt-5.4-mini"
$env:SLOTAGENT_CHAT_PROVIDER = "openai"
python -m pytest -o addopts="" tests/test_slotbot_guide_live.py -q -s
Remove-Item Env:SLOTAGENT_LIVE_GUIDE_MODEL
```

끝나지 않은 확인은 [인계 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/handoff.md)의 12/28 "④ docs 정리" 항목에 적었다.
