# 리포트 종합 결과 해석 설계 (2026-12-22)

기준: dev `08c14c8c`. 기존 리포트의 수치·판정에 대한 읽기 전용 설명을 추가한다.

## 입력과 출력

- 입력: `with_comparison_table`, `with_followup_evidence`를 거친 기존 리포트 표시용 content.
- 함수: `slotagent.reports.interpretation.build_result_interpretation(content)`.
- 출력: `status`, `summary`, `decision_reason`, `pairs`, `cautions`. 후보별 `pairs`에는 판정, 확인 안내, 지표별 관측 설명, 신뢰구간, 저장된 보류 사유·후속 실험 안내, 근거 비교 ID를 제공한다.
- 원본 content를 수정하지 않으며, 저장용 report_content 스키마에도 값을 추가하지 않는다. 통계 재계산, DB 접근, LLM 호출 없음.

## 해석 규칙

| 항목 | 규칙 |
| --- | --- |
| 종합 판정 | 저장된 대표 판정(adopt/conditional/hold/reject)과 headline을 사용. 여러 후보의 대표 판정을 순위 또는 승자로 해석하지 않음. |
| 후보별 결과 | 기존 비교별 판정을 유지. 성공률·성공 1건당 비용·풀이 시간 중앙값·예상 월 비용의 표시 변화량과 방향을 설명. |
| 신뢰구간 | 저장된 성공률 신뢰구간을 표기. 반올림 수치나 신뢰구간으로 새 우월성·비열등성 판정을 내리지 않음. |
| 비용·시간 | 예상 월 비용은 실제 청구액이 아님. 기록된 시간 기준을 표시하며 기준 미기록 시 명시. |
| 누락값 | 산출 불가/미기록은 0이 아님. 표시 정밀도에서 0으로 반올림된 차이는 정확히 동일하다는 뜻이 아님. |
| 판단 보류 | 성공률 comparison_id가 일치하는 기존 보류 사유 및 추가 유형/비용 기록만 사용. 추가 필요량·비용을 새로 추정하지 않음. |
| 해석 유의사항 | 실험 조건 한정, 탐색적 실험, 채점 검증 미완료, 기록된 위험 요인 등 기존 caveats/risks에 근거. |
| 표시 제한 | 현재 PDF와 같은 보수적 표시 제한 조건(HTTP MCP 포함, 고객 실행 환경, 격리 기록 미확인) 및 비교표의 명시적 제한이 있으면 새로운 비교 해석 전체 생략. HTTP 자체를 고객 실자료 판별 근거로 확정하는 것이 아니며, 정확한 구분 정책은 별도 합의 후 연동 시 확인. 제한된 내용의 headline, 개별 지표, 근거, 후속 실험 정보도 새 영역에서 노출하지 않음. |

## 4단계 웹·PDF 연동

1. 기존 조회용 리포트 content 투영 완료 후 공통 함수를 호출한다. GET /api/reports/{id}의 선택적 최상위 `interpretation` 필드로 전달하며, 저장된 content에는 삽입하지 않는다. 권한·보관 기간 검사가 끝난 후에만 생성한다.
2. 웹은 상단 요약 바로 아래, PDF는 기존 첫 장을 유지하고 상세 비교의 첫 부분에 배치한다. PDF는 조회 응답의 동일 해석 객체를 이용한다. 직접 렌더링하는 기존 호출자는 공통 함수를 이용한 후방 호환 경로를 사용한다.
3. 화면에서는 새로운 통계 계산 또는 판정 생성 없이 응답 문장을 그대로 표시한다. 기존 API 응답 예시(해석 필드 미포함)도 계약에 유효하다.

## 5단계 후속 검증

표시 제한/외부 에이전트 순위 제외 정책과 사용자 권한을 최신 dev 기준으로 재확인. 웹·PDF 실제 화면 및 페이지 레이아웃, 과거 리포트, 복수 후보, 임시 DB 통합 회귀를 검증하고 현주와 검토한다. 평가 로직, DB, 저장용 리포트 계약은 변경하지 않는다.

### 2026-12-22 검증 기록

- 저장소 계약 예시 데이터로 실제 PDF 렌더러를 실행해 A4 4페이지를 생성하고 페이지별 이미지 검토. 실제 고객 데이터가 아닌 디자인 예시임을 전제에 명시.
- 동일 예시 해석 12개 문구를 실제 PDF 렌더링과 React 정적 렌더링에서 대조해 일치 확인. PDF 재생성 바이트 일치 확인.
- 실제 DB E2E에 조회 해석 객체, PDF 출력 문구 일치, 저장 content 불변, 소유자 외 조회 차단 확인을 추가. HTTP MCP 테스트는 신규 해석 표시 제한을 확인한다.
- 실행 환경에서 Docker API 접근 및 PostgreSQL TCP/Unix 소켓 연결이 권한 제한으로 실패하여 실 DB 통합 테스트는 미완료. 공용 DB를 사용하지 않음. 사용자 터미널의 전용 임시 Docker DB 테스트 스크립트로 확인 예정.
- 실제 브라우저 화면 검증도 미완료. 웹 컴포넌트의 정적 렌더링 및 타입 검증은 4단계에서 완료.

### 1페이지 핵심 해석 보완

- 조회 전용 `interpretation.executive_summary`에 2~3개 문장을 제공하며, 웹 상단 요약과 PDF 첫 장의 종합 판정 카드에서 같은 데이터를 표시한다.
- 첫 장에는 저장된 비교값과 판정 근거, 후속 확인 사항을 요약하고 상세 해석은 2페이지에 유지한다. 여러 후보일 경우 첫 비교임을 명시하고, 제한·미기록 시 수치를 새로 추정하지 않는다.
- 예시 PDF v2: A4 4페이지 렌더링 확인. 신규·기존 관련 테스트 26개, Ruff 및 TypeScript 검사 통과. 임시 DB 통합 및 브라우저 실제 연동 검증은 여전히 대기 상태.

### 확정 디자인 최종 검증

- `test_intake_file_report.py`의 실제 임시 DB 실험을 유지한 채 선택적으로 `frontend/tests/live-report-interpretation.cjs`를 실행한다. 브라우저가 독립 로컬 Next.js 서버에 접속하고, Next.js는 같은 임시 DB에 연결된 FastAPI로 요청을 전달한다. API 응답을 모킹하지 않는다.
- 데스크톱/모바일 모두 실제 API 해석 객체와 화면 문구 일치, 핵심 해석이 상세 해석보다 앞에 표시되는지, 신규 영역 가로 넘침, PDF 다운로드를 검사한다. 스크린샷과 임시 DB 실제 PDF를 검증 출력으로 저장한다.
- `tmp/run_report_interpretation_e2e_1222.ps1` 사용자 터미널 실행용 스크립트는 전용 loopback Docker DB만 생성하고 테스트 후 제거한다. 필요 시 기존 설치된 프론트엔드 의존성을 검토 워크트리에 연결한다. 실제 검증 통과와 스크린샷 확인 후에만 검토 브랜치를 push하며 dev·Neon에는 반영하지 않는다.
- 현재 실행 환경은 Docker API 권한 제한으로 실제 통합 실행 불가. 스크립트 PowerShell 구문, Node 구문, 테스트 수집, 관련 단위 테스트 26개, Ruff 검사는 통과.


### Final verification (2026-12-22, 23:00 KST)

- PASS: native temporary PostgreSQL 16, bound only to 127.0.0.1:60748; Docker and Neon were not used. Dedicated cluster stopped and removed successfully.
- PASS: integration suite, 20 tests in 33.78 seconds. Live Next.js/FastAPI desktop (1440px) and mobile (390px) report checks passed without mocked API responses.
- Reviewed report-desktop.png, report-mobile.png and the actual temporary-db-report.pdf (4 A4 pages): page 1 executive summary, page 2 detailed interpretation, existing report sections on pages 3–4. No new report-content horizontal overflow or PDF clipping observed. Existing mobile fixed navigation remains.
- Artifacts are local verification outputs, not tracked project data. No DB schema, scoring algorithm, shared DB, dev or galaxy changes are included. Only the separate verification branch is intended for push.
