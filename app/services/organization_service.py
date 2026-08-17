import uuid
from typing import List, Optional
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import RecordNotFoundException
from app.models.organizations import BloodBank, Hospital, Organization, OrganizationType
from app.schemas.organizations import OrganizationUpdate


async def get_organization_by_id(db: AsyncSession, org_id: uuid.UUID) -> Organization:
    """Retrieve organization with hospital/blood-bank profiles preloaded."""
    result = await db.execute(
        select(Organization)
        .options(
            selectinload(Organization.hospital),
            selectinload(Organization.blood_bank),
        )
        .filter(Organization.id == org_id)
    )
    org = result.scalars().first()
    if not org:
        raise RecordNotFoundException("Organization not found")
    return org


async def list_organizations(
    db: AsyncSession, org_type: Optional[OrganizationType] = None, skip: int = 0, limit: int = 100
) -> List[Organization]:
    """List organizations with option to filter by type."""
    query = select(Organization).options(
        selectinload(Organization.hospital),
        selectinload(Organization.blood_bank),
    )
    if org_type:
        query = query.filter(Organization.organization_type == org_type)
    query = query.offset(skip).limit(limit)

    result = await db.execute(query)
    return list(result.scalars().all())


async def update_organization_details(
    db: AsyncSession, org_id: uuid.UUID, org_in: OrganizationUpdate
) -> Organization:
    """Update organization attributes and specialized hospital/blood bank profiles."""
    org = await get_organization_by_id(db, org_id)

    # General Updates
    update_data = org_in.model_dump(exclude_unset=True)
    general_fields = ["name", "address", "phone", "latitude", "longitude", "is_verified"]
    for field in general_fields:
        if field in update_data:
            setattr(org, field, update_data[field])

    # Specialized Profile Updates
    if org.organization_type == OrganizationType.HOSPITAL and org.hospital:
        hospital_fields = ["beds_count", "has_icu", "has_trauma", "surgical_volume_monthly"]
        for field in hospital_fields:
            if field in update_data and update_data[field] is not None:
                setattr(org.hospital, field, update_data[field])
    elif org.organization_type == OrganizationType.BLOOD_BANK and org.blood_bank:
        bank_fields = ["storage_capacity_liters", "operating_hours"]
        for field in bank_fields:
            if field in update_data and update_data[field] is not None:
                setattr(org.blood_bank, field, update_data[field])

    db.add(org)
    await db.commit()
    await db.refresh(org)
    return org


async def search_nearby_organizations(
    db: AsyncSession,
    latitude: float,
    longitude: float,
    org_type: Optional[OrganizationType] = None,
    radius_km: float = 50.0,
) -> List[tuple[Organization, float]]:
    """Query nearby organizations ordered by geolocation proximity using PostgreSQL Haversine formula."""
    # Build secure clamped SQL Haversine query
    acos_val = (
        func.cos(func.radians(latitude))
        * func.cos(func.radians(Organization.latitude))
        * func.cos(func.radians(Organization.longitude) - func.radians(longitude))
        + func.sin(func.radians(latitude))
        * func.sin(func.radians(Organization.latitude))
    )
    clamped_acos = func.least(1.0, func.greatest(-1.0, acos_val))
    distance_column = (6371.0 * func.acos(clamped_acos)).label("distance_km")

    # Select organization + distance label
    query = (
        select(Organization, distance_column)
        .options(
            selectinload(Organization.hospital),
            selectinload(Organization.blood_bank),
        )
        .filter(Organization.latitude.isnot(None), Organization.longitude.isnot(None))
    )

    if org_type:
        query = query.filter(Organization.organization_type == org_type)

    # Wrap in subquery or query direct, filtering on distance
    query = query.filter(6371.0 * func.acos(clamped_acos) <= radius_km).order_by(
        distance_column
    )

    result = await db.execute(query)
    # Returns rows containing (Organization tuple, distance_km float)
    return list(result.all())
