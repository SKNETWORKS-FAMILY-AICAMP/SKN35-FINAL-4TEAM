# SlotBot 가이드 검색·연동 검증 (2026-12-20 KST)

## 구현 범위
- 기준: 로컬 5058a54c + 사용자 매뉴얼 초안 65fea7b0. 작업 브랜치 verify/slotbot-guide-rag-1220.
- 검색 자료: docs/chatbot/user-guide/slotagent_user_manual.md 단일 파일의 H3 45개. UTF-8, 버전 0.1 검토용. 내부 문서·평가팩·DB는 검색 대상이 아님.
- rank-bm25 BM25Okapi, 한국어 단어+bigram, 제목 가중치 3, 띄어쓰기·용어 정규화. 결과 최대 3개, 입력 최대 500자. 점수와 검색어 일치 범위 기준에 미달하면 안내 문구 반환.
- /api/chat/ask의 Readers.guide에 연결. 연결/사용법/용어 질문과 실험 결과·실행 상태·준비를 구분. 가이드의 출처는 원문 섹션 제목, 문서 버전/경로, SHA-256이며 브라우저에는 제목과 버전 표시.
- 답변은 검색된 매뉴얼 원문을 보여주는 방식(추출형). 가이드 요약용 LLM 호출, 문서 검색용 DB, 외부 API 호출은 없음. Docker 이미지에 매뉴얼 파일 포함하도록 COPY 추가(이미지 재빌드는 미실시).
- 매뉴얼 초안 문구 일부 갱신: 실제 가이드 기능 설명과 인증키를 명세에 포함하지 않는 안전 수칙. 팀 리뷰 전 배포 금지.

## 검증 결과
- 고정 질문: 양성 36개, 음성 12개. 양성 Top-1 35/36 (97.2%), Top-3 36/36 (100%). 음성 12/12 거절. 제목 기반 45/45 Top-1. 동일한 고정 세트로 튜닝했으므로 별도 독립 평가의 일반화 성능으로 해석하지 않는다.
- 자동화 회귀: 123 passed, 2 deselected. test_slotbot_guide.py, test_slotbot_router.py, test_slotbot_api.py, test_slotbot_answers.py. API 테스트는 TestClient/InMemorySaver/가짜 저장소 사용. 실제 DB/유료 LLM 경로 제외. 가이드 성공·미발견·인증키 안전 문구·대화 소유권·같은 대화 내 가이드에서 실험 상태로 전환을 확인.
- Ruff 검사 통과, tsc --noEmit --incremental false 통과, npm run build 성공(7/7 정적 페이지 생성). 실제 로그인 브라우저 시연 및 Docker 이미지 빌드는 미실시.
- 별도 탐색에서 실제 고객 자료의 성공률 미산출·모델 중계 OFF 순위 제외 등 질문은 매뉴얼의 구체 정책이 부족하거나 검색이 불충분했다. 매뉴얼에 확인된 정책을 팀 검토 후 추가하고 독립 질문 세트로 재검증해야 한다. 비교할 후보 추천이나 실제 비용/판정 값은 매뉴얼 검색으로 결론을 만들지 않는다. "B 비용이 적은데 왜 보류야?"처럼 실험 식별이 없는 결과 질문은 실험 번호 확인을 우선한다.

## 재현 명령(backend)
    python -m pytest -o addopts="" tests/test_slotbot_guide.py tests/test_slotbot_router.py tests/test_slotbot_api.py tests/test_slotbot_answers.py -q -k "not live_llm and not answers_from_saved_report"
    ruff check src/slotagent/chatbot/guide.py src/slotagent/chatbot/router.py src/slotagent/api/chat.py tests/test_slotbot_guide.py tests/test_slotbot_api.py

## 다음 단계
- GitHub connector 비교 결과 dev는 5058a54c보다 3개 커밋 앞섬. 일반 git fetch는 github.com DNS 실패이므로 최신 dev를 동기화하지 못함. 작업 브랜치 보존, 원격 동기화 후 동일 회귀를 실행하고 galaxy 병합 및 push 여부 결정.
- 팀 매뉴얼 리뷰, 실제 브라우저에서 출처/비관련 질문/실험 맥락 검증, 더 다양한 독립 사용자 질문 검증.
- 필요하면 매뉴얼 근거만 사용하여 답변을 자연어로 재구성하는 LLM 단계 및 가이드 관련 후속 질문의 맥락 검색을 추가하고 별도 안전성 검증.
