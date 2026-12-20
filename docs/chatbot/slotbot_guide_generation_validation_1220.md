# SlotBot 가이드 RAG 자연어 생성 검증 (2026-12-20 KST)

## 구조 및 계약

- 이전 로컬 커밋 583a63eb의 BM25 검색을 유지한다. /api/chat/ask에서 가이드 섹션에만 생성기를 실행한다.
- SLOTAGENT_CHAT_MODEL / SLOTAGENT_CHAT_PROVIDER에 따르는 기존 ProviderModel을 재사용한다. 모델 미설정 또는 검색 실패 시 생성 호출 없이 기존 답변을 유지한다. 실제 실험 수치, 상태, 초안 생성·승인 계약은 변경하지 않는다.
- 생성기는 DB/체크포인트 트랜잭션 종료 뒤 실행한다. 입력은 현재 사용자 질문과 허용된 매뉴얼 검색 결과 최대 3개뿐이다. 실험 데이터, DB 메타데이터, 사용자 ID나 대화 기록을 전달하지 않으며 도구 호출도 없다.
- 모델 응답 JSON은 answer와 sources만 허용한다. sources에는 문서 번호 및 실제 본문에 존재하는 연속 인용문(8~300자)을 요구하며, 잘못된 번호, 중복 문서, 근거 누락, 응답 잘림, 모델 오류에는 원문 검색 결과로 대체한다. 모델이 근거 부족을 반환하면 정해진 안내 문구를 제공한다.
- 기존 lines/citations/found를 유지하면서 answer, generation_status, answer_citations만 추가한다. 브라우저에서는 생성 답변과 제목·버전·검증된 인용문을 제공한다. 생성 실패는 원문 참고 답변으로 표시한다.
- 인용문 존재 검사만으로 답변 전체의 사실적 정합성이나 의미적 근거를 검증할 수는 없다. 검색된 매뉴얼 초안 자체도 팀 리뷰가 필요하다. 실제 사용자 질문에는 개인정보와 인증정보를 입력하지 않도록 안내한다.

## 검증

- Python 3.12 / 모의 LLM, TestClient, InMemorySaver. 기존 가이드 검색·챗봇 라우터·답변·API 및 생성기 테스트: 139 passed, 2 deselected(실제 DB/LLM 경로).
- 생성 정상 응답, 실제 원문 인용 일치, 번호/형식 오류, 근거 누락, 모델 오류·응답 중단, 검색 없음 시 호출 생략, 문서 외 경로 거부, API에서 가이드만 생성하는 경로를 검증.
- Ruff 검사 통과. Next.js production build 성공(TypeScript 통과, 7/7 정적 페이지 생성).
- 실모델 유료 호출 및 실제 브라우저 시연 미실시. 모델/공급자 설정이 맞아야 생성 기능이 활성화된다.
- 일반 git fetch는 github.com DNS 실패. GitHub connector 결과 dev는 기준 5058a54c보다 3커밋 앞섬. 최신 dev 동기화, 회귀, galaxy 병합 및 push는 미완료.

재현:

    python -m pytest -o addopts="" tests/test_slotbot_guide.py tests/test_slotbot_guide_answer.py tests/test_slotbot_router.py tests/test_slotbot_api.py tests/test_slotbot_answers.py -q -k "not live_llm and not answers_from_saved_report"
    ruff check src/slotagent/chatbot/guide_answer.py src/slotagent/api/chat.py tests/test_slotbot_guide_answer.py tests/test_slotbot_api.py

    # frontend
    npm run build
