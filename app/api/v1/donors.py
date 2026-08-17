from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.users import User
from app.schemas.donors import DonorResponse, DonorUpdate
from app.services import donor_service

router = APIRouter()


@router.get("/me", response_model=DonorResponse)
async def read_donor_me(
    current_user: User = Depends(deps.require_donor),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve donor profile of the currently logged-in donor-user."""
    donor = await donor_service.get_donor_by_user_id(db=db, user_id=current_user.id)
    return donor


@router.patch("/me", response_model=DonorResponse)
async def update_donor_me(
    request: DonorUpdate,
    current_user: User = Depends(deps.require_donor),
    db: AsyncSession = Depends(get_db),
):
    """Update donor profile parameters for the currently logged-in donor-user."""
    # Prevent regular donors from changing their own eligibility
    request_data = request.model_dump(exclude_unset=True)
    if "is_eligible" in request_data:
        from app.models.users import UserRole
        if current_user.role != UserRole.ADMIN:
            from app.core.exceptions import PermissionDeniedException
            raise PermissionDeniedException("Only Administrators can modify eligibility status")

    donor = await donor_service.update_donor_profile(
        db=db, user_id=current_user.id, donor_in=request
    )
    return donor
