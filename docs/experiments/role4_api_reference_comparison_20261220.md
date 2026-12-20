# API A/B 참고용 비교 — 2026-12-20

## 합의 범위

- 사용자 입력 질문(최대 5개)을 두 API에 동일하게 보내고 답변, 호출 경과 시간, HTTP 상태 및 오류를 문항별로 나란히 표시한다.
- 정식 평가팩, 실행 큐, 채점, 통계, 순위, 승자, 교체 권고, 정식 Report Build에는 연결하지 않는다. 별도 JSON 다운로드만 제공한다.
- 조회 또는 테스트용 API 사용 확인이 필요하다. SlotAgent는 외부 에이전트의 실제 쓰기 행동을 강제로 통제하지 못한다.
- 기존 단일 API 기본 진단과 HTTPS 검증을 재사용한다. A/B는 운영자가 서버 환경변수로 각각 지정하는 방식이며 임의 URL·인증키 입력 또는 영구 저장을 제공하지 않는다. 공개 멀티테넌트 서비스용 보안 계약은 별도 검토 대상이다.

## 실행

- 화면: `/api-diagnostics/compare` (기존 `/api-diagnostics`에서 진입)
- API: `POST /api/diagnostics/external/compare` 요청 예: `{"questions":["최근 배포 상태를 알려줘"],"read_only_confirmed":true}`
- 후보 A 설정: 기존 `SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT`, `SLOTAGENT_BASIC_DIAGNOSTIC_KEY`, `SLOTAGENT_BASIC_DIAGNOSTIC_MODE`.
- 후보 B 설정: `SLOTAGENT_BASIC_DIAGNOSTIC_B_ENDPOINT`, `SLOTAGENT_BASIC_DIAGNOSTIC_B_KEY`, `SLOTAGENT_BASIC_DIAGNOSTIC_B_MODE`.
- 두 설정을 먼저 검증하고 호출한다. 한 후보가 인증/보안 실패로 중단되면 이후 문항은 미실행으로 표시하고 다른 후보는 독립적으로 처리한다. HTTPS 호출 수는 기존 단일 진단과 동일한 프로세스 단위 제한(1분 10건)을 공유한다. 내부 Trace, 비용, 정답 정확성은 측정하지 않는다.
- 실제 고객·유료 API 대신 `backend/tests/external_api_v1_fixture.py`의 `/v1/agent`, `/v1/agent/variant` 경로를 이용하는 격리 테스트가 기본이다. 프론트엔드의 `config/playwright.external-diagnostics.config.ts`가 두 경로를 지정한다.

## 검증 절차

- 기준 `551f53a7` (12/20 원격 dev 확인, galaxy `ea0c43d1`의 후속 커밋).
- 백엔드: `pytest -o addopts='' tests/test_external_api_compare.py tests/test_external_diagnostics.py tests/test_external_probe.py tests/test_external_https.py -q` — 77 passed (21.77s).
- 변경 Python 파일 Ruff 검사 및 프론트엔드 `tsc --noEmit --incremental false` 통과. import 정렬 수정 후 A/B 백엔드 7건 재실행도 통과(7.74s).
- Playwright: 데스크톱/모바일 각 5개 시나리오의 성공 결과를 여러 실행에서 확인했다. 최초 단일 등록 화면은 초기 hydration 이전 클릭으로, A/B 화면은 링크 전환 전 이전 질문란 입력으로 실패했다. 등록 진입 대기·비교 페이지 URL 확인·질문 입력 준비 상태를 보완한 뒤 기존 등록 시나리오 2건 및 A/B 실제 HTTP 시나리오 2건 재실행 통과(나머지 6건은 최초 실행 통과). A/B 데스크톱 8.7s / 모바일 2.3s, 별도 JSON 다운로드와 가로 스크롤 여부 검증 포함. 모든 테스트의 `ok` 출력 뒤 기존 환경의 웹서버 teardown 지연으로 중단했으므로 단일 전체 실행 종료코드 0을 주장하지 않는다.
- 프로덕션 `npm run build` 종료코드 0, Next.js 16.4.6 컴파일/TypeScript/정적 페이지 생성 성공. `/api-diagnostics/compare` 경로 생성 확인. 전체 저장소 회귀나 실제 외부 고객 API 호출 검증은 수행하지 않았다.
