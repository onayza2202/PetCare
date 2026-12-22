import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def required(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A value is required.")
    return value.strip()


def contact(value):
    value = required(value)
    if not re.fullmatch(r"\+?[0-9]{7,15}", value):
        raise ValueError("Enter 7–15 digits, optionally prefixed with +.")
    return value


def email(value):
    value = required(value)
    if not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", value):
        raise ValueError("Enter a valid email address.")
    return value


def day(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use a date in YYYY-MM-DD format.")
    return date.fromisoformat(value)


def clock(value):
    if not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Use a time in HH:MM format.")
    return time.fromisoformat(value)


def whole(value):
    if not re.fullmatch(r"[0-9]{1,9}", str(value)):
        raise ValueError("Enter a whole number using up to nine digits.")
    return int(value)


def money(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise ValueError("Enter a finite, non-negative amount.")
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Enter a valid monetary amount.") from exc


def unique(key, keys):
    if key in keys:
        raise ValueError(f"{key} already exists.")
    return key


def existing(key, records, label):
    key = required(key).casefold()
    for record in records:
        if record.id.casefold() == key:
            return record
    raise ValueError(f"{label} {key.upper()} was not found.")


def menu(value, choices):
    number = whole(value)
    if number not in choices:
        raise ValueError("Select a listed option.")
    return number


def overlaps(start, end, other_start, other_end):
    return start < other_end and end > other_start


def moment(date_text, time_text):
    return datetime.combine(day(date_text), clock(time_text))


def date_range(start="", end=""):
    if start:
        day(start)
    if end:
        day(end)
    if start and end and start > end:
        raise ValueError("Start date must be on or before end date.")
    return start, end
