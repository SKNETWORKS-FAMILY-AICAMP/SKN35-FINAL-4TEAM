-- Absolute values use the same included pairs as each metric difference.
ALTER TABLE sa_comparisons
  ADD COLUMN baseline_value numeric,
  ADD COLUMN candidate_value numeric,
  ADD COLUMN detectable_difference jsonb;
