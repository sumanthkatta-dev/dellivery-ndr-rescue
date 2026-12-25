# CLAUDE.md

Agent that helps customers fix failed cash-on-delivery shipments (hackathon project).

**Read `idea.md` before any design work.** It is private and not in this repo.

## Rules

- The user makes the decisions. If something is unclear, or `idea.md` looks wrong, ask.
- Explain each file in simple words. The user must defend this code in an interview.
- Never print, log or commit an API key. Never commit `idea.md` or `.env`.
- Show the changes and wait for a yes before every commit and push. Never force push.
- Add to `docs/decisions.md` when something breaks or a decision changes. Never invent entries.

## Stack

- Backend: Python, FastAPI
- Database: Postgres
- Background jobs: a worker loop using a Postgres table
- Frontend: Next.js, TypeScript (hosted on Vercel)
- AI: Gemini Flash behind a small adapter (to be confirmed)
- Tests: pytest with a fake TMS
- Backend host: Railway, one server process

## Folder layout

To see the console locally, follow README.md. Tests need Postgres: `docker compose up -d` at the root, then in `backend/` (venv): `pip install -r requirements-dev.txt`, `python -m pytest`.

```text
backend/app/tms/                              TMS client, rate limiter, saved writes
backend/app/agent/                            dates, message reader, STOP check, replies, chat flow
backend/app/api/                              eval and ops console endpoints
backend/app/worker/                           finishes unfinished writes
backend/app/db/                               connection pool and SQL migrations
backend/app/privacy/                          local address reader and masking for the AI
backend/tests/                                tests with a fake TMS
frontend/                                     ops console (Next.js)
evals/                                        run_samples.py scores the readers on the sample chats
scripts/                                      one-off tools (TMS probe)
docs/                                         discovery, decisions, TMS findings
```

Tested TMS behaviour is in `docs/tms-findings.md`.
