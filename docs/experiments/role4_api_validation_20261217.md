# API connection validation — 2026-12-17

- Temporary branch `role4-api-validation-1217` from verified Runner-integrated galaxy `f52462b`; latest remote dev `6019fc4`, remote galaxy `439ddc9`, Runner PR `c74b146` confirmed unchanged.
- Current implemented scope: external API v1 local HTTP probe/diagnostic (Bearer authorization, timeout, format validation, trial ID, elapsed time; unavailable cost and tool diagnostics); API C0/C1 registration with baseline and no slot compare, C2 rejected, writes dry-run only.
- Current limitations: `external_probe` permits HTTP 127.0.0.1 only; no platform route or execution worker invokes it. UI `/api-diagnostics` renders static example JSON. `engine/lock.py` routes non-runner trials to platform; there is no dedicated external API dispatch/result-to-grading path found. Do not treat a successful local diagnostic as verified full external agent evaluation. External URL admission, secret management, worker dispatch, trace/usage availability, and grading/report contract need agreement before implementation; do not relax loopback guards casually.
- Step 1: collected 42 tests including new C0/C1 registration HTTP checks plus existing external probe, registration and intake regression. User execution pending. No paid calls required.

- User run: 40 passed, 2 failed in 15.20s. Both C0/C1 registration, baseline persistence, and candidate rejection assertions reached; only the expected HTTP code was wrong (test expected 422; platform maps wrong_slot to 409). Corrected test expectation, no production change. Rerun pending.

- User rerun after expectation correction: 2 passed in 13.35s. Against the unchanged code, all 42 cases are now verified across the original run (40 passed) and targeted rerun (2 passed). Not a single 42-pass run yet; external execution/grade integration is still unverified and not implemented in this branch.
