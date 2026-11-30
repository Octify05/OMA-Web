from datetime import date

from services.expiry_service import ExpiryStatus, expiry_status, parse_expiry

TODAY = date(2026, 11, 25)


def test_month_year_is_end_of_month():
    assert parse_expiry("EXP 03/2027") == date(2027, 3, 31)
    assert parse_expiry("ED: 02-2028") == date(2028, 2, 29)


def test_full_date_and_named_month():
    assert parse_expiry("EXP 15-03-2027") == date(2027, 3, 15)
    assert parse_expiry("Exp. Mar 2027") == date(2027, 3, 31)
    assert parse_expiry("EXP: Des 2026") == date(2026, 12, 31)


def test_missing_or_garbage_is_unknown_never_valid():
    assert parse_expiry("") is None
    assert parse_expiry("no date here") is None
    assert expiry_status(None, TODAY).status is ExpiryStatus.UNKNOWN


def test_status_uses_supplied_today():
    assert expiry_status(date(2026, 11, 24), TODAY).status is ExpiryStatus.EXPIRED
    assert expiry_status(date(2026, 11, 25), TODAY).status is ExpiryStatus.EXPIRING_SOON
    assert expiry_status(date(2028, 1, 1), TODAY).status is ExpiryStatus.VALID
