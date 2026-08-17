import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import RecordNotFoundException
from app.models.donors import Donor
from app.schemas.donors import DonorUpdate


async def get_donor_by_user_id(db: AsyncSession, user_id: uuid.UUID) -> Donor:
    """Retrieve donor profile associated with user ID, preloading blood group."""
    result = await db.execute(
        select(Donor)
        .options(selectinload(Donor.blood_group))
        .filter(Donor.user_id == user_id)
    )
    donor = result.scalars().first()
    if not donor:
        raise RecordNotFoundException("Donor profile not found")
    return donor


async def update_donor_profile(
    db: AsyncSession, user_id: uuid.UUID, donor_in: DonorUpdate
) -> Donor:
    """Update donor profile parameters like name, address, and eligibility status."""
    donor = await get_donor_by_user_id(db, user_id)

    update_data = donor_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(donor, field, value)

    db.add(donor)
    await db.commit()
    await db.refresh(donor)
    return donor
