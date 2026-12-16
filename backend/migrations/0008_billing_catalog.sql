-- E6 Commercialization Mechanism: seed configurable subscription tiers in price_catalog.
-- All prices stay 0 until T1 formal pricing is decided (never hardcode monetary prices in code).

INSERT INTO price_catalog (sku_code, item_category, display_name, credits_price, usd_cost_cap, is_active)
VALUES
    ('tier_starter', 'monitoring_tier', '基础版监测档位（1+3）', 0, 0.0, 1),
    ('tier_growth', 'monitoring_tier', '成长版监测档位（1+10）', 0, 0.0, 1),
    ('tier_enterprise', 'monitoring_tier', '企业版监测档位（多品牌）', 0, 0.0, 1)
ON CONFLICT (sku_code) DO NOTHING;
