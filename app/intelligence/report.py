"""Collapse hundreds of internal features into 8–12 staff conclusions."""
from __future__ import annotations

from app.intelligence.explain import shortage_factors, wastage_factors
from app.intelligence.optimizer import TransferRecommendation


STATUS_ORDER = ["CRITICAL", "HIGH_RISK", "WATCH", "STABLE"]


def _status_from_shortage(p: float) -> str:
    if p >= 0.75:
        return "CRITICAL"
    if p >= 0.55:
        return "HIGH_RISK"
    if p >= 0.35:
        return "WATCH"
    return "STABLE"


def _traffic_light(p: float) -> str:
    if p >= 0.75:
        return "CRITICAL"
    if p >= 0.45:
        return "WATCH"
    return "STABLE"


def build_report(
    cells: list[dict],
    transfers: list[TransferRecommendation],
    donor_pool: dict | None,
    narrative: str,
    run_id: str,
) -> dict:
    if not cells:
        return {
            "overall_status": "STABLE",
            "run_id": run_id,
            "conclusions": [
                {
                    "id": "overall",
                    "title": "Overall Status",
                    "body": "No network activity to score yet. Run the engine after inventory and requests exist.",
                }
            ],
            "contributing_factors": [],
            "narrative": narrative,
            "cells": [],
            "recommended_transfers": [],
        }

    worst = max(cells, key=lambda c: c["shortage_probability"])
    high_waste = max(cells, key=lambda c: c["wastage_probability"])
    overall = _status_from_shortage(worst["shortage_probability"])

    group_forecast = {}
    for c in cells:
        g = c["blood_group_code"]
        prev = group_forecast.get(g)
        if prev is None or c["shortage_probability"] > prev["shortage_probability"]:
            group_forecast[g] = {
                "blood_group": g,
                "status": _traffic_light(c["shortage_probability"]),
                "shortage_probability": round(c["shortage_probability"], 3),
            }

    best_tx = transfers[0] if transfers else None
    expiring = int(high_waste["features"].get("expiring_7d") or 0)
    predicted = worst["predicted_demand_7d"]
    available = worst["features"].get("available_units") or 0
    fulfil = min(c["fulfilment_probability"] for c in cells)
    donor_pool = donor_pool or {"eligible_contacts": 0, "high_response_pool": 0}

    conclusions = [
        {
            "id": "overall",
            "title": "Overall Status",
            "body": overall.replace("_", " "),
            "status": overall,
        },
        {
            "id": "shortage",
            "title": "Shortage Prediction",
            "body": (
                f"{worst['blood_group_code']} {worst['blood_component_code']}: "
                f"{int(worst['shortage_probability'] * 100)}% probability of shortage within 48 hours "
                f"at {worst['organization_name']}."
            ),
            "metric": round(worst["shortage_probability"], 3),
        },
        {
            "id": "demand_forecast",
            "title": "Demand Forecast",
            "body": (
                f"Expected 7-day demand: {predicted:.0f} units. "
                f"Current available at hotspot: {available:.0f} units."
            ),
            "metric": round(predicted, 2),
        },
        {
            "id": "wastage",
            "title": "Wastage Risk",
            "body": (
                f"{expiring} units may approach expiry within 7 days "
                f"({int(high_waste['wastage_probability'] * 100)}% wastage probability at "
                f"{high_waste['organization_name']})."
            ),
            "metric": round(high_waste["wastage_probability"], 3),
        },
        {
            "id": "redistribution",
            "title": "Best Redistribution",
            "body": (
                f"{best_tx.from_organization_name} → {best_tx.to_organization_name}: "
                f"{best_tx.units} units of {best_tx.blood_group_code} {best_tx.blood_component_code}."
                if best_tx
                else "No redistribution required under current surplus/safety-stock constraints."
            ),
        },
        {
            "id": "emergency",
            "title": "Emergency Readiness",
            "body": f"Current emergency fulfilment probability: {int(fulfil * 100)}%.",
            "metric": round(fulfil, 3),
        },
        {
            "id": "donor_mobilization",
            "title": "Donor Mobilization",
            "body": (
                f"Estimated {donor_pool.get('eligible_contacts', 0)} eligible contacts according to "
                f"configured blood-service rules; predicted high-response pool: "
                f"{donor_pool.get('high_response_pool', 0)}."
            ),
        },
        {
            "id": "transport",
            "title": "Transport",
            "body": (
                f"Best source: {best_tx.from_organization_name}. "
                f"Estimated delivery: {best_tx.travel_time_min:.0f} min."
                if best_tx
                else "No inter-site movement recommended."
            ),
        },
        {
            "id": "seven_day_forecast",
            "title": "7-Day Forecast",
            "body": ", ".join(
                f"{g['blood_group']}: {g['status']}"
                for g in sorted(group_forecast.values(), key=lambda x: -x["shortage_probability"])
            ),
            "groups": list(group_forecast.values()),
        },
        {
            "id": "recommendation",
            "title": "AI Recommendation",
            "body": _recommendation_text(overall, best_tx, worst),
        },
    ]

    return {
        "overall_status": overall,
        "run_id": run_id,
        "conclusions": conclusions[:12],
        "contributing_factors": shortage_factors(
            worst["features"], predicted, worst["shortage_probability"]
        )
        + [{"section": "wastage", **f} for f in wastage_factors(high_waste["features"])],
        "narrative": narrative,
        "recommended_transfers": [
            {
                "from_organization_id": str(t.from_organization_id),
                "from_organization_name": t.from_organization_name,
                "to_organization_id": str(t.to_organization_id),
                "to_organization_name": t.to_organization_name,
                "blood_group_code": t.blood_group_code,
                "blood_component_code": t.blood_component_code,
                "units": t.units,
                "distance_km": t.distance_km,
                "travel_time_min": t.travel_time_min,
                "reason": t.reason,
            }
            for t in transfers
        ],
        "hotspot": {
            "organization_id": str(worst["organization_id"]),
            "organization_name": worst["organization_name"],
            "blood_group_code": worst["blood_group_code"],
            "blood_component_code": worst["blood_component_code"],
            "shortage_probability": round(worst["shortage_probability"], 3),
            "wastage_probability": round(worst["wastage_probability"], 3),
            "predicted_demand_7d": round(predicted, 2),
            "available_units": available,
        },
    }


def _recommendation_text(overall: str, best_tx, worst) -> str:
    if overall in ("CRITICAL", "HIGH_RISK"):
        bits = ["Initiate regional redistribution and targeted donor outreach now."]
        if best_tx:
            bits.append(
                f"Move {best_tx.units} units from {best_tx.from_organization_name} "
                f"to {best_tx.to_organization_name}."
            )
        bits.append("Do not change clinical transfusion decisions; this is operational guidance only.")
        return " ".join(bits)
    if overall == "WATCH":
        return (
            f"Monitor {worst['blood_group_code']} {worst['blood_component_code']} at "
            f"{worst['organization_name']}; prepare a contingency transfer if demand rises."
        )
    return "Network looks stable. Continue FEFO issuing and routine collection scheduling."
