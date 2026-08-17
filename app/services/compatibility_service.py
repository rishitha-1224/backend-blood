import uuid
from typing import List
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reference_tables import BloodCompatibility


async def get_compatible_donor_group_ids(
    db: AsyncSession, recipient_blood_group_id: uuid.UUID, component_code: str
) -> List[uuid.UUID]:
    """Retrieve donor blood group IDs that are compatible with the recipient blood group and component type."""
    # Look up compatibility records matching recipient group
    # We match component_code or "ALL"
    query = select(BloodCompatibility.donor_blood_group_id).filter(
        BloodCompatibility.recipient_blood_group_id == recipient_blood_group_id,
        BloodCompatibility.is_compatible == True,
        BloodCompatibility.component_type.in_([component_code, "ALL"]),
    )

    result = await db.execute(query)
    return list(result.scalars().all())


async def check_compatibility(
    db: AsyncSession,
    donor_blood_group_id: uuid.UUID,
    recipient_blood_group_id: uuid.UUID,
    component_code: str,
) -> bool:
    """Return True if the donor's blood is compatible with the recipient for a given component type."""
    query = select(BloodCompatibility.id).filter(
        BloodCompatibility.donor_blood_group_id == donor_blood_group_id,
        BloodCompatibility.recipient_blood_group_id == recipient_blood_group_id,
        BloodCompatibility.is_compatible == True,
        BloodCompatibility.component_type.in_([component_code, "ALL"]),
    )
    result = await db.execute(query)
    return result.scalars().first() is not None
