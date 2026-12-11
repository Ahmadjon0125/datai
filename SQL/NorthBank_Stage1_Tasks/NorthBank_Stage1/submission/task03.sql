-- task03.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T3: Overdraft breaches and recovery.
-- Walk each account's canonical postings in ledger order (posted_at, then txn_id).
-- Running balance = opening_balance + cumulative signed amount (R8).
-- Breach: running balance < -overdraft_limit. Report the first breach and the first
-- later posting after which the balance is back to >= -overdraft_limit (NULL if never).

WITH flagged AS (
  SELECT c.account_id,
         c.txn_id,
         c.posted_at,
         a.opening_balance + SUM(c.signed_amount) OVER w AS running_balance,
         (a.opening_balance + SUM(c.signed_amount) OVER w) < -a.overdraft_limit AS is_breach,
         ROW_NUMBER() OVER w AS rn
  FROM work.clean_transactions c
  JOIN nb.accounts a ON a.account_id = c.account_id
  WINDOW w AS (PARTITION BY c.account_id ORDER BY c.posted_at, c.txn_id)
),
first_breach AS (
  SELECT DISTINCT ON (account_id)
         account_id, txn_id AS breach_txn_id, posted_at AS breach_at,
         running_balance AS balance_at_breach, rn AS breach_rn
  FROM flagged
  WHERE is_breach
  ORDER BY account_id, rn
),
recovery AS (
  SELECT DISTINCT ON (f.account_id)
         f.account_id, f.posted_at AS recovered_at
  FROM flagged f
  JOIN first_breach b ON b.account_id = f.account_id
  WHERE f.rn > b.breach_rn
    AND NOT f.is_breach
  ORDER BY f.account_id, f.rn
)
SELECT b.account_id,
       b.breach_txn_id AS first_breach_txn_id,
       b.breach_at AS first_breach_at,
       b.balance_at_breach,
       r.recovered_at
FROM first_breach b
LEFT JOIN recovery r ON r.account_id = b.account_id
ORDER BY b.account_id;