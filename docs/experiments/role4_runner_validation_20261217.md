# Runner integration validation — 2026-12-17

- Branch: `role4-runner-validation-1217` from galaxy `439ddc9`, verified remote dev `6019fc4`, Runner PR branch `c74b146`; merged as `6740ebb` without conflicts.
- User PowerShell result: 31 passed in 32.44s (Python 3.12.13, pytest 9.2.0, Windows).
- Breakdown: Runner execute 4, submit 6, PostgreSQL 1, platform 1, queue 7, handoff 9, file integration 2, file report 1.
- Covered: lease ownership and expiry, version mismatch, task code transport, signatures, duplicate receipt, submission rollback, reassignment and retry, grading/report, and file regression. Models were mocked in this suite.
- Next: opt-in `tests/test_intake_runner_live.py`, `SLOTAGENT_RUNNER_LIVE=preflight` (no paid calls) then `run` (public dev task only, A/B x1). Uses isolated test DB, review5, pinned MCP image and loopback Runner HTTP with signed outbox replay. Confirm real LLM/MCP, receipts, cost/spans deduplication and unified report before branch closure. 1000 KRW configured experimental budget is not a hard provider billing cap.
