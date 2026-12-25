"""A person takes a chat, replies, gives it back, or marks its problem as done.

While a person owns a chat the agent sends nothing, asks no AI and starts no TMS write.
STOP still works. A write that may already have reached the TMS is still finished.
"""

from datetime import datetime

from app.agent.templates import OutOfWordings
from app.db import add_event
from app.tms import writes


class Refused(Exception):
    """The action is not possible now. The text is shown to the person who asked."""


async def take_over(chats, chat_id, name: str) -> None:
    chats._human.add(chat_id)  # stops a write still waiting its turn for the TMS
    # At once, without waiting for the chat's lock: a message may be in the middle of being
    # answered, and it must see the new owner before it sends or writes anything.
    async with chats.pool.acquire() as db, db.transaction():
        taken = await db.fetchval(
            "UPDATE conversations SET owner = 'human', taken_over_by = $2, taken_over_at = now(), "
            "human_active_at = now() WHERE id = $1 AND opted_out_at IS NULL RETURNING id",
            chat_id, name)
        if taken:
            await writes.retire(db, chat_id, ("not_sent",))
            await add_event(db, chat_id, "taken_over", name)
    if not taken:
        chats._human.discard(chat_id)
        raise Refused("This customer opted out. Nothing more can be sent.")

    async with chats._locks[chat_id]:  # after that message is finished: clear what it left
        await writes.retire(chats.pool, chat_id, ("not_sent",))
        await chats._clear_draft(chat_id)


async def reply(chats, chat_id, name: str, text: str) -> None:
    # One statement, so a STOP that arrives at the same moment wins.
    sent = await chats.pool.fetchval(
        "WITH chat AS (UPDATE conversations SET human_active_at = now(), last_message_at = now() "
        "WHERE id = $1 AND owner = 'human' AND opted_out_at IS NULL RETURNING id) "
        "INSERT INTO messages (conversation_id, sender, text, author) "
        "SELECT id, 'human', $2, $3 FROM chat RETURNING id", chat_id, text, name)
    if not sent:
        raise Refused("Take over the chat first. After STOP nothing can be sent.")


async def give_back(chats, chat_id, name: str) -> None:
    """The agent takes over again, with nothing half agreed: a "yes" now books nothing."""
    async with chats._locks[chat_id]:
        chat = await chats._chat(chat_id)
        if chat["owner"] != "human":
            raise Refused("The agent already has this chat.")
        await chats._clear_draft(chat_id)
        columns = {"owner": "agent", "unclear_count": 0}
        # A booked, saving or opted-out chat stays as it is.
        if chat["state"] in ("waiting_for_customer", "needs_ops", "confirming"):
            columns["state"] = "collecting_details"
        # Only a chat still waiting for an address: not one that booked or saved something.
        waiting = columns.get("state", chat["state"]) == "collecting_details"
        if chat["reason_code"] == "ADDRESS_ISSUE" and waiting and not await chats.pool.fetchval(
                "SELECT 1 FROM tms_writes WHERE conversation_id = $1 AND status = 'confirmed' "
                "AND action IN ('address_update', 'reattempt', 'rto')", chat_id):
            columns["draft_action"] = "address_update"  # typed address text never goes to the AI
        await chats._update(chat_id, **columns)
        chats._human.discard(chat_id)
        await add_event(chats.pool, chat_id, "returned_to_agent", name)
        await _say_where_things_stand(chats, chat_id)


async def _say_where_things_stand(chats, chat_id) -> None:
    """After a hand back: a booked chat is resolved, and a customer left waiting hears once what
    is booked or what is still needed. Their old message is not read, so nothing is booked."""
    chat = await chats._chat(chat_id)
    if chat["opted_out_at"]:
        return
    standing = await chats._standing(chat_id, chats.now())
    if standing and chat["state"] != "writing":
        await chats._update(chat_id, state="resolved", draft_date=standing[0],
                            draft_slot=standing[1])
    last = await chats.pool.fetchval(
        "SELECT sender FROM messages WHERE conversation_id = $1 ORDER BY id DESC LIMIT 1", chat_id)
    if last != "customer":
        return
    chat, latest = await chats._chat(chat_id), await chats._latest_decision(chat_id)
    try:
        if standing:
            text = await chats._say(chat_id, "still_booked", day=standing[0], slot=standing[1])
        elif chat["state"] in ("writing", "resolved") and latest:
            text = await chats._report(chat_id, latest)
        else:
            text = await chats._reminder(chat)
    except OutOfWordings:
        return
    await chats._record(chat_id, "agent", text, if_agent=True, author="unprompted")


async def mark_done(chats, chat_id, name: str, seen_at: datetime) -> None:
    """Settles what the person had on screen. A problem that came after stays flagged."""
    await chats._update(chat_id, done_by=name)
    await chats.pool.execute(
        "UPDATE conversations SET done_at = LEAST($2, now()) WHERE id = $1", chat_id, seen_at)
    await add_event(chats.pool, chat_id, "marked_done", name)
