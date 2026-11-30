from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum


class ExpiryStatus(str, Enum):
    VALID = "valid"
    EXPIRING_SOON = "expiring_soon"
    EXPIRED = "expired"
    UNKNOWN = "unknown"  # missing / unreadable: never treated as valid


@dataclass(frozen=True)
class ExpiryResult:
    status: ExpiryStatus
    expiry_date: date | None
    message: str


_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
_MONTHS.update({"mei": 5, "agu": 8, "agt": 8, "okt": 10, "des": 12, "aug": 8, "oct": 10, "dec": 12})

_NUM = re.compile(r"(?:(\d{1,2})\s*[/.\- ]\s*)?(\d{1,2})\s*[/.\- ]\s*(\d{4}|\d{2})\b")
_NAMED = re.compile(r"(?:(\d{1,2})\s*)?([A-Za-z]{3,4})[a-z]*\.?\s*[/.\- ]?\s*(\d{4}|\d{2})\b")


def _year(y: str) -> int:
    return int(y) if len(y) == 4 else 2000 + int(y)


def parse_expiry(text: str) -> date | None:
    """Parse OCR text like 'EXP 03/2027', 'ED: 15-03-2027', 'Exp. Mar 2027'.
    Month-only dates resolve to the LAST day of the month (conservative-correct: a package is
    valid through its printed month). Returns None if no confident date is found."""
    if not text:
        return None
    t = text.strip()
    m = _NUM.search(t)
    if m:
        d, mo, y = m.groups()
        mo_i = int(mo)
        if 1 <= mo_i <= 12:
            yr = _year(y)
            last = calendar.monthrange(yr, mo_i)[1]
            day = int(d) if d and 1 <= int(d) <= last else last
            return date(yr, mo_i, day)
    m = _NAMED.search(t)
    if m:
        d, mon, y = m.groups()
        mo_i = _MONTHS.get(mon.lower()[:3]) or _MONTHS.get(mon.lower())
        if mo_i:
            yr = _year(y)
            last = calendar.monthrange(yr, mo_i)[1]
            day = int(d) if d and 1 <= int(d) <= last else last
            return date(yr, mo_i, day)
    return None


def expiry_status(expiry: date | None, today: date, soon_days: int = 60) -> ExpiryResult:
    """`today` must be the user's confirmed local date (no hidden clock access)."""
    if expiry is None:
        return ExpiryResult(ExpiryStatus.UNKNOWN, None,
                            "Tanggal kedaluwarsa tidak terbaca. Periksa kemasan secara langsung.")
    if expiry < today:
        return ExpiryResult(ExpiryStatus.EXPIRED, expiry,
                            "Obat sudah kedaluwarsa. Jangan digunakan; tanyakan ke apoteker cara membuangnya.")
    if (expiry - today).days <= soon_days:
        return ExpiryResult(ExpiryStatus.EXPIRING_SOON, expiry, "Obat akan segera kedaluwarsa.")
    return ExpiryResult(ExpiryStatus.VALID, expiry, "Belum melewati tanggal kedaluwarsa.")
