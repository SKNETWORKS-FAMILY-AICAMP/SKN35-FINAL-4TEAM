# 평가팩과 채점

규칙 채점·쓰기 확인·판정기와 평가팩 검토 자료를 찾는다. 제안과 검토본은 적용된 계약과 구분한다.

## 안내와 상세 문서

- [SlotAgent 평가팩과 채점](eng_evaluation.md)
- [P-05 승인 계약 v1 — 11/25 적용 (① 결정, ②④에 알림)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/P05_confirmation_handoff.md)
- [① 계약 변경 제안 (11/30, ② 파일럿 후속 요청 대응)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/eng_contract_proposal_1130.md)
- [엔진 점검 보완 (2026-11-24)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/eng_review_fix_1124.md)
- [① 규칙 채점기 1단계 — 2026-11-24](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/eng_rules_1124.md)
- [① 규칙 채점기 보완 — 신뢰 문맥·확정 결과·모델 답 경계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/eng_rules_followup_1124.md)
- [쓰기 계약 (2026-11-25 ① 결정으로 적용, ②④에 알림)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/eng_write_contract_draft_1125.md)
- [② 독립 준비 결과 / ① 확인 요청 — 2026-11-24](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/role2_handoff_20261124.md)

## 평가팩 원본

- [평가팩 안내](../../packs/README.md)
- [전체 문항 목록](../../packs/QUESTIONS.md)

## 검토 자료와 실행 예시

### 2026-12-11 RETRY 검수 후속 전달본

- **최신 전달 후보:** `v0.3-grader020-review5`. [태민님 전달 문구](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/retry_review5_1211/TAEMIN_MESSAGE.txt), [등록용 ZIP](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/retry_review5_1211/it_ops_review5_registration.zip), [검토 화면](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/retry_review5_1211/review.html), [변경·재생 기록](../../packs/it_ops/v0.3-grader020-review5/reference/retry_review.json). RETRY 6문항의 일시 오류 재시도·결과 상태와 retryable=false의 최우선 중단을 명확히 하고 partial 안내를 제거했다. 허용된 일시 오류 재시도를 반복 금지의 예외로 명시했다. 정확한 call_count를 보고한 불필요 재호출 실패 골든 2건을 등록하고 이전 2건은 추가 회귀로 보존했다. 정식 골든 573건·현재 추가 회귀 52건 일치(충돌 플래그 합성 검사와 기존 서버 대조 포함). 나머지 266문항·채점 조건·문항 기대값·공통 instructions·S·P·서버 데이터는 유지한다. review3는 pack 7로 등록된 기준 원본으로 보존한다(태민님 회신). 73건 독립 검수는 새 버전 등록 후 새 fingerprint를 받은 뒤 시작한다.

### 2026-12-10 현재 파일 기준 독립 검수

- **최신 재검수 초안** [재검수 화면](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/independent_review_grader020_followup/review.html). 팩 버전은 `v0.3-grader020-review2`다. 등록 골든 573건과 후속 대조 45건을 확인할 수 있다. 등록한 뒤 팩 내용이 바뀌면 새 버전 이름으로 등록한다.

- **채점기 0.2.0 반영본:** [태민님 전달 집계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/role2_grader020_1210/TAEMIN_RESULTS.json), [전달 문구](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/role2_grader020_1210/TAEMIN_MESSAGE.txt). 정식 골든 573건과 추가 검사 92건을 검증한다. 조건 반영과 DB 재판정은 `scripts/apply_pack_grader020.py`로 재현한다. 앞선 review-1210.7의 미지원 조건 안내는 당시 기록이며 현재 조건은 새 스키마로 반영했다. 정답을 포함하는 검수 화면·이전 ZIP은 태민님에게 전달하지 않는다.
- **최신 보완본:** [검수 화면](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/role2_engine_handoff_1210/review.html), [① 전달 문구](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/role2_engine_handoff_1210/TAEMIN_HANDOFF.txt), [문항별 요구값·대조 기록](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/role2_engine_handoff_1210/engine_acceptance.json). ②는 9문항의 실제 조회 gate를 추가했다. 필수 라벨·호출 횟수·커서 검사와 최종 DB 대조가 남아 공식 검수는 보류하며, 내보내기는 차단 사유를 포함한 초안이다. 아래 `independent_review_20261210` 자료는 이전 생성 시점 기록이다.
- [검수 화면](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/independent_review_20261210/review.html): v0.3 공통 환경 3항목과 유형별 70항목. 검토자 이름·독립성 확인·결과·근거를 입력하고 결과 JSON을 다운로드한다. 입력은 창을 닫으면 사라지므로 먼저 다운로드한다.
- [검수 근거 JSON](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/output/independent_review_20261210/evidence.json): 현재 pack.json·골든·채점 코드 해시, 전체 문항과 골든 대조 결과를 포함한다.
- 원본은 `packs/it_ops/v0.3/`이며 생성기는 `scripts/prepare_pack_v03_review.py`, 화면 틀은 `scripts/pack_v03_review.html`이다. 과거 v0.1·v0.2 검수 결과를 새 버전 승인으로 재사용하지 않는다.
- 이번 생성은 로컬 파일 기준이다. DB 내용·fingerprint 대조, 새 Docker 실행, 실제 모델 판정, 사람 독립 검수 및 승인 등록은 별도다. 자동 검사 일치는 사람 검수 완료가 아니다.
- 정답과 held 자료가 포함된 검수자용 자료다. 후보 모델·튜닝 입력으로 전달하지 않는다. 제작에 참여한 항목은 독립 승인하지 않는다.

다음 JSON은 생성 스크립트·테스트·기존 전달 기록이 참조하는 경로에 유지한다. 내용은 복사하지 않고 여기서 연결한다.

- [권한 실패 trace 예시](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/eng_trace_permission_1124.json)
- [실패 후 복구 trace 예시](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/eng_trace_recovery_1124.json)
- [쓰기 규칙 예시](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/eng_write_examples_1125.json)
- [답 형식 검토](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_answer_format_review_1127.json)
- [채점 조건 후보](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_condition_candidates_1127.json)
- [전달 자료](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_delivery_1127.json)
- [엔진 검토 초안](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_engine_review_draft_1128.json)
- [근거 검토 11월 26일](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_evidence_review_1126.json)
- [근거 검토 11월 27일](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_evidence_review_1127.json)
- [도구 필터 A/B 설계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_filtered_ab_1130.json)
- [도구 필터 MCP 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_filtered_ab_mcp_1130.json)
- [후속 검토](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_followup_1127.json)
- [원본 대조](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_originals_audit_1130.json)
- [파일럿 후속 정책](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_pilot_followup_1130.json)
- [정책 기준안](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_policy_1128.json)
- [사전 점검](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_preflight_1128.json)
- [문항 응답 형식 초안](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_prompt_overlay_1128.json)
- [검수와 전달 인덱스](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_review_delivery_1130.json)
- [수정 검토 묶음](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_revision_bundle_1130.json)
- [수정본 MCP 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_revision_mcp_1130.json)
- [승인 범위 재생](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/role2_scope_replay_1130.json)

[전체 문서 목차](../README.md)
