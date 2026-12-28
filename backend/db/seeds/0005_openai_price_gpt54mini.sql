-- OpenAI Standard text rates for gpt-5.4-mini (snapshot gpt-5.4-mini-2026-03-17): USD 0.75 input / 4.50 output per 1M tokens.
-- https://developers.openai.com/api/docs/models/gpt-5.4-mini (확인 2026-12-02). 캐시 입력 0.075 는 엔진이 따로 안 셈.
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD. 12/02 ① 실측 후보 모델 결정.
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.gpt-5.4-mini',
       '{"in_per_1k_krw": 1.007925, "out_per_1k_krw": 6.04755}'::jsonb,
       'OpenAI Standard, USD 0.75/4.50 per 1M tokens, USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.gpt-5.4-mini'
);
