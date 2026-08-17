import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.intelligence.engine import get_or_run_report, latest_prediction, run_engine
from app.models.users import UserRole
from app.schemas.intelligence import IntelligenceRunRequest, IntelligenceRunResponse

router = APIRouter()


def _scope_org(current_user, organization_id: Optional[uuid.UUID]) -> Optional[uuid.UUID]:
    if current_user.role != UserRole.ADMIN:
        return current_user.organization_id
    return organization_id


@router.post("/run", response_model=IntelligenceRunResponse)
async def run_intelligence(
    body: IntelligenceRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Rebuild facts, score specialized models, optimize transfers, store report."""
    org_id = _scope_org(current_user, body.organization_id)
    return await run_engine(db, organization_id=org_id, use_llm=body.use_llm)


@router.get("/report", response_model=IntelligenceRunResponse)
async def get_report(
    organization_id: Optional[uuid.UUID] = Query(None),
    refresh: bool = Query(False),
    use_llm: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    org_id = _scope_org(current_user, organization_id)
    return await get_or_run_report(db, organization_id=org_id, refresh=refresh, use_llm=use_llm)


@router.get("/forecast")
async def get_forecast(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    org_id = _scope_org(current_user, organization_id)
    pred = await latest_prediction(db, "cells", org_id)
    if not pred:
        report = await run_engine(db, organization_id=org_id)
        pred = await latest_prediction(db, "cells", org_id)
        status = report.get("overall_status")
    else:
        status = None
    cells = pred.payload.get("cells", []) if pred else []
    return {"overall_status": status, "forecast": cells}


@router.get("/wastage")
async def get_wastage(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    org_id = _scope_org(current_user, organization_id)
    report = await get_or_run_report(db, organization_id=org_id)
    cells_pred = await latest_prediction(db, "cells", org_id)
    cells = cells_pred.payload.get("cells", []) if cells_pred else []
    ranked = sorted(cells, key=lambda c: -(c.get("wastage_probability") or 0))
    return {
        "conclusions": [c for c in report.get("conclusions", []) if c.get("id") == "wastage"],
        "cells": ranked[:20],
        "recommended_transfers": report.get("recommended_transfers"),
    }


@router.get("/emergency")
async def get_emergency(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    org_id = _scope_org(current_user, organization_id)
    report = await get_or_run_report(db, organization_id=org_id)
    cells_pred = await latest_prediction(db, "cells", org_id)
    cells = cells_pred.payload.get("cells", []) if cells_pred else []
    ranked = sorted(cells, key=lambda c: -(c.get("emergency_risk") or 0))
    return {
        "overall_status": report.get("overall_status"),
        "fulfilment": next((c for c in report.get("conclusions", []) if c.get("id") == "emergency"), None),
        "hotspots": ranked[:10],
        "recommended_transfers": report.get("recommended_transfers"),
    }


@router.get("/optimize")
async def get_optimize(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    org_id = _scope_org(current_user, organization_id)
    pred = await latest_prediction(db, "optimizer", org_id)
    if not pred:
        await run_engine(db, organization_id=org_id)
        pred = await latest_prediction(db, "optimizer", org_id)
    return pred.payload if pred else {"transfers": []}


@router.get("/donors/mobilize")
async def mobilize_donors(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Rank already-eligible donors by predicted emergency-response probability.

    Medical eligibility is never inferred here.
    """
    org_id = _scope_org(current_user, organization_id)
    pred = await latest_prediction(db, "donors", org_id)
    if not pred:
        await run_engine(db, organization_id=org_id)
        pred = await latest_prediction(db, "donors", org_id)
    return pred.payload if pred else {"eligible_contacts": 0, "high_response_pool": 0, "top": []}


@router.get("/features")
async def get_features(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Judge/debug dump of engineered features. Not the staff-facing report."""
    from app.intelligence.feature_catalog import FEATURE_CATALOG

    org_id = _scope_org(current_user, organization_id)
    pred = await latest_prediction(db, "features", org_id)
    if not pred:
        await run_engine(db, organization_id=org_id)
        pred = await latest_prediction(db, "features", org_id)
    return {
        "catalog_size": len(FEATURE_CATALOG),
        "payload": pred.payload if pred else {},
    }
