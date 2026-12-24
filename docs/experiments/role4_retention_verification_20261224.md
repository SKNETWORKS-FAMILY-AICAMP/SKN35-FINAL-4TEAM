# 조회 기간 제한 해제 검증 (2026-12-24 KST)

- 작업 브랜치: `verify/role4-final-polish-1224`, 기준 `c6b565b939c2f9e78a9cff15691155a60e36e174`.
- 무료 7일/구독 30일의 실험·리포트·챗봇 조회 제한을 제거. 대화 내 소유권 없는 실험 인용은 계속 가림. 등록 개수, 비교 실행 횟수, Runner 구독 제한, 세션 만료, 페이지당 조회 건수는 유지. 요금제 화면의 비교 기록 안내 수정.
- `created_at` 및 DB 스키마, 저장/감사, 평가·채점·통계·리포트 생성 로직 변경 없음. `kind` 계약 변경은 이번 단계 범위 밖.

## 검증

Python 3.12.13, pytest 9.2.0, 별도의 로컬 임시 PostgreSQL, 기존 전체 migration 적용. 운영 DB 및 실제 유료 LLM 미사용. 모의 모델로 실제 리포트/PDF 생성 후 365일 전으로 날짜를 이동한 테스트, 무료·구독·구독 만료 시 조회 허용, 타인 404, 비로그인 401(로그인 모드), 대화 이어가기·복구·중복 방지, 등록/실행 요금제 제한 검증.

- `test_eng_limits.py`, `test_eng_auth.py`, `test_chat_audit_db.py`, `test_intake_file_report.py`, `test_slotbot_router.py`, `test_slotbot_api.py`, `test_eng_api.py`, `test_intake_api_registration.py`, `test_result_chat.py`: 137개 수집. 최초 유효 실행 135 passed, 1 failed, 1 deselected (live LLM), 144.63초.
- 실패 1건: `test_slotbot_api_answers_from_saved_report_and_recovers_candidate[False]`에서 후보 설계 단계 토큰 계산용 tiktoken 데이터 다운로드 연결 오류. 기존 로컬 캐시 SHA-256과 라이브러리 기대 해시 일치 확인. 임시 테스트 실행기에서 캐시 경로를 수정하고 별도 임시 DB로 해당 케이스 재실행: **1 passed (46.75초)**. 제품 코드 추가 수정 없음.
- 합산 136개 실행 대상 통과(단일 실행 136 pass가 아니라 135 pass + 실패 1건 재시험 pass). 전체 저장소 테스트 또는 AWS 배포 검증으로 간주하지 않음.
- 첫 시도는 존재하지 않는 테스트 경로로 수집 실패(테스트 실행 없음). 이후 유효 목록으로 재실행. 모든 기동한 임시 PostgreSQL 클러스터 정상 종료 및 제거.
- 변경 범위 Ruff 및 `git diff --check` 통과. 프론트엔드는 요금제 문구 변경만 수행; frontend build 및 화면 검증 미실행.
- Commit/push/운영 배포 미실시.
