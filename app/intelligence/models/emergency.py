from __future__ import annotations

from app.intelligence.artifacts import load_model, vector_from
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _sigmoid(x: float) -> float:
    import math

    x = max(-20.0, min(20.0, x))
    return 1.0 / (1.0 + math.exp(-x))


def predict_fulfilment_probability(values: dict) -> float:
    model = load_model("emergency")
    local = float(values.get("available_units") or 0)
    nearby = float(values.get("compatible_inventory_nearby") or 0)
    requested = max(float(values.get("requested_quantity") or values.get("demand_ma_7") or 1.0), 1.0)
    hours = float(values.get("hours_until_required") or 24.0)
    travel = float(values.get("tx_travel_time_min") or 30.0)
    if model is not None and hasattr(model, "predict_proba"):
        return float(model.predict_proba([vector_from(values, MODEL_FEATURE_KEYS)])[0][1])
    cover = (local + nearby) / requested
    time_ok = 1.0 if travel < hours * 60 else max(0.1, (hours * 60) / max(travel, 1))
    return _clip01(0.7 * min(1.0, cover) + 0.3 * time_ok)


def predict_surge_probability(values: dict) -> float:
    freq = float(values.get("emergency_request_frequency") or 0)
    vol = float(values.get("demand_volatility") or 0)
    growth = float(values.get("demand_growth_rate") or 0)
    return _clip01(0.4 * freq + 0.02 * vol + 0.4 * max(0.0, growth))
