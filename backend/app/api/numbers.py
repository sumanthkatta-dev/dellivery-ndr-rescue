"""The numbers page (idea.md section 10), counted from what is stored. Nothing is estimated.

A test chat is one made through the eval endpoints or the console's test chat.
"""

# From exchangerates.org.uk for 24 Dec 2026. Shown on the page beside the cost.
RUPEES_PER_DOLLAR, RATE_DATE = 92.87, "24 Dec 2026"

# One row per chat we messaged. "Rescued" needs a booking the TMS confirmed to us, either our
# own, or one already there when the customer's address or prepaid fix was saved. A return
# agreed later cancels it.
_CHATS = """
WITH chats AS (
  SELECT c.id, c.state, c.reason_code, c.dispute, c.ops_label, c.opted_out_at, m.first_at,
         w.outcome, w.outcome_at, w.fixed_at
  FROM conversations c
  JOIN LATERAL (SELECT min(created_at) AS first_at FROM messages
                WHERE conversation_id = c.id AND sender = 'agent') m ON m.first_at IS NOT NULL
  CROSS JOIN LATERAL (
    SELECT (array_agg(action ORDER BY id DESC)
              FILTER (WHERE action IN ('reattempt', 'rto')))[1] AS outcome,
           max(updated_at) FILTER (WHERE action IN ('reattempt', 'rto')) AS outcome_at,
           max(updated_at) FILTER (WHERE action IN ('address_update', 'prepaid')) AS fixed_at
    FROM tms_writes WHERE conversation_id = c.id AND status = 'confirmed') w
  WHERE ({scope}) AND ({tests} OR NOT (c.is_eval OR c.is_test))
), marked AS (
  SELECT *, opted_out_at IS NOT NULL OR state = 'resolved' AS resolved,
         COALESCE(outcome = 'reattempt'
                  OR (outcome IS NULL AND state = 'resolved' AND fixed_at IS NOT NULL),
                  false) AS rescued,
         COALESCE(opted_out_at, outcome_at, fixed_at) AS resolved_at
  FROM chats
)
"""

_TOTALS = """
SELECT count(*) AS contacted,
  count(*) FILTER (WHERE resolved) AS resolved,
  count(*) FILTER (WHERE NOT resolved) AS open,
  count(*) FILTER (WHERE rescued) AS rescued,
  count(*) FILTER (WHERE ops_label = 'Fixed, needs a slot') AS needs_slot,
  count(*) FILTER (WHERE opted_out_at IS NOT NULL) AS opted_out,
  count(*) FILTER (WHERE EXISTS (SELECT 1 FROM timeline_events e
        WHERE e.conversation_id = marked.id AND e.event = 'taken_over')) AS taken_over,
  count(*) FILTER (WHERE resolved AND resolved_at IS NOT NULL) AS timed,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM resolved_at - first_at) / 60)
    FILTER (WHERE resolved AND resolved_at IS NOT NULL) AS median_minutes
FROM marked
"""

_AI = """
SELECT count(*) AS calls, COALESCE(sum(a.cost_usd), 0) AS usd
FROM ai_calls a WHERE a.conversation_id IN (SELECT id FROM marked)
"""

_REASONS = """
SELECT reason_code AS reason, count(*) AS contacted,
  count(*) FILTER (WHERE dispute = 'nobody_called') AS nobody_called,
  count(*) FILTER (WHERE dispute = 'nobody_came') AS nobody_came,
  count(*) FILTER (WHERE dispute = 'never_refused') AS never_refused
FROM marked GROUP BY reason_code ORDER BY count(*) FILTER (WHERE dispute IS NOT NULL) DESC,
  count(*) DESC, reason_code
"""


async def figures(pool, scope: str, values: list, include_tests: bool) -> dict:
    """scope is the login's SQL condition on conversations c, with its values."""
    chats = _CHATS.format(scope=scope, tests="TRUE" if include_tests else "FALSE")
    async with pool.acquire() as db, db.transaction(isolation="repeatable_read", readonly=True):
        totals = await db.fetchrow(chats + _TOTALS, *values)
        ai = await db.fetchrow(chats + _AI, *values)
        reasons = await db.fetch(chats + _REASONS, *values)
    median = totals["median_minutes"]
    return {**dict(totals), "median_minutes": None if median is None else float(median),
            "ai_calls": ai["calls"], "ai_cost_inr": float(ai["usd"]) * RUPEES_PER_DOLLAR,
            "rupees_per_dollar": RUPEES_PER_DOLLAR, "rate_date": RATE_DATE,
            "reasons": [dict(row) for row in reasons], "include_tests": include_tests}
