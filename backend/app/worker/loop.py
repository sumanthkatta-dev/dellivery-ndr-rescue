"""Runs inside the web server: finishes unfinished writes, deletes old TMS keys, after a live
STOP opts out the phone's other orders, and runs the pilot if it is switched on."""

import asyncio
import logging

from app.agent.chats import Chats
from app.agent.pilot import Pilot

log = logging.getLogger(__name__)


async def run(chats: Chats, seconds: float, pilot: Pilot | None = None) -> None:
    jobs = [_retries(chats, seconds), _other_orders(chats, seconds)]
    if pilot:
        jobs.append(_pilot(pilot))
    await asyncio.gather(*jobs)


async def _pilot(pilot: Pilot) -> None:
    """On its own too: it waits its turn at the TMS behind everything else."""
    while True:
        await asyncio.sleep(pilot.settings.scan_seconds)
        await pilot.round()  # logs its own errors


async def _other_orders(chats: Chats, seconds: float) -> None:
    """On its own, because searching the TMS list must not hold up the retries."""
    while True:
        try:
            await chats.opt_out_other_orders()
        except Exception as error:
            log.error("opt-out round failed: %s", type(error).__name__)
        await asyncio.sleep(seconds)


async def _retries(chats: Chats, seconds: float) -> None:
    while True:
        try:
            await chats.finish_due_writes()
            await chats.forget_old_keys()
        except Exception as error:  # e.g. the database is briefly away: try again next round
            log.error("worker round failed: %s", type(error).__name__)
        await asyncio.sleep(seconds)
