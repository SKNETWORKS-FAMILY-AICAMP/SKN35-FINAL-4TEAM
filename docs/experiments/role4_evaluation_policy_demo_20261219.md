# 역할 ④ 범위 정리 및 발표 시연 (2026-12-19)

## 범위와 보존 원칙

기준: 원격 dev/galaxy 1e543b7989c50092ddcb1955e9d0a8110dd3f0ac (동일 커밋).
태민의 12/19 공지 및 역할 ④ 승인 범위에 따라 CLI(C)는 기존 명령어 실행·채점·파일 출력으로 별도 시연한다. 발표 전 등록·DB·정식 리포트 연동을 추가하지 않는다. 서비스 연동은 향후 확장이다.

- 로컬 478bcd1c의 CLI 집계·PDF·시연 스크립트·관련 테스트 변경은 본 반영에서 제외한다. 원본 커밋과 브랜치는 보존한다.
- 기존 dev에 포함된 CLI 실행기, 게이트웨이, 로컬 요약 및 테스트는 그대로 유지한다.
- 역할 ④의 File Spec, Runner(B), 외부 API·진단, 정식 Report Build 및 결과 챗봇의 제품 코드는 변경하지 않는다.
- 478bcd1c의 독립 Runner 합성 시연 테스트만 선별 반영한다. P-18 멀티 에이전트 역할 입력 UI는 별도 검토로 남기며 구현하지 않는다.

## 실제 고객 자료 평가 정책: 팀 협의 필요

고객 실제 자료의 성공률 미표시(확정 실패·보류 건수만 표시), 모델 중계 OFF 외부 에이전트 순위 제외는 팀 합의 방향이다. CLI는 태민의 기존 별도 실행 범위이며 역할 ④가 신규 연결하거나 판정 기준을 추가하지 않는다. B의 정식 플랫폼 적용은 아래 계약 이후 진행한다. 기존 연습 자료 채점·통계는 그대로 유지한다.

| 협의 담당(제안) | 결정해야 할 계약 |
|---|---|
| ① 태민 + ④ 은하 | 실험 잠금 시 자료 출처/동결 여부(연습·고객·미확인), 모델 중계 상태 및 관찰 범위를 명시. HTTP 여부나 record_source만으로 실제 고객 자료를 추정하지 않음. |
| ② 민하 + ① 태민 | 확정 실패와 보류 조건, 근거 코드, 환경 오류·자료 변경·불충분한 관찰의 처리. 기존 Boolean 오답을 확정 실패로 일괄 해석하지 않음. |
| ③ 현주 + ① 태민 | 혼합 실험 통계, 순위 제외/별도 표시, 기존 결과의 처리 및 성공률 파생 통계 범위. |
| ④ 은하 + 팀 | 합의된 상태를 정식 API/저장 리포트/PDF/UI/챗봇에 일관되게 반영하고 회귀 검사. |

현재 B의 연결·실행 기록만으로 자료 구분이나 확정 실패/보류의 업무 의미를 확정할 수 없다. 따라서 이 변경은 고객 자료 정책 구현 완료가 아니다. 발표에는 고객 실제 자료의 성공률이나 미확정 순위표를 사용하지 않는다.

## 발표 시연: B Runner 합성 연습 실험

1. 등록/실험 시작 → Runner 임대/서명 제출 → 채점·통계 → 정식 Report Build/PDF → 동일 리포트 ID 결과 챗봇 흐름을 시연한다.
2. 합성 연습 자료와 모의 모델, 전용 임시 DB임을 명시한다. 고객 자료/실제 후보 성능 비교로 해석하지 않는다.
3. GitHub·Slack·Jira 소규모 원격 MCP 검증은 연결부터 리포트까지의 호환성 확인 근거로만 설명한다. 후보 우열 및 전체 서비스 안정성의 증거가 아니다.
4. CLI(C)는 태민의 별도 명령어 시연 범위이다. CLI 정책 프로토타입 HTML/PDF는 정식 발표 자료로 사용하지 않는다.
5. 공개 전 계정·이름·실제 메시지·토큰·도구 원문·내부 상세 근거·다른 실험 목록 및 셸 기록의 노출 여부를 확인한다. 실시간 시연이 실패하면 합성 시연 사본으로 전환한다.

### 재현 명령 (저장소 루트, 기존 backend Python 환경)

```powershell
Remove-Item Env:SLOTAGENT_TEST_PG_DSN,Env:DATABASE_URL,Env:OPENAI_API_KEY,Env:ANTHROPIC_API_KEY,Env:GOOGLE_API_KEY,Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
$env:SLOTAGENT_ROLE4_DEMO_OUT = Join-Path (Get-Location) 'output/role4-runner-demo'
Push-Location backend
try { python -m pytest -o addopts='' -q tests/test_role4_presentation_demo.py } finally { Pop-Location }
Remove-Item Env:SLOTAGENT_ROLE4_DEMO_OUT -ErrorAction SilentlyContinue
```

테스트는 모의 모델과 모의 도구를 사용하고 유료 ProviderModel 호출을 차단한다. 출력 옵션을 지정하면 runner-demo-report.pdf와 JSON을 저장한다. 이는 실제 정식 API의 저장 리포트에 합성 표시를 추가한 시연 사본으로, DB의 원본 저장 리포트를 변경하지 않는다. 테스트의 후보 A/C는 후보 별칭이며 연결형 C(CLI)를 의미하지 않는다.

## 검증 기록

- 기존 기준 커밋의 정식 Report Build/Runner 검증 기록은 docs/experiments/role4_report_build_final_20261219.md에 보존한다.
- 이전 478bcd1c 혼합 범위 테스트 기록은 보존 브랜치의 문서에서 확인할 수 있으며, 본 범위의 검증 결과로 합산하지 않는다.

- 범위 조정 후 백엔드 회귀: **140 passed / 0 failed / 0 skipped** (199.36초). 기존 138개 회귀 범위와 Runner 합성 시연·플랫폼 테스트 2개를 다시 실행했다.
- 전체 백엔드 Ruff 통과. 제품 코드(backend/src, frontend, contracts, scripts) 기준 커밋 대비 차이 없음.
- 실제 업무 자료의 원격 MCP 재호출, 추가 유료 LLM 호출 및 공용 DB 변경 없이 검증했다. 프런트엔드 코드는 변경하지 않아 기존 빌드 기록을 유지하며 이번 범위에서는 프런트 빌드를 재실행하지 않았다.
