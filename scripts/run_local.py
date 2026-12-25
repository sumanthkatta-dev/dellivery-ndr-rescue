"""Run the backend on this computer, with the ops console's endpoints, for trying it out.

Reads the keys from .env (never prints them) and uses its own local database, ndr_dev, in the
Docker Postgres. It never connects to the live database.

    docker compose up -d
    backend/.venv/Scripts/python scripts/run_local.py
"""

import asyncio
import os
import sys
from pathlib import Path

import asyncpg
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
SERVER = "postgresql://postgres:postgres@127.0.0.1:5433"
DEMO_PASSWORD = "demo123"  # the public demo login, also in README.md


def load_env() -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if value.strip() and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())


async def make_database() -> None:
    db = await asyncpg.connect(f"{SERVER}/ndr_test")
    try:
        if not await db.fetchval("SELECT 1 FROM pg_database WHERE datname = 'ndr_dev'"):
            await db.execute("CREATE DATABASE ndr_dev")
    finally:
        await db.close()


if __name__ == "__main__":
    load_env()
    os.environ["DATABASE_URL"] = f"{SERVER}/ndr_dev"  # always local, whatever .env says
    os.environ["ENABLE_EVAL_HOOKS"] = "true"
    os.environ.setdefault("DEMO_PASSWORD", DEMO_PASSWORD)
    asyncio.run(make_database())
    sys.path.insert(0, str(ROOT / "backend"))
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.getenv("LOCAL_PORT") or 8000))
