# Runner B안 최종 대상 회귀 검증 (2026-12-18)

- 검증 HEAD `b443e03`, 통합 `8d8e2f1`.
- 원격 dev `cb3b57c5`(태민 커밋 `da80e690` 포함), 원격 galaxy `42bfc21`. 검증 종료 시 두 원격 ref가 동일함을 확인했습니다.
- 두 원격 브랜치의 이력과 Runner B안 세 커밋을 보존했습니다. `git diff --check origin/dev..HEAD` 통과.

| 회귀 묶음 | 통과 | 제외 | 실패 |
|---|---:|---:|---:|
| Runner execute/HTTP MCP/submit/signing, worker serve, HTTP MCP 및 E2E, stdio, 신규 동일 엔드포인트 정책 테스트 | 174 | 0 | 0 |
| PostgreSQL Runner 제출·플랫폼·큐, 선택 live smoke | 9 | 1 | 0 |
| 합계 | **183** | **1** | **0** |

첫 묶음: `test_intake_runner_execute.py`, `test_intake_runner_http_mcp.py`, `test_intake_runner_submit.py`, `test_runner_signing.py`, `test_eng_serve.py`, `test_eng_http_mcp.py`, `test_eng_http_mcp_run.py`, `test_eng_stdio.py`, `test_role4_runner_worker_http_policy.py` (201.286초).

두 번째 묶음: `test_intake_runner_postgres.py`, `test_intake_runner_platform.py`, `test_intake_runner_live.py`, `test_eng_runner_queue.py` (154.577초). `test_runner_live_dev_ab`는 명시적 opt-in이 없어 제외했습니다.

검증은 임시 PostgreSQL, 실제 로컬 HTTP MCP 서버, 모의 모델을 사용했습니다. 외부 GitHub MCP/유료 모델을 재호출하지 않았고 저장소 전체 테스트 스위트가 아니라 Runner B안 관련 회귀 범위입니다. 실시간 자료 판정 기준 및 리포트 표시 계약은 팀 협의 전이므로 변경하지 않았습니다.
