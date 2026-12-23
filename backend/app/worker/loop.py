"""Runs inside the web server: finishes unfinished writes and deletes old TMS keys."""

import asyncio
import logging

from app.agent.chats import Chats

log = logging.getLogger(__name__)


async def run(chats: Chats, seconds: float) -> None:
    while True:
        try:
            await chats.finish_due_writes()
            await chats.forget_old_keys()
        except Exception as error:  # e.g. the database is briefly away: try again next round
            log.error("worker round failed: %s", type(error).__name__)
        await asyncio.sleep(seconds)
