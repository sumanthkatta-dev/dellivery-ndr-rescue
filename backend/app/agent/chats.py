"""The conversation: what to do with each message. One lock per chat keeps them in order."""

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from datetime import date, datetime
from typing import Callable

from app.db import add_event
from app.keys import KeyBox
from app.tms import writes
from app.tms.client import TMSClient
from app.tms.errors import TmsError

from .dates import open_days, open_slots, show
from .reader import Reader, Reading
from .templates import render

log = logging.getLogger(__name__)


class ShipmentNotFound(Exception):
    pass


class ChatNotFound(Exception):
    pass


def either(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} or {words[-1]}"


class Chats:
    def __init__(self, pool, keys: KeyBox, reader: Reader,
                 make_client: Callable[[str], TMSClient],
                 now: Callable[[], datetime], retry_base: float = 5.0):
        self.pool = pool
        self.keys = keys
        self.reader = reader
        self.make_client = make_client
        self.now = now
        self.retry_base = retry_base
        # In memory, so this relies on there being ONE server process (as the limiter does).
        self._locks: defaultdict[uuid.UUID, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ---------- the two things the eval endpoints do ----------

    async def start(self, awb: str, api_key: str) -> tuple[uuid.UUID, list[str]]:
        ndr = await self.make_client(api_key).get_ndr(awb)
        fingerprint = self.keys.fingerprint(api_key)
        existing = await self.pool.fetchval(
            "SELECT id FROM conversations WHERE tms_key_hash = $1 AND awb = $2", fingerprint, awb)
        if ndr is None and existing is None:
            raise ShipmentNotFound
        # One chat per key and AWB: starting again reuses it and keeps counting decisions.
        chat_id = await self.pool.fetchval(
            "INSERT INTO conversations (id, tms_key_hash, tms_key_encrypted, awb, reason_code, "
            "state) VALUES ($1, $2, $3, $4, $5, 'waiting_for_customer') "
            "ON CONFLICT (tms_key_hash, awb) DO UPDATE SET "
            "tms_key_encrypted = EXCLUDED.tms_key_encrypted, last_message_at = now() "
            "RETURNING id",
            uuid.uuid4(), fingerprint, self.keys.encrypt(api_key), awb,
            ndr.reason_code if ndr else "UNKNOWN")

        async with self._locks[chat_id]:
            chat = await self._chat(chat_id)
            if chat["state"] == "opted_out":
                return chat_id, []
            await self._update(chat_id, state="waiting_for_customer", draft_date=None,
                               draft_slot=None, unclear_count=0)
            await add_event(self.pool, chat_id, "conversation_opened", chat["reason_code"])
            reply = await self._say(chat_id, "opening", awb=awb)
            await self._record(chat_id, "agent", reply)
            return chat_id, [reply]

    async def message(self, chat_id: uuid.UUID, text: str) -> list[str]:
        async with self._locks[chat_id]:  # taken first, so messages keep their arrival order
            chat = await self._chat(chat_id)
            await self._record(chat_id, "customer", text)
            await self.pool.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = $1", chat_id)
            if chat["state"] == "opted_out":
                return []
            reply = await self._reply(chat, text)
            await self._record(chat_id, "agent", reply)
            return [reply]

    # ---------- deciding what to say ----------

    async def _reply(self, chat, text: str) -> str:
        chat_id, state, now = chat["id"], chat["state"], self.now()
        reading = await self.reader.read(text, now.date())
        latest = await self._latest_write(chat_id)
        wants_a_time = bool(reading.day or reading.far_day or reading.slot
                            or reading.rejected_days or reading.rejected_slots)

        if state == "needs_ops" and not (reading.day or reading.slot):
            failed = latest and latest["status"] in ("rejected", "mismatch")
            return await self._say(chat_id, "failed" if failed else "needs_ops")

        if not reading.understood:
            if state in ("writing", "resolved") and latest:
                return await self._report(chat_id, latest)
            count = chat["unclear_count"] + 1
            await self._update(chat_id, unclear_count=count)
            if count >= 2:
                return await self._hand_over(chat_id)
            if state == "confirming":
                return await self._say(chat_id, "yes_or_no", day=show(chat["draft_date"]),
                                       slot=chat["draft_slot"])
            return await self._say(chat_id, "ask_both")
        await self._update(chat_id, unclear_count=0)

        # "Yes, tomorrow evening" agrees if it repeats the choice we asked about.
        agrees = (reading.yes and not reading.far_day
                  and not reading.rejected_days and not reading.rejected_slots
                  and reading.day in (None, chat["draft_date"])
                  and reading.slot in (None, chat["draft_slot"]))
        if state == "confirming" and agrees:
            return await self._confirm(chat, now, latest)
        if wants_a_time:
            return await self._choose(chat, reading, now, latest)
        if reading.yes:
            if latest:
                return await self._report(chat_id, latest)
            return await self._say(chat_id, "ask_both")
        # a plain "no"
        if state in ("confirming", "collecting_details"):
            await writes.retire(self.pool, chat_id, ("not_sent",))
            await self._update(chat_id, state="collecting_details", draft_date=None,
                               draft_slot=None)
            return await self._say(chat_id, "ask_both")
        return await self._hand_over(chat_id)  # they may not want it: not handled yet

    async def _choose(self, chat, reading: Reading, now: datetime, latest) -> str:
        """Merge the message into the draft, check the rules, and ask for what is missing."""
        chat_id = chat["id"]
        day: date | None = chat["draft_date"]
        slot: str | None = chat["draft_slot"]
        if day in reading.rejected_days:
            day = None
        if slot in reading.rejected_slots:
            slot = None
        day = reading.day or day
        slot = reading.slot or slot
        if reading.far_day:
            day = None

        # A choice they have moved away from must not be sent if it has not left yet.
        if latest and (day, slot) != self._choice(latest):
            await writes.retire(self.pool, chat_id, ("not_sent",))

        days = either([show(d) for d in open_days(now)])
        if reading.far_day or (day and not open_slots(day, now)):
            await self._update(chat_id, state="collecting_details", draft_date=None,
                               draft_slot=slot)
            return await self._say(chat_id, "bad_day", days=days)
        if day and slot and slot not in open_slots(day, now):
            await self._update(chat_id, state="collecting_details", draft_date=day,
                               draft_slot=None)
            return await self._say(chat_id, "bad_slot", day=show(day),
                                   slots=either(open_slots(day, now)))
        await self._update(chat_id, state="confirming" if day and slot else "collecting_details",
                           draft_date=day, draft_slot=slot)
        if day and slot:
            return await self._say(chat_id, "confirm", day=show(day), slot=slot)
        if day:
            return await self._say(chat_id, "ask_slot", day=show(day),
                                   slots=either(open_slots(day, now)))
        if slot:
            return await self._say(chat_id, "ask_day", slot=slot, days=days)
        return await self._say(chat_id, "ask_both")

    async def _confirm(self, chat, now: datetime, latest) -> str:
        chat_id, day, slot = chat["id"], chat["draft_date"], chat["draft_slot"]
        if slot not in open_slots(day, now):  # time has passed since we asked
            return await self._choose(chat, Reading(), now, latest)

        if latest and self._choice(latest) == (day, slot):
            if latest["status"] == "confirmed":
                await self._update(chat_id, state="resolved")
                return await self._say(chat_id, "already_booked", day=show(day), slot=slot)
            if latest["status"] in writes.UNFINISHED:  # the worker is already on it
                await self._update(chat_id, state="writing")
                return await self._say(chat_id, "processing", day=show(day), slot=slot)

        client = await self._client(chat_id)
        if client is None:
            return await self._hand_over(chat_id)
        if latest and latest["status"] in ("pending", "unknown"):
            await self._check_before_retiring(client, chat, latest)

        payload = {"date": day.isoformat(), "slot": slot, "note": ""}
        [write_id] = await writes.save(self.pool, chat_id, [("reattempt", payload)])
        await writes.send(self.pool, client, write_id, now=now, retry_base=self.retry_base)
        write = await self._latest_write(chat_id)
        if write["status"] == "confirmed":
            return await self._say(chat_id, "booked", day=show(day), slot=slot)
        return await self._report(chat_id, write)

    async def _check_before_retiring(self, client: TMSClient, chat, old) -> None:
        """Record whether the older choice reached the TMS. It is never resent either way."""
        day, slot = self._choice(old)
        try:
            booked = (await client.get_shipment(chat["awb"], timeout=5.0)).next_attempt
        except TmsError:
            return
        if booked and (booked.date, booked.slot) == (day.isoformat(), slot):
            await self.pool.execute("UPDATE tms_writes SET status = 'confirmed', "
                                    "updated_at = now() WHERE id = $1", old["id"])
            await add_event(self.pool, chat["id"], "write_confirmed",
                            f"decision {old['decision_number']}")

    async def _report(self, chat_id, write) -> str:
        day, slot = self._choice(write)
        name = {"confirmed": "already_booked", "rejected": "failed", "mismatch": "failed",
                "superseded": "ask_both"}.get(write["status"], "processing")
        return await self._say(chat_id, name, day=show(day), slot=slot)

    async def _hand_over(self, chat_id) -> str:
        await writes.retire(self.pool, chat_id, ("not_sent",))
        await self._update(chat_id, state="needs_ops")
        await add_event(self.pool, chat_id, "needs_ops")
        return await self._say(chat_id, "needs_ops")

    # ---------- background work ----------

    async def finish_due_writes(self) -> None:
        rows = await self.pool.fetch(
            "SELECT id, conversation_id FROM tms_writes WHERE status = ANY($1::text[]) "
            "AND next_try_at <= now() ORDER BY next_try_at, id LIMIT 20", list(writes.UNFINISHED))
        await asyncio.gather(*(self._finish(row["id"], row["conversation_id"]) for row in rows))

    async def _finish(self, write_id: int, chat_id) -> None:
        try:
            async with self._locks[chat_id]:
                # Look again: a chat message may have dealt with it while we waited.
                due = await self.pool.fetchval(
                    "SELECT 1 FROM tms_writes WHERE id = $1 AND status = ANY($2::text[]) "
                    "AND next_try_at <= now()", write_id, list(writes.UNFINISHED))
                client = await self._client(chat_id) if due else None
                if client:
                    await writes.send(self.pool, client, write_id, now=self.now(),
                                      retry_base=self.retry_base, resumed=True)
        except Exception as error:  # one bad write must not stop the others
            log.error("write %s not finished: %s", write_id, type(error).__name__)

    async def forget_old_keys(self) -> None:
        await self.pool.execute(
            "UPDATE conversations c SET tms_key_encrypted = NULL "
            "WHERE tms_key_encrypted IS NOT NULL "
            "AND last_message_at < now() - interval '24 hours' "
            "AND NOT EXISTS (SELECT 1 FROM tms_writes w WHERE w.conversation_id = c.id "
            "AND w.status = ANY($1::text[]))", list(writes.UNFINISHED))

    # ---------- small helpers ----------

    async def _chat(self, chat_id):
        chat = await self.pool.fetchrow("SELECT * FROM conversations WHERE id = $1", chat_id)
        if chat is None:
            raise ChatNotFound
        return chat

    async def _client(self, chat_id) -> TMSClient | None:
        api_key = self.keys.decrypt((await self._chat(chat_id))["tms_key_encrypted"])
        return self.make_client(api_key) if api_key else None

    async def _update(self, chat_id, **columns) -> None:
        # Column names come only from this file, never from a request.
        sets = ", ".join(f"{name} = ${n}" for n, name in enumerate(columns, start=2))
        await self.pool.execute(f"UPDATE conversations SET {sets} WHERE id = $1",
                                chat_id, *columns.values())

    async def _latest_write(self, chat_id):
        return await self.pool.fetchrow(
            "SELECT * FROM tms_writes WHERE conversation_id = $1 "
            "ORDER BY decision_number DESC LIMIT 1", chat_id)

    @staticmethod
    def _choice(write) -> tuple[date, str]:
        payload = json.loads(write["payload"])
        return date.fromisoformat(payload["date"]), payload["slot"]

    async def _say(self, chat_id, template: str, **values) -> str:
        rows = await self.pool.fetch(
            "SELECT text FROM messages WHERE conversation_id = $1 AND sender = 'agent'", chat_id)
        return render(template, {row["text"] for row in rows}, **values)

    async def _record(self, chat_id, sender: str, text: str) -> None:
        await self.pool.execute(
            "INSERT INTO messages (conversation_id, sender, text) VALUES ($1, $2, $3)",
            chat_id, sender, text)
