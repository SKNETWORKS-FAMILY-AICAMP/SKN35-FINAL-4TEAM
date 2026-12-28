# Sequential intake guard — 2026-12-28

- Verified remote dev: `0218ff7399e583100aeb261016d68b24474804c2`; remote galaxy: `ba4cf9725734f3ac85edd76308652faa71953c9e`.
- Local parent: `8e350f33` (SlotBot presentation polish, descendant of verified dev).
- Change: in `intake.service.create_experiment_draft`, after the existing contract validation and before opening its transaction, reject prereg.sequential.method other than none as invalid_plan. Explicit none and absent sequential still use the existing path. No schema, DB migrations/seeds, engine, grading, or statistics changes.
- New tests: 12 passed, included in the 262 below. Service, HTTP and confirmed MCP requests reject group_sequential before draft writes; fixed sample variants (explicit none/omitted) retain stored prereg and plan, and malformed payloads still fail contract validation. Database access is simulated and HTTP ownership/candidate entitlement adapters are mocked only in these tests.
- Regression: 262 passed, 7 deselected (intake guard, contracts, SlotBot result/guide/router/insight/API, public workflow and 42-turn baseline checks).
- Separate existing statistics and sample-size unit tests: 48 passed, 10 deselected.
- Total distinct passing tests in the two regression suites: 310; 17 deselected (DB-dependent cases). No live PostgreSQL, AWS, LLM or real experiment execution, no production DB access.
- Scope limitation: existing previously stored sequential drafts are not modified. This guard prevents new creation, not execution of previously persisted drafts.

