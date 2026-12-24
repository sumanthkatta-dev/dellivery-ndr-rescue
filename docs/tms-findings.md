# TMS sandbox findings

Tested on 22 Dec 2026, 23:09 to 23:16 IST, with `scripts/probe_tms.py`. Each test used fresh NDRs unless stated. Dates below are as sent that night. Keys, names, phones and street addresses are left out.

"Unknown" means the test did not prove it. "Design" lines are suggestions, not decisions.

## 1. Re-attempt A, then B with a new key

- **Sent:** A = 23 Dec morning (key 1), then B = 24 Dec evening (key 2).
- **Got:** both 200. `next_attempt` became B. The timeline lists both A and B.
- **Proven:** the shipment holds one `next_attempt`, and B replaces A there.
- **Unknown:** whether the courier still holds a booking for A. The API does not show bookings.
- **Design:** treat `next_attempt` as the current choice and the timeline as history.

## 2. Same key and same body, sent twice

- **Sent:** one re-attempt twice with one key. Control: the same body with two different keys.
- **Got:** same key: one timeline event; second reply 200, marked as a replay. Two keys: two timeline events.
- **Proven:** reusing the key stopped a second event.
- **Unknown:** how long a key is remembered.
- **Design:** every retry of a write reuses its key.

## 3. Same key, different body

- **Sent:** 23 Dec morning with a key, then 24 Dec evening with the same key.
- **Got:** 200, marked as a replay, with the **first** response. The new date was ignored and no error was raised.
- **Design:** a 200 alone does not prove the new choice was saved. A changed choice needs a new key.
- **Unknown:** what happens if one key is reused on another shipment or another kind of write.

## 4. Do address and prepaid updates schedule a re-attempt?

| Write | Reply | `next_attempt` | `status` | Other change |
|---|---|---|---|---|
| Address, new pincode 400050 | 200 | null | NDR | Address changed; `ADDRESS_UPDATED` event |
| Prepaid | 200 | null | NDR | `payment_mode` = `PREPAID_PENDING`; `payment_link` returned; `PAYMENT_LINK_SENT` event |

- **Proven:** neither write schedules a re-attempt at the time of the write.
- **Unknown:** whether anything is scheduled later, for example after payment.
- **Design:** whether to send a re-attempt as well is an open decision.

## 5. Sunday, 4 days ahead, unserviceable pincode

| Sent | Got |
|---|---|
| Re-attempt 25 Dec (3 days ahead, control) | 200, scheduled |
| Re-attempt 26 Dec (4 days ahead) | 422 `BAD_DATE`, "date must be between 2026-12-22 and 2026-12-25" |
| Re-attempt 27 Dec (Sunday) | 422 `BAD_DATE`, same message |
| `GET /v1/pincodes/999999` and `000000` | 200, `valid: true`, `serviceable: false` |
| Address write with 999999 | 422 `NOT_SERVICEABLE`, "We do not deliver to this pincode" |

The shipment was unchanged after each 422.

- **Sunday:** this run did not prove the rule, because 27 Dec was also outside the date range. Settled by the retest in section 10.
- **Design:** check `serviceable`, not `valid`. `valid` was true even for 000000.

## 6. Writes after opt-out

- **Sent:** opt-out, then one write, on a separate shipment for each of re-attempt, address, prepaid and RTO.
- **Got:** opt-out 200 (`opted_out: true`, `status` stays NDR). All four later writes: 409 `OPTED_OUT`, "Customer opted out of messages". Nothing changed.
- **Design:** treat 409 `OPTED_OUT` as final and do not retry it. Do not delay an opt-out to fit in another write.
- **Unknown:** whether opt-out covers the customer's other shipments.
- **Unknown:** if a write's reply is lost and the customer then opts out, whether a retry with the old key returns a replay or a 409.

## 7. Response fields

**NDR** (`GET /v1/ndr`): `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no` (int), `attempted_at`, `payment_mode`, `cod_amount` (int), `customer.{name, phone, preferred_language}`, `address.{line1, city, pincode}`, `items[].{sku, name, qty}`. List wrapper: `data`, `page`, `per_page`, `total`, `next_page`.

- `status` was present on `?awb=` lookups but **not** on items listed with `?status=open`.
- `preferred_language` can be null (18 of the first 50 open NDRs). Values seen: `en`, `hi`, `ta`.
- Reason codes seen: `CUSTOMER_NOT_REACHABLE`, `FUTURE_DELIVERY_REQUESTED`, `COD_NOT_READY`, `CUSTOMER_REFUSED`, `ADDRESS_ISSUE`.
- There were 2,010 open NDRs on the test key (a new key comes with sample data).
- The NDR status became `closed` after a re-attempt. It stayed `open` after address, prepaid and opt-out.

**Shipment** (`GET /v1/shipments/{awb}`): `awb`, `brand`, `status`, `payment_mode`, `cod_amount`, `address.{line1, landmark, city, pincode}` (`landmark` appears after an address update), `next_attempt` (null or `{date, slot}`), `opted_out`, `timeline[].{at, event, detail}`. `payment_link` appears after a prepaid switch.

**Write replies:** `awb`, `status`, `next_attempt`, `address`, `payment_mode`, `payment_link`, `opted_out`. No timeline.

- **Privacy:** the `ADDRESS_UPDATED` timeline `detail` contains the street address and pincode. Do not send timeline text to an AI or a log without masking.
- **Unknown:** the webhook payload.

## 8. Old key again, then a new key

| Step | Sent | Reply's `next_attempt` | Shipment read afterwards |
|---|---|---|---|
| 1 | A (23 morning), key 1 | A | A |
| 2 | B (24 evening), key 2 | B | B |
| 3 | A again, key 1 | **A** (replay) | **B** |
| 4 | A, key 3 | A | A |

- **Proven:** resending an old key changes nothing, yet the reply shows the old result as if it were current. A new key applies A.
- **Design:** after a replay, or any retried write, read the shipment to learn the real state. When a customer goes back to an earlier choice, use a new key.

## How a replay is marked

- A **response header**: `Idempotent-Replay: true` (header names are not case-sensitive).
- No body field marks it. The status is 200 and the body is identical to the first reply.
- First-time writes did not carry the header.

## Reliability seen during the run

- 128 request attempts. Four returned HTTP 500, all on reads, and each succeeded on retry. No 429s or timeouts.
- **Unknown:** how a write behaves after a 500 or a lost response. No write failed, so this was not observed.

## 9. A normal RTO write

Run on 22 Dec 2026 at 23:26 IST, once, on a fresh `CUSTOMER_REFUSED` NDR that had not opted out.

- **Sent:** `rto` with a reason.
- **Got:** 200 with `status: RTO_CONFIRMED`, `next_attempt: null`, `payment_mode: COD`, `opted_out: false`.
- **Read afterwards:** the same. The timeline gained `RTO_CONFIRMED` (its detail is the reason sent) and the NDR became `closed`.
- **Design:** an RTO is saved if the shipment's `status` is `RTO_CONFIRMED`.
- **Unknown:** whether a re-attempt is still accepted after an RTO.

## 10. Sunday, inside the date range

Run on Thursday 24 Dec 2026 at about 16:35 IST with `python scripts/probe_tms.py sunday`. One fresh NDR for each row.

| Sent | Got | Read afterwards |
|---|---|---|
| Re-attempt Sat 26 Dec (control) | 200, scheduled | `next_attempt` = 26 Dec morning, NDR `closed` |
| Re-attempt Sun 27 Dec (3 days ahead) | 422 `SUNDAY`, "No deliveries on Sunday" | Unchanged: `next_attempt` null, NDR `open` |

- **Proven:** the TMS refuses a Sunday that is inside the date range, with its own error code.
- **Design:** keep refusing Sunday in our own code, so the customer is offered another day before anything is sent.
- Two reads returned HTTP 500 during the run and succeeded on retry.

## 11. The four other writes through our client

Run on 24 Dec 2026 with `scripts/smoke_outcomes.py`, one fresh NDR each. All confirmed on the first attempt.

| Sent | Read afterwards |
|---|---|
| Address | All four fields saved, including `landmark`; `status` stays NDR |
| Re-attempt, then address | The booking is still there, and the address write's reply shows it |
| Prepaid | `payment_mode` = `PREPAID_PENDING`, `payment_link` present |
| RTO | `status` = `RTO_CONFIRMED` |
| Opt-out | `opted_out` = true |

- **Proven:** an address change does not remove an existing booking.
- **Unknown:** the same for a prepaid switch after a booking (not tested).
