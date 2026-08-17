from __future__ import annotations

import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor

try:
    from xgboost import XGBClassifier, XGBRegressor
    HAS_XGB = True
except Exception:
    HAS_XGB = False

from app.intelligence.artifacts import save_model
from app.intelligence.feature_catalog import MODEL_FEATURE_KEYS
from app.intelligence.models.donor_response import DONOR_KEYS


def _frame(n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    demand_ma_7 = rng.uniform(0, 40, n)
    available = rng.uniform(0, 50, n)
    growth = rng.normal(0, 0.25, n)
    exp7 = rng.integers(0, 15, n).astype(float)
    data = {}
    for k in MODEL_FEATURE_KEYS:
        data[k] = rng.uniform(0, 10, n)
    data["demand_ma_7"] = demand_ma_7
    data["demand_ma_30"] = demand_ma_7 * rng.uniform(0.7, 1.3, n)
    data["available_units"] = available
    data["demand_growth_rate"] = growth
    data["expiring_7d"] = exp7
    data["stockout_frequency"] = rng.uniform(0, 0.5, n)
    data["emergency_request_frequency"] = rng.uniform(0, 0.6, n)
    data["historical_expiry_rate"] = rng.uniform(0, 0.4, n)
    data["days_of_supply"] = available / np.maximum(demand_ma_7, 0.1)
    data["supply_demand_ratio"] = available / np.maximum(demand_ma_7 * 7, 0.1)
    return data


def _xy(data: dict[str, np.ndarray], keys: list[str]) -> np.ndarray:
    return np.column_stack([data[k] for k in keys])


def train_all(seed: int = 42) -> None:
    rng = np.random.default_rng(seed)
    n = 2500
    data = _frame(n, rng)
    X = _xy(data, MODEL_FEATURE_KEYS)

    y_demand = np.clip(
        data["demand_ma_7"] * 7 * (1 + 0.4 * data["demand_growth_rate"]) + rng.normal(0, 3, n),
        0,
        None,
    )
    y_supply = np.clip(0.5 * data["available_units"] + 0.3 * data["demand_ma_7"] + rng.normal(0, 2, n), 0, None)
    y_short = (
        (data["demand_ma_7"] * 7 > data["available_units"] * 1.2)
        | (data["stockout_frequency"] > 0.25)
        | (data["demand_growth_rate"] > 0.3)
    ).astype(int)
    y_waste = (
        (data["expiring_7d"] > data["demand_ma_7"])
        | (data["historical_expiry_rate"] > 0.2)
    ).astype(int)
    y_emerg = (
        (data["available_units"] + data["compatible_inventory_nearby"] > data["demand_ma_7"])
        & (data["tx_travel_time_min"] < 60)
    ).astype(int)

    def fit_reg(name, y):
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=seed)
        if HAS_XGB:
            model = XGBRegressor(
                n_estimators=60,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.8,
                colsample_bytree=0.8,
                n_jobs=1,
                random_state=seed,
            )
        else:
            model = GradientBoostingRegressor(
                n_estimators=60,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.8,
                random_state=seed,
            )
        model.fit(Xtr, ytr)
        save_model(name, model)
        print(f"{name} R2={model.score(Xte, yte):.3f}")

    def fit_clf(name, y):
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=seed)
        if HAS_XGB:
            model = XGBClassifier(
                n_estimators=60,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.8,
                colsample_bytree=0.8,
                n_jobs=1,
                random_state=seed,
                eval_metric="logloss",
            )
        else:
            model = GradientBoostingClassifier(
                n_estimators=60,
                max_depth=4,
                learning_rate=0.1,
                subsample=0.8,
                random_state=seed,
            )
        model.fit(Xtr, ytr)
        save_model(name, model)
        print(f"{name} acc={model.score(Xte, yte):.3f}")

    fit_reg("demand", y_demand)
    fit_reg("supply", y_supply)
    fit_clf("risk", y_short)
    fit_clf("waste", y_waste)
    fit_clf("emergency", y_emerg)

    nd = 1500
    ddata = {
        "donation_history_count": rng.integers(0, 20, nd).astype(float),
        "last_donation_days": rng.uniform(20, 400, nd),
        "donation_frequency": rng.uniform(0, 4, nd),
        "historical_response_rate": rng.uniform(0.2, 1.0, nd),
        "appointment_attendance_rate": rng.uniform(0.3, 1.0, nd),
        "cancellation_rate": rng.uniform(0, 0.5, nd),
        "distance_to_center": rng.uniform(1, 80, nd),
        "inactivity_days": rng.uniform(20, 400, nd),
        "emergency_response_history": rng.uniform(0, 5, nd),
    }
    Xd = _xy(ddata, DONOR_KEYS)
    yd = (
        (ddata["historical_response_rate"] > 0.5)
        & (ddata["last_donation_days"] >= 90)
        & (ddata["distance_to_center"] < 40)
        & (ddata["cancellation_rate"] < 0.35)
    ).astype(int)
    Xtr, Xte, ytr, yte = train_test_split(Xd, yd, test_size=0.2, random_state=seed)
    if HAS_XGB:
        dmodel = XGBClassifier(n_estimators=60, max_depth=3, n_jobs=1, random_state=seed, eval_metric="logloss")
    else:
        dmodel = GradientBoostingClassifier(n_estimators=60, max_depth=3, subsample=0.8, random_state=seed)
    dmodel.fit(Xtr, ytr)
    save_model("donor_response", dmodel)
    print(f"donor_response acc={dmodel.score(Xte, yte):.3f}")


if __name__ == "__main__":
    train_all()
