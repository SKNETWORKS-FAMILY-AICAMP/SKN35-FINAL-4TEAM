-- Anthropic claude-haiku-5-5: USD 0.10 input / 0.50 output per 1M tokens (프롬프트 100,000 토큰 이하 구간). 넘으면 0.50/2.50 인데 엔진은 구간을 안 나눔.
-- https://platform.claude.com/docs/en/about-claude/pricing (확인 2026-12-05). 기술 관문용 저가형 임시 선택, 모델이 바뀌면 새 번호 시드로.
-- 환율은 0004 와 같은 기준: 2026-11-26, KRW 1,343.90 per USD.
INSERT INTO sa_settings (scope, scope_ref, key, value, note)
SELECT 'global', '', 'price.claude-haiku-5-5',
       '{"in_per_1k_krw": 0.13439, "out_per_1k_krw": 0.67195}'::jsonb,
       'Anthropic Standard, USD 0.10/0.50 per 1M tokens (prompt <=100K), USD/KRW 1343.90 (2026-11-26)'
WHERE NOT EXISTS (
    SELECT 1 FROM sa_settings
    WHERE scope = 'global' AND scope_ref = '' AND key = 'price.claude-haiku-5-5'
);
