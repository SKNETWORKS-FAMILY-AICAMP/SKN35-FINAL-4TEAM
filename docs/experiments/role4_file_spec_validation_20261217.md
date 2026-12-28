# 역할 ④ 구성 명세 연결 검증 — 2026-12-17

## 검증 기준

- 통합 기준: 로컬 `galaxy` `869f9bd` (원격 `dev` `346c088` 포함).
- 테스트 변경: `07a695d`, `21c6382` (`role4-connection-1217`).
- 검증용 DB는 운영 DB와 분리한다. 파일 명세 통합 테스트는 각 테스트에 별도 임시 DB를 사용한다.
- `test_intake_file_report.py`는 모의 모델 및 모의 도구 응답을 사용한다. 실제 모델·MCP 서버를 호출하지 않는다.

## 결과

| 검증 | 결과 | 근거 |
| --- | --- | --- |
| 명세 동등성·등록·도구·후보 규칙 회귀 | 41건 통과 | ChatGPT 로컬 실행 (35건 + 6건) |
| JSON/YAML 동등성 | 통과 | 사용자 PowerShell 실행 |
| 파일 명세 등록 → 후보 등록 → 실험 초안 → 실행 저장 | 통과 | 사용자 PowerShell 실행 |
| 파일 명세 → 실행 → 채점 → 통계 → unified 리포트 API·DB 대조 | 통과 | 사용자 PowerShell 실행 |
| Ruff·`git diff --check` | 통과 | ChatGPT 로컬 실행 |
| Runner PR 브랜치와의 병합 사전 검사 | 충돌 없음 | `git merge-tree`, 실제 병합하지 않음 |

사용자 PowerShell 실행 원문 요약 (이 결과는 사용자 제공 로그이며 ChatGPT에서 직접 재실행하지 않았음):

```text
platform win32 -- Python 3.12.13, pytest-9.2.0
collected 3 items
tests/test_intake_file_integration.py .. [66%]
tests/test_intake_file_report.py . [100%]
3 passed in 20.09s
```

공유 DB 회귀 순서도 사용자가 같은 PowerShell에서 추가 실행했다:

```text
tests/test_handoff_e2e.py ......... [75%]
tests/test_intake_file_integration.py .. [91%]
tests/test_intake_file_report.py . [100%]
12 passed in 13.46s
```

위 실행 순서에서 기존 공유 DB 간섭 실패가 재발하지 않았다.

## 실제 모델 호출 전 등록·계획 사전 점검

`30ed3e7`의 `SLOTAGENT_FILE_LIVE=preflight`를 사용자 PowerShell에서 실행:

```text
Preflight: pack=v0.3-grader020-review5; experiment=1; task=DEPLOY_LATEST_SUCCESS-001; trials=2; budget=1000 KRW
1 passed in 26.78s
```

격리된 테스트 DB에서 공개 dev 문항 1개 × 후보 A·B × 1회만 계획 및 큐 등록됨을 확인했다. 모델·MCP 호출은 하지 않았으며, 실제 실행은 별도 `SLOTAGENT_FILE_LIVE=run`과 고정 이미지 ID가 필요하다.

## 남은 확인

- 공유 DB 간섭 회귀: 완료(위의 12건).
- 공개 dev 문항 하나, A/B 각 1회로 실제 LLM과 고정 연습용 MCP를 연결해 실행 기록, 채점, 통계, 리포트의 정합성을 확인한다. held 문항은 사용하지 않는다.
- 실제 호출 비용과 모델/팩/서버 버전을 기록한다. 작은 표본에서 나온 통계 판정은 기능 검증용이며 성능 우월성의 근거로 해석하지 않는다.
- 최신 통합 검증이 끝나기 전에는 임시 브랜치를 `galaxy`나 원격 `dev`로 병합하지 않는다.

## Live file-spec smoke (user PowerShell log, 2026-12-17)

- Initial run failed before any model call: the archived image ID was not installed locally (`env_mcp_server_down` during `docker image inspect`).
- Rebuilt from `packs/it_ops/v0.3-grader020-review5/practice/Dockerfile`, tag `slotagent-it-ops-v03:role4-live`, local image ID `sha256:7b9464c9e83bc63d9eeccf40218f3b14e5660315525850092bb6ec8a1c296fe3`.
- Pack `v0.3-grader020-review5`, MCP manifest 0.3.3, task `DEPLOY_LATEST_SUCCESS-001` (public dev), experiment 1, A/B one trial each, configured budget 1000 KRW.

```text
Trial ID/status/outcome/cost/model spans/tool spans:
[(1, 'finished', 'completed', Decimal('10.922883225'), 2, 1),
 (2, 'finished', 'completed', Decimal('10.491491325'), 2, 1)]
Final report=1; total trials=2
```

Both trials completed, with two LLM spans and one successful read-tool span each. Recorded total cost: 21.414374550 KRW. The final unified report assertion was reached. The user confirmed pytest exit code 0 after the final report output; teardown/normal exit verified by user. The exact pytest timing was not supplied. This is a one-task real-model integration smoke, not proof of scoring accuracy, statistical significance, or compatibility with arbitrary specifications. No held task was used.
