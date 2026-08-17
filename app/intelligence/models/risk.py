from __future__ import annotations

from app.intelligence.artifacts import load_model, vector_from
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS


def _sigmoid(x: float) -> float:
    import math

    x = max(-20.0, min(20.0, x))
    return 1.0 / (1.0 + math.exp(-x))


def _fallback(values: dict) -> float:
    demand = float(values.get("demand_ma_7") or 0)
    available = float(values.get("available_units") or 0)
    growth = float(values.get("demand_growth_rate") or 0)
    stockout = float(values.get("stockout_frequency") or 0)
    emergency = float(values.get("emergency_request_frequency") or 0)
    gap = demand - available
    z = 0.35 * gap + 4.0 * growth + 3.0 * stockout + 2.0 * emergency - 0.15 * available
    return _sigmoid(z)


def predict_shortage_probability(values: dict) -> float:
    model = load_model("risk")
    if model is None:
        return _fallback(values)
    if hasattr(model, "predict_proba"):
        return float(model.predict_proba([vector_from(values, MODEL_FEATURE_KEYS)])[0][1])
    return _sigmoid(float(model.predict([vector_from(values, MODEL_FEATURE_KEYS)])[0]))
