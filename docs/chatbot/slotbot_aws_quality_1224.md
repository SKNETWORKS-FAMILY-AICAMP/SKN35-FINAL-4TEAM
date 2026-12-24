# SlotBot AWS 질문 품질 개선 (2026-12-24)

기준: 원격 `galaxy`의 `d3edaf1e` (GitHub 비교 확인). 원격 `dev`는 당시 11개 커밋 앞서 있었으며 로컬 Git HTTPS 조회는 DNS 오류로 실패했다. 최신 dev 통합 및 AWS 배포 전 검증은 별도 필요하다.

## 변경

- 서비스 소개/사용 순서 복합 질문은 공개 매뉴얼의 두 항목을 각각 검색한다. 파일 명세·Runner·API 비교 질문은 비교 항목의 검색어로 정규화한다. 원문/출처 기반 검색은 유지한다.
- 기존 단일 연결 방식 후속 질문 맥락을 유지하고, 세 연결 방식 비교 직후의 `그중에서` 질문도 연결 가이드 맥락으로 해석한다.
- 최근 실험 목록은 로그인 사용자 `created_by` 조건으로 생성일/ID 내림차순 최대 10개만 조회한다. ID, 상태, 생성일과 기존 결과 화면 링크만 반환한다. DB 스키마/평가 로직 변경은 없다. 기존 감사 함수 `get_results`에 `scope: recent_experiments` 및 `limit: 10`을 기록한다(새 MCP 함수가 아님). 기존 소유권 확인과 응답 재사용을 유지한다.

## 검증

- 오프라인: `test_slotbot_guide.py`, `test_slotbot_router.py`, `test_slotbot_api.py`, `test_slotbot_answers.py` 선별 실행 — **144 passed, 4 deselected**. Ruff 변경 Python 파일 통과, TypeScript `npm run typecheck` 통과.
- 임시 네이티브 PostgreSQL, 실제 LLM 미사용: `test_slotbot_api.py`, `test_chat_audit_db.py`, `test_slotbot_multiturn_live.py` — **27 passed, 1 failed, 1 skipped, 1 deselected**. 신규 최근 실험 DB 조회/소유권/재요청 테스트 통과. 기존 `test_slotbot_api_answers_from_saved_report_and_recovers_candidate[False]`는 후보 내부 HTTP 호출의 ConnectionError로 plan 대신 blocked 응답 발생. 전체 회귀 통과 아님.
- Playwright 데스크톱/모바일: Chromium headless shell 실행 파일 누락으로 애플리케이션 실행 전 2건 차단. 해당 화면 테스트와 실제 LLM 응답 품질은 재실행 필요.
- 운영 DB, AWS 배포, 실제 모델 호출 미실시.

## 다음

최신 dev를 가져와 통합 후 기존 결과→초안 인계와 브라우저 테스트, 실제 LLM/배포 환경의 질문을 재검증한다. 새 기능이 반영된 AWS 화면은 이 문서 작성 시점에 확인하지 않았다.

## 추가 검증: 구독 정책 질문 분류 (2026-12-24)

- 기준: 원격 `dev`와 `galaxy` 모두 `7294ed2a`. AWS 화면의 `무료 사용자는 실험 결과를 언제까지 조회할 수 있나요?` 질문이 실험 번호를 요청하는 현상을 재현했다. 매뉴얼 검색 자체는 올바른 정책 항목을 찾았으나 라우팅이 `result`였다.
- 결과·리포트·대화 이력 등의 일반 조회/보관 기간 또는 구독 조건 문의는 `guide`로 라우팅한다. 특정 실험 ID, 지시어, 후보, 복합 의도의 질문은 새 규칙의 대상에서 제외한다. 실제 구독 권한, DB, 매뉴얼과 평가 로직은 변경하지 않았다.
- API 테스트는 무료/Plus 만료·갱신/재분석/대화 이력 등 6개 질문에 대해 공개 매뉴얼 인용, 최초 최종 분석 완료 후 7일, 재분석/리포트 재생성으로 연장되지 않음을 확인했다. 기존 대화에서 선택된 실험이 있어도 정책 안내가 가능하고, 실험 상태/결과 조회 및 목록은 유지된다.
- 임시 네이티브 PostgreSQL 회귀: `test_slotbot_router.py`, `test_slotbot_api.py`, `test_slotbot_guide.py`, `test_slotbot_answers.py`, `test_chat_audit_db.py`, `test_eng_limits.py`, `test_intake_file_report.py`, `test_slotbot_multiturn_live.py` — **179 passed, 1 skipped, 1 deselected** (실제 LLM 미사용). 기존 저장된 결과→초안 인계, 구독 권한 경계·만료·갱신, 파일 명세→최종 리포트까지 통과. 임시 DB 종료 및 삭제 확인.
- 변경 Python 3개 파일 Ruff 및 `git diff --check` 통과. 이 수정의 실제 LLM 및 AWS 재배포 화면 검증은 아직 하지 않았다.
