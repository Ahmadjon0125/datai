-- task04.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T4: Month-end reconciliation against the core ledger.
-- R8/R10: computed balance at month M = opening_balance + sum of canonical posted
-- signed amounts with Tashkent business month <= M. A snapshot is expected for every
-- account opened before the first instant of M+1 and not closed before the first instant
-- of M (closed_at IS NULL counts as "not closed"). month_end = last calendar day of M.
-- Report MISMATCH / MISSING_SNAPSHOT / UNEXPECTED_SNAPSHOT exceptions only.

WITH months(ms, month_end) AS (
  VALUES (date '2025-01-01', date '2025-01-31'),
         (date '2025-02-01', date '2025-02-28'),
         (date '2025-03-01', date '2025-03-31'),
         (date '2025-04-01', date '2025-04-30'),
         (date '2025-05-01', date '2025-05-31'),
         (date '2025-06-01', date '2025-06-30')
),
-- Per-account monthly signed sums (business_date is already Asia/Tashkent).
monthly_sums AS (
  SELECT account_id, GREATEST(date_trunc('month', business_date)::date, DATE '2025-01-01') AS ms,
         SUM(signed_amount) AS amt
  FROM work.clean_transactions
  GROUP BY 1, 2
),
-- Full account x month grid with running cumulative balance.
grid AS (
  SELECT a.account_id, a.opening_balance, m.ms, m.month_end
  FROM nb.accounts a CROSS JOIN months m
),
filled AS (
  SELECT g.account_id, g.opening_balance, g.ms, g.month_end,
         COALESCE(ms.amt, 0) AS amt
  FROM grid g
  LEFT JOIN monthly_sums ms
    ON ms.account_id = g.account_id AND ms.ms = g.ms
),
computed AS (
  SELECT account_id, month_end,
         opening_balance + SUM(amt) OVER (
           PARTITION BY account_id ORDER BY ms
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
         ) AS computed_balance
  FROM filled
),
-- Expected set per R10 (literal rulebook reading).
expected AS (
  SELECT a.account_id, m.month_end,
         (a.opened_at < (m.ms + interval '1 month') AT TIME ZONE 'Asia/Tashkent'
          AND (a.closed_at IS NULL
               OR a.closed_at >= m.ms::timestamp AT TIME ZONE 'Asia/Tashkent')) AS is_expected
  FROM nb.accounts a CROSS JOIN months m
),
-- Union of all (account, month_end) pairs in expected set or in snapshots.
pairs AS (
  SELECT account_id, month_end FROM expected
  UNION
  SELECT account_id, month_end FROM nb.balance_snapshots
),
joined AS (
  SELECT p.account_id, p.month_end,
         c.computed_balance,
         s.closing_balance,
         COALESCE(e.is_expected, false) AS is_expected
  FROM pairs p
  LEFT JOIN expected e ON e.account_id = p.account_id AND e.month_end = p.month_end
  LEFT JOIN computed c ON c.account_id = p.account_id AND c.month_end = p.month_end
  LEFT JOIN nb.balance_snapshots s ON s.account_id = p.account_id AND s.month_end = p.month_end
)
SELECT account_id,
       month_end,
       computed_balance,
       closing_balance AS snapshot_balance,
       closing_balance - computed_balance AS delta,
       CASE
         WHEN closing_balance IS NULL AND is_expected THEN 'MISSING_SNAPSHOT'
         WHEN closing_balance IS NOT NULL AND NOT is_expected THEN 'UNEXPECTED_SNAPSHOT'
         WHEN closing_balance IS NOT NULL AND is_expected
              AND computed_balance <> closing_balance THEN 'MISMATCH'
       END AS issue
FROM joined
WHERE (closing_balance IS NULL AND is_expected)
   OR (closing_balance IS NOT NULL AND NOT is_expected)
   OR (closing_balance IS NOT NULL AND is_expected AND computed_balance <> closing_balance)
ORDER BY account_id, month_end;