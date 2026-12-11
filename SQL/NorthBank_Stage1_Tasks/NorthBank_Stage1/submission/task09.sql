-- task09.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T9: Card velocity rule (fraud). An attempt = one idempotency key among purchase rows of
-- ANY status (NULL key => the row is its own attempt); attempt time = earliest created_at.
-- An attempt triggers when the account has >=5 attempts in the closed window [t-10min, t]
-- (counting itself). Consecutive triggers <=10min apart form one incident.

WITH attempts AS (
  -- Non-NULL keys: one attempt per (account, key), time = earliest created_at.
  SELECT account_id, MIN(created_at) AS attempt_time
  FROM nb.transactions
  WHERE txn_type = 'purchase' AND idempotency_key IS NOT NULL
  GROUP BY account_id, idempotency_key
  UNION ALL
  -- NULL keys: each row is its own attempt.
  SELECT account_id, created_at AS attempt_time
  FROM nb.transactions
  WHERE txn_type = 'purchase' AND idempotency_key IS NULL
),
windowed AS (
  SELECT account_id, attempt_time,
         COUNT(*) OVER (
           PARTITION BY account_id ORDER BY attempt_time
           RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW
         ) AS window_count
  FROM attempts
),
triggered AS (
  SELECT account_id, attempt_time, window_count
  FROM windowed
  WHERE window_count >= 5
),
flagged AS (
  SELECT account_id, attempt_time, window_count,
         CASE WHEN LAG(attempt_time) OVER w IS NULL
                OR attempt_time - LAG(attempt_time) OVER w > INTERVAL '10 minutes'
              THEN 1 ELSE 0 END AS new_island
  FROM triggered
  WINDOW w AS (PARTITION BY account_id ORDER BY attempt_time)
),
islands AS (
  SELECT account_id, attempt_time, window_count,
         SUM(new_island) OVER (PARTITION BY account_id ORDER BY attempt_time) AS island_id
  FROM flagged
)
SELECT account_id,
       MIN(attempt_time) AS incident_start,
       MAX(attempt_time) AS incident_end,
       COUNT(*) AS trigger_count,
       MAX(window_count) AS max_window_count
FROM islands
GROUP BY account_id, island_id
ORDER BY account_id, incident_start;