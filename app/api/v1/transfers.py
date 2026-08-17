"""Transfers API router — transfer lifecycle endpoints with authorization."""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.core.exceptions import PermissionDeniedException
from app.db.session import get_db
from app.models.transfers import TransferStatus
from app.models.users import User, UserRole
from app.schemas.transfers import TransferCreate, TransferDetailResponse, TransferResponse
from app.services import audit_service, transfer_service

router = APIRouter()


@router.post("", response_model=TransferDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_transfer(
    request: TransferCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Create a new transfer (DRAFT) sending blood units from the caller's organization.

    The sender is always the current user's own organization.
    Validates receiver existence, sender != receiver, unit ownership, AVAILABLE status,
    no expiry, no duplicates, and (optionally) that linked blood request is valid.
    """
    sender_org_id = current_user.organization_id
    if sender_org_id is None:
        raise PermissionDeniedException(
            "Transfers must be created on behalf of an organization the user belongs to"
        )

    transfer = await transfer_service.create_transfer(
        db=db,
        transfer_in=request,
        sender_organization_id=sender_org_id,
    )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="TRANSFER_CREATED",
        entity_type="transfer",
        entity_id=str(transfer.id),
        new_values={
            "tracking_number": transfer.tracking_number,
            "sender_organization_id": str(sender_org_id),
            "receiver_organization_id": str(transfer.receiver_organization_id),
            "units": [str(u) for u in request.blood_unit_ids],
        },
    )
    await db.commit()
    return transfer


@router.get("", response_model=List[TransferResponse])
async def list_transfers(
    organization_id: Optional[uuid.UUID] = Query(None),
    status_: Optional[TransferStatus] = Query(None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """List transfers. Non-admins are restricted to transfers they sent or received."""
    if current_user.role != UserRole.ADMIN:
        organization_id = current_user.organization_id

    transfers = await transfer_service.list_transfers(
        db=db,
        organization_id=organization_id,
        status=status_,
        skip=skip,
        limit=limit,
    )
    return transfers


@router.get("/{id}", response_model=TransferDetailResponse)
async def read_transfer(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Retrieve full transfer details including individual blood units."""
    transfer = await transfer_service.get_transfer_by_id(db=db, transfer_id=id)

    if current_user.role != UserRole.ADMIN:
        if (
            transfer.sender_organization_id != current_user.organization_id
            and transfer.receiver_organization_id != current_user.organization_id
        ):
            raise PermissionDeniedException("Not authorized to view this transfer")
    return transfer


@router.post("/{id}/dispatch", response_model=TransferDetailResponse)
async def dispatch_transfer(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Dispatch a DRAFT transfer (sender only). Units move RESERVED -> TRANSFERRED."""
    transfer = await transfer_service.dispatch_transfer(
        db=db, transfer_id=id, sender_organization_id=current_user.organization_id
    )
    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="TRANSFER_DISPATCHED",
        entity_type="transfer",
        entity_id=str(id),
        new_values={"tracking_number": transfer.tracking_number},
    )
    await db.commit()
    return transfer


@router.post("/{id}/receive", response_model=TransferDetailResponse)
async def receive_transfer(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Confirm receipt of a DISPATCHED transfer (receiver only). Units -> AVAILABLE under receiver."""
    transfer = await transfer_service.receive_transfer(
        db=db,
        transfer_id=id,
        receiver_organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
    )
    return transfer


@router.post("/{id}/cancel", response_model=TransferDetailResponse)
async def cancel_transfer(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Cancel a DRAFT transfer (sender only). Releases RESERVED units back to AVAILABLE."""
    transfer = await transfer_service.cancel_transfer(
        db=db, transfer_id=id, organization_id=current_user.organization_id
    )
    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="TRANSFER_CANCELLED",
        entity_type="transfer",
        entity_id=str(id),
        new_values={"tracking_number": transfer.tracking_number},
    )
    await db.commit()
    return transfer