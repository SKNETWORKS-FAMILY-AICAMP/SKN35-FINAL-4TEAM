# Runner run CLI — 2026-12-21

## Design

- GitHub dev e27606388c4be91b9349ea54b072b7a1e5e4a709 checked; ancestor of isolated galaxy e88466ac. Temporary branch verify/runner-run-1221. School checkout left unchanged.
- Unified module slotagent.runner dispatches login/doctor/run; existing CLI modules and single-run mode remain compatible.
- Batch execution reuses lease, renew, execution, signing and submit. Recover pending submissions before new work; same signed body is retried when acknowledgement is lost. Stop at lease 204 or optional max-jobs (counts new jobs only).
- Per-origin and signing key scope, UUID file names, same-directory flushed file publication without overwrite, OS lock, receipt validation and submitted archive. Expired/version-mismatched evidence retained; ambiguous errors/conflicts block further leases. No automatic file deletion.
- Outbox is not encrypted; use a private local directory. Old manual outbox files or another origin/key/root are not auto-imported. Crash before durable save may cause a new execution after server lease expiry; not exactly-once model execution. No polling for future work. Windows tested; POSIX hardlink/flock path not tested.

## Verification

Windows Python 3.12.13, pytest 9.2.0, isolated checkout, mock gateway, synthetic fixtures. Short unique pytest basetemp under C:/workspace used after long Windows sandbox paths failed. Windows hardlink was denied in the sandbox; Windows rename (fails if destination exists), POSIX hardlink now publish the flushed file.

```
python -m pytest --basetemp <short-new-local-path> tests/test_runner_run.py tests/test_runner_login.py tests/test_runner_doctor.py tests/test_runner_diagnostics.py tests/test_runner_signing.py tests/test_intake_runner_execute.py tests/test_intake_runner_http_mcp.py tests/test_intake_runner_submit.py tests/test_role4_runner_worker_http_policy.py
```

142 passed in 42.35s (13 new tests + previous 129). Includes no-work, multiple jobs, lost acknowledgement replay, bad receipt, expired/version mismatch, conflict, corrupted file, bound/isolated scopes, lock/reuse, archive failure, atomic no-overwrite, CLI dispatch and profile token selection. An expanded run with additional temporary-DB integration/audit tests did not complete and was stopped; no pass claimed for those tests. No AWS, live model/MCP, live Login API, or full-repository validation.
