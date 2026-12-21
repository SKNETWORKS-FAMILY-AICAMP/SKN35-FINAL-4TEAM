# SlotAgent 사용자 매뉴얼 검토 기록 — 2026-12-20

- 사용자 공개 가이드: `docs/chatbot/user-guide/slotagent_user_manual.md`
- 근거 기준: 원격 `dev` 및 `galaxy`가 모두 `5058a54c`, 로컬 `galaxy` 동일한 상태에서 확인. 작업 브랜치 `verify/slotbot-guide-rag-1220`.
- 문서 상태: 0.1 검토용 초안. 팀원 검토 및 실제 배포 화면 확인 전 정식 배포 가이드로 단정하지 않는다.
- RAG 권장 인덱싱 범위: `docs/chatbot/user-guide/` 내 리뷰가 완료된 공개 매뉴얼만 명시적 허용 목록으로 입력. 이 검토 문서, 개발 인계 문서, 운영 자료, 전체 평가팩, 채점기 원문, 비공개 문항·골든 자료·시행 원문, 인증정보는 인덱싱하지 않는다. 기존 설계서의 전체 `packs/it_ops/*` 코퍼스는 공개 범위 확인 전 사용하지 않는다.
- RAG 연결 시 매뉴얼의 '가이드 RAG 개발 중' 상태를 실제 기능 배포 범위에 맞춰 갱신하고, 최종 문서 버전·커밋을 인용 출처에 포함한다.

## 문서별 근거 및 검토 요청

| 매뉴얼 범위 | 구현 대조 근거(개발자용 경로) | 팀 검토 |
|---|---|---|
| 서비스 목적, 준비 및 파일명세 | `frontend/src/features/slotagent/components/registration.tsx`, `live-setup.tsx`, `frontend/public/examples/agent-spec.json`, `agent-spec.yaml`, `backend/src/slotagent/intake/service.py`, `docs/experiments/role4_file_spec_validation_20261217.md` | ④: 화면/지원 가능한 도구 설명 |
| Runner | `runner/EXECUTION.md`, `docs/experiments/role4_runner_b_remote_mcp_handoff_20261219.md` | ④·①: 설치·실행·권한 범위, 원격 MCP 제약 |
| 외부 API | `frontend/src/app/api-diagnostics/compare/page.tsx`, `backend/src/slotagent/api/external_diagnostics.py`, `docs/experiments/role4_api_reference_comparison_20261220.md` | ④: 사용자 직접 질문, 운영자 지정 API, 참고용 별도 JSON |
| 정식 실험 | `frontend/src/features/slotagent/components/live-setup.tsx`, `live-run.tsx` | ①·③: 실행·중단, 계획, 반복/예산 |
| 평가 및 판정 | `backend/src/slotagent/stats/analyze.py`, `docs/experiments/role4_report_build_final_20261219.md` | ②·③: 자료 환경, 성공률 산출, 보류, 기준 및 통계 용어 |
| 리포트 | `frontend/src/features/slotagent/components/live-result.tsx`, `docs/experiments/role4_report_build_final_20261219.md` | ②·③·④: 확인된 근거와 진단 제안 구분, 평가 전제, 고객 자료 정책 |
| SlotBot | `docs/chatbot/slotbot_upgrade_design_1214.md`, `backend/src/slotagent/chatbot/router.py`, `frontend/src/features/slotagent/components/chat-panel.tsx`, `pilot-chat.tsx` | ④: 멀티턴, 승인 뒤 초안, 가이드 RAG 미연결 상태 |

실제 고객 자료의 성공률·확정 실패·보류 표시 및 외부 모델 중계 OFF 순위 제외 정책은 전체 화면의 최신 구현 완료로 선언하지 않는다. 매뉴얼에는 데이터 해석의 제한과 정식 API 참고용 비교 제외를 기재하고 상세 운영 계약은 담당자 확인 대상으로 남긴다.
