-- task01.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- task01 must also create the view work.clean_transactions (see TASKS.md, T1).

DROP VIEW  IF EXISTS work.clean_transactions;
DROP TABLE IF EXISTS work.posted_ranked;

CREATE TABLE work.posted_ranked AS
SELECT t.txn_id, t.account_id, t.merchant_id, t.txn_type, t.amount, t.currency,
       t.created_at, t.posted_at, t.source_system, t.idempotency_key,
       t.transfer_group_id, t.reversal_of_txn_id,
       ROW_NUMBER() OVER w AS rn, first_value(t.amount) OVER w AS canon_amount
FROM nb.transactions t
WHERE t.status = 'posted'
WINDOW w AS (PARTITION BY t.idempotency_key, CASE WHEN t.idempotency_key IS NULL THEN t.txn_id END ORDER BY t.created_at, t.txn_id);

ALTER TABLE work.posted_ranked ADD PRIMARY KEY (txn_id);
ANALYZE work.posted_ranked;

CREATE VIEW work.clean_transactions AS
SELECT r.txn_id, r.account_id, r.merchant_id, r.txn_type, r.amount, r.currency,
       r.created_at, r.posted_at, r.source_system, r.idempotency_key,
       r.transfer_group_id, r.reversal_of_txn_id,
       CASE WHEN r.txn_type IN ('purchase','transfer_out','fee')
            THEN -r.amount ELSE r.amount END AS signed_amount,
       (r.posted_at AT TIME ZONE 'Asia/Tashkent')::date AS business_date
FROM work.posted_ranked r
WHERE r.rn = 1
  AND NOT (r.txn_type = 'reversal'
           AND NOT EXISTS (SELECT 1 FROM nb.transactions o
                           WHERE o.txn_id = r.reversal_of_txn_id));

WITH counts AS (
  SELECT 'DUPLICATE_RETRY' AS issue, count(*) AS row_count
  FROM work.posted_ranked
  WHERE rn > 1 AND amount = canon_amount
  UNION ALL
  SELECT 'IDEMPOTENCY_CONFLICT', count(*)
  FROM work.posted_ranked
  WHERE rn > 1 AND amount <> canon_amount
  UNION ALL
  SELECT 'ORPHAN_REVERSAL', count(*)
  FROM work.posted_ranked r
  WHERE r.rn = 1 AND r.txn_type = 'reversal'
    AND NOT EXISTS (SELECT 1 FROM nb.transactions o
                    WHERE o.txn_id = r.reversal_of_txn_id)
  UNION ALL
  SELECT 'POSTED_BEFORE_CREATED', count(*)
  FROM work.clean_transactions
  WHERE posted_at < created_at
  UNION ALL
  SELECT 'POSTED_AFTER_ACCOUNT_CLOSED', count(*)
  FROM work.clean_transactions c
  JOIN nb.accounts a ON a.account_id = c.account_id
  WHERE c.posted_at > a.closed_at
  UNION ALL
  SELECT 'REVERSAL_AMOUNT_MISMATCH', count(*)
  FROM work.clean_transactions c
  JOIN nb.transactions o ON o.txn_id = c.reversal_of_txn_id
  WHERE c.txn_type = 'reversal' AND c.amount <> o.amount
)
SELECT issue, row_count
FROM counts
ORDER BY issue;