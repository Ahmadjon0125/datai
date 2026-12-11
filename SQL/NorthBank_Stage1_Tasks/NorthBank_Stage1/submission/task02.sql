-- task02.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- Refresh: run this whole file again. It rebuilds work.fx_daily.
DROP TABLE IF EXISTS work.fx_daily;

CREATE TABLE work.fx_daily AS
WITH latest AS (
  SELECT DISTINCT ON (rate_date, currency, source)
         rate_date, currency, source, rate_to_usd
  FROM nb.fx_rates
  ORDER BY rate_date, currency, source, loaded_at DESC
),
need AS (
  SELECT DISTINCT business_date, currency
  FROM work.clean_transactions
)
SELECT n.business_date, n.currency,
       CASE WHEN n.currency = 'USD' THEN 1::numeric
            ELSE r.rate_to_usd END AS rate
FROM need n
LEFT JOIN LATERAL (
  SELECT l.rate_to_usd
  FROM latest l
  WHERE l.currency = n.currency
    AND l.rate_date <= n.business_date
  ORDER BY (l.rate_date = n.business_date) DESC,
           (l.source = 'ECB') DESC,
           l.rate_date DESC
  LIMIT 1
) r ON true;

ALTER TABLE work.fx_daily ADD PRIMARY KEY (business_date, currency);

SELECT c.business_date,
       c.txn_type,
       count(*) AS txn_count,
       round(sum(c.amount * f.rate), 2) AS volume_usd
FROM work.clean_transactions c
JOIN work.fx_daily f
  ON f.business_date = c.business_date
 AND f.currency = c.currency
GROUP BY c.business_date, c.txn_type
ORDER BY c.business_date, c.txn_type;