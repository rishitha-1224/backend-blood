"""Orchestrates facts → features → models → optimizer → stored report."""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.intelligence.facts import rebuild_facts
from app.intelligence.feature_catalog import FEATURE_CATALOG
from app.intelligence.features import build_cell_features, build_donor_features
from app.intelligence.models.demand import predict_demand_7d
from app.intelligence.models.donor_response import predict_response_probability
from app.intelligence.models.emergency import predict_fulfilment_probability, predict_surge_probability
from app.intelligence.models.risk import predict_shortage_probability
from app.intelligence.models.supply import predict_incoming_supply
from app.intelligence.models.waste import predict_wastage_probability
from app.intelligence.narrative import narrate, template_narrative
from app.intelligence.optimizer import TransferRecommendation, optimize_transfers
from app.intelligence.report import build_report
from app.models.blood_requests import BloodRequest
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.intelligence import (
    IntelligencePrediction,
    IntelligenceRun,
    IntelligenceRunStatus,
)
from app.models.organizations import Organization
from app.models.reference_tables import BloodComponent, BloodCompatibility

logger = logging.getLogger(__name__)


def _score_cell(cell) -> dict:
    v = cell.values
    demand = predict_demand_7d(v)
    supply = predict_incoming_supply(v)
    v["predicted_demand_horizon"] = demand
    v["supply_demand_ratio"] = (v.get("available_units") or 0) / max(demand, 0.1)
    shortage = predict_shortage_probability(v)
    waste = predict_wastage_probability(v)
    fulfil = predict_fulfilment_probability(v)
    surge = predict_surge_probability(v)
    v["shortage_probability"] = shortage
    v["wastage_probability"] = waste
    v["fulfilment_probability"] = fulfil
    v["surge_probability"] = surge
    v["emergency_risk"] = min(
        1.0,
        0.45 * shortage
        + 0.2 * (1.0 if v.get("req_is_emergency") else 0.0)
        + 0.15 * min(1.0, (v.get("tx_travel_time_min") or 0) / 90.0)
        + 0.2 * surge,
    )
    v["network_health_score"] = max(0.0, 1.0 - max(shortage, waste, 1.0 - fulfil))
    return {
        "organization_id": cell.organization_id,
        "organization_name": cell.organization_name,
        "organization_type": cell.organization_type,
        "blood_group_id": str(cell.blood_group_id),
        "blood_group_code": cell.blood_group_code,
        "blood_component_id": str(cell.blood_component_id),
        "blood_component_code": cell.blood_component_code,
        "predicted_demand_7d": demand,
        "predicted_supply": supply,
        "shortage_probability": shortage,
        "wastage_probability": waste,
        "fulfilment_probability": fulfil,
        "surge_probability": surge,
        "emergency_risk": v["emergency_risk"],
        "features": v,
    }


async def run_engine(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    lookback_days: int = 90,
    use_llm: bool = False,
) -> dict:
    run = IntelligenceRun(
        organization_id=organization_id,
        status=IntelligenceRunStatus.RUNNING,
    )
    db.add(run)
    await db.flush()

    try:
        end = date.today()
        start = end - timedelta(days=lookback_days)
        fact_rows = await rebuild_facts(db, start, end, organization_id=organization_id)
        cells = await build_cell_features(db, organization_id=organization_id, lookback_days=lookback_days)
        scored = [_score_cell(c) for c in cells]

        orgs = (await db.execute(select(Organization))).scalars().all()
        coords = {o.id: (o.latitude, o.longitude) for o in orgs}

        sites = []
        for s in scored:
            sites.append(
                {
                    "organization_id": s["organization_id"],
                    "organization_name": s["organization_name"],
                    "blood_group_code": s["blood_group_code"],
                    "blood_component_code": s["blood_component_code"],
                    "available": s["features"].get("available_units") or 0,
                    "safety_stock": s["features"].get("safety_stock") or 2,
                    "predicted_demand_7d": s["predicted_demand_7d"],
                    "pending_requested": s["features"].get("requested_quantity") or 0,
                    "expiring_7d": s["features"].get("expiring_7d") or 0,
                }
            )
        transfers = optimize_transfers(sites, coords)

        org = None
        if organization_id:
            org = (await db.execute(select(Organization).where(Organization.id == organization_id))).scalars().first()
        lat = float(org.latitude) if org and org.latitude is not None else None
        lon = float(org.longitude) if org and org.longitude is not None else None
        donors = await build_donor_features(db, center_lat=lat, center_lon=lon)
        eligible = [d for d in donors if d["is_eligible"]]
        ranked = []
        for d in eligible:
            p = predict_response_probability(d["values"])
            ranked.append({**d, "response_probability": p, "values": d["values"]})
        ranked.sort(key=lambda x: -x["response_probability"])
        donor_pool = {
            "eligible_contacts": len(eligible),
            "high_response_pool": sum(1 for d in ranked if d["response_probability"] >= 0.6),
            "top": [
                {
                    "donor_id": d["donor_id"],
                    "blood_group_code": d["blood_group_code"],
                    "response_probability": round(d["response_probability"], 3),
                }
                for d in ranked[:15]
            ],
        }

        draft = build_report(scored, transfers, donor_pool, narrative="", run_id=str(run.id))
        narrative = await narrate(draft) if use_llm else template_narrative(draft)
        draft["narrative"] = narrative

        db.add(
            IntelligencePrediction(
                run_id=run.id,
                organization_id=organization_id,
                model_name="report",
                payload=draft,
                contributing_factors={"factors": draft.get("contributing_factors")},
            )
        )
        db.add(
            IntelligencePrediction(
                run_id=run.id,
                organization_id=organization_id,
                model_name="cells",
                payload={"cells": _public_cells(scored)},
            )
        )
        db.add(
            IntelligencePrediction(
                run_id=run.id,
                organization_id=organization_id,
                model_name="donors",
                payload=donor_pool,
            )
        )
        db.add(
            IntelligencePrediction(
                run_id=run.id,
                organization_id=organization_id,
                model_name="optimizer",
                payload={"transfers": draft["recommended_transfers"]},
            )
        )
        db.add(
            IntelligencePrediction(
                run_id=run.id,
                organization_id=organization_id,
                model_name="features",
                payload={
                    "catalog_size": len(FEATURE_CATALOG),
                    "cells": [
                        {
                            "organization_id": str(s["organization_id"]),
                            "organization_name": s["organization_name"],
                            "blood_group_code": s["blood_group_code"],
                            "blood_component_code": s["blood_component_code"],
                            "values": {
                                k: float(s["features"].get(k) or 0.0)
                                for k in list(s["features"].keys())[:180]
                            },
                        }
                        for s in scored[:80]
                    ],
                },
            )
        )
        run.status = IntelligenceRunStatus.COMPLETED
        run.finished_at = datetime.now(timezone.utc)
        run.summary = {
            "fact_rows": fact_rows,
            "cells": len(scored),
            "overall_status": draft["overall_status"],
            "transfers": len(transfers),
        }
        await db.commit()
        return draft
    except Exception as exc:
        await db.rollback()
        run.status = IntelligenceRunStatus.FAILED
        run.error_message = str(exc)[:1000]
        run.finished_at = datetime.now(timezone.utc)
        db.add(run)
        await db.commit()
        logger.exception("intelligence run failed")
        raise


def _public_cells(scored: list[dict]) -> list[dict]:
    out = []
    for s in scored:
        row = {k: v for k, v in s.items() if k != "features"}
        row["organization_id"] = str(s["organization_id"])
        row["available_units"] = s["features"].get("available_units")
        row["expiring_7d"] = s["features"].get("expiring_7d")
        row["days_of_supply"] = s["features"].get("days_of_supply")
        row["supply_demand_ratio"] = s["features"].get("supply_demand_ratio")
        out.append(row)
    return out


async def latest_prediction(db: AsyncSession, model_name: str, organization_id: Optional[uuid.UUID] = None):
    q = (
        select(IntelligencePrediction)
        .where(IntelligencePrediction.model_name == model_name)
        .order_by(IntelligencePrediction.created_at.desc())
        .limit(1)
    )
    if organization_id:
        q = (
            select(IntelligencePrediction)
            .where(
                IntelligencePrediction.model_name == model_name,
                IntelligencePrediction.organization_id == organization_id,
            )
            .order_by(IntelligencePrediction.created_at.desc())
            .limit(1)
        )
    return (await db.execute(q)).scalars().first()


async def get_or_run_report(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    refresh: bool = False,
    use_llm: bool = False,
) -> dict:
    if not refresh:
        pred = await latest_prediction(db, "report", organization_id)
        if pred:
            return pred.payload
    return await run_engine(db, organization_id=organization_id, use_llm=use_llm)


async def assist_request(db: AsyncSession, request_id: uuid.UUID) -> dict:
    """Request-scoped operational assist. Does not decide transfusion medically."""
    req = (
        await db.execute(
            select(BloodRequest)
            .options(selectinload(BloodRequest.blood_group), selectinload(BloodRequest.blood_component))
            .where(BloodRequest.id == request_id)
        )
    ).scalars().first()
    if not req:
        return {"error": f"Blood request {request_id} was not found"}

    report = await get_or_run_report(db, organization_id=req.requesting_organization_id)
    cells_pred = await latest_prediction(db, "cells", req.requesting_organization_id)
    donors_pred = await latest_prediction(db, "donors", req.requesting_organization_id)
    opt_pred = await latest_prediction(db, "optimizer", req.requesting_organization_id)

    gcode = req.blood_group.code if req.blood_group else None
    ccode = req.blood_component.code if req.blood_component else None
    matching = []
    if cells_pred:
        matching = [
            c
            for c in cells_pred.payload.get("cells", [])
            if c.get("blood_group_code") == gcode and c.get("blood_component_code") == ccode
        ]
    cell = matching[0] if matching else None
    available = int((cell or {}).get("available_units") or 0)
    shortfall = max(0, req.units_requested - available)

    # Compatible units (FEFO list of ids only)
    comp = req.blood_component
    compat_ids = []
    if comp:
        rows = (
            await db.execute(
                select(BloodCompatibility.donor_blood_group_id).where(
                    BloodCompatibility.recipient_blood_group_id == req.blood_group_id,
                    BloodCompatibility.component_type == comp.code,
                    BloodCompatibility.is_compatible.is_(True),
                )
            )
        ).scalars().all()
        compat_ids = list(rows)
    units = []
    if compat_ids:
        units = (
            await db.execute(
                select(BloodUnit)
                .where(
                    BloodUnit.blood_group_id.in_(compat_ids),
                    BloodUnit.blood_component_id == req.blood_component_id,
                    BloodUnit.status == BloodUnitStatus.AVAILABLE,
                )
                .order_by(BloodUnit.expiry_date.asc())
            )
        ).scalars().all()

    donor_top = (donors_pred.payload.get("top") if donors_pred else []) or []
    transfers = (opt_pred.payload.get("transfers") if opt_pred else []) or []

    return {
        "shortfall_units": shortfall,
        "can_fulfill_from_inventory": shortfall == 0,
        "requested_units": req.units_requested,
        "available_compatible_units": len(units),
        "expiry_risk_units": [str(u.id) for u in units if (u.expiry_date.date() - date.today()).days <= 5][:10],
        "recommended_donors": [
            {
                "donor_id": d["donor_id"],
                "reason": f"Eligible under blood-service rules; predicted response {d['response_probability']:.0%}",
            }
            for d in donor_top[:5]
        ],
        "recommended_transfers": transfers[:5],
        "summary": report.get("narrative") or report.get("conclusions", [{}])[0].get("body"),
        "network_status": report.get("overall_status"),
        "source": "blood_intelligence_engine",
    }
