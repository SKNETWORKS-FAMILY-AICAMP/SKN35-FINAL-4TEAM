# 정식 외부 에이전트 평가 정책 점검 (2026-12-24)

## 기준
- GitHub 원격 galaxy `3219bba961701509c870ed33ec1fca09a4e8c3d4`, dev `465e175dd280cbf5213aef8f7ea4742c45ed6ebf`; 양쪽 그대로 유지 확인. 별도 로컬 검증 브랜치 `verify/external-agent-final-1224`.
- 12/22 태민 답변(result_display_policy_reply_1222.md): 외부 CLI는 container_used, relay_used, leak_check_clean 모두 확인할 때 통계 포함. 예외: container/leak 확인, relay=false, agent_error/timeout은 실패로 포함. 엔진 제외 금지. 미확인 짝 제외 이유 및 건수 표시. 챗봇/리포트는 저장된 exclusions.by_reason.isolation_unverified를 사용해야 함.

## 발견 사항
- **P0: Plus 전용 접근 제한 누락.** 실제 로그인 세션, 임시 DB에 대해 Free / Plus / 만료 후 Free 각각 외부 CLI 후보 등록과 기존 외부 CLI를 포함한 실험 실행 시작 HTTP 200. 다른 회사의 공유 동의된 agent_version 조회 및 후보 등록도 세 상태 모두 200. 미로그인 CLI 등록 401, 미동의 타사 후보 등록 404 및 목록 제외. 큐만 생성, 실제 노동자 실행/유료 모델 호출 없음. 이 테스트의 PASS는 현재 버그 재현 성공이지 기획 정책 통과가 아님.
- `eng_limits.check_run`은 Runner와 무료 잔여 비교 횟수만 검사하고 whole_agent의 외부 CLI/타사 공유 후보 여부를 검사하지 않음. 후보 등록/API 목록/초안·실행/결과 접근 경로 각각 정책 확정 및 공통 서버 가드 필요. 본인 엔진 비교와 외부 API 참고 비교는 분리.
- 프런트 사용자 전용 회사간 비교/Plus 제한 진입 화면은 확인되지 않음. generic 후보 JSON 입력과 결과 화면 존재. 전용 UI는 별개 개발 필요.
- 통계 기존 회귀: 격리 미확인 B 3쌍 제외, C 0쌍, 모델 미호출 agent_error 1건 실패로 포함, 엔진 제외 없음, whole agent wall time 확인.
- 화면/PDF: 격리 기록 미확인 메시지 및 제외 수 표시, 제한된 원시 성공률/문항별 정답 집계 숨김. 통계 기반 비교표는 별도로 제공. `reports/__init__.py`는 근거 텍스트에 `_read_pair`와 Counter로 제외 건수를 재계산함(12/22 저장 통계 사용 합의와 구조적 불일치). 챗봇은 저장된 exclusions 읽음.
- 일반 무료 결과 열람 7일 제한 테스트 통과. 외부 평가 결과의 구독 만료 직후 차단 여부는 별도로 명시적 제품 결정 필요.

## 검증 기록
- 백엔드 회귀 157개: 156 passed, 1 failed (205.34s). 신규 리포트 테스트가 모든 evidence에 comparison_id가 있다고 잘못 가정한 KeyError; test fixture 수정 후 별도 재실행 중. 기존 통계·외부 실행/요약·리포트 회귀 및 접근 재현 3건 통과.
- PDF 렌더러: 6 passed. 결과 화면 Playwright desktop/mobile: 6 passed (normal/customer/isolation), API mock. TypeScript/Ruff 통과.
- 테스트는 임시 PostgreSQL, fake CLI/격리 및 모델 모의 환경. 실제 AWS, 운영 DB, 유료 LLM 미사용. 제품 코드 변경/커밋/푸시 하지 않음.

- Targeted rerun after fixing the evidence selector: BLOCKED before test execution; disposable PostgreSQL initdb exceeded 120 seconds. No product failure inferred from this timeout. Full backend regression is not yet green.

## 접근 제한 구현 및 재검증 (후속 작업)
- 원격 galaxy를 GitHub에서 다시 조회: 3219bba9와 동일. dev 또는 galaxy에 push하지 않음.
- 공개 로그인 모드에서 현재 유효한 Plus 구독만 외부 CLI와 타인 소유 whole_agent 평가 허용. 후보 등록, plan-proposal, create draft, frozen snapshot 기반 run 및 resume에서 403 subscription_required. 비공유 타인 버전은 기존 404 유지. 비교 대상 목록에서 무료 회원에게 타인 버전을 숨기고 자기 소유 버전은 유지.
- 후보 목록에는 외부 평가 후보에만 선택적 requires_subscription=true 표시. API 계약 및 생성 타입 동기화. /live 전체 에이전트 비교 슬롯에 비교 대상 선택, Plus 전용 안내와 저장 후보·CLI JSON 선택 차단. /pricing에 Plus 기능 명시. 기존 결과 열람 7일 규칙, 내부 no-login 관리 모드, API A/B 진단, DB 및 평가·통계 로직 유지.
- 임시 실제 PostgreSQL HTTP 회귀 19개: 최초 15 pass / 4 fail. 신규 3개 테스트 fixture의 plan settings 누락 및 기존 1개 테스트의 로컬 tokenizer cache 경로 문제 수정 후 4개 재실행 전부 통과(24.61s). 19개 모두 각각 통과, 동일 실행의 전체 green은 아님. 신규 테스트에서 Plus/Free/만료, 공유·비공유·본인 에이전트 조회/등록, 설계·초안·실행 및 무료 재개 차단 확인. 일반 A/B 진단, Runner, 일반 Free 비교 횟수, 결과 보관·소유권 회귀 통과.
- Playwright desktop/mobile: 신규 권한 6건 + 결과 화면 및 기존 후보 개선 8건, 실행 항목 14건 모두 ok. 테스트 종료 후 개발 서버 정리 지연으로 실행 세션을 중단(exit 1), 전체 runner 종료 코드는 정상으로 판정하지 않음. TypeScript, Ruff 통과.
- AWS 실배포/라이브 LLM·운영 DB 사용하지 않음. 과거 별도 리포트·챗봇 통합 테스트 1건은 본 구현 범위에서 재검증하지 않았음.

## 최종 재검증 및 galaxy 반영 전 확인 (12/24 KST)
- 확대 백엔드 회귀: 315 selected / 1 live LLM deselected. 첫 실행 313 passed, 2 failed (194.75s).
- 재개 API의 외부 트랜잭션 중첩이 기존 engine resume의 idle connection 조건과 충돌해 route의 추가 transaction만 제거. 소유권/현재 구독 권한 확인 유지. 변경 영향 범위(신규 권한, 기존 eng_api 및 eng_limits) 42 passed (80.27s).
- 외부 격리 리포트·챗봇 통합 1건: 테스트의 표시 문자열을 실제 리포트/챗봇 문구와 맞춤. 최종 1 passed (11.47s). 저장 격리 제외 3개 시행 쌍, 비교 통계/리포트/챗봇 일치, 결과 JSON 및 PDF 조회, 만료 후 기존 신규 결과 열람 유지 확인. 단일 전체 실행 결과가 아닌 영향 범위 재검증을 합산해 315개 모두 통과 확인.
- 확장 PC/모바일 Playwright 34 passed (1.4m, Playwright exit 0): 외부 정식 평가 권한, 요금제, Runner, API 진단, 후보 등록/자동 후보, 결과 화면. 테스트 이후 Next 정리 wrapper timeout 발생(테스트 자체는 정상 종료); 생성된 설정 파일은 원복. 기존 운영 서버/DB/Live LLM 미사용.
- 최종 TypeScript/Ruff 및 git diff --check 통과. DB 스키마, 채점/통계 로직, 기존 결과 보존 정책 미변경. 이전에 확인한 리포트 제외 건수 재계산 방식 통일은 별도 후속 과제.
- 반영 직전 원격: galaxy 3219bba9, dev 465e175d. galaxy만 반영 대상으로 지정.
