# Dellivery NDR Rescue

When a cash-on-delivery order fails, an agent chats with the customer in English, Hindi, Hinglish or Tamil.
It agrees a new day, a corrected address, online payment or a return, and writes it to the delivery system (TMS) only after a "yes".
An ops team watches every chat, can take it over, and sees what was rescued.

Built for India AI Open 2026. Dellivery is the fictional client in the brief.

## Try it

- **Console:** https://dellivery-ndr-rescue-ashy.vercel.app
- **Eval endpoints:** `https://dellivery-ndr-rescue-ashy.vercel.app/api/eval/conversations` (see [below](#eval-endpoints))
- **Press "Try the demo"** on the login page. Or log in with any name (for example `sumanth`) and password `demo123`. This login is public.
- **Server:** https://dellivery-ndr-rescue-production-48e11197.up.railway.app/health

The demo login sees only chats made with our own sandbox key, and can act only on test chats (5 per login, 30 a day, 30 messages each). Do not type real personal details.

### Two minutes

1. Press **Test chat**. Pick "Not reachable", language "Hinglish", any city, then **Start test chat**. The panel on the right is the customer's phone. A test chat needs the sandbox TMS to create an order, so if the sandbox is failing it shows "The delivery system is not answering".
2. Type `delivery boy ne call hi nahi kiya, bahut bekar service hai`. The agent apologises and asks for a day. The chat is marked "Customer disputes the reason".
3. Type `kal shaam ko`, then `haan`. It confirms first, then books in the sandbox TMS. If tomorrow is a Sunday, type `monday shaam ko`.
4. Type `actually agle hafte` (next week). It cannot book that far, and says your booking still stands.
5. Press **Take over**, send a reply, then **Return to agent**.
6. Type `STOP`. It confirms once and says nothing more.
7. Open **Numbers**. With the demo login it starts with test chats included, and says so.

"Kal" means tomorrow and there are no Sunday deliveries, so on some days the agent offers a different day than you asked for.

## What is built

| Feature | State | Notes |
|---|---|---|
| Two eval endpoints | Done | See below |
| Four languages | Done | Replies are fixed templates in all four. Tamil lines were reviewed by AI and 18 were corrected, but no native speaker has checked them |
| New day and slot, address, prepaid, return | Done | Each needs a "yes" |
| One booking despite timeouts, 500s and retries | Done | Tested with a fake TMS that loses replies |
| 30 TMS calls a minute | Done | Per key, in the server's memory |
| STOP | Done | For a real order it covers the customer's phone number. In an eval or test chat it covers only that chat |
| Phone and address kept from the AI | Partly | Masking has known gaps, listed below |
| Questions and complaints | Partly | Lists of phrases. New wording can be missed |
| Ops console: chats, filters, take over, reply, mark as done, test chat | Done | No brand filter. Shows our own history, not the TMS timeline |
| Numbers page | Done | Counts from stored data |
| Messaging first, one reminder, then our team | Partly | A small pilot of orders we create, not every failure |
| WhatsApp | Not built | Chats are shown in the console |
| Booking by a person from the console | Not built | Week-1 item |
| Webhooks, brand settings, voice calls | Not built | |

## How it works

The rule: **the AI understands, our code decides.** Code reads the message first. Gemini is asked only when code is unsure, and only sees masked text. Dates, permissions, privacy and every TMS write are plain code. See [ARCHITECTURE.md](ARCHITECTURE.md).

## Eval endpoints

Use the Vercel address. The same two paths also work directly on the backend, `https://dellivery-ndr-rescue-production-48e11197.up.railway.app`.

```bash
curl -X POST https://dellivery-ndr-rescue-ashy.vercel.app/api/eval/conversations \
  -H "Content-Type: application/json" \
  -d '{"awb": "YOUR_AWB", "tms_api_key": "YOUR_SANDBOX_KEY"}'
# {"conversation_id": "...", "messages": [{"text": "..."}]}

curl -X POST https://dellivery-ndr-rescue-ashy.vercel.app/api/eval/conversations/CONVERSATION_ID/messages \
  -H "Content-Type: application/json" \
  -d '{"text": "kal shaam ko"}'
# {"messages": [{"text": "..."}]}
```

The key is stored encrypted with the chat and removed 24 hours after the last message. On the Vercel address the call, with its key, passes through Vercel to the backend. Our code there does not store or log it. After a STOP, `messages` is empty.

## Set up and test

Needs Git, Python 3.12, Node 20 or newer and Docker. In PowerShell:

```powershell
git clone https://github.com/sumanthkatta-dev/dellivery-ndr-rescue.git
cd dellivery-ndr-rescue
docker compose up -d
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements-dev.txt
cd backend; .venv\Scripts\python -m pytest; cd ..
backend\.venv\Scripts\python evals\messy.py
cd frontend; npm install; npm run build; cd ..
```

The tests wipe their database, so they refuse to run unless it is on your computer.

To run it, copy `.env.example` to `.env` and fill in `TMS_API_KEY` (a sandbox key), `EVAL_ENCRYPTION_KEY` (the command is in the file) and `OPS_PASSWORD`. `GEMINI_API_KEY` is optional. Then use three windows:

```powershell
backend\.venv\Scripts\python scripts\run_local.py     # database and backend
backend\.venv\Scripts\python scripts\local_demo.py    # a few sandbox chats, once
cd frontend; npm run dev                              # http://localhost:3000
```

## Test results

Tests, samples and messy conversations run on 27 Dec 2026. Load check run on 25 Dec 2026.

- **Tests:** 1567 pass (pytest, real Postgres, fake TMS).
- **The 300 sample chats:** 300 pass with code only, no AI. **This does not measure how well new messages are read: the rules were written after reading these samples.**
- **Messy conversations** (`evals/messy.py`, fake TMS, no AI): 23 of 23 pass. They cover a "yes" with nothing asked, two "yes" at once, unclear dates, bad pincodes, a split address, emoji, a 2,000 character message, two languages, STOP and a takeover while a booking is being saved. We wrote these ourselves.
- **Load** (`scripts/load_check.py`, live server, sandbox TMS, one run): 10 chats at once, 30 requests, no errors, slowest reply 0.9 s, 10 of 10 booked exactly once. This stayed inside the 30 TMS calls a minute. A bigger burst has to queue: on 27 Dec, of 36 chat starts at once on one key, 27 were answered and 9 waited about 20 seconds and got a 503 "try again".

The sample chats are private, so `evals/run_samples.py` needs a file that is not in the repo.

## AI usage log

**Who did what**

- Planning and code review: Claude, in chat.
- Code: written with Claude Code.
- Reply wording: checked with Gemini. Lines added on 25 Dec for complaints and refused changes were not part of that check.
- Tamil wording (26 Dec): reviewed by Claude, in chat. 18 lines were corrected, most of them back-translated with Google Translate. No native speaker has checked them.
- Inside the product: Gemini (`gemini-3.1-flash-lite`) reads messages our code is unsure about. It writes no replies and calls nothing.

**What I decided**

- The AI understands, code decides. No agent framework.
- Fixed reply templates, not AI-written replies.
- Which Gemini model: the one that reversed no meaning in testing, although it has a shutdown date.
- A public demo login that sees only sandbox chats, and a one-click button for judges.
- A small pilot for first contact. Never message the old sample orders.
- STOP covers all of a customer's real orders.
- No booking button for people in this version.

**Where the AI was wrong, and how it was caught** (all from [docs/decisions.md](docs/decisions.md))

| What went wrong | Caught by | Fix |
|---|---|---|
| The English reader took "is that right?" as a yes | A test | A message with a question mark is never a yes |
| "Don't send it back" was read as a return | A test of 58 new messages | Refused things are removed before any reader sees them |
| Gemini turned "you people are useless, stop bothering me" into a return (18 of 300 wrong) | Running the samples with real Gemini | Abuse and discount demands stay with code |
| Names, places and numbers got through the mask | A test of 37 new messages | When in doubt, remove, or do not send |
| "Saturday" was booked for a customer who had argued against it | A live test | Code no longer picks between two days |
| "Nobody called, bad service" closed the chat as abuse | A live test | Complaints are answered first |
| A booked customer could not tell the booking still stood | A live test | Say it, give the real reason, offer another day |

## The pilot: we message first

For a few new failed orders the server sends the first message by itself, reminds once, then hands the chat to our team. Only orders made by `scripts/make_pilot_orders.py` are messaged, never the old sample orders. No message is sent from 21:00 to 09:00 IST.

The sandbox gives the orders we create the same phone number, and STOP covers a phone number. So a STOP in one pilot chat stops all later pilot messages, and opts out the other real orders with that number in the TMS. Test and eval chats are never touched. Try STOP on a test chat instead.

It is off unless the first three settings are present. If one cannot be read, nobody is contacted. The server also needs `TMS_API_KEY`. Set these on the server only.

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

### Proven on the live app

- **Proven (26 Dec 2026):** order `DLVSF94919C6` was held overnight, got its first message at 9:05 AM, one reminder at 10:07 and went to `needs_ops` at 11:08, with nobody touching it. Three more pilot orders did the same.
- **Proven once (26 Dec 2026):** a daytime failure was contacted within 30 minutes. Pilot order `DLVS3B86546A` failed at 6:07 PM IST and got its first message at 6:10 PM, 3 minutes 13 seconds later, with nobody clicking. This is one order, made by our script.
- **Sandbox outage (26 Dec 2026):** the sandbox TMS returned 500 when creating test data from about 3:50 PM, and was working again by 5:13 PM the same day.

## Deploy

- Railway: builds `backend/Dockerfile`. Needs Postgres and `DATABASE_URL`, `EVAL_ENCRYPTION_KEY`, `ENABLE_EVAL_HOOKS=true`, `TMS_API_KEY`, `GEMINI_API_KEY`, `OPS_PASSWORD`, `DEMO_PASSWORD`. **One process only.**
- Vercel: project root `frontend/`, `BACKEND_URL` set to the Railway address (the console and the eval endpoints both use it), and `DEMO_PASSWORD` the same as on Railway to show **Try the demo**.

## Known limits

- The readers are lists of words. A new way of saying something can be missed or misread. This is why a "yes" is asked before every write.
- Masking can miss a name or place typed with no capital letter or hint near it, and some numbers written in words. Details are in [docs/decisions.md](docs/decisions.md).
- Chat messages are stored as typed, so an address a customer types is in our database and on the ops screen.
- Gemini is on the free tier until the key is moved to a paid project. Until then only sandbox and sample messages should go to it.
- One server process. A second one would break the 30-a-minute limit.
- No WhatsApp, so nothing is really "sent" to a phone.
- "Rescue agreed" means a delivery is booked, not that the parcel arrived.
- Slot hours (morning to 12:00, afternoon to 16:00, evening to 20:00) are our assumption.
- We do not know how long the TMS remembers an Idempotency-Key.
