# ChatBot retrieval prototype evaluation | 2026-12-26 KST

## Scope and reproducibility

- Base: `bfddf0b47266f07730944787cddaabd3265816dc`, GitHub dev/galaxy identical at verification.
- Isolated worktree `verify/slotbot-hybrid-rag-1226`; no merge, no push, no deployment, no schema changes. Default flags remain A and routing off.
- Identical 100-question JSON from the earlier benchmark plus 46 newly authored cases: 20 standalone guide, 10 multi-turn, 10 negative, 6 scoped real-action guard cases.
- 5 configurations, 146 requests each; 730 actual local FastAPI responses, all HTTP 200; in-memory checkpoint and existing mock experiment store. No actual GPT answer generation or production DB calls.
- Strict success = expected guide heading in returned top 3 (all for specified ordinal), or no guide citations for negatives, or expected route exactly for guards. This is a diagnostic sample, not independently labeled production accuracy. Some ambiguous cases reasonably need clarification.
- A/B/C0/C0-route comparisons made after tuning on the original benchmark; new questions authored before any prototype result, but negative guard improvements also informed by preliminary new results. Treat new results as validation, not a pristine blind holdout.
- C0 uses character n-gram TF-IDF cosine and BM25 rank fusion. This is lexical vector-space retrieval, **not semantic embeddings**. C uses actual embedding vectors with the same fusion and is not run here.
- Existing .env key was configured; OpenAI DNS resolution failed before transmitting a probe. No paid embedding call was made. C and C-route are unmeasured.

## Results (final guard revision)

| Mode | Original 100 | New 46 | Total 146 | Natural phrasing (old 40) | Direct correct Top-3 (old 80) |
|---|---:|---:|---:|---:|---:|
| A existing BM25 | 59 | 28 | 87 | 10 | 50 |
| B definition normalization | 62 | 28 | 90 | 11 | 53 |
| B-route | 70 | 30 | 100 | 17 | 53 |
| C0 lexical hybrid | 69 | 32 | 101 | 12 | 58 |
| C0-route | 78 | 34 | 112 | 19 | 58 |
| C semantic hybrid | not run | not run | not run | not run | not run |
| C-route semantic + routing | not run | not run | not run | not run | not run |

C0-route: both old and new multi-turn 10/10, old negatives 10/10, new negatives 9/10 (remaining: Runner parcel delivery), 6/6 scoped action guards. No original A-pass -> C0-route-fail among the 146 in final revision. Remaining natural language failure is substantial (19/40). Do not enable in deployment yet.

Targeted regression: 133 passed, 84 deselected. Ruff passed. A broader test selection was interrupted before completion; no full-suite pass claimed.

## Implementation

`SLOTAGENT_GUIDE_SEARCH_MODE`: A default, B, C0 lexical vector prototype, C semantic benchmark injection only. `SLOTAGENT_GUIDE_ROUTING_V2=1` separately enables evidence-aware route selection and topic preservation. No implicit API calls. C unconfigured fails closed. Public manual only; all returned snippets retain existing provenance.
- C0 vector-only matches for named topics require an independent overlapping content word. Prevents a method name alone from producing unrelated documents.
- Follow-ups with explicit recovered file/Runner/API topic are restricted to that topic's manual sections.
- Current experiment, specific candidate, actual experiment actions, list/report access, compound queries and previous result context remain protected from guide override.
- Semantic scorer requires actual document/query arrays and checks shape, finite values and normalization. Current threshold 0.35 is provisional and must be validated.

## Complete actual semantic comparison (user PC, network enabled)

From parent workspace PowerShell (not the restricted execution host):

```powershell
$r = "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\slotbot-hybrid-rag-1226"
$env:PYTHONPATH = "$r\backend\src;$r\backend\tests"
$env:PYTHONUTF8 = "1"
& "C:\sk-encoa\SKN35-FINAL-4TEAM\backend\.venv\Scripts\python.exe" -u "$r\backend\tests\benchmark_slotbot_rag.py" --out "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-verified-1226" --semantic-env "C:\sk-encoa\SKN35-FINAL-4TEAM\.env" --semantic-only
```

This sends only the 59 public manual sections, synthetic questions and synthetic context variants to OpenAI text-embedding-3-small (512 dimensions). Reads only OPENAI_API_KEY; key is never printed or written in the reports. Explicit authorized paid embedding usage only. C/C-route results stored in the same local output folder; do not push real credentials. Review C results, new negatives, scoped routes, and actual LLM answers before deciding rollout.

Detailed local output: parent workspace `tmp/rag-hybrid-verified-1226` (A/B/B-route/C0/C0-route JSON and new_cases.json).

## Follow-up: external embedding run and HTTP 401

The user's local PowerShell run generated 259 vectors / 16,965 tokens successfully, but all 292 API requests returned 401 because the shell inherited login-mode environment (SLOTAGENT_PUBLIC_URL). Do not count those as retrieval failures. Auth401 output copies preserve the original evidence. Direct search was computed before HTTP dispatch, so old standalone Top-3 = 64/80 versus C0 58/80; new standalone = 16/20 versus C0 9/20. Negative direct search no-hit was old 7/10 and new 6/10 versus C0 9/10 each, so actual semantic safety is not established.

Benchmark-only fix: remove SLOTAGENT_PUBLIC_URL in the context manager, restore it on exit; synthetic store/checkpointer, no production auth or DB modification. Fail fast on non-200 instead of recording a score. The semantic command now preflights the isolated API before any billable request and saves a fingerprinted public/synthetic embedding-vector cache under the local output folder for subsequent reruns. Previous run did not save raw vectors, so one new embedding batch is required. Keep the cache out of source control.

## C1 guarded semantic revision (2026-12-26)

The successful authenticated real-embedding run yielded C 69/100 + 35/46 = 104/146, C-route 82/100 + 39/46 = 121/146. C1 reuses the 259 cached real vectors (59 public sections and synthetic queries), with no embedding calls for existing cases. The base cache stays outside Git.

| Mode | Original 100 | Previous validation 46 | Total 146 |
|---|---:|---:|---:|
| A BM25 | 59 | 28 | 87 |
| B-route | 70 | 30 | 100 |
| C-route real semantic | 82 | 39 | 121 |
| C1-route real semantic, guarded | 85 | 42 | 127 |

C1: all 146 HTTP 200. Gains IDs 80, 97, 98, 133, 136, 140; no former pass lost. Old/new out-of-scope 20/20 combined, multi-turn 20/20 combined, route guards 6/6. 19 failures remain. This is a retrieval/route rubric, not an answer correctness score.

Threshold sweep on the original calibration cases favored retaining 0.35 with relevance guards; unrelated runtime actions can score high, and a higher cutoff loses valid queries. C1 checks independent terms within the named connection's manual section group, rejects unsupported account/code actions, and routes credential handling questions to the authoritative public security FAQ. Existing C and A remain frozen. Routing V2 also recognizes explicit draft creation versus how-to questions. These heuristic checks cannot guarantee protection for unseen questions; no live service credential or DB is accessed.

New synthetic holdout: 36 cases (16 single, 8 negative, 6 multi-turn, 6 guards). A 21/36; C0-route 24/36; C1 semantic pending additional query embeddings. Targeted tests: 141 passed, 84 deselected; Ruff passed. Full suite not claimed. No operating branch or deployment changes.

### Run approved new embeddings and live quality check on network-enabled PC

```powershell
$r = "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\slotbot-hybrid-rag-1226"
$env:PYTHONPATH = "$r\backend\src;$r\backend\tests"
$env:PYTHONUTF8 = "1"
& "C:\sk-encoa\SKN35-FINAL-4TEAM\backend\.venv\Scripts\python.exe" -u `
  "$r\backend\tests\benchmark_slotbot_rag_guarded.py" `
  --base-cache "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-verified-1226" `
  --out "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-guarded-1226" `
  --semantic-env "C:\sk-encoa\SKN35-FINAL-4TEAM\.env" --live
```

Without the two optional flags this performs the offline regression only. Live mode is explicitly approved for up to 20 GPT-5.4-mini generations and new synthetic embeddings. No retry or judge model; only guide hits are sent for generation. The actual provider response status, exact validated quotes, expected heading checks and token counts are logged to `live-quality.json`. Review factual correctness, completeness, helpfulness and safe rejection manually; a citation check alone is insufficient. Host OpenAI DNS is unavailable; no new paid request was made here. C1 semantic scorer remains benchmark-injection-only, so deployment requires a separate design and approval.

## C2 runtime-ready candidate (2026-12-26, opt-in only)

The user ran C1 with 57 additional synthetic question embeddings (1,431 tokens) and 15 real GPT-5.4-mini generations. The new holdout scored 33/36, 15/15 generated with evidence check, 5/5 negatives avoided guide generation; manual review found no material factual conflict with the public manual. These are limited sample results, not full answer accuracy.

C2 closes holdout IDs 201 (tool-swap comparison scope), 208 (API diagnosis limitations) and 221 (account password-reset particle). No exact question answer is hardcoded; selected authoritative headings are public manual sections. Cached actual vectors and the runtime document artifact yielded 85/100 + 42/46 + 36/36 = 163/182 (89.56%), all HTTP 200; zero C1-pass regressions. Out-of-scope 28/28, multi-turn 26/26, guard routes 12/12. Nineteen existing failures remain. The 36 cases are now a regression set, not untouched holdout.

Runtime candidate:
- Default A still uses current BM25; C2 is separately opt-in via `SLOTAGENT_GUIDE_SEARCH_MODE=C2` and `SLOTAGENT_GUIDE_ROUTING_V2=1`. No change to operating .env, remote branches or AWS.
- `guide_document_vectors.json` contains only the 59 public manual vectors (text-embedding-3-small, 512 dimensions, normalized). Fingerprint includes model/dimension and ordered exact section text; a mismatched, missing or malformed artifact falls back, never re-embeds the manual on user requests. The existing image copies backend/src, so the artifact is included. The test-only query vectors are not committed.
- Real query provider sends a single query to the fixed OpenAI endpoint; no raw question is persisted by the embedding cache. In-memory hash/vector cache: max 256 entries, five-minute TTL, 3s SDK timeout, zero retries, 30s circuit cooldown; concurrent busy scorer immediately falls back. Guard checks and exact public FAQ handling stay active in fallback. Normal chat persistence policy remains unchanged for allowed text.
- Additional credential patterns (assignment, Bearer/JWT, URL passwords, natural labeled password values) are blocked by the shared chat ingress before model calls and message persistence in C2, and checked again before embedding and guide generation. This is heuristic detection, not a comprehensive DLP guarantee. Normal security questions stay available. No raw secrets or external error details are emitted by the scorer. Outbound user queries may still contain other sensitive business/personal details; deployment approval must account for that.
- Tests inject actual cached query vectors into the production scorer; request configuration and fault cases use synthetic provider mocks. Real C2 API connectivity and AWS behavior are not yet verified. No new paid calls for this revision.

Offline verification:

```powershell
$r = "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\slotbot-hybrid-rag-1226"
$env:PYTHONPATH = "$r\backend\src;$r\backend\tests"
$env:PYTHONUTF8 = "1"
& "C:\sk-encoa\SKN35-FINAL-4TEAM\backend\.venv\Scripts\python.exe" -u "$r\backend\tests\benchmark_slotbot_rag_runtime.py" `
  --base-cache "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-verified-1226" `
  --holdout-cache "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-guarded-1226" `
  --out "$HOME\Documents\ChatGPT\최종 프로젝트\tmp\rag-hybrid-runtime-1226"
```

Optional `--export-public-cache` rebuilds the checked-in artifact from matching previously verified vectors and cannot make an external request. When the manual changes, obtain new public-document vectors via an explicitly authorized workflow before release; otherwise C2 safely falls back.

Related non-DB backend regression: 245 passed, 3 deselected (guide, routing, API, runtime), plus 16 passed, 4 skipped (answers/statistics/intake/live opt-in). Ruff passed. The comprehensive related DB-inclusive regression was blocked by a 120s PostgreSQL initdb timeout in the restricted environment, before tests could run, and is not claimed complete. Use the existing dedicated native PostgreSQL harness on the user's PC without `--live` to finish. No Neon, service DB, or actual deployment used.

## Release configuration (pending live API probe and push)

The user-supplied native PostgreSQL run completed 272 passed, 4 skipped, 1 deselected in 100.45s; the dedicated cluster stopped and was removed. C2 local module default remains A for direct process compatibility. The Compose API service now defaults to C2 and routing V2=1, with explicit `.env`/shell overrides; `.env.example` documents these values. The rollback settings are A and 0. No deployment secrets were edited or inspected. If AWS runs the API outside this Compose service, the equivalent flags must be set in its configuration.

Remote dev and galaxy were both verified at bfddf0b47266f07730944787cddaabd3265816dc via GitHub connector. The release candidate descends directly from that common base. Restricted host DNS prevents the outbound live API probe and Git transport; do not push before the probe succeeds on a network-enabled host. No production deployment is claimed.
