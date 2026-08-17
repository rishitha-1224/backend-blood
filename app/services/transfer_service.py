"""Transfer Service — atomic transfer creation, dispatch, and receive with row-level locking."""
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    InsufficientInventoryException,
    InvalidStatusTransitionException,
    PermissionDeniedException,
    RecordNotFoundException,
)
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.organizations import Organization
from app.models.transfers import Transfer, TransferItem, TransferStatus
from app.models.blood_requests import BloodRequest, RequestStatus
from app.schemas.transfers import TransferCreate


async def get_transfer_by_id(db: AsyncSession, transfer_id: uuid.UUID) -> Transfer:
    """Retrieve a transfer with items, blood units (including blood group and component), sender, and receiver preloaded."""
    result = await db.execute(
        select(Transfer)
        .options(
            selectinload(Transfer.items)
            .selectinload(TransferItem.blood_unit)
            .selectinload(BloodUnit.blood_group),
            selectinload(Transfer.items)
            .selectinload(TransferItem.blood_unit)
            .selectinload(BloodUnit.blood_component),
            selectinload(Transfer.sender_organization),
            selectinload(Transfer.receiver_organization),
            selectinload(Transfer.request),
        )
        .filter(Transfer.id == transfer_id)
    )
    transfer = result.scalars().first()
    if not transfer:
        raise RecordNotFoundException("Transfer not found")
    return transfer


async def list_transfers(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    status: Optional[TransferStatus] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[Transfer]:
    """List transfers, optionally filtering by organization (sender OR receiver) and status."""
    query = select(Transfer).options(
        selectinload(Transfer.items),
    )
    if organization_id:
        query = query.filter(
            (Transfer.sender_organization_id == organization_id)
            | (Transfer.receiver_organization_id == organization_id)
        )
    if status:
        query = query.filter(Transfer.status == status)
    query = query.order_by(Transfer.created_at.desc()).offset(skip).limit(limit)

    result = await db.execute(query)
    return list(result.scalars().unique().all())


async def create_transfer(
    db: AsyncSession,
    transfer_in: TransferCreate,
    sender_organization_id: uuid.UUID,
) -> Transfer:
    """
    Create a new transfer in DRAFT status.

    Validates:
    - Sender and receiver exist
    - Sender ≠ receiver
    - All blood units belong to sender
    - All blood units are AVAILABLE
    - No duplicate unit IDs
    - Units are not expired
    """
    # 1. Validate sender exists
    sender = (await db.execute(
        select(Organization).filter(Organization.id == sender_organization_id)
    )).scalars().first()
    if not sender:
        raise RecordNotFoundException("Sender organization not found")

    # 2. Validate receiver exists
    receiver = (await db.execute(
        select(Organization).filter(Organization.id == transfer_in.receiver_organization_id)
    )).scalars().first()
    if not receiver:
        raise RecordNotFoundException("Receiver organization not found")

    # 3. Sender ≠ receiver
    if sender_organization_id == transfer_in.receiver_organization_id:
        raise PermissionDeniedException("Sender and receiver cannot be the same organization")

    # 4. Check for duplicate unit IDs in request
    unit_ids = transfer_in.blood_unit_ids
    if len(set(unit_ids)) != len(unit_ids):
        raise InvalidStatusTransitionException("Duplicate blood unit IDs in transfer request")

    # 5. Validate optional request_id
    if transfer_in.request_id:
        req = (await db.execute(
            select(BloodRequest)
            .filter(BloodRequest.id == transfer_in.request_id)
            .with_for_update()
        )).scalars().first()
        if not req:
            raise RecordNotFoundException("Associated blood request not found")

        # The request must belong to the RECEIVER organization (a request is fulfilled
        # by transferring units TO the organization that placed the request).
        if req.requesting_organization_id != transfer_in.receiver_organization_id:
            raise PermissionDeniedException(
                "The linked blood request belongs to a different organization than the receiver"
            )

        # Only APPROVED / PARTIALLY_FULFILLED requests may receive further units
        if req.status not in [
            RequestStatus.APPROVED,
            RequestStatus.PARTIALLY_FULFILLED,
        ]:
            raise InvalidStatusTransitionException(
                f"Cannot attach units to a request in status {req.status.value}. "
                f"Only APPROVED or PARTIALLY_FULFILLED requests can receive transfers."
            )

    # 6. Lock and validate all blood units atomically (SELECT FOR UPDATE)
    now = datetime.now(timezone.utc)
    units_query = (
        select(BloodUnit)
        .filter(BloodUnit.id.in_(unit_ids))
        .with_for_update()
    )
    result = await db.execute(units_query)
    units = list(result.scalars().all())

    if len(units) != len(unit_ids):
        found_ids = {u.id for u in units}
        missing = set(unit_ids) - found_ids
        raise RecordNotFoundException(f"Blood units not found: {missing}")

    for unit in units:
        if unit.organization_id != sender_organization_id:
            raise PermissionDeniedException(
                f"Blood unit {unit.unit_number} does not belong to sender organization"
            )
        if unit.status != BloodUnitStatus.AVAILABLE:
            raise InvalidStatusTransitionException(
                f"Blood unit {unit.unit_number} is not available for transfer (status: {unit.status.value})"
            )
        if unit.expiry_date <= now:
            raise InvalidStatusTransitionException(
                f"Blood unit {unit.unit_number} has expired"
            )
        # Units must match the linked request's blood group and component exactly
        if transfer_in.request_id:
            if unit.blood_group_id != req.blood_group_id:
                raise InvalidStatusTransitionException(
                    f"Blood unit {unit.unit_number} blood group does not match the linked blood request"
                )
            if unit.blood_component_id != req.blood_component_id:
                raise InvalidStatusTransitionException(
                    f"Blood unit {unit.unit_number} component does not match the linked blood request"
                )

    # 7. Ensure the linked request will not be over-fulfilled by this transfer
    if transfer_in.request_id:
        from sqlalchemy import func
        fulfilled_count_result = await db.execute(
            select(func.count(TransferItem.id))
            .join(Transfer, TransferItem.transfer_id == Transfer.id)
            .filter(
                Transfer.request_id == transfer_in.request_id,
                Transfer.status != TransferStatus.CANCELLED,
            )
        )
        fulfilled_count = fulfilled_count_result.scalar() or 0
        if fulfilled_count + len(unit_ids) > req.units_requested:
            raise InvalidStatusTransitionException(
                f"Transfer would over-fulfill blood request (requested {req.units_requested}, "
                f"already committed {fulfilled_count}, adding {len(unit_ids)})"
            )

    # 8. Reserve units
    for unit in units:
        unit.status = BloodUnitStatus.RESERVED
        db.add(unit)

    # 9. Create transfer with tracking number
    tracking_number = f"TRF-{uuid.uuid4().hex[:12].upper()}"
    transfer = Transfer(
        sender_organization_id=sender_organization_id,
        receiver_organization_id=transfer_in.receiver_organization_id,
        request_id=transfer_in.request_id,
        status=TransferStatus.DRAFT,
        tracking_number=tracking_number,
    )
    db.add(transfer)
    await db.flush()

    # 10. Create transfer items
    for unit_id in unit_ids:
        item = TransferItem(
            transfer_id=transfer.id,
            blood_unit_id=unit_id,
        )
        db.add(item)

    await db.commit()
    return await get_transfer_by_id(db, transfer.id)


async def dispatch_transfer(
    db: AsyncSession,
    transfer_id: uuid.UUID,
    sender_organization_id: uuid.UUID,
) -> Transfer:
    """
    Dispatch a transfer atomically.

    Changes transfer status DRAFT → DISPATCHED and blood units RESERVED → TRANSFERRED.
    All units must still be RESERVED; fails entirely if any unit is not.
    """
    transfer = await get_transfer_by_id(db, transfer_id)

    if transfer.status != TransferStatus.DRAFT:
        raise InvalidStatusTransitionException(
            f"Cannot dispatch transfer in status {transfer.status.value}"
        )

    if transfer.sender_organization_id != sender_organization_id:
        raise PermissionDeniedException("Only the sender organization can dispatch a transfer")

    # Lock all units for atomic update
    unit_ids = [item.blood_unit_id for item in transfer.items]
    units_result = await db.execute(
        select(BloodUnit).filter(BloodUnit.id.in_(unit_ids)).with_for_update()
    )
    units = list(units_result.scalars().all())

    for unit in units:
        if unit.status != BloodUnitStatus.RESERVED:
            raise InvalidStatusTransitionException(
                f"Blood unit {unit.unit_number} is no longer reserved (status: {unit.status.value}). "
                f"Transfer cannot be dispatched."
            )
        unit.status = BloodUnitStatus.TRANSFERRED
        db.add(unit)

    transfer.status = TransferStatus.DISPATCHED
    transfer.dispatched_at = datetime.now(timezone.utc)
    db.add(transfer)

    # Create notifications for receiver
    from app.services.notification_service import create_notification_record
    from app.models.system import NotificationType
    from app.models.users import User
    # Notify all users of the receiver organization
    receiver_users = (await db.execute(
        select(User).filter(User.organization_id == transfer.receiver_organization_id)
    )).scalars().all()
    for user in receiver_users:
        await create_notification_record(
            db=db,
            user_id=user.id,
            title="Transfer Dispatched",
            message=f"A blood transfer (tracking: {transfer.tracking_number}) has been dispatched to your organization.",
            notification_type=NotificationType.TRANSFER,
        )

    await db.commit()
    return await get_transfer_by_id(db, transfer.id)


async def receive_transfer(
    db: AsyncSession,
    transfer_id: uuid.UUID,
    receiver_organization_id: uuid.UUID,
    actor_user_id: Optional[uuid.UUID] = None,
) -> Transfer:
    """
    Receive a dispatched transfer.

    Changes transfer status DISPATCHED → RECEIVED.
    Updates blood unit ownership to receiver and status to AVAILABLE.
    """
    transfer = await get_transfer_by_id(db, transfer_id)

    if transfer.status != TransferStatus.DISPATCHED:
        raise InvalidStatusTransitionException(
            f"Cannot receive transfer in status {transfer.status.value}"
        )

    if transfer.receiver_organization_id != receiver_organization_id:
        raise PermissionDeniedException("Only the receiver organization can confirm receipt")

    # Lock and update all blood units
    unit_ids = [item.blood_unit_id for item in transfer.items]
    units_result = await db.execute(
        select(BloodUnit).filter(BloodUnit.id.in_(unit_ids)).with_for_update()
    )
    units = list(units_result.scalars().all())

    for unit in units:
        if unit.status != BloodUnitStatus.TRANSFERRED:
            raise InvalidStatusTransitionException(
                f"Blood unit {unit.unit_number} is not in transferred status"
            )
        # Transfer ownership and mark available
        unit.organization_id = receiver_organization_id
        unit.status = BloodUnitStatus.AVAILABLE
        db.add(unit)

    transfer.status = TransferStatus.RECEIVED
    transfer.received_at = datetime.now(timezone.utc)
    db.add(transfer)

    # Update linked blood request if applicable
    if transfer.request_id:
        request = (await db.execute(
            select(BloodRequest).filter(BloodRequest.id == transfer.request_id)
        )).scalars().first()
        if request and request.status in [RequestStatus.APPROVED, RequestStatus.PARTIALLY_FULFILLED]:
            # Count total units fulfilled across all transfers for this request
            from sqlalchemy import func
            fulfilled_count_result = await db.execute(
                select(func.count(TransferItem.id))
                .join(Transfer, TransferItem.transfer_id == Transfer.id)
                .filter(
                    Transfer.request_id == transfer.request_id,
                    Transfer.status == TransferStatus.RECEIVED,
                )
            )
            fulfilled_count = fulfilled_count_result.scalar() or 0
            if fulfilled_count >= request.units_requested:
                request.status = RequestStatus.FULFILLED
            else:
                request.status = RequestStatus.PARTIALLY_FULFILLED
            db.add(request)

    # Notifications for sender
    from app.services.notification_service import create_notification_record
    from app.models.system import NotificationType
    from app.models.users import User
    sender_users = (await db.execute(
        select(User).filter(User.organization_id == transfer.sender_organization_id)
    )).scalars().all()
    for user in sender_users:
        await create_notification_record(
            db=db,
            user_id=user.id,
            title="Transfer Received",
            message=f"Transfer {transfer.tracking_number} has been received by the destination.",
            notification_type=NotificationType.TRANSFER,
        )

    # Create audit record
    from app.services.audit_service import create_audit_log
    await create_audit_log(
        db=db,
        user_id=actor_user_id,
        action="TRANSFER_RECEIVED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        new_values={
            "tracking_number": transfer.tracking_number,
            "units_received": len(units),
            "receiver_organization_id": str(receiver_organization_id),
        },
    )

    await db.commit()
    return await get_transfer_by_id(db, transfer.id)


async def cancel_transfer(
    db: AsyncSession,
    transfer_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> Transfer:
    """
    Cancel a DRAFT transfer. Releases reserved units back to AVAILABLE.
    """
    transfer = await get_transfer_by_id(db, transfer_id)

    if transfer.status != TransferStatus.DRAFT:
        raise InvalidStatusTransitionException(
            f"Cannot cancel transfer in status {transfer.status.value}. Only DRAFT transfers can be cancelled."
        )

    if transfer.sender_organization_id != organization_id:
        raise PermissionDeniedException("Only the sender organization can cancel a transfer")

    # Release reserved units
    unit_ids = [item.blood_unit_id for item in transfer.items]
    units_result = await db.execute(
        select(BloodUnit).filter(BloodUnit.id.in_(unit_ids)).with_for_update()
    )
    units = list(units_result.scalars().all())

    for unit in units:
        if unit.status == BloodUnitStatus.RESERVED:
            unit.status = BloodUnitStatus.AVAILABLE
            db.add(unit)

    transfer.status = TransferStatus.CANCELLED
    db.add(transfer)
    await db.commit()
    return await get_transfer_by_id(db, transfer.id)
