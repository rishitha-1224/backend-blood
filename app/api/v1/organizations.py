import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.organizations import OrganizationType
from app.schemas.organizations import NearBySearchResponse, OrganizationResponse, OrganizationUpdate
from app.services import organization_service

router = APIRouter()


@router.get("", response_model=List[OrganizationResponse])
async def read_organizations(
    org_type: Optional[OrganizationType] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve organizations with optional type filtering and pagination."""
    orgs = await organization_service.list_organizations(
        db=db, org_type=org_type, skip=skip, limit=limit
    )
    return orgs


@router.get("/nearby", response_model=List[NearBySearchResponse])
async def read_organizations_nearby(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
    org_type: Optional[OrganizationType] = None,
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
    # Format database rows [(Org, dist)] -> [NearBySearchResponse]
    formatted = []
    for org, distance in results:
        resp = OrganizationResponse.model_validate(org)
        formatted.append({**resp.model_dump(), "distance_km": round(distance, 2)})
    return formatted


@router.get("/{id}", response_model=OrganizationResponse)
async def read_organization(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Retrieve organization information by ID."""
    org = await organization_service.get_organization_by_id(db=db, org_id=id)
    return org


@router.patch("/{id}", response_model=OrganizationResponse)
async def update_organization(
    id: uuid.UUID,
    request: OrganizationUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Update organization attributes. Restrict edits to members of that organization or Admins."""
    # Ensure current user belongs to the target organization or is Admin
    from app.models.users import UserRole
    if current_user.role != UserRole.ADMIN and current_user.organization_id != id:
        from app.core.exceptions import PermissionDeniedException
        raise PermissionDeniedException("Not authorized to modify this organization")

    org = await organization_service.update_organization_details(
        db=db, org_id=id, org_in=request
    )
    return org
