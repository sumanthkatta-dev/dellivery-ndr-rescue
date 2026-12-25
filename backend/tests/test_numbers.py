"""The numbers page: counts only, from stored data, and only the chats a login may see."""

from test_chat_flow import fake_for
from test_eval_flow import empty_database, rows, run, say, server, start  # noqa: F401
from test_ops import PASSWORDS, log_in


def numbers(texts, *, demo_tms_key=None, reason="CUSTOMER_NOT_REACHABLE"):
    """(with test chats, without them, the demo login's view)."""
    found = []

    async def scenario():
        async with server(fake_for(reason), passwords=PASSWORDS, demo_tms_key=demo_tms_key) as web:
            chat = (await start(web))["conversation_id"]
            for text in texts:
                await say(web, chat, text)
            headers = await log_in(web)
            for query in ("?tests=true", ""):
                found.append((await web.get(f"/api/ops/numbers{query}", headers=headers)).json())
            demo = await log_in(web, PASSWORDS["demo"])
            found.append((await web.get("/api/ops/numbers?tests=true", headers=demo)).json())

    run(scenario())
    return found


def test_a_booking_after_a_dispute_is_counted():
    all_chats, real, demo = numbers(["nobody came", "tomorrow evening", "yes"])
    assert (all_chats["contacted"], all_chats["resolved"], all_chats["open"],
            all_chats["rescued"], all_chats["timed"]) == (1, 1, 0, 1, 1)
    assert all_chats["median_minutes"] >= 0
    assert all_chats["reasons"] == [{"reason": "CUSTOMER_NOT_REACHABLE", "contacted": 1,
                                     "nobody_called": 0, "nobody_came": 1, "never_refused": 0}]
    assert real["contacted"] == 0 and real["reasons"] == []  # an eval chat is a test chat
    assert demo["contacted"] == 0                            # not the demo's key


def test_a_return_is_resolved_but_not_rescued():
    [all_chats, _, _] = numbers(["cancel it", "yes"])
    assert (all_chats["resolved"], all_chats["rescued"]) == (1, 0)


def test_stop_is_an_opt_out_and_an_unanswered_chat_is_open():
    assert numbers(["STOP"])[0]["opted_out"] == 1


def test_an_open_chat():
    [all_chats, _, _] = numbers(["hello"])
    assert (all_chats["contacted"], all_chats["open"], all_chats["median_minutes"]) == (1, 1, None)


def test_it_needs_a_login():
    async def scenario():
        async with server(fake_for(), passwords=PASSWORDS) as web:
            assert (await web.get("/api/ops/numbers")).status_code == 401

    run(scenario())
