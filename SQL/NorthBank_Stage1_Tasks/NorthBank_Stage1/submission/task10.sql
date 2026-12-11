-- task10.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T10: Activity streaks (gaps and islands).
-- Active day = business date (Asia/Tashkent) with >=1 canonical posted purchase or
-- transfer_out on any of the customer's accounts. A streak = run of consecutive active days.
-- Per customer take the longest streak (earliest on ties). Top 100 by length, ties by customer_id.

WITH active_days AS (
  SELECT DISTINCT a.customer_id, c.business_date
  FROM work.clean_transactions c
  JOIN nb.accounts a ON a.account_id = c.account_id
  WHERE c.txn_type IN ('purchase', 'transfer_out')
),
islands AS (
  SELECT customer_id, business_date,
         business_date - (ROW_NUMBER() OVER (
           PARTITION BY customer_id ORDER BY business_date))::int AS island
  FROM active_days
),
streaks AS (
  SELECT customer_id, island,
         MIN(business_date) AS streak_start,
         MAX(business_date) AS streak_end,
         COUNT(*) AS streak_length
  FROM islands
  GROUP BY customer_id, island
),
best_streak AS (
  SELECT DISTINCT ON (customer_id)
         customer_id, streak_start, streak_end, streak_length
  FROM streaks
  ORDER BY customer_id, streak_length DESC, streak_start ASC
)
SELECT customer_id, streak_start, streak_end, streak_length
FROM best_streak
ORDER BY streak_length DESC, customer_id
LIMIT 100;