"""Reference data API router — blood groups, components, and compatibility lookup."""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api import deps
from app.db.session import get_db
from app.models.reference_tables import BloodCompatibility, BloodComponent, BloodGroup
from app.schemas.reference_tables import (
    BloodComponentResponse,
    BloodCompatibilityResponse,
    BloodGroupResponse,
)

router = APIRouter()


@router.get("/blood-groups", response_model=List[BloodGroupResponse])
async def list_blood_groups(
    db: AsyncSession = Depends(get_db),
):
    """List all blood groups (public — needed to register donors)."""
    result = await db.execute(select(BloodGroup).where(BloodGroup.is_active == True))
    return list(result.scalars().all())


@router.get("/blood-components", response_model=List[BloodComponentResponse])
async def list_blood_components(
    db: AsyncSession = Depends(get_db),
):
    """List all blood components (public — needed for donor registration payloads)."""
    result = await db.execute(select(BloodComponent).where(BloodComponent.is_active == True))
    return list(result.scalars().all())


@router.get("/compatibility", response_model=List[BloodCompatibilityResponse])
async def list_compatibility_matrix(
    donor_blood_group_id: Optional[uuid.UUID] = Query(None),
    recipient_blood_group_id: Optional[uuid.UUID] = Query(None),
    component_type: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    _current_user=Depends(deps.get_current_user),
):
    """List the blood compatibility matrix with optional filters (authenticated)."""
    query = select(BloodCompatibility).options(
        selectinload(BloodCompatibility.donor_blood_group),
        selectinload(BloodCompatibility.recipient_blood_group),
    )
    if donor_blood_group_id:
        query = query.filter(BloodCompatibility.donor_blood_group_id == donor_blood_group_id)
    if recipient_blood_group_id:
        query = query.filter(BloodCompatibility.recipient_blood_group_id == recipient_blood_group_id)
    if component_type:
        query = query.filter(BloodCompatibility.component_type == component_type)

    result = await db.execute(query)
    return list(result.scalars().all())