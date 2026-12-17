# Runner integration validation — 2026-12-17

- Branch: `role4-runner-validation-1217` from galaxy `439ddc9`, verified remote dev `6019fc4`, Runner PR branch `c74b146`; merged as `6740ebb` without conflicts.
- User PowerShell result: 31 passed in 32.44s (Python 3.12.13, pytest 9.2.0, Windows).
- Breakdown: Runner execute 4, submit 6, PostgreSQL 1, platform 1, queue 7, handoff 9, file integration 2, file report 1.
- Covered: lease ownership and expiry, version mismatch, task code transport, signatures, duplicate receipt, submission rollback, reassignment and retry, grading/report, and file regression. Models were mocked in this suite.
- Next: opt-in `tests/test_intake_runner_live.py`, `SLOTAGENT_RUNNER_LIVE=preflight` (no paid calls) then `run` (public dev task only, A/B x1). Uses isolated test DB, review5, pinned MCP image and loopback Runner HTTP with signed outbox replay. Confirm real LLM/MCP, receipts, cost/spans deduplication and unified report before branch closure. 1000 KRW configured experimental budget is not a hard provider billing cap.

## Real Runner smoke — user PowerShell evidence

- Preflight: review5 public dev `DEPLOY_LATEST_SUCCESS-001`, 2 trials, budget 1000 KRW, task code present, rep=0, attempt=1, renew HTTP 204.
- Live: same pinned local MCP image as file smoke (`sha256:7b9464c9e83bc63d9eeccf40218f3b14e5660315525850092bb6ec8a1c296fe3`), manifest 0.3.3.

```text
Runner receipt={'receipt_id': 1, 'trial_id': 2}; replay=same; no duplicate spans/cost
Runner receipt={'receipt_id': 2, 'trial_id': 1}; replay=same; no duplicate spans/cost
Trial ID/status/outcome/cost/model spans/tool spans: [(1, 'finished', 'completed', Decimal('10.922883225'), 2, 1), (2, 'finished', 'completed', Decimal('10.491491325'), 2, 1)]
Final report=1; total trials=2
```

Recorded cost total: 21.414374550 KRW. Receipt order is queue order, not candidate label order. Both trials have actual model spans and successful MCP read-tool spans. Runner HTTP outbox replay returned identical receipts, with unchanged persisted counts and cost. The final report assertion was reached; the user confirmed pytest exit code 0, verifying normal exit/teardown. This smoke is not evidence of statistical significance, arbitrary agent compatibility, or external network deployment; Runner CLI transport is currently loopback HTTP.
