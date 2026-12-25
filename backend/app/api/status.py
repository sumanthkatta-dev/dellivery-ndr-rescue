"""Plain words for the ops screen, worked out from the chat row and its TMS writes."""

from datetime import date

from app.agent.templates import phrase

UNFINISHED = ("pending", "unknown", "not_sent")
REFUSED = ("rejected", "mismatch")
WHAT = {"reattempt": "the delivery booking", "address_update": "the address change",
        "prepaid": "the switch to online payment", "rto": "the return", "opt_out": "the opt-out"}


def _booking(write, payload: dict) -> str:
    return f"{phrase(date.fromisoformat(payload['date']), 'en')}, {payload['slot']}"


def _split(writes: list) -> tuple:
    """(the standing booking or return, the newest decision's writes, the opt-out write).

    writes: oldest first, each a dict with action, status, decision_number and payload.
    """
    changes = [w for w in writes if w["action"] != "opt_out"]
    booked = next((w for w in reversed(changes) if w["action"] in ("reattempt", "rto")
                   and w["status"] == "confirmed"), None)
    newest = max((w["decision_number"] for w in changes), default=None)
    opt_out = next((w for w in writes if w["action"] == "opt_out"), None)
    return booked, [w for w in changes if w["decision_number"] == newest], opt_out


def outcome(opted_out: bool, writes: list) -> str:
    """One line: where this shipment stands."""
    booked, latest, opt_out = _split(writes)
    if opted_out:
        saved = opt_out and opt_out["status"] == "confirmed"
        return "Opted out" if saved else "Opted out. Not yet saved in the TMS"
    waiting = [w for w in latest if w["status"] in UNFINISHED]
    refused = [w for w in latest if w["status"] in REFUSED]
    if booked:
        line = ("Return saved in TMS" if booked["action"] == "rto"
                else f"Booked for {_booking(booked, booked['payload'])}. Saved in TMS")
        if waiting:
            line += ". A newer change is not saved yet"
        elif refused:
            line += ". A newer change was refused"
        return line
    for w in waiting:
        if w["action"] == "reattempt":
            return f"Booking for {_booking(w, w['payload'])} not yet confirmed by the TMS"
        if w["action"] == "rto":
            return "Return not yet confirmed by the TMS"
    if waiting:
        return "A change is not yet confirmed by the TMS. Nothing booked yet"
    if refused:
        return "Nothing booked. The TMS refused the last change"
    for w in latest:
        if w["status"] == "confirmed" and w["action"] == "address_update":
            return "Address change saved in TMS. Nothing booked yet"
        if w["status"] == "confirmed" and w["action"] == "prepaid":
            return "Switched to online payment in TMS. Nothing booked yet"
    return "Nothing booked yet"


def why(chat, writes: list) -> str:
    """For a chat that needs attention: what happened and what to do next.

    chat: a row with state, ops_label, owner, taken_over_by, opted_out_at and idle.
    """
    booked, latest, opt_out = _split(writes)
    label = chat["ops_label"] or ""
    call = " Call or reply. The phone number is in the TMS."
    refused = next((w for w in latest + ([opt_out] if opt_out else []) if w["status"] in REFUSED), None)
    if refused:
        return f"The TMS refused {WHAT[refused['action']]}. Check the details.{call}"
    if chat["opted_out_at"]:
        if not opt_out or opt_out["status"] != "confirmed":
            return ("The customer said STOP but the TMS does not have it yet. "
                    "Add the opt-out in the TMS.")
        return ("The customer said STOP before confirming a choice. Nothing was changed for it. "
                "Do not message them.")
    if any(w["status"] in UNFINISHED for w in latest):
        return "A change is not confirmed by the TMS yet. It is being retried: check again shortly."
    if chat["owner"] == "human":
        if chat["idle"]:
            return (f"{chat['taken_over_by']} took over and has done nothing for 30 minutes. "
                    "Reply, or return the chat to the agent.")
        return f"{chat['taken_over_by']} is handling this. Reply, or mark it as done."
    nothing = "" if booked else " and nothing is booked"
    if label == "Fixed, needs a slot":
        return f"The fix is saved but no delivery is booked. Agree a day with the customer.{call}"
    if label == "Closed politely":
        return (f"Customer was upset{nothing}."
                + (" Check the booking is still wanted." if booked else "") + call)
    if label == "Customer says it was delivered":
        return f"The customer says they already have it. Check with the courier.{call}"
    if label == "Product reported damaged":
        return f"The customer says the product is damaged. Check it with the seller.{call}"
    if label == "Rudeness reported":
        return f"The customer says someone was rude. Raise it with the courier.{call}"
    if label == "Customer disputes the reason":
        return f"The customer disputes why the delivery failed{nothing}. Check with the courier.{call}"
    if label == "No reply":
        return f"No reply after a reminder{nothing}.{call}"
    if label == "Asked for a person":
        return f"Customer asked for a person{nothing}.{call}"
    return f"The agent could not finish this{nothing}.{call}"
