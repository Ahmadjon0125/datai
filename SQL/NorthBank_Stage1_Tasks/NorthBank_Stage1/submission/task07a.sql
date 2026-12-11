-- task07a.sql — see TASKS.md for the exact expected columns and order.
-- Create helper objects only in schema `work`. The LAST statement that returns rows is graded.

-- T7a: Merchant hierarchy roll-up. Every merchant reachable from a root
-- (parent_merchant_id IS NULL). own_net_usd = merchant's own net volume (R12, whole
-- period). subtree_net_usd = own + all descendants. Cycle-safe recursion via path array
-- (no hard-coded depth limit).

-- R9 rate lookup (dedupe by latest loaded_at; ECB -> INTERNAL -> most recent before date).
WITH RECURSIVE latest AS (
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
-- Net volume per merchant for the whole period (R12): purchase - refund - reversal.
own_net AS (
  SELECT c.merchant_id,
         SUM(c.amount * rt.rate *
             CASE c.txn_type WHEN 'purchase' THEN 1
                            WHEN 'refund' THEN -1
                            WHEN 'reversal' THEN -1 END) AS own_net
  FROM work.clean_transactions c
  JOIN rate rt ON rt.business_date = c.business_date AND rt.currency = c.currency
  WHERE c.txn_type IN ('purchase', 'refund', 'reversal')
    AND c.merchant_id IS NOT NULL
  GROUP BY c.merchant_id
),
-- Downward traversal from every root; each node has a single parent so it is visited once.
-- Path array guards against any pathological graph (terminates on any parent graph).
tree AS (
  SELECT merchant_id, merchant_id AS root_merchant_id, 0 AS depth,
         ARRAY[merchant_id] AS path
  FROM nb.merchants
  WHERE parent_merchant_id IS NULL
  UNION ALL
  SELECT c.merchant_id, t.root_merchant_id, t.depth + 1, t.path || c.merchant_id
  FROM tree t
  JOIN nb.merchants c ON c.parent_merchant_id = t.merchant_id
  WHERE NOT c.merchant_id = ANY(t.path)
)
SELECT t.merchant_id,
       t.root_merchant_id,
       t.depth,
       round(COALESCE(o.own_net,0), 2) AS own_net_usd,
       round(COALESCE(o.own_net,0) + COALESCE(SUM(o2.own_net) FILTER (WHERE t2.merchant_id <> t.merchant_id), 0), 2)
         AS subtree_net_usd
FROM tree t
LEFT JOIN own_net o ON o.merchant_id = t.merchant_id
LEFT JOIN tree t2 ON t.merchant_id = ANY(t2.path)
LEFT JOIN own_net o2 ON o2.merchant_id = t2.merchant_id
GROUP BY t.merchant_id, t.root_merchant_id, t.depth, o.own_net
ORDER BY t.merchant_id;