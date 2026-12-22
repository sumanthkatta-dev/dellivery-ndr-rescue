# Discovery note: Dellivery NDR rescue pilot

**Sumanth Katta, 22 Dec 2026.** Sources: client brief, kick-off call, 2,000 sample NDR events, 300 sample conversations

## Problem

About 18% of cash-on-delivery shipments fail on the first attempt. A 40-person desk calls these customers from a spreadsheet and reaches about 35% of them, usually after the courier has marked the parcel for return. Each return costs the brand ₹150 to ₹200, and brands are leaving over it.

The main problem is speed and reach: many failures can be fixed if someone reaches the customer in time.

## Users

- **Customer:** a quick fix in their own language, and no spam
- **NDR desk (Fatima):** only the chats that need a person, with full history
- **Ops head (Ritu):** rescues, resolve time and cost per rescue
- **TMS team (Karan) and couriers:** no duplicate bookings, rate limit respected

## Process today and in the pilot

- **Today:** delivery fails → desk calls from a spreadsheet → often too late → return
- **Pilot:** delivery fails → agent messages the customer → customer confirms a fix → TMS updated → desk handles exceptions

## What the sample data shows

- Failure reasons: not reachable 38%, address issue 23%, future delivery 14%, refused 13%, cash not ready 12%.
- 31% of customers have no preferred language recorded, and Hinglish is never listed, so the agent must follow the language of the reply.
- 51% of events are already on the second attempt, so time is short.

## Success metrics

| Metric | Today | Target |
|---|---|---|
| RTO rate on pilot brands | 31% | Below 24% |
| Re-attempt success | Not given | Above 70% |
| Median time to resolve | Not given | Under 2 hours |
| First message after failure | Not given | Within 30 minutes |
| Cost per rescued shipment | Not given | Under ₹10 |
| Duplicate re-attempts | Has happened with a past vendor | Zero |

A shipment counts as **rescued** when the customer confirms a fix and the TMS shows a new delivery booked. A confirmed return counts as resolved, not rescued. Real success is a completed delivery, which the pilot must check against courier results.

## In scope

- Read NDRs from the TMS and start a chat for each failure reason, in English, Hindi, Hinglish or Tamil
- Four fixes: new slot, corrected address, switch to prepaid, confirmed return
- Pincode check, and customer confirmation before any fix is written to the TMS
- One reminder, then handover to the desk; immediate opt-out on STOP
- Ops console with chat history, shipment timeline, human takeover and metrics

## Out of scope for five days

- **Live WhatsApp:** needs business approval, so we use a WhatsApp-style web chat.
- **Voice calls:** chat must be reliable first.
- **Refunds, discounts, free delivery:** the client does not allow them.

## Risks

- **A retry books twice:** save each write before sending, and reuse its idempotency key on every retry.
- **TMS is slow or down:** limited retries, a queue of pending writes, and no "done" message until confirmed.
- **Private data reaches an AI provider:** mask phone numbers and addresses first; read addresses with our own code.
- **Agent promises too much:** replies come from approved templates.
- **Agent misreads the customer:** confirm every fix first; send unclear chats to the desk.
- **Message sent after STOP:** block on our side first, then update the TMS.

## Questions for Dellivery

1. **How is the 31% RTO rate measured?** It is higher than the 18% first-attempt failure rate, so the two must use different bases or brands. We need one definition before the pilot.
2. Does an address or prepaid update also schedule a new attempt, or is that a separate step?
3. How soon after a failed attempt is a parcel marked for return?
4. At what hours may we message customers, and can we get final delivery results?
