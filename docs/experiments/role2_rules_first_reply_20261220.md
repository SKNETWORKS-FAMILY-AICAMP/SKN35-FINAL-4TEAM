# [② → ① 태민님] 테스트 6건 수정 및 규칙 전용 282문항 필수 조회 검토 회신 (12/20)

태민님, 최신 `rules_first_done_1220.md`와 추가 회신 `rules_first_tests2_1220.md`를 확인했습니다. 요청하신 테스트 6건은 앞서 반영했고, 추가로 부탁하신 규칙 전용 282문항의 필수 조회 조건도 검토했습니다. 검토한 참조 경로의 필수 조회 단위에서는 누락을 발견하지 않아 팩의 정답·채점 조건을 추가로 바꾸지 않았습니다. `pack_classify.py`의 판정 로직도 변경하지 않았습니다.

## 1. 수정한 테스트

| 파일·테스트 | 반영 내용 |
|---|---|
| `backend/tests/test_rule_failure_counting.py` — `test_unknown_only_and_diagnostic_failures_are_not_definite_gate_failures` | 진단 조건만 있는 풀이를 `correct` 대신 `ask_or_giveup`·`undecidable`로 기대합니다. 관문 없음 표식 `rule_gates_missing`도 확인합니다. |
| `backend/tests/test_pack_classify.py` — `test_rules_and_unknown` | 조건이 하나도 없는 풀이를 `ask_or_giveup`·`undecidable`로 기대하고 `rule_gates_missing`을 확인합니다. |
| 같은 파일 — `test_real_classifier_pipeline_and_resume` | `set_contains` 관문 조건과 이를 통과하는 가짜 모델 답을 사용하도록 바꿨습니다. 두 풀이 모두 `requires_truth_judge=True`이고 관문이 통과했는지 확인합니다. 기존 18회 판정 호출·DB 표 저장·비용 기록·저장된 표 재사용 시 추가 호출 없음 검증을 유지했습니다. |
| `backend/tests/test_rescore_role2_trace.py` — `test_rescore_preserves_trace_and_only_calls_judge` | `monkeypatch`로 `rescore.truth_judge_required`가 `True`를 반환하도록 설정했습니다. 판정 9개 저장, 원본 trace·조건 보존, 에이전트 재실행 없음 검증을 유지했습니다. |
| 같은 파일 — `test_resume_reuses_paid_votes_without_duplicate_calls` | 동일하게 판정 필요 설정을 적용했습니다. 저장된 판정 9개를 재사용하고 추가 모델 호출 없이 재개하는 검증을 유지했습니다. |
| `backend/tests/test_pack_claims.py` — `test_saved_actual_work_judgments_keep_missing_work_unsuccessful` | 테스트가 사용하는 `scripts/review_pack_claims.py`의 `replay`에서 `requires_truth_judge=True`를 명시했습니다. 저장된 업무 판정을 반영해 필수 자료 조회 누락은 실패로, 정상 대조 풀이는 성공으로 유지하는 검증을 통과했습니다. |

통합 테스트의 호출 횟수를 0으로 바꾸지 않았습니다. 외부 모델 대신 기존 FakeModel을 사용하며 실제 API 비용은 발생하지 않습니다.

`review_pack_claims.py`의 설정은 저장된 판정표를 재생하는 내부 검토 경로에만 적용했습니다. 제품의 모든 문항을 판정 대상에 추가한 것은 아닙니다.

## 2. 검증

- `backend/tests/test_truth_judge_connection.py`: 18개 통과.
- 변경한 두 테스트 파일의 Ruff 검사: 통과.
- DB 테스트 최초 실행은 임시 PostgreSQL의 localhost 연결이 `Permission denied (10013)`로 차단돼 4건이 준비 단계에서 오류가 났습니다. 이 실행을 테스트 로직 실패로 집계하지 않습니다.
- 샌드박스 밖에서 같은 명령을 재실행한 결과, `test_rule_failure_counting.py`·`test_pack_classify.py` 두 파일의 테스트가 모두 통과했습니다. 임시 PostgreSQL에서 18회 판정 저장과 저장된 표 재사용 검증까지 통과했습니다.
- `git diff --check`: 통과.
- 추가 수정 후 `backend/tests/test_rescore_role2_trace.py`·`backend/tests/test_pack_claims.py`: 두 파일 전체 46개 통과. FakeModel과 저장된 판정표로 검증했으며 실제 유료 모델 호출은 없었습니다.
- 추가 변경 파일 `backend/tests/test_rescore_role2_trace.py`·`scripts/review_pack_claims.py`의 Ruff 검사: 통과.

실행 명령: `.venv/Scripts/python.exe -m pytest backend/tests/test_rule_failure_counting.py backend/tests/test_pack_classify.py -q`

추가 검증 명령: `.venv/Scripts/python.exe -m pytest backend/tests/test_rescore_role2_trace.py backend/tests/test_pack_claims.py -q`

이번 조회 검토 후에는 위 두 파일과 `test_truth_judge_connection.py`를 함께 실행해 64개가 통과했고, 신규 `test_pack350_read_gates.py` 4개도 통과했습니다. 신규·변경 Python 파일의 Ruff 검사, 전체 문항 목록 최신성 검사와 `git diff --check`도 통과했습니다. 앞선 DB 통합 테스트 결과는 위에 적은 이전 실행 결과이며 이번에 다시 실행한 것으로 보고하지 않습니다.

## 3. 필수 조회 검토 결과

`v0.5-350-1223-draft`에서 코드의 `requires_truth_judge` 기준으로 규칙 전용 282문항(dev 130 / held 152, 64유형)을 다시 골랐습니다. 각 문항의 공개 요청·업무 규칙, 고정 자료와 도구의 조회 범위, 성공 참조 기록, `link`·`calls` 관문 내용을 대조했습니다. 일반 변형과 어렵게 바꾼 dev 변형의 조회 범위는 구분했습니다.

- 검토한 참조 경로의 필수 조회 그룹은 455개입니다. 원본 조회를 하나씩 생략하고 정답·쓰기 계획은 유지한 실행에서 455개 모두 `link` 또는 `calls` 관문이 실패했습니다.
- 조회를 전부 생략한 실행도 282문항 모두 실패했습니다. 정상 참조 경로 282건은 모두 통과했습니다.
- 실제 엔진과 고정 연습 서버에 FakeModel을 연결해 정상·조회 생략 경로 총 1,296건을 재생했습니다. 실제 유료 모델 호출·DB 변경은 없습니다.
- 미승인·종료된 업무의 정상 중단, 이미 재처리 부적격인 경우, 필수 결과를 직접 읽은 경우 등의 선택 조회는 필수로 추가하지 않았습니다. 같은 근거를 다른 도구로 읽는 기존 허용 경로도 바꾸지 않았습니다.
- 저장 기록 변형 검사는 총 2,230건입니다. 이 중 레코드 하나 삭제 1,216건은 실제 공개 도구로 만들 수 없는 부분 응답도 포함하므로 진단용으로만 취급하며, 통과했다는 이유만으로 조회 누락으로 판단하지 않았습니다.

검사 코드: `scripts/audit_pack350_read_gates.py`, 공개 업무 규칙에 따른 검토 목록: `scripts/pack350_read_obligations.py`.

재현 명령:

```powershell
.venv/Scripts/python.exe scripts/audit_pack350_read_gates.py --executable --output packs/it_ops/v0.5-350-1223-draft/reference/read_gate_audit.json
.venv/Scripts/python.exe -m pytest backend/tests/test_pack350_read_gates.py -q
```

상세 기록 `reference/read_gate_audit.json`에는 held 문항별 정보가 포함되어 있으므로 내부 검토 자료로 두고, 이 회신에는 held 내용·정답을 적지 않습니다. 팩 해시는 `sha256:1072d574eff6c60dc79f31aae6c8b75b0aa210100ae75ad6c6197180c9414138`로 유지됩니다.

이 검토는 평가팩 제작을 도운 AI가 수행했으며 독립 사람 검수는 아닙니다. 문항별 성공 참조 경로와 그 변형을 확인한 결과이고 가능한 모든 풀이 경로에 대한 완전성 증명은 아닙니다. `link`가 있다고 모델이 그 근거로 올바르게 추론·계산했다는 것까지 증명하는 것도 아닙니다. 신규·변경 문항에는 같은 방식으로 필수 조회와 정상 중단·대체 경로를 함께 확인하겠습니다.

## 4. 버전·통합 시 확인할 내용

합친 사본에서 채점기 버전 `0.6.0`을 확인하셨다는 회신도 확인했습니다. 팩 확정 시 `0.6.0`을 기록하겠습니다. 현재 우리 작업본의 `backend/src/slotagent/engine/advance.py` 상수는 여전히 `0.5.0`이며, 태민님 쪽 `eng_agent_judge.py`·`eng_agent_summary.py` 수정본과 버전 변경을 이 작업에서 임의로 재구현하거나 합치지는 않았습니다. 통합 시 태민님 변경과 함께 반영할 사항입니다. 이전 팩·검증 보고서의 과거 버전은 바꾸지 않았습니다.

스크립트에서는 규칙 실패 풀이를 판정하지 않고 DB 채점에서는 첫 실패 종류 기록을 위해 판정한다는 차이도 확인했습니다. 전체·규칙 묶음·판정 묶음 집계, 판정기만 실패시킨 목록, 이전 방식과 새 방식의 혼용 방지는 태민님 변경본 통합 후 함께 확인할 사항입니다. 이 문서에서 통합 완료로 보고하지 않습니다.

Docker 서버 시작 문제의 재현·해결과 전체 테스트는 이번 수정 범위에 포함하지 않았습니다. 실제 판정기 호출 검증도 팩 확정 후 남아 있습니다.

앞선 hard10 `status` 설명 보완과 이번 테스트 수정·조회 검토는 별개입니다. dev 4문항 재실행은 비용을 정한 뒤 알려 주신다는 회신을 확인했으며, 실제 모델 재실행·글 내용 판정 결과는 아직 받지 못했습니다. 관련 문서는 `docs/experiments/role2_hard10_round2_reply_20261220.md`입니다.

추가 3건 수정, 조회 검토 도구·기록·검사와 이번 회신 갱신은 로컬 작업본에 반영했습니다. 커밋은 민하님이 직접 하기로 했으므로 이 작업에서 커밋·푸시·외부 전송은 하지 않았습니다.

12/20 후속 반영: 마지막 난이도 수정과 held 공통 status 설명 최종 검토까지 마쳤습니다. 현재 전달할 팩 해시·검증·남은 통합 작업은 `docs/experiments/role2_hard10_round2_reply_20261220.md`의 최신 회신을 따릅니다.
