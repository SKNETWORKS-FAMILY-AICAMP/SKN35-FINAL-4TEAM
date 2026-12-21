# Runner desktop MCP import and relative paths — 2026-12-21

- Local base galaxy f05fddc0, including Login/Doctor/Run. Latest GitHub dev a0165a3cdaaada4c3589ebb1b848fcdd2a172bfa checked; remote diff from local dev e2760638 is 4 commits ahead, no overlapping file paths with this change. Actual git fetch failed (GitHub DNS), so verification is against local base only. Need real dev sync before shared push.
- Taemin implemented web link-code, login, status and DB migration 0023 in a0165a3c. Existing login response/error mapping matches the agreed contract; attach the status call to Doctor after synchronization. No actual login/status/AWS call in this task.
- Explicit --mcp-config accepts native local/docker or desktop mcpServers. Source JSON is not modified; no auto-discovery. Normalize imported command/args/environment refs/HTTP headers in memory. Only same-name env references; no literal env values, aliases, app interpolation, OAuth or legacy SSE. Existing remote HTTPS/header/read-only policy retained.
- Native local and imported stdio processes use config-file-based cwd (optional explicit desktop cwd resolved from config directory). Explicit relative executable paths resolved against child cwd; relative argv paths naturally interpreted by child, no heuristics or global chdir. Worker and Docker behavior unchanged.
- Doctor parses but never starts tools; rejects unsupported content without printing credential values. It does not verify argument semantics, credentials, or live remote connectivity.

## Test evidence

Windows Python 3.12.13, pytest 9.2.0, short unique basetemp under C:/workspace.

```
python -m pytest --basetemp <short-new-local-path> tests/test_runner_mcp_import.py tests/test_runner_run.py tests/test_runner_login.py tests/test_runner_doctor.py tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
python -m ruff check src/slotagent/runner_mcp_config.py src/slotagent/runner_execute.py src/slotagent/runner_doctor.py src/slotagent/runner_diagnostics.py src/slotagent/engine/eng_stdio.py tests/test_runner_mcp_import.py tests/test_runner_doctor.py
```

157 passed in 19.52s (15 new tests, 142 previous). Includes actual local fake stdio subprocess from config folders with spaces, relative cwd/script, native and desktop formats, env/HTTP normalization, safe unsupported settings and remote policy, legacy Runner/Doctor and worker URL restrictions. Ruff all checks passed. Extra test_eng_stdio.py/test_eng_http_mcp.py full engine run did not complete and was stopped; no pass claimed. No actual Claude/Cursor app, live external MCP, live LLM, Linux/macOS, production DB or AWS validation.
