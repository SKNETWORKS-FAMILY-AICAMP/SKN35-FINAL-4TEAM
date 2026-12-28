# SlotAgent 실험 설계와 실행

실험은 같은 문항에 대한 기준 후보와 교체 후보의 결과를 비교한다. 실행 전에 비교 조건과 판정 기준을 고정해야 도구 교체의 영향을 해석할 수 있다.

## 고정할 조건

모델·프롬프트·비교 자리 밖 구성·연습 서버 버전·데이터를 동일하게 유지한다. 1단계 후보는 같은 MCP 서버 안의 `tool_bundle`·`custom_tool`·`tool_search`다.

평가팩은 IT 운영 문항 유형 50개를 목표 범위로 하고, 처음 15유형으로 시간·비용을 측정해 나머지 규모를 정한다. 현재 팩의 활성 상태와 검수 범위는 [평가팩 안내](../../packs/README.md)를 따른다. dev/held 분리는 계획에 포함되지만 현재 팩은 모두 dev이므로 held 검증 완료로 해석하지 않는다.

## 준비와 사전 등록

1. ④가 에이전트와 후보를 등록하고 도구 정의·권한·기능 이름표를 확정한다.
2. 실행 전에 `checks.template_scope`로 문항 유형별 도구 범위를 확인하고 `experiment_candidates.template_scope`에 저장한다. `needs_review`는 사람이 정한 뒤 진행한다.
3. `POST /api/experiments/plan-proposal`로 문항·반복·예산과 사전 등록안을 요청한다. ④는 응답의 사전 등록값을 그대로 저장한다.
4. 문항과 구성 스냅샷을 고정하고 실행을 요청한다. 잠근 뒤 사전 등록을 바꾸면 탐색적 결과로 표시한다.

사전 등록에는 1차 지표 `success_rate`, 검정 방식, 비열등성 마진, 유의수준, 오류 처리와 환경 재시도 상한 등이 들어간다. 정확한 필수 칸과 허용값은 [prereg 스키마](../../contracts/schemas/prereg.schema.json)를 따른다.

## 실행과 종료

실행 워커가 DB 작업 큐에서 풀이를 빌려 실행한다. 풀이마다 새 Docker 컨테이너의 연습 MCP 서버를 stdio로 연결하며, 모델 호출과 API 키는 워커 쪽에 둔다. 버전·데이터 등이 시작 전 검사와 맞지 않으면 실행하지 않는다.

모델과 도구의 호출을 DB trace에 남기고, 풀이가 끝나면 채점·분석·리포트 작업으로 넘긴다. 남은 풀이와 최종 분석·리포트를 확인하는 종료 게이트를 거쳐 완료 여부를 정한다. 요청 취소나 작업 실패는 정상 완료와 구분한다.

## 두 종류의 승인

실험 계획과 실행 시작은 실제 사용자가 승인한다. 문항 안의 `request_user_confirmation`은 평가팩에 고정한 가짜 사용자 답을 돌려준다. 문항 속 확인에 LLM이 사용자 역할로 답하지 않는다.

문항의 쓰기 승인은 쓰기 한 번에 소비하고 재시도 때도 다시 확인한다. 풀이를 다시 시작하면 승인도 초기화한다. 세부 규칙은 [P-05 인계](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/evaluation/P05_confirmation_handoff.md)를 따른다.

## 현재 남은 연결

2026-12-01 기준 `--grade`·`--stats` 워커 옵션은 연결되어 있으나 ③의 실제 분석·리포트 구현이 남아 있다. `sa_env_checks`의 풀이별 검사 기록 방식, held 분리와 판정기 검증 등은 [체크리스트](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/blob/dev/docs/checklist.md)에서 추적한다.

표본 수 계산이 없을 때 파일럿 계획을 제안하는 방식은 [P-14](../decisions_pending.md)의 팀 확인 대상이다. 이 안내에서 새 기본값을 정하지 않는다.
