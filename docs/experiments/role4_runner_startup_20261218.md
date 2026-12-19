# Role 4 — Runner MCP startup failure regression (2026-12-18)

- Remote dev inspected: `deb0a828731c016183665ffa4280b989651b7d97`; remote galaxy: `c08c2e5f126086867e88a249576e22bf43b099cc`.
- Git fetch was blocked by DNS. The local verification branch starts from galaxy; the runner source, two edited test files, submission adapter, tracing, checks and loop had matching blob SHAs on the inspected dev. This is not a full latest-dev integration test.
- Fix commit: `53baad5`. A ToolEnvironmentError during MCP startup produces a signed, contract-valid trial outcome without model calls or cost; the existing platform submission and preregistered retry policy handle the lease. No schema or migration change. Raw startup details are not copied into the outgoing trace.
- Regression command (backend): `python -m pytest -o addopts='' -q tests/test_intake_runner_execute.py tests/test_intake_runner_submit.py tests/test_runner_signing.py tests/test_intake_runner_platform.py tests/test_intake_runner_postgres.py --tb=short --junitxml=../output/role4-runner-startup-1218.xml`.
- Result: **20 passed in 129.58s**; Ruff and `git diff --check` passed. Test PostgreSQL was ephemeral; no shared DB or live LLM was used. Test verifies signed submission, zero cost, finished job and environment retry.
- Prior 5bb41c9 snapshot: 510/511 passed; failed candidate listing test passed on separate retry after specifying tokenizer cache (1/1). Not a single 511/511 run.
- Next: fetch and merge actual current dev, repeat regression using HTTP MCP, then verify customer HTTP data-fixity report metadata, login plan/retention including chatbot, runner HTTPS, sequential work and token issue/revoke. Keep review4b evaluation pack selection with role 2; do not expose held evidence.
