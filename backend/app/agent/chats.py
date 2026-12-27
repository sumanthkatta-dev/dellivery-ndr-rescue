"""The conversation: what to do with each message. One lock per chat keeps them in order."""

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Callable

from app.db import add_event
from app.keys import KeyBox
from app.privacy import address
from app.tms import writes
from app.tms.client import TMSClient
from app.tms.errors import TmsError

from . import complaints, language, questions
from .assist import assist
from .dates import SLOTS, SUNDAY, open_days, open_slots
from .doubt import maybe_yes
from .local_reader import (command_yes, short_yes, stop_asking, without_choice,
                           without_stop_asking)
from .reader import Reader, Reading
from .stop import is_opt_out
from .templates import (TEXTS, Address, Missing, OutOfWordings, PartDay, SlotNot, Summary,
                        render_pair)
from .understand import understand

log = logging.getLogger(__name__)


class ShipmentNotFound(Exception):
    pass


class ChatNotFound(Exception):
    pass


TEST_NAME = "Test Customer"  # the customer on every order our console and scripts make
FINISHED = ("RTO_CONFIRMED", "DELIVERED")  # shipment states with nothing left to deliver
FIX_NAMES = {"address_update": "new address", "prepaid": "switch to online payment"}
SAVED = {"address_update": "address_saved", "prepaid": "prepaid_saved"}
# What we apologise for, and the label our team sees. The first kind found decides.
SORRY = {"damaged": "sorry_damaged", "rude": "sorry_rude", "no_call": "sorry_no_call",
         "no_visit": "sorry_no_visit", "not_refused": "sorry_not_refused", "late": "sorry_late",
         "service": "sorry_service"}
DELIVERED_LABEL = "Customer says it was delivered"
DISPUTE_LABEL = "Customer disputes the reason"
FLAGS = {"damaged": "Product reported damaged", "rude": "Rudeness reported"}
NO_DRAFT = {"draft_action": None, "draft_house": None, "draft_landmark": None,
            "draft_pincode": None, "draft_not_date": None}

# Texts that ask when to deliver. Confirm, address and "delivery or return?" are not here.
ASKS_WHEN = {"ask_both", "ask_both_from", "ask_day", "ask_slot", "which_day", "need_slot",
             "bad_day", "bad_slot", "sunday", "sunday_slot", "ask_pay_or_slot", "remind_slot",
             "remind_day", "remind_time", "remind_pay"}


class AskedEnough(OutOfWordings):
    """We have asked when twice with nothing to show for it, or were told to stop."""


def understood(reading: Reading, topics: list) -> dict:
    """What the ops screen shows under a customer's message. Fixed values only."""
    fields = {
        "day": reading.day and reading.day.isoformat(), "slot": reading.slot,
        "refused_days": sorted(d.isoformat() for d in reading.rejected_days),
        "refused_slots": sorted(reading.rejected_slots),
        "request": reading.action, "asked": topics,
        "answer": "yes" if reading.yes else "no" if reading.no else None,
        "noticed": [name for name, seen in (("abuse", reading.abusive), ("discount", reading.discount),
                                            ("off topic", reading.off_topic),
                                            ("day too far", reading.far_day)) if seen]}
    return {key: value for key, value in fields.items() if value}


def missing_parts(draft) -> list[str]:
    parts = (("draft_house", "house or flat number"), ("draft_landmark", "landmark"),
             ("draft_pincode", "6-digit pincode"))
    return [name for column, name in parts if not draft[column]]


class Chats:
    def __init__(self, pool, keys: KeyBox, reader: Reader,
                 make_client: Callable[[str], TMSClient],
                 now: Callable[[], datetime], retry_base: float = 5.0, ai=None):
        self.ai = ai  # the Gemini reader; None means code only
        self.pool = pool
        self.keys = keys
        self.reader = reader
        self.make_client = make_client
        self.now = now
        self.retry_base = retry_base
        self.list_timeout = 120.0  # per page of the long list, which may wait for the rate limit
        self.lookup_timeout = 3.0  # a read to answer a question must not hold up the reply
        # In memory, so this relies on there being ONE server process (as the limiter does).
        self._locks: defaultdict[uuid.UUID, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._stopped: set[uuid.UUID] = set()  # said STOP: a write in flight must not retry
        self._opting_out: set[uuid.UUID] = set()  # a STOP message is being handled right now
        self._human: set[uuid.UUID] = set()  # a person took over: a waiting write must not leave
        # Per chat: {reply part: the same in English}, until the reply is stored.
        self._english: defaultdict[uuid.UUID, dict] = defaultdict(dict)
        # Day or slot questions composed but not yet stored: one counts only once it is sent.
        self._asking: defaultdict[uuid.UUID, set] = defaultdict(set)

    # ---------- the two things the eval endpoints do ----------

    async def start(self, awb: str, api_key: str, *,
                    is_eval: bool = True) -> tuple[uuid.UUID, list[str]]:
        ndr = await self.make_client(api_key).get_ndr(awb)
        fingerprint = self.keys.fingerprint(api_key)
        existing = await self.pool.fetchval(
            "SELECT id FROM conversations WHERE tms_key_hash = $1 AND awb = $2", fingerprint, awb)
        if ndr is None and existing is None:
            raise ShipmentNotFound
        city = ndr.address.city if ndr and ndr.address else None
        number = ndr.customer.phone if ndr and ndr.customer else None
        phone = self.keys.phone_hash(number)
        # One chat per key and AWB: starting again reuses it and keeps counting decisions.
        chat_id = await self.pool.fetchval(
            "INSERT INTO conversations (id, tms_key_hash, tms_key_encrypted, awb, reason_code, "
            "state, is_eval, city, phone_hash) "
            "VALUES ($1, $2, $3, $4, $5, 'waiting_for_customer', $6, $7, $8) "
            "ON CONFLICT (tms_key_hash, awb) DO UPDATE SET "
            "tms_key_encrypted = EXCLUDED.tms_key_encrypted, last_message_at = now(), "
            # An eval call on an order the pilot messaged makes it an eval chat: no reminders.
            "is_eval = conversations.is_eval OR EXCLUDED.is_eval, "
            "city = COALESCE(EXCLUDED.city, conversations.city), "
            "phone_hash = COALESCE(EXCLUDED.phone_hash, conversations.phone_hash) "
            "RETURNING id",
            uuid.uuid4(), fingerprint, self.keys.encrypt(api_key), awb,
            ndr.reason_code if ndr else "UNKNOWN", is_eval, city, phone)
        preferred = ndr.customer.preferred_language if ndr and ndr.customer else None
        await self.pool.execute("UPDATE conversations SET language = COALESCE(language, $2) "
                                "WHERE id = $1", chat_id, language.from_tms(preferred))

        if phone:
            await self._update(chat_id, phone_last2="".join(c for c in number if c.isdigit())[-2:])

        name = ndr.customer.name if ndr and ndr.customer else None
        if name:  # only so that it can be cut out of what the AI sees
            await self._update(chat_id, name_encrypted=self.keys.encrypt(name))

        async with self._locks[chat_id]:
            chat = await self._chat(chat_id)
            if chat["opted_out_at"] or chat["owner"] == "human":  # a person has it: say nothing
                return chat_id, []
            if not chat["is_eval"] and await self.pool.fetchval(
                    "SELECT 1 FROM opt_outs WHERE phone_hash = $1", chat["phone_hash"]):
                await self._update(chat_id, state="opted_out", opted_out_at=self.now())
                return chat_id, []
            reason = chat["reason_code"]
            latest = await self._latest_decision(chat_id)
            sending = any(w["status"] in writes.UNFINISHED for w in latest)
            standing = await self._standing(chat_id, self.now())
            await add_event(self.pool, chat_id, "conversation_opened", reason)
            # A booked order, or one with a choice on its way, is not asked for a day again:
            # "no" to that opening could turn the booking into a return. An unanswered question
            # is dropped, so a later "yes" cannot confirm it. A chat with our team stays there.
            if sending or standing:
                day, slot = standing or (None, None)
                state = "writing" if sending else "resolved"
                await self._update(
                    chat_id, state="needs_ops" if chat["state"] == "needs_ops" else state,
                    draft_date=day, draft_slot=slot, offer_date=None, offer_slot=None,
                    unclear_count=0, **NO_DRAFT)
                reply = await (self._report(chat_id, latest) if sending else
                               self._say(chat_id, "already_booked", day=day, slot=slot))
            else:
                about_address = reason == "ADDRESS_ISSUE"
                await self._update(
                    chat_id,
                    state="collecting_details" if about_address else "waiting_for_customer",
                    draft_date=None, draft_slot=None, unclear_count=0,
                    **{**NO_DRAFT, "draft_action": "address_update" if about_address else None})
                known = f"opening_{reason}"
                reply = await self._say(chat_id, known if known in TEXTS else "opening", awb=awb)
            await self._record(chat_id, "agent", reply)
            return chat_id, [reply]

    async def _follow_language(self, chat_id, text: str) -> None:
        """Reply in the language of the latest message that shows one."""
        spoken = language.detect(text)
        if spoken:
            await self._update(chat_id, language=spoken)

    async def message(self, chat_id: uuid.UUID, text: str) -> list[str]:
        if is_opt_out(text):  # first, and without waiting for the chat's lock
            self._opting_out.add(chat_id)
            try:
                return await self._opt_out(chat_id, text)
            finally:
                self._opting_out.discard(chat_id)
        async with self._locks[chat_id]:  # taken first, so messages keep their arrival order
            chat = await self._chat(chat_id)
            message_id = await self._received(chat_id, text)
            await self._follow_language(chat_id, text)
            if chat["opted_out_at"]:
                return []
            # What a person wrote since the customer's last message goes out with this reply.
            waiting = await self._from_people(chat_id, message_id)
            if (await self._chat(chat_id))["owner"] == "human":
                await self._note(message_id, {}, "Not read: a person is handling this chat")
                if stop_asking(text):  # still holds after the chat is returned to the agent
                    await add_event(self.pool, chat_id, "asked_to_stop_asking")
                return waiting
            notice = await self._take_notice(chat_id)
            try:
                reply = await self._reply(await self._chat(chat_id), text, message_id)
            except AskedEnough:  # nothing left to say without asking again
                reply = await self._hand_over(chat_id, drop_unsent=False)
            except OutOfWordings:  # we have asked this in every way we know
                reply = await self._hand_over(chat_id)
            if (await self._chat(chat_id))["opted_out_at"]:
                return []  # STOP arrived while we were working: drop this reply
            if reply is None:  # nothing new was asked of a chat that is with our team
                reply = notice or await self._waiting_for_team(chat_id)
            elif notice:
                reply = f"{notice} {reply}"
            # Stored only if a person has not taken the chat while we were working.
            if await self._record(chat_id, "agent", reply, if_agent=True) is None:
                return waiting
            return [*waiting, reply]

    async def _from_people(self, chat_id, before: int) -> list[str]:
        rows = await self.pool.fetch(
            "SELECT text FROM messages WHERE conversation_id = $1 "
            "AND (sender = 'human' OR author = 'unprompted') "
            "AND id < $2 AND id > COALESCE((SELECT max(id) FROM messages WHERE "
            "conversation_id = $1 AND sender = 'customer' AND id < $2), 0) ORDER BY id",
            chat_id, before)
        return [row["text"] for row in rows]

    async def _clear_draft(self, chat_id) -> None:
        await self._update(chat_id, draft_date=None, draft_slot=None, offer_date=None,
                           offer_slot=None, **NO_DRAFT)
        await self.pool.execute(
            "UPDATE conversations SET state = 'collecting_details' WHERE id = $1 "
            "AND state IN ('confirming', 'writing') AND NOT EXISTS (SELECT 1 FROM tms_writes "
            "WHERE conversation_id = $1 AND status = ANY($2::text[]))",
            chat_id, list(writes.UNFINISHED))

    async def _received(self, chat_id, text: str) -> int:
        message_id = await self._record(chat_id, "customer", text)
        await self.pool.execute(
            # They have replied, so "No reply" is no longer true.
            "UPDATE conversations SET last_message_at = now(), "
            "ops_label = NULLIF(ops_label, 'No reply') WHERE id = $1", chat_id)
        return message_id

    async def _opt_out(self, chat_id, text: str) -> list[str]:
        """Block here first, then tell the TMS, confirm once, and say nothing ever again."""
        chat = await self._chat(chat_id)
        self._stopped.add(chat_id)
        await self.pool.execute(
            "UPDATE conversations SET state = 'opted_out', stop_pending = true, "
            "opted_out_at = COALESCE(opted_out_at, now()) WHERE id = $1", chat_id)
        if not chat["is_eval"] and chat["phone_hash"]:  # eval chats block only themselves
            await self._block_phone(chat_id, chat["phone_hash"])

        async with self._locks[chat_id]:
            message_id = await self._received(chat_id, text)
            await self._note(message_id, {"request": "opt_out"}, "code")
            await self._follow_language(chat_id, text)
            client = await self._client(chat_id)
            write_id = await self._save_opt_out(chat_id, client)
            if write_id is None:  # already confirmed once
                return []
            if client:
                await writes.send(self.pool, client, write_id, now=self.now(),
                                  retry_base=self.retry_base)
            else:
                await self._update(chat_id, ops_label="Opt-out not sent to the TMS")
            reply = await self._say(chat_id, "opted_out")
            await self._record(chat_id, "agent", reply)
            return [reply]

    async def _save_opt_out(self, chat_id, client: TMSClient | None) -> int | None:
        """Saves the opt-out write if there is none yet. The caller holds the chat's lock."""
        write_id = None
        if not await self.pool.fetchval("SELECT 1 FROM tms_writes WHERE conversation_id = $1 "
                                        "AND action = 'opt_out'", chat_id):
            if client:
                await writes.record_landed(self.pool, client, chat_id)
            await self._label_unconfirmed(chat_id)
            [write_id] = await writes.save(self.pool, chat_id, [("opt_out", {})])
        await self._update(chat_id, stop_pending=False)
        return write_id

    async def _label_unconfirmed(self, chat_id) -> None:
        """STOP came before a yes: nothing is written for it, but our team should know."""
        chat = await self._chat(chat_id)
        action, day, slot = chat["draft_action"], chat["draft_date"], chat["draft_slot"]
        what = None
        if action == "rto":
            what = "return"
        elif action == "prepaid":
            what = "online payment"
        elif any(chat[c] for c in ("draft_house", "draft_landmark", "draft_pincode")) or (
                action == "address_update" and chat["reason_code"] != "ADDRESS_ISSUE"):
            what = "address change"
        elif day or slot:  # these stay filled after a yes, so look for that booking
            booked = await self.pool.fetch(
                "SELECT payload FROM tms_writes WHERE conversation_id = $1 "
                "AND action = 'reattempt' AND status <> 'superseded'", chat_id)
            choices = [json.loads(w["payload"]) for w in booked]
            if not any((c["date"], c["slot"]) == (day and day.isoformat(), slot) for c in choices):
                what = "booking"
        if what:
            await self._update(chat_id, ops_label=f"Opted out, {what} not confirmed")

    async def _block_phone(self, chat_id, phone_hash: str) -> None:
        await self.pool.execute(
            "INSERT INTO opt_outs (phone_hash, conversation_id) VALUES ($1, $2) "
            "ON CONFLICT DO NOTHING", phone_hash, chat_id)
        others = await self.pool.fetch(
            "UPDATE conversations SET state = 'opted_out', opted_out_at = now() "
            "WHERE phone_hash = $1 AND id <> $2 AND NOT is_eval AND opted_out_at IS NULL "
            "RETURNING id", phone_hash, chat_id)
        for other in others:
            self._stopped.add(other["id"])
            await writes.retire(self.pool, other["id"], writes.UNFINISHED)

    # ---------- deciding what to say ----------

    async def _reply(self, chat, text: str, message_id: int) -> str | None:
        chat_id, state, now = chat["id"], chat["state"], self.now()
        latest = await self._latest_decision(chat_id)
        collecting = chat["draft_action"] == "address_update"
        offer = (chat["offer_date"], chat["offer_slot"]) if chat["offer_date"] else None
        if offer:  # it is only about the next message
            await self._update(chat_id, offer_date=None, offer_slot=None)
        # Complaints come out first, so no reader takes "nobody came" for a "no" or a day.
        complaint = complaints.find(text)
        said = text = complaint.rest
        topics, text = questions.find(text)
        stopping = stop_asking(text)
        if stopping:
            text = said = without_stop_asking(text)
        reading, found = await understand(
            self.reader, text, now.date(), collecting=collecting,
            only_landmark_missing=collecting and missing_parts(chat) == ["landmark"])
        if stopping:
            await add_event(self.pool, chat_id, "asked_to_stop_asking")
            # Only a clear return, or a day with a slot, is still acted on, as our code read it.
            if not (reading.action == "rto" or (reading.day and reading.slot)):
                await self._note(message_id, {"request": "stop_asking"}, "code")
                reply = [await self._hand_over(chat_id, drop_unsent=False)]
                return " ".join(reply + await self._booking_stands(chat_id))
        if state == "confirming" and not complaint.kinds and short_yes(said):  # the whole reply
            reading, found = Reading(yes=True), address.Found()
        own = reading  # what our code read in their words, before any AI
        # Waiting for a yes to a booking, address or online payment. A return needs a real yes.
        asking = (state == "confirming" and chat["draft_action"] != "rto" and not complaint.kinds
                  and not topics and not found
                  and not (own.action or own.far_day or own.rejected_days or own.rejected_slots))
        if asking and command_yes(without_choice(said, chat["draft_date"], chat["draft_slot"],
                                                 now.date())):
            reading = replace(reading, soft_yes=True)
        # A complaint with nothing else to act on needs no AI: we know what to say.
        helped = await assist(
            None if stopping or (complaint.kinds and not reading.understood) else self.ai, said, reading, found, topics, now.date(), question_text=text,
            collecting=collecting, confirming=state == "confirming",
            asked=self._asked_about(chat), awb=chat["awb"],
            name=self.keys.decrypt(chat["name_encrypted"]) if chat["name_encrypted"] else None)
        await self._log_ai(chat_id, helped.calls)
        reading, topics = helped.reading, helped.topics
        if (asking and helped.agreed and maybe_yes(said)
                and not (own.discount or own.off_topic or own.abusive)):
            reading = replace(reading, soft_yes=True)
        # Only their own words bring back what they ruled out, never the AI's guess.
        if reading.slot in chat["refused_slots"] and own.slot != reading.slot:
            reading = replace(reading, slot=None)
        if reading.day in chat["refused_days"] and own.day != reading.day:
            reading = replace(reading, day=None)
        noted = understood(self.reader.answer(reading) if state == "confirming" else reading,
                           topics)
        if complaint.kinds:  # fixed words only, never what they wrote
            noted["complaint"] = list(complaint.kinds)
        await self._note(message_id, noted, helped.by)
        # "Wants the order" that only the AI heard never drops a return: ask about it again.
        if state == "confirming" and chat["draft_action"] == "rto" and reading.wants and not own.wants:
            reading = replace(reading, wants=False)
            if not (reading.understood or topics or complaint.kinds or reading.discount
                    or reading.off_topic or reading.abusive):
                return await self._question(chat)
        if not helped.failed:
            await self._note_progress(chat, reading, found, stopping=stopping)
        if complaint.kinds:
            return await self._complaint(chat, complaint, reading, found, topics, now, latest)
        # Two days named and neither picked, by us or by the AI.
        unsettled = []
        two = reading.other_days - reading.rejected_days - set(chat["refused_days"])
        if (reading.day is None and len(two) > 1 and not topics and not collecting
                and reading.action in (None, "reattempt")
                and state in ("waiting_for_customer", "collecting_details", "confirming")):
            argued = reading.argued & two
            if len(argued) == 1:  # keep it out of every list of days from now on
                day = next(iter(argued))
                gone = {"draft_date": None, "state": "collecting_details"} \
                    if chat["draft_date"] == day else {}
                await self._update(chat_id, draft_not_date=day, **gone)
                chat = await self._chat(chat_id)
                state = chat["state"]
            else:
                unsettled = sorted(d for d in two if open_slots(d, now))
        if len(unsettled) == 2:
            return await self._which_day(chat, reading, unsettled, failed=helped.failed)
        if helped.failed:
            if not topics:
                return await self._not_sure(chat, reading, latest, now)
            await self._drop_refused(chat, reading)
        if state == "confirming":
            reading = self.reader.answer(reading)
        content = not helped.failed and (
            reading.understood or found or reading.discount or reading.off_topic)
        # A question we cannot answer: say so. After a booking, "is it done?" gets its status.
        if (not topics and not content and not reading.abusive and questions.ASKS.search(text)
                and state not in ("writing", "resolved")):
            topics = ["unknown"]
        if offer and state == "resolved" and not topics and not complaint.kinds:
            answer = await self._to_offer(chat, self.reader.answer(reading), offer, said, now)
            if answer:
                return answer
        if not topics:
            return await self._respond(chat, reading, found, now, latest)

        answers, handed_over = await self._answers(chat, topics)
        if handed_over:
            return answers
        # "Why? Come tomorrow" has an answer in it too; "but why?" has not.
        if content:
            try:
                rest = await self._respond(chat, reading, found, now, latest, asked=True)
            except AskedEnough:  # their question is answered: ask nothing
                rest = None
            except OutOfWordings:  # keep the answer, then hand over
                rest = await self._hand_over(chat_id)
        else:
            rest = await self._still_needed(chat_id)
        rest = await self._after_person(chat_id, topics, rest)
        return f"{answers} {rest}" if rest else answers

    async def _note_progress(self, chat, reading: Reading, found: address.Found, *,
                             stopping: bool) -> None:
        """A day or slot, given or newly ruled out, or a choice of address, payment or return:
        the count starts again. So does the first "yes", "ok" or "I want it", once.
        stopping: this message also told us to stop asking, so its day must not lift that."""
        state = chat["state"]
        opening = state == "waiting_for_customer"
        refused = chat["reason_code"] == "CUSTOMER_REFUSED"  # we asked "deliver or return?"
        choice = (reading.action in ("rto", "prepaid", "address_update") or found
                  or (state == "confirming" and reading.yes)
                  or (reading.wants and ((opening and refused) or chat["draft_action"] == "rto"))
                  or (reading.no and opening
                      and chat["reason_code"] in ("CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE")))
        gave_time = reading.day or reading.far_day or reading.slot or len(reading.other_days) > 1
        ruled_out = (reading.rejected_days - set(chat["refused_days"])
                     or reading.rejected_slots - set(chat["refused_slots"]))
        if gave_time and not stopping:
            await add_event(self.pool, chat["id"], "gave_time")
        elif choice or ruled_out or gave_time:
            await add_event(self.pool, chat["id"], "gave_choice")
        if (reading.yes or reading.soft_yes or reading.wants) and not await self.pool.fetchval(
                "SELECT 1 FROM timeline_events WHERE conversation_id = $1 AND event = 'agreed' "
                "AND id > COALESCE((SELECT max(id) FROM timeline_events WHERE conversation_id = $1 "
                "AND event = 'conversation_opened'), 0)", chat["id"]):
            await add_event(self.pool, chat["id"], "agreed")

    async def _after_person(self, chat_id, topics: list, rest: str | None) -> str | None:
        """Someone who asked for a person is not then asked for a day or slot. A yes we are
        waiting for still stands, and so does word of our team or of a write on its way."""
        if "person" in topics and (await self._chat(chat_id))["state"] not in (
                "confirming", "needs_ops", "writing"):
            return None
        return rest

    async def _to_offer(self, chat, reading: Reading, offer: tuple, said: str,
                        now: datetime) -> str | None:
        """Their answer to "Want Sat instead?". A yes books nothing: it is confirmed first."""
        chat_id, (day, slot) = chat["id"], offer
        standing = await self._standing(chat_id, now)
        if not standing:
            return None
        if reading.yes and not (reading.day or reading.slot) and slot in open_slots(day, now):
            await self._update(chat_id, state="confirming", draft_date=day, draft_slot=slot)
            return await self._say(chat_id, "confirm", day=day, slot=slot)
        if reading.no and not reading.action and "cancel" not in said.lower():
            return await self._say(chat_id, "still_booked", day=standing[0], slot=standing[1])
        return None

    async def _standing(self, chat_id, now: datetime) -> tuple[date, str] | None:
        """The booked delivery, when no newer change is still on its way to the TMS."""
        if any(w["status"] in writes.UNFINISHED for w in await self._latest_decision(chat_id)):
            return None
        return await self._standing_booking(chat_id, now.date())

    async def _refuse_change(self, chat_id, standing: tuple, reason: str, slot: str,
                             now: datetime) -> str:
        """The new day cannot be booked: say what stands, why, and offer the nearest other."""
        day, booked_slot = standing
        chat = await self._chat(chat_id)
        other = None if slot in chat["refused_slots"] else next(
            (d for d in open_days(now) if slot in open_slots(d, now)
             and (d, slot) != standing and d not in chat["refused_days"]), None)
        await self._update(chat_id, state="resolved", draft_date=day, draft_slot=booked_slot,
                           offer_date=other,
                           offer_slot=slot if other else None, **NO_DRAFT)
        parts = [await self._say(chat_id, "still_booked", day=day, slot=booked_slot), reason]
        if other:
            parts.append(await self._say(chat_id, "offer_instead", day=other, slot=slot))
        return " ".join(parts)

    async def _why_not(self, chat_id, reading: Reading, day: date | None, slot: str | None,
                       now: datetime) -> str | None:
        """The real reason a day or slot cannot be booked, or None if it can."""
        if reading.far_day:
            return await self._say(chat_id, "why_not_far_date")
        if day and not open_slots(day, now):
            if day.weekday() == SUNDAY:
                return await self._say(chat_id, "why_not_sunday")
            if day == now.date():
                return await self._say(chat_id, "why_not_today")
            return await self._say(chat_id, "why_not_far", asked=day)
        if day and slot and slot not in open_slots(day, now):
            return await self._say(chat_id, "why_not_past", day=day, slot=slot)
        return None

    async def _complaint(self, chat, complaint, reading: Reading, found: address.Found,
                         topics: list, now: datetime, latest) -> str:
        """Apologise for that exact thing, note it, then carry on. Never say who is right."""
        chat_id, state = chat["id"], chat["state"]
        if state == "confirming":  # "haan, par pichli baar koi nahi aaya" is still a yes
            reading = self.reader.answer(reading)
        if complaint.dispute:
            await self._update(chat_id, dispute=complaint.dispute)
        if "delivered" in complaint.kinds:  # no slot and no return: a person has to check
            await writes.retire(self.pool, chat_id, ("not_sent",), ("reattempt", "rto"))
            await self._update(chat_id, state="needs_ops", draft_date=None, draft_slot=None,
                               ops_label=DELIVERED_LABEL, **NO_DRAFT)
            await add_event(self.pool, chat_id, "needs_ops", "says it was delivered")
            return await self._say(chat_id, "delivered_check")
        label = next((FLAGS[kind] for kind in complaint.kinds if kind in FLAGS),
                     DISPUTE_LABEL if complaint.dispute else None)
        if label:  # a dispute must not hide a damage or rudeness flag
            strong = [DELIVERED_LABEL, *FLAGS.values()]
            await self.pool.execute(
                "UPDATE conversations SET ops_label = $2 WHERE id = $1 AND (ops_label IS NULL "
                "OR NOT ops_label = ANY($3::text[]) OR $2 = ANY($3::text[]))",
                chat_id, label, strong)
        said = [await self._say(chat_id, SORRY[complaint.kinds[0]])]
        # A money demand alone gets the usual refusal, with its offer of a new day or a return.
        # Not for damage or rudeness: our team looks at those.
        offer = (reading.discount and not reading.understood and not found and not topics
                 and state not in ("needs_ops", "writing", "resolved")
                 and not set(FLAGS) & set(complaint.kinds))
        if reading.discount and not offer:
            said.append(await self._say(chat_id, "no_discount_note"))
        reading = replace(reading, abusive=False, discount=False)
        answers = None
        if topics:
            answers, handed_over = await self._answers(chat, topics)
            said.append(answers)
            if handed_over:
                return " ".join(said)
        chat = await self._chat(chat_id)
        try:
            if offer and not await self._asked_enough(chat_id):
                rest = await self._say(chat_id, "no_discount")
            elif offer:
                rest = await self._say(chat_id, "no_discount_note")
            elif reading.understood or found:
                rest = await self._respond(chat, reading, found, now, latest, asked=bool(topics))
            elif state == "needs_ops":
                rest = await self._say(chat_id, "needs_ops")
            elif state in ("writing", "resolved") and latest:
                rest = await self._report(chat_id, latest)
            else:
                rest = await self._question(chat)
        except AskedEnough:  # the sorry and the answer go out alone
            rest = None if reading.understood or topics else await self._hand_over(chat_id)
        except OutOfWordings:
            rest = await self._hand_over(chat_id)
        rest = await self._after_person(chat_id, topics, rest)
        return " ".join([*said, rest] if rest else said)

    @staticmethod
    def _asked_about(chat) -> str:
        """Which question the customer is answering, for the AI. Fixed words only."""
        if chat["state"] == "confirming":
            return "is this choice right, yes or no"
        if chat["state"] == "waiting_for_customer" and chat["reason_code"] == "CUSTOMER_REFUSED":
            return "do you want the order or should we return it"
        if chat["state"] == "waiting_for_customer" and chat["reason_code"] == "COD_NOT_READY":
            return "will you pay online or take a delivery slot"
        return "which day and time should we deliver"

    async def _log_ai(self, chat_id, calls) -> None:
        for call in calls:
            await self.pool.execute(
                "INSERT INTO ai_calls (conversation_id, model, result, input_tokens, output_tokens, "
                "cost_usd, ms) VALUES ($1, $2, $3, $4, $5, $6, $7)", chat_id, call.model,
                call.result, call.input_tokens, call.output_tokens,
                Decimal(f"{call.cost_usd:.8f}"), call.ms)

    async def _which_day(self, chat, reading: Reading, days: list, *, failed: bool) -> str:
        """We cannot tell which of the two days they mean, so we ask about just those."""
        chat_id, slot = chat["id"], chat["draft_slot"]
        if failed:  # the AI could not help: the same limit as any unclear message
            await self._drop_refused(chat, reading)
            if chat["unclear_count"] >= 1:
                return await self._hand_over(chat_id)
            await self._update(chat_id, unclear_count=chat["unclear_count"] + 1)
        else:
            slot = reading.slot or slot
        await self._update(chat_id, state="collecting_details", draft_date=None, draft_slot=slot)
        return await self._say(chat_id, "which_day", days=days)

    async def _drop_refused(self, chat, reading: Reading) -> None:
        """The reading is not to be acted on, but what they ruled out is still dropped."""
        if chat["state"] in ("writing", "resolved"):
            return
        days, slots = self._refused(chat, reading)
        await self._update(chat["id"], refused_days=sorted(days), refused_slots=sorted(slots))
        if chat["draft_date"] in reading.rejected_days:
            await self._update(chat["id"], draft_date=None, state="collecting_details")
        if chat["draft_slot"] in reading.rejected_slots:
            await self._update(chat["id"], draft_slot=None, state="collecting_details")

    async def _not_sure(self, chat, reading: Reading, latest, now: datetime) -> str | None:
        """The AI was needed and failed: one clear question, then our team. Act on nothing."""
        chat_id, state = chat["id"], chat["state"]
        if state == "needs_ops":
            return None
        if state in ("writing", "resolved") and latest:  # their confirmed choice stands
            booking = next((w for w in latest if w["action"] == "reattempt"), None)
            if booking:
                day, slot = self._choice(booking)
                if day in reading.rejected_days or slot in reading.rejected_slots:
                    return await self._hand_over(chat_id)  # they now rule out what is booked
            # Saying why a day cannot be booked changes nothing, so it needs no AI.
            standing = await self._standing(chat_id, now)
            day, slot = reading.day, reading.slot or (standing and standing[1])
            reason = standing and await self._why_not(chat_id, reading, day, slot, now)
            if reason:
                return await self._refuse_change(chat_id, standing, reason, slot, now)
            return await self._report(chat_id, latest)
        await self._drop_refused(chat, reading)
        count = chat["unclear_count"] + 1
        await self._update(chat_id, unclear_count=count)
        if count >= 2:
            return await self._hand_over(chat_id)
        return await self._question(await self._chat(chat_id), one_part=True)

    async def _answers(self, chat, topics: list[str]) -> tuple[str, bool]:
        """Short answers from what we know. True if the chat now goes to our team."""
        chat_id, reason = chat["id"], chat["reason_code"]
        shipment = None
        if {"when", "amount", "money_back"} & set(topics):
            shipment = await self._shipment(chat_id, chat["awb"])
        said = []
        for topic in topics:
            if topic == "person":
                asked_before = await self.pool.fetchval(
                    "SELECT 1 FROM timeline_events WHERE conversation_id = $1 "
                    "AND event = 'asked_for_person' AND id > COALESCE((SELECT max(id) FROM "
                    "timeline_events WHERE conversation_id = $1 "
                    "AND event = 'conversation_opened'), 0)", chat_id)
                await add_event(self.pool, chat_id, "asked_for_person")
                await self._update(chat_id, ops_label="Asked for a person")
                if asked_before:
                    # Wanting a person does not take back a choice they already confirmed.
                    said.append(await self._hand_over(chat_id, drop_unsent=False))
                    said.extend(await self._booking_stands(chat_id))
                    return " ".join(said), True
                said.append(await self._say(chat_id, "person_flagged"))
                said.extend(await self._booking_stands(chat_id))
            elif topic == "why_failed":
                known = f"why_{reason}"
                said.append(await self._say(chat_id, known if known in TEXTS else "why_unknown"))
            elif topic == "when":
                said.append(await self._when(chat_id, shipment))
            elif topic == "open_days":
                said.append(await self._say_open_days(chat_id))
            elif topic == "money_back":
                said.append(await self._money_back(chat_id, shipment))
            elif topic == "amount":
                said.append(await self._amount(chat_id, shipment))
            else:
                said.append(await self._say(chat_id, topic, awb=chat["awb"]))
        return " ".join(said), False

    async def _booking_stands(self, chat_id) -> list[str]:
        """For a booked chat: say so, and stop asking for a day if a change was half made."""
        standing = await self._standing(chat_id, self.now())
        if not standing:
            return []
        day, slot = standing
        await self.pool.execute(
            "UPDATE conversations SET state = 'resolved', draft_date = $2, draft_slot = $3 "
            "WHERE id = $1 AND state = 'collecting_details'", chat_id, day, slot)
        return [await self._say(chat_id, "still_booked", day=day, slot=slot)]

    async def _shipment(self, chat_id, awb: str):
        """The shipment as it is now, or None if the TMS does not answer quickly."""
        client = await self._client(chat_id)
        if client is None:
            return None
        try:
            return await client.get_shipment(awb, timeout=self.lookup_timeout)
        except TmsError:
            return None

    async def _when(self, chat_id, shipment) -> str:
        if shipment is None:
            return await self._say(chat_id, "cannot_check")
        if shipment.status == "RTO_CONFIRMED":
            return await self._say(chat_id, "going_back")
        booked = shipment.next_attempt
        if booked is None:
            return await self._say(chat_id, "not_booked")
        return await self._say(chat_id, "booked_for",
                               day=date.fromisoformat(booked.date), slot=booked.slot)

    async def _amount(self, chat_id, shipment) -> str:
        if shipment is None:
            return await self._say(chat_id, "cannot_check")
        if shipment.payment_mode == "PREPAID":
            return await self._say(chat_id, "paid_online")
        template = {"COD": "pay_cash", "PREPAID_PENDING": "pay_online"}.get(shipment.payment_mode)
        if template is None or shipment.cod_amount is None:
            return await self._say(chat_id, "amount_unknown")
        return await self._say(chat_id, template, amount=shipment.cod_amount)

    async def _say_open_days(self, chat_id, not_day: date | None = None) -> str:
        chat = await self._chat(chat_id)
        refused, days = chat["refused_slots"], self._open_days(chat)
        days = [d for d in days if (d.day if isinstance(d, PartDay) else d) != not_day] or days
        if not refused:
            return await self._say(chat_id, "open_days", days=days)
        left = self._slots_left(None, self.now(), refused)
        return await self._say(chat_id, "open_days_from", days=days, slots=left)

    async def _days_after_reason(self, chat_id, not_day: date | None) -> str:
        """The open days, after why a day cannot be booked. A statement may repeat for ever, so
        once its wordings are used we ask instead: a question ends with our team."""
        said = await self._say_open_days(chat_id, not_day)
        if any(said.lower() in sent.lower() for sent in await self._said_before(chat_id)):
            return await self._ask_both(chat_id)
        return said

    def _open_days(self, chat) -> list:
        now = self.now()
        days = []
        for day in open_days(now):
            slots = self._slots_left(day, now, chat["refused_slots"])
            every = 3 - len(chat["refused_slots"])  # "only evening" is for a day that has fewer
            if slots and day not in chat["refused_days"]:
                days.append(day if len(slots) == every else PartDay(day, tuple(slots)))
        if not days:
            raise OutOfWordings("open_days")
        return days

    @staticmethod
    def _slots_left(day: date | None, now: datetime, refused) -> list[str]:
        return [s for s in (open_slots(day, now) if day else SLOTS) if s not in refused]

    @staticmethod
    def _refused(chat, reading: Reading) -> tuple[set, set]:
        """(days, slots) ruled out so far. Naming one again takes it off the list."""
        return ((set(chat["refused_days"]) | reading.rejected_days) - {reading.day},
                (set(chat["refused_slots"]) | reading.rejected_slots) - {reading.slot})

    async def _ask_both(self, chat_id) -> str:
        """Ask for a day and a slot, naming only slots they have not ruled out."""
        chat = await self._chat(chat_id)
        refused, now = chat["refused_slots"], self.now()
        if not refused:
            return await self._say(chat_id, "ask_both")
        left = self._slots_left(None, now, refused)
        if len(left) == 1:
            return await self._say(chat_id, "ask_day", slot=left[0],
                                   days=self._days_for(left[0], now, None, chat["refused_days"]))
        return await self._say(chat_id, "ask_both_from", slots=left)

    async def _money_back(self, chat_id, shipment) -> str:
        """Only what the payment type tells us. Never a promise, never "it is gone"."""
        if shipment is None:
            return await self._say(chat_id, "cannot_check")
        template = {"COD": "refund_cod", "PREPAID": "refund_prepaid",
                    "PREPAID_PENDING": "refund_pending"}.get(shipment.payment_mode, "refund_unknown")
        return await self._say(chat_id, template)

    async def _still_needed(self, chat_id) -> str | None:
        """After an answer: say what is still missing, in new words, if anything is."""
        chat = await self._chat(chat_id)
        if chat["state"] not in ("waiting_for_customer", "collecting_details", "confirming"):
            return None
        try:
            return await self._reminder(chat)
        except OutOfWordings:  # their question is not a failed try: just answer it
            return None

    async def _reminder(self, chat) -> str:
        chat_id, state, now = chat["id"], chat["state"], self.now()
        day, slot, action = chat["draft_date"], chat["draft_slot"], chat["draft_action"]
        if state == "confirming":
            address_said = self._address(chat) if action == "address_update" else None
            return await self._say(chat_id, "remind_confirm",
                                   summary=Summary(action, address_said, day,
                                                   self._slot_said(chat, day, slot)))
        if action == "address_update" and missing_parts(chat):
            return await self._say(chat_id, "remind_address",
                                   missing=Missing(tuple(missing_parts(chat))))
        if state == "waiting_for_customer" and chat["reason_code"] == "CUSTOMER_REFUSED":
            return await self._say(chat_id, "remind_choice")
        if state == "waiting_for_customer" and chat["reason_code"] == "COD_NOT_READY":
            return await self._say(chat_id, "remind_pay")
        refused = chat["refused_slots"]
        if day and not slot and self._slots_left(day, now, refused):
            return await self._say(chat_id, "remind_time", day=day,
                                   slots=self._slots_left(day, now, refused))
        if slot and not day:
            return await self._say(chat_id, "remind_day", slot=slot, days=self._days_for(
                slot, now, chat["draft_not_date"], chat["refused_days"]))
        if refused:
            return await self._ask_both(chat_id)
        return await self._say(chat_id, "remind_slot")

    @staticmethod
    def _slot_said(draft, day, slot):
        other = draft["draft_not_date"]
        return SlotNot(slot, other) if slot and other and other != day else slot

    def _days_for(self, slot: str | None, now: datetime, not_day: date | None = None,
                  refused_days=(), refused_slots=()) -> list[date]:
        """The days to offer. Once we know the slot, only days where it can still be booked.

        A refused day is never listed. With none left, our team takes over."""
        days = [day for day in open_days(now) if day not in refused_days and (
            slot in open_slots(day, now) if slot
            else self._slots_left(day, now, refused_slots))]
        if not days:
            raise OutOfWordings("ask_day")
        return [day for day in days if day != not_day] or days

    @staticmethod
    def _address(draft) -> Address:
        return Address(draft["draft_house"], draft["draft_landmark"], draft["draft_pincode"])

    async def _respond(self, chat, reading: Reading, found: address.Found, now: datetime,
                       latest, *, asked: bool = False) -> str | None:
        """What to do with what they told us. asked: the message also held a question."""
        chat_id, state = chat["id"], chat["state"]
        collecting = chat["draft_action"] == "address_update"

        wants_a_time = bool(reading.day or reading.far_day or reading.slot
                            or reading.rejected_days or reading.rejected_slots)
        request = bool(wants_a_time or reading.action or reading.wants or reading.address_ok)

        if reading.discount and not request:  # asking for money back is asking for something
            asks_which = not await self._asked_enough(chat_id)  # "a new day or a return?"
            return await self._say(chat_id, "no_discount" if asks_which else "no_discount_note")
        if reading.abusive and not (request or reading.yes or reading.no):
            return await self._close_politely(chat_id)
        if reading.off_topic and not (request or reading.yes or reading.no):
            said = await self._say(chat_id, "off_topic")
            try:
                return f"{said} {await self._question(chat)}"
            except AskedEnough:
                return said
        if state == "needs_ops" and not (reading.day or reading.slot or reading.action
                                         or reading.wants):
            return None

        if not reading.understood:
            if state in ("writing", "resolved") and latest:
                return await self._report(chat_id, latest)
            count = chat["unclear_count"] + 1
            await self._update(chat_id, unclear_count=count)
            if count >= (3 if collecting else 2):  # an address gets one part at a time first
                return await self._hand_over(chat_id)
            return await self._question(chat, one_part=True)
        await self._update(chat_id, unclear_count=0)

        # "Yes, tomorrow evening" agrees if it repeats the choice we asked about.
        agrees = (reading.yes and not found and not reading.far_day
                  and not reading.rejected_days
                  and chat["draft_slot"] not in reading.rejected_slots
                  and reading.action in (None, chat["draft_action"])
                  and reading.day in (None, chat["draft_date"])
                  and reading.slot in (None, chat["draft_slot"]))
        if state == "confirming" and agrees:
            # A message with a question in it never books: ask again, then wait for a plain yes.
            reply = ((await self._still_needed(chat_id) or "") if asked
                     else await self._confirm(chat, now, latest))
        elif request:
            if reading.wants and not (wants_a_time or reading.action):
                drafted = chat["draft_action"]
                if drafted == "rto" or (drafted is None and state != "confirming"):
                    await self._update(chat_id, state="collecting_details", **NO_DRAFT)
                    return await self._ask_both(chat_id)
                return await self._question(chat)
            reply = await self._choose(chat, reading, found, now, latest)
        elif reading.yes:
            if latest and state in ("writing", "resolved"):
                return await self._report(chat_id, latest)
            return await self._question(chat)  # "yes" to an either/or question: ask which
        else:
            reply = await self._said_no(chat, now, latest)
        if reading.discount:
            reply = f"{await self._say(chat_id, 'no_discount_note')} {reply}"
        return reply

    async def _said_no(self, chat, now: datetime, latest) -> str:
        chat_id, state, reason = chat["id"], chat["state"], chat["reason_code"]
        if state == "waiting_for_customer" and reason in ("CUSTOMER_REFUSED",
                                                          "CUSTOMER_NOT_REACHABLE"):
            return await self._choose(chat, Reading(action="rto"), address.Found(), now, latest)
        if state not in ("confirming", "collecting_details"):
            return await self._hand_over(chat_id)
        if state == "collecting_details" and self._fix_without_booking(latest):
            return await self._hand_over(chat_id)  # saved, but they give no day
        await writes.retire(self.pool, chat_id, ("not_sent",), ("reattempt", "rto"))
        keep = "address_update" if chat["draft_action"] == "address_update" else None
        standing = await self._standing_booking(chat_id, now.date())
        if standing and not keep:
            day, slot = standing
            await self._update(chat_id, state="resolved", draft_date=day, draft_slot=slot,
                               **NO_DRAFT)
            return await self._say(chat_id, "already_booked", day=day, slot=slot)
        await self._update(chat_id, state="collecting_details", draft_date=None, draft_slot=None,
                           **{**NO_DRAFT, "draft_action": keep})
        if keep:
            return await self._say(chat_id, "ask_address", missing=Missing(
                ("house or flat number", "landmark", "6-digit pincode")))
        if chat["draft_action"] == "rto":
            return await self._say(chat_id, "ask_want_or_return")
        return await self._ask_both(chat_id)

    async def _standing_booking(self, chat_id, today: date) -> tuple[date, str] | None:
        """The delivery that is booked now, if a later return has not replaced it."""
        write = await self.pool.fetchrow(
            "SELECT * FROM tms_writes WHERE conversation_id = $1 AND status = 'confirmed' "
            "AND action IN ('reattempt', 'rto') ORDER BY id DESC LIMIT 1", chat_id)
        if write is None or write["action"] == "rto":
            return None
        day, slot = self._choice(write)
        return (day, slot) if day >= today else None

    async def _question(self, chat, *, one_part: bool = False) -> str:
        """The question this chat is waiting on."""
        chat_id, state = chat["id"], chat["state"]
        if state == "confirming":
            if chat["draft_action"] is None:
                return await self._say(chat_id, "yes_or_no", day=chat["draft_date"],
                                       slot=chat["draft_slot"])
            return await self._confirmation(chat_id, chat)
        if chat["draft_action"] == "address_update" and missing_parts(chat):
            missing = missing_parts(chat)
            return await self._say(chat_id, "ask_address",
                                   missing=Missing(tuple(missing[:1] if one_part else missing)))
        if state == "waiting_for_customer" and chat["reason_code"] == "CUSTOMER_REFUSED":
            return await self._say(chat_id, "ask_want_or_return")
        if state == "waiting_for_customer" and chat["reason_code"] == "COD_NOT_READY":
            return await self._say(chat_id, "ask_pay_or_slot")
        day, slot, now = chat["draft_date"], chat["draft_slot"], self.now()
        refused = chat["refused_slots"]
        if day and not slot and self._slots_left(day, now, refused):
            return await self._say(chat_id, "ask_slot", day=day,
                                   slots=self._slots_left(day, now, refused))
        if slot and not day:
            return await self._say(chat_id, "ask_day", slot=slot, days=self._days_for(
                slot, now, chat["draft_not_date"], chat["refused_days"]))
        return await self._ask_both(chat_id)

    async def _choose(self, chat, reading: Reading, found: address.Found, now: datetime,
                      latest) -> str:
        """Merge the message into the draft, check the rules, and ask for what is missing."""
        chat_id, state = chat["id"], chat["state"]
        draft = {column: chat[column] for column in NO_DRAFT}
        day: date | None = chat["draft_date"]
        slot: str | None = chat["draft_slot"]

        action = draft["draft_action"]
        if reading.action:
            action = reading.action
        elif action == "rto" or (action == "address_update" and reading.address_ok
                                 and not (draft["draft_house"] or draft["draft_pincode"])):
            action = None  # they say the address we hold is right, and have not typed another
        # A fix asked for after a booking does not carry the booked day into a new booking.
        if action == "rto" or (state in ("resolved", "writing") and reading.action):
            day = slot = None
        draft["draft_action"] = action
        if action != "address_update":
            draft.update(NO_DRAFT, draft_action=action)

        not_days, not_slots = self._refused(chat, reading)
        if len(not_slots) == len(SLOTS):  # nothing is left to offer
            return await self._hand_over(chat_id)
        if day in not_days:
            day = None
        if slot in not_slots:
            slot = None
        if action != "rto":
            day = reading.day or day
            slot = reading.slot or slot
            left = self._slots_left(None, now, not_slots)
            if not slot and len(left) == 1:
                slot = left[0]
            if day and not reading.day and not self._slots_left(day, now, not_slots):
                day = None
        if reading.far_day:
            day = None
        # The day they turned down while choosing: said in the confirmation, never offered back.
        turned_down = sorted(d for d in reading.rejected_days | (reading.other_days if day else
                             frozenset()) if d != day and open_slots(d, now))
        not_day = turned_down[0] if turned_down else chat["draft_not_date"]
        draft["draft_not_date"] = None if not_day == day else not_day

        unbookable = action != "rto" and bool(
            reading.far_day or (day and not open_slots(day, now))
            or (day and slot and slot not in open_slots(day, now)))
        standing = await self._standing(chat_id, now) if action in (None, "reattempt") else None
        if standing and unbookable:
            reason = await self._why_not(chat_id, reading, day, slot, now)
            return await self._refuse_change(chat_id, standing, reason,
                                             slot or standing[1], now)
        if standing and (day, slot) == standing and (reading.day or reading.slot):
            await self._update(chat_id, state="resolved", draft_date=day, draft_slot=slot,
                               **NO_DRAFT)
            return await self._say(chat_id, "already_booked", day=day, slot=slot)

        # A booking or return they have moved away from must not be sent if it has not left yet.
        booking = next((w for w in latest if w["action"] in ("reattempt", "rto")), None)
        if booking and not unbookable and (action == "rto" or booking["action"] == "rto"
                                           or (day, slot) != self._choice(booking)):
            await writes.retire(self.pool, chat_id, ("not_sent",), ("reattempt", "rto"))

        problem = None  # what is wrong with the pincode, if anything
        if action == "address_update":
            draft["draft_house"] = found.house or draft["draft_house"]
            draft["draft_landmark"] = found.landmark or draft["draft_landmark"]
            if found.pincode:
                problem = await self._check_pincode(chat_id, found.pincode)
                draft["draft_pincode"] = None if problem else found.pincode
            elif found.short_pincode:
                problem, draft["draft_pincode"] = "short_pincode", None

        async def save(state: str, day, slot) -> None:
            await self._update(chat_id, state=state, draft_date=day, draft_slot=slot,
                               refused_days=sorted(not_days), refused_slots=sorted(not_slots),
                               **draft)

        def days_to_offer() -> list[date]:
            return self._days_for(slot, now, draft["draft_not_date"], not_days, not_slots)

        def slots_on(day) -> list[str]:
            return self._slots_left(day, now, not_slots)
        if reading.far_day or (day and not open_slots(day, now)):
            await save("collecting_details", None, slot)
            if day and day.weekday() == SUNDAY and not reading.far_day:
                return await self._say(chat_id, "sunday_slot" if slot else "sunday",
                                       slot=slot, days=days_to_offer())
            reason = await self._why_not(chat_id, reading, day, slot, now)
            if not reason:
                return await self._say(chat_id, "bad_day", days=days_to_offer())
            # The reason has said "not possible": what follows only offers what is open.
            said = (await self._say(chat_id, "ask_day", slot=slot, days=days_to_offer()) if slot
                    else await self._days_after_reason(chat_id, draft["draft_not_date"]))
            return f"{reason} {said}"
        if day and slot and slot not in open_slots(day, now):
            if not slots_on(day):
                await save("collecting_details", None, None)
                return await self._ask_both(chat_id)
            await save("collecting_details", day, None)
            return await self._say(chat_id, "bad_slot", day=day, slots=slots_on(day))

        missing = missing_parts(draft) if action == "address_update" else []
        half = bool(day) != bool(slot)
        ready = action == "rto" or (not missing and not half and bool(action or day))
        await save("confirming" if ready else "collecting_details", day, slot)
        if problem:
            return await self._say(chat_id, problem)
        if missing:
            return await self._say(chat_id, "ask_address", missing=Missing(tuple(missing)))
        if ready:
            return await self._confirmation(chat_id, {**draft, "draft_date": day,
                                                      "draft_slot": slot})
        if day:
            if not slots_on(day):
                await save("collecting_details", None, None)
                return await self._ask_both(chat_id)
            return await self._say(chat_id, "ask_slot", day=day, slots=slots_on(day))
        if slot:
            return await self._say(chat_id, "ask_day", slot=slot, days=days_to_offer())
        return await self._ask_both(chat_id)

    async def _confirmation(self, chat_id, draft) -> str:
        action, day, slot = draft["draft_action"], draft["draft_date"], draft["draft_slot"]
        if action == "rto":
            return await self._say(chat_id, "confirm_rto")
        values = {"day": day, "slot": self._slot_said(draft, day, slot)} if day else {}
        if action == "address_update":
            values["address"] = self._address(draft)
            return await self._say(chat_id, "confirm_address_day" if day else "confirm_address",
                                   **values)
        if action == "prepaid":
            return await self._say(chat_id, "confirm_prepaid_day" if day else "confirm_prepaid",
                                   **values)
        return await self._say(chat_id, "confirm", **values)

    async def _check_pincode(self, chat_id, pincode: str) -> str | None:
        client = await self._client(chat_id)
        if client is None:
            return "unchecked_pincode"
        try:
            checked = await client.check_pincode(pincode, timeout=5.0)
        except TmsError:
            return "unchecked_pincode"  # not the same as "we do not deliver there"
        return None if checked.serviceable else "unserved_pincode"

    async def _confirm(self, chat, now: datetime, latest) -> str:
        chat_id, day, slot = chat["id"], chat["draft_date"], chat["draft_slot"]
        action = chat["draft_action"]
        if day and slot not in open_slots(day, now):  # time has passed since we asked
            return await self._choose(chat, Reading(), address.Found(), now, latest)
        await self._update(chat_id, refused_days=[], refused_slots=[])  # this decision is made

        client = await self._client(chat_id)
        changes = []
        if action == "address_update":
            city = chat["city"]
            if not city and client:
                try:
                    shipment = await client.get_shipment(chat["awb"], timeout=5.0)
                    city = shipment.address.city if shipment.address else None
                except TmsError:
                    pass
            if not city:
                return await self._hand_over(chat_id)
            changes.append((action, {"line1": chat["draft_house"],
                                     "landmark": chat["draft_landmark"], "city": city,
                                     "pincode": chat["draft_pincode"]}))
        elif action == "prepaid":
            changes.append((action, {}))
        elif action == "rto":
            changes.append((action, {"reason": "customer asked to return"}))
        if day and action != "rto":
            changes.append(("reattempt", {"date": day.isoformat(), "slot": slot, "note": ""}))

        if changes == [(w["action"], json.loads(w["payload"])) for w in latest]:
            if all(w["status"] == "confirmed" for w in latest):
                await self._update(chat_id, state="resolved", **NO_DRAFT)
                return await self._report(chat_id, latest)
            if any(w["status"] in writes.UNFINISHED for w in latest):  # the worker is on it
                await self._update(chat_id, state="writing", **NO_DRAFT)
                return await self._report(chat_id, latest)

        if client is None:
            return await self._hand_over(chat_id)
        await writes.record_landed(self.pool, client, chat_id)
        try:
            ids = await writes.save(self.pool, chat_id, changes)
        except writes.Blocked:
            return ""  # opted out meanwhile; message() drops the reply
        await self._update(chat_id, **NO_DRAFT)
        await writes.send_all(self.pool, client, ids, now=now, retry_base=self.retry_base,
                              stopped=lambda: chat_id in self._stopped,
                              held=lambda: chat_id in self._human)
        done = await self._latest_decision(chat_id)
        if not all(w["status"] == "confirmed" for w in done):
            return await self._report(chat_id, done)
        booked = next((w for w in done if w["action"] == "reattempt"), None)
        if booked is None:
            return await self._report(chat_id, done)
        day, slot = self._choice(booked)
        if done[0]["action"] in SAVED:
            saved = await self._say(chat_id, SAVED[done[0]["action"]])
            return await self._say(chat_id, "saved_and_booked", saved=saved, day=day, slot=slot)
        return await self._say(chat_id, "booked", day=day, slot=slot)

    async def _report(self, chat_id, latest) -> str:
        """Where the latest decision stands."""
        statuses = {w["status"] for w in latest}
        booking = next((w for w in latest if w["action"] == "reattempt"), None)
        only_booking = booking is not None and len(latest) == 1
        day, slot = self._choice(booking) if booking else (None, None)
        if statuses & {"rejected", "mismatch"}:
            failed = await self._say(chat_id, "failed" if only_booking else "failed_change")
            standing = await self._standing(chat_id, self.now())
            if only_booking and standing and "mismatch" not in statuses:
                kept = await self._say(chat_id, "still_booked", day=standing[0], slot=standing[1])
                return f"{failed} {kept}"
            return failed
        if statuses & set(writes.UNFINISHED):
            if only_booking:
                return await self._say(chat_id, "processing", day=day, slot=slot)
            return await self._say(chat_id, "processing_change")
        if "confirmed" not in statuses:
            return await self._ask_both(chat_id)
        if booking and booking["status"] == "confirmed":
            return await self._say(chat_id, "already_booked", day=day, slot=slot)
        if latest[0]["action"] == "rto":
            return await self._say(chat_id, "returned")
        return await self._after_fix(chat_id, latest[0]["action"])

    async def _after_fix(self, chat_id, action: str) -> str:
        """A fix is saved. Repeat the booked day if there is one, else ask for one."""
        chat = await self._chat(chat_id)
        saved = await self._say(chat_id, SAVED[action])
        if chat["state"] != "resolved":  # "resolved" means the TMS shows a booked delivery
            try:
                return await self._say(chat_id, "need_slot", saved=saved)
            except AskedEnough:  # saved, but we may not ask when: a person arranges it
                return f"{saved} {await self._hand_over(chat_id, drop_unsent=False)}"
        client = await self._client(chat_id)
        try:
            booked = (await client.get_shipment(chat["awb"], timeout=5.0)).next_attempt if client \
                else None
        except TmsError:
            booked = None
        if booked is None:
            return await self._say(chat_id, "stays_booked_no_date", saved=saved)
        return await self._say(chat_id, "stays_booked", saved=saved,
                               day=date.fromisoformat(booked.date), slot=booked.slot)

    @staticmethod
    def _fix_without_booking(latest) -> bool:
        return bool(latest) and all(w["action"] in writes.FIXES and w["status"] == "confirmed"
                                    for w in latest)

    async def _close_politely(self, chat_id) -> str:
        """Abuse with nothing asked: no TMS write, and drop what has not been sent."""
        await writes.retire(self.pool, chat_id, ("not_sent",))
        await self._update(chat_id, state="needs_ops", draft_date=None, draft_slot=None,
                           ops_label="Closed politely", **NO_DRAFT)
        await add_event(self.pool, chat_id, "needs_ops", "closed politely")
        return await self._say(chat_id, "close")

    async def _hand_over(self, chat_id, *, drop_unsent: bool = True) -> str:
        if drop_unsent:
            await writes.retire(self.pool, chat_id, ("not_sent",), ("reattempt", "rto"))
        if self._fix_without_booking(await self._latest_decision(chat_id)):
            await self._update(chat_id, ops_label="Fixed, needs a slot")
        await self._update(chat_id, state="needs_ops")
        await add_event(self.pool, chat_id, "needs_ops")
        return await self._say(chat_id, "needs_ops")

    async def _waiting_for_team(self, chat_id) -> str:
        latest = await self._latest_decision(chat_id)
        if any(w["status"] in ("rejected", "mismatch") for w in latest):
            return await self._report(chat_id, latest)
        return await self._say(chat_id, "needs_ops")

    async def _take_notice(self, chat_id) -> str | None:
        """The "it could not be saved" message, if the customer is still owed it. Only once."""
        chat = await self._chat(chat_id)
        if not chat["fix_notice"] or chat["opted_out_at"]:
            return None
        await self._update(chat_id, fix_notice=None)
        return await self._say(chat_id, "fix_refused", what=FIX_NAMES[chat["fix_notice"]])

    # ---------- background work ----------

    async def finish_due_writes(self) -> None:
        await self._finish_stops()
        rows = await self.pool.fetch(
            "SELECT id, conversation_id FROM tms_writes WHERE status = ANY($1::text[]) "
            "AND next_try_at <= now() ORDER BY next_try_at, id LIMIT 20", list(writes.UNFINISHED))
        await asyncio.gather(*(self._finish(row["id"], row["conversation_id"]) for row in rows))

    async def _finish_stops(self) -> None:
        """A STOP cut short by a restart: save its opt-out, which this round then sends."""
        for row in await self.pool.fetch("SELECT id FROM conversations WHERE stop_pending"):
            chat_id = row["id"]
            if chat_id in self._opting_out:
                continue
            try:
                async with self._locks[chat_id]:
                    if (await self._chat(chat_id))["stop_pending"]:
                        await self._save_opt_out(chat_id, await self._client(chat_id))
            except Exception as error:
                log.error("opt-out of chat %s not saved: %s", chat_id, type(error).__name__)

    async def opt_out_other_orders(self) -> None:
        """After a live STOP: save an opt-out for the phone's other open orders.

        The retry job sends them. It can take minutes (the TMS list is long and rate limited),
        so it runs beside the retries, and is marked done only at the end.
        """
        for row in await self.pool.fetch(
                "SELECT phone_hash, conversation_id FROM opt_outs "
                "WHERE conversation_id IS NOT NULL AND others_done_at IS NULL"):
            try:
                await self._opt_out_others(row["phone_hash"], row["conversation_id"])
            except Exception as error:  # tried again next round
                log.error("other orders of chat %s not opted out: %s",
                          row["conversation_id"], type(error).__name__)

    async def _opt_out_others(self, phone_hash: str, stop_chat) -> None:
        chat = await self._chat(stop_chat)
        # Orders we already hold a chat for first: these need no TMS search. A booked delivery
        # is still open, though the TMS no longer lists it, so the shipment is what we check.
        for other in await self.pool.fetch(
                "SELECT id, awb, tms_key_hash FROM conversations "
                "WHERE phone_hash = $1 AND id <> $2 AND NOT is_eval", phone_hash, stop_chat):
            client = await self._client(other["id"])
            if client is None and other["tms_key_hash"] == chat["tms_key_hash"]:
                await self._update(other["id"], tms_key_encrypted=chat["tms_key_encrypted"])
                client = await self._client(other["id"])
            if client is None:  # its key is deleted: nothing can be sent for it
                await self._update(other["id"], ops_label="Opt-out not sent to the TMS")
                continue
            shipment = await client.get_shipment(other["awb"], background=True,
                                                 timeout=self.list_timeout)
            if shipment.status not in FINISHED:
                await self._opt_out_order(other["id"])

        client = await self._client(stop_chat)
        if client is None:
            raise LookupError("no TMS key")
        page = 1
        while page:
            listed = await client.list_ndrs(status="open", page=page, background=True,
                                            timeout=self.list_timeout)
            for ndr in listed.data:
                phone = ndr.customer.phone if ndr.customer else None
                if ndr.awb == chat["awb"] or self.keys.phone_hash(phone) != phone_hash:
                    continue
                # A test order with no chat here yet (still being made, or made on another
                # computer) is left alone too.
                if ndr.customer.name == TEST_NAME:
                    continue
                # An eval chat for this order is left alone: the WHERE returns no row for it.
                other_id = await self.pool.fetchval(
                    "INSERT INTO conversations (id, tms_key_hash, tms_key_encrypted, awb, "
                    "reason_code, state, is_eval, phone_hash, opted_out_at) "
                    "VALUES ($1, $2, $3, $4, $5, 'opted_out', false, $6, now()) "
                    "ON CONFLICT (tms_key_hash, awb) DO UPDATE SET "
                    "tms_key_encrypted = EXCLUDED.tms_key_encrypted "
                    "WHERE NOT conversations.is_eval RETURNING id",
                    uuid.uuid4(), chat["tms_key_hash"], chat["tms_key_encrypted"], ndr.awb,
                    ndr.reason_code, phone_hash)
                if other_id:
                    await self._opt_out_order(other_id)
            page = listed.next_page
        await self.pool.execute(
            "UPDATE opt_outs SET others_done_at = now() WHERE phone_hash = $1", phone_hash)

    async def _opt_out_order(self, chat_id) -> None:
        async with self._locks[chat_id]:
            await self._save_opt_out(chat_id, await self._client(chat_id))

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
                                      retry_base=self.retry_base, resumed=True,
                                      stopped=lambda: chat_id in self._stopped,
                                      held=lambda: chat_id in self._human)
                    # Eval chats hear it in their next reply; live chats are told now.
                    chat = await self._chat(chat_id)
                    if not chat["is_eval"] and chat["owner"] == "agent":
                        notice = await self._take_notice(chat_id)
                        if notice:
                            await self._record(chat_id, "agent", notice)
        except Exception as error:  # one bad write must not stop the others
            log.error("write %s not finished: %s", write_id, type(error).__name__)

    async def forget_old_keys(self) -> None:
        await self.pool.execute(
            "UPDATE conversations c SET tms_key_encrypted = NULL, name_encrypted = NULL "
            "WHERE (tms_key_encrypted IS NOT NULL OR name_encrypted IS NOT NULL) "
            "AND last_message_at < now() - interval '24 hours' "
            "AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.conversation_id = c.id "
            "AND o.others_done_at IS NULL) "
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

    async def _latest_decision(self, chat_id) -> list:
        """The writes of the newest confirmed decision, in the order they are sent."""
        return await self.pool.fetch(
            "SELECT * FROM tms_writes WHERE conversation_id = $1 AND decision_number = "
            "(SELECT max(decision_number) FROM tms_writes WHERE conversation_id = $1) "
            "ORDER BY id", chat_id)

    @staticmethod
    def _choice(write) -> tuple[date, str]:
        payload = json.loads(write["payload"])
        return date.fromisoformat(payload["date"]), payload["slot"]

    async def _said_before(self, chat_id) -> set[str]:
        rows = await self.pool.fetch(
            "SELECT text FROM messages WHERE conversation_id = $1 AND sender = 'agent' "
            "AND created_at >= COALESCE((SELECT max(created_at) FROM timeline_events "  # a restart
            "WHERE conversation_id = $1 AND event = 'conversation_opened'), '-infinity')", chat_id)
        return {row["text"] for row in rows}

    async def _asked_enough(self, chat_id) -> bool:
        """Two day or slot questions since their last choice, or told to stop since their last
        day or slot. Read from the timeline, so a hand back to the agent resets neither."""
        return await self.pool.fetchval(
            "WITH seen AS (SELECT event, id FROM timeline_events WHERE conversation_id = $1) "
            "SELECT count(*) FILTER (WHERE event = 'asked_when' AND id > COALESCE((SELECT max(id) "
            "FROM seen WHERE event IN ('gave_time', 'gave_choice', 'agreed', 'conversation_opened')), 0)) "
            ">= 2 OR COALESCE(max(id) FILTER (WHERE event = 'asked_to_stop_asking'), 0) > "
            "COALESCE(max(id) FILTER (WHERE event = 'gave_time'), 0) FROM seen", chat_id)

    async def _say(self, chat_id, template: str, **values) -> str:
        if template in ASKS_WHEN and await self._asked_enough(chat_id):
            raise AskedEnough(template)
        spoken = (await self._chat(chat_id))["language"] or "en"
        said, english = render_pair(template, await self._said_before(chat_id), spoken, **values)
        if said != english:
            self._english[chat_id][said] = english
        if template in ASKS_WHEN:
            self._asking[chat_id].add(said)
        return said

    async def _record(self, chat_id, sender: str, text: str, *, if_agent: bool = False,
                      db=None, author: str | None = None) -> int | None:
        """if_agent: store it only while the agent owns the chat; None if a person took it.
        db: a connection, to store it as part of that connection's transaction."""
        english, asking = None, set()
        if sender == "agent":
            asking = self._asking.pop(chat_id, set())
            parts = self._english.pop(chat_id, {})
            translated = text
            # Longest first, twice: a saved sentence can sit inside another one.
            for said in sorted(parts, key=len, reverse=True) * 2:
                translated = translated.replace(said, parts[said])
            english = translated if translated != text else None
        message_id = await (db or self.pool).fetchval(
            "WITH chat AS (SELECT id FROM conversations WHERE id = $1 "
            "AND (NOT $5 OR owner = 'agent') FOR UPDATE) "
            "INSERT INTO messages (conversation_id, sender, text, english, author) "
            "SELECT id, $2, $3, $4, $6 FROM chat RETURNING id", chat_id, sender, text, english,
            if_agent, author)
        if message_id and any(question in text for question in asking):
            await add_event(db or self.pool, chat_id, "asked_when")
        return message_id

    async def _note(self, message_id: int, fields: dict, read_by: str) -> None:
        await self.pool.execute("UPDATE messages SET understood = $2, read_by = $3 WHERE id = $1",
                                message_id, json.dumps(fields), read_by)
