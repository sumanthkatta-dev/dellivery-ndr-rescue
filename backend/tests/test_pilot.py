"""The pilot: first contact and the reminder, against the fake TMS."""

import asyncio
from datetime import datetime, timedelta

from app.agent import pilot as pilot_module
from app.agent.dates import IST
from app.agent.pilot import settings_from
from app.tms.limiter import RateLimiter
from test_eval_flow import (API_KEY, WEDNESDAY, empty_database, rows, run, say,  # noqa: F401
                            server, start)
from fake_tms import AWB, FakeTMS
from test_ops import PASSWORDS, log_in

MARKER = "Pilot Rescue"
NIGHT = datetime(2026, 12, 23, 23, 0, tzinfo=IST)
ENV = {"PILOT_MARKER": MARKER, "PILOT_SINCE": "2026-12-22T00:00:00+05:30", "PILOT_LIMIT": "10",
       "TMS_API_KEY": API_KEY}


def marked(*, minutes_ago=10, now=WEDNESDAY, name=MARKER) -> FakeTMS:
    fake = FakeTMS()
    fake.name = name
    fake.attempted_at = (now - timedelta(minutes=minutes_ago)).isoformat()
    return fake


def pilot(scenario, fake=None, *, now=WEDNESDAY, env=ENV):
    async def wrapped():
        tms = fake or marked(now=now)
        roomy = RateLimiter(background_limit=28)  # the cap has its own test
        async with server(tms, now=now, pilot_env=env, passwords=PASSWORDS,
                          demo_tms_key=API_KEY, limiter=roomy) as web:
            await scenario(web, web.pilot, tms)

    run(wrapped())


async def texts(sender="agent"):
    return [r["text"] for r in
            await rows("SELECT text FROM messages WHERE sender = $1 ORDER BY id", sender)]


async def chat():
    [row] = await rows("SELECT * FROM conversations")
    return row


async def age(minutes):
    """As if this much time had passed since everything so far."""
    for table, column in (("messages", "created_at"), ("conversations", "reminder_sent_at")):
        await rows(f"UPDATE {table} SET {column} = {column} - make_interval(mins => $1)", minutes)


def test_without_settings_nothing_happens():
    async def scenario(web, running, fake):
        assert running is None and fake.requests == []

    pilot(scenario, env={})


def test_a_missing_or_unreadable_setting_contacts_nobody():
    broken = [("PILOT_MARKER", ""), ("PILOT_SINCE", ""), ("PILOT_LIMIT", ""),
              ("TMS_API_KEY", ""), ("PILOT_SINCE", "yesterday"),
              ("PILOT_SINCE", "2026-12-22T00:00:00"), ("PILOT_LIMIT", "ten"),
              ("PILOT_LIMIT", "0"), ("REMINDER_AFTER_MINUTES", "soon"),
              ("QUIET_FROM_HOUR", "25")]
    for name, value in broken:
        assert settings_from({**ENV, name: value}) is None, (name, value)
    assert settings_from(ENV).limit == 10
    assert API_KEY not in repr(settings_from(ENV))


def test_a_marked_new_order_gets_one_first_message():
    async def scenario(web, running, fake):
        await running.round()
        await running.round()
        [opening] = await texts()
        assert AWB in opening
        row = await chat()
        assert (row["is_pilot"], row["is_eval"], row["state"]) == (True, False, "waiting_for_customer")
        listed = (await web.get("/api/ops/chats", headers=await log_in(web))).json()
        assert listed["chats"][0]["contacted_after"] is not None
        assert listed["contact"]["orders"] == 1 and listed["contact"]["held"] == 0
        assert fake.posts() == []

    pilot(scenario)


def test_orders_that_are_not_ours_or_too_old_or_too_new_are_left_alone():
    for fake in (marked(name="Test Customer"), marked(minutes_ago=5000), marked(minutes_ago=1)):
        async def scenario(web, running, tms):
            await running.round()
            assert await rows("SELECT 1 FROM conversations") == []

        pilot(scenario, fake)


def test_the_limit_is_counted_in_the_database():
    async def scenario(web, running, fake):
        await rows("INSERT INTO pilot_orders (tms_key_hash, awb, attempted_at) "
                   "VALUES ('other', 'OLD', now())")
        await running.round()
        assert await rows("SELECT 1 FROM conversations") == []

    pilot(scenario, env={**ENV, "PILOT_LIMIT": "1"})


def test_an_order_with_a_chat_is_never_reset():
    async def scenario(web, running, fake):
        opened = await start(web)
        await say(web, opened["conversation_id"], "tomorrow evening")
        await running.round()
        assert (await chat())["state"] == "confirming" and len(await texts()) == 2

    pilot(scenario)


def test_an_opted_out_order_or_phone_is_not_messaged():
    fake = marked()
    fake.shipment["opted_out"] = True

    async def by_shipment(web, running, tms):
        await running.round()
        assert await rows("SELECT 1 FROM messages") == []

    pilot(by_shipment, fake)

    async def by_phone(web, running, tms):
        await rows("INSERT INTO opt_outs (phone_hash) VALUES ($1)",
                   running.chats.keys.phone_hash(tms.phone))
        await running.round()
        assert await rows("SELECT 1 FROM messages") == []
        assert (await rows("SELECT skipped FROM pilot_orders"))[0]["skipped"]

    async def fresh():
        await rows("DELETE FROM pilot_orders")

    run(fresh())
    pilot(by_phone)


def test_a_failed_list_read_skips_the_round_and_the_next_one_works(monkeypatch):
    monkeypatch.setattr(pilot_module, "TIMEOUT", 0.5)
    fake = marked()
    fake.get_faults = ["500"] * 50

    async def scenario(web, running, tms):
        await running.round()
        assert await rows("SELECT 1 FROM conversations") == []
        tms.get_faults.clear()
        await running.round()
        assert len(await texts()) == 1

    pilot(scenario, fake)


def test_night_holds_the_message_until_morning_and_counts_it():
    fake = marked(now=NIGHT)

    async def at_night(web, running, tms):
        await running.round()
        assert await rows("SELECT 1 FROM conversations") == []
        contact = (await web.get("/api/ops/chats", headers=await log_in(web))).json()["contact"]
        assert contact["held"] == 1 and contact["held_waiting"] == 1

    pilot(at_night, fake, now=NIGHT)

    async def in_the_morning(web, running, tms):
        await running.round()
        assert len(await texts()) == 1
        [order] = await rows("SELECT held FROM pilot_orders")
        assert order["held"]

    pilot(in_the_morning, fake, now=NIGHT + timedelta(hours=10, minutes=1))


def test_one_reminder_then_our_team_and_a_restart_repeats_nothing():
    fake = marked()

    async def first(web, running, tms):
        await running.round()
        await age(59)
        await running.round()
        assert len(await texts()) == 1
        await age(2)
        await running.round()
        assert len(await texts()) == 2

    async def after_restart(web, running, tms):
        await running.round()
        assert len(await texts()) == 2 and (await chat())["state"] == "waiting_for_customer"
        await age(61)
        await running.round()
        row = await chat()
        assert (row["state"], row["ops_label"]) == ("needs_ops", "No reply")
        assert len(await texts()) == 2

    pilot(first, fake)
    pilot(after_restart, fake)


def test_a_reply_then_silence_gets_no_second_reminder():
    async def scenario(web, running, fake):
        await running.round()
        await age(61)
        await running.round()
        await running.chats.message((await chat())["id"], "tomorrow")
        said = len(await texts())
        await age(90)
        await running.round()
        assert len(await texts()) == said and (await chat())["state"] != "needs_ops"
        await age(31)
        await running.round()
        assert len(await texts()) == said and (await chat())["state"] == "needs_ops"

    pilot(scenario)


def test_no_reminder_at_night_or_after_takeover_or_on_eval_chats():
    fake = marked()

    async def send(web, running, tms):
        await running.round()
        await age(61)

    async def at_night(web, running, tms):
        await running.follow_up()
        assert len(await texts()) == 1

    async def taken_over(web, running, tms):
        await rows("UPDATE conversations SET owner = 'human'")
        await running.follow_up()
        assert len(await texts()) == 1

    async def made_eval(web, running, tms):
        await rows("UPDATE conversations SET owner = 'agent'")
        opened = await start(web)  # an eval call on the same order: normal opening
        assert len(opened["messages"]) == 1 and (await chat())["is_eval"]
        await age(61)
        await running.follow_up()
        assert len(await texts()) == 2

    pilot(send, fake)
    pilot(at_night, fake, now=NIGHT)
    pilot(taken_over, fake)
    pilot(made_eval, fake)


def test_an_opt_out_in_the_tms_stops_the_reminder():
    async def scenario(web, running, fake):
        await running.round()
        await age(61)
        fake.shipment["opted_out"] = True
        await running.follow_up()
        assert len(await texts()) == 1 and (await chat())["state"] == "opted_out"

    pilot(scenario)


def test_a_saved_fix_with_no_slot_ends_as_fixed_needs_a_slot():
    fake = marked()
    fake.reason = "ADDRESS_ISSUE"

    async def scenario(web, running, tms):
        await running.round()
        chat_id = (await chat())["id"]
        await running.chats.message(chat_id, "Flat 12, near City Mall, 400050")
        await running.chats.message(chat_id, "yes")
        assert [action for action, _ in tms.bookings] == ["address"]
        await age(61)
        await running.round()
        await age(61)
        await running.round()
        row = await chat()
        assert (row["state"], row["ops_label"]) == ("needs_ops", "Fixed, needs a slot")

    pilot(scenario, fake)


def test_a_late_reply_and_booking_clears_no_reply():
    async def scenario(web, running, fake):
        await running.round()
        await age(61)
        await running.round()
        await age(61)
        await running.round()
        chat_id = (await chat())["id"]
        await running.chats.message(chat_id, "tomorrow evening")
        await running.chats.message(chat_id, "yes")
        row = await chat()
        assert (row["state"], row["ops_label"]) == ("resolved", None)
        listed = (await web.get("/api/ops/chats", headers=await log_in(web))).json()
        assert not listed["chats"][0]["attention"]

    pilot(scenario)


def test_an_order_already_late_at_nightfall_is_not_counted_as_held():
    async def scenario(web, running, fake):
        await rows("INSERT INTO pilot_orders (tms_key_hash, awb, attempted_at) VALUES "
                   "($1, 'LATE', $2), ($1, 'NEAR', $3)", running.key_hash,
                   NIGHT.replace(hour=19, minute=0), NIGHT.replace(hour=20, minute=50))
        await running.contact()
        held = {r["awb"]: r["held"] for r in await rows("SELECT awb, held FROM pilot_orders")}
        assert held == {"LATE": False, "NEAR": True}

    pilot(scenario, marked(now=NIGHT), now=NIGHT)


def test_only_the_private_login_can_answer_a_pilot_chat():
    async def scenario(web, running, fake):
        await running.round()
        path = f"/api/ops/chats/{(await chat())['id']}/customer"
        demo = await log_in(web, PASSWORDS["demo"])
        assert (await web.post(path, headers=demo, json={"text": "kal"})).status_code == 403
        ops = await log_in(web)
        assert (await web.post(path, headers=ops, json={"text": "kal shaam"})).status_code == 200
        assert await texts("customer") == ["kal shaam"]

    pilot(scenario)


def test_stop_in_a_pilot_chat_reaches_real_orders_and_never_test_or_eval_ones():
    """Sandbox orders share one phone number, so this is what a STOP really does there."""
    fake = marked()
    shared = fake.phone
    # P2: a second pilot order. REAL: an open order with no chat yet. EVAL and TEST: chats.
    # NEWTEST: a console test order whose chat is not there yet.
    fake.other_orders = [(awb, shared) for awb in ("EVAL", "NEWTEST", "REAL", "P2", "TEST")]
    fake.names = {"NEWTEST": "Test Customer", "REAL": "A Buyer"}

    async def scenario(web, running, tms):
        chats = running.chats
        eval_chat, _ = await chats.start("EVAL", API_KEY)
        test_chat, _ = await chats.start("TEST", API_KEY)
        await rows("UPDATE conversations SET is_test = true WHERE id = $1", test_chat)
        await running.round()
        pilots = {r["awb"]: r["id"] for r in
                  await rows("SELECT awb, id FROM conversations WHERE is_pilot")}
        assert set(pilots) == {AWB, "P2"}

        await chats.message(pilots[AWB], "STOP")
        await chats.opt_out_other_orders()
        await chats.finish_due_writes()

        told = {r[1].split("/")[-2] for r in tms.posts() if r[1].endswith("/opt-out")}
        assert told == {AWB, "P2", "REAL"}  # every real order of this phone, nothing else
        stopped = {r["awb"]: r["opted_out_at"] is not None for r in
                   await rows("SELECT awb, opted_out_at FROM conversations")}
        assert stopped == {AWB: True, "P2": True, "REAL": True, "EVAL": False, "TEST": False}
        assert await rows("SELECT 1 FROM tms_writes WHERE conversation_id = ANY($1::uuid[])",
                          [eval_chat, test_chat]) == []
        tms.shipment["opted_out"] = False  # the fake holds one shipment for all orders
        for untouched in (eval_chat, test_chat):
            assert await chats.message(untouched, "tomorrow evening")

    pilot(scenario, fake, env={**ENV, "PILOT_LIMIT": "2"})


def test_background_work_gets_only_five_calls_a_window():
    limiter = RateLimiter(limit=28, window=0.3)

    async def scenario():
        loop = asyncio.get_running_loop()
        began = loop.time()
        for _ in range(5):
            await limiter.acquire("k", background=True)
        waiting = asyncio.create_task(limiter.acquire("k", background=True))
        for _ in range(20):  # customers are not held up by the waiting background call
            await limiter.acquire("k")
        assert loop.time() - began < 0.2 and not waiting.done()
        await waiting
        assert loop.time() - began >= 0.3

    run(scenario())
