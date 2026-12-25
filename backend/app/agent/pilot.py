"""The pilot: we message first, remind once, then hand to our team.

Who: only sandbox orders whose customer name is our marker, that failed after PILOT_SINCE, at
most PILOT_LIMIT of them ever. No message is sent between 21:00 and 09:00 IST. All TMS calls
here are "background", so live chats go first.
"""

import logging
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.db import add_event
from app.tms.errors import TmsError

from . import language
from .chats import FINISHED, Chats
from .dates import IST
from .templates import TEXTS, OutOfWordings, render_pair

log = logging.getLogger(__name__)

TARGET = timedelta(minutes=30)   # "first contact within 30 minutes of the failed attempt"
SETTLE = timedelta(minutes=2)    # a test chat being created must not be picked up
TIMEOUT = 90.0                   # background calls may queue behind live ones
OPEN = ("waiting_for_customer", "collecting_details", "confirming")


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    marker: str
    since: datetime
    limit: int
    scan_seconds: int = 300
    remind_after: timedelta = timedelta(minutes=60)
    ops_after: timedelta = timedelta(minutes=60)
    quiet_from: int = 21
    quiet_until: int = 9


def settings_from(env) -> Settings | None:
    """None switches the pilot off: something needed is missing, or something cannot be read."""
    given = {name: (env.get(name) or "").strip() for name in
             ("PILOT_MARKER", "PILOT_SINCE", "PILOT_LIMIT", "TMS_API_KEY")}
    if not any(given[name] for name in ("PILOT_MARKER", "PILOT_SINCE", "PILOT_LIMIT")):
        return None  # not asked for

    def number(name: str, default: int, lowest: int, highest: int) -> int:
        value = int((env.get(name) or "").strip() or default)
        if not lowest <= value <= highest:
            raise ValueError(name)
        return value

    try:
        if not all(given.values()):
            raise ValueError("a required setting is missing")
        since = datetime.fromisoformat(given["PILOT_SINCE"])
        if since.tzinfo is None:
            raise ValueError("PILOT_SINCE needs a time zone, like +05:30")
        limit = int(given["PILOT_LIMIT"])
        if limit < 1:
            raise ValueError("PILOT_LIMIT")
        return Settings(
            api_key=given["TMS_API_KEY"], marker=given["PILOT_MARKER"], since=since, limit=limit,
            scan_seconds=number("PILOT_SCAN_SECONDS", 300, 30, 3600),
            remind_after=timedelta(minutes=number("REMINDER_AFTER_MINUTES", 60, 1, 1440)),
            ops_after=timedelta(minutes=number("NEEDS_OPS_AFTER_MINUTES", 60, 1, 1440)),
            quiet_from=number("QUIET_FROM_HOUR", 21, 0, 23),
            quiet_until=number("QUIET_UNTIL_HOUR", 9, 0, 23))
    except ValueError:  # the values are not logged: one of them is a key
        log.error("pilot is OFF: check the PILOT_ and reminder settings and TMS_API_KEY")
        return None


class Pilot:
    def __init__(self, chats: Chats, settings: Settings):
        self.chats = chats
        self.settings = settings
        self.pool = chats.pool
        self.key_hash = chats.keys.fingerprint(settings.api_key)

    def quiet(self, moment: datetime) -> bool:
        hour, start, end = moment.astimezone(IST).hour, self.settings.quiet_from, \
            self.settings.quiet_until
        if start <= end:
            return start <= hour < end
        return hour >= start or hour < end

    def night_began(self, now: datetime) -> datetime:
        """When the current quiet hours started."""
        start = now.astimezone(IST).replace(hour=self.settings.quiet_from, minute=0, second=0,
                                            microsecond=0)
        return start if start <= now else start - timedelta(days=1)

    async def round(self) -> None:
        """One pass. A step that fails is tried again next time and does not stop the others."""
        for step in (self.find, self.contact, self.follow_up):
            try:
                await step()
            except Exception as error:
                log.error("pilot %s skipped: %s", step.__name__, type(error).__name__)

    # ---------- find new failed orders ----------

    async def find(self) -> None:
        """The list is long and not sorted, but new orders land at the end. So we read the
        first page (it says how long the list is) and the last two."""
        client = self.chats.make_client(self.settings.api_key)

        async def page(number: int):
            return await client.list_ndrs(page=number, background=True, timeout=TIMEOUT)

        first = await page(1)
        last = math.ceil(first.total / first.per_page)
        listed = list(first.data)
        for number in (last - 1, last):
            if number > 1:
                listed += (await page(number)).data

        now = self.chats.now()
        new = []
        for ndr in listed:
            if not ndr.customer or ndr.customer.name != self.settings.marker or not ndr.attempted_at:
                continue
            attempted = datetime.fromisoformat(ndr.attempted_at)
            if self.settings.since <= attempted <= now - SETTLE:
                new.append((attempted, ndr.awb))
        for attempted, awb in sorted(new):
            # One statement: never an order that has a chat, never more than the limit.
            await self.pool.execute(
                "INSERT INTO pilot_orders (tms_key_hash, awb, attempted_at, held) "
                "SELECT $1, $2, $3, $4 WHERE (SELECT count(*) FROM pilot_orders) < $5 "
                "AND NOT EXISTS (SELECT 1 FROM conversations WHERE tms_key_hash = $1 AND awb = $2) "
                "ON CONFLICT DO NOTHING",
                self.key_hash, awb, attempted, self.quiet(attempted), self.settings.limit)

    # ---------- the first message ----------

    async def contact(self) -> None:
        now = self.chats.now()
        if self.quiet(now):
            # Held means night stopped us. An order already late by nightfall stays a daytime miss.
            await self.pool.execute(
                "UPDATE pilot_orders SET held = true WHERE contacted_at IS NULL "
                "AND skipped IS NULL AND attempted_at > $1", self.night_began(now) - TARGET)
            return
        client = self.chats.make_client(self.settings.api_key)
        for row in await self.pool.fetch(
                "SELECT awb FROM pilot_orders WHERE tms_key_hash = $1 AND contacted_at IS NULL "
                "AND skipped IS NULL ORDER BY attempted_at", self.key_hash):
            try:
                await self._contact_one(client, row["awb"])
            except TmsError as error:  # tried again next round; the others are not held up
                log.error("pilot order not messaged: %s", type(error).__name__)

    async def _contact_one(self, client, awb: str) -> None:
        ndr = await client.get_ndr(awb, background=True, timeout=TIMEOUT)
        if ndr is None:
            return await self._skip(awb, "no longer a failed order")
        shipment = await client.get_shipment(awb, background=True, timeout=TIMEOUT)
        if shipment.opted_out:
            await self._skip(awb, "opted out")
        elif shipment.status in FINISHED or shipment.next_attempt:
            await self._skip(awb, "already dealt with")
        elif not self.quiet(self.chats.now()):  # the reads may have waited past 21:00
            await self._open(ndr)

    async def _skip(self, awb: str, why: str) -> None:
        await self.pool.execute("UPDATE pilot_orders SET skipped = $3 "
                                "WHERE tms_key_hash = $1 AND awb = $2", self.key_hash, awb, why)

    async def _open(self, ndr) -> None:
        """The chat, its first message and "contacted" are saved together or not at all."""
        keys, customer = self.chats.keys, ndr.customer
        phone = keys.phone_hash(customer.phone)
        spoken = language.from_tms(customer.preferred_language)
        known = f"opening_{ndr.reason_code}"
        said, english = render_pair(known if known in TEXTS else "opening", set(), spoken,
                                    awb=ndr.awb)
        about_address = ndr.reason_code == "ADDRESS_ISSUE"
        async with self.pool.acquire() as db, db.transaction():
            chat_id = await db.fetchval(
                "INSERT INTO conversations (id, tms_key_hash, tms_key_encrypted, awb, reason_code, "
                "state, is_eval, is_pilot, city, phone_hash, phone_last2, name_encrypted, "
                "language, draft_action) "
                "SELECT $1, $2, $3, $4, $5, $6, false, true, $7, $8, $9, $10, $11, $12 "
                "WHERE NOT EXISTS (SELECT 1 FROM opt_outs WHERE phone_hash = $8) "
                "ON CONFLICT (tms_key_hash, awb) DO NOTHING RETURNING id",
                uuid.uuid4(), self.key_hash, keys.encrypt(self.settings.api_key), ndr.awb,
                ndr.reason_code,
                "collecting_details" if about_address else "waiting_for_customer",
                ndr.address.city if ndr.address else None, phone,
                "".join(c for c in customer.phone or "" if c.isdigit())[-2:] or None,
                keys.encrypt(customer.name), spoken,
                "address_update" if about_address else None)
            if chat_id is None:
                await db.execute(
                    "UPDATE pilot_orders SET skipped = 'opted out or already has a chat' "
                    "WHERE tms_key_hash = $1 AND awb = $2", self.key_hash, ndr.awb)
                return
            await add_event(db, chat_id, "conversation_opened", ndr.reason_code)
            await db.execute(
                "INSERT INTO messages (conversation_id, sender, text, english) "
                "VALUES ($1, 'agent', $2, $3)", chat_id, said,
                english if english != said else None)
            await db.execute(
                "UPDATE pilot_orders SET conversation_id = $3, contacted_at = now() "
                "WHERE tms_key_hash = $1 AND awb = $2", self.key_hash, ndr.awb, chat_id)

    # ---------- no reply ----------

    async def _quiet_chat(self, chat_id=None) -> list:
        """Pilot chats where our side spoke last and the agent may still act."""
        return await self.pool.fetch(
            "SELECT c.*, m.id AS last_id, now() - m.created_at AS silent, "
            "now() - c.reminder_sent_at AS since_reminder, "
            "EXISTS (SELECT 1 FROM messages r WHERE r.conversation_id = c.id "
            "AND r.sender = 'customer' AND r.created_at > c.reminder_sent_at) AS replied "
            "FROM conversations c JOIN LATERAL (SELECT id, sender, created_at FROM messages "
            "WHERE conversation_id = c.id ORDER BY id DESC LIMIT 1) m ON m.sender <> 'customer' "
            "WHERE c.is_pilot AND NOT c.is_eval AND c.owner = 'agent' AND c.opted_out_at IS NULL "
            "AND c.state = ANY($1::text[]) AND ($2::uuid IS NULL OR c.id = $2)",
            list(OPEN), chat_id)

    def _due(self, chat) -> str | None:
        """"remind", "give_up" or nothing yet. One reminder for each chat."""
        remind_after, ops_after = self.settings.remind_after, self.settings.ops_after
        if chat["reminder_sent_at"] is None:
            late = chat["silent"] >= remind_after and not self.quiet(self.chats.now())
            return "remind" if late else None
        if chat["replied"]:  # they answered, then went quiet again: no second reminder
            return "give_up" if chat["silent"] >= remind_after + ops_after else None
        return "give_up" if chat["since_reminder"] >= ops_after else None

    async def follow_up(self) -> None:
        for found in await self._quiet_chat():
            if not self._due(found):
                continue
            chat_id = found["id"]
            client = await self.chats._client(chat_id)
            shipment = None
            if client:  # read before taking the chat's lock: a customer must not wait for this
                try:
                    shipment = await client.get_shipment(found["awb"], background=True,
                                                         timeout=TIMEOUT)
                except TmsError:
                    continue  # we cannot check for an opt-out, so we send nothing now
            async with self.chats._locks[chat_id]:
                now = await self._quiet_chat(chat_id)  # look again: things may have changed
                if not now or now[0]["last_id"] != found["last_id"]:
                    continue
                if shipment and shipment.opted_out:
                    await self.pool.execute(
                        "UPDATE conversations SET state = 'opted_out', opted_out_at = now() "
                        "WHERE id = $1", chat_id)
                elif shipment is None or shipment.status in FINISHED:
                    await self._give_up(now[0])
                elif self._due(now[0]) == "remind":
                    await self._remind(now[0])
                elif self._due(now[0]) == "give_up":
                    await self._give_up(now[0])

    async def _remind(self, chat) -> None:
        """The message and "reminder sent" are saved together, so a restart cannot repeat it."""
        chat_id = chat["id"]
        try:
            text = await self.chats._reminder(chat)
        except OutOfWordings:
            return await self._give_up(chat)
        async with self.pool.acquire() as db, db.transaction():
            # STOP and takeover do not wait for the lock, so this checks them once more.
            mine = await db.fetchval(
                "UPDATE conversations SET reminder_sent_at = now(), last_message_at = now() "
                "WHERE id = $1 AND owner = 'agent' AND opted_out_at IS NULL "
                "AND reminder_sent_at IS NULL RETURNING id", chat_id)
            if mine:
                await self.chats._record(chat_id, "agent", text, db=db)
                await add_event(db, chat_id, "reminder_sent")

    async def _give_up(self, chat) -> None:
        chat_id = chat["id"]
        if await self.chats._standing(chat_id, self.chats.now()):  # they went quiet mid-change
            await self.pool.execute(
                "UPDATE conversations SET state = 'resolved' WHERE id = $1 "
                "AND owner = 'agent' AND opted_out_at IS NULL", chat_id)
            return await add_event(self.pool, chat_id, "no_reply", "the booking stands")
        fixed = self.chats._fix_without_booking(await self.chats._latest_decision(chat_id))
        label = "Fixed, needs a slot" if fixed else chat["ops_label"] or "No reply"
        moved = await self.pool.fetchval(
            "UPDATE conversations SET state = 'needs_ops', ops_label = $2 WHERE id = $1 "
            "AND owner = 'agent' AND opted_out_at IS NULL RETURNING id", chat_id, label)
        if moved:
            await add_event(self.pool, chat_id, "needs_ops", "no reply")
