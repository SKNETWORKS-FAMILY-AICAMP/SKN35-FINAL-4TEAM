# SlotBot — stored comparison statistics (2026-12-22)

Base: dev `7a2ec631` (remote branch checked before implementation).
The read-only result reader is shared by the experiment question API and SlotBot's result intent.
It validates ownership and selects the final analysis as before. No new DB schema or statistical calculation.

| Question example | Stored comparison fields |
| --- | --- |
| 후보 B 성공률 결론은? | success_rate diagnostics.success_conclusion; not the adoption verdict |
| 다음 실험 추가 필요한 유형은? | success_rate diagnostics.next_experiment, extra_needed, reason |
| 격리 미확인 제외 건수 알려줘 | success_rate exclusions.by_reason.isolation_unverified (paired trials, not individual trial count) |
| 후보 B 비용과 풀이 시간 신뢰구간 | cost_per_success_krw / latency_p50_sec baseline_value, candidate_value, diff, ci_low, ci_high, ci_level, diagnostics ratio/ratio interval and time_basis |

Missing legacy fields are not treated as zero. The next-experiment recommendation is a new design,
not permission to extend a completed experiment; finish_first, not_applicable and size_enough have
distinct meanings. Unknown cost is not free, and secondary ratios are reference values, not verdicts.
Neither external-agent display policy nor retention policy is changed in this task.

The pending audit migration 0024 and the audit-recovery worktree are intentionally separate.
No live LLM, production DB, or production migration is required to exercise these read paths.

## Verification (temporary PostgreSQL)

From backend, `python -m pytest -o addopts="" -q -p no:cacheprovider tests/test_slotbot_statistics.py tests/test_slotbot_router.py tests/test_slotbot_answers.py tests/test_result_chat.py`: **70 passed** (129.97 s).
Ruff passed for all six changed Python files. The test suite checks the persisted conclusion, next-experiment data,
exclusion count, candidate scoping, measured cost ratio, stored latency values and measurement basis.
Full production-browser and audit-branch combined regression were not run.
