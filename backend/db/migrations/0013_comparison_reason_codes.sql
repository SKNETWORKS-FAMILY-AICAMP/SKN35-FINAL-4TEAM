-- Reason codes and diagnostics for the success_rate comparison row (stats/analyze.py, 12/10).
-- Secondary-metric rows keep an empty array and NULL diagnostics.
ALTER TABLE sa_comparisons
  ADD COLUMN reason_codes text[] NOT NULL DEFAULT '{}',
  ADD COLUMN diagnostics jsonb;
