# SlotBot audit recovery — proposed migration 0024

LangGraph checkpoints remain the source of execution state. `sa_chat_messages` remains append-only user/assistant/function history. New `sa_chat_audit_requests` records an authenticated request before execution; final history inserts and journal completion share one transaction. The journal row lock serializes completion. A request ID is scoped to the authenticated user and cannot be reused with different input.

## Recovery contract

- `/api/chat/ask`, `/api/chat/threads`, and `/api/chat/experiments/{id}/questions` accept an optional 32-character lowercase hex `request_id`. A retry must reuse the same ID and original payload; omission preserves old clients but cannot deduplicate a lost response. Main web chat and goal forms retain the request ID while an attempt is pending in the mounted page.
- Handoff and approval request IDs are deterministically derived from the authorized context and action. The graph stores the accepted approval request ID, allowing a retry after an audit failure without repeating the execution action.
- `GET /api/chat/history/pending` lists only the authenticated user's incomplete intents (no request payload). `POST /api/chat/history/recover/{request_id}` explicitly retries an existing owned request. Completed requests return the saved response; completed question checkpoints can be recovered without another result lookup.
- An incomplete/ambiguous execution is not reported as successful. A pending intent remains detectable. A retry may resume only the same verified approval at save_draft/run_ok using the existing idempotency key; execution approval is never resumed. Other ambiguous states remain pending for manual reconciliation. No unattended recovery worker, cross-database atomicity, or guaranteed recovery of arbitrary incomplete graph steps is claimed. A browser refresh clears in-memory retry IDs; the pending API still exposes the durable IDs.
- The completed response is access-checked before returning; history and recovery are scoped to the authenticated user. Do not expose journal data directly to the LLM or save session cookies/tokens.

## Deployment and verification

Migration `0024_chat_audit_requests.sql` is proposed, not applied to production; coordinate the migration number, privacy/retention policy, and rollout with DB owners before deployment. Backend code requires the migration; retain the prior implementation if it is not deployed. The journal prohibits deletion/rewriting completed requests; retention/deletion policy needs a separately agreed administrative mechanism.

Run the real temporary PostgreSQL integration and authentication tests (no production DB or live LLM). They include failure after history insert but before completion, transaction rollback, checkpoint recovery, approval replay, and cross-user recovery denial:

```powershell
cd backend
python -c "import os,pytest; os.environ.pop('SLOTAGENT_PUBLIC_URL',None); raise SystemExit(pytest.main(['-p','no:cacheprovider','-vv','-s','tests/test_slotbot_api.py::test_slotbot_api_answers_from_saved_report_and_recovers_candidate[False]','tests/test_eng_auth.py::test_chat_history_is_private_to_logged_in_user']))"
```

The process-kill test covers interruption after draft commit and before its graph checkpoint; same-key retry must return the existing draft, with exactly one function audit entry. Database outage and unattended/manual operational recovery procedures beyond this explicit retry remain verification work. Do not describe this implementation as an absolute no-loss audit guarantee.


## Role 1 review answers (12/22)

1. **Rejection / waiting:** goal/plan rejection is an ordinary user message containing the action and user_confirmed=false, not an unapproved create_experiment/start_run function row. Waiting is the assistant response's pending field and LangGraph interrupt, distinct from an incomplete request in the journal (completed_at NULL).
2. **Function names:** preserve the five existing allowed names and approval constraints. Migration 0024 proposes two additional read-only logical actions search_guide and get_status. One action per displayed guide/status section (not every internal retrieval probe or an LLM call); The existing MCP function schemas are unchanged. Add audit-only definitions search_guide/get_status and compact get_results_audit/create_experiment_audit; stored summaries are not executable MCP requests. These definitions are included for team review, with example payloads exercised in test_chat_audit_db.py.
3. **Recovery state:** sa_chat_messages stays append-only. sa_chat_audit_requests has immutable request payload and a one-time completion update. The payload and response contain original request/answer text; they are not an anonymous metadata-only journal. Do not store credentials. Retention visibility, physical deletion and consent changes are separate team decisions and not implemented here.
4. **Deduplication:** schema follows sa_ naming with chat_audit_request_id identity PK and UNIQUE(user_id, request_id). Audit completion takes a row lock; messages and completion update share one transaction. Draft creation plus sa_create_keys is a separate product transaction on the HTTP backend, NOT the audit transaction. The stable create key and approval checkpoint bridge that boundary.
5. **Interrupted checkpoint:** an explicit same-ID retry is allowed only for a verified already-accepted draft approval at save_draft/run_ok or a completed checkpoint. No actual experiment starts. Other ambiguous states return a recovery-required error; UI advises retry with the same inputs or contact an operator. Pending API is owner-scoped, manual recovery is explicit. Browser reload still clears in-memory retry IDs; a full history/recovery UI is not part of this patch.
6. **Naming:** NAMES.md and db_names.py map the new table, identity PK, unique request key and fields.

Base of review branch: `2d63d766` (remote dev/galaxy checked 12/22). Preserve original worktree; do not merge this review branch into dev or galaxy and do not apply shared Neon before the team's approval and completion of the main experiments.

## Review verification — 2026-12-22

- Disposable pgserver PostgreSQL, synthetic data, fake LLM, no shared DB or live LLM. Existing cached o200k_base, passed to crash-test child process through the explicit environment allowlist.
- API/auth initial suite: 30 passed, 1 opt-in live LLM skipped; process-restart test initially failed at plan proposal. The missing child tokenizer-cache environment was addressed; rerun of process-restart and DB contract/recovery suite: 5 passed (246.60s). Includes real process termination after draft commit, same-ID retry, transaction rollback and no duplicate draft/audit.
- Separate additional rejection endpoint test: 1 passed; audit schema and recovery guard tests: 4 passed (three recovery tests overlap the rerun). Router/answers/statistics: 68 passed. Existing contracts: 29 passed. Direct DB contract test before rerun also passed (overlapping).
- Ruff on changed Python and frontend `tsc --noEmit --incremental false`: passed. Git whitespace check passed. No browser E2E or full repository regression claimed.
- Existing database access and product draft creation are not a distributed atomic transaction. Manual explicit retry remains necessary; no background recovery worker or physical deletion policy.

## Review follow-up verification — 2026-12-23

- Tested code `ac745a18`: latest dev `9f27a5e5` merged with the original review `28176bf0` in `3688f74c`. The single chatbot package docstring conflict preserves both the team member name and the audit contract explanation.
- Stale approvals without a registered request now return the existing Korean pending-goal/plan message; an existing request ID with different input returns a distinct Korean message. Existing same-ID replay remains idempotent. Other audit/recovery API messages were localized; API error codes were preserved.
- Automated non-DB regression: 88 passed, 3 deselected; Ruff passed (12/23, `ac745a18`). The selected non-DB tests overlap the DB suite, so the counts are not additive.
- Native disposable PostgreSQL regression, run on the user's PC with Python 3.12.13 and pytest 9.2.0 (user-provided terminal result): **40 passed, 1 deselected in 139.09s**. Six files: `test_chat_audit_db.py`, `test_slotbot_api.py`, `test_intake_web_chat.py`, `test_result_chat.py`, `test_eng_auth.py`, `test_slotbot_process_recovery.py`. Includes real migration application, history privacy, approval and request deduplication, transaction rollback, and process termination before graph checkpoint; the same draft and exactly one audit record were recovered. Temporary PostgreSQL stopped and its cluster was removed.
- Tests use fake LLM and synthetic data. The opt-in live LLM test was deselected; browser E2E and full repository regression have not been run. Shared Neon has not been touched. Conversation retention policy remains a separate team decision; deployment still requires coordinated migration-first rollout and team review.

## Proposed conversation visibility implementation — 2026-12-23

- Authenticated free users: 7 days; active subscriptions: 30 days. The server uses the current effective plan (expired subscription = free), and the last committed message time for the entire conversation. At the exact cutoff the conversation remains visible; older conversations are excluded before listing/pagination. For a pending-only conversation, the first accepted request is the fallback time; incomplete retries do not extend a conversation's lifetime. Internal no-login mode keeps the existing unrestricted policy.
- Apply the rule to history list/detail, pending list, explicit recovery, request replay/new turns of existing conversations, approval and result handoff. The existing per-user ownership rules remain. A plan upgrade can expose still-retained history within the new 30-day window; downgrade reduces visibility to 7 days.
- Experiment retention remains independent. In an accessible conversation, redact the entire cited message (including text, function args/name, approval flag and reference IDs) if an experiment is unavailable or expired, marking that row `redacted: true`; unrelated messages remain readable. Actual experiment access and handoff still require ownership and retention. Redaction is on the API response only, not persisted.
- No new migration or physical deletion; the immutable audit journal, history and checkpoints are retained as before. This is an access/visibility policy, not a deletion guarantee. Physical deletion needs separate approval and storage lifecycle design.
- Regression on `095098ba`: 88 existing non-DB tests passed, 4 deselected; Ruff passed. Native disposable PostgreSQL suite (user-reported result, same six-file harness): **42 passed, 1 deselected**. Includes the two new DB tests for last-message cutoff, free/subscription/expired subscription, pending/replay denial, unchanged stored rows and partial history redaction. The non-DB and DB suites overlap; counts are not additive. Live LLM and browser E2E remain outside this run. No shared DB changes; deployment still requires team review and migration-first rollout.

## Deployment update — 2026-12-23 (follow-up from Taemin)

- Taemin reported that migration 0024 has already been applied to the shared DB. Do not rerun it on the shared DB or edit the applied SQL file. Retention implementation was reviewed and accepted.
- Dev merge prerequisites: update the public base-table count assertions from 44 to 45 in `test_eng_db.py` and `test_handoff_e2e.py` (0024 adds exactly one table), and obtain all four team members' confirmation of the four new `chat.schema.json` definitions. Taemin will perform the dev merge after both conditions are satisfied. Tests must use an isolated disposable DB only.
- Follow-up verification on `e0c1501a`: **26 passed** (user-reported native disposable PostgreSQL run of `tests/test_eng_db.py`, `tests/test_handoff_e2e.py`, and `tests/test_chat_audit_db.py::test_audit_only_contracts_preserve_mcp_function_args`). Ruff passed for the two edited test files. No shared DB or applied migration changes; four-member contract confirmation remains pending.
