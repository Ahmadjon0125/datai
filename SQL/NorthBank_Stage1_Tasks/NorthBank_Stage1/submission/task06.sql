-- task06.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T6: Top merchants per country and month.
-- Merchant net volume (R12) = canonical posted purchase - refund - reversal (USD, R9),
-- merchant_id NOT NULL. Rank within (country, month) by net volume DESC via DENSE_RANK,
-- keep ranks 1-3. country_share = merchant net / total net of ALL merchants in country-month.

-- R9 rate lookup: dedupe fx_rates by latest loaded_at, pick ECB->INTERNAL->most recent before date.
WITH latest AS (
  SELECT DISTINCT ON (rate_date, currency, source)
         rate_date, currency, source, rate_to_usd
  FROM nb.fx_rates
  ORDER BY rate_date, currency, source, loaded_at DESC
),
need AS (
  SELECT DISTINCT business_date, currency
  FROM work.clean_transactions
  WHERE txn_type IN ('purchase', 'refund', 'reversal') AND merchant_id IS NOT NULL
),
rate AS (
  SELECT n.business_date, n.currency,
         CASE WHEN n.currency = 'USD' THEN 1::numeric ELSE r.rate_to_usd END AS rate
  FROM need n
  LEFT JOIN LATERAL (
    SELECT l.rate_to_usd FROM latest l
    WHERE l.currency = n.currency AND l.rate_date <= n.business_date
    ORDER BY (l.rate_date = n.business_date) DESC, (l.source = 'ECB') DESC, l.rate_date DESC
    LIMIT 1
  ) r ON true
),
merchant_monthly AS (
  SELECT c.merchant_id,
         m.country,
         date_trunc('month', c.business_date)::date AS month,
         SUM(c.amount * rt.rate *
             CASE c.txn_type WHEN 'purchase' THEN 1
                             WHEN 'refund' THEN -1
                             WHEN 'reversal' THEN -1 END) AS net_volume
  FROM work.clean_transactions c
  JOIN nb.merchants m ON m.merchant_id = c.merchant_id
  JOIN rate rt ON rt.business_date = c.business_date AND rt.currency = c.currency
  WHERE c.txn_type IN ('purchase', 'refund', 'reversal')
    AND c.merchant_id IS NOT NULL
  GROUP BY 1, 2, 3
),
ranked AS (
  SELECT merchant_id, country, month, net_volume,
         DENSE_RANK() OVER (PARTITION BY country, month ORDER BY net_volume DESC) AS merchant_rank
  FROM merchant_monthly
),
country_totals AS (
  SELECT country, month, SUM(net_volume) AS total_volume
  FROM merchant_monthly
  GROUP BY 1, 2
)
SELECT r.country,
       r.month,
       r.merchant_id,
       r.merchant_rank,
       round(r.net_volume, 2) AS net_volume_usd,
       round(r.net_volume / NULLIF(ct.total_volume, 0), 4) AS country_share
FROM ranked r
JOIN country_totals ct ON ct.country = r.country AND ct.month = r.month
WHERE r.merchant_rank <= 3
ORDER BY r.country, r.month, r.merchant_rank, r.merchant_id;