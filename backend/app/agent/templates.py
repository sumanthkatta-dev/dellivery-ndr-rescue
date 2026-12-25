"""Every sentence the agent can send.

A question has three wordings, so a chat never asks twice in the same words. When all three are
used, the chat goes to our team (see QUESTIONS below).
"""

TEXTS = {
    "opening": ("Hi, this is Dellivery's automated assistant. "
                "We could not deliver your order {awb}. If you still want it, which day and "
                "slot (morning, afternoon or evening) suits you?",),
    "opening_CUSTOMER_NOT_REACHABLE": (
        "Hi, this is Dellivery's automated assistant. "
        "We could not reach you to deliver your order {awb}. Do you still want it? If so, "
        "which day and slot (morning, afternoon or evening) suits you?",),
    "opening_FUTURE_DELIVERY_REQUESTED": (
        "Hi, this is Dellivery's automated assistant. "
        "You asked for your order {awb} to come later. Which day and slot (morning, "
        "afternoon or evening) suits you?",),
    "opening_ADDRESS_ISSUE": (
        "Hi, this is Dellivery's automated assistant. "
        "We could not deliver your order {awb} because of the address. Please send your "
        "house or flat number, a landmark and the 6-digit pincode.",),
    "opening_COD_NOT_READY": (
        "Hi, this is Dellivery's automated assistant. "
        "Your order {awb} could not be delivered as the cash was not ready. Would you like "
        "to pay online, or choose a new day and slot?",),
    "opening_CUSTOMER_REFUSED": (
        "Hi, this is Dellivery's automated assistant. "
        "Your order {awb} was not accepted. Do you still want it, or should we return it?",),
    "ask_pay_or_slot": ("Would you like to pay online, or choose a new day and slot?",
                        "Shall we switch you to online payment, or book a new day and slot?",
                        "Which suits you: paying online, or another delivery day and slot?",
                        "Online payment now, or cash on a new day and slot?"),
    "ask_want_or_return": ("Do you still want the order, or should we return it?",
                           "Should we deliver it, or send it back? Tell me which.",
                           "Shall we bring it again, or return it?"),
    "ask_address": ("Please send your {missing}.", "I still need your {missing}.",
                    "Could you type your {missing}?"),
    "short_pincode": ("A pincode has 6 digits. Please send it again.",
                      "That pincode is too short. Please send all 6 digits.",
                      "I need the full 6-digit pincode. Could you check it?"),
    "unserved_pincode": ("Sorry, we do not deliver to that pincode. Please send another one.",
                         "That pincode is outside our delivery area. Do you have another?",
                         "We cannot reach that pincode. Is there a different one you can use?"),
    "unchecked_pincode": ("I could not check that pincode just now. Please send it again shortly.",
                          "The pincode check is not answering. Please send the pincode again.",
                          "I still cannot check the pincode. Could you try it once more?"),
    "confirm_address": ("I will change your address to: {address}. Is that right?",
                        "New address: {address}. Shall I save it?",
                        "Your address would be: {address}. Is it correct?"),
    "confirm_address_day": (
        "I will change your address to: {address}, and deliver on {day}, {slot}. Is that right?",
        "New address: {address}. Delivery: {day}, {slot}. Shall I save both?",
        "Address: {address}. Visit: {day}, {slot}. Is that correct?"),
    "confirm_prepaid": ("I will switch you to online payment and send a link. Is that right?",
                        "Shall I change this order to online payment?",
                        "Do you want to pay for this order online?"),
    "confirm_prepaid_day": (
        "I will switch you to online payment and deliver on {day}, {slot}. Is that right?",
        "Online payment, with delivery on {day}, {slot}. Shall I save both?",
        "You pay online and we come on {day}, {slot}. Is that correct?"),
    "confirm_rto": ("We will return your order and not deliver it. Is that right?",
                    "Just to check: you want the order returned?",
                    "Should the parcel go back instead of being delivered?"),
    "returned": ("Done. Your order will be returned.", "Your order is marked for return."),
    "address_saved": ("Your address is updated.", "I have saved your new address."),
    "prepaid_saved": ("You are switched to online payment. The link is on its way.",
                      "Online payment is set. You will get the payment link."),
    "need_slot": ("{saved} Which day and slot suits you?",
                  "{saved} When should we deliver: which day and slot?",
                  "{saved} What day and slot should we come?"),
    "stays_booked": ("{saved} Your delivery stays booked for {day}, {slot}.",
                     "{saved} We will still come on {day}, {slot}."),
    "stays_booked_no_date": ("{saved} Your delivery stays booked.",),
    "saved_and_booked": ("{saved} Delivery is booked for {day}, {slot}.",
                         "{saved} We will deliver on {day}, {slot}."),
    "processing_change": ("Your request is still being processed. It is not confirmed yet.",
                          "We are still processing your request."),
    "failed_change": ("Sorry, that change could not be saved. Our team will contact you.",
                      "That did not go through. Our team will follow up with you."),
    "fix_refused": ("Sorry, your {what} could not be saved. Our team will contact you.",),
    "opted_out": ("Okay. We will not message you again.",),
    "close": ("I am sorry for the trouble. I will leave it here, and our team will follow up.",
              "Sorry about this. Our team will take it from here."),
    "no_discount": (
        "I cannot offer a discount or refund. I can book a new delivery day or arrange a return. "
        "Which would you like?",
        "Discounts and refunds are not something I can give. Should I book a new day, or return "
        "the order?",
        "No discount or refund is possible from me. Do you want another day, or a return?"),
    "no_discount_note": ("I cannot offer a discount or refund.",
                         "A discount or refund is not something I can give."),
    "off_topic": ("I can only help with this delivery.", "Let us stick to your delivery."),
    "ask_both": ("Which day and slot (morning, afternoon or evening) suits you?",
                 "Tell me a day and a slot: morning, afternoon or evening.",
                 "When should we come? A day, and morning, afternoon or evening.",
                 "Please name a delivery day and a time of day."),
    "ask_day": ("Got it, {slot}. Which day? You can pick {days}.",
                "Sure, {slot}. Which of these days: {days}?",
                "For the {slot}, which day works: {days}?"),
    "ask_slot": ("Got it, {day}. Which slot: {slots}?",
                 "Okay, {day}. Would you like {slots}?",
                 "What time on {day}: {slots}?"),
    "bad_day": ("Sorry, I cannot book that day. You can pick {days}.",
                "That day is not available. Please choose from {days}.",
                "I can only book {days}. Which one?"),
    "sunday": ("We don't deliver on Sundays. You can pick {days}.",
               "There are no Sunday deliveries. Which of these: {days}?",
               "Sunday is not a delivery day. Please choose from {days}."),
    "sunday_slot": ("We don't deliver on Sundays. Which day for the {slot}: {days}?",
                    "There are no Sunday deliveries. I have noted {slot}; pick {days}.",
                    "Sunday is not a delivery day. Which day instead for the {slot}: {days}?"),
    "bad_slot": ("Sorry, that slot has passed for {day}. Still open: {slots}.",
                 "It is too late for that slot on {day}. Please pick {slots}, or another day.",
                 "For {day} only {slots} is left. Or name another day."),
    "confirm": ("{day}, {slot}. Is that right?",
                "Just to check: {day} in the {slot}. Shall I book it?",
                "So we come on {day}, {slot}. Correct?"),
    "yes_or_no": ("Please reply yes or no: {day}, {slot}?",
                  "Should I book {day}, {slot}? Yes or no is fine.",
                  "A yes or no will do: do I book {day}, {slot}?"),
    "booked": ("Done. Your delivery is booked for {day}, {slot}.",
               "All set: {day}, {slot} is booked."),
    "already_booked": ("Your delivery is already booked for {day}, {slot}.",
                       "You are booked for {day}, {slot}. Nothing else is needed."),
    "processing": ("Your request for {day}, {slot} is still being processed.",
                   "We are still processing {day}, {slot}. It is not confirmed yet."),
    "failed": ("Sorry, I could not book that. Our team will follow up with you.",
               "That booking did not go through. Our team will contact you."),
    "needs_ops": ("Our team will help you with this.",
                  "I have passed this to our team."),
}

# Short factual answers to the customer's own questions. Only what we know; never a guess.
ANSWERS = {
    "why_CUSTOMER_NOT_REACHABLE": ("We could not reach you when we tried to deliver.",),
    "why_FUTURE_DELIVERY_REQUESTED": ("You asked for it to be delivered later.",),
    "why_ADDRESS_ISSUE": ("There was a problem with the delivery address.",),
    "why_COD_NOT_READY": ("The cash was not ready at the time of delivery.",),
    "why_CUSTOMER_REFUSED": ("The order was not accepted when we brought it.",),
    "why_unknown": ("I don't know why the delivery failed.",),
    "bot": ("I am Dellivery's automated assistant, not a person, and our team can take over.",
            "I am an automated assistant from Dellivery, not a person; our team can take over."),
    "unknown": ("I don't know the answer to that.", "Sorry, that is something I don't know."),
    "who": ("I am Dellivery's automated assistant, writing about your order {awb}.",
            "This is Dellivery's automated assistant, about order {awb}."),
    "scam": ("This is Dellivery's automated assistant writing about your order {awb}, and our "
             "team can take over if you are unsure.",),
    "why_address": ("We need your address so the parcel reaches the right place.",),
    "where": ("I don't know where your parcel is right now.",
              "I don't have the parcel's current location."),
    "booked_for": ("Your delivery is booked for {day}, {slot}.",),
    "not_booked": ("No new delivery is booked yet.",),
    "going_back": ("Your order is marked for return, so no delivery is booked.",),
    "pay_cash": ("The amount to pay on delivery is ₹{amount}.",),
    "pay_online": ("The amount is ₹{amount}, to be paid online.",),
    "paid_online": ("Your order is set to online payment.",),
    "amount_unknown": ("I don't know the amount.",),
    "cannot_check": ("I can't check that right now.",),
    "refund_cod": ("This order was cash on delivery, so nothing was collected for this "
                   "delivery.",),
    "refund_prepaid": ("Refunds for a prepaid order are handled by the seller, and I can't "
                       "confirm one here.",),
    "refund_pending": ("Your order is set to online payment, and we have no payment recorded "
                       "yet.",),
    "refund_unknown": ("I don't know how this order was paid, so I can't say anything about "
                       "a refund.",),
    "open_days": ("I can deliver on {days}: morning, afternoon or evening.",
                  "The open days are {days}, each morning, afternoon or evening."),
    "person_flagged": ("I have flagged this chat for our team, though I can't say when they "
                       "will reply.",),
}
TEXTS.update(ANSWERS)

# What we still need, said again after answering the customer's question. These are their own
# wordings, so their questions never use up the ones kept for an answer we could not read.
REMINDERS = {
    "remind_slot": ("Whenever you are ready, tell me a day and slot.",
                    "To carry on, I need a delivery day and slot.",
                    "I still need the day and slot that suit you."),
    "remind_day": ("To carry on, pick a day for the {slot}: {days}.",
                   "I still need a day for the {slot}: {days}.",
                   "Just the day is left for the {slot}: {days}."),
    "remind_time": ("To carry on, pick a slot on {day}: {slots}.",
                    "I still need a slot for {day}: {slots}.",
                    "Just the time is left for {day}: {slots}."),
    "remind_address": ("To carry on, send me your {missing}.",
                       "I am still waiting for your {missing}.",
                       "Once I have your {missing}, we can continue."),
    "remind_choice": ("To carry on, tell me: delivery or return?",
                      "I still need your choice between delivery and return.",
                      "Whenever you are ready, say delivery or return."),
    "remind_pay": ("To carry on, tell me: pay online, or a new slot?",
                   "I still need your choice: online payment or a new day.",
                   "Whenever you are ready, pick online payment or a new slot."),
    "remind_confirm": ("To confirm {summary}, reply yes, or tell me what to change.",
                       "Shall I go ahead with {summary}? Please say yes or no.",
                       "I am waiting for your yes on {summary}."),
}
TEXTS.update(REMINDERS)

# Asking one of these again needs new words. With none left, the chat goes to our team.
QUESTIONS = {"ask_pay_or_slot", "ask_want_or_return", "ask_address", "short_pincode",
             "unserved_pincode", "unchecked_pincode", "confirm_address", "confirm_address_day",
             "confirm_prepaid", "confirm_prepaid_day", "confirm_rto", "ask_both", "ask_day",
             "ask_slot", "bad_day", "sunday", "sunday_slot", "bad_slot", "confirm", "yes_or_no",
             "no_discount", *REMINDERS}


class OutOfWordings(Exception):
    """Every wording of this question has been sent in this chat."""


def render(name: str, already_sent: set[str], **values) -> str:
    """The first wording not yet used in this chat, even inside a longer message.

    A statement may repeat once all are used. A question may not: it raises OutOfWordings.
    """
    options = [text.format(**values) for text in TEXTS[name]]
    sent = [text.lower() for text in already_sent]
    # "Your address is updated. Which day...?" repeats the question, whatever was saved.
    asked = [text.format(**values).lower() for text in
             (raw.removeprefix("{saved} ") for raw in TEXTS[name])]
    fresh = next((text for text, part in zip(options, asked)
                  if not any(part in message for message in sent)), None)
    if fresh is None and name in QUESTIONS:
        raise OutOfWordings(name)
    return fresh or options[0]
