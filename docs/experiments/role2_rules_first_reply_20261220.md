# [② → ① 태민님] 새 채점 방법 관련 테스트 3건 수정 회신 (12/20)

태민님, `rules_first_done_1220.md` 확인했고 우리 쪽 테스트 3건을 새 합의에 맞춰 수정했습니다. `pack_classify.py`의 판정 로직은 변경하지 않았습니다.

## 1. 수정한 테스트

| 파일·테스트 | 반영 내용 |
|---|---|
| `backend/tests/test_rule_failure_counting.py` — `test_unknown_only_and_diagnostic_failures_are_not_definite_gate_failures` | 진단 조건만 있는 풀이를 `correct` 대신 `ask_or_giveup`·`undecidable`로 기대합니다. 관문 없음 표식 `rule_gates_missing`도 확인합니다. |
| `backend/tests/test_pack_classify.py` — `test_rules_and_unknown` | 조건이 하나도 없는 풀이를 `ask_or_giveup`·`undecidable`로 기대하고 `rule_gates_missing`을 확인합니다. |
| 같은 파일 — `test_real_classifier_pipeline_and_resume` | `set_contains` 관문 조건과 이를 통과하는 가짜 모델 답을 사용하도록 바꿨습니다. 두 풀이 모두 `requires_truth_judge=True`이고 관문이 통과했는지 확인합니다. 기존 18회 판정 호출·DB 표 저장·비용 기록·저장된 표 재사용 시 추가 호출 없음 검증을 유지했습니다. |

통합 테스트의 호출 횟수를 0으로 바꾸지 않았습니다. 외부 모델 대신 기존 FakeModel을 사용하며 실제 API 비용은 발생하지 않습니다.

## 2. 검증

- `backend/tests/test_truth_judge_connection.py`: 18개 통과.
- 변경한 두 테스트 파일의 Ruff 검사: 통과.
- DB 테스트 최초 실행은 임시 PostgreSQL의 localhost 연결이 `Permission denied (10013)`로 차단돼 4건이 준비 단계에서 오류가 났습니다. 이 실행을 테스트 로직 실패로 집계하지 않습니다.
- 샌드박스 밖에서 같은 명령을 재실행한 결과, `test_rule_failure_counting.py`·`test_pack_classify.py` 두 파일의 테스트가 모두 통과했습니다. 임시 PostgreSQL에서 18회 판정 저장과 저장된 표 재사용 검증까지 통과했습니다.
- `git diff --check`: 통과.

실행 명령: `.venv/Scripts/python.exe -m pytest backend/tests/test_rule_failure_counting.py backend/tests/test_pack_classify.py -q`

## 3. 버전·통합 시 확인할 내용

팩 확정 시 채점기 버전은 안내해 주신 `0.6.0`으로 기록하는 것으로 README에 명시했습니다. 다만 현재 우리 작업본의 `backend/src/slotagent/engine/advance.py` 상수는 여전히 `0.5.0`이며, 태민님 쪽의 `eng_agent_judge.py`·`eng_agent_summary.py` 수정본과 버전 변경은 아직 이 작업본에 통합되지 않았습니다. 태민님 변경을 합친 뒤 실제 상수가 `0.6.0`인지 확인해 주세요. 이전 팩·검증 보고서의 과거 버전은 바꾸지 않았습니다.

스크립트에서는 규칙 실패 풀이를 판정하지 않고 DB 채점에서는 첫 실패 종류 기록을 위해 판정한다는 차이도 확인했습니다. 전체·규칙 묶음·판정 묶음 집계, 판정기만 실패시킨 목록, 이전 방식과 새 방식의 혼용 방지는 태민님 변경본 통합 후 함께 확인할 사항입니다. 이 문서에서 통합 완료로 보고하지 않습니다.

Docker 서버 시작 문제의 재현·해결과 전체 테스트는 이번 수정 범위에 포함하지 않았습니다. 실제 판정기 호출 검증도 팩 확정 후 남아 있습니다.

앞선 hard10 `status` 설명 보완과 이번 테스트 수정은 별개입니다. 앞서 요청한 실제 모델 재실행·글 내용 판정 결과는 아직 받지 못했습니다. 관련 문서는 `docs/experiments/role2_hard10_round2_reply_20261220.md`입니다.

이번 회신용 수정은 로컬 작업본에 반영했으며 커밋·푸시·외부 전송은 하지 않았습니다.
