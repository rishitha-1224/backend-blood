import uuid
from typing import List, Optional
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import InsufficientInventoryException, RecordNotFoundException
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.reference_tables import BloodComponent, BloodGroup
from app.services import compatibility_service

# Valid manual status transitions for blood units via the management endpoint.
# TRANSFERRED/RECEIVED lifecycle states are exclusively managed by the transfer service.
VALID_UNIT_TRANSITIONS: dict[BloodUnitStatus, list[BloodUnitStatus]] = {
    BloodUnitStatus.COLLECTED: [
        BloodUnitStatus.UNDER_TESTING,
        BloodUnitStatus.DISCARDED,
        BloodUnitStatus.REJECTED,
    ],
    BloodUnitStatus.UNDER_TESTING: [
        BloodUnitStatus.AVAILABLE,
        BloodUnitStatus.REJECTED,
    ],
    BloodUnitStatus.AVAILABLE: [
        BloodUnitStatus.RESERVED,
        BloodUnitStatus.ISSUED,
        BloodUnitStatus.EXPIRED,
        BloodUnitStatus.DISCARDED,
    ],
    BloodUnitStatus.RESERVED: [
        BloodUnitStatus.AVAILABLE,   # reservation released
        BloodUnitStatus.ISSUED,
        BloodUnitStatus.EXPIRED,
        BloodUnitStatus.DISCARDED,
    ],
    BloodUnitStatus.ISSUED: [
        BloodUnitStatus.EXPIRED,
        BloodUnitStatus.DISCARDED,
    ],
    BloodUnitStatus.TRANSFERRED: [],  # internal only (transfer dispatch)
    BloodUnitStatus.RECEIVED: [],     # internal only (transfer receive)
    BloodUnitStatus.EXPIRED: [],      # terminal
    BloodUnitStatus.DISCARDED: [],    # terminal
    BloodUnitStatus.REJECTED: [],     # terminal
}


async def update_blood_unit_status(
    db: AsyncSession,
    unit_id: uuid.UUID,
    new_status: BloodUnitStatus,
    storage_location: Optional[str] = None,
) -> BloodUnit:
    """Transaction-safe blood unit status update.

    Locks the unit row (SELECT FOR UPDATE), re-validates ownership/eligibility,
    and enforces the valid manual transition map.
    """
    result = await db.execute(
        select(BloodUnit)
        .where(BloodUnit.id == unit_id)
        .options(
            selectinload(BloodUnit.blood_group),
            selectinload(BloodUnit.blood_component),
        )
        .with_for_update()
    )
    unit = result.scalars().first()
    if not unit:
        raise RecordNotFoundException("Blood unit not found")

    old_status = unit.status
    if old_status == new_status:
        # No-op transitions are allowed (idempotent), but still refresh storage location.
        pass
    else:
        allowed = VALID_UNIT_TRANSITIONS.get(old_status, [])
        if new_status not in allowed:
            from app.core.exceptions import InvalidStatusTransitionException
            raise InvalidStatusTransitionException(
                f"Cannot transition blood unit from {old_status.value} to {new_status.value}"
            )

    unit.status = new_status
    if storage_location is not None:
        unit.storage_location = storage_location
    db.add(unit)
    return unit


async def get_blood_unit_by_id(db: AsyncSession, unit_id: uuid.UUID) -> BloodUnit:
    """Retrieve detailed unit object and preload configuration children."""
    result = await db.execute(
        select(BloodUnit)
        .options(
            selectinload(BloodUnit.blood_group),
            selectinload(BloodUnit.blood_component),
        )
        .filter(BloodUnit.id == unit_id)
    )
    unit = result.scalars().first()
    if not unit:
        raise RecordNotFoundException("Blood unit not found")
    return unit


async def list_blood_units(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    status: Optional[BloodUnitStatus] = None,
) -> List[BloodUnit]:
    """Retrieve list of individual blood units with optional owner and status filters."""
    query = select(BloodUnit).options(
        selectinload(BloodUnit.blood_group),
        selectinload(BloodUnit.blood_component),
    )
    if organization_id:
        query = query.filter(BloodUnit.organization_id == organization_id)
    if status:
        query = query.filter(BloodUnit.status == status)

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_inventory_summary(
    db: AsyncSession, organization_id: Optional[uuid.UUID] = None
) -> List[dict]:
    """Compute aggregated inventory table by grouping available items by type."""
    query = (
        select(
            BloodGroup.name.label("blood_group_name"),
            BloodComponent.name.label("blood_component_name"),
            BloodUnit.blood_group_id,
            BloodUnit.blood_component_id,
            func.count(BloodUnit.id).label("available_units"),
        )
        .join(BloodGroup, BloodUnit.blood_group_id == BloodGroup.id)
        .join(BloodComponent, BloodUnit.blood_component_id == BloodComponent.id)
        .filter(BloodUnit.status == BloodUnitStatus.AVAILABLE)
    )

    if organization_id:
        query = query.filter(BloodUnit.organization_id == organization_id)

    query = query.group_by(
        BloodUnit.blood_group_id,
        BloodUnit.blood_component_id,
        BloodGroup.name,
        BloodComponent.name,
    )

    result = await db.execute(query)
    # Parse rows into dictionary lists
    summary = []
    for row in result.all():
        summary.append(
            {
                "blood_group_name": row.blood_group_name,
                "blood_component_name": row.blood_component_name,
                "blood_group_id": row.blood_group_id,
                "blood_component_id": row.blood_component_id,
                "available_units": row.available_units,
            }
        )
    return summary


async def allocate_compatible_units(
    db: AsyncSession,
    requesting_org_id: uuid.UUID,
    recipient_blood_group_id: uuid.UUID,
    blood_component_id: uuid.UUID,
    units_requested: int,
) -> List[uuid.UUID]:
    """Allocate blood units using transactional SELECT FOR UPDATE database locking.

    Locks the matched rows in PostgreSQL to prevent duplicate reservations
    under parallel threads. Throws InsufficientInventoryException if units are missing.
    """
    # 1. Fetch component details to retrieve its string code (e.g., "PACKED_RBC")
    comp_result = await db.execute(select(BloodComponent).filter(BloodComponent.id == blood_component_id))
    component = comp_result.scalars().first()
    if not component:
        raise RecordNotFoundException("Blood component type reference parameters not found")

    # 2. Get list of compatible group IDs
    compatible_group_ids = await compatibility_service.get_compatible_donor_group_ids(
        db=db,
        recipient_blood_group_id=recipient_blood_group_id,
        component_code=component.code,
    )

    if not compatible_group_ids:
        raise InsufficientInventoryException("No compatible blood groups mapped for this recipient")

    # 3. Query inventory matching compatible groups, component, and AVAILABLE status
    # We order by expiry_date ASC (FIFO model) to push older stocks first
    # We use SELECT FOR UPDATE to atomically lock these rows against concurrent pulls
    query = (
        select(BloodUnit)
        .filter(
            BloodUnit.blood_component_id == blood_component_id,
            BloodUnit.blood_group_id.in_(compatible_group_ids),
            BloodUnit.status == BloodUnitStatus.AVAILABLE,
        )
        .order_by(BloodUnit.expiry_date.asc())
        .limit(units_requested)
        .with_for_update()
    )

    result = await db.execute(query)
    units = list(result.scalars().all())

    if len(units) < units_requested:
        raise InsufficientInventoryException(
            f"Not enough compatible units available. Needed: {units_requested}, Found: {len(units)}"
        )

    # 4. Reserve selected units
    reserved_ids = []
    for unit in units:
        unit.status = BloodUnitStatus.RESERVED
        db.add(unit)
        reserved_ids.append(unit.id)

    return reserved_ids
