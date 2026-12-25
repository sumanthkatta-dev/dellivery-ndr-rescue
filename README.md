# dellivery-ndr-rescue
Multilingual AI agent and ops console to rescue failed COD deliveries (NDR) for Dellivery - India AI Open 2026.

## Trying to break it

Run on 25 Dec 2026.

- **Messy conversations** (`evals/messy.py`, fake TMS, no AI): 23 of 23 pass. They cover a "yes" with nothing asked, two "yes" at once, unclear dates, bad pincodes, a split address, emoji, a 2,000 character message, two languages, STOP and a takeover while a booking is being saved.
- **Load** (`scripts/load_check.py`, live server, sandbox TMS, one run): 10 chats at once, 30 requests, no errors, slowest reply 1.3 s, 10 of 10 booked exactly once. This stayed inside the 30 TMS calls a minute. A bigger burst would have to queue, and was not tried.

## Ops console

The chats: what each customer wrote, what we understood, what was written to the delivery system,
and what the AI cost. A person can take a chat over, reply, hand it back and mark its problem as
done. **Test chat** creates a sandbox order and lets you play the customer beside the ops view.

**Demo login:** name "sumanth" (or any name), password `demo123`. It shows only chats made with our own sandbox key, and can act only on test chats (5 per login, 30 a
day in total).

### The pilot: we message first

For a few new failed orders the server sends the first message by itself, reminds once, then hands
the chat to our team. Only orders made by `scripts/make_pilot_orders.py` are messaged, never the
old sample orders. No message is sent from 21:00 to 09:00 IST. There is no WhatsApp: "sent" means
saved and shown in the console. Only the private login can answer as the customer.

The sandbox gives the orders we create the same phone number, and STOP covers a phone number. So a
STOP in one pilot chat stops all later pilot messages. It also opts out
the other real orders with that number in the TMS. Test and eval chats are never touched. Try
STOP on a test chat instead.

It is off unless the first three settings are present. If one cannot be read, nobody is contacted.
The server also needs `TMS_API_KEY`. Set these on the server only, not in your local `.env`.

| Setting | Meaning | Default |
|---|---|---|
| `PILOT_MARKER` | customer name that marks a pilot order, for example `Pilot Rescue` | none |
| `PILOT_SINCE` | ignore failures before this time, for example `2026-12-26T09:00:00+05:30` | none |
| `PILOT_LIMIT` | most orders ever messaged | none |
| `PILOT_SCAN_SECONDS` | how often to look (the first look is after one interval) | 300 |
| `REMINDER_AFTER_MINUTES` | silence before the one reminder | 60 |
| `NEEDS_OPS_AFTER_MINUTES` | silence after the reminder before our team gets it | 60 |
| `QUIET_FROM_HOUR` | no messages from this hour, IST | 21 |
| `QUIET_UNTIL_HOUR` | until this hour, IST | 9 |

### Run it on your computer

Needs Docker, the backend's virtual environment, Node 20 or newer, and a `.env` file (see
`.env.example`). Use three PowerShell windows, each starting in the project folder.

```powershell
# 1: database and backend
docker compose up -d
backend\.venv\Scripts\python scripts\run_local.py

# 2: a few real sandbox chats to look at (once)
backend\.venv\Scripts\python scripts\local_demo.py

# 3: the console, at http://localhost:3000
cd frontend
npm install
npm run dev
```

### Deploy

- Railway: set `OPS_PASSWORD` (private, sees every chat), `DEMO_PASSWORD` and `TMS_API_KEY`.
- Vercel: project root `frontend/`, and `BACKEND_URL` set to the Railway address. Set
  `DEMO_PASSWORD` to the same value as on Railway to show **Try the demo** on the login page.
