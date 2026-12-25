"""The only code that talks to the TMS.

A write ends in one of these ways:
  WriteResult  confirmed / mismatch / unknown / not_sent
  RejectedError (or a subclass)  the TMS said no
"""

import asyncio
import logging
import os
import random
from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from .errors import (AuthError, BadReplyError, NotFoundError, OptedOutError, RejectedError,
                     TmsError, UnavailableError)
from .limiter import SHARED_LIMITER, RateLimiter
from .models import (Ndr, NdrPage, Outcome, Pincode, SandboxTenant, Shipment, WriteResult)

DEFAULT_BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
DEFAULT_TOTAL_TIMEOUT = 20.0

# httpx logs every URL at INFO level, and a pincode URL is part of an address.
logging.getLogger("httpx").setLevel(logging.WARNING)


def total_timeout_from_env() -> float:
    return float(os.getenv("TMS_TOTAL_TIMEOUT_SECONDS") or DEFAULT_TOTAL_TIMEOUT)


@dataclass
class _Exchange:
    """What happened while we tried to get an answer for one request."""

    response: httpx.Response | None = None  # a 2xx or a final 4xx; None if we gave up
    sends: int = 0           # attempts that may have left our server
    tries: int = 0           # all attempts, including ones that could not connect
    doubtful: bool = False   # some attempt may have been saved: timeout, dropped line or 5xx


def _error_for(response: httpx.Response) -> RejectedError:
    try:
        error = response.json()["error"]
        code, message = str(error["code"]), str(error["message"])
    except (ValueError, KeyError, TypeError):
        code, message = "UNKNOWN", "no error details"
    status = response.status_code
    if status == 409 and code == "OPTED_OUT":
        kind = OptedOutError
    else:
        kind = {401: AuthError, 403: AuthError, 404: NotFoundError}.get(status, RejectedError)
    return kind(status, code, message)


def _parse(model, response: httpx.Response):
    try:
        return model.model_validate(response.json())
    except (ValueError, ValidationError):
        # "from None": the validation error would quote private fields from the reply.
        raise BadReplyError(f"unexpected {model.__name__} reply") from None


class TMSClient:
    """One client per API key. All clients share one limiter and can share one `http`."""

    def __init__(self, api_key: str | None, *, http: httpx.AsyncClient | None = None,
                 base_url: str | None = None, limiter: RateLimiter = SHARED_LIMITER,
                 total_timeout: float | None = None, attempt_timeout: float = 5.0,
                 backoff: float = 0.5):
        self._api_key = api_key
        self._limiter = limiter
        self._name = limiter.name_for(api_key or "")
        self._base = (base_url or os.getenv("TMS_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=httpx.Timeout(None, connect=3.0, pool=3.0))
        self.total_timeout = total_timeout if total_timeout is not None else total_timeout_from_env()
        self.attempt_timeout = attempt_timeout
        self.backoff = backoff
        # Asked before every write attempt: True means stop sending (the customer said STOP).
        self.give_up: Callable[[], bool] | None = None

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    # ---------- sending ----------

    def _deadline(self, timeout: float | None) -> float:
        total = self.total_timeout if timeout is None else timeout
        return asyncio.get_running_loop().time() + total

    async def _send(self, method: str, path: str, *, deadline: float, background: bool,
                    body: dict | None = None, params: dict | None = None,
                    key: str | None = None, retry: bool = True) -> _Exchange:
        """Try until we get a 2xx or a final 4xx, or run out of time."""
        loop = asyncio.get_running_loop()
        headers = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if key:
            headers["Idempotency-Key"] = key
        exchange = _Exchange()

        while (remaining := deadline - loop.time()) > 0:
            try:
                async with asyncio.timeout(remaining):
                    await self._limiter.acquire(self._name, background=background)
            except TimeoutError:
                break
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            if method == "POST" and self.give_up and self.give_up():
                break

            exchange.tries += 1
            retry_after = None
            try:
                # httpx timeouts apply to each phase, so this caps the whole attempt.
                async with asyncio.timeout(min(self.attempt_timeout, remaining)):
                    response = await self._http.request(
                        method, self._base + path, json=body, params=params, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                pass  # never reached the TMS
            except (TimeoutError, httpx.TransportError):
                exchange.sends += 1
                exchange.doubtful = True
            else:
                exchange.sends += 1
                if response.status_code == 429:
                    retry_after = self._retry_after(response)
                    self._limiter.pause(self._name, retry_after)
                elif response.status_code >= 500:
                    exchange.doubtful = True
                elif response.status_code < 300 or response.status_code >= 400:
                    exchange.response = response
                    return exchange
                else:  # a redirect is not expected; do not follow it with our key
                    exchange.doubtful = True

            if not retry:
                break
            if retry_after is None:
                delay = min(self.backoff * 2 ** (exchange.tries - 1), 4.0) * random.uniform(1, 1.25)
            else:
                delay = retry_after
            if delay >= deadline - loop.time():
                break  # waiting would pass the limit, and we never send early
            await asyncio.sleep(delay)
        return exchange

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        try:
            return max(0.0, float(response.headers.get("Retry-After", "")))
        except ValueError:
            return 5.0

    async def _read(self, path: str, model, *, params: dict | None = None,
                    background: bool = False, timeout: float | None = None,
                    deadline: float | None = None):
        deadline = deadline if deadline is not None else self._deadline(timeout)
        exchange = await self._send("GET", path, params=params, deadline=deadline,
                                    background=background)
        if exchange.response is None:
            raise UnavailableError(f"no answer to GET after {exchange.tries} tries",
                                   maybe_sent=exchange.sends > 0)
        if exchange.response.status_code >= 400:
            raise _error_for(exchange.response)
        return _parse(model, exchange.response)

    async def _post_once(self, path: str, body: dict, *, key: str | None,
                         background: bool, timeout: float | None) -> httpx.Response:
        """For calls we never retry, because we do not know the TMS would ignore a repeat."""
        exchange = await self._send("POST", path, body=body, key=key, retry=False,
                                    deadline=self._deadline(timeout), background=background)
        if exchange.response is None:
            raise UnavailableError("no usable answer to POST; not retried",
                                   maybe_sent=exchange.sends > 0)
        if exchange.response.status_code >= 400:
            raise _error_for(exchange.response)
        return exchange.response

    async def _write(self, awb: str, action: str, body: dict, *, idempotency_key: str,
                     matches: Callable[[Shipment], bool], background: bool,
                     timeout: float | None, maybe_sent_before: bool = False) -> WriteResult:
        if not idempotency_key:
            raise ValueError("an Idempotency-Key is required for every write")
        deadline = self._deadline(timeout)
        path = f"/v1/shipments/{quote(awb, safe='')}"
        exchange = await self._send("POST", f"{path}/{action}", body=body, key=idempotency_key,
                                    deadline=deadline, background=background)
        response = exchange.response

        if response is None:
            outcome = Outcome.UNKNOWN if exchange.sends else Outcome.NOT_SENT
            return WriteResult(outcome=outcome, attempts=exchange.sends)

        replayed = response.headers.get("Idempotent-Replay", "").lower() == "true"
        rejection = _error_for(response) if response.status_code >= 400 else None

        # maybe_sent_before: an earlier call (before a restart, say) may have been saved, so a
        # 409 or 422 now does not prove failure.
        doubtful = exchange.doubtful or (
            maybe_sent_before and rejection is not None and rejection.status in (409, 422))
        if rejection and not doubtful:
            raise rejection  # nothing earlier could have been saved

        # A first-time 2xx is enough on its own, but only if it shows what we asked for.
        if not rejection and not replayed and exchange.tries == 1:
            try:
                reply = _parse(Shipment, response)
            except BadReplyError:
                reply = None
            if reply is not None and matches(reply):
                return WriteResult(outcome=Outcome.CONFIRMED, attempts=1, shipment=reply)

        # Otherwise (replay, retry, a reply that does not match or cannot be read, or a "no"
        # after an attempt that may have been saved): go and look.
        try:
            shipment = await self._read(path, Shipment, background=background, deadline=deadline)
        except TmsError:
            return WriteResult(outcome=Outcome.UNKNOWN, attempts=exchange.sends, replayed=replayed)

        if matches(shipment):
            outcome = Outcome.CONFIRMED
        elif rejection:
            rejection.shipment = shipment
            raise rejection
        else:
            outcome = Outcome.MISMATCH
        return WriteResult(outcome=outcome, shipment=shipment, attempts=exchange.sends,
                           replayed=replayed)

    # ---------- reads ----------

    async def list_ndrs(self, *, status: str = "open", page: int = 1, per_page: int = 50,
                        background: bool = False, timeout: float | None = None) -> NdrPage:
        params = {"status": status, "page": page, "per_page": per_page}
        return await self._read("/v1/ndr", NdrPage, params=params, background=background,
                                timeout=timeout)

    async def get_ndr(self, awb: str, *, background: bool = False,
                      timeout: float | None = None) -> Ndr | None:
        page = await self._read("/v1/ndr", NdrPage, params={"awb": awb},
                                background=background, timeout=timeout)
        return page.data[0] if page.data else None

    async def get_shipment(self, awb: str, *, background: bool = False,
                           timeout: float | None = None) -> Shipment:
        return await self._read(f"/v1/shipments/{quote(awb, safe='')}", Shipment,
                                background=background, timeout=timeout)

    async def check_pincode(self, pincode: str, *, background: bool = False,
                            timeout: float | None = None) -> Pincode:
        return await self._read(f"/v1/pincodes/{quote(pincode, safe='')}", Pincode,
                                background=background, timeout=timeout)

    # ---------- shipment writes ----------

    async def reattempt(self, awb: str, *, date: str, slot: str, note: str = "",
                        idempotency_key: str, background: bool = False,
                        timeout: float | None = None,
                        maybe_sent_before: bool = False) -> WriteResult:
        return await self._write(
            awb, "reattempt", {"date": date, "slot": slot, "note": note},
            idempotency_key=idempotency_key, background=background, timeout=timeout,
            maybe_sent_before=maybe_sent_before,
            matches=lambda s: s.next_attempt is not None
            and (s.next_attempt.date, s.next_attempt.slot) == (date, slot))

    async def update_address(self, awb: str, *, line1: str, landmark: str, city: str,
                             pincode: str, idempotency_key: str, background: bool = False,
                             timeout: float | None = None,
                             maybe_sent_before: bool = False) -> WriteResult:
        body = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return await self._write(
            awb, "address", body,
            idempotency_key=idempotency_key, background=background, timeout=timeout, maybe_sent_before=maybe_sent_before,
            matches=lambda s: s.address is not None
            and all(getattr(s.address, field) == value for field, value in body.items()))

    async def switch_to_prepaid(self, awb: str, *, idempotency_key: str,
                                background: bool = False, timeout: float | None = None,
                                maybe_sent_before: bool = False) -> WriteResult:
        # PREPAID_PENDING was seen in the sandbox; PREPAID (after payment) is an assumption.
        return await self._write(
            awb, "payment-mode", {"mode": "prepaid"},
            idempotency_key=idempotency_key, background=background, timeout=timeout, maybe_sent_before=maybe_sent_before,
            matches=lambda s: s.payment_mode in ("PREPAID_PENDING", "PREPAID"))

    async def return_to_origin(self, awb: str, *, reason: str, idempotency_key: str,
                               background: bool = False, timeout: float | None = None,
                               maybe_sent_before: bool = False) -> WriteResult:
        return await self._write(
            awb, "rto", {"reason": reason},
            idempotency_key=idempotency_key, background=background, timeout=timeout, maybe_sent_before=maybe_sent_before,
            matches=lambda s: s.status == "RTO_CONFIRMED")

    async def opt_out(self, awb: str, *, idempotency_key: str, background: bool = False,
                      timeout: float | None = None,
                      maybe_sent_before: bool = False) -> WriteResult:
        return await self._write(
            awb, "opt-out", {},
            idempotency_key=idempotency_key, background=background, timeout=timeout, maybe_sent_before=maybe_sent_before,
            matches=lambda s: s.opted_out)

    # ---------- never retried ----------

    async def register_webhook(self, url: str, *, idempotency_key: str,
                               background: bool = False, timeout: float | None = None) -> None:
        if not idempotency_key:
            raise ValueError("an Idempotency-Key is required for every write")
        await self._post_once("/v1/webhooks", {"url": url}, key=idempotency_key,
                              background=background, timeout=timeout)

    async def create_sandbox_ndr(self, *, reason_code: str, language: str, customer_name: str,
                                 idempotency_key: str, city: str | None = None,
                                 background: bool = False, timeout: float | None = None) -> Ndr:
        if not idempotency_key:
            raise ValueError("an Idempotency-Key is required for every write")
        body = {"reason_code": reason_code, "language": language, "customer_name": customer_name}
        if city:
            body["city"] = city
        response = await self._post_once("/v1/sandbox/ndr", body, key=idempotency_key,
                                         background=background, timeout=timeout)
        return _parse(Ndr, response)

    async def create_sandbox_tenant(self, name: str, *,
                                    timeout: float | None = None) -> SandboxTenant:
        """Gets a new API key, so it is the one call made without one."""
        response = await self._post_once("/v1/sandbox/tenants", {"name": name}, key=None,
                                         background=False, timeout=timeout)
        return _parse(SandboxTenant, response)
