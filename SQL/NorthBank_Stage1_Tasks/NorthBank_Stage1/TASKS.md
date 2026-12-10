# Stage 1 — Advanced SQL Tasks (T1–T10)

All tasks run against the NorthBank dataset (`northbank_public.tar.gz`). Read `DATASET.md` first. Every task depends on
the Ledger Rulebook (R1–R12).

## Submission contract (read this before you write any SQL)

* Write one file per task: `task01.sql` … `task10.sql`. Task 7 has two files,
  `task07a.sql` and `task07b.sql`. Templates are in `submission/`. Zip the files and send the
  archive to the bot (see `README.md`).
* A file may contain several statements. The rows returned by the **last** statement
  that returns rows are graded.
* The grader runs your files **in order** (01, 02, … 10) in one session with
  `search_path = work, nb, public`. Objects you create in earlier files (views, tables,
  indexes) can be used by later files.
* Make your files **re-runnable**: use `CREATE OR REPLACE`, `DROP … IF EXISTS` and
  `CREATE INDEX IF NOT EXISTS`. The grader runs them more than once.
* **The `nb` schema is read-only for the grader.** Create every object in `work`, including
  tables, views, materialized views and indexes. Statements that modify `nb` (for example,
  `CREATE INDEX ON nb.transactions`) fail with "permission denied", and that task scores 0.
  If you need an index, build a helper table in `work` and index that.
* Each task file has a hard time limit of 45 s, and `SET statement_timeout` won't change it.
* Column names, column order, types and row order must match the *Expected output*
  section exactly. Timestamps must be `timestamptz`. Money is `numeric` rounded as stated.
* **Your files are graded on data you have never seen.** The grader uses a hidden dataset
  produced by the same system (different numbers, different anomalies), plus extra edge cases.
  Everything in it is legal under the rulebook. A query that only works because of what the
  public data happens to look like will fail. Write from the rules.

---

## T1 — The canonical ledger and a data-quality report

**Business context.** Finance and Risk get different answers to "how much did we process
yesterday?". The cause is that everyone writes their own deduplication. You will build the
single canonical view that every downstream query uses.

**Problem statement.**
1. Create the view **`work.clean_transactions`**. It must contain exactly the rows that
   move money under R3, R4 and R6. It has every column of `nb.transactions` except
   `status`, plus two more:
   * `signed_amount numeric`, using the R5 convention
   * `business_date date`, using R1
2. In the same file, return the data-quality summary below.

**Source data.** `nb.transactions`, `nb.accounts`

**Expected output** (one row per issue, always all 6 rows, ordered by `issue`)

| column | type | definition |
|---|---|---|
| `issue` | text | one of the codes below |
| `row_count` | bigint | number of rows with this issue (0 if none) |

| issue | which rows to count |
|---|---|
| `DUPLICATE_RETRY` | posted, non-canonical rows whose amount **equals** the canonical row's amount |
| `IDEMPOTENCY_CONFLICT` | posted, non-canonical rows whose amount **differs** from the canonical row's amount |
| `ORPHAN_REVERSAL` | posted reversals (canonical under R4) whose `reversal_of_txn_id` does not exist |
| `POSTED_BEFORE_CREATED` | rows in `clean_transactions` with `posted_at < created_at` |
| `POSTED_AFTER_ACCOUNT_CLOSED` | rows in `clean_transactions` with `posted_at >` the account's `closed_at` |
| `REVERSAL_AMOUNT_MISMATCH` | reversals in `clean_transactions` whose amount differs from the referenced transaction's amount |

**Constraints.** The view must be a *view*, because downstream teams need it live. You may
also build materialised helpers (tables or materialized views) in `work` for later tasks.
If you do, document how they're refreshed.

**Acceptance criteria.**
* All 6 rows are present.
* The counts match the rulebook exactly.
* Running the file twice gives the same result.


---

## T2 — Daily USD volume per transaction type

**Business context.** The CFO's daily flash report. It has been wrong on weekends and on
ECB holidays since the bank launched in Uzbekistan.

**Problem statement.** For each business date and `txn_type`, give the number of canonical
posted transactions and their volume in USD, converted with R9.

**Source data.** `work.clean_transactions`, `nb.fx_rates`

**Expected output**, ordered by `business_date, txn_type`

| column | type |
|---|---|
| `business_date` | date |
| `txn_type` | text |
| `txn_count` | bigint |
| `volume_usd` | numeric, `round(sum(amount * rate), 2)` |

**Acceptance criteria.**
* Every business date in the period that has activity appears.
* There are no rows with NULL `volume_usd`.
* The result is invariant to duplicate FX loads.


---

## T3 — Overdraft breaches and recovery

**Business context.** Regulators require us to report every account that went past its
agreed overdraft, when that first happened, and when it was cured.

**Problem statement.** Walk each account's canonical postings in ledger order (`posted_at`,
then `txn_id`). After each posting, the running balance is `opening_balance` plus the
cumulative signed amount (R8). A **breach** happens when the running balance is
`< -overdraft_limit`. For every account with at least one breach, report the **first**
breach and the **first** later posting after which the balance is back to
`>= -overdraft_limit`.

**Expected output**, ordered by `account_id`

| column | type | definition |
|---|---|---|
| `account_id` | bigint | |
| `first_breach_txn_id` | bigint | the posting that caused the first breach |
| `first_breach_at` | timestamptz | its `posted_at` |
| `balance_at_breach` | numeric | running balance right after that posting |
| `recovered_at` | timestamptz | `posted_at` of the first later posting that ends with a balance `>= -overdraft_limit`. NULL if the account never recovers |

**Constraints.** Several postings can share the same `posted_at`. Your ordering must be
deterministic.


---

## T4 — Month-end reconciliation against the core ledger

**Business context.** External audit has asked us to prove that the core ledger's
month-end balances match the transaction log. Every difference must be explained.

**Problem statement.** Compute R8/R10 month-end balances for every account and month
(January–June 2025). Compare them with `nb.balance_snapshots` and report every exception:

| issue | condition |
|---|---|
| `MISMATCH` | a snapshot is expected and present, but `closing_balance <> computed balance` |
| `MISSING_SNAPSHOT` | a snapshot is expected but there is none |
| `UNEXPECTED_SNAPSHOT` | a snapshot exists although none is expected. That includes accounts that don't exist in `nb.accounts`, in which case `computed_balance` is NULL |

**Expected output**, ordered by `account_id, month_end`

| column | type | definition |
|---|---|---|
| `account_id` | bigint | |
| `month_end` | date | last calendar day of the month |
| `computed_balance` | numeric | your R10 balance |
| `snapshot_balance` | numeric | NULL when missing |
| `delta` | numeric | `snapshot_balance - computed_balance`. NULL when either is NULL |
| `issue` | text | |

**Acceptance criteria.**
* On a correct solution, the list is short (single digits to low tens of rows).
* Every row is a real break that you can explain in the defense.
* If you get thousands of rows, a rule is wrong.


---

## T5 — Purchase cohort retention

**Business context.** Product wants to know whether customers acquired since the January
campaign keep using their cards.

**Problem statement.**
* A customer's **cohort** is the business month of their first canonical posted
  `purchase`, across all of their accounts.
* A customer is **active** in a month if they have at least one canonical posted
  `purchase` in it.
* For every cohort and every month offset 0…5 that doesn't go past June 2025, report how
  many of the cohort's customers were active.

**Expected output**, ordered by `cohort_month, month_offset`

| column | type |
|---|---|
| `cohort_month` | date (first day of month) |
| `cohort_size` | bigint |
| `month_offset` | integer (0 = cohort month) |
| `active_customers` | bigint (0 when nobody was active, and the row must still be present) |
| `retention_pct` | numeric, `round(100.0 * active / size, 2)` |


---

## T6 — Top merchants per country and month

**Business context.** The partnerships team negotiates interchange rebates with each
market's top three merchants.

**Problem statement.**
* Compute merchant net volume (R12) per business month.
* Within each `(merchant.country, month)`, rank merchants by net volume, highest first,
  using **DENSE_RANK**, and keep ranks 1–3.
* `country_share` is the merchant's net volume divided by the total net volume of **all**
  merchants in that country and month.

**Expected output**, ordered by `country, month, merchant_rank, merchant_id`

| column | type |
|---|---|
| `country` | char(2) |
| `month` | date (first day of month) |
| `merchant_id` | integer |
| `merchant_rank` | bigint |
| `net_volume_usd` | numeric, 2 dp |
| `country_share` | numeric, 4 dp |


---

## T7 — Merchant hierarchy roll-up (recursive)

**Business context.** Merchants are organised as groups → brands → stores (up to 5
levels). Account managers need volume at every level. Last night's MDM import corrupted
part of the hierarchy, and nobody knows how badly.

**Problem statement.**

**(a) `task07a.sql`** covers every merchant reachable from a root (`parent_merchant_id IS NULL`):
* `own_net_usd` is the merchant's own net volume (R12) for the whole period.
* `subtree_net_usd` is its own volume plus that of all its descendants.

| column | type |
|---|---|
| `merchant_id` | integer |
| `root_merchant_id` | integer |
| `depth` | integer (root = 0) |
| `own_net_usd` | numeric, 2 dp (0 if no activity) |
| `subtree_net_usd` | numeric, 2 dp |

Order by `merchant_id`.

**(b) `task07b.sql`** lists every merchant that is **not** reachable from any root, with a reason:
* `CYCLE`: the merchant is itself part of a parent loop.
* `DESCENDANT_OF_CYCLE`: walking up its parents reaches a loop that it isn't part of.
* `ORPHAN_PARENT`: walking up its parents reaches a `parent_merchant_id` that doesn't exist.

| column | type |
|---|---|
| `merchant_id` | integer |
| `reason` | text |

Order by `merchant_id`.

**Constraints.** Your queries must terminate on *any* parent graph. Hard-coding a maximum
depth to stop recursion is not acceptable.


---

## T8 — AML fund tracing

**Business context.** Risk has raised `aml_alerts` on accounts that suddenly received
large deposits. Investigators need the "layering" chains: money moved quickly through
several accounts, with a little skimmed off at each hop.

**Problem statement.** Build chains of completed transfers (R11) for each alert:
* **Hop 1** is a transfer out of the alert account with an out-side `posted_at` in
  `[alert_ts, alert_ts + 72 h]`.
* **Hop n+1** is a transfer out of hop n's receiving account. Its out-side `posted_at` must
  be **strictly after** hop n's in-side `posted_at` and **no more than 24 h** after it
  (inclusive). Its amount must be between **50 % and 100 %** (inclusive) of hop n's amount.
* A chain may never revisit an account that's already in it, the alert account included.
* There are at most **5** hops.
* Report only chains with **at least 2 hops** that are **maximal**. A chain is maximal
  when no other chain for the same alert has its account path as a strict prefix.

**Expected output**, ordered by `alert_id, path`

| column | type | definition |
|---|---|---|
| `alert_id` | integer | |
| `path` | bigint[] | account ids, alert account first |
| `hops` | integer | |
| `first_out_at` | timestamptz | out-side posted_at of hop 1 |
| `last_in_at` | timestamptz | in-side posted_at of the last hop |
| `final_amount` | numeric | amount of the last hop |


---

## T9 — Card velocity rule (fraud)

**Business context.** The Fraud team wants to backtest the rule *"5 or more card purchase
attempts within 10 minutes"* before switching it on in real time. Attempts count whether
they succeeded or not. Gateway retries are **not** new attempts.

**Problem statement.**
* An **attempt** is one idempotency key (NULL key means the row is its own attempt) among
  `purchase` rows of **any** status.
* An attempt's time is the **earliest** `created_at` among its rows.
* An attempt **triggers** if the account has ≥ 5 attempts in the closed window
  `[t − 10 minutes, t]`, counting itself.
* Triggering attempts on the same account that are no more than 10 minutes apart
  (consecutive triggers, inclusive) belong to the same **incident**.

**Expected output**, ordered by `account_id, incident_start`

| column | type | definition |
|---|---|---|
| `account_id` | bigint | |
| `incident_start` | timestamptz | time of first triggering attempt |
| `incident_end` | timestamptz | time of last triggering attempt |
| `trigger_count` | bigint | number of triggering attempts |
| `max_window_count` | bigint | largest window count in the incident |


---

## T10 — Activity streaks (gaps and islands)

**Business context.** Marketing wants to reward the 100 most habitual customers.

**Problem statement.**
* An *active day* for a customer is a business date with at least one canonical posted
  `purchase` or `transfer_out` on any of their accounts.
* A *streak* is a run of consecutive active days.
* For each customer, take their longest streak. If two streaks are equally long, take the
  earliest.
* Return the top 100 customers by streak length, with ties broken by `customer_id`
  ascending.

**Expected output**, ordered by `streak_length DESC, customer_id`, 100 rows

| column | type |
|---|---|
| `customer_id` | integer |
| `streak_start` | date |
| `streak_end` | date |
| `streak_length` | bigint |
