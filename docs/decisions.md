# Decisions log

| Date | What happened | What we chose | Why |
|---|---|---|---|
| 22 Dec 2026 | The local Git author name did not match the repo's first commit. | Set name and email for this repo only. Global settings unchanged. | Commits show the right author. |
| 22 Dec 2026 | The repo is public and the discovery note names the client. | Publish it. | The client is fictional (hackathon brief) and the rules require a public repo. |
| 22 Dec 2026 | We had not seen how the TMS really behaves. | Test the sandbox before building the app. | Design on observed behaviour. |
| 22 Dec 2026 | The probe made 25 requests in one 60-second window; our limit was "under 25". Back-to-back runs skipped the wait. | Each run now waits before its first request. | Stay under the limit. The fix has not been rerun. |
| 22 Dec 2026 | The probe log did not hide the street address inside `ADDRESS_UPDATED` timeline text. Only a made-up test address was logged. | Redact that text. | Private data must not reach logs. |
| 22 Dec 2026 | The TMS probe showed that address and prepaid writes do not schedule a delivery, and the NDR stays open. | After such a write succeeds, the agent asks when to deliver. It books a re-attempt only if the customer gives a slot and confirms it, never automatically. | The writes alone leave no delivery booked. |
| 22 Dec 2026 | An address or prepaid write can succeed while the customer gives no delivery slot. | One reminder, then `needs_ops` with the label "Fixed, needs a slot". Not counted as rescued: a shipment is rescued only when the TMS shows a `next_attempt`. | The fix is saved but no delivery is booked. |
| 22 Dec 2026 | Asking for a slot adds a turn that the sample chats do not have. | Ask in the same reply that confirms the saved fix. The question never delays or blocks that write. | If the chat ends there, only one write exists, which matches the samples. |
| 22 Dec 2026 | The backend host was not chosen. | Railway, with one server process. | The rate limiter lives in memory, so there must be only one process. |
| 22 Dec 2026 | "unknown" could not tell a request that never left from one that may have been saved. | A separate `not_sent` result for when nothing left our server. | Only a sent request can leave doubt. |
| 22 Dec 2026 | One hanging request could use the whole time limit. | 5 seconds per attempt, inside a 20 second total that is a setting and can be overridden per call. | Leaves time to retry. |
| 22 Dec 2026 | A retry can be refused (409 or 422) although an earlier, unanswered attempt was saved. | Read the shipment before reporting, and do not retry the refusal. | Never report failure for a change that was saved. |
| 22 Dec 2026 | The client trusted any clean first 2xx reply without looking at its contents. | Check that the reply shows what we asked for; if not, or it cannot be read, read the shipment. No extra read when it matches. | A 200 alone does not prove the right thing was saved. |
| 22 Dec 2026 | If every attempt gets a 429 until time runs out, the write was probably not saved. | Keep the result `unknown`. | A request left our server, and `not_sent` is only for when none did. |
| 23 Dec 2026 | A second eval chat on one AWB would restart at decision 1 and could reuse an old Idempotency-Key. | One chat per TMS key and AWB, and the chat ID is part of the key. | The TMS replays an old key and ignores the new choice. |
| 23 Dec 2026 | A write resumed after a restart could get 409 or 422 although the first attempt had been saved. The client only checked within one call. | The client takes `maybe_sent_before` and reads the shipment before reporting failure. | Never report failure for a change that was saved. |
| 23 Dec 2026 | Slot hours were not defined anywhere. | Same-day morning closes at 12:00, afternoon at 16:00, evening at 20:00 IST. Our assumption, to confirm with Dellivery. | "No slots already past" needs a cut-off. |
| 23 Dec 2026 | Deleting the TMS key as soon as a chat ends would block a day change after booking. | Delete it 24 hours after the last message, once no write is pending. | The customer may still change their mind. |
| 23 Dec 2026 | A test showed the English reader took "is that right?" as a yes. | A message with a question mark is never a yes. | A wrong yes books a delivery. |
| 23 Dec 2026 | In review, replies like "Yes, that's right" and "yes, tomorrow evening" did not book. | A yes may repeat the same day and slot and use harmless words. Anything that differs is a change. | Customers agree in more than one word. |
| 23 Dec 2026 | In review, a resumed write that was `not_sent` could be marked rejected without reading the shipment. | The worker reads the shipment before accepting a 409 or 422 on any write it resumes. | Never report failure without looking. |
