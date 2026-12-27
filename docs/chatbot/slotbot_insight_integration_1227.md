# SlotBot insight integration — 2026-12-27 KST

Base: remote dev `2dfbbab6`, galaxy `4ad79c88`, verified from GitHub. Independent branch `verify/slotbot-insight-1227` fast-forwarded from fetched galaxy to dev and cherry-picked automatic summary `282449e4` as `152a9ac0`. Separate dirty RAG checkout and other user worktrees are preserved.

## Flow

- Opening summary: existing read-only `results.answer(... concise_summary ...)`; no automatic problem analysis or model invocation.
- Scoped problem/follow-up questions: LangGraph `result` route with `problem_analysis`. Reuse `insight.problems()`, preserve candidate/experiment scope, existing access and audit `get_results` action; no new enum/schema. Compare only practice observations. Show tasks and pairs separately, at most three relevant differences per comparison with counts, visible interpretation warnings; no rates, new verdicts, or tool claims for incomplete logs.
- Improve candidate request: read-only `improve_candidate` offer only when an observed candidate loss and supported tool kinds are present. Existing draft API generates eligible candidates across the experiment, not a single selected candidate. UI explicitly discloses cost and scope; no paid POST until consent button. Existing registration API is called only after separate confirmation; user follows link and chooses candidates in the comparison preparation screen. No automatic run. The original draft endpoint keeps jobs in process memory and these two UI approvals are not new persisted chat approval events; restored history never recreates actionable controls. No new DB, contracts, grading, analysis, engine or pack modifications.

## Verification

- Final offline regression: `336 passed, 7 deselected` (opening summary, insight integration, router/statistics, API, answers, guide, quality, public workflow, deployed multiturn, and selected pure engine diagnosis/improvement tests). No live LLM or production DB. Git-tracked v0.2 fixture was materialized from HEAD after sparse checkout omitted it; no fixture changes.
- TypeScript no-emit passed with temporary compiler path mapping to existing dependencies. No product tsconfig change.
- Pytest temporary PostgreSQL initialization timed out before tests started. Actual result/PDF parity, held protection and draft DB integration still need user-side native PostgreSQL run; do not mark PASS.
- New Playwright test checks first message, problem follow-up, no generation before explicit consent, polling, no registration before second approval, and no execution after registration. Browser run was blocked at Next startup (isolated worktree missing local node_modules, external NODE_PATH cannot resolve Turbopack); generated config restored and isolated failed build removed. User-side junction or local dependencies required. No real paid calls.
- `git diff --check` and protected-path diff against dev passed. Do not merge/push before DB/browser verification and reconfirm remote dev/galaxy. Independent uncommitted RAG improvements/42-turn test work are not included.
