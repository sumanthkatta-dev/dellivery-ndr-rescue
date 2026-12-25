"""The ops console's endpoints: log in, list the chats, open one. All read only.

Two logins. "ops" sees every chat. "demo" (published in the README) sees only chats made with
our own sandbox TMS key, so nothing another caller sent us is public.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from app.privacy.screen import hide_phones

SESSION_SECONDS = 12 * 3600
NEWEST = 300


class OpsAuth:
    def __init__(self, secret: str, passwords: dict, demo_key_hash: str | None):
        """passwords: {"ops": ..., "demo": ...}; a missing one cannot log in."""
        key = hmac.new(secret.encode(), b"ops-session", hashlib.sha256).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(key))
        self.passwords = {role: value for role, value in passwords.items() if value}
        self.demo_key_hash = demo_key_hash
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
        claims = json.dumps({"role": found, "stamp": self._stamp(found), "name": name})
        return found, self._fernet.encrypt(claims.encode()).decode()

    def role(self, token: str) -> str | None:
        try:
            claims = json.loads(self._fernet.decrypt(token.encode(), ttl=SESSION_SECONDS))
            role, stamp = claims["role"], claims["stamp"]
        except (InvalidToken, ValueError, KeyError):
            return None
        return role if role in self.passwords and stamp == self._stamp(role) else None


router = APIRouter(prefix="/api/ops")


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    password: SecretStr = Field(min_length=1, max_length=200)


def session(request: Request, response: Response, authorization: str = Header("")) -> str:
    response.headers["Cache-Control"] = "no-store"
    role = request.app.state.ops.role(authorization.removeprefix("Bearer "))
    if role is None:
        raise HTTPException(401, "log in first")
    return role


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


# Something a person should look at. Only the newest decision's writes (and an opt-out) count: a
# refused write that a later one replaced is settled. A write gets a minute before it counts.
_ATTENTION = """(c.state = 'needs_ops' OR c.ops_label IS NOT NULL OR EXISTS (
    SELECT 1 FROM tms_writes w WHERE w.conversation_id = c.id
    AND (w.action = 'opt_out' OR w.decision_number =
         (SELECT max(decision_number) FROM tms_writes d WHERE d.conversation_id = c.id))
    AND (
        w.status IN ('unknown', 'not_sent', 'rejected', 'mismatch')
        OR (w.status = 'pending' AND w.created_at < now() - interval '1 minute'))))"""


@router.get("/chats")
async def chats(request: Request, role: str = Depends(session)) -> dict:
    """No message text here: a message can hold an address."""
    where, values = _scope(request, role)
    rows = await request.app.state.chats.pool.fetch(
        f"SELECT c.id, c.awb, c.reason_code, c.city, c.language, c.state, c.ops_label, "
        f"c.last_message_at, {_ATTENTION} AS attention, "
        "(SELECT sender FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) "
        f"AS last_sender FROM conversations c WHERE {where} "
        f"ORDER BY attention DESC, c.last_message_at DESC LIMIT {NEWEST}", *values)
    return {"role": role, "chats": [{**dict(row), "id": str(row["id"]),
                                     "last_message_at": row["last_message_at"].isoformat()}
                                    for row in rows]}


@router.get("/chats/{chat_id}")
async def chat(chat_id: str, request: Request, role: str = Depends(session)) -> dict:
    where, values = _scope(request, role)
    pool = request.app.state.chats.pool
    try:
        wanted = uuid.UUID(chat_id)
    except ValueError:
        raise HTTPException(404, "chat not found") from None
    row = await pool.fetchrow(
        f"SELECT c.*, {_ATTENTION} AS attention FROM conversations c "
        f"WHERE {where} AND c.id = ${len(values) + 1}", *values, wanted)
    if row is None:  # also a chat this login may not see: it must not learn that it exists
        raise HTTPException(404, "chat not found")

    async def of_chat(sql: str):
        return await pool.fetch(sql, wanted)

    messages = await of_chat("SELECT id, sender, text, english, understood, read_by, created_at "
                             "FROM messages WHERE conversation_id = $1 ORDER BY id")
    events = await of_chat("SELECT id, event, detail, created_at FROM timeline_events "
                           "WHERE conversation_id = $1 ORDER BY id")
    writes = await of_chat("SELECT id, action, payload, status, tries, created_at FROM tms_writes "
                           "WHERE conversation_id = $1 ORDER BY id")
    calls = await of_chat("SELECT id, model, result, input_tokens, output_tokens, cost_usd, ms "
                          "FROM ai_calls WHERE conversation_id = $1 ORDER BY id")

    def plain(record, **changed) -> dict:
        data = {**dict(record), **changed}
        if "created_at" in data:
            data["created_at"] = data["created_at"].isoformat()
        return data

    return {  # fields are named one by one: never the keys, hashes or encrypted columns
        "chat": {"id": str(row["id"]), "awb": row["awb"], "reason_code": row["reason_code"],
                 "city": row["city"], "language": row["language"], "state": row["state"],
                 "ops_label": row["ops_label"], "attention": row["attention"],
                 "phone_last2": row["phone_last2"],
                 "last_message_at": row["last_message_at"].isoformat()},
        "messages": [plain(m, text=hide_phones(m["text"]), english=hide_phones(m["english"]),
                           understood=m["understood"] and json.loads(m["understood"]))
                     for m in messages],
        "events": [plain(e, detail=hide_phones(e["detail"])) for e in events],
        "writes": [plain(w, payload={key: hide_phones(str(value))
                                     for key, value in json.loads(w["payload"]).items() if value})
                   for w in writes],
        "ai_calls": [{**dict(c), "cost_usd": float(c["cost_usd"] or 0)} for c in calls],
    }
