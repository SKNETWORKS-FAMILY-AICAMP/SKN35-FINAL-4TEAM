-- 판정기(0002) grounded·tiebreak 모델 gpt-4.1 의 가격표. 없으면 판정기가 grounded 에서 멈춤 (pack_judge.vote).
-- gpt-4.1: OpenAI Standard USD 2.00 input / 8.00 output per 1M (https://developers.openai.com/api/docs/models/gpt-4.1, 확인 2026-12-03, "사용 중단 예정" 표시).
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD.
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.gpt-4.1',
       '{"in_per_1k_krw": 2.6878, "out_per_1k_krw": 10.7512}'::jsonb,
       'OpenAI Standard, USD 2.00/8.00 per 1M tokens, USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.gpt-4.1'
);
