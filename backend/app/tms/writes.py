"""Saved writes: the row is in the database before anything is sent to the TMS.

A row that is 'pending', 'unknown' or 'not_sent' is unfinished. It is only ever resent
with the same Idempotency-Key, and the caller must hold the chat's lock.

One confirmed decision can hold two writes (a new address and a day). No booking is sent
while an address or prepaid fix in the chat is unfinished, whichever decision it came from.
A refused fix drops the bookings that were counting on it.
"""

import asyncio
import hashlib
import json
from datetime import date, datetime
from typing import Callable

from app.agent.dates import open_slots
from app.db import add_event

from .client import TMSClient
from .errors import OptedOutError, RejectedError, TmsError
from .models import Outcome

UNFINISHED = ("pending", "unknown", "not_sent")
# Labels that a confirmed booking or return settles. Damage, rudeness, "it was delivered" and a
# wish for a person stay until someone marks them done.
SETTLED_BY_BOOKING = ["Closed politely", "Fixed, needs a slot", "No reply",
                      "Customer disputes the reason"]
FIXES = ("address_update", "prepaid")  # a booking waits for these

# Which unfinished writes a new one makes out of date. Nothing retires an opt-out.
REPLACES = {
    "reattempt": ("reattempt", "rto"),
    "address_update": ("address_update", "rto"),
    "prepaid": ("prepaid", "rto"),
    "rto": ("reattempt", "address_update", "prepaid", "rto"),
    "opt_out": ("reattempt", "address_update", "prepaid", "rto"),
}


def idempotency_key(conversation_id, awb: str, action: str, payload: dict, decision: int) -> str:
    text = json.dumps([str(conversation_id), awb, action, payload, decision], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


class Blocked(Exception):
    """Opted out, or a person has the chat: nothing but an opt-out may be saved."""


async def save(pool, conversation_id, changes: list[tuple[str, dict]]) -> list[int]:
    """Records one confirmed decision and retires what it replaces, in one transaction.

    changes is [(action, payload), ...] in the order to send them. Returns the new writes'
    ids in that order. Nothing has been sent when this returns.
    """
    actions = [action for action, _ in changes]
    state = "opted_out" if "opt_out" in actions else "writing"
    async with pool.acquire() as db, db.transaction():
        held = await db.fetchrow(
            "SELECT opted_out_at, owner FROM conversations WHERE id = $1 FOR UPDATE", conversation_id)
        if (held["opted_out_at"] or held["owner"] == "human") and actions != ["opt_out"]:
            raise Blocked
        chat = await db.fetchrow(
            "UPDATE conversations SET decision_number = decision_number + 1, state = $2, "
            "opted_out_at = CASE WHEN $2 = 'opted_out' THEN COALESCE(opted_out_at, now()) "
            "ELSE opted_out_at END WHERE id = $1 RETURNING awb, decision_number",
            conversation_id, state)
        replaced = {old for action in actions for old in REPLACES[action]}
        await retire(db, conversation_id, UNFINISHED, replaced)
        ids = []
        for action, payload in changes:
            key = idempotency_key(conversation_id, chat["awb"], action, payload,
                                  chat["decision_number"])
            ids.append(await db.fetchval(
                "INSERT INTO tms_writes (conversation_id, decision_number, action, payload, "
                "idempotency_key, status) VALUES ($1, $2, $3, $4, $5, 'pending') RETURNING id",
                conversation_id, chat["decision_number"], action, json.dumps(payload), key))
            # Never the address in the timeline: only a day and slot, or the action's name.
            detail = (f"{payload['date']} {payload['slot']}" if action == "reattempt"
                      else action)
            await add_event(db, conversation_id, "choice_confirmed", detail)
    return ids


async def retire(db, conversation_id, statuses, actions=None) -> None:
    """Older choices in these states will never be sent again. Opt-outs are never retired.

    "not_sent" includes a write that was saved but never tried.
    """
    rows = await db.fetch(
        "UPDATE tms_writes SET status = 'superseded', updated_at = now() "
        "WHERE conversation_id = $1 AND action <> 'opt_out' "
        "AND ($3::text[] IS NULL OR action = ANY($3::text[])) "
        "AND (status = ANY($2::text[]) OR ('not_sent' = ANY($2::text[]) "
        "AND status = 'pending' AND tries = 0)) "
        "RETURNING decision_number, action",
        conversation_id, list(statuses), None if actions is None else list(actions))
    for row in rows:
        await add_event(db, conversation_id, "write_superseded",
                        f"decision {row['decision_number']}")
    fixes = {row["decision_number"] for row in rows if row["action"] in FIXES}
    for decision in fixes:
        await _drop_booking(db, conversation_id, decision)


async def _drop_booking(db, conversation_id, decision: int) -> None:
    """The fix this booking was waiting for will not happen, so neither will the booking."""
    dropped = await db.fetchval(
        "UPDATE tms_writes SET status = 'superseded', updated_at = now() "
        "WHERE conversation_id = $1 AND decision_number = $2 AND action = 'reattempt' "
        "AND status = ANY($3::text[]) RETURNING id", conversation_id, decision, list(UNFINISHED))
    if dropped:
        await add_event(db, conversation_id, "write_superseded", f"decision {decision}")


async def record_landed(pool, client: TMSClient, conversation_id) -> None:
    """Before writes are retired: mark the ones the TMS already has. Nothing is resent."""
    rows = await pool.fetch(
        "SELECT w.id, w.action, w.payload, w.decision_number, c.awb FROM tms_writes w "
        "JOIN conversations c ON c.id = w.conversation_id WHERE w.conversation_id = $1 "
        "AND w.action <> 'opt_out' AND (w.status = 'unknown' "
        "OR (w.status = 'pending' AND w.tries > 0))", conversation_id)
    if not rows:
        return
    try:
        shipment = await client.get_shipment(rows[0]["awb"], timeout=5.0)
    except TmsError:
        return
    for row in rows:
        if _shows(shipment, row["action"], json.loads(row["payload"])):
            await pool.execute("UPDATE tms_writes SET status = 'confirmed', updated_at = now() "
                               "WHERE id = $1", row["id"])
            await add_event(pool, conversation_id, "write_confirmed",
                            f"decision {row['decision_number']}")


def _shows(shipment, action: str, payload: dict) -> bool:
    if action == "reattempt":
        booked = shipment.next_attempt
        return bool(booked) and (booked.date, booked.slot) == (payload["date"], payload["slot"])
    if action == "address_update":
        return bool(shipment.address) and all(
            getattr(shipment.address, field) == value for field, value in payload.items())
    if action == "prepaid":
        return shipment.payment_mode in ("PREPAID_PENDING", "PREPAID")
    return shipment.status == "RTO_CONFIRMED"


async def _call(client: TMSClient, awb: str, action: str, payload: dict, **options):
    if action == "reattempt":
        return await client.reattempt(awb, **payload, **options)
    if action == "address_update":
        return await client.update_address(awb, **payload, **options)
    if action == "prepaid":
        return await client.switch_to_prepaid(awb, **options)
    if action == "rto":
        return await client.return_to_origin(awb, **payload, **options)
    return await client.opt_out(awb, **options)


async def send(pool, client: TMSClient, write_id: int, *, now: datetime,
               retry_base: float, resumed: bool = False, timeout: float | None = None,
               stopped: Callable[[], bool] | None = None,
               held: Callable[[], bool] | None = None) -> str:
    """Sends (or resends) one unfinished write and records what happened. Returns the status.

    resumed: the worker is finishing it, so a 409 or 422 is not believed without a read.
    """
    write = await pool.fetchrow(
        "SELECT w.*, c.awb, c.opted_out_at, c.owner FROM tms_writes w JOIN conversations c ON c.id = w.conversation_id "
        "WHERE w.id = $1", write_id)
    before, action = write["status"], write["action"]
    # A 'pending' row found by a later call may have been sent just before a crash.
    maybe_sent = before == "unknown" or (before == "pending" and write["tries"] > 0)
    if before not in UNFINISHED:
        return before
    if write["opted_out_at"] and action != "opt_out":  # STOP came in: send nothing else
        if write["tries"] == 0:
            await pool.execute("UPDATE tms_writes SET status = 'superseded', updated_at = now() "
                               "WHERE id = $1", write_id)
            return "superseded"
        return before  # it may have arrived: the opt-out handler checks, without resending
    if write["owner"] == "human" and action != "opt_out" and not maybe_sent:
        await retire(pool, write["conversation_id"], ("not_sent",), (action,))
        return "superseded"  # a person took over before it left

    if action == "reattempt" and await pool.fetchval(
            "SELECT 1 FROM tms_writes WHERE conversation_id = $1 AND action = ANY($3::text[]) "
            "AND (status = ANY($4::text[]) OR (decision_number = $2 AND status <> 'confirmed'))",
            write["conversation_id"], write["decision_number"], list(FIXES), list(UNFINISHED)):
        await pool.execute("UPDATE tms_writes SET next_try_at = now() + make_interval(secs => $2) "
                           "WHERE id = $1", write_id, retry_base)
        return before  # not its turn yet

    # A takeover stops anything that has not reached the TMS, retries too. What may be there is
    # finished with the same key.
    client.give_up = None if action == "opt_out" else (  # checked before every attempt
        lambda: bool(stopped and stopped()) or bool(not maybe_sent and held and held()))
    payload = json.loads(write["payload"])
    # Marked and counted BEFORE sending, so a crash from here on leaves a row we treat with care.
    await pool.execute("UPDATE tms_writes SET status = 'pending', tries = tries + 1, "
                       "updated_at = now() WHERE id = $1", write_id)

    booked_in_tms = False
    try:
        if action == "reattempt" and payload["slot"] not in open_slots(
                date.fromisoformat(payload["date"]), now):
            # Too late to send. It only counts if the TMS already has it.
            shipment = await client.get_shipment(write["awb"], timeout=timeout)
            booked = shipment.next_attempt
            same = booked and (booked.date, booked.slot) == (payload["date"], payload["slot"])
            status = "confirmed" if same else "rejected"
        else:
            result = await _call(client, write["awb"], action, payload,
                                 idempotency_key=write["idempotency_key"], timeout=timeout,
                                 maybe_sent_before=maybe_sent or resumed)
            status = {Outcome.CONFIRMED: "confirmed", Outcome.MISMATCH: "mismatch",
                      Outcome.UNKNOWN: "unknown", Outcome.NOT_SENT: "not_sent"}[result.outcome]
            # A fix does not book anything, but the delivery may have been booked before it.
            booked_in_tms = bool(action in FIXES and result.shipment
                                 and result.shipment.next_attempt)
    except OptedOutError:
        status = "confirmed" if action == "opt_out" else "rejected"  # already opted out
        await pool.execute(
            "UPDATE conversations SET state = 'opted_out', "
            "opted_out_at = COALESCE(opted_out_at, now()) WHERE id = $1", write["conversation_id"])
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
            if status != "confirmed" and action in FIXES:
                await _fix_failed(db, write["conversation_id"], write["decision_number"])
                if resumed:  # no reply is open to say it in, so remember to tell them
                    await db.execute(
                        "UPDATE conversations SET fix_notice = $2 "
                        "WHERE id = $1 AND opted_out_at IS NULL", write["conversation_id"], action)
            else:
                await _move_chat(db, write["conversation_id"], write_id, booked_in_tms)
                if status == "confirmed" and action in ("reattempt", "rto"):
                    await db.execute("UPDATE conversations SET ops_label = NULL WHERE id = $1 "
                                     "AND ops_label = ANY($2::text[])", write["conversation_id"],
                                     SETTLED_BY_BOOKING)
    return status


async def _fix_failed(db, conversation_id, decision: int) -> None:
    """Drop the bookings counting on this fix and send the chat to our team.

    A booking from an earlier decision that may already have reached the TMS is kept.
    """
    rows = await db.fetch(
        "UPDATE tms_writes SET status = 'superseded', updated_at = now() "
        "WHERE conversation_id = $1 AND action = 'reattempt' AND status = ANY($3::text[]) "
        "AND (decision_number >= $2 OR status = 'not_sent' "
        "OR (status = 'pending' AND tries = 0)) RETURNING decision_number",
        conversation_id, decision, list(UNFINISHED))
    for row in rows:
        await add_event(db, conversation_id, "write_superseded",
                        f"decision {row['decision_number']}")
    # Even if the customer has moved on to another choice. An opt-out is never overwritten.
    await db.execute("UPDATE conversations SET state = 'needs_ops' "
                     "WHERE id = $1 AND state <> 'opted_out'", conversation_id)


async def _move_chat(db, conversation_id, write_id: int, booked_in_tms: bool) -> None:
    """After a write finishes, move a chat that is still waiting, once nothing else is unfinished.

    Looks at the latest decision and at this write, which may be an older booking that was
    waiting for a fix. booked_in_tms: the shipment this fix returned already has a delivery.
    """
    if await db.fetchval(
            "SELECT 1 FROM tms_writes WHERE conversation_id = $1 AND status = ANY($2::text[])",
            conversation_id, list(UNFINISHED)):
        return
    writes = await db.fetch(
        "SELECT w.action, w.status FROM tms_writes w JOIN conversations c "
        "ON c.id = w.conversation_id WHERE w.conversation_id = $1 "
        "AND (w.decision_number = c.decision_number OR w.id = $2)", conversation_id, write_id)
    if any(w["status"] in ("rejected", "mismatch") for w in writes):
        # A refused change of day leaves the earlier booking standing. The refused write still
        # asks for a person's attention.
        kept = all(w["action"] == "reattempt" and w["status"] == "rejected" for w in writes) and (
            await db.fetchval(
                "SELECT action FROM tms_writes WHERE conversation_id = $1 AND status = 'confirmed' "
                "AND action IN ('reattempt', 'rto') ORDER BY id DESC LIMIT 1",
                conversation_id) == "reattempt")
        state = "resolved" if kept else "needs_ops"
    elif booked_in_tms or any(w["action"] in ("reattempt", "rto") and w["status"] == "confirmed"
                              for w in writes):
        state = "resolved"
    else:
        state = "collecting_details"  # a fix is saved, but there is no delivery day yet
    await db.execute("UPDATE conversations SET state = $2 WHERE id = $1 AND state = 'writing'",
                     conversation_id, state)


async def send_all(pool, client: TMSClient, write_ids: list[int], *, now: datetime,
                   retry_base: float,
                   stopped: Callable[[], bool] | None = None,
                   held: Callable[[], bool] | None = None) -> list[str]:
    """Sends one decision's writes in order, sharing one time limit. The worker does the rest."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + client.total_timeout
    statuses = []
    for write_id in write_ids:
        if (remaining := deadline - loop.time()) <= 0:
            break
        statuses.append(await send(pool, client, write_id, now=now, retry_base=retry_base,
                                   timeout=remaining, stopped=stopped, held=held))
    return statuses
