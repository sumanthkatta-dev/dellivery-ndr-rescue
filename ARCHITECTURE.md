# Architecture

## 1. The parts

```mermaid
flowchart LR
  subgraph outside[Other people's services]
    TMS[(TMS: Dellivery's delivery system)]
    GEM[Gemini]
  end
  subgraph ours[Our system]
    subgraph vercel[Vercel]
      WEB[Ops console and eval pass-through, Next.js]
    end
    subgraph railway[Railway, one process]
      API[FastAPI: agent, eval and ops endpoints]
      W[Worker loop]
    end
    DB[(Postgres on Railway)]
  end
  C[Customer: eval endpoints] -- "main address" --> WEB
  C -- "or direct" --> API
  OPS[Ops person] --> WEB --> API
  API <--> DB
  W <--> DB
  API -- "day, slot, address, payment, return, opt-out" --> TMS
  W -- "retries with the same key" --> TMS
  API -- "masked text only" --> GEM
```

Vercel and Railway host our code, so they are third parties too. Chat text passes through Vercel on its way to the ops screen, with long phone numbers hidden. An eval call made to the Vercel address also passes through Vercel on its way to the backend, as typed and with its TMS key. Our code there only forwards it: it does not store or log it. A test chat is the customer side of the console, so it goes the same way as the ops screen.

**Never leaves for Gemini:** phone numbers, addresses, pincodes, AWBs, the customer's name (as far as masking can tell; see the limits in the README). Nothing goes to Gemini while an address is being typed.

**TMS keys:** stored only on our backend, encrypted, and never logged or shown. A key leaves it only to call the TMS. On the way in, it can pass through Vercel (above). A phone number is kept only as a keyed hash and its last 2 digits.

## 2. One message, step by step

1. **STOP check.** Before anything else, without waiting for other work on the chat. STOP blocks the customer on our side, then tells the TMS.
2. **One at a time.** A lock per chat keeps messages in order. If a person has taken the chat, the agent reads nothing and says nothing.
3. **Complaints** ("nobody came") are found and cut out, so they are not read as "no" or as a day.
4. **Questions** ("when will it come?") are recognised.
5. **Code reads the rest:** day, slot, yes or no, request. While an address is expected, our own address reader runs on our server.
6. **Gemini, only if code is unsure.** The text is masked first; if it cannot be made safe, it is not sent. If the two readers disagree, we ask the customer.
7. **Code decides.** Is the day within 3 days, not a Sunday, is the slot still open?
8. **Confirm.** The agent repeats the choice. Nothing is written without a yes, and a yes from Gemini alone does not count.
9. **Write.** The write is saved in Postgres first, then sent to the TMS with an Idempotency-Key.
10. **Read back.** If the reply is missing or odd, the shipment is read to see what is really there. Only then is the customer told "booked".

The reply is a fixed template in the customer's language.

## 3. Data model

| Table | Why it exists |
|---|---|
| `conversations` | One chat per TMS key and AWB: state, the choice being discussed, who owns it (agent or person), decision number, encrypted key, phone hash, labels |
| `messages` | Every message, who sent it, its English version and what was understood |
| `tms_writes` | Each write before it is sent: action, payload, Idempotency-Key, status, tries |
| `timeline_events` | What happened to a chat, for the ops screen. No addresses or numbers |
| `opt_outs` | Blocked phone hashes, so STOP covers all of a customer's orders |
| `ai_calls` | Model, tokens, cost, time and result of each AI request. Never the text |
| `pilot_orders` | Orders we message first, when they failed and when we wrote |

They are created by the numbered files in `backend/app/db/migrations/`, run at start-up.

## 4. How one booking stays one booking

- **Saved first.** The write is in the database before it leaves. A crash cannot forget it.
- **Decision number.** It goes up with each confirmed choice and is part of the key. A retry reuses the key. A new choice gets a new one, even if it matches an old one. (Without this, Thursday, Friday, Thursday would leave the courier with Friday.)
- **Read back.** A replayed or doubtful reply is checked against the shipment.
- **Worker.** A loop finishes unfinished writes with the same key, also after a restart.
- **STOP and takeover** are checked before every send attempt.

## 5. Trade-offs

| We chose | We gave up |
|---|---|
| Fixed templates for replies | Natural, free replies. A template cannot promise a discount or invent a fact |
| Code reads first, AI second | Reading unusual wording as well as a model would |
| One server process | Running two copies for safety or speed |
| Rate limiter in memory | Surviving a restart with its count, and sharing it between servers |
| A worker loop on a Postgres table | The features of a real queue |
| No WhatsApp | Reaching real customers. It needs business approval |
| People cannot book from the console | Ops can reply but must ask the customer to tell the agent, or use the TMS |
| Masking that removes too much | Sometimes one extra question |

## 6. At 10 times the volume

In the order they would break:

1. **The TMS limit of 30 calls a minute per key.** A booking takes about three calls, so about 10 new chats a minute. We would need a higher limit or webhooks instead of reading lists.
2. **One process.** Move the rate limiter and the chat locks into Postgres or Redis, then run several servers.
3. **The worker.** Run it apart from the web server, and claim rows so two workers do not send the same write.
4. **The console.** It asks for the whole list every 3 seconds and shows the newest 300. It needs paging and push updates.
5. **Old data.** Delete or move old messages on a schedule.

## 7. Week 1

**Do:** WhatsApp approval and sending; a booking button for ops; a paid Gemini project; a native speaker check of all Tamil lines; read real messages that were misunderstood and add them as tests.

**Measure, per brand:**

| Measure | Target |
|---|---|
| Duplicate bookings | Zero |
| First message after a failed attempt | Within 30 minutes |
| Reply rate, by language | Not set yet |
| Takeover rate and opt-outs | Watch for rises |
| Deliveries that really happen after a rescue | Above 70% |
| Cost per rescue | Under ₹10 |
| Median time to resolve | Under 2 hours |
| Reasons customers dispute | Raise with the courier |
