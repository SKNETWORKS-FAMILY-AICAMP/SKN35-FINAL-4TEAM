# 역할4 정식 dev 병합 및 회귀 검증 (2026-12-20 KST)

## Git 기준

- 사용자가 직접 Git fetch를 완료하여 `origin/dev=e6c8d8a0d64b74b4229acd90e364ec3c27a95c5a`, `origin/galaxy=5058a54c75f782447d2eaee67f0dc61fd65ac1ea` 실제 객체를 확인했다.
- `git merge-tree --write-tree origin/dev cd76d193` 충돌 없음. 결과 tree `722243f61c374e3e7f16ea5904bffc8f6e1df3dc`로 실제 양부모 merge commit `56bc6b1f0a4653e46d118ca51c1495081575c501` 생성. 원격 dev, galaxy 및 Runner `e95acc79`, SlotBot `4ee1f4bc` 모두 merge commit의 조상임을 확인했다. 최신 dev 대비 역할4 파일 20개만 변경된다.
- 별도 `verify/role4-formal-sync-1220` 체크아웃을 생성했다. 부분 클론이므로 일부 blob의 직접 fetch는 DNS 실패했으나 검증에 필요한 512개 파일을 통합 커밋의 blob SHA로 대조하고 Git 객체로 저장했다. 나머지 미구체화 파일은 sparse 상태이며, 누락으로 인한 삭제를 커밋하지 않았다. git status clean 및 diff --check 확인.
- 이전 dd903720 부분 overlay는 공식 병합에 사용하지 않았다. 기존 Runner·SlotBot 작업 체크아웃은 보호했다.

## 통합 커밋 검사

- Python 3.12.13, 기존 로컬 테스트 venv. 실제 DB/유료 모델을 호출하지 않는 범위의 pytest: **494 passed, 110 deselected in 41.03s**. 109개 PostgreSQL fixture 의존 테스트 및 추가 제외 조건(실제 LLM/저장된 DB 보고서 및 평가팩 전체 의존)을 적용했다.
- 대상: test_runner_signing, test_intake_runner_execute, test_intake_runner_submit, test_intake_runner_http_mcp, test_eng_http_mcp, test_role4_runner_worker_http_policy, test_report_record_source, test_report_evaluation_environment, test_slotbot_guide, test_slotbot_guide_answer, test_slotbot_router, test_slotbot_api, test_slotbot_answers, test_eng_orchestrator, test_result_chat, test_eng_llm, test_eng_agent_summary, test_rule_failure_counting, test_pack_classify.
- 변경 Runner·SlotBot 및 채점/오케스트레이터/LLM 관련 Ruff 통과. 공용 DB, 실제 채점 워커 및 유료 모델은 실행하지 않았다.
- PostgreSQL 통합(임시 DB), 최종 평가팩 전체 검증, 실제 LLM, 최신 프런트엔드 빌드, 두 PC SSH/HTTPS 시연은 미완료. 494개 통과를 전체 회귀 통과로 간주하지 않는다.

## 다음 단계

- 최신 원격 ref가 그대로임을 확인하고 로컬 galaxy를 fast-forward한다. 원격 dev/galaxy는 non-force atomic push로 같은 최종 커밋을 반영한다. 직접 Git 통신이 가능한 사용자 터미널에서만 push 가능할 수 있다.
- 12/21 임시 DB를 사용해 동일 커밋 두 PC에서 작업 수신 → 실행 → 서명 제출 → 채점(0.6.0) → 리포트와 SlotBot 결과 해석을 검증한다. 공용 DB의 실험 17·18 정리 전 `--grade` 워커 금지. `test_space` 제외, HTTPS 실제 서버 인증서 검증은 별도.
