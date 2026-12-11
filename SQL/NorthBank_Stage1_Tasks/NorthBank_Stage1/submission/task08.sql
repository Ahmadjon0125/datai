-- task08.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T8: AML fund tracing. Build maximal layering chains (>=2 hops, max 5) per alert.
-- A hop is a completed transfer (R11): transfer_out + transfer_in sharing transfer_group_id,
-- both canonical posted (clean_transactions). Hop 1 leaves the alert account with out-side
-- posted_at in [alert_ts, alert_ts+72h]. Hop n+1 leaves hop n's receiving account, its
-- out-side posted_at strictly after hop n's in-side posted_at and <= +24h, amount within
-- [50%,100%] of hop n's amount. No account may repeat. Report maximal chains only.

WITH RECURSIVE transfers AS (
  SELECT o.transfer_group_id,
         o.account_id  AS out_account,
         i.account_id AS in_account,
         o.amount     AS amount,
         o.posted_at  AS out_posted,
         i.posted_at  AS in_posted
  FROM work.clean_transactions o
  JOIN work.clean_transactions i
    ON i.transfer_group_id = o.transfer_group_id
   AND i.txn_type = 'transfer_in'
  WHERE o.txn_type = 'transfer_out'
),
chains AS (
  -- Hop 1: transfer out of the alert account.
  SELECT al.alert_id,
         ARRAY[al.account_id, t.in_account] AS path,
         1 AS hops,
         t.out_posted AS first_out_at,
         t.in_posted  AS last_in_at,
         t.amount      AS final_amount,
         t.in_account  AS cur_account
  FROM nb.aml_alerts al
  JOIN transfers t
    ON t.out_account = al.account_id
   AND t.out_posted >= al.alert_ts
   AND t.out_posted <= al.alert_ts + interval '72 hours'
   AND t.in_account <> al.account_id
  UNION ALL
  -- Hop n+1: transfer out of the previous hop's receiving account.
  SELECT c.alert_id,
         c.path || t.in_account,
         c.hops + 1,
         c.first_out_at,
         t.in_posted,
         t.amount,
         t.in_account
  FROM chains c
  JOIN transfers t
    ON t.out_account = c.cur_account
   AND t.out_posted > c.last_in_at
   AND t.out_posted <= c.last_in_at + interval '24 hours'
   AND t.amount >= 0.5 * c.final_amount
   AND t.amount <= c.final_amount
   AND c.hops < 5
   AND NOT (t.in_account = ANY(c.path))
)
SELECT c.alert_id,
       c.path,
       c.hops,
       c.first_out_at,
       c.last_in_at,
       c.final_amount
FROM chains c
WHERE c.hops >= 2
  AND NOT EXISTS (
    SELECT 1 FROM chains c2
    WHERE c2.alert_id = c.alert_id
      AND array_length(c2.path, 1) > array_length(c.path, 1)
      AND c2.path[1:array_length(c.path, 1)] = c.path
  )
ORDER BY c.alert_id, c.path;