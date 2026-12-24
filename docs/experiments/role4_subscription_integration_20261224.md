# Subscription access and SlotBot integration (2026-12-24)

- Base: dev 27ad8db7; galaxy d3edaf1e. Integrated earlier SlotBot quality commit 34138c2b and entitlement commit 735ada00.
- Free/expired subscription: seven days from the earliest committed non-interim analysis timestamp; interim analyses, later reanalysis and report timestamps do not renew access. Terminal experiments without a final analysis use trial/lock/create timestamps as a fallback. Active subscriptions have no age limit. No DB migration or deletion.
- Enforce owner and entitlement on status/results/report/PDF/comparison summary/trial explain and compare; recent SlotBot list filters inaccessible records within its latest ten-record window, and saved replies/checkpoints recheck access. Guide-only conversation history remains unrestricted.
- Preserve teammate's agent/candidate registration and Runner UI work, including removal of the Runner preparation badge.
- Verification: isolated native PostgreSQL, no Neon/live LLM/payment. First run 306 passed, two failed (test fixture and guide section count), one live-LLM deselected; corrected the tests and reran report integration plus guide tests (69 passed). Across the runs all 308 selected cases passed after correction. Ruff, TypeScript and git diff --check passed.
- Real AWS/browser UI and actual payments were not tested in this run. No push is implied by this note.
