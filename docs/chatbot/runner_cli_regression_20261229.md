# CLI Runner / SlotBot 회귀 검증 — 2026-12-29 KST

## 기준 및 범위
- 최초 원격 dev: d4ac6682, galaxy: cfdbc482. 작업 도중 원격 dev·galaxy가 20c74eae로 변경되어 해당 커밋을 통합했다.
- SlotBot 공개 가이드 검색, 멀티턴 연결 맥락, 요금제 답변과 README만 변경. DB 마이그레이션, 평가 및 통계 엔진, 기존 실험 정보, 권한 집행 로직은 변경하지 않았다.
- 신규 CLI 설치/연결(실행 프로그램형)과 설정 파일형 login/doctor/run을 분리한다. 정식 에이전트 간 비교(본인 소유 포함)는 Plus 전용, 외부 API A/B 참고용 진단은 현재 서버 지정 대상이 설정된 경우 로그인 회원이 이용 가능하다.
- 20c74eae의 구체적인 파일 등록 성공, 등록 다음 단계, API 준비 정보 안내를 유지하고, 정확한 단문 절차 검색과 범위 밖 질문 가드를 복원했다.

## 기존 42턴 비교 (cfdbc482 원본 대비)
| 시나리오 | 일치 | 의도된 변경 |
|---|---:|---:|
| 플랫폼/연결 안내 | 4 | 2 |
| 파일 명세 | 0 | 6 |
| Runner | 0 | 6 |
| 외부 API | 0 | 6 |
| 실험 설계 | 6 | 0 |
| 실험 결과/리포트 | 6 | 0 |
| 요금제 | 2 | 4 |
| 합계 | 18 | 24 |

39턴의 라우트는 동일하다. 2/6 등록 다음 단계, 4/6 외부 API 비교 우위 질문, 7/6 Plus 전용 기능 요약은 이전 out_of_scope 또는 clarify에서 guide로 의도적으로 개선했다. 변경 24턴은 원본/중간/최신 원격 해시와 검색 근거, 필수·금지 표현을 테스트에 명시했다. 기존 플랫폼 일반 질문(1/4 비개발자 사용 가능 여부)의 out_of_scope 응답은 이번 연결·요금제 범위 밖이므로 변경하지 않았다.

## 최종 검증
선별 테스트 379 passed, 1 deselected (29.79s). 최종 실행에서 제외한 항목은 폐기용 로컬 PostgreSQL을 사용하는 public workflow 통합 테스트이며, 기존/공용 DB를 사용하지 않았다. 앞선 공개 흐름 테스트는 33 passed를 표시했으나 종료 처리 중 인터럽트되어 최종 수치에 포함하지 않았다.

Python 3.12, pytest -o addopts='' -q -p no:cacheprovider -k 'not postgres_public_workflow'. 테스트 파일:
- test_slotbot_cli_runner_qa.py (43 케이스: A/B/C2 검색, 연결 전환·후속 질문, 요금제 및 설치 명령)
- test_slotbot_guide.py, test_slotbot_guide_hybrid.py, test_slotbot_router.py
- test_slotbot_deployed_multiturn.py, test_slotbot_42_turn_regression.py (7개 시나리오 × 6턴)
- test_slotbot_guide_answer.py, test_slotbot_guide_phrasing.py, test_slotbot_guide_runtime.py, test_slotbot_public_workflow.py

오프라인 검색 및 모의 모델/체크포인트 중심 검증이다. AWS에 신규 유료 모델 호출을 하지 않았으며, 실제 배포의 최종 라이브 답변 검증과 push는 후속 작업이다.
