"""The customer's own questions, and the fixes from the live test on 25 Dec."""

import time
from datetime import datetime

import pytest

from app.agent import questions
from app.agent.dates import IST
from test_chat_flow import HOME, SAVED, chat, column, fake_for
from test_eval_flow import (THURSDAY, booked, empty_database, rows, run, say,  # noqa: F401
                            server, start, statuses)

FRIDAY = datetime(2026, 12, 25, 10, 0, tzinfo=IST)  # Sunday is in 2 days, Monday in 3
REASONS = ["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE",
           "COD_NOT_READY", "CUSTOMER_REFUSED"]
ASKED = [  # (what they type, its topic, words the answer must hold)
    ("why did it fail?", "why_failed", None),
    ("why?", "why_failed", None),
    ("who are you?", "who", "Dellivery's automated assistant"),
    ("are you a real person?", "bot", "automated assistant"),
    ("is this a scam?", "scam", "Dellivery's automated assistant"),
    ("where is my parcel?", "where", "parcel"),
    ("when will it come?", "when", "No new delivery is booked"),
    ("how much do I pay?", "amount", "₹399"),
    ("why do you need my address?", "why_address", "right place"),
    ("can I talk to a person?", "person", "flagged this chat for our team"),
]
WHY = {"CUSTOMER_NOT_REACHABLE": "could not reach you",
       "FUTURE_DELIVERY_REQUESTED": "delivered later", "ADDRESS_ISSUE": "delivery address",
       "COD_NOT_READY": "cash was not ready", "CUSTOMER_REFUSED": "not accepted"}
NEEDED = {"CUSTOMER_NOT_REACHABLE": "slot", "FUTURE_DELIVERY_REQUESTED": "slot",
          "ADDRESS_ISSUE": "pincode", "COD_NOT_READY": "online",
          "CUSTOMER_REFUSED": "return"}


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("text, topic, words", ASKED, ids=[a[0] for a in ASKED])
def test_answers_first_then_asks_for_what_is_needed(reason, text, topic, words):
    fake = fake_for(reason)
    opening, reply = chat(fake, text)
    words = words or WHY[reason]
    assert words in reply
    after = reply[reply.index(words) + len(words):].lower()
    if topic == "person":  # they asked for a person: we do not go on asking
        assert NEEDED[reason] not in after and "?" not in reply
    else:
        assert NEEDED[reason] in after
    assert reply not in opening and fake.posts() == []
    assert column("unclear_count") == 0


@pytest.mark.parametrize("reason", REASONS)
def test_opening_says_it_is_from_dellivery(reason):
    [opening] = chat(fake_for(reason))
    assert opening.startswith("Hi, this is Dellivery's automated assistant.")


@pytest.mark.parametrize("text", [
    "can you come today?", "will you come tomorrow?", "can I pay online?", "what about friday?",
    "stop wasting my time", "you are scammers", "12 Test Lane, near Who Hospital",
    "how much time will it take", "I need someone else to collect it"])
def test_not_one_of_these_questions(text):
    assert questions.find(text)[0] == []


def test_question_and_answer_in_one_message():
    fake = fake_for()
    _, reply, done = chat(fake, "Why did it fail? Anyway, come tomorrow evening", "yes")
    assert reply.index("could not reach you") < reply.index("Thu 24 Dec, evening")
    assert "booked" in done and booked(fake) == [("2026-12-24", "evening")]


def test_question_while_collecting_an_address_keeps_the_address():
    fake = fake_for("ADDRESS_ISSUE")
    _, first, second, _ = chat(fake, "12 Test Lane", "why do you need my address?",
                               "near Test Gate, 400050")
    assert "right place" in second and "landmark" in second and "house" not in second


def test_a_yes_with_a_question_never_writes():
    fake = fake_for()
    _, _, reply = chat(fake, "tomorrow evening", "yes, but who are you?")
    assert "automated assistant" in reply and "Thu 24 Dec" in reply and fake.posts() == []


def test_when_and_how_much_after_booking():
    _, _, _, when, amount = chat(fake_for(), "tomorrow evening", "yes", "when will it come?",
                                 "how much do I pay?")
    assert when == "Your delivery is booked for Thu 24 Dec, evening."
    assert amount == "The amount to pay on delivery is ₹399."


@pytest.mark.parametrize("fault", ["hang", "500"])
def test_a_slow_or_failing_read_still_gets_a_reply_on_time(fault):
    fake = fake_for()

    async def scenario():
        async with server(fake) as web:
            web.chats.lookup_timeout = 0.2
            chat_id = (await start(web))["conversation_id"]
            fake.get_faults = [fault] * 500
            began = time.perf_counter()
            reply = await say(web, chat_id, "how much do I pay?")
            assert time.perf_counter() - began < 1.5
            assert "can't check that right now" in reply and "slot" in reply

    run(scenario())


def test_asking_for_a_person_twice_stops_the_questions():
    _, first, second = chat(fake_for(), "can I talk to a person?", "I want to talk to a human")
    assert "flagged" in first and "slot" not in first
    assert "?" not in second and "team" in second
    assert column("state") == "needs_ops" and column("ops_label") == "Asked for a person"


def test_sunday_says_why_keeps_the_slot_and_monday_confirms():
    fake = fake_for()
    _, sunday, monday, _ = chat(fake, "Sunday morning", "Monday", "yes", now=FRIDAY)
    assert "don't deliver on Sundays" in sunday and "Mon 28 Dec" in sunday
    assert "Mon 28 Dec" in monday and "morning" in monday and "Which slot" not in monday
    assert booked(fake) == [("2026-12-28", "morning")]


def test_sunday_without_a_slot():
    _, reply = chat(fake_for(), "sunday", now=THURSDAY)
    assert "don't deliver on Sundays" in reply and "Thu 24 Dec" in reply


@pytest.mark.parametrize("typed, shown, saved", [
    ("near City Mall", "near City Mall", "City Mall"),
    ("opposite City Mall", "opposite City Mall", "opposite City Mall")])
def test_landmark_is_shown_as_typed_and_saved_without_near(typed, shown, saved):
    fake = fake_for("ADDRESS_ISSUE")
    _, confirm, _ = chat(fake, f"Flat 12, {typed}, 400050", "yes")
    assert f"Flat 12, {shown}, 400050" in confirm
    assert fake.bookings[0][1]["landmark"] == saved


def test_the_same_question_is_never_sent_twice_and_hands_over_after_three():
    fake = fake_for("ADDRESS_ISSUE")
    replies = chat(fake, *["12 Test Lane"] * 4)[1:]
    assert len(set(replies)) == 4
    assert all("landmark and 6-digit pincode" in reply for reply in replies[:3])
    assert "team" in replies[3] and column("state") == "needs_ops"


def test_many_questions_never_hand_over_and_never_repeat_a_question():
    fake = fake_for("ADDRESS_ISSUE")
    replies = chat(fake, *["why?"] * 6, HOME, "yes")
    asked = [reply.split("delivery address. ", 1)[1] for reply in replies[1:7]
             if not reply.endswith("delivery address.")]
    assert len(asked) == len(set(asked)) >= 2
    assert fake.bookings == [("address", SAVED)]


def test_asking_for_a_person_keeps_a_confirmed_booking_that_has_not_left():
    fake = fake_for()

    async def scenario():
        async with server(fake, total_timeout=0.3) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "tomorrow evening")
            fake.post_faults = ["no-connect"] * 500
            await say(web, chat_id, "yes")
            await say(web, chat_id, "can I talk to a person?")
            await say(web, chat_id, "I want to talk to a human")
            fake.post_faults = []
            await web.chats.finish_due_writes()
        assert await statuses() == ["confirmed"]
        assert booked(fake) == [("2026-12-24", "evening")]
        assert (await rows("SELECT state FROM conversations"))[0][0] == "needs_ops"

    run(scenario())


def test_the_answer_survives_a_handover():
    fake = fake_for("ADDRESS_ISSUE")
    replies = chat(fake, *["12 Test Lane"] * 3, "who are you? 12 Test Lane")
    assert "automated assistant" in replies[-1] and "team" in replies[-1]
    assert column("state") == "needs_ops"


def test_a_three_line_address_is_still_read():
    fake = fake_for("ADDRESS_ISSUE")
    chat(fake, "Flat 12\nnear City Mall\n400050", "yes")
    assert fake.bookings[0][1] == {"line1": "Flat 12", "landmark": "City Mall",
                                   "city": "Mumbai", "pincode": "400050"}


@pytest.mark.parametrize("text", ["are you a bot?", "are you a real person?"])
def test_bot_answer_is_honest_either_way(text):
    _, reply = chat(fake_for(), text)
    assert "automated assistant, not a person" in reply and not reply.startswith("No")


@pytest.mark.parametrize("reason", REASONS)
def test_questions_do_not_use_up_the_tries(reason):
    replies = chat(fake_for(reason), "why?", "who are you?", "where is my parcel?", "yes")
    assert column("state") != "needs_ops" and "team will" not in replies[-1]
    assert len(set(replies)) == len(replies)


def test_opening_question_is_not_repeated_in_other_capitals():
    opening, reply = chat(fake_for(), "hmm")
    assert "which day and slot (morning, afternoon or evening) suits you?" in opening.lower()
    assert "which day and slot (morning, afternoon or evening) suits you?" not in reply.lower()


@pytest.mark.parametrize("text", ["will the box be damaged?", "what colour is it"])
def test_a_question_we_cannot_answer_is_admitted(text):
    _, reply = chat(fake_for(), text)
    assert "don't know" in reply and "slot" in reply and column("unclear_count") == 0


def test_a_restarted_chat_starts_counting_again():
    fake = fake_for()

    async def scenario():
        async with server(fake) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "can I talk to a person?")
            await start(web)
            assert "flagged" in await say(web, chat_id, "can I talk to a person?")

    run(scenario())


@pytest.mark.parametrize("mode, words", [
    ("COD", "nothing was collected for this delivery"),
    ("PREPAID", "handled by the seller, and I can't confirm one here"),
    ("PREPAID_PENDING", "set to online payment, and we have no payment recorded yet"),
    (None, "I don't know how this order was paid")])
def test_money_back_is_a_question_and_the_return_carries_on(mode, words):
    fake = fake_for("CUSTOMER_REFUSED")
    fake.shipment["payment_mode"] = mode
    _, _, reply, done = chat(fake, "return it", "will I get my money back?", "yes")
    assert words in reply and "returning the order" in reply
    assert "cannot offer" not in reply and "will get" not in reply and "lost" not in reply
    assert "return" in done and [action for action, _ in fake.bookings] == ["rto"]


@pytest.mark.parametrize("text", ["will I get my money back if I return it?", "where is my refund?",
                                  "can I get a refund?"])
def test_other_ways_of_asking_about_money(text):
    fake = fake_for("CUSTOMER_REFUSED")
    _, reply = chat(fake, text)
    assert "nothing was collected" in reply and fake.posts() == []


@pytest.mark.parametrize("text", ["give me a discount", "can I get a discount?", "I want a refund"])
def test_a_demand_is_still_refused(text):
    _, reply = chat(fake_for(), text)
    assert "cannot offer" in reply or "not something" in reply or "possible from me" in reply


@pytest.mark.parametrize("reason, said, label", [
    ("CUSTOMER_REFUSED", ["return it"], "Opted out, return not confirmed"),
    ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening"], "Opted out, booking not confirmed"),
    ("CUSTOMER_NOT_REACHABLE", ["evening"], "Opted out, booking not confirmed"),
    ("ADDRESS_ISSUE", [HOME], "Opted out, address change not confirmed"),
    ("ADDRESS_ISSUE", [], None),
    ("CUSTOMER_NOT_REACHABLE", ["change my address"], "Opted out, address change not confirmed"),
    ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening", "yes"], None),
    ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening", "yes", "friday instead"],
     "Opted out, booking not confirmed")])
def test_stop_before_a_yes_is_labelled_for_ops(reason, said, label):
    fake = fake_for(reason)
    replies = chat(fake, *said, "STOP", "yes")
    assert "not message you again" in replies[-2] and replies[-1] == ""
    assert column("ops_label") == label
    written = [action for action, _ in fake.bookings]
    assert written == (["reattempt"] if "yes" in said else []) + ["opt-out"]


def test_asking_for_the_payment_link_still_switches_to_online():
    fake = fake_for("COD_NOT_READY")
    chat(fake, "can I get the payment link?", "yes")
    assert [action for action, _ in fake.bookings] == ["payment-mode"]


@pytest.mark.parametrize("text", ["will I get refund?", "will I get money back?"])
def test_money_questions_without_my(text):
    _, reply = chat(fake_for("CUSTOMER_REFUSED"), text)
    assert "nothing was collected" in reply


@pytest.mark.parametrize("text", ["which slots are available?", "what days can you come?",
                                  "when can you deliver?"])
def test_open_days_are_listed(text):
    _, reply = chat(fake_for(), text)
    assert "Wed 23 Dec, Thu 24 Dec, Fri 25 Dec or Sat 26 Dec" in reply and "don't know" not in reply


@pytest.mark.parametrize("text", ["which order is this?", "what is this about?"])
def test_which_order(text):
    _, reply = chat(fake_for(), text)
    assert "order AWB1" in reply


@pytest.mark.parametrize("text", ["hello?", "ok?", "yes?"])
def test_a_nudge_is_not_an_unknown_question(text):
    _, reply = chat(fake_for(), text)
    assert "don't know" not in reply
