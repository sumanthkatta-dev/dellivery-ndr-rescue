"""Which delivery days and slots are allowed. All in Indian time."""

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
SLOTS = ("morning", "afternoon", "evening")
CLOSES_AT = {"morning": 12, "afternoon": 16, "evening": 20}  # same-day cut-off hour
DAYS_AHEAD = 3
SUNDAY = 6


def now_ist() -> datetime:
    return datetime.now(IST)


def open_slots(day: date, now: datetime) -> list[str]:
    """Slots that can still be booked on this day. Empty if the day is not allowed."""
    if not 0 <= (day - now.date()).days <= DAYS_AHEAD or day.weekday() == SUNDAY:
        return []
    if day == now.date():
        return [slot for slot in SLOTS if now.hour < CLOSES_AT[slot]]
    return list(SLOTS)


def open_days(now: datetime) -> list[date]:
    days = (now.date() + timedelta(days=n) for n in range(DAYS_AHEAD + 1))
    return [day for day in days if open_slots(day, now)]


def show(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"  # Thu 24 Dec
