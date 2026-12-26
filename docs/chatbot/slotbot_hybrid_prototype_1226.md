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
