"""At most `limit` requests in any rolling `window` seconds, counted per API key.

Everything is held in memory, so it only works with ONE server process.
"""

import asyncio
import hashlib
import hmac
import itertools
import secrets
from collections import deque


class _Bucket:
    """What we remember about one API key."""

    def __init__(self):
        self.sent = deque()     # times of recent requests
        self.background = deque()  # of those, the ones nobody is waiting for
        self.waiting = set()    # (priority, arrival number) of everyone in the queue
        self.paused_until = 0.0  # set by a 429
        self.changed = asyncio.Event()

    def wake_everyone(self):
        self.changed.set()
        self.changed = asyncio.Event()


class RateLimiter:
    def __init__(self, limit: int = 28, window: float = 60.0, background_limit: int = 5):
        self.limit = limit
        self.background_limit = background_limit  # leaves the rest of the minute for customers
        self.window = window
        self._secret = secrets.token_bytes(32)  # new on every start
        self._buckets: dict[str, _Bucket] = {}
        self._arrivals = itertools.count()

    def name_for(self, api_key: str) -> str:
        """A keyed hash, so the raw key is never stored as a name."""
        return hmac.new(self._secret, api_key.encode(), hashlib.sha256).hexdigest()

    def _bucket(self, name: str) -> _Bucket:
        return self._buckets.setdefault(name, _Bucket())

    def pause(self, name: str, seconds: float) -> None:
        """The TMS said 429: nobody using this key sends until the time is up."""
        bucket = self._bucket(name)
        bucket.paused_until = max(bucket.paused_until, asyncio.get_running_loop().time() + seconds)

    async def acquire(self, name: str, *, background: bool = False) -> None:
        """Wait for a free slot and take it.

        Customer requests (background=False) go before polling. Within each group,
        first come, first served. A caller that gives up uses no slot. Background work also
        gets only background_limit of the slots in a window.
        """
        loop = asyncio.get_running_loop()
        bucket = self._bucket(name)
        ticket = (1 if background else 0, next(self._arrivals))
        bucket.waiting.add(ticket)
        try:
            while True:
                wait = None  # not first in line: sleep until the queue changes
                if ticket == min(bucket.waiting):
                    now = loop.time()
                    while bucket.sent and now - bucket.sent[0] >= self.window:
                        bucket.sent.popleft()
                    while bucket.background and now - bucket.background[0] >= self.window:
                        bucket.background.popleft()
                    wait = bucket.paused_until - now
                    if len(bucket.sent) >= self.limit:
                        wait = max(wait, bucket.sent[0] + self.window - now)
                    if background and len(bucket.background) >= self.background_limit:
                        wait = max(wait, bucket.background[0] + self.window - now)
                    if wait <= 0:
                        bucket.sent.append(now)
                        if background:
                            bucket.background.append(now)
                        return
                try:
                    await asyncio.wait_for(bucket.changed.wait(), wait)
                except TimeoutError:
                    pass
        finally:
            bucket.waiting.discard(ticket)
            bucket.wake_everyone()


# One limiter for the whole server, so every chat using a key shares its count.
SHARED_LIMITER = RateLimiter()
