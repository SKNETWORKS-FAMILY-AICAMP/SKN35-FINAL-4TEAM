-- OpenAI Standard text rates for gpt-6.2-sol (짧은 입력): USD 2.00 input / 10.00 output per 1M tokens.
-- https://developers.openai.com/api/docs/pricing (확인 2026-12-19). 긴 입력은 4.00/15.00, 캐시 입력은 0.10 인데 엔진이 따로 안 셈.
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD. 12/19 ① 실측 후보 모델 결정(gpt-5.4-mini 는 간단한 확인용).
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.gpt-6.2-sol',
       '{"in_per_1k_krw": 2.6878, "out_per_1k_krw": 13.439}'::jsonb,
       'OpenAI Standard, USD 2.00/10.00 per 1M tokens, USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.gpt-6.2-sol'
);
