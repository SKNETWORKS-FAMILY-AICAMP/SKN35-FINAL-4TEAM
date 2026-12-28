# SlotAgent 화면설계서

A/S 비교 화면 설계서를 옮긴 것이다. [구글 드라이브 원본](https://docs.google.com/spreadsheets/d/1pmGDlphpQI4FBuBsOtEDX053XtdxS2OIw2q6CsPJEUE/edit?gid=1556088432#gid=1556088432)

SlotAgent · A/S 비교 화면 설계서

기획 기준  SlotAgent 1.3  |  목업 및 구현 대조  origin/dev e6cab53  |  2026-12-10

| 화면 ID | 화면명 | 진입 조건 | 구현 상태 |
|---|---|---|---|
| SCR-01 | 에이전트 등록 | 비교 시작 | 부분 구현 |
| SCR-02 | 슬롯·후보 선택 | 에이전트와 슬롯 등록 완료 | 부분 구현 |
| SCR-03 | 실험 계획·승인 | A와 S 선택 | 부분 구현 |
| SCR-04 | 실행 진행 | 계획 승인 및 실험 ID 생성 | 화면·API 코드 확인 |
| SCR-05 | 결과·리포트 | 최종 분석과 리포트 준비 | 부분 구현 |
| SCR-06 | 시행 상세 | 결과 화면에서 과제와 회차 선택 | 부분 구현 |
| SCR-07 | 실행 실패·재시도 | SCR-04의 실행 실패 예시에서 진입 | 워커 재시도 코드 확인 · 수동 UI 설계 |
| SCR-08 | 추가 실험 계획 | SCR-05에서 판단 보류로 표시된 결과 | 부분 구현 · 결과 연동 설계 |
| SCR-09 | 실행 요청 접수 | SCR-07 재시도 또는 SCR-08 추가 실험 승인 | 기존 진행 화면 확인 · 접수 UI 설계 |
| SCR-10 | 한 장 요약 | SCR-05에서 한 장 요약 선택 | 데모 확인 · 운영 연결 확인 필요 |

## SCR-01 에이전트 등록

| 항목 | 내용 |
|---|---|
| 진입 조건 | 비교 시작 |
| 표시·입력 항목 | 구성 명세·러너·API 방식 선택 · A/S 시연은 구성 명세 · 모델·온도 · 도구 읽기/쓰기 |
| 주요 동작·이동 | 구성 검증 및 등록 → SCR-02 |
| 오류·빈 상태 | JSON 오류, 필수 필드 누락, 등록 실패 |
| 기획서 근거 | §4.1 · §8.1 |
| 구현 상태 | 부분 구현 |
| 확인 내용·차이 | 구성 JSON 등록 API/UI 확인. 상세 도구 범위·토큰 안내와 개별 단계 UI는 설계 반영. |
| dev 근거 | live-setup.tsx · POST /api/agents |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-2) |
| 기존 목업 대조 | 연결 3종은 기획 범위. A/S 시연은 구성 명세 경로 · 등록 목업의 방식 선택과 도구 확인 참고. |

## SCR-02 슬롯·후보 선택

| 항목 | 내용 |
|---|---|
| 진입 조건 | 에이전트와 슬롯 등록 완료 |
| 표시·입력 항목 | GitHub 조회 · A 전체 노출 · S BM25 · top_k · 항상 노출 도구 · 공통 모델/프롬프트 |
| 주요 동작·이동 | 계획 보기 → SCR-03 |
| 오류·빈 상태 | 후보 부족, 목록 조회 실패, 필수 도구 범위 부족 |
| 기획서 근거 | §4.1 · §5.1 · §11.2 |
| 구현 상태 | 부분 구현 |
| 확인 내용·차이 | 후보 등록·목록 및 BM25 엔진 확인. A/S 전용 선택 카드와 범위 안내는 설계 반영. |
| dev 근거 | live-setup.tsx · engine/tool_search.py |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-38) |
| 기존 목업 대조 | 후보 선택 목업의 카드 구조를 참고. A 전체 노출·S BM25의 의미는 기획서 기준. |

## SCR-03 실험 계획·승인

| 항목 | 내용 |
|---|---|
| 진입 조건 | A와 S 선택 |
| 표시·입력 항목 | IT 운영 v0.3 held · 150문항 × 2회 × 2후보 = 모델당 600시행 · 비열등성 한계 · 비용/시간 · 가드레일 · 설정 잠금 |
| 주요 동작·이동 | 승인 후 실행 → SCR-04 |
| 오류·빈 상태 | 한도 초과, 계획 실패, 승인 전 설정 변경 |
| 기획서 근거 | §4.1 · §5.7 · §11.2–11.3 |
| 구현 상태 | 부분 구현 |
| 확인 내용·차이 | 계획 제안·실험 생성·실행 및 잠금 코드 확인. 비용 범위·재승인 UI는 동작 검증 필요. |
| dev 근거 | live-setup.tsx · POST /api/experiments/plan-proposal · engine/lock.py |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-76) |
| 기존 목업 대조 | 시험 계획 목업의 입력·요약 구성을 참고. held v0.3 수량은 dev 기준. |

## SCR-04 실행 진행

| 항목 | 내용 |
|---|---|
| 진입 조건 | 계획 승인 및 실험 ID 생성 |
| 표시·입력 항목 | 대기·실행·채점·분석 · 후보별 진행 · 완료/실패 건수 · 최근 이벤트 |
| 주요 동작·이동 | 중지 요청 · 분석 완료 후 결과 보기 → SCR-05 · 실행 실패 예시 → SCR-07 |
| 오류·빈 상태 | 상태 조회 실패, 시행 오류/재시도, 중지됨 |
| 기획서 근거 | §4.1 · §5.8 |
| 구현 상태 | 화면·API 코드 확인 |
| 확인 내용·차이 | 실행·중지·상태 폴링 연결 확인. 상세 단계 이벤트와 복구 연동은 검증 필요. |
| dev 근거 | live-run.tsx · /api/experiments/{id}/run, /status, /stop |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-114) |
| 기존 목업 대조 | 시험 진행 목업과 실제 상태 조회 UI 확인. 수동 재시도는 별도 설계. |

## SCR-05 결과·리포트

| 항목 | 내용 |
|---|---|
| 진입 조건 | 최종 분석과 리포트 준비 |
| 표시·입력 항목 | 판단 보류 예시 · 성공률 Δ(S−A) 및 95% CI · 비용 · p50/p90 · 월 비용 가정 · 가드레일 |
| 주요 동작·이동 | 한 장 요약 → SCR-10 · 갈린 과제 → SCR-06 · 판단 보류 시 추가 실험 계획 → SCR-08 · PDF 다운로드 |
| 오류·빈 상태 | 결과 미준비, 비용 추정 불가, 리포트 조회 실패 |
| 기획서 근거 | §4 · §5.2 · §5.7 |
| 구현 상태 | 부분 구현 |
| 확인 내용·차이 | 최종 결과·통합 리포트 조회와 PDF 링크 확인. 보류 시 추가 표본과 상세 이동은 연동 확인 필요. |
| dev 근거 | live-result.tsx · GET /api/reports/{id} 및 /pdf · stats/analyze.py |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-152) |
| 기존 목업 대조 | 결과 목업의 판정·지표·후보 비교 참고. 예시 판정은 판단 보류. |

## SCR-06 시행 상세

| 항목 | 내용 |
|---|---|
| 진입 조건 | 결과 화면에서 과제와 회차 선택 |
| 표시·입력 항목 | 과제 ID·회차 · A/S 성공 여부 · 첫 실패 · 도구 호출 순서/시간 · SlotBot 실행 근거 |
| 주요 동작·이동 | 결과로 돌아가기 → SCR-05 · SlotBot에 근거 질문 |
| 오류·빈 상태 | 추적 기록 없음, 권한 없음, 챗봇 답변 준비 중 |
| 기획서 근거 | §4 · §5.2–5.4 |
| 구현 상태 | 부분 구현 |
| 확인 내용·차이 | SlotBot에서 인용 시행과 단계 조회 확인. 갈린 과제의 독립 A/S 상세 화면은 설계 반영. |
| dev 근거 | result-chat.tsx · chatbot/results.py · POST /api/chat/experiments/{id}/questions |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=1-190) |
| 기존 목업 대조 | 상세 결과 목업 및 SlotBot 근거 조회 참고. A/S 시행 나란히 보기는 설계. |

## SCR-07 실행 실패·재시도

| 항목 | 내용 |
|---|---|
| 진입 조건 | SCR-04의 실행 실패 예시에서 진입 |
| 표시·입력 항목 | 실험 ID · 실패 시행 수 · 일시적 오류 · 완료 결과 보존 · 재시도 가능 여부 |
| 주요 동작·이동 | 실패 시행 재시도 → SCR-09 · 실행 진행으로 돌아가기 → SCR-04 |
| 오류·빈 상태 | 영구 오류면 재시도 비활성, 재요청 시 중복 접수 방지 |
| 기획서 근거 | §5.8 · §8.2 |
| 구현 상태 | 워커 재시도 코드 확인 · 수동 UI 설계 |
| 확인 내용·차이 | 자동 재시도 코드 기준. 기존 실험의 실패 시행을 대상으로 하는 수동 버튼과 접수 API는 설계 단계. |
| dev 근거 | live-run.tsx · workers/eng_main.py |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=5-2) |
| 기존 목업 대조 | 워커 자동 재시도 코드 확인. 실패 시행 수동 접수는 설계. |

## SCR-08 추가 실험 계획

| 항목 | 내용 |
|---|---|
| 진입 조건 | SCR-05에서 판단 보류로 표시된 결과 |
| 표시·입력 항목 | 원 실험 ID · 보류 사유 · 추가 과제 수 · 예상 비용/시간 · A/S 조건 · 새 실험 계획 |
| 주요 동작·이동 | 계획 승인 후 실행 → SCR-09 · 결과로 돌아가기 → SCR-05 |
| 오류·빈 상태 | 추정 불가, 예산 초과, 추가 과제 부족 시 승인 비활성 |
| 기획서 근거 | §4 · §5.7 · §11.3 |
| 구현 상태 | 부분 구현 · 결과 연동 설계 |
| 확인 내용·차이 | 계획·실행과 표본 계산 코드는 확인. 보류 결과에서 추가 표본을 계획으로 넘기는 연결은 설계 단계. |
| dev 근거 | stats/sample_size.py · live-setup.tsx · live-result.tsx |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=5-26) |
| 기존 목업 대조 | 표본·계획 코드 확인. 보류 결과와 새 실험 계획 연결은 설계. |

## SCR-09 실행 요청 접수

| 항목 | 내용 |
|---|---|
| 진입 조건 | SCR-07 재시도 또는 SCR-08 추가 실험 승인 |
| 표시·입력 항목 | 대기 상태 · 요청 유형별 대상 · 진행 화면 이동 |
| 주요 동작·이동 | 진행 상황 보기 → SCR-04 |
| 오류·빈 상태 | 접수 실패 시 기존 화면에서 오류 표시, 재요청 시 중복 방지 |
| 기획서 근거 | §4.1 · §8.2 |
| 구현 상태 | 기존 진행 화면 확인 · 접수 UI 설계 |
| 확인 내용·차이 | 기존 상태 조회 UI는 확인. 수동 재시도와 추가 실험에서 공통으로 사용하는 접수 화면은 설계 단계. |
| dev 근거 | live-run.tsx · api/eng_experiments.py |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=5-50) |
| 기존 목업 대조 | 진행 조회를 재사용하는 공통 접수 상태 · 목업 확장. |

## SCR-10 한 장 요약

| 항목 | 내용 |
|---|---|
| 진입 조건 | SCR-05에서 한 장 요약 선택 |
| 표시·입력 항목 | 판정 · 95% CI · 월 비용 가정 · 위험 · 평가팩과 모델 버전 · 실험/분석 ID |
| 주요 동작·이동 | 결과로 돌아가기 → SCR-05 |
| 오류·빈 상태 | 리포트 미준비 시 요약 열기 비활성 |
| 기획서 근거 | §2 · §4 · §5.7 |
| 구현 상태 | 데모 확인 · 운영 연결 확인 필요 |
| 확인 내용·차이 | 기존 데모의 한 장 요약 및 예시 인쇄 확인. 실제 통합 리포트 운영 연동은 추가 확인 필요. |
| dev 근거 | slotagent-app.tsx · live-result.tsx |
| Figma | [프레임 열기](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq?node-id=8-2) |
| 기존 목업 대조 | 한 장 요약 목업과 데모 인쇄 확인. 실제 통합 PDF는 결과 화면의 별도 경로. |

## 참고 자료

- [Figma 전체](https://www.figma.com/design/mqmXEqnmTQgxgNw5jDhrkq)
- [기획서](https://docs.google.com/document/d/1NxYbYJlucGFzSc02ndIz3QZ_rXUDc3rjD433ucStvgM/edit)
- [기존 목업 · 한 장 요약](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/e6cab53c00ef2f5ec50d879c31db1c5a104978b0/docs/images/ui_summary.png)
- [기존 데모 안내](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/e6cab53c00ef2f5ec50d879c31db1c5a104978b0/frontend/README.md)
- [후보 선택 목업](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/e6cab53c00ef2f5ec50d879c31db1c5a104978b0/docs/images/ui_candidates.png)
- [시험 계획 목업](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/e6cab53c00ef2f5ec50d879c31db1c5a104978b0/docs/images/ui_plan.png)
- [결과 목업](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/e6cab53c00ef2f5ec50d879c31db1c5a104978b0/docs/images/ui_result.png)
