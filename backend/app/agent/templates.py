"""Every sentence the agent can send. Each has two wordings so a chat does not repeat itself."""

TEXTS = {
    "opening": ("Hi, we could not deliver your order {awb}. If you still want it, which day and "
                "slot (morning, afternoon or evening) suits you?",),
    "opening_CUSTOMER_NOT_REACHABLE": (
        "Hi, we could not reach you to deliver your order {awb}. Do you still want it? If so, "
        "which day and slot (morning, afternoon or evening) suits you?",),
    "opening_FUTURE_DELIVERY_REQUESTED": (
        "Hi, you asked for your order {awb} to come later. Which day and slot (morning, "
        "afternoon or evening) suits you?",),
    "opening_ADDRESS_ISSUE": (
        "Hi, we could not deliver your order {awb} because of the address. Please send your "
        "house or flat number, a landmark and the 6-digit pincode.",),
    "opening_COD_NOT_READY": (
        "Hi, your order {awb} could not be delivered as the cash was not ready. Would you like "
        "to pay online, or choose a new day and slot?",),
    "opening_CUSTOMER_REFUSED": (
        "Hi, your order {awb} was not accepted. Do you still want it, or should we return it?",),
    "ask_pay_or_slot": ("Would you like to pay online, or choose a new day and slot?",
                        "Shall we switch you to online payment, or book a new day and slot?"),
    "ask_want_or_return": ("Do you still want the order, or should we return it?",
                           "Should we deliver it, or send it back? Tell me which."),
    "ask_address": ("Please send your {missing}.", "I still need your {missing}."),
    "short_pincode": ("A pincode has 6 digits. Please send it again.",
                      "That pincode is too short. Please send all 6 digits."),
    "unserved_pincode": ("Sorry, we do not deliver to that pincode. Please send another one.",
                         "That pincode is outside our delivery area. Do you have another?"),
    "unchecked_pincode": ("I could not check that pincode just now. Please send it again shortly.",
                          "The pincode check is not answering. Please send the pincode again."),
    "confirm_address": ("I will change your address to: {address}. Is that right?",
                        "New address: {address}. Shall I save it?"),
    "confirm_address_day": (
        "I will change your address to: {address}, and deliver on {day}, {slot}. Is that right?",
        "New address: {address}. Delivery: {day}, {slot}. Shall I save both?"),
    "confirm_prepaid": ("I will switch you to online payment and send a link. Is that right?",
                        "Shall I change this order to online payment?"),
    "confirm_prepaid_day": (
        "I will switch you to online payment and deliver on {day}, {slot}. Is that right?",
        "Online payment, with delivery on {day}, {slot}. Shall I save both?"),
    "confirm_rto": ("We will return your order and not deliver it. Is that right?",
                    "Just to check: you want the order returned?"),
    "returned": ("Done. Your order will be returned.", "Your order is marked for return."),
    "address_saved": ("Your address is updated.", "I have saved your new address."),
    "prepaid_saved": ("You are switched to online payment. The link is on its way.",
                      "Online payment is set. You will get the payment link."),
    "need_slot": ("{saved} Which day and slot suits you?",
                  "{saved} When should we deliver: which day and slot?"),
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
        "the order?"),
    "no_discount_note": ("I cannot offer a discount or refund.",
                         "A discount or refund is not something I can give."),
    "off_topic": ("I can only help with this delivery.", "Let us stick to your delivery."),
    "ask_both": ("Which day and slot (morning, afternoon or evening) suits you?",
                 "Tell me a day and a slot: morning, afternoon or evening."),
    "ask_day": ("Got it, {slot}. Which day? You can pick {days}.",
                "Sure, {slot}. Which of these days: {days}?"),
    "ask_slot": ("Got it, {day}. Which slot: {slots}?",
                 "Okay, {day}. Would you like {slots}?"),
    "bad_day": ("Sorry, I cannot book that day. You can pick {days}.",
                "That day is not available. Please choose from {days}."),
    "bad_slot": ("Sorry, that slot has passed for {day}. Still open: {slots}.",
                 "It is too late for that slot on {day}. Please pick {slots}, or another day."),
    "confirm": ("{day}, {slot}. Is that right?",
                "Just to check: {day} in the {slot}. Shall I book it?"),
    "yes_or_no": ("Please reply yes or no: {day}, {slot}?",
                  "Should I book {day}, {slot}? Yes or no is fine."),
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


def render(name: str, already_sent: set[str], **values) -> str:
    """The first wording not yet used in this chat (the first one again if all were)."""
    options = [text.format(**values) for text in TEXTS[name]]
    return next((text for text in options if text not in already_sent), options[0])
