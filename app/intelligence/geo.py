"""Haversine helpers and assumed road speed (no live traffic APIs)."""
from __future__ import annotations

import math
from datetime import date

ASSUMED_SPEED_KMH = 40.0
WEEKEND_TRAFFIC_MULT = 0.85
HOLIDAY_TRAFFIC_MULT = 0.75


def haversine_km(lat1: float | None, lon1: float | None, lat2: float | None, lon2: float | None) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return 999.0
    r = 6371.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = math.radians(float(lat2) - float(lat1))
    dlmb = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(distance_km: float, on_date: date | None = None, is_holiday: bool = False) -> float:
    speed = ASSUMED_SPEED_KMH
    mult = 1.0
    if on_date is not None and on_date.weekday() >= 5:
        mult *= WEEKEND_TRAFFIC_MULT
    if is_holiday:
        mult *= HOLIDAY_TRAFFIC_MULT
    effective = max(10.0, speed * mult)
    return (distance_km / effective) * 60.0
