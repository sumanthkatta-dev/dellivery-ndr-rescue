"""The database connection pool and the migrations."""

from pathlib import Path

import asyncpg

MIGRATIONS = Path(__file__).parent / "migrations"


async def connect(url: str) -> asyncpg.Pool:
    pool = await asyncpg.create_pool(url, min_size=1, max_size=10)
    await migrate(pool)
    return pool


async def migrate(pool: asyncpg.Pool) -> None:
    """Runs each .sql file once, in name order. A failed file leaves nothing behind."""
    async with pool.acquire() as db, db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock(1)")  # one migrator at a time
        await db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
        done = {row["name"] for row in await db.fetch("SELECT name FROM schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name not in done:
                await db.execute(path.read_text(encoding="utf-8"))
                await db.execute("INSERT INTO schema_migrations (name) VALUES ($1)", path.name)


async def add_event(db, conversation_id, event: str, detail: str = "") -> None:
    await db.execute("INSERT INTO timeline_events (conversation_id, event, detail) "
                     "VALUES ($1, $2, $3)", conversation_id, event, detail)
