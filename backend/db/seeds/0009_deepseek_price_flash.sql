-- DeepSeek deepseek-flash(DeepSeek-V4.1-Flash-1017): 피크 가격 USD 0.30 input(cache miss) / 1.20 output per 1M tokens. 비피크는 절반이지만 보수적으로 피크.
-- https://api-docs.deepseek.com/quick_start/pricing (확인 2026-12-05). 기술 관문용 저가형 임시 선택, 모델이 바뀌면 새 번호 시드로.
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD.
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.deepseek-flash',
       '{"in_per_1k_krw": 0.40317, "out_per_1k_krw": 1.61268}'::jsonb,
       'DeepSeek peak, USD 0.30/1.20 per 1M tokens (cache miss), USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.deepseek-flash'
);
