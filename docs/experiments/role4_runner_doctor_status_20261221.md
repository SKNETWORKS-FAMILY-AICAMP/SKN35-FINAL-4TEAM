# Runner Doctor Status API — 2026-12-21

- Base galaxy 77f9e594; remote dev a0165a3cdaaada4c3589ebb1b848fcdd2a172bfa checked and included. Temporary branch verify/runner-doctor-status-1221.
- Online Doctor calls exactly the approved GET /runner/v1/status using valid explicit environment token or origin-bound saved profile token. Timeout 5s, verified TLS, no redirect following, no environment proxy. No lease/renew/submit/login/model/MCP call or DB change.
- Independent SERVER_REACH, RUNNER_AUTH, RUNNER_AGENT, RUNNER_KEY, HARNESS_VERSION checks. HTTP response establishes reach only; 401/404/other non-200 and invalid JSON/contract fail auth. Token missing/invalid, invalid origin/profile or offline skip network; missing local private key skips key comparison only if token valid. Legacy env+PEM mode lacks expected agent ID, so RUNNER_AGENT skips. Key comparison checks fingerprint equality, not a proof-of-possession challenge. Local Harness version must match server exactly.
- Fixed diagnostic codes; no raw token, private key, response data or exceptions displayed. Model/MCP and actual evaluation readiness not established. User may reconnect only after reconciling prior outbox; Doctor never changes credentials.

## Verification

Windows Python 3.12.13, pytest 9.2.0, short unique basetemp under C:/workspace.

```
python -m pytest --basetemp <short-new-local-path> tests/test_runner_doctor.py tests/test_runner_login.py tests/test_runner_run.py tests/test_runner_mcp_import.py tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
python -m ruff check src/slotagent/runner_doctor.py src/slotagent/runner_diagnostics.py tests/test_runner_doctor.py tests/test_runner_login.py
```

181 passed in 22.35s (24 additional cases over 157). Ruff all checks passed. Mock HTTP verifies method, path, auth header, no body, TLS/redirect/proxy settings, matching/mismatching key/version/agent, rejected token, missing endpoint, malformed response, timeout/TLS errors, offline/no token/invalid origin, separate credential checks. Actual FastAPI status route verified via in-process TestClient with synthetic read-only store (not real PostgreSQL). Initial test adapter URL-type incompatibility corrected by passing string URL, final rerun passed.
- No shared DB migration, actual Login/Status API via real DB/deployed server, live LLM/external MCP, AWS or full repository regression. Next: temporary DB migration 0023 and end-to-end login/status/run.
