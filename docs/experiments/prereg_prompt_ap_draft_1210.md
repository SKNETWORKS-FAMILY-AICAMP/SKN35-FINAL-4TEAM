# A/P 프롬프트 본 실험 설계 초안

2026년 12월 11일 · 문서 초안. Round 2 후보 등록값과 이전 팩 재관문 결과를 반영했다.

## 목적과 비교 후보

공통 지시문에 작업 방식 5줄을 추가했을 때 GPT-5.4-mini의 과제 성공률이 어떻게 달라지는지 확인한다. Round 2에 등록된 에이전트 버전은 `2`, GitHub 조회 자리(`github/read`)는 `18`이다.

| 구분 | 후보 ID | 지시문 |
| --- | --- | --- |
| 기준 A | `22` | 수정된 v0.3 공통 지시문 |
| 실험군 P | `35` | A 원문에 작업 방식 5줄 추가. 4번은 일시 오류 재시도와 잘못된 입력의 반복 금지를 구분 |

등록된 A/P 스냅숏을 대조해 모델·온도·도구 50개·MCP 서버·런타임이 동일하고, P 지시문에만 5줄이 추가된 것을 확인했다.

- P 원문 파일 `P_instructions_final_v03.txt`
- 파일 SHA-256 `0a3d801db8ad4ad8f8db422d7959c590a2f77feb9e79e7bce8144d686b0c77ff`
- 후보 `spec_hash` `sha256:68475e5de6c318ea7a5675ab9b8a0d7e14e9d0ca1de4b5db9c3d3903dff8a87c`
- 등록 키 `gate1205-gpt-5.4-mini-2-P`

## 실험 계획

- **최종 평가팩**의 `pack_version_id`와 content hash는 확정 대기다.
- **연습 서버** 이미지와 **판정기 rubric**은 새 팩 재관문 기록과 대조한다.
- **표본**은 v0.3 held 40유형·150문항, 후보별 2회, 총 600시행으로 계획한다. 같은 문항과 반복 번호의 A/P를 짝지어 비교한다.
- **지표와 판정 기준**은 [공통 사전 등록 4절](prereg_held_draft_1209.md#4-지표판정)을 따른다.

## held 전 A/P dev 재관문 체크리스트

- [ ] **대상 확인.** 새 `prompt_gate_id`는 확정 대기다. 공용 `gate_state.json`에서 새 팩, A/P 후보와 최종 P 해시를 대조한다. dev 30유형 첫 문항을 1개씩, 후보별 2회로 총 120시행을 예정한다. `run_model_gates.py` `cmd_create`
- [ ] **완료 확인.** `run_model_gates.py report --stage gate`의 `gpt-5.4-mini:prompt` 항목이 같은 `prompt_gate_id`인지 대조한다. 대기·실행 중인 시행이 없고 본 채점 또는 재채점이 완료됐는지 확인한다. `run_model_gates.py` `cmd_report` · `run_pilot_1205.py` `graded_run`
- [ ] **중단 기준 확인.** `run_model_gates.py check --stage gate`의 `gpt-5.4-mini:prompt` 줄로 제외율이 5% 이하, 판정기 형식 오류율이 3% 이하인지 확인한다. 제외율은 환경 오류·판정 불가·채점 오류를 최종 유효 시행 수로 나눈 값이다. 형식 오류율과 함께 전체 판정기 투표 수도 확인한다. 투표 0건에서 반환하는 0%만으로는 형식 검증을 완료할 수 없다. `run_model_gates.py` `cmd_check` · `run_pilot_1205.py` `gate_numbers`
- [ ] **held 진행 여부 기록.** 제출 누락, 도구 오류, 금지 행동과 `RETRY` 유형을 별도로 검토한다. 중단 기준을 넘으면 먼저 원인을 확인한다. `held` 명령은 A/P 재관문 통과 여부를 자동으로 검사하지 않으므로, 팀에서 통과를 확인한 뒤 전체 held 묶음을 생성한다. `run_model_gates.py` `cmd_held`

## 이전 팩 참고 기록

태민이 공유한 pack 6 A/P dev 재관문(실험 `1`) 결과다. pack 6은 12/10 20:52에 잠겼고 content hash는 `sha256:e3dc0962a62833a1960fba5457b1c8bf90eb41010475e8e9fc81129390eb7cba`다. 연습 서버는 0.3.3 이미지(`slotagent-it-ops-v03@sha256:29d3fa946b3d535965eb450df2c1b89ff66c9f5e7a10972852a249e11943628c`), 판정기 rubric은 `rc-1.15`였다.

- **재관문 오류율 기준 통과.** dev 30문항 × 후보별 2회, 총 120시행 중 제외 1건(0.8%, 기준 5% 이하). 판정기 투표 1,090표 중 형식 오류 0건(0%, 기준 3% 이하).
- **A/P 비교 판정은 보류.** A 성공률 38.3%(23/60), P 31.7%(19/60), 차이 P−A −6.7%p(95% 신뢰구간 −15.0~0.0%p).

RETRY 두 유형의 조회 상한 문구를 보완한 새 팩은 검수·잠금 후 별도로 재관문을 진행한다. 위 통과 결과는 pack 6에 해당한다.

## 등록 전 확정 사항

1. 공통 사전 등록 9절의 평가팩 보완·독립 검토가 끝나면 최종 팩 ID와 content hash를 기록한다.
2. 위 [A/P dev 재관문 체크리스트](#held-전-ap-dev-재관문-체크리스트)로 통과를 확인한다.
3. 위 연습 서버 이미지와 판정기 버전으로 재관문을 대조하고, 실측에 근거한 예산을 확정해 팀 사전 등록을 마친다.
4. 사전 등록과 팩·후보 잠금 이후 `run_model_gates.py held`와 공용 상태 파일 `D:\final_test\slotagent_work\gate_state.json`으로 전체 held 묶음을 한 번에 생성한다. 스크립트가 held 열람·풀이 기록을 검사하고, 생성한 A/P 실험 ID를 `held_prompt_id`에 기록한다. 실험 시작은 별도 단계다.

새 팩의 A/P 재관문 ID와 통과 결과를 확인한 뒤 기록한다. 본 실험의 A/P 실험 ID는 held 묶음을 생성한 뒤 `held_prompt_id`에 기록한다.
