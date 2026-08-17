"""Geolocation API router — nearby organizations and nearby compatible inventory."""
import uuid
from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.schemas import organizations as org_schemas
from app.services import geolocation_service, organization_service

router = APIRouter()


@router.get("/organizations/nearby", response_model=List[org_schemas.NearBySearchResponse])
async def nearby_organizations(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
    org_type=None,
    radius_km: float = Query(50.0, ge=0.1, le=500.0),
    db: AsyncSession = Depends(get_db),
):
    """Search for organizations within a geographical radius using the Haversine formula."""
    results = await organization_service.search_nearby_organizations(
        db=db,
        latitude=latitude,
        longitude=longitude,
        org_type=org_type,
        radius_km=radius_km,
    )
    formatted = []
    for org, distance in results:
        resp = org_schemas.OrganizationResponse.model_validate(org)
        formatted.append({**resp.model_dump(), "distance_km": round(distance, 2)})
    return formatted


@router.get("/compatible-inventory")
async def nearby_compatible_inventory(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
    recipient_blood_group_id: uuid.UUID = Query(...),
    blood_component_id: uuid.UUID = Query(...),
    radius_km: float = Query(50.0, ge=0.1, le=500.0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _current_user=Depends(deps.require_organization),
):
    """Find nearby organizations holding compatible available blood inventory.

    Returns organizations sorted by distance with their available compatible unit counts.
    """
    results = await geolocation_service.search_nearby_compatible_inventory(
        db=db,
        latitude=latitude,
        longitude=longitude,
        recipient_blood_group_id=recipient_blood_group_id,
        blood_component_id=blood_component_id,
        radius_km=radius_km,
        limit=limit,
    )
    return results