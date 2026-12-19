# 역할 ④ 리포트 조립 1차 (12/18)

## 플랫폼 리포트

- `reports.build()`가 실험의 고정된 `config_snapshot.mcp_servers[].transport`와 시행 `record_source`를 조회해 `premises`에 평가 환경을 표시합니다.
- 플랫폼 stdio는 연습용 서버 기준, HTTP 포함은 고정 자료 아님, 고객 stdio/정보 부족은 자료 고정 여부 확인 필요로 구분합니다. G0 조건 한계와 가상 쓰기 한계도 표시합니다.
- 기존 `report_content` 계약, DB 스키마, 통계 판정은 변경하지 않습니다. 기존 화면과 PDF가 `premises`를 사용합니다. 이미 생성된 저장 리포트는 변경하지 않습니다.

## 고객 도구 평가(C) 로컬 조립

`scripts/eng_agent_connect.py --pack ... --out results.jsonl`이 만든 파일을 backend Python 환경에서 요약합니다.

```powershell
$env:PYTHONPATH = 'backend/src'
python -m slotagent.reports.local_customer results.jsonl
```

후보·팩 hash·환경별 통과/실패/환경 오류/미판정 건수를 분리합니다. 원본 답변, 정답 조건, 도구 결과를 요약에 넣지 않으며 중복 문항/반복을 거절합니다. 통계적 교체 판정이나 정식 PDF는 생성하지 않습니다.

## 팀 합의가 필요한 연결

최신 dev `bd755c0`의 C는 로컬 게이트웨이 JSONL 경로이고 DB의 분석/비교/리포트 행이 만들어지지 않습니다. 정식 `build(conn, analysis_id, kind)`에 연결하려면 고객 팩 및 시행 저장 경로(소유자·권한·정답 비노출 포함), 규칙 채점과 최종 채점의 구분, 그리고 비교 없는 실행의 리포트 계약을 먼저 확정해야 합니다. 고객 결과에 가상의 분석 ID나 비교 ID·통계 판정을 붙이지 않았습니다.

## 검증

- `test_report_evaluation_environment.py`, `test_report_record_source.py`: 13건 통과 (환경·G0 문구, 기존 계약 검증, PDF 출력, 실제 로컬 고객 MCP 결과 소비 포함).
- 위 13건 + `test_stats_analyze.py::test_final_analysis_builds_one_unified_report`: 총 14건 통과 (임시 DB에서 기존 리포트 생성 및 재생성 회귀 포함).
- `git diff --check` 통과. Ruff 실행 파일은 기존 검증 환경에 없어 정적 린트는 미검증입니다.
