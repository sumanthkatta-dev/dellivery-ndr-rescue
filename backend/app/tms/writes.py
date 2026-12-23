"""Saved writes: the row is in the database before anything is sent to the TMS.

A row that is 'pending', 'unknown' or 'not_sent' is unfinished. It is only ever resent
with the same Idempotency-Key, and the caller must hold the chat's lock.
"""

import hashlib
import json
from datetime import date, datetime

from app.agent.dates import open_slots
from app.db import add_event

from .client import TMSClient
from .errors import RejectedError, TmsError
from .models import Outcome

UNFINISHED = ("pending", "unknown", "not_sent")


def idempotency_key(conversation_id, awb: str, action: str, payload: dict, decision: int) -> str:
    text = json.dumps([str(conversation_id), awb, action, payload, decision], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


async def save_reattempt(pool, conversation_id, day: date, slot: str) -> int:
    """Records a new confirmed choice and retires older unfinished ones, in one transaction.

    Returns the new write's id. Nothing has been sent when this returns.
    """
    async with pool.acquire() as db, db.transaction():
        chat = await db.fetchrow(
            "UPDATE conversations SET decision_number = decision_number + 1, state = 'writing' "
            "WHERE id = $1 RETURNING awb, decision_number", conversation_id)
        payload = {"date": day.isoformat(), "slot": slot, "note": ""}
        key = idempotency_key(conversation_id, chat["awb"], "reattempt", payload,
                              chat["decision_number"])
        await retire(db, conversation_id, UNFINISHED)
        write_id = await db.fetchval(
            "INSERT INTO tms_writes (conversation_id, decision_number, action, payload, "
            "idempotency_key, status) VALUES ($1, $2, 'reattempt', $3, $4, 'pending') "
            "RETURNING id", conversation_id, chat["decision_number"], json.dumps(payload), key)
        await add_event(db, conversation_id, "choice_confirmed", f"{payload['date']} {slot}")
    return write_id


async def retire(db, conversation_id, statuses) -> None:
    """Older choices in these states will never be sent again."""
    rows = await db.fetch(
        "UPDATE tms_writes SET status = 'superseded', updated_at = now() "
        "WHERE conversation_id = $1 AND status = ANY($2::text[]) RETURNING decision_number",
        conversation_id, list(statuses))
    for row in rows:
        await add_event(db, conversation_id, "write_superseded",
                        f"decision {row['decision_number']}")


async def send(pool, client: TMSClient, write_id: int, *, now: datetime,
               retry_base: float, resumed: bool = False) -> str:
    """Sends (or resends) one unfinished write and records what happened. Returns the status.

    resumed: the worker is finishing it, so a 409 or 422 is not believed without a read.
    """
    write = await pool.fetchrow(
        "SELECT w.*, c.awb FROM tms_writes w JOIN conversations c ON c.id = w.conversation_id "
        "WHERE w.id = $1", write_id)
    before = write["status"]
    if before not in UNFINISHED:
        return before

    payload = json.loads(write["payload"])
    # A 'pending' row found by a later call may have been sent just before a crash.
    maybe_sent = before == "unknown" or (before == "pending" and write["tries"] > 0)
    # Marked and counted BEFORE sending, so a crash from here on leaves a row we treat with care.
    await pool.execute("UPDATE tms_writes SET status = 'pending', tries = tries + 1, "
                       "updated_at = now() WHERE id = $1", write_id)

    try:
        if payload["slot"] not in open_slots(date.fromisoformat(payload["date"]), now):
            # Too late to send. It only counts if the TMS already has it.
            shipment = await client.get_shipment(write["awb"])
            booked = shipment.next_attempt
            same = booked and (booked.date, booked.slot) == (payload["date"], payload["slot"])
            status = "confirmed" if same else "rejected"
        else:
            result = await client.reattempt(
                write["awb"], date=payload["date"], slot=payload["slot"], note=payload["note"],
                idempotency_key=write["idempotency_key"], maybe_sent_before=maybe_sent or resumed)
            status = {Outcome.CONFIRMED: "confirmed", Outcome.MISMATCH: "mismatch",
                      Outcome.UNKNOWN: "unknown", Outcome.NOT_SENT: "not_sent"}[result.outcome]
    except RejectedError:
        status = "rejected"
    except TmsError:  # the check read failed: we still do not know
        status = "unknown" if maybe_sent else "not_sent"
    if status == "not_sent" and maybe_sent:
        status = "unknown"  # never forget that an earlier attempt may have been saved

    delay = min(retry_base * 2 ** min(write["tries"], 10), 300.0)
    async with pool.acquire() as db, db.transaction():
        await db.execute(
            "UPDATE tms_writes SET status = $2, next_try_at = now() + make_interval(secs => $3), "
            "updated_at = now() WHERE id = $1", write_id, status, delay)
        if status not in UNFINISHED:
            await add_event(db, write["conversation_id"], f"write_{status}",
                            f"decision {write['decision_number']}")
        # Only the latest choice may move the chat on, and only if it is still waiting for it.
        state = {"confirmed": "resolved", "rejected": "needs_ops", "mismatch": "needs_ops"}
        if status in state:
            await db.execute(
                "UPDATE conversations SET state = $3 WHERE id = $1 AND decision_number = $2 "
                "AND state = 'writing'",
                write["conversation_id"], write["decision_number"], state[status])
    return status
