"""Rule-based factor attributions so reports explain WHY, not only a score."""
from __future__ import annotations


def shortage_factors(values: dict, predicted_demand: float, shortage_p: float) -> list[dict]:
    available = float(values.get("available_units") or 0)
    growth = float(values.get("demand_growth_rate") or 0)
    emergency = float(values.get("emergency_request_frequency") or 0)
    donations_proxy = float(values.get("regional_supply_growth") or 0)
    donor = float(values.get("donor_density") or 0)
    gap = predicted_demand - available
    raw = [
        ("predicted demand vs stock", max(0.0, gap) * 2.0, f"{'+' if gap > 0 else ''}{round(100 * gap / max(predicted_demand, 1), 0):.0f}% predicted demand gap"),
        ("demand growth", max(0.0, growth) * 40.0, f"{growth * 100:+.0f}% demand growth rate"),
        ("low current inventory", max(0.0, 8.0 - available) * 2.5, "low current inventory"),
        ("emergency request frequency", emergency * 25.0, f"{emergency * 100:.0f}% emergency request share"),
        ("slow incoming supply", max(0.0, -donations_proxy) * 20.0, "slow incoming supply"),
        ("donor availability", -min(donor, 5.0) * 1.0, "expected donor availability"),
    ]
    total = sum(abs(w) for _, w, _ in raw) or 1.0
    scaled = []
    for label, weight, text in raw:
        pct = round(100 * weight / total)
        if pct == 0:
            continue
        scaled.append({"label": label, "contribution_pct": pct, "detail": text})
    scaled.sort(key=lambda x: -abs(x["contribution_pct"]))
    return scaled[:6]


def wastage_factors(values: dict) -> list[dict]:
    exp7 = float(values.get("expiring_7d") or 0)
    hist = float(values.get("historical_expiry_rate") or 0)
    age = float(values.get("avg_inventory_age") or 0)
    demand = float(values.get("demand_ma_7") or 0)
    return [
        {"label": "units near expiry", "contribution_pct": min(50, int(exp7 * 8)), "detail": f"{int(exp7)} units expire within 7 days"},
        {"label": "historical outdate rate", "contribution_pct": int(hist * 40), "detail": f"{hist * 100:.0f}% historical expiry rate"},
        {"label": "inventory age", "contribution_pct": min(20, int(age / 3)), "detail": f"average inventory age {age:.0f} days"},
        {"label": "consumption rate", "contribution_pct": int(max(0, 15 - demand)), "detail": f"7-day demand MA {demand:.1f}"},
    ]
