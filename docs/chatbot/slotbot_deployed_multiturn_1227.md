# SlotBot 12/27 AWS 멀티턴 검증 및 보완

## 배포 화면 검증 (수정 전)

- 2026-12-27 KST, AWS 로그인 사용자 화면. 각 시나리오 6턴, 새 대화에서 시작. 2~7번은 총 36턴 실제 질문·답변 확인, 1번은 기존 화면 6턴과 명시적 Runner 질문 2턴 확인.
- 배포 화면에서 관찰한 응답의 평가이며 배포 커밋을 별도 메타데이터로 확인한 것은 아님. 실험 실행 승인, 리포트 생성 승인 또는 비용을 수반하는 비교 실행은 수행하지 않음.
- 원격 GitHub 비교: galaxy `20b2eade` 일치, dev `329db059` (14 commits ahead, 챗봇 백엔드 변경 없음). 로컬 GitHub DNS 실패로 dev 전체 코드를 fetch하지 못함.

| 시나리오 | T1 | T2 | T3 | T4 | T5 | T6 |
|---|---|---|---|---|---|---|
| Runner | 연결 순서 | 파일 명세만 설명 | 준비사항 | login/doctor | 일반 인증 안내 | FAQ 나열, 순서 실패 |
| 파일 명세 | 세 방식 안내 | 등록 방법 | GitHub Runner 토큰으로 오분류 | YAML 지원 | Runner 혼입 | 관련 문서 없음 |
| 실험 초안 | 구성 비교 일반론 | 후보 수 설명 | 성공률 비용 일반론 | 실험 번호 요구 | 준비 화면 링크만 | 초안 조건 누락 |
| 결과 해석 | 권한 FAQ | 근거 없음 | 지표 일반론 | 통계 판정 불가 일반론 | 보류 일반론 | 실험 ID 요구 |
| 리포트 | 목록 FAQ | 후보 요구 | 실험 ID 요구 | 실험 ID 요구 | 후보 요구 | 일반 다운로드 안내 |
| 구독 | 결과 보관 차이만 | 7일 | 계산 시작점 모름 | 대화 이력 정책 설명 | 외부 평가 근거 없음 | 실험 ID 요구 |
| 의도 전환 | Runner 안내 | login/doctor | 권한 FAQ | 실험 ID 요구 | 3개 방식 재설명 | 외부 API로 잘못 복귀 |

실제 배포에서 확인한 공통 실패: 이전 가이드 주제 소실, 검색 근거가 있다는 이유로 사용자별 조회/준비 요청을 가이드로 덮어쓰기, 결과 실험 ID 미선택, 전체 실험 지시어를 후보 지시어로 처리, 구독 정책 FAQ의 범위 부족.

## 보완

- `chatbot/router.py`: 공개 연결 주제만 thread 단위로 유지, 후속 질문 재구성; 최신 완료 실험 및 결과 후속 질문 라우팅 우선, 비교 준비 조건 기억. 특정 후보를 지시하지 않은 전체 결과 요청은 후보명 강제 요구하지 않음. 통계적 유의성 요청은 바로 앞에서 조회한 지표 중심으로 처리.
- `api/chat.py`: 소유 사용자 및 최종 분석 기준으로 최근 완료 실험 ID 선택. 기존 접근권한 검사와 감사 기록 유지. 정식 외부 에이전트의 Plus 제한 및 Free/Plus 비교는 실제 정책 근거 사용.
- `guide.py`, `guide_hybrid.py`: 문서의 허용된 섹션에 정확한 맥락을 제공; 기존 의미 검색·보안 검사 유지, 문서/임베딩 아티팩트 변경 없음.
- `tests/test_slotbot_deployed_multiturn.py`: 7개 시나리오와 최근 완료 실험 선택/HTTP 권한/대화 범위 회귀 강화. 합성 reader 및 오프라인 검색으로 재현, 실제 LLM 결과 문장 품질은 재배포 후 확인 필요.

## 남은 사항

- 오프라인 라우터·가이드·통계·API 회귀: **267 passed, 3 deselected**. 변경 파일 Ruff 및 `git diff --check` 통과. 이후 실제 DB 선택 검증용 PostgreSQL 테스트 1개 추가(미실행).
- 임시 native PostgreSQL 재검증 시 `initdb`가 120초 제한을 초과하여 테스트 본문은 실행되지 않음. 운영 DB/Neon은 사용하지 않았음.
- 미등록 실험은 조건 요약 초안까지만 제공. 등록된 실제 에이전트/슬롯/평가팩/예산 선택 후 기존 흐름에서 저장하도록 안내한다. 실제 초안 저장·실행을 허위로 주장하지 않음.
- 실제 PostgreSQL 기반 결과/리포트 회귀 및 AWS 재배포 후 동일 42턴 재검증 필요. API 참고용 비교와 정식 평가를 혼동하지 않음.
- 로컬 galaxy 작업 디렉터리에 사용자 수정(frontend/tsconfig.json)이 있어 직접 병합하지 않음. 최신 dev fetch 후 깨끗한 checkout에서 검증 브랜치 변경 반영, 검증 및 원격 반영 확인 후 임시 브랜치 삭제.

## 추가 검증 (2026-12-27 KST)

- 사용자 PC의 독립 native PostgreSQL에서 수정 커밋 `febea62a` 검증: **54 passed, 1 skipped, 1 deselected (14.90s)**. 전용 loopback DB 시작 및 정상 종료·삭제 확인. 운영 DB/Neon 미사용. 실제 LLM 테스트는 포함되지 않았다.
- 원격 dev `329db059`와 galaxy `20b2eade` 확인 후 dev를 임시 브랜치에 충돌 없이 통합(`f1ab77b4`). 기존 사용자 작업 디렉터리 변경 없음.
- 통합 버전에서 챗봇 및 dev 평가 관련 선택 회귀 테스트: **323 passed, 1 skipped, 4 deselected (22.19s)**. 수정 파일 Ruff 및 diff 검사 통과. sparse checkout에 누락된 scripts 및 평가 데이터 폴더 추가 후 재검증했다.
- 통합 커밋의 실제 PostgreSQL 재검증, 원격 push, AWS 배포 확인 및 동일 42턴 실제 응답 평가는 아직 남아 있다. 로컬 회귀 통과를 실제 배포 답변 정확도로 간주하지 않는다.

## AWS 42턴 재검증 및 잔여 3건 보완 (2026-12-27 KST)

- AWS 로그인 화면에서 7개 독립 대화, 시나리오당 6턴을 같은 질문으로 재실행. 수동 판정은 통과 39, 부분 통과 1, 실패 2 (92.9%); 개선 전 10/9/23. AWS의 실행 커밋 SHA는 확인하지 못했으므로 배포 커밋 확정 근거로 사용하지 않는다. PDF는 기존 다운로드 버튼 제공까지만 검증했다.
- Runner 비교 T2: 두 가지 연결 방식만 매뉴얼에서 발췌하여 전달하고 생성 모델의 주제 혼동을 방지. 명시적인 3가지 비교는 기존 검색 흐름 유지.
- 통계 T4: 직전 지표의 저장된 통계에 기반해 유의성 판단 가능 여부를 설명. 실제 검정이나 보정 계산을 새로 수행하지 않고, 자료가 없으면 판단 불가라고 안내한다.
- 통계 T6: 보류이고 평가 유형이 1개로 저장되며 신뢰구간/표본 부족 사유가 있는 이전 분석에만 추가 유형 필요성을 안내. 저장되지 않은 문항 수·비용을 생성하지 않는다. 통계 전용 답변에서 무관한 종합 판정 및 실행 기록 없음 문구를 표시하지 않는다.
- 최신 원격 dev/galaxy `141bd4f3` 일치 확인, 별도 임시 브랜치에서 작업. 회귀 **326 passed, 1 skipped, 5 deselected**, Ruff, TypeScript (기존 설치 의존성을 참조한 noEmit), diff 검사 통과. 신규 실제 PostgreSQL API 테스트 및 Playwright 화면 테스트 추가.
- 현재 샌드박스 native PostgreSQL `initdb` 120초 시간 초과로 새 통합 테스트 실행 전 중단. Playwright는 의존성 연결 권한 제한으로 실행 전 중단. 사용자 PC의 독립 PostgreSQL 및 UI 테스트 통과 후 push/AWS 재검증 필요. 운영 DB·Neon 또는 승인 실행을 사용하지 않음.

## Answer quality follow-up (2026-12-27 KST)

- User QA identified irrelevant guide content, ambiguous Runner authentication guidance, repeated result cards, report-only display and malformed plan tables. Previous 42/42 was a core-intent/context check, not a complete answer-quality score.
- Base dev and galaxy f391b9f1 verified identical via GitHub comparison, isolated verification worktree used.
- Added concise grounded guide replies for GitHub availability and ambiguous Runner authentication (stage and error-code clarification), bounded short model answers and limited extractive fallback. Preserved public evidence, security gates and existing guide retrieval.
- Result payloads now isolate requested metrics and hold reasons without unrelated result/trial/PDF cards. Statistical interpretation remains stored-evidence only; premises remain available under expandable details. Saved report downloads are read-only. Explicit compound/overall result queries retain the full path.
- Structured plan table for React, retaining the legacy text in the payload; report-only UI hides the verdict.
- No migration, grading/statistical calculation, plan enforcement, access check, approval or executable-function contract changes.
- Offline regression: **308 passed, 3 skipped, 27 deselected** (DB fixtures and live LLM excluded); Ruff, TypeScript noEmit using installed dependency types, and diff check passed. New focused-answer tests and strengthened seven-scenario tests cover scope as well as routing.
- Actual isolated PostgreSQL attempt stopped before pytest: initdb exceeded 120 seconds in the sandbox. No operating DB/Neon used. Playwright dependencies junction creation was denied in the sandbox; new desktop/mobile UI assertions remain unexecuted. Both real DB and UI tests are release gates.
- Do not push before both gates pass. After verifying latest remote refs again, push both branches, verify deployed commit where possible, then repeat the same 42 questions. Score factual accuracy, relevance, completeness, state retention, UI formatting and read-only/approval safety per turn.


## Strict QA follow-up (2026-12-27 KST)

- Previous AWS check on the updated UI: 42 responses received, 37 pass / 4 partial / 1 fail under strict scope, factual accuracy and context criteria. Exact running deployment SHA was not independently exposed.
- GitHub connector verified both dev and galaxy at a074a48b. Local git network DNS failed; isolated worktree based on the verified commit preserves all other dirty worktrees.
- Runner connection verification now resolves the immediately preceding public Runner context (including neutral questions without demonstrative words), retrieves the doctor evidence via the existing guarded path, and distinguishes login/doctor PASS from run execution. No new commands or credential handling.
- Latest completed experiment identification returns its ID and stored first-final-analysis timestamp, not all result cards. Explicit core summary shows stored verdict/comparison metrics without trials or PDF buttons. Full overview, metric-specific, statistical, and report paths remain separate.
- History period comparison returns a direct negative answer backed by the existing public retention FAQ, including access protection for experiment-derived replies.
- Strengthened both six-turn Runner scenarios, report scope and policy tests, added focused payload and actual PostgreSQL assertions; existing owner checks, access checks, audits, approval and grading unchanged. No migration or frontend changes.
- Focused offline tests 14 passed; broader selected regression 310 passed, 3 skipped, 11 deselected (DB-dependent tests excluded); Ruff and diff check passed.
- Attempted fresh isolated native PostgreSQL, but initdb exceeded 120 seconds before pytest could start; Docker Desktop daemon was unavailable. No production DB or Neon used. Real PostgreSQL and live AWS 42-turn test remain outstanding. Do not push before the PostgreSQL gate passes.


## Runner start completeness follow-up (2026-12-27 KST)

- Prior AWS full run after 5568324a: 41/42 pass, 1 partial, 0 failed, all five earlier defects resolved. The remaining 7/T1 linking request sometimes stopped at the connection-code issue step.
- Only guide retrieval/answer presentation changed: an explicit positive Runner connection-start request selects the three existing public FAQs and returns a bounded answer including one-time code issuance, local login and doctor PASS without running an experiment. The full-utterance rule avoids negatives, troubleshooting, other connection methods, and compound execution requests. No DB schema, evaluation, permissions, workflow, approval, frontend, or router changes.
- Strengthened 7/T1 regression, added retrieval-mode and scope guards plus API generator-bypass test. Focused 15 passed; broader selected offline regression 324 passed, 3 skipped, 11 deselected (database-dependent tests excluded); Ruff and diff check passed.
- Remote dev base 5568324a and galaxy base fef79074 verified. Keep Galaxy-only demo PDF change separate from dev; prepare non-force atomic push only after real PostgreSQL gate. AWS final 42-turn validation pending.
