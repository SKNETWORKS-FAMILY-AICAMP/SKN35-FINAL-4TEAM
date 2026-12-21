-- 12/21 ①② agreement: RC-1.15 rubric retained; all judge calls use GPT-6.2 Sol.
-- Append-only, idempotent per exact value. Apply with 0012 price seed in one transaction.
-- Existing grading_runs/votes/results are never updated. New grading runs copy latest settings.
INSERT INTO sa_settings(scope, scope_ref, key, value, note)
SELECT 'domain', 'it_ops', proposed.key, proposed.value, '12/21 agreed GPT-6.2 Sol judge; rc-1.15; new grading runs only'
FROM (VALUES
 ('judge.model', '"gpt-6.2-sol"'::jsonb),
 ('judge.settings', '{"schema_version":1,"provider":"openai","temperature":1,"votes":3,"grounded_model":"gpt-6.2-sol","tiebreak_model":"gpt-6.2-sol","questions":["plan_steps","grounded","result_class"],"rubric_version":"rc-1.15","reasoning_effort":"medium","max_output_tokens":8000,"timeout_sec":300}'::jsonb)
) AS proposed(key,value)
WHERE (SELECT s.value FROM sa_settings s WHERE s.scope='domain' AND s.scope_ref='it_ops'
       AND s.key=proposed.key AND s.valid_from<=now() ORDER BY s.valid_from DESC,s.setting_id DESC LIMIT 1)
      IS DISTINCT FROM proposed.value;
