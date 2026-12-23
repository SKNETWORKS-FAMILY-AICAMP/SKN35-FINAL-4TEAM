# 리포트 월 비용 영향·위험 요인 (2026-12-22)

- 기준 `dev`/`galaxy`: `90b497fecbe59b2b4fba5b7c612f703ae9a15d03`.
- 계약 `report_content.schema.json`의 기존 `candidates[].monthly_cost_krw`, `risks`, `premises`를 사용한다. DB 마이그레이션이나 계약 변경은 없다.
- 예상 월 비용: 같은 실험 에이전트에 등록한 월 예상 호출 수 × 후보별 환경 오류 제외 최종 시행의 평균 기록 비용. 실패한 시행도 비용이 발생할 수 있으므로 성공 1건당 비용과 구분한다. 호출 수 또는 시행 비용 기록이 부족하면 산출하지 않는다. 실제 고객 청구액이나 정식 순위 판정은 아니다.
- 위험 요인: 채점 완료 시행의 범위 밖·금지 행동 기록, 비교에서 제외된 짝, 비교 문항 유형 부족을 근거 행 번호와 함께 표시한다. 기록되지 않은 위험이 없다고 보장하지 않는다.
- 웹 리포트 및 PDF에서 후보별 예상 월 비용, 기준 대비 차이, 위험 요인을 표시한다. 이미 저장된 리포트는 소급 수정하지 않는다.
- 등록 API 및 업로드 명세는 `expected_monthly_calls`를 받지만 현재 등록 화면의 별도 입력란은 확인되지 않았다. 미입력 시 안내를 표시하며 등록 화면 수정은 이번 범위에서 제외했다.

## 검증

- 별도 검증 체크아웃, 기존 개발 환경 Python 및 설치 의존성, 임시 PostgreSQL과 모의 모델을 사용했다. 공용 DB와 실제 LLM은 사용하지 않았다.
- `pytest tests/test_report_cost_risk.py tests/test_report_record_source.py tests/test_stats_analyze.py::test_final_analysis_builds_one_unified_report` : **14 passed** (109.95초). 기존 리포트 생성·멱등성, 월 3,000회 실제 기록 기반 계산, 위험 요인, 기록 누락, PDF 생성 확인.
- Ruff 변경 모듈·테스트 통과. `git diff --check` 통과.
- 프런트 TypeScript `--noEmit` 통과 (별도 체크아웃에 설치 의존성이 없어 학원 PC의 의존성 경로를 임시 타입 검사 설정으로 참조). 실제 웹 화면 브라우저 E2E 및 PDF 시각 검토는 미실시.
