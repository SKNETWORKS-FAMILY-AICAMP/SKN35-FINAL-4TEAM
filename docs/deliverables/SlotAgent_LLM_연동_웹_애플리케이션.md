# SlotAgent LLM 연동 웹 애플리케이션

12월 24일 제출본을 옮긴 것이다. [구글 드라이브 원본](https://docs.google.com/document/d/1-k_zUo1T3W3aDnMUpcMw9tZazexkt8swDLqdfmWbmgk/edit?tab=t.0)

제출 뒤 12월 26일에 SlotBot 가이드 검색에 임베딩 검색이 더해졌다([guide_hybrid.py](../../backend/src/slotagent/chatbot/guide_hybrid.py)). 아래의 검색 설명은 12월 24일 기준이다.

SK 네트웍스 Family AI 35기 : 4팀 개발된 LLM 연동 웹 애플리케이션 문서

| 산출물 단계 | 모델배포 |
|----|----|
| 제출 일자 | 2026. 12. 24. |
| 깃허브 경로 | [SKN35-FINAL-4TEAM (GitHub)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM) |
| 작성 팀원 | 고은하 |

## 1. 핵심 서비스 요구사항 충족도 평가

SlotAgent는 업무용 LLM 에이전트의 Tool·Skill·MCP 구성을 동일 조건에서 비교하는 평가 플랫폼이다. 2026. 12. 24. 원격 [dev 27ad8db7](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/commit/27ad8db7facd267dc868d4582f25e85224b70181) 기준 네 담당 영역을 대조하였다. P는 기재한 핵심 구현·검증 범위의 충족이며, 전체 운영 환경의 최종 합격을 의미하지 않는다.

| ID | 기능 요구사항 | 구현 내용 | 충족 여부(P/F) |
|----|----|----|----|
| REQ-01 | 등록·연결·실험 준비 | JSON/YAML 및 공개 GitHub 명세, Runner, 외부 API 연결. 에이전트 버전·비교 자리·후보 등록, 기존 후보 최대 2개 선택, 구조/범위 분석 및 실험 초안·예산 설정. 비공개 GitHub·전체 소스 분석은 향후 범위. | P |
| REQ-02 | 실행 엔진·인프라 | DB 작업 큐 임대·재시도·취소·복구, 자체 실행 루프, MCP stdio·풀이별 Docker 격리, API 키 분리, Trace·토큰·비용·시간 기록·재생, 4사 모델 어댑터, 도구 검색 및 외부 whole_agent 실행. 4사 실제 API 전체 검증은 별도. | P |
| REQ-03 | 평가팩·규칙/LLM 채점 | [IT 운영 70유형·350문항](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/packs/README.md)(dev 150, held 200), 동결 데이터·골든 궤적·MCP 연습 서버. 정답·과정·승인·금지 행동·종료 조건을 규칙 우선, 필요한 문항만 LLM 판정(RC-1.15, 채점기 0.6.0). 독립 검수·판정기 품질 보완은 남음. | P |
| REQ-04 | 통계 판정·실험 설계 | 사전 등록·비열등 마진·검정력·표본 수 산출, 문항 유형→문항 [2단계 대응 부트스트랩](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/backend/src/slotagent/stats/analyze.py), 다중 비교 Bonferroni 보정; 성공률 결론과 채택 판정 구분, 비용/시간 구간·회귀율·격리 제외 진단·추가 필요 유형 및 비용 산출. | P |
| REQ-05 | 결과 분석·리포트 | 후보별 성공률/비용/시간·신뢰구간·범위 내 성공률·실패 근거·월 예상 비용·위험·후속 실험을 화면 및 PDF에 표시. 결과 요약과 상세 근거, 외부 API A/B 독립 진단(내부 Trace 미확인)을 구분. | P |
| REQ-06 | SlotBot·추천 오케스트레이션 | LangGraph 멀티턴, 매뉴얼 RAG(BM25), 저장 결과 조회·표본수 계산·리포트 안내·승인 후 초안 인계 및 대화/호출/감사 이력·복구. 개선 후보 자동 재판정 및 최신 AWS 질문 품질 검증은 남음. | P |
| REQ-07 | 웹 서비스·계정·요금제 | Next.js 등록·진행·중지·결과·에이전트 관리, Google/Naver/GitHub 소셜 로그인, 가입·동의·탈퇴, Free/Plus 권한, Runner 구독 제한, 토스 테스트 결제(30일). 실제 결제·자동갱신·환불은 미구현 또는 검증 전. | P |
| REQ-08 | 오답 위험 예측(별도 연구) | 사전 실험 실행 기록 전처리, 기준/로지스틱 회귀/LightGBM 비교·모델 저장. [최종 자동 라벨 평가](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/backend/ml_failure_risk/reports/%ED%95%99%EC%8A%B5%EA%B2%B0%EA%B3%BC%EC%84%9C.md) PR-AUC 0.954648, 오답 재현율 94.64%(53/56). 운영 판정·채택/기각에는 사용하지 않음. | P |

## 2. 시스템 아키텍처 연동 및 안정성 검증

Next.js 16·React 19·TypeScript → FastAPI·Python 3.12 → PostgreSQL 17(Neon, 0025 적용 후 46개 제품 테이블) → DB 큐·실행 워커·4사 LLM 어댑터·MCP/Docker → 규칙/LLM 채점·통계 → 결과·PDF·SlotBot 구조이다. AWS 배포 및 로컬 검증을 구분한다.

- 통합 연동성 (Full-Stack Data Flow)

  - 평가 기준: Next.js → FastAPI → 실험 엔진/SlotBot → PostgreSQL 간 요청·응답, 데이터 저장 및 결과의 정합성.

  - 확인 결과: 등록 → 후보·계획 → 실행 → 채점 → 통계 → 화면·PDF 연계를 검증하였다. 12/22 전체 분할 시험 5,432 passed, 21 skipped(4개 제외); [12/24 병합 뒤 관련 512개](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/docs/handoff.md)·Ruff·tsc 통과(전체 재검증 아님). 12/24 12:28 AWS 배포 기록(화면/API 점검)이 있으나 이후 최신 dev 커밋의 실제 AWS 기능 검증은 미확인.

- 에이전트 오케스트레이션 및 상태 관리 (LangGraph)

  - 평가 기준: 멀티턴 맥락 유지, 사용자별 대화 이력, 도구 호출 및 승인 기록, 중복 실행 방지.

  - 확인 결과: 규칙 처리·LLM 라우팅, 매뉴얼 BM25 및 저장 수치 조회, LangGraph 체크포인트와 sa_chat_messages/감사·승인 기록 연동을 구현하였다. 실행 오케스트레이터는 계획·승인·상태 추적 및 도구 설명 개선 초안을 지원한다. 자동 후보 재판정은 미완료이다.

- 외부 시스템 연동 및 MCP (Tool Calling)

  - 평가 기준: 파일 명세·Runner·외부 API 연결, MCP 초기화 및 도구 목록 확인, Runner 인증·서명·실행 처리의 안정성.

  - 확인 결과: Runner login → doctor → run에서 서명 영수증 12건·미전송 0건·중복 제출 0건 확인. AWS에서 연결 코드→Runner→채점→리포트 확인 기록이 있다. 외부 API는 별도 진단이며, 외부 CLI 전체 에이전트 평가와 혼동하지 않는다. 최신 dev는 기존 에이전트의 자리 선택/후보 선택 및 Runner 등록 UI를 복구하였다.

## 3. 보안 정보 및 코드 관리 평가

API 키와 사용자 데이터 보호, 인증·인가 및 외부 에이전트 실행의 안전장치를 점검한다. 기업 보안 인증을 의미하지 않는다.

- API Key 및 환경 변수 관리

  - 모델 API 키·DB 연결 정보는 .env로 분리하고 Docker 격리 환경에 키를 전달하지 않는다. 12/24 변경분 토큰·개인키 일반 패턴 검사 0건(전체 감사 아님). 등록 요청 자체의 키 패턴 사전 차단은 검토 중으로 최신 dev 반영되지 않았다.

- 접근 제어 및 코드 품질

  - 소셜 로그인·동의 및 세션, 실험/대화 사용자 소유권(타 사용자 404), Runner 1회 코드·공개키·서명 검증, 무료 3개 에이전트 및 로그인 제공자별 비교 1회 제한을 적용한다. Free Runner 등록·연결 코드·시작을 차단한다. 탈퇴 API·화면 및 사용 무료 기록 1년 보존을 구현(0025, 동의 draft-2). 테스트 결제만 지원한다.

- 실행 가드레일 및 승인 관리

  - 실행 격리·승인 대상과 쓰기 인자 일치·가짜 쓰기 및 금지 행동 판정. 최신 엔진 0.3.2는 null을 받지 않는 선택 인자의 null과 생략만 동일하게 처리(본실험 점수 유지). dev의 현재 기록 조회는 Free/Plus 모두 무기한이며, Free 완료 후 7일 결과 제한·과거 인용 답변 차단은 후속 통합 사항이다.

## 4. 예외 처리 및 서비스 완성도 확인

검색·상태·외부 연동 장애와 복구 동작, 작업 큐의 멈춘 실험 및 누적 비용 점검을 확인한다. 운영 점검 스크립트 eng_ops_check.py는 읽기 전용이며 자동 알림·관리자 화면은 아직 없다.

| 평가 시나리오 | 장애 상황 및 감지 기준 | 복구 및 Fallback 전략 작동 결과 (Senior QA 기준) |
|----|----|----|
| 가이드 검색·결과 조회 | 관련 매뉴얼이나 접근 가능한 실험 결과가 없는 경우 | 저장된 가이드·실험 근거를 우선 조회하고, 결과가 없거나 접근할 수 없으면 확인되지 않은 수치를 생성하지 않는다. 최근 실험 조회 맥락 개선은 추가 통합 검증 대상이다. |
| 상태 유실·중복 요청 | 대화 재진입, 서버 재시작, 동일 요청 재시도 또는 승인 전 실행 요청 | LangGraph 체크포인트와 DB 대화·감사 이력으로 상태를 복원하고, 사용자 승인 전 초안 생성 및 실행을 제한한다. 승인 후에도 초안 인계만 수행한다. |
| 모델/MCP/Runner 장애 | 모델 API 오류·타임아웃, MCP 초기화 실패, Runner 전송 실패 | 오류·실행 상태를 기록하고 실패/보류를 구분한다. Runner 서명된 결과와 outbox 복구·중복 제출 방지를 검증하였다. 외부 중계 5초 제한 오류는 수정 후 본실험을 재실행하였다. |

### 종합 판정: 핵심 기능 구현 완료 / 최종 배포 판정 보류

- 기술적 강점

  - 실험 설계와 진단: 동일 문항·반복·사전 기준 잠금, 성공률/비용/시간·범위·회귀율 분석 및 최대 3개 우선 확인 지점 제공. 진단은 통계/추천 판정의 입력이 아니다. 계획·재계획 및 다중 역할 sequence 구조는 일부 검증되었다.

  - [본실험(12/22~23)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/docs/experiments/main_results_20261223.md): pack 9, gpt-6.2-sol, 2개 실험, 후보당 200문항×2회(2,400시행). 도구 검색 S 78.25% vs A 93.5%, −15.2%p(97.5% 구간 −26.8~−4.8). F 93.0% vs A 93.5%, H 87.0%·D 94.0% vs A 95.0%는 성공률 판단 보류; 채택 후보 없음. H 기각은 승인 인자 불일치로 막힌 쓰기이며 실제 무승인 쓰기가 아니다.

  - 검증 근거: [12/24 독립 임시 PG 회귀](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/27ad8db7facd267dc868d4582f25e85224b70181/docs/experiments/role4_final_regression_20261224.md) 284 passed, 1 skipped, 1 deselected 및 모의 API 기반 Chrome 시나리오 9개 통과; 실제 LLM·PG 챗봇/리포트 77 passed, 1 skipped, 1 deselected(별도 기록). 최신 등록/후보 화면 PC·모바일 및 타입 검사 통과 기록은 있으나 모든 수치를 합산하거나 최신 dev 전체 시험 통과로 해석하지 않는다.

- 한계점 및 향후 개선 계획 (Technical Debt)

  - 통합·배포: 확인 기준 dev 27ad8db7. 12:28 AWS 배포 이후 최신 UI/API 동시 배포·Runner 업데이트(엔진 0.3.2) 및 실제 계정·등록·실행 검증 필요. Free 7일 결과 제한, 과거 답변 가림 및 갱신된 챗봇 품질의 통합을 마친 뒤 최종 시연한다.

  - 안정성: 챗봇 개선 별도 분기에서 144 passed, 4 deselected; 임시 DB 선별 시험 27 passed, 1 failed, 1 skipped, 1 deselected(내부 HTTP 오류), 브라우저 2건 실행 차단. test_space/dry_run, GEPA 자동 재판정, 일부 MCP 도구와 실제 4사 모델 연결 검증도 남음.

  - 평가 한계: 단일 모델·합성 고정 자료, 독립 판정기 검증 및 차기 팩 보완 필요. 사람 확인 결과 판정기만 실패 처리한 4건은 모두 정답(12/23)이나 공식 점수 유지. 번호 자료형·문항 명시 기준은 다음 팩부터 개선. LoRA/vLLM은 예정이며 판단 보류를 동등성으로 해석하지 않는다.
