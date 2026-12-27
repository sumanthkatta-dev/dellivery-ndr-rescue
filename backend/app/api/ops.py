"""The ops console's endpoints: log in, read the chats, take one over, play a test customer.

Two logins. "ops" sees every chat. "demo" (published in the README) sees only chats made with
our own sandbox TMS key, so nothing another caller sent us is public. It can act only on test
chats; it can read the others made with that key.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import datetime
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from app.agent import takeover
from app.agent.chats import TEST_NAME
from app.privacy.screen import hide_phones
from app.tms.errors import TmsError

from . import numbers, status

SESSION_SECONDS = 12 * 3600
NEWEST = 300
# Test chats: enough to try things, not enough to use up Gemini or the TMS's 30 calls a minute.
PER_SESSION, PER_DAY_DEMO, PER_CHAT = 5, 30, 30


class OpsAuth:
    def __init__(self, secret: str, passwords: dict, demo_key_hash: str | None,
                 demo_key: str | None = None):
        """passwords: {"ops": ..., "demo": ...}; a missing one cannot log in."""
        key = hmac.new(secret.encode(), b"ops-session", hashlib.sha256).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(key))
        self.passwords = {role: value for role, value in passwords.items() if value}
        self.demo_key_hash = demo_key_hash
        self.demo_key = demo_key  # test orders are made with it
        self.creating = asyncio.Lock()  # so two clicks cannot slip past the limits
        self._failures: list[float] = []

    def _stamp(self, role: str) -> str:  # changing a password ends its sessions
        return hashlib.sha256(self.passwords[role].encode()).hexdigest()[:16]

    async def log_in(self, name: str, password: str) -> tuple[str, str] | None:
        """(role, token). The name is who is using it, for the takeover log."""
        now = time.monotonic()
        self._failures = [t for t in self._failures if now - t < 60]
        found = None
        for role, expected in self.passwords.items():
            if hmac.compare_digest(password.encode(), expected.encode()):
                found = role
        if found is None:
            self._failures.append(now)
            # Slow down guessing without locking anyone out.
            await asyncio.sleep(min(max(len(self._failures) - 5, 0) * 0.5, 5.0))
            return None
        claims = json.dumps({"role": found, "stamp": self._stamp(found), "name": name,
                             "sid": secrets.token_hex(8)})
        return found, self._fernet.encrypt(claims.encode()).decode()

    def who(self, token: str) -> dict | None:
        """{role, name, sid} of a good token."""
        try:
            claims = json.loads(self._fernet.decrypt(token.encode(), ttl=SESSION_SECONDS))
            role, stamp, _, _ = claims["role"], claims["stamp"], claims["name"], claims["sid"]
        except (InvalidToken, ValueError, KeyError):
            return None
        return claims if role in self.passwords and stamp == self._stamp(role) else None


router = APIRouter(prefix="/api/ops")


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    password: SecretStr = Field(min_length=1, max_length=200)


def session(request: Request, response: Response, authorization: str = Header("")) -> dict:
    response.headers["Cache-Control"] = "no-store"
    who = request.app.state.ops.who(authorization.removeprefix("Bearer "))
    if who is None:
        raise HTTPException(401, "log in first")
    return who


@router.post("/login")
async def login(body: Login, request: Request) -> dict:
    found = await request.app.state.ops.log_in(body.name, body.password.get_secret_value())
    if found is None:
        raise HTTPException(401, "wrong password")
    return {"role": found[0], "token": found[1], "expires_in": SESSION_SECONDS}


def _scope(request: Request, role: str) -> tuple[str, list]:
    """The SQL condition that keeps a login to the chats it may see."""
    if role == "ops":
        return "TRUE", []
    key_hash = request.app.state.ops.demo_key_hash
    return ("c.tms_key_hash = $1", [key_hash]) if key_hash else ("FALSE", [])


# Each chat with: idle (a person has it and has done nothing for 30 minutes) and attention.
# problem_at is the newest thing wrong; "Mark as done" settles everything up to then.
_CHATS = """
SELECT c.*, p.idle, o.held AS held_overnight,
       floor(extract(epoch FROM o.contacted_at - o.attempted_at) / 60)::int AS contacted_after,
       COALESCE(p.problem_at > COALESCE(c.done_at, '-infinity'), false) AS attention
FROM conversations c CROSS JOIN LATERAL (
  SELECT c.owner = 'human' AND c.human_active_at < now() - interval '30 minutes' AS idle,
    GREATEST(
      -- handed to the team, or labelled
      CASE WHEN c.state = 'needs_ops' OR c.ops_label IS NOT NULL
           THEN COALESCE(c.attention_at, c.created_at) END,
      -- only the newest decision (and an opt-out): an older refusal that was replaced is settled
      (SELECT max(CASE WHEN w.status IN ('rejected', 'mismatch') THEN w.updated_at
                       ELSE w.created_at + interval '1 minute' END)
       FROM tms_writes w WHERE w.conversation_id = c.id
         AND (w.action = 'opt_out' OR w.decision_number = (SELECT max(d.decision_number)
              FROM tms_writes d WHERE d.conversation_id = c.id))
         AND (w.status IN ('rejected', 'mismatch')
              OR (w.status IN ('pending', 'unknown', 'not_sent')
                  AND w.created_at < now() - interval '1 minute'))),
      CASE WHEN c.owner = 'human' AND c.human_active_at < now() - interval '30 minutes'
           THEN c.human_active_at + interval '30 minutes' END,
      -- the customer wrote again after it was marked done, and it is still with people
      CASE WHEN c.done_at IS NOT NULL AND (c.state = 'needs_ops' OR c.owner = 'human')
           THEN (SELECT max(m.created_at) FROM messages m WHERE m.conversation_id = c.id
                 AND m.sender = 'customer' AND m.created_at > c.done_at) END
    ) AS problem_at
) p
LEFT JOIN pilot_orders o ON o.conversation_id = c.id
"""

# First contact, as counted for the console. Held orders are counted even before they have a chat.
_CONTACT = """
SELECT count(*) AS orders,
  count(*) FILTER (WHERE NOT held AND skipped IS NULL AND (contacted_at IS NOT NULL
                   OR attempted_at < now() - interval '30 minutes')) AS daytime,
  count(*) FILTER (WHERE NOT held AND skipped IS NULL
                   AND contacted_at - attempted_at <= interval '30 minutes') AS within_30,
  count(*) FILTER (WHERE held AND skipped IS NULL) AS held,
  count(*) FILTER (WHERE held AND skipped IS NULL AND contacted_at IS NULL) AS held_waiting,
  count(*) FILTER (WHERE skipped IS NOT NULL) AS skipped
FROM pilot_orders WHERE
"""


async def _writes(pool, ids: list) -> dict:
    """{chat id: its writes, oldest first}, payload already decoded."""
    rows = await pool.fetch(
        "SELECT conversation_id, id, decision_number, action, payload, status, tries, created_at "
        "FROM tms_writes WHERE conversation_id = ANY($1::uuid[]) ORDER BY id", ids)
    found: dict = {}
    for row in rows:
        found.setdefault(row["conversation_id"], []).append(
            {**dict(row), "payload": json.loads(row["payload"])})
    return found


def _summary(row, writes: list) -> dict:
    """What the list and the open chat both show. Fields are named one by one: never the keys,
    hashes or encrypted columns."""
    return {"id": str(row["id"]), "awb": row["awb"], "reason_code": row["reason_code"],
            "city": row["city"], "language": row["language"], "state": row["state"],
            "ops_label": row["ops_label"], "dispute": row["dispute"], "attention": row["attention"], "owner": row["owner"],
            "taken_over_by": row["taken_over_by"] if row["owner"] == "human" else None,
            "is_test": row["is_test"], "last_message_at": row["last_message_at"].isoformat(),
            "is_pilot": row["is_pilot"], "contacted_after": row["contacted_after"],
            "held_overnight": bool(row["held_overnight"]),
            "outcome": status.outcome(row["opted_out_at"] is not None, writes),
            "why": status.why(row, writes) if row["attention"] else None}


@router.get("/chats")
async def chats(request: Request, who: dict = Depends(session)) -> dict:
    """No message text here: a message can hold an address."""
    where, values = _scope(request, who["role"])
    pool = request.app.state.chats.pool
    rows = await pool.fetch(
        f"SELECT c.*, (SELECT sender FROM messages m WHERE m.conversation_id = c.id "
        f"ORDER BY m.id DESC LIMIT 1) AS last_sender FROM ({_CHATS} WHERE {where}) c "
        f"ORDER BY attention DESC, last_message_at DESC LIMIT {NEWEST}", *values)
    writes = await _writes(pool, [row["id"] for row in rows])
    contact_where, contact_values = _scope(request, who["role"])
    contact = await pool.fetchrow(
        _CONTACT + contact_where.replace("c.tms_key_hash", "tms_key_hash"), *contact_values)
    return {"role": who["role"], "name": who["name"], "contact": dict(contact),
            "chats": [{**_summary(row, writes.get(row["id"], [])), "last_sender": row["last_sender"]}
                      for row in rows]}


@router.get("/numbers")
async def figures(request: Request, tests: bool | None = None,
                  who: dict = Depends(session)) -> dict:
    """Counts only, of the chats this login may see. The demo login's are its own key's.

    Unless asked, test chats are counted for the demo login (it has little else) and left out
    for the private one."""
    if tests is None:
        tests = who["role"] != "ops"
    where, values = _scope(request, who["role"])
    pool = request.app.state.chats.pool
    contact = await pool.fetchrow(
        _CONTACT + where.replace("c.tms_key_hash", "tms_key_hash"), *values)
    return {**await numbers.figures(pool, where, values, tests), "contact": dict(contact)}


async def _one(request: Request, chat_id: str, role: str):
    where, values = _scope(request, role)
    try:
        wanted = uuid.UUID(chat_id)
    except ValueError:
        raise HTTPException(404, "chat not found") from None
    row = await request.app.state.chats.pool.fetchrow(
        f"{_CHATS} WHERE {where} AND c.id = ${len(values) + 1}", *values, wanted)
    if row is None:  # also a chat this login may not see: it must not learn that it exists
        raise HTTPException(404, "chat not found")
    return row


@router.get("/chats/{chat_id}")
async def chat(chat_id: str, request: Request, who: dict = Depends(session)) -> dict:
    row = await _one(request, chat_id, who["role"])
    pool, wanted = request.app.state.chats.pool, row["id"]

    async def of_chat(sql: str):
        return await pool.fetch(sql, wanted)

    server_time = await pool.fetchval("SELECT now()")  # sent back by "Mark as done"
    messages = await of_chat("SELECT id, sender, author, text, english, understood, read_by, "
                             "created_at FROM messages WHERE conversation_id = $1 ORDER BY id")
    events = await of_chat("SELECT id, event, detail, created_at FROM timeline_events "
                           "WHERE conversation_id = $1 AND event NOT IN "  # used to count only
                           "('asked_when', 'gave_time', 'gave_choice', 'agreed') ORDER BY id")
    writes = (await _writes(pool, [wanted])).get(wanted, [])
    calls = await of_chat("SELECT id, model, result, input_tokens, output_tokens, cost_usd, ms "
                          "FROM ai_calls WHERE conversation_id = $1 ORDER BY id")

    def plain(record, **changed) -> dict:
        data = {**dict(record), **changed}
        if "created_at" in data:
            data["created_at"] = data["created_at"].isoformat()
        return data

    return {
        "server_time": server_time.isoformat(),
        "chat": {**_summary(row, writes), "phone_last2": row["phone_last2"],
                 "can_act": who["role"] == "ops" or row["is_test"],
                 "can_type": _may_type(row, who["role"]),
                 "opted_out": row["opted_out_at"] is not None},
        "messages": [plain(m, text=hide_phones(m["text"]), english=hide_phones(m["english"]),
                           understood=m["understood"] and json.loads(m["understood"]))
                     for m in messages],
        "events": [plain(e, detail=hide_phones(e["detail"])) for e in events],
        "writes": [{"id": w["id"], "action": w["action"], "status": w["status"],
                    "tries": w["tries"], "created_at": w["created_at"].isoformat(),
                    "payload": {key: hide_phones(str(value))
                                for key, value in w["payload"].items() if value}}
                   for w in writes],
        "ai_calls": [{**dict(c), "cost_usd": float(c["cost_usd"] or 0)} for c in calls],
    }


# ---------- acting on a chat ----------


def _may_type(row, role: str) -> bool:
    """Who may write as the customer: anyone on a test chat, the private login on a pilot one."""
    return row["is_test"] or (role == "ops" and row["is_pilot"] and not row["is_eval"])


async def _may_act(request: Request, chat_id: str, who: dict):
    row = await _one(request, chat_id, who["role"])
    if who["role"] != "ops" and not row["is_test"]:
        raise HTTPException(403, "The demo login can act only on test chats.")
    return row


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Seen(BaseModel):
    seen_at: datetime


async def _do(action) -> dict:
    try:
        await action
    except takeover.Refused as refused:
        raise HTTPException(409, str(refused)) from None
    return {}


@router.post("/chats/{chat_id}/takeover")
async def take_over(chat_id: str, request: Request, who: dict = Depends(session)) -> dict:
    row = await _may_act(request, chat_id, who)
    return await _do(takeover.take_over(request.app.state.chats, row["id"], who["name"]))


@router.post("/chats/{chat_id}/reply")
async def reply(chat_id: str, body: Text, request: Request, who: dict = Depends(session)) -> dict:
    row = await _may_act(request, chat_id, who)
    return await _do(takeover.reply(request.app.state.chats, row["id"], who["name"], body.text))


@router.post("/chats/{chat_id}/return")
async def give_back(chat_id: str, request: Request, who: dict = Depends(session)) -> dict:
    row = await _may_act(request, chat_id, who)
    return await _do(takeover.give_back(request.app.state.chats, row["id"], who["name"]))


@router.post("/chats/{chat_id}/done")
async def done(chat_id: str, body: Seen, request: Request, who: dict = Depends(session)) -> dict:
    row = await _may_act(request, chat_id, who)
    return await _do(takeover.mark_done(request.app.state.chats, row["id"], who["name"], body.seen_at))


# ---------- the test chat: the person at the console plays the customer ----------


class NewTest(BaseModel):
    reason: Literal["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE",
                    "COD_NOT_READY", "CUSTOMER_REFUSED"]
    language: Literal["en", "hi", "ta", "hinglish"]
    # Only cities the sandbox keeps: it silently turns any other into Mumbai.
    city: Literal["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Pune", "Jaipur"]
    request_id: uuid.UUID  # the same for a double click or a retry, so one order is made


@router.post("/test-chats")
async def new_test_chat(body: NewTest, request: Request, who: dict = Depends(session)) -> dict:
    ops, running = request.app.state.ops, request.app.state.chats
    if not ops.demo_key:
        raise HTTPException(503, "Test chats are not set up: the sandbox key is missing.")
    pool, once = running.pool, str(body.request_id)
    async with ops.creating:
        made = await pool.fetchval("SELECT id FROM conversations WHERE test_key = $1", once)
        if made:
            return {"id": str(made)}
        counts = await pool.fetchrow(
            "SELECT count(*) FILTER (WHERE created_session = $1) AS mine, "
            "count(*) FILTER (WHERE created_role = 'demo' "
            "AND created_at > now() - interval '1 day') AS demo "
            "FROM conversations WHERE is_test", who["sid"])
        if counts["mine"] >= PER_SESSION:
            raise HTTPException(429, f"You have made {PER_SESSION} test chats, the limit for one login.")
        if who["role"] != "ops" and counts["demo"] >= PER_DAY_DEMO:
            raise HTTPException(429, "The demo's test chat limit for today is used up.")
        try:
            ndr = await running.make_client(ops.demo_key).create_sandbox_ndr(
                reason_code=body.reason, language=body.language, city=body.city,
                customer_name=TEST_NAME, idempotency_key=once)
            chat_id, _ = await running.start(ndr.awb, ops.demo_key)
        except TmsError:
            raise HTTPException(503, "The delivery system is not answering. Try again.") from None
        await pool.execute(
            "UPDATE conversations SET is_test = true, created_role = $2, created_session = $3, "
            "test_key = $4 WHERE id = $1", chat_id, who["role"], who["sid"], once)
    return {"id": str(chat_id)}


@router.post("/chats/{chat_id}/customer")
async def as_customer(chat_id: str, body: Text, request: Request,
                      who: dict = Depends(session)) -> dict:
    row = await _one(request, chat_id, who["role"])
    if not _may_type(row, who["role"]):
        raise HTTPException(403, "Only a test chat can be written to as the customer.")
    running = request.app.state.chats
    sent = await running.pool.fetchval(
        "SELECT count(*) FROM messages WHERE conversation_id = $1 AND sender = 'customer'", row["id"])
    if sent >= PER_CHAT:
        raise HTTPException(429, "This test chat is full. Start a new one.")
    await running.message(row["id"], body.text)
    return {}
