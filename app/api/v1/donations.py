import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.api import deps
from app.db.session import get_db
from app.models.donations import Donation, DonationStatus
from app.schemas.donations import DonationCreate, DonationResponse, DonationStatusUpdate
from app.services import donation_service

router = APIRouter()


@router.post("", response_model=DonationResponse, status_code=status.HTTP_201_CREATED)
async def create_donation(
    request: DonationCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Create a new donation entry. Checks donor profile eligibility. Restrict to organizations or Admin."""
    donation = await donation_service.create_donation_record(db=db, donation_in=request)
    return donation


@router.get("/my", response_model=List[DonationResponse])
@router.get("/me", response_model=List[DonationResponse])
@router.get("", response_model=List[DonationResponse])
async def read_donations(
    donor_id: Optional[uuid.UUID] = Query(None),
    status: Optional[DonationStatus] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.get_current_user),
):
    """List donations. Automatically scopes DONOR users to their own donation history."""
    query = select(Donation)
    from app.models.users import UserRole

    if current_user.role == UserRole.DONOR:
        from app.services.donor_service import get_donor_by_user_id
        from app.core.exceptions import RecordNotFoundException, PermissionDeniedException

        try:
            donor_record = await get_donor_by_user_id(db, current_user.id)
        except RecordNotFoundException:
            return []

        if donor_id and donor_id != donor_record.id:
            raise PermissionDeniedException("Not authorized to inspect another donor's records")

        query = query.filter(Donation.donor_id == donor_record.id)
    elif donor_id:
        query = query.filter(Donation.donor_id == donor_id)

    if status:
        query = query.filter(Donation.status == status)

    query = query.offset(skip).limit(limit).order_by(Donation.donation_date.desc())
    result = await db.execute(query)
    return list(result.scalars().all())


@router.get("/{id}", response_model=DonationResponse)
async def read_donation(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.get_current_user),
):
    """Retrieve details of a single donation record by ID."""
    donation = await donation_service.get_donation_by_id(db=db, donation_id=id)

    # Restrict Donor to their own donation
    from app.models.users import UserRole
    if current_user.role == UserRole.DONOR:
        from app.services.donor_service import get_donor_by_user_id
        donor_record = await get_donor_by_user_id(db, current_user.id)
        if donation.donor_id != donor_record.id:
            from app.core.exceptions import PermissionDeniedException
            raise PermissionDeniedException("Not authorized to view this donation record")

    return donation


@router.patch("/{id}/status", response_model=DonationResponse)
async def update_donation(
    id: uuid.UUID,
    request: DonationStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(deps.require_organization),
):
    """Perform a status transition on a donation record. Restrict to organizations or Admin."""
    # Ensure receiving organization matches the current user's organization or is Admin
    from app.models.users import UserRole
    donation = await donation_service.get_donation_by_id(db=db, donation_id=id)
    if current_user.role != UserRole.ADMIN and current_user.organization_id != donation.organization_id:
        from app.core.exceptions import PermissionDeniedException
        raise PermissionDeniedException("Not authorized to update donations for another facility")

    updated = await donation_service.transition_donation_status(
        db=db, donation_id=id, update=request
    )
    return updated
