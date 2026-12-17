# API connection validation — 2026-12-17

- Temporary branch `role4-api-validation-1217` from verified Runner-integrated galaxy `f52462b`; latest remote dev `6019fc4`, remote galaxy `439ddc9`, Runner PR `c74b146` confirmed unchanged.
- Current implemented scope: external API v1 local HTTP probe/diagnostic (Bearer authorization, timeout, format validation, trial ID, elapsed time; unavailable cost and tool diagnostics); API C0/C1 registration with baseline and no slot compare, C2 rejected, writes dry-run only.
- Current limitations: `external_probe` permits HTTP 127.0.0.1 only; no platform route or execution worker invokes it. UI `/api-diagnostics` renders static example JSON. `engine/lock.py` routes non-runner trials to platform; there is no dedicated external API dispatch/result-to-grading path found. Do not treat a successful local diagnostic as verified full external agent evaluation. External URL admission, secret management, worker dispatch, trace/usage availability, and grading/report contract need agreement before implementation; do not relax loopback guards casually.
- Step 1: collected 42 tests including new C0/C1 registration HTTP checks plus existing external probe, registration and intake regression. User execution pending. No paid calls required.

- User run: 40 passed, 2 failed in 15.20s. Both C0/C1 registration, baseline persistence, and candidate rejection assertions reached; only the expected HTTP code was wrong (test expected 422; platform maps wrong_slot to 409). Corrected test expectation, no production change. Rerun pending.

- User rerun after expectation correction: 2 passed in 13.35s. Against the unchanged code, all 42 cases are now verified across the original run (40 passed) and targeted rerun (2 passed). Not a single 42-pass run yet; external execution/grade integration is still unverified and not implemented in this branch.

## 12/17: local basic diagnostic backend (after dev merge)

- Confirmed PR #11 merged and GitHub dev `2de2bcb`; imported latest dev from user checkout, merged into API validation branch as `80357ca` with no conflicts. Dev includes Runner 0016, external MCP changes, Docker web profile, and OpenAI Responses optional argument fix; earlier reasoning-enabled model scores are reference only, not evidence of post-fix performance.
- `POST /api/diagnostics/external/basic` returns a separate JSON diagnostic report, with question-level responses, HTTP/format/error/elapsed fields, aggregate counts, diagnostic-error rate excluding auth failures, successful response mean, reported version consistency, and explicitly unavailable accuracy/cost/tool/slot verdict metrics. Authentication failure stops the remaining batch. No experiment queue, grading or DB access; no persistence.
- Demo is disabled unless operator sets `SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT` and `SLOTAGENT_BASIC_DIAGNOSTIC_KEY`. Only operator-selected HTTP 127.0.0.1 endpoint is accepted. Caller may supply 1–5 nonblank questions (max 2000 chars each), timeout 0.1–5s, but cannot supply URL or key. This is local demo code, not production external URL admission/auth/secret management. Never enable it for an untrusted public audience; production HTTPS and SSRF defenses are separate pending work.
- Runnable local demo (from backend; two terminals):
  - `python -m uvicorn --app-dir tests external_api_v1_fixture:app --host 127.0.0.1 --port 8011`
  - Set `SLOTAGENT_BASIC_DIAGNOSTIC_ENDPOINT=http://127.0.0.1:8011/v1/agent` and `SLOTAGENT_BASIC_DIAGNOSTIC_KEY=slotagent-local-test` in the server terminal; `python -m uvicorn --factory slotagent.api.eng_app:create_app --host 127.0.0.1 --port 8012`.
  - POST JSON `{"questions":["check","status"]}` to `http://127.0.0.1:8012/api/diagnostics/external/basic`. No production key or DB required.
- Local agent-run validation: Ruff passed, 22 tests (13 new diagnostic tests + 9 existing probe tests) passed with real loopback HTTP fixtures. Includes disabled and non-local rejection, bounded inputs, 401 stop and exclusion, timeout, invalid response, mixed results and version drift. Actual external agent model calls are not involved.
- Combined regression collected 86 cases and passed the first 22 (HTTP diagnostics); execution paused at sandbox temporary PostgreSQL initialization and was interrupted, so remaining regression pending on user PowerShell. No user's working database or model API was called.
