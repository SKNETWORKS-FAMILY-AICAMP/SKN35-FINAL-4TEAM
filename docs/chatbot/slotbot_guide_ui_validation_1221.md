# SlotBot 가이드 RAG 실제 화면 검증 및 최종 통합 (2026-12-21 KST)

## 실제 화면 검증

- 검증 커밋: `ad847506` (동일 문서의 서로 다른 원문 인용 허용 수정 포함).
- 실제 `/live` 페이지의 SlotBot을 Edge/Playwright로 구동하고 실제 FastAPI `/api/chat/ask` 및 OpenAI `gpt-5.4-mini`를 호출했다. 임시 `ExperimentStore`/`InMemorySaver` 사용, 실험 결과 조회 차단, 공용 DB·고객 데이터 미사용. 가이드 이외의 호출은 허용하지 않았다.
- UI 자동 검사: HTTP 200, guide 라우팅, 생성 답변이 화면에 표시되는지, 출처 제목·매뉴얼 버전·펼친 원문이 API 응답과 일치하는지 확인. 검색 실패 시 출처 없이 안내 표시 확인.

| 질문 | 생성 상태 | 원문 인용 수 | 실제 모델 호출 시간 |
|---|---|---:|---:|
| Runner란? | generated | 1 | 2.578초 |
| API A/B 비교 결과로 응답시간과 오류를 볼 수 있나? | generated | 2 | 2.312초 |
| 신뢰 구간이 뭐야? | generated | 3 | 2.610초 |
| 양자컴퓨터 가이드 사용법 | not_found | 0 | 호출 없음 |

**4/4 PASS**. 화면 캡처 4건과 JSON 결과, 실제 모델 호출 3건의 로그를 확인했다. 세 답변 모두 매뉴얼 v0.1의 원문 출처를 펼쳐 읽을 수 있었다. 동일 섹션의 서로 다른 원문 인용도 정상 표시됐다. 검증용 서버는 테스트 종료 후 중단했다.

로컬 검증 산출물(저장소 외부): `tmp/slotbot-ui-smoke-1221/`의 `runner.png`, `api_ab.png`, `confidence.png`, `miss.png`, `ui-evidence.json`, `backend.log`. 캡처 및 로그는 커밋하지 않는다.

## 최신 dev 반영 후 회귀

- 원격 `dev` 기준 `5dba8aed` (Runner `/runner/v1` 프록시 추가, 역할② 인계 기록 변경), 원격 `galaxy` 기준 `90511037`을 확인했다. `8651fa91`에서 최신 dev를 충돌 없이 병합했다. `/api` 프록시 및 화면 소스는 변경되지 않았다.
- 최신 병합 코드에서 `test_slotbot*.py`, `test_intake_web_chat.py` 회귀: **143 passed, 3 skipped, 2 deselected** (실제 LLM opt-in 3건 생략, DB 기반 저장 리포트 테스트 2건 제외). 수정한 가이드 코드/테스트 Ruff 통과.
- 별도 `test_result_chat.py`를 포함한 임시 PostgreSQL 결과 조회 회귀는 장시간 실행으로 중단했다. 해당 실행의 전체 통과는 확인되지 않았다.
- 실제 화면 검증은 병합 전 검증 커밋에서 수행했으며, 병합 후에는 변경된 프록시 설정의 기존 `/api` 경로 유지 및 회귀 테스트로 확인했다. 전체 서비스 E2E 또는 운영 성능·정확도를 입증하는 것은 아니다.

원격 통합 완료 여부는 실제 push 및 원격 브랜치 SHA 확인으로 별도 확정한다.
