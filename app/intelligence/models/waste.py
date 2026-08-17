from __future__ import annotations

from app.intelligence.artifacts import load_model, vector_from
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _fallback(values: dict) -> float:
    exp7 = float(values.get("expiring_7d") or 0)
    available = max(float(values.get("available_units") or 0), 1.0)
    demand = max(float(values.get("demand_ma_7") or 0), 0.1)
    hist = float(values.get("historical_expiry_rate") or 0)
    age = float(values.get("avg_inventory_age") or 0)
    unused = max(0.0, exp7 - demand)
    return _clip01(0.45 * (exp7 / available) + 0.25 * hist + 0.15 * (unused / available) + 0.002 * age)


def predict_wastage_probability(values: dict) -> float:
    model = load_model("waste")
    if model is None:
        return _fallback(values)
    if hasattr(model, "predict_proba"):
        return float(model.predict_proba([vector_from(values, MODEL_FEATURE_KEYS)])[0][1])
    return _clip01(float(model.predict([vector_from(values, MODEL_FEATURE_KEYS)])[0]))
