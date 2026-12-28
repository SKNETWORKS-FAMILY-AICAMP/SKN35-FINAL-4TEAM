-- Google gemini-3.1-flash-lite: USD 0.25 input(text) / 1.50 output(사고 토큰 포함) per 1M tokens, 유료 Standard.
-- https://aistudio.google.com/docs/pricing (확인 2026-12-05). 기술 관문용 저가형 임시 선택, 모델이 바뀌면 새 번호 시드로.
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD.
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.gemini-3.1-flash-lite',
       '{"in_per_1k_krw": 0.335975, "out_per_1k_krw": 2.01585}'::jsonb,
       'Google Paid Standard, USD 0.25/1.50 per 1M tokens, USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.gemini-3.1-flash-lite'
);
