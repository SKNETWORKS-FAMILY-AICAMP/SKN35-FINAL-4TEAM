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

## Follow-up: presentation experiment 45

- User subsequently reported 18/18 native PostgreSQL tests passed; both desktop and mobile Playwright cases reported passing with fixture API responses (runner shutdown was interrupted). These preceded the presentation routing changes below.
- GitHub verified remote dev `510202615498e17f197039ef9d45a3601a7e3ee4`, galaxy `4ad79c88`; direct fetch failed DNS, but the verified dev commit object was already present locally and merged without conflicts. Taemin's `a998a5bf` optimization is an ancestor and `diagnose.py` is unchanged relative to dev.
- Six-turn rehearsal identified forbidden-action routing, improvement-direction follow-up, and P2 context retention gaps. Fixed only chat routing/read-only display. Forbidden examples filter existing graded flags, not recompute verdicts. No unsupported whole-agent/model/prompt draft offer; the auto-draft endpoint supports tool bundle/search only.
- `test_slotbot_demo45.py` exercises actual router and response functions with saved presentation totals and synthetic detailed observations/traces, not AWS data. 6/6 turns retain experiment 45 and P2 after explicit switch from P1. No model or mutating API invocation. The new real-DB forbidden-example filter assertions in `test_result_chat.py` still need the isolated native run.
- Simulated pre/post timing with the actual old and new `load_trials` functions on 90 fixture trials and 10ms artificial SQL latency, median of 3: 91 queries / 0.949s → 3 queries / 0.031s; identical output. This is not measured AWS latency.
- Offline regression: 375 passed, 12 deselected; focused rerun after final missing-trace note: 22 passed. No production DB access. Protected engine/grading/stats/DB/report paths match dev; no remote push.
