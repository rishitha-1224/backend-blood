from __future__ import annotations

import math

from app.intelligence.artifacts import load_model, vector_from
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS


def _fallback(values: dict) -> float:
    ma7 = float(values.get("demand_ma_7") or 0)
    growth = float(values.get("demand_growth_rate") or 0)
    weekend = float(values.get("weekend_demand") or ma7)
    return max(0.0, ma7 * (1.0 + 0.25 * growth) * 7.0 * 0.15 + 0.2 * weekend)


def predict_demand_7d(values: dict) -> float:
    model = load_model("demand")
    if model is None:
        return _fallback(values)
    x = [vector_from(values, MODEL_FEATURE_KEYS)]
    pred = float(model.predict(x)[0])
    return max(0.0, pred)
