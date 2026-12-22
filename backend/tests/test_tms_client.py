"""Times are shrunk (fractions of a second) so the tests run fast."""

import asyncio
import logging

import httpx
import pytest

from app.tms.client import TMSClient, total_timeout_from_env
from app.tms.errors import OptedOutError, RejectedError, UnavailableError
from app.tms.limiter import RateLimiter
from app.tms.models import Outcome
from fake_tms import AWB, FakeTMS

API_KEY = "test-key-do-not-leak"


def client_for(fake, limiter=None, **settings):
    options = {"total_timeout": 2.0, "attempt_timeout": 0.1, "backoff": 0.01, **settings}
    return TMSClient(API_KEY, http=fake.client(), base_url="http://tms",
                     limiter=limiter or RateLimiter(), **options)


def book(client, key="k1", date="2026-12-24", **more):
    return client.reattempt(AWB, date=date, slot="morning", idempotency_key=key, **more)


def run(coroutine):
    return asyncio.run(coroutine)


# ---------- retries ----------

def test_clean_write_is_confirmed_without_a_read():
    fake = FakeTMS()
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED and result.attempts == 1
    assert [r[0] for r in fake.requests] == ["POST"]


def test_saved_but_reply_lost_gives_one_booking():
    fake = FakeTMS()
    fake.post_faults = ["lost-saved"]
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED and result.replayed
    assert len(fake.bookings) == 1
    first, second = fake.posts()
    assert first[2] == second[2] == "k1" and first[3] == second[3]  # same key and body
    assert fake.requests[-1][0] == "GET"                             # checked afterwards


def test_three_500s_then_success():
    fake = FakeTMS()
    fake.post_faults = ["500", "500", "500"]
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED and result.attempts == 4
    assert len(fake.bookings) == 1


def test_429_waits_as_told():
    fake = FakeTMS()
    fake.post_faults = ["429"]
    result = run(book(client_for(fake)))
    first, second = fake.posts()
    assert result.outcome == Outcome.CONFIRMED
    assert second[4] - first[4] >= 0.18  # Retry-After was 0.2 (Windows clock is coarse)


def test_429_longer_than_the_limit_is_not_retried_early():
    fake = FakeTMS()
    fake.post_faults, fake.retry_after = ["429"], "30"
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.UNKNOWN and len(fake.posts()) == 1


@pytest.mark.parametrize("status", ["409", "422"])
def test_409_and_422_are_not_retried(status):
    fake = FakeTMS()
    fake.post_faults = [status]
    with pytest.raises(RejectedError) as caught:
        run(book(client_for(fake)))
    assert caught.value.status == int(status)
    assert [r[0] for r in fake.requests] == ["POST"]


def test_opted_out_has_its_own_error():
    fake = FakeTMS()

    async def handle(request):
        return httpx.Response(409, json={"error": {"code": "OPTED_OUT", "message": "no"}})

    fake.handle = handle
    with pytest.raises(OptedOutError):
        run(book(client_for(fake)))


def test_replay_that_does_not_match_the_shipment():
    fake = FakeTMS()

    async def scenario():
        client = client_for(fake)
        await book(client, "k1", "2026-12-24")
        await book(client, "k2", "2026-12-25")
        return await book(client, "k1", "2026-12-24")  # old key again

    result = run(scenario())
    assert result.outcome == Outcome.MISMATCH and result.replayed
    assert result.shipment.next_attempt.date == "2026-12-25"


def test_write_needs_a_key():
    with pytest.raises(TypeError):
        run(client_for(FakeTMS()).reattempt(AWB, date="2026-12-24", slot="morning"))
    with pytest.raises(ValueError):
        run(book(client_for(FakeTMS()), key=""))


def test_failed_check_read_gives_unknown():
    fake = FakeTMS()
    fake.post_faults, fake.get_faults = ["500-saved"], ["500"] * 50
    result = run(book(client_for(fake, total_timeout=0.3)))
    assert result.outcome == Outcome.UNKNOWN


# ---------- time limit: unknown or not_sent ----------

def test_time_limit_gives_unknown():
    fake = FakeTMS()
    fake.post_faults = ["500"] * 50
    result = run(book(client_for(fake, total_timeout=0.2)))
    assert result.outcome == Outcome.UNKNOWN and result.attempts >= 1


def test_stuck_in_the_limiter_gives_not_sent():
    fake = FakeTMS()
    limiter = RateLimiter(limit=1, window=60)

    async def scenario():
        client = client_for(fake, limiter, total_timeout=0.2)
        await client.get_shipment(AWB)  # uses the only slot
        return await book(client)

    result = run(scenario())
    assert result.outcome == Outcome.NOT_SENT and result.attempts == 0
    assert fake.posts() == []


def test_never_connecting_gives_not_sent():
    fake = FakeTMS()
    fake.post_faults = ["no-connect"] * 50
    result = run(book(client_for(fake, total_timeout=0.2)))
    assert result.outcome == Outcome.NOT_SENT


def test_one_hanging_attempt_does_not_use_up_the_limit():
    fake = FakeTMS()
    fake.post_faults = ["hang"]

    async def scenario():
        started = asyncio.get_running_loop().time()
        result = await book(client_for(fake, total_timeout=5.0))
        return result, asyncio.get_running_loop().time() - started

    result, took = run(scenario())
    assert result.outcome == Outcome.CONFIRMED and result.attempts == 2
    assert took < 1.0


@pytest.mark.parametrize("first", ["lost-saved", "500-saved"])
@pytest.mark.parametrize("then", ["409", "422"])
def test_refused_retry_after_a_saved_attempt_is_confirmed(first, then):
    fake = FakeTMS()
    fake.post_faults = [first, then]
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED
    assert len(fake.posts()) == 2 and len(fake.bookings) == 1  # the 409/422 was not retried


@pytest.mark.parametrize("first", ["hang", "500"])
@pytest.mark.parametrize("then", ["409", "422"])
def test_refused_retry_after_an_unsaved_attempt_raises_after_reading(first, then):
    fake = FakeTMS()
    fake.post_faults = [first, then]
    with pytest.raises(RejectedError) as caught:
        run(book(client_for(fake)))
    assert caught.value.shipment.next_attempt is None
    assert [r[0] for r in fake.requests] == ["POST", "POST", "GET"]


def test_refused_retry_with_a_failed_read_is_unknown():
    fake = FakeTMS()
    fake.post_faults, fake.get_faults = ["500-saved", "409"], ["500"] * 50
    result = run(book(client_for(fake, total_timeout=0.3)))
    assert result.outcome == Outcome.UNKNOWN


def test_total_limit_setting_and_override(monkeypatch):
    monkeypatch.setenv("TMS_TOTAL_TIMEOUT_SECONDS", "")
    assert total_timeout_from_env() == 20.0
    monkeypatch.setenv("TMS_TOTAL_TIMEOUT_SECONDS", "7")
    assert TMSClient(API_KEY, http=FakeTMS().client()).total_timeout == 7.0

    fake = FakeTMS()
    fake.post_faults = ["500"] * 500

    async def scenario():
        started = asyncio.get_running_loop().time()
        await book(client_for(fake, total_timeout=30), timeout=0.2)  # caller overrides
        return asyncio.get_running_loop().time() - started

    assert run(scenario()) < 1.0


def test_sandbox_and_webhook_calls_are_not_retried():
    fake = FakeTMS()
    fake.post_faults = ["500", "500", "500"]
    client = client_for(fake)
    calls = [
        client.register_webhook("https://x.example/hook", idempotency_key="w"),
        client.create_sandbox_ndr(reason_code="ADDRESS_ISSUE", language="en",
                                  customer_name="T", idempotency_key="n"),
        client.create_sandbox_tenant("probe"),
    ]

    async def scenario():
        for call in calls:
            with pytest.raises(UnavailableError):
                await call

    run(scenario())
    assert len(fake.posts()) == 3


# ---------- rate limit and privacy ----------

def most_in_any_window(times, window):
    # A little slack: the fake records the time just after the limiter does.
    return max(sum(start <= t < start + window - 0.03 for t in times) for start in times)


def test_many_calls_on_one_key_stay_under_the_limit():
    fake = FakeTMS()
    limiter = RateLimiter(limit=5, window=0.3)

    async def scenario():
        chats = [client_for(fake, limiter, total_timeout=5) for _ in range(17)]
        await asyncio.gather(*(chat.get_shipment(AWB) for chat in chats))

    run(scenario())
    times = [r[4] for r in fake.requests]
    assert len(times) == 17
    assert most_in_any_window(times, 0.3) <= 5


def test_default_limit_is_28_per_60_seconds():
    limiter = RateLimiter()
    assert (limiter.limit, limiter.window) == (28, 60.0)


def test_customer_goes_before_polling():
    limiter = RateLimiter(limit=1, window=0.2)
    order = []

    async def take(label, background):
        await limiter.acquire("k", background=background)
        order.append(label)

    async def scenario():
        await take("first", False)
        polling = asyncio.create_task(take("polling", True))
        await asyncio.sleep(0.02)
        customer = asyncio.create_task(take("customer", False))
        await asyncio.gather(polling, customer)

    run(scenario())
    assert order == ["first", "customer", "polling"]


def test_a_caller_who_gives_up_does_not_block_the_queue():
    limiter = RateLimiter(limit=1, window=0.3)

    async def scenario():
        await limiter.acquire("k")
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await limiter.acquire("k")
        async with asyncio.timeout(1):
            await limiter.acquire("k", background=True)

    run(scenario())


def test_raw_key_is_not_stored_or_logged(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeTMS()
    limiter = RateLimiter()
    run(book(client_for(fake, limiter)))
    assert all(API_KEY not in name for name in limiter._buckets)
    assert API_KEY not in caplog.text


def test_printing_a_result_hides_the_address():
    fake = FakeTMS()
    result = run(book(client_for(fake)))
    assert "old lane" not in repr(result) and "400013" not in repr(result)


def test_health():
    from app.main import app, health
    assert health() == {"status": "ok"}
    assert "/health" in [route.path for route in app.routes]


# ---------- the other writes and reads ----------

OTHER_WRITES = {
    "address": lambda c: c.update_address(AWB, line1="12 Test Lane", landmark="Gate", city="Mumbai",
                                          pincode="400050", idempotency_key="a"),
    "payment-mode": lambda c: c.switch_to_prepaid(AWB, idempotency_key="p"),
    "rto": lambda c: c.return_to_origin(AWB, reason="not wanted", idempotency_key="r"),
    "opt-out": lambda c: c.opt_out(AWB, idempotency_key="o"),
}


@pytest.mark.parametrize("action", OTHER_WRITES)
def test_lost_reply_is_confirmed_for_every_other_write(action):
    fake = FakeTMS()
    fake.post_faults = ["lost-saved"]
    result = run(OTHER_WRITES[action](client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED
    assert [name for name, _ in fake.bookings] == [action]


@pytest.mark.parametrize("action", OTHER_WRITES)
def test_unchanged_shipment_is_a_mismatch_for_every_other_write(action):
    fake = FakeTMS()
    fake._apply = lambda *args: None  # the TMS answers OK but saves nothing
    fake.post_faults = ["500"]        # forces the check read
    assert run(OTHER_WRITES[action](client_for(fake))).outcome == Outcome.MISMATCH


def test_list_and_get_ndr():
    client = client_for(FakeTMS())

    async def scenario():
        return await client.list_ndrs(), await client.get_ndr(AWB), await client.get_ndr("NONE")

    page, found, missing = run(scenario())
    assert page.data[0].status is None and page.data[0].customer.preferred_language is None
    assert found.status == "open" and missing is None


def test_check_pincode():
    client = client_for(FakeTMS())

    async def scenario():
        return await client.check_pincode("400050"), await client.check_pincode("999999")

    good, bad = run(scenario())
    assert good.serviceable and bad.valid and not bad.serviceable


# ---------- a first reply that cannot be trusted ----------

@pytest.mark.parametrize("fault", ["other-date", "garbled"])
def test_bad_first_reply_is_checked_against_the_shipment(fault):
    fake = FakeTMS()
    fake.post_faults = [fault]
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.CONFIRMED  # the shipment really has our date
    assert result.shipment.next_attempt.date == "2026-12-24"
    assert [r[0] for r in fake.requests] == ["POST", "GET"]


def test_first_reply_with_another_date_and_nothing_saved_is_a_mismatch():
    fake = FakeTMS()
    fake._apply = lambda *args: None
    fake.post_faults = ["other-date"]
    result = run(book(client_for(fake)))
    assert result.outcome == Outcome.MISMATCH
    assert [r[0] for r in fake.requests] == ["POST", "GET"]
