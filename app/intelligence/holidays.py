"""Static holiday calendar used for demand/traffic features (no external API)."""
from __future__ import annotations

from datetime import date


# Recurring month-day pairs plus a few fixed dates used in synthetic/demo years.
_MONTH_DAYS = {
    (1, 1),
    (1, 26),
    (3, 8),
    (5, 1),
    (8, 15),
    (10, 2),
    (12, 25),
    (12, 26),
}


def is_holiday(d: date) -> bool:
    return (d.month, d.day) in _MONTH_DAYS
