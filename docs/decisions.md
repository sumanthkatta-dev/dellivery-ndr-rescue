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
