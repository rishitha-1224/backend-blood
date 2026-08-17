import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.blood_units import BloodUnitStatus
from app.schemas.blood_units import BloodUnitResponse, BloodUnitStatusUpdate
from app.services import inventory_service

router = APIRouter()


@router.get("", response_model=List[BloodUnitResponse])
async def read_blood_units(
    organization_id: Optional[uuid.UUID] = Query(None),
    status: Optional[BloodUnitStatus] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """List individual blood unit bags. Restrict queries to organization members or Admin."""
    from app.models.users import UserRole
    # If not Admin, force organization filter to current user's organization
    if current_user.role != UserRole.ADMIN:
        organization_id = current_user.organization_id

    units = await inventory_service.list_blood_units(
        db=db, organization_id=organization_id, status=status
    )
    return units


@router.get("/{id}", response_model=BloodUnitResponse)
async def read_blood_unit(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Retrieve detailed properties of an individual blood bag."""
    unit = await inventory_service.get_blood_unit_by_id(db=db, unit_id=id)

    # Enforce organization ownership check
    from app.models.users import UserRole
    if current_user.role != UserRole.ADMIN and unit.organization_id != current_user.organization_id:
        from app.core.exceptions import PermissionDeniedException
        raise PermissionDeniedException("Not authorized to view inventory of other facilities")

    return unit


@router.patch("/{id}/status", response_model=BloodUnitResponse)
async def update_blood_unit_status(
    id: uuid.UUID,
    request: BloodUnitStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Update status of a blood unit enforcing the valid transition state machine.

    The unit row is locked (SELECT FOR UPDATE) so concurrent status changes cannot
    corrupt inventory state.
    """
    unit = await inventory_service.get_blood_unit_by_id(db=db, unit_id=id)

    # Enforce organization ownership check
    from app.models.users import UserRole
    if current_user.role != UserRole.ADMIN and unit.organization_id != current_user.organization_id:
        from app.core.exceptions import PermissionDeniedException
        raise PermissionDeniedException("Not authorized to modify inventory of other facilities")

    old_status = unit.status.value
    unit = await inventory_service.update_blood_unit_status(
        db=db,
        unit_id=id,
        new_status=request.status,
        storage_location=request.storage_location,
    )

    await db.commit()
    await db.refresh(unit)

    # Audit the status change
    from app.services import audit_service
    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_UNIT_STATUS_CHANGED",
        entity_type="blood_unit",
        entity_id=str(id),
        old_values={"status": old_status},
        new_values={"status": request.status.value},
    )
    await db.commit()
    return unit
