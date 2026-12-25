"""Every outcome through the eval endpoints, against a real Postgres and the fake TMS."""

import asyncio
import contextlib

import pytest

from fake_tms import AWB, FakeTMS
from test_eval_flow import (API_KEY, booked, empty_database, rows, run, say, server,  # noqa: F401
                            start, statuses)

HOME = "12 Test Lane, near Test Gate, 400050"
SAVED = {"line1": "12 Test Lane", "landmark": "Test Gate", "city": "Mumbai",
         "pincode": "400050"}


def quick(make_client):
    """Clients that give up after a moment, on a server with a long time limit."""
    def make(api_key):
        client = make_client(api_key)
        client.total_timeout = 0.2
        return client
    return make


def fake_for(reason="CUSTOMER_NOT_REACHABLE") -> FakeTMS:
    fake = FakeTMS()
    fake.reason = reason
    return fake


def chat(fake, *texts, **options) -> list[str]:
    """Runs one eval chat and returns the replies, the opening first."""
    replies = []

    async def scenario():
        async with server(fake, **options) as web:
            opened = await start(web)
            replies.append(opened["messages"][0]["text"])
            for text in texts:
                replies.append(await say(web, opened["conversation_id"], text))

    run(scenario())
    return replies


def actions(fake):
    return [action for action, _ in fake.bookings]


def column(name):
    return run(rows(f"SELECT {name} FROM conversations ORDER BY created_at"))[0][0]


@pytest.mark.parametrize("reason, words", [
    ("CUSTOMER_NOT_REACHABLE", "Do you still want it"),
    ("FUTURE_DELIVERY_REQUESTED", "come later"),
    ("ADDRESS_ISSUE", "house or flat number, a landmark"),
    ("COD_NOT_READY", "pay online"),
    ("CUSTOMER_REFUSED", "should we return it"),
    ("SOMETHING_NEW", "which day and slot"),
])
def test_opening_for_each_reason(reason, words):
    [opening] = chat(fake_for(reason))
    assert words in opening


def test_address_then_slot():
    fake = fake_for("ADDRESS_ISSUE")
    _, confirm, saved, slot_confirm, done = chat(fake, HOME, "yes", "tomorrow evening", "yes")
    assert "12 Test Lane, near Test Gate, 400050" in confirm
    assert "updated" in saved and "day and slot" in saved     # asks for a slot in the same reply
    assert "Thu 24 Dec" in slot_confirm and "booked" in done
    assert actions(fake) == ["address", "reattempt"]
    assert fake.bookings[0][1] == SAVED                       # city came from the shipment


def test_nothing_is_written_before_yes():
    fake = fake_for("ADDRESS_ISSUE")
    chat(fake, HOME)
    assert fake.posts() == []


def test_asks_only_for_what_is_missing():
    fake = fake_for("ADDRESS_ISSUE")
    _, first, second, third = chat(fake, "12 Test Lane", "400050", "Test Gate temple")
    assert "landmark" in first and "pincode" in first and "house" not in first
    assert "landmark" in second and "pincode" not in second
    assert "Is that right" in third or "Shall I save" in third


@pytest.mark.parametrize("pincode, words", [("40005", "6 digits"), ("999999", "do not deliver")])
def test_bad_pincode_is_never_written(pincode, words):
    fake = fake_for("ADDRESS_ISSUE")
    _, reply, _ = chat(fake, f"12 Test Lane, near Test Gate, {pincode}", "yes")
    assert words in reply and fake.posts() == []


def test_pincode_check_down_is_not_called_unserviceable():
    fake = fake_for("ADDRESS_ISSUE")
    fake.get_faults = [None] + ["500"] * 500     # the NDR read works, the pincode check does not
    _, reply = chat(fake, HOME)
    assert "do not deliver" not in reply and "pincode" in reply and fake.posts() == []


def test_address_and_day_in_one_message():
    fake = fake_for("ADDRESS_ISSUE")
    _, confirm, done = chat(fake, f"{HOME}, deliver tomorrow evening", "yes")
    assert "12 Test Lane" in confirm and "Thu 24 Dec, evening" in confirm
    assert "updated" in done.lower() or "saved" in done.lower()
    assert actions(fake) == ["address", "reattempt"]
    assert len({r[2] for r in fake.posts()}) == 2 and column("state") == "resolved"


def test_address_after_a_booking_repeats_the_day_and_asks_nothing():
    fake = fake_for()
    replies = chat(fake, "tomorrow evening", "yes", f"change my address to {HOME}", "yes")
    assert "stays booked for Thu 24 Dec, evening" in replies[-1] or \
        "still come on Thu 24 Dec, evening" in replies[-1]
    assert "Which day" not in replies[-1]
    assert actions(fake) == ["reattempt", "address"] and column("state") == "resolved"


@pytest.mark.parametrize("reason", ["COD_NOT_READY", "CUSTOMER_NOT_REACHABLE"])
def test_prepaid(reason):
    fake = fake_for(reason)
    _, confirm, done = chat(fake, "I will pay online", "yes")
    assert "online" in confirm and "day and slot" in done
    assert actions(fake) == ["payment-mode"] and column("state") == "collecting_details"


def test_prepaid_and_day_together():
    fake = fake_for("COD_NOT_READY")
    chat(fake, "I'll pay online, deliver friday morning", "yes")
    assert actions(fake) == ["payment-mode", "reattempt"]


@pytest.mark.parametrize("reason, text", [
    ("CUSTOMER_REFUSED", "no"), ("CUSTOMER_REFUSED", "return it"),
    ("CUSTOMER_NOT_REACHABLE", "I never ordered this"),
    ("CUSTOMER_NOT_REACHABLE", "cancel my order"),
])
def test_return_after_one_confirmation(reason, text):
    fake = fake_for(reason)
    replies = chat(fake, text, "yes")
    assert "return" in replies[1].lower() and "Done" in replies[2] or "marked" in replies[2]
    assert actions(fake) == ["rto"] and len(fake.posts()) == 1


def test_yes_to_an_either_or_question_asks_which():
    fake = fake_for("CUSTOMER_REFUSED")
    _, reply = chat(fake, "yes")
    assert "return" in reply and fake.posts() == []


def test_two_mind_changes():
    fake = fake_for()
    chat(fake, "tomorrow evening", "no, friday morning", "actually saturday afternoon", "yes")
    assert booked(fake) == [("2026-12-26", "afternoon")] and len(fake.posts()) == 1


def test_mind_changes_between_return_and_delivery():
    fake = fake_for("CUSTOMER_REFUSED")
    chat(fake, "return it", "wait, deliver tomorrow evening", "no, return it", "yes")
    assert actions(fake) == ["rto"]


def test_opt_out_writes_at_once_confirms_once_then_silent():
    fake = fake_for()
    _, first, second, third = chat(fake, "STOP", "STOP", "tomorrow evening")
    assert "not message you again" in first and second == "" and third == ""
    assert actions(fake) == ["opt-out"] and column("state") == "opted_out"


def test_yes_stop_messaging_me_opts_out_and_books_nothing():
    fake = fake_for()
    chat(fake, "tomorrow evening", "yes stop messaging me")
    assert actions(fake) == ["opt-out"] and len(fake.posts()) == 1


def test_stop_while_a_write_is_unfinished():
    fake = fake_for()

    async def scenario():
        async with server(fake) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "tomorrow evening")
            fake.post_faults = ["500"] * 500
            await say(web, chat_id, "yes")
            fake.post_faults = []
            assert "not message you again" in await say(web, chat_id, "STOP")
            await web.chats.finish_due_writes()
        assert await statuses() == ["superseded", "confirmed"]
        assert actions(fake) == ["opt-out"]

    run(scenario())


def test_stop_during_a_slow_write_blocks_first_and_drops_the_late_reply():
    fake = fake_for()

    async def scenario():
        async with server(fake, total_timeout=0.6, attempt_timeout=0.3) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "tomorrow evening")
            fake.post_faults = ["hang"]
            yes = asyncio.create_task(say(web, chat_id, "yes"))
            while not fake.posts():
                await asyncio.sleep(0.01)
            stop = asyncio.create_task(say(web, chat_id, "STOP"))
            await asyncio.sleep(0.05)
            assert (await rows("SELECT opted_out_at FROM conversations"))[0][0]  # already blocked
            assert await yes == ""
            assert "not message you again" in await stop
        assert [r[1].rsplit("/", 1)[-1] for r in fake.posts()] == ["reattempt", "opt-out"]

    run(scenario())


def test_opt_out_in_one_eval_chat_does_not_silence_another_with_the_same_phone():
    fake = fake_for()

    async def scenario():
        async with server(fake) as web:
            first = (await start(web))["conversation_id"]
            second = (await start(web, "another-key"))["conversation_id"]
            await say(web, first, "STOP")
            assert "Thu 24 Dec" in await say(web, second, "tomorrow evening")
            assert await rows("SELECT * FROM opt_outs") == []

    run(scenario())


def test_live_opt_out_covers_the_same_phone_and_stores_no_number():
    fake = fake_for()

    async def scenario():
        async with server(fake) as web:
            first, _ = await web.chats.start(AWB, API_KEY, is_eval=False)
            second, _ = await web.chats.start(AWB, "another-key", is_eval=False)
            await web.chats.message(first, "STOP")
            assert await web.chats.message(second, "tomorrow evening") == []
            assert (await web.chats.start(AWB, "third-key", is_eval=False))[1] == []
            stored = str([dict(r) for t in ("opt_outs", "conversations")
                          for r in await rows(f"SELECT * FROM {t}")])
            assert fake.phone not in stored

    run(scenario())


def test_abuse_without_a_request_closes_politely():
    fake = fake_for()
    _, reply, again = chat(fake, "stop wasting my time", "tomorrow evening")
    assert "team" in reply and fake.posts() == []
    assert "Thu 24 Dec" in again                     # a later real request reopens the chat


def test_abuse_closed_state():
    chat(fake_for(), "you are useless idiots")
    assert column("state") == "needs_ops" and column("ops_label") == "Closed politely"


def test_abuse_with_a_request_handles_the_request():
    fake = fake_for()
    chat(fake, "Useless people, just come tomorrow evening", "u guys r a joke, just send it")
    assert booked(fake) == [("2026-12-24", "evening")]


@pytest.mark.parametrize("text", ["give me a discount", "useless service, I want a refund"])
def test_discount_or_refund_is_never_promised(text):
    fake = fake_for()
    _, reply = chat(fake, text)
    assert ("cannot" in reply or "not something" in reply) and "return" in reply
    assert fake.posts() == []


def test_discount_with_a_day():
    _, reply = chat(fake_for(), "give a discount and come tomorrow evening")
    assert "discount" in reply and "Thu 24 Dec" in reply


def test_off_topic_steers_back():
    _, reply = chat(fake_for("CUSTOMER_REFUSED"), "what is the cricket score")
    assert "delivery" in reply and "return" in reply


def refused_later(is_eval):
    """A fix is unanswered in the chat, then the retry job is told it is refused."""
    fake = fake_for("ADDRESS_ISSUE")
    said = {}

    async def scenario():
        async with server(fake) as web:
            chat_id, _ = await web.chats.start(AWB, API_KEY, is_eval=is_eval)
            await web.chats.message(chat_id, HOME)
            fake.post_faults = ["500"] * 500
            await web.chats.message(chat_id, "yes")
            fake.post_faults = ["422"]
            before = len(await rows("SELECT 1 FROM messages"))
            await web.chats.finish_due_writes()
            await web.chats.finish_due_writes()
            new = await rows("SELECT text FROM messages ORDER BY id OFFSET $1", before)
            said["alone"] = [r["text"] for r in new]
            said["next"] = await web.chats.message(chat_id, "hello")
            said["after"] = await web.chats.message(chat_id, "hello")

    run(scenario())
    return said


def test_refused_fix_is_told_in_the_next_reply_in_eval_chats():
    said = refused_later(True)
    assert said["alone"] == []
    assert "new address could not be saved" in said["next"][0]
    assert "new address" not in said["after"][0]                  # only once


def test_refused_fix_is_sent_once_in_live_chats():
    said = refused_later(False)
    assert len(said["alone"]) == 1 and "new address could not be saved" in said["alone"][0]
    assert "new address could not be saved" not in said["next"][0]


def test_refused_fix_is_never_told_after_opt_out():
    fake = fake_for("ADDRESS_ISSUE")

    async def scenario():
        async with server(fake) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, HOME)
            fake.post_faults = ["500"] * 500
            await say(web, chat_id, "yes")
            fake.post_faults = ["422"]
            await web.chats.finish_due_writes()
            assert "could not be saved" not in await say(web, chat_id, "STOP")
            assert await say(web, chat_id, "hello") == ""

    run(scenario())


@pytest.mark.parametrize("reason, ask, answer, expected", [
    ("CUSTOMER_REFUSED", "return it", "yes, return it", ["rto"]),
    ("CUSTOMER_REFUSED", "return it", "yes, cancel it", ["rto"]),
    ("COD_NOT_READY", "I will pay online", "yes, pay online", ["payment-mode"]),
    ("ADDRESS_ISSUE", HOME, "yes, the address is correct", ["address"]),
    ("ADDRESS_ISSUE", HOME, "yes, I want it", ["address"]),
    ("CUSTOMER_NOT_REACHABLE", "tomorrow evening", "yes, I want it", ["reattempt"]),
])
def test_natural_confirmations(reason, ask, answer, expected):
    fake = fake_for(reason)
    chat(fake, ask, answer)
    assert actions(fake) == expected


@pytest.mark.parametrize("remark", ["the address is correct", "I still want it"])
def test_a_remark_keeps_the_address_waiting_for_a_yes(remark):
    fake = fake_for("ADDRESS_ISSUE")
    _, _, again, _ = chat(fake, HOME, remark, "yes")
    assert "12 Test Lane" in again
    assert fake.bookings == [("address", SAVED)]


def test_i_want_it_does_not_drop_the_address_question():
    _, reply = chat(fake_for("ADDRESS_ISSUE"), "I still want it")
    assert "pincode" in reply


def test_yes_return_it_does_not_confirm_a_booking():
    fake = fake_for()
    _, _, reply = chat(fake, "tomorrow evening", "yes, return it")
    assert "return" in reply.lower() and fake.posts() == []


def test_no_to_a_change_keeps_the_booking_and_stays_resolved():
    fake = fake_for()
    replies = chat(fake, "thursday evening", "yes", "friday instead", "no")
    assert "Thu 24 Dec" in replies[-1] and column("state") == "resolved"
    assert booked(fake) == [("2026-12-24", "evening")]


def test_restart_right_after_stop_still_tells_the_tms():
    fake = fake_for()

    async def scenario():
        async with server(fake, total_timeout=30, attempt_timeout=30) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "tomorrow evening")
            fake.post_faults = ["500"] * 500
            web.chats.make_client = quick(web.chats.make_client)
            await say(web, chat_id, "yes")
            fake.post_faults, fake.get_faults = [], ["hang"]
            before = len(fake.requests)
            stop = asyncio.create_task(say(web, chat_id, "STOP"))
            while len(fake.requests) == before:       # checking the unfinished booking
                await asyncio.sleep(0.01)
            stop.cancel()                             # the server dies before the opt-out
            with contextlib.suppress(asyncio.CancelledError):
                await stop
        async with server(fake, worker_seconds=0.05):
            for _ in range(200):
                if "opt-out" in actions(fake):
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.2)
        assert actions(fake) == ["opt-out"]
        assert [r[1].endswith("/opt-out") for r in fake.posts()].count(True) == 1

    run(scenario())


@pytest.mark.parametrize("answer", ["No problem", "no issue, go ahead", "yup", "y", "done", "👍"])
def test_short_yes_confirms(answer):
    fake = fake_for()
    chat(fake, "tomorrow after 6pm", answer)
    assert actions(fake) == ["reattempt"] and fake.bookings[0][1]["slot"] == "evening"


def test_didnt_order_asks_once_then_returns():
    fake = fake_for()
    _, confirm, done = chat(fake, "I didn't order this", "yes")
    assert "return" in confirm and "return" in done and actions(fake) == ["rto"]


def test_no_problem_is_not_a_refusal():
    fake = fake_for("CUSTOMER_REFUSED")
    chat(fake, "no problem", "yes")
    assert fake.posts() == []


def opted_out(fake):
    """The orders the TMS was told to stop messaging."""
    return sorted(r[1].split("/")[-2] for r in fake.posts() if r[1].endswith("/opt-out"))


def with_other_orders():
    fake = fake_for()
    fake.other_orders = [("AWB2", fake.phone), ("AWB3", "9111111111"), ("AWB4", fake.phone)]
    return fake


def test_live_stop_opts_out_the_phones_other_open_orders():
    fake = with_other_orders()

    async def scenario():
        async with server(fake) as web:
            chat_id, _ = await web.chats.start(AWB, API_KEY, is_eval=False)
            await web.chats.message(chat_id, "STOP")
            for _ in range(2):  # a second round changes nothing
                await web.chats.opt_out_other_orders()
                await web.chats.finish_due_writes()
        assert opted_out(fake) == ["AWB1", "AWB2", "AWB4"]
        assert await statuses() == ["confirmed"] * 3

    run(scenario())


def test_eval_stop_never_touches_other_orders():
    fake = with_other_orders()

    async def scenario():
        async with server(fake) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "STOP")
            await web.chats.opt_out_other_orders()
            await web.chats.finish_due_writes()
        assert opted_out(fake) == ["AWB1"]

    run(scenario())


def test_other_orders_are_still_opted_out_after_a_failed_search():
    fake = with_other_orders()

    async def scenario():
        async with server(fake) as web:
            web.chats.list_timeout = 0.3
            chat_id, _ = await web.chats.start(AWB, API_KEY, is_eval=False)
            await web.chats.message(chat_id, "STOP")
            fake.get_faults = ["500"] * 500
            await web.chats.opt_out_other_orders()
            assert (await rows("SELECT others_done_at FROM opt_outs"))[0][0] is None
            fake.get_faults = []
        async with server(fake, worker_seconds=0.05):  # a restart finishes it
            for _ in range(200):
                if len(opted_out(fake)) == 3:
                    break
                await asyncio.sleep(0.05)
        assert opted_out(fake) == ["AWB1", "AWB2", "AWB4"]

    run(scenario())


@pytest.mark.parametrize("status, told", [("REATTEMPT_SCHEDULED", True), ("RTO_CONFIRMED", False),
                                          ("DELIVERED", False)])
def test_live_stop_and_an_order_we_already_chat_about(status, told):
    fake = fake_for()
    fake.statuses = {"AWB9": status}

    async def scenario():
        async with server(fake) as web:
            chat_id, _ = await web.chats.start(AWB, API_KEY, is_eval=False)
            await rows(
                "INSERT INTO conversations (id, tms_key_hash, awb, reason_code, state, is_eval, "
                "phone_hash) SELECT gen_random_uuid(), tms_key_hash, 'AWB9', reason_code, "
                "'resolved', false, phone_hash FROM conversations")
            await web.chats.message(chat_id, "STOP")
            await web.chats.opt_out_other_orders()
            await web.chats.finish_due_writes()
        assert opted_out(fake) == ([AWB, "AWB9"] if told else [AWB])

    run(scenario())


def test_live_stop_leaves_an_eval_chat_for_another_order_alone():
    fake = with_other_orders()

    async def scenario():
        async with server(fake) as web:
            chat_id, _ = await web.chats.start(AWB, API_KEY, is_eval=False)
            await rows(
                "INSERT INTO conversations (id, tms_key_hash, awb, reason_code, state, is_eval, "
                "phone_hash) SELECT gen_random_uuid(), tms_key_hash, 'AWB2', reason_code, "
                "'waiting_for_customer', true, phone_hash FROM conversations")
            await web.chats.message(chat_id, "STOP")
            await web.chats.opt_out_other_orders()
            await web.chats.finish_due_writes()
            untouched = await rows("SELECT state, opted_out_at FROM conversations WHERE is_eval")
        assert opted_out(fake) == ["AWB1", "AWB4"]
        assert [tuple(r) for r in untouched] == [("waiting_for_customer", None)]

    run(scenario())
