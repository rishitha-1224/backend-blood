from __future__ import annotations

from app.intelligence.artifacts import load_model, vector_from
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS


def _fallback(values: dict) -> float:
    donations = float(values.get("demand_ma_7") or 0) * 0.4
    available = float(values.get("available_units") or 0)
    return max(0.0, 0.6 * available + 0.4 * donations)


def predict_incoming_supply(values: dict) -> float:
    model = load_model("supply")
    if model is None:
        return _fallback(values)
    return max(0.0, float(model.predict([vector_from(values, MODEL_FEATURE_KEYS)])[0]))
