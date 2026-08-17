"""P(respond | already eligible). Never predicts or overrides medical eligibility."""
from __future__ import annotations

from app.intelligence.artifacts import load_model, vector_from

DONOR_KEYS = [
    "donation_history_count",
    "last_donation_days",
    "donation_frequency",
    "historical_response_rate",
    "appointment_attendance_rate",
    "cancellation_rate",
    "distance_to_center",
    "inactivity_days",
    "emergency_response_history",
]


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _fallback(values: dict) -> float:
    hist = float(values.get("historical_response_rate") or 0.5)
    attend = float(values.get("appointment_attendance_rate") or 0.5)
    cancel = float(values.get("cancellation_rate") or 0.2)
    dist = float(values.get("distance_to_center") or 10.0)
    last = float(values.get("last_donation_days") or 120)
    recency = 1.0 if last >= 90 else max(0.0, last / 90.0)
    dist_pen = max(0.2, 1.0 - dist / 80.0)
    return _clip01(0.35 * hist + 0.25 * attend + 0.2 * recency + 0.2 * dist_pen - 0.3 * cancel)


def predict_response_probability(values: dict) -> float:
    model = load_model("donor_response")
    if model is None:
        return _fallback(values)
    if hasattr(model, "predict_proba"):
        return float(model.predict_proba([vector_from(values, DONOR_KEYS)])[0][1])
    return _clip01(float(model.predict([vector_from(values, DONOR_KEYS)])[0]))
