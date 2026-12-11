-- task07b.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T7b: Every merchant NOT reachable from any root, with a reason.
-- Walk up the parent chain from each merchant (deterministic: one parent per merchant).
-- Outcome: reach NULL -> ROOT (reachable, excluded); revisit self -> CYCLE;
-- revisit another node -> DESCENDANT_OF_CYCLE; hit a non-existent parent -> ORPHAN_PARENT.
-- Path-array repeat detection guarantees termination on any parent graph (no depth cap).

WITH RECURSIVE walkup AS (
  SELECT merchant_id AS start_id,
         merchant_id AS cur,
         ARRAY[merchant_id] AS path,
         NULL::text AS outcome
  FROM nb.merchants
  UNION ALL
  SELECT w.start_id,
         pm.parent_merchant_id,
         w.path || pm.parent_merchant_id,
         CASE
           WHEN pm.parent_merchant_id IS NULL THEN 'ROOT'
           WHEN pm.parent_merchant_id = ANY(w.path) THEN
             CASE WHEN pm.parent_merchant_id = w.start_id
                  THEN 'CYCLE' ELSE 'DESCENDANT_OF_CYCLE' END
           WHEN NOT EXISTS (SELECT 1 FROM nb.merchants x
                             WHERE x.merchant_id = pm.parent_merchant_id)
             THEN 'ORPHAN_PARENT'
           ELSE NULL
         END
  FROM walkup w
  JOIN nb.merchants pm ON pm.merchant_id = w.cur
  WHERE w.outcome IS NULL
)
SELECT start_id AS merchant_id,
       outcome AS reason
FROM walkup
WHERE outcome IS NOT NULL
  AND outcome <> 'ROOT'
ORDER BY start_id;