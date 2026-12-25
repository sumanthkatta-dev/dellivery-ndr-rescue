"""The web server: builds the app, the database pool and the background worker."""

import asyncio
import contextlib
import logging
import os
from datetime import datetime
from typing import Callable

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import db
from app.agent.chats import Chats
from app.agent.dates import now_ist
from app.agent.gemini import MODEL, GeminiReader
from app.agent.local_reader import LocalRules
from app.agent.pilot import Pilot, settings_from
from app.api import eval as eval_api
from app.api import ops as ops_api
from app.keys import KeyBox
from app.tms.client import TMSClient
from app.tms.limiter import SHARED_LIMITER, RateLimiter
from app.worker import loop


# The cost line of each AI call must reach the server's log. It never holds message text.
_ai_log = logging.getLogger("app.agent.gemini")
_ai_log.setLevel(logging.INFO)
_ai_log.addHandler(logging.StreamHandler())


def health() -> dict[str, str]:
    """Says the server is up. Does not call the TMS, so it costs none of the rate limit."""
    return {"status": "ok"}


def create_app(*, database_url: str | None = None, secret: str | None = None,
               eval_hooks: bool | None = None, http: httpx.AsyncClient | None = None,
               limiter: RateLimiter = SHARED_LIMITER, now: Callable[[], datetime] = now_ist,
               worker_seconds: float = 5.0, retry_base: float = 5.0,
               tms_options: dict | None = None, ai=None,
               passwords: dict | None = None, demo_tms_key: str | None = None,
               pilot_env: dict | None = None) -> FastAPI:
    """Settings come from the environment. The arguments let tests replace them."""
    database_url = database_url or os.getenv("DATABASE_URL")
    secret = secret or os.getenv("EVAL_ENCRYPTION_KEY")
    if eval_hooks is None:
        eval_hooks = os.getenv("ENABLE_EVAL_HOOKS", "").strip().lower() == "true"
    if eval_hooks and not (database_url and secret):
        raise RuntimeError("eval hooks need DATABASE_URL and EVAL_ENCRYPTION_KEY")
    if passwords is None:
        passwords = {"ops": os.getenv("OPS_PASSWORD"), "demo": os.getenv("DEMO_PASSWORD")}
    demo_tms_key = demo_tms_key or os.getenv("TMS_API_KEY")
    console = bool(database_url and secret and any(passwords.values()))  # no password, no routes

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        if not (database_url and secret):
            yield
            return
        keys = KeyBox(secret)
        if console:
            app.state.ops = ops_api.OpsAuth(
                secret, passwords, keys.fingerprint(demo_tms_key) if demo_tms_key else None,
                demo_tms_key)
        pool = await db.connect(database_url)
        # One connection pool to the TMS for everyone; no read timeout here, the client has one.
        shared = http or httpx.AsyncClient(timeout=httpx.Timeout(None, connect=3.0, pool=3.0))

        def make_client(api_key: str) -> TMSClient:
            return TMSClient(api_key, http=shared, limiter=limiter, **(tms_options or {}))

        gemini = ai
        if gemini is None and os.getenv("GEMINI_API_KEY"):  # without a key the code reads alone
            gemini = GeminiReader(os.getenv("GEMINI_API_KEY"), model=os.getenv("GEMINI_MODEL") or MODEL)
        app.state.chats = Chats(pool, keys, LocalRules(), make_client, now, retry_base, gemini)
        settings = settings_from(os.environ if pilot_env is None else pilot_env)
        app.state.pilot = Pilot(app.state.chats, settings) if settings else None
        worker = asyncio.create_task(loop.run(app.state.chats, worker_seconds, app.state.pilot))
        try:
            yield
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
            if http is None:
                await shared.aclose()
            await pool.close()

    app = FastAPI(title="Dellivery NDR rescue", lifespan=lifespan)
    app.get("/health")(health)
    if eval_hooks:
        app.include_router(eval_api.router)
    if console:
        app.include_router(ops_api.router)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
        # The default reply repeats what was sent, which could include the TMS key.
        return JSONResponse({"detail": "invalid request"}, status_code=422)

    return app


app = create_app()
