-- task05.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T5: Purchase cohort retention.
-- Cohort = business month of a customer's first canonical posted purchase (any account).
-- Active in a month = >=1 canonical posted purchase that month.
-- For every cohort and every month offset 0..5 not past June 2025, count active customers.

WITH cust_purch AS (
  SELECT a.customer_id,
         date_trunc('month', c.business_date)::date AS pm
  FROM work.clean_transactions c
  JOIN nb.accounts a ON a.account_id = c.account_id
  WHERE c.txn_type = 'purchase'
),
first_purch AS (
  SELECT customer_id, MIN(pm) AS cohort_month
  FROM cust_purch
  GROUP BY customer_id
),
cohort_size AS (
  SELECT cohort_month, COUNT(*) AS cohort_size
  FROM first_purch
  GROUP BY cohort_month
),
active_months AS (
  SELECT DISTINCT customer_id, pm FROM cust_purch
),
-- offsets 0..5 per cohort, only where cohort_month + offset <= June 2025
offsets AS (
  SELECT cs.cohort_month, cs.cohort_size, o.off
  FROM cohort_size cs
  CROSS JOIN LATERAL (SELECT generate_series(0, 5) AS off) o
  WHERE (cs.cohort_month + (o.off || ' months')::interval)::date <= date '2025-06-01'
),
active_counts AS (
  SELECT fp.cohort_month,
         (EXTRACT(YEAR FROM am.pm)::int * 12 + EXTRACT(MONTH FROM am.pm)::int)
       - (EXTRACT(YEAR FROM fp.cohort_month)::int * 12 + EXTRACT(MONTH FROM fp.cohort_month)::int)
         AS month_offset,
         COUNT(DISTINCT am.customer_id) AS active_customers
  FROM first_purch fp
  JOIN active_months am ON am.customer_id = fp.customer_id
  GROUP BY 1, 2
)
SELECT o.cohort_month,
       o.cohort_size,
       o.off AS month_offset,
       COALESCE(ac.active_customers, 0) AS active_customers,
       round(100.0 * COALESCE(ac.active_customers, 0) / o.cohort_size, 2) AS retention_pct
FROM offsets o
LEFT JOIN active_counts ac
  ON ac.cohort_month = o.cohort_month AND ac.month_offset = o.off
ORDER BY o.cohort_month, o.off;