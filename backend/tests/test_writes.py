"""Saving and retrying every kind of write, against a real Postgres and the fake TMS."""

import asyncio
import contextlib
import uuid

import asyncpg
import pytest

from app.tms import writes
from fake_tms import FakeTMS
from test_eval_flow import WEDNESDAY, empty_database, rows, run, server, start  # noqa: F401

ADDRESS = {"line1": "12 Test Lane", "landmark": "Near Test Gate", "city": "Mumbai",
           "pincode": "400050"}
VISIT = {"date": "2026-12-24", "slot": "evening", "note": ""}
NEW = {"address_update": ADDRESS, "prepaid": {}, "rto": {"reason": "customer asked"},
       "opt_out": {}}
AFTER = {"address_update": "collecting_details", "prepaid": "collecting_details",
         "rto": "resolved", "opt_out": "opted_out"}


async def chat_id(web) -> uuid.UUID:
    return uuid.UUID((await start(web))["conversation_id"])


async def decide(web, chat, *changes) -> list[int]:
    return await writes.save(web.chats.pool, chat, list(changes))


async def send_now(web, chat, ids) -> list[str]:
    client = await web.chats._client(chat)
    return await writes.send_all(web.chats.pool, client, ids, now=WEDNESDAY, retry_base=0)


async def table() -> list[tuple[str, str]]:
    found = await rows("SELECT action, status FROM tms_writes ORDER BY id")
    return [(r["action"], r["status"]) for r in found]


async def state() -> str:
    return (await rows("SELECT state FROM conversations"))[0]["state"]


def changed(fake) -> list[str]:
    return [action for action, _ in fake.bookings]


@pytest.mark.parametrize("action", NEW)
def test_lost_reply_changes_once_with_one_key(action):
    fake = FakeTMS()
    fake.post_faults = ["lost-saved"]

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, (action, NEW[action]))
            assert await send_now(web, chat, ids) == ["confirmed"]
            assert await state() == AFTER[action]

    run(scenario())
    assert len(fake.bookings) == 1 and len(fake.posts()) == 2
    assert fake.posts()[0][2] == fake.posts()[1][2]


@pytest.mark.parametrize("action", NEW)
def test_unanswered_write_is_finished_by_the_worker(action):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, (action, NEW[action]))
            fake.post_faults = ["500"] * 500
            assert await send_now(web, chat, ids) == ["unknown"]
            fake.post_faults = []
            await web.chats.finish_due_writes()
            assert await table() == [(action, "confirmed")]
        assert len({r[2] for r in fake.posts()}) == 1 and len(fake.bookings) == 1

    run(scenario())


@pytest.mark.parametrize("action", NEW)
def test_resumed_write_that_was_saved_is_not_reported_as_failed(action):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, (action, NEW[action]))
            fake.post_faults = ["500-saved"] + ["500"] * 500
            assert await send_now(web, chat, ids) == ["unknown"]
            fake.post_faults = ["422"]
            await web.chats.finish_due_writes()
            assert await table() == [(action, "confirmed")]

    run(scenario())


def test_address_then_booking():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS), ("reattempt", VISIT))
            assert await send_now(web, chat, ids) == ["confirmed", "confirmed"]
            assert await state() == "resolved"
            keys = [r[2] for r in fake.posts()]
            assert len(set(keys)) == 2
        assert changed(fake) == ["address", "reattempt"]

    run(scenario())


def test_refused_address_books_nothing():
    fake = FakeTMS()
    fake.post_faults = ["422"]

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS), ("reattempt", VISIT))
            await send_now(web, chat, ids)
            await web.chats.finish_due_writes()
            assert await table() == [("address_update", "rejected"), ("reattempt", "superseded")]
            assert await state() == "needs_ops"
        assert fake.bookings == []

    run(scenario())


def test_booking_waits_for_an_unanswered_address():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS), ("reattempt", VISIT))
            fake.post_faults = ["500"] * 500
            assert await send_now(web, chat, ids) == ["unknown", "pending"]
            assert {r[1].rsplit("/", 1)[-1] for r in fake.posts()} == {"address"}
            assert await state() == "writing"
            fake.post_faults = []
            await web.chats.finish_due_writes()
            await web.chats.finish_due_writes()
            assert await state() == "resolved"
        assert changed(fake) == ["address", "reattempt"]

    run(scenario())


@pytest.mark.parametrize("second, expected", [
    ("reattempt", ["unknown", "pending"]),        # a day does not cancel an address fix
    ("address_update", ["superseded", "pending"]),
    ("rto", ["superseded", "pending"]),
    ("opt_out", ["superseded", "pending"]),
])
def test_what_a_new_decision_retires(second, expected):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS))
            fake.post_faults = ["500"] * 500
            await send_now(web, chat, ids)
            await decide(web, chat, (second, VISIT if second == "reattempt" else NEW[second]))
            assert [status for _, status in await table()] == expected

    run(scenario())


def test_replacing_an_address_also_drops_the_booking_waiting_on_it():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            await decide(web, chat, ("address_update", ADDRESS), ("reattempt", VISIT))
            await decide(web, chat, ("address_update", {**ADDRESS, "line1": "14 Test Lane"}))
            assert [status for _, status in await table()] == ["superseded", "superseded",
                                                               "pending"]

    run(scenario())


def test_nothing_retires_an_opt_out():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            await decide(web, chat, ("opt_out", {}))
            await writes.retire(web.chats.pool, chat, writes.UNFINISHED)
            assert await table() == [("opt_out", "pending")]
            assert (await rows("SELECT opted_out_at FROM conversations"))[0][0] is not None

    run(scenario())


def test_a_change_after_opt_out_is_refused_once_and_not_retried():
    fake = FakeTMS()
    fake.shipment["opted_out"] = True

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("prepaid", {}))
            assert await send_now(web, chat, ids) == ["rejected"]
        assert len(fake.posts()) == 1 and fake.bookings == []

    run(scenario())


def test_address_is_not_in_the_timeline_and_unknown_actions_are_refused():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS))
            await send_now(web, chat, ids)
            details = str([r["detail"] for r in await rows("SELECT detail FROM timeline_events")])
            assert not any(value in details for value in ADDRESS.values())
            with pytest.raises(KeyError):
                await decide(web, chat, ("discount", {}))
            with pytest.raises(asyncpg.CheckViolationError):
                await rows("UPDATE tms_writes SET action = 'discount'")

    run(scenario())


@pytest.mark.parametrize("new_address_too", [False, True])
def test_a_later_booking_does_not_overtake_an_unfinished_fix(new_address_too):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS), ("reattempt", VISIT))
            fake.post_faults = ["500"] * 500
            await send_now(web, chat, ids)
            later = await decide(web, chat, ("reattempt", {**VISIT, "date": "2026-12-25"}))
            if new_address_too:
                await decide(web, chat, ("address_update", {**ADDRESS, "line1": "14 Lane"}))
            assert await send_now(web, chat, later) == ["pending"]
            assert all(r[1].endswith("/address") for r in fake.posts())
            fake.post_faults = []
            await web.chats.finish_due_writes()
            await web.chats.finish_due_writes()
            assert await state() == "resolved"
        assert changed(fake) == ["address", "reattempt"]
        assert fake.shipment["next_attempt"]["date"] == "2026-12-25"

    run(scenario())


@pytest.mark.parametrize("talking", ["writing", "confirming"])
def test_a_refused_fix_drops_a_later_booking_and_goes_to_ops(talking):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, ("address_update", ADDRESS))
            fake.post_faults = ["500"] * 500
            await send_now(web, chat, ids)
            await decide(web, chat, ("reattempt", VISIT))
            await rows("UPDATE conversations SET state = $1", talking)
            fake.post_faults = ["422"]
            await web.chats.finish_due_writes()
            await web.chats.finish_due_writes()
            assert await table() == [("address_update", "rejected"), ("reattempt", "superseded")]
            assert await state() == "needs_ops"
        assert fake.bookings == []

    run(scenario())


@pytest.mark.parametrize("action", NEW)
def test_restart_in_the_middle_of_each_new_write(action):
    fake = FakeTMS()

    async def scenario():
        async with server(fake, total_timeout=30, attempt_timeout=30) as web:
            chat = await chat_id(web)
            ids = await decide(web, chat, (action, NEW[action]))
            fake.post_faults = ["saved-hang"]
            request = asyncio.create_task(send_now(web, chat, ids))
            while not fake.posts():
                await asyncio.sleep(0.01)
            request.cancel()                      # the server dies mid-call
            with contextlib.suppress(asyncio.CancelledError):
                await request
        assert await table() == [(action, "pending")]

        async with server(fake, worker_seconds=0.05):     # the real worker loop
            for _ in range(200):
                if await table() == [(action, "confirmed")]:
                    break
                await asyncio.sleep(0.02)
            assert await table() == [(action, "confirmed")]
            assert await state() == AFTER[action]
        assert len(fake.bookings) == 1 and len({r[2] for r in fake.posts()}) == 1

    run(scenario())


@pytest.mark.parametrize("action", ["address_update", "prepaid"])
@pytest.mark.parametrize("lost", [False, True])  # True: the state comes from a read instead
def test_a_fix_after_a_booking_stays_resolved(action, lost):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = await chat_id(web)
            await send_now(web, chat, await decide(web, chat, ("reattempt", VISIT)))
            assert await state() == "resolved"
            ids = await decide(web, chat, (action, NEW[action]))
            fake.post_faults = ["lost-saved"] if lost else []
            assert await send_now(web, chat, ids) == ["confirmed"]
            assert await state() == "resolved"

    run(scenario())
