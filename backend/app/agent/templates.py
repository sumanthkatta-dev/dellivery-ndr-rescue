"""Every sentence the agent can send. Each has two wordings so a chat does not repeat itself."""

TEXTS = {
    "opening": ("Hi, we could not deliver your order {awb}. If you still want it, which day and "
                "slot (morning, afternoon or evening) suits you?",),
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
