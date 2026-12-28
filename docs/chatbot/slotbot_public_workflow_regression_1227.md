# SlotBot 일반 연결·실험 준비 의도 및 멀티턴 개선 (2026-12-27 KST)

## 기준 및 변경 범위

- GitHub connector에서 dev/galaxy 모두 `7ba0edd860974f60a686507fb50e091388b8c94a` 확인. 그 커밋에서 독립 worktree `verify/slotbot-intent-relevance-1227` 생성. 기존 galaxy checkout의 `frontend/tsconfig.json` 미커밋 변경 보존.
- `guide.py`: 자연어 질문의 전체 문장을 매칭하는 일반 서비스 소개·연결 방식·등록 후 실험 가능 여부의 공통 의도 분류. 공개 매뉴얼 근거를 우선 선택하고, 이 세 유형만 검증된 근거로 직접 답변하여 생성 모델이 없거나 실패해도 무관한 FAQ 원문이 표출되지 않도록 함. 일반 안내는 등록 상태나 이용 권한을 실제로 확인했다는 의미가 아님.
- `guide_hybrid.py`: 기존 보안 guard 이후 명확한 일반 업무 질문의 근거 순위를 고정; 그 외 질문은 기존 Hybrid RAG 유지.
- `router.py`: 독립적인 질문은 이전 가이드 주제보다 우선. 검색 1위 FAQ를 그대로 사용자 주제로 추론하지 않음. 명시된 파일 명세 주제의 JSON/YAML 후속 질문 및 주어 생략 등록 완료 질문은 검증된 맥락 유지. 기존 결과 조회, 승인, 초안 상태, 권한 로직 보존.
- DB 스키마, 마이그레이션, 통계 판정 및 평가 로직, 프론트엔드, 매뉴얼·임베딩 파일 변경 없음. 일반 질문에 대한 전역 의미 정합성 검증기를 새로 만들지는 않음.

## 검증

- 기존 7개 6턴 시나리오(42턴), 추가 제보 6턴, 자연어 변형 21개 × 검색 모드 A/B/C0/C2, 메서드·보안·실행 요청과의 경계 7개, 잘못 검색된 FAQ의 맥락 오염 방지, 합성 HTTP 경로 4턴 및 초안 상태 보존 테스트 포함.
- **362 passed, 7 deselected (34.03s)**. Ruff 검사 및 git diff --check 통과. 제외한 7개는 실제 DB/저장 리포트 및 opt-in live LLM 관련 선택 테스트. 실제 PostgreSQL 및 실제 LLM, AWS 배포 검증은 수행하지 않음. 기존 42턴은 offline readers/합성 store 경로로 검증했으며 AWS 실제 모델 답변 평가 점수로 간주하지 않음.
- 원본 `7ba0edd8`에서도 `test_unscoped_draft_retains_conditions_without_execution`이 실패함을 별도 원본 실행으로 확인. 원본 제품 문구가 이미 `성공률, 성공 1건당 비용, 응답 지연시간`으로 변경된 상태여서 테스트 기대 문자열만 그 정확한 지표명으로 정정. 구조화된 metrics 및 실행 안 함 확인 유지. 기존 42턴 중 일부 이전에 확인하지 않았던 turn의 근거 assertion 강화.

재현 명령 (backend, 격리된 테스트 환경):

```powershell
python -m pytest -o 'addopts=' tests/test_slotbot_public_workflow.py tests/test_slotbot_deployed_multiturn.py tests/test_slotbot_guide.py tests/test_slotbot_guide_phrasing.py tests/test_slotbot_guide_hybrid.py tests/test_slotbot_router.py tests/test_slotbot_guide_answer.py tests/test_slotbot_answer_quality.py tests/test_slotbot_guide_runtime.py tests/test_slotbot_statistics.py tests/test_slotbot_answers.py tests/test_slotbot_api.py -k 'not postgres and not answers_from_saved_report_and_recovers_candidate' -q -p no:cacheprovider
python -m ruff check src/slotagent/chatbot/guide.py src/slotagent/chatbot/guide_hybrid.py src/slotagent/chatbot/router.py tests/test_slotbot_public_workflow.py tests/test_slotbot_deployed_multiturn.py
```

운영 DB/Neon이나 비교 실행·유료 모델 요청은 사용하지 않았음. 기존 galaxy checkout의 사용자 변경 및 원격 브랜치는 보호하고, 실제 DB/LLM/AWS 검증 전까지 검증 브랜치를 유지한다.

## PostgreSQL 통합 검증 준비 및 실행 시도 (2026-12-27 KST)

- 실제 `pg` fixture 신규 테스트 `test_postgres_public_workflow_persists_correct_topic_and_read_only_audit` 추가. 제보 6턴과 JSON/YAML 후속 질문, 새 app 인스턴스에서 스레드 복구, 원문·검색 함수 인자·감사 요청 저장, 실험 수 불변 검증. 합성 DB가 아닌 격리된 PostgreSQL 테스트이며 과금 모델 호출 없음.
- 통합 선택 테스트 수집 98개, 1 deselected. 샌드박스 native PostgreSQL 초기화가 `selecting default shared_buffers`에서 120초 timeout되어 pytest 본문 실행되지 않음. Docker daemon에도 연결되지 않음. 결과는 통과가 아니라 환경 차단. 운영 DB/Neon은 연결하지 않았다.
- 기존 PC에서 사용하던 외부 검증 스크립트 `tmp/run_slotbot_multiturn_native_1224.py`를 별도 checkout에 지정해 재실행한다. `--live` 옵션 없이 실행. 실제 통합 게이트 통과 전 dev·galaxy push 보류.
