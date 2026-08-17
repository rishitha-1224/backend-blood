import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.schemas.blood_units import BloodInventorySummary
from app.services import inventory_service

router = APIRouter()


@router.get("/summary", response_model=List[BloodInventorySummary])
async def read_inventory_summary(
    organization_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Retrieve aggregate counts of available blood units grouped by blood group and component.

    Restrict queries to organization members or Admin.
    """
    from app.models.users import UserRole
    # If not Admin, force organization filter to current user's organization
    if current_user.role != UserRole.ADMIN:
        organization_id = current_user.organization_id

    summary = await inventory_service.get_inventory_summary(
        db=db, organization_id=organization_id
    )
    return summary
