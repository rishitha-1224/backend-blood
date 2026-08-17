"""Geolocation Service — nearby organizations and compatible inventory search."""
import uuid
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.organizations import Organization, OrganizationType
from app.models.reference_tables import BloodComponent
from app.services import compatibility_service


async def search_nearby_compatible_inventory(
    db: AsyncSession,
    latitude: float,
    longitude: float,
    recipient_blood_group_id: uuid.UUID,
    blood_component_id: uuid.UUID,
    radius_km: float = 50.0,
    limit: int = 20,
) -> List[dict]:
    """
    Search for nearby organizations that have compatible available blood inventory.

    1. Find compatible donor blood group IDs
    2. Query available blood units matching component + compatible groups
    3. Join with organization lat/lon and compute distances
    4. Filter by radius and sort by distance
    """
    # 1. Get component code
    comp_result = await db.execute(
        select(BloodComponent).filter(BloodComponent.id == blood_component_id)
    )
    component = comp_result.scalars().first()
    if not component:
        return []

    # 2. Get compatible donor group IDs
    compatible_group_ids = await compatibility_service.get_compatible_donor_group_ids(
        db=db,
        recipient_blood_group_id=recipient_blood_group_id,
        component_code=component.code,
    )
    if not compatible_group_ids:
        return []

    # 3. Build Haversine distance expression
    acos_val = (
        func.cos(func.radians(latitude))
        * func.cos(func.radians(Organization.latitude))
        * func.cos(func.radians(Organization.longitude) - func.radians(longitude))
        + func.sin(func.radians(latitude))
        * func.sin(func.radians(Organization.latitude))
    )
    clamped_acos = func.least(1.0, func.greatest(-1.0, acos_val))
    distance_column = (6371.0 * func.acos(clamped_acos)).label("distance_km")

    # 4. Query: count available compatible units per organization, with distance
    query = (
        select(
            Organization.id.label("organization_id"),
            Organization.name.label("organization_name"),
            Organization.organization_type,
            Organization.address,
            Organization.phone,
            Organization.latitude,
            Organization.longitude,
            func.count(BloodUnit.id).label("available_units"),
            distance_column,
        )
        .join(BloodUnit, BloodUnit.organization_id == Organization.id)
        .filter(
            BloodUnit.status == BloodUnitStatus.AVAILABLE,
            BloodUnit.blood_component_id == blood_component_id,
            BloodUnit.blood_group_id.in_(compatible_group_ids),
            Organization.latitude.isnot(None),
            Organization.longitude.isnot(None),
        )
        .group_by(
            Organization.id,
            Organization.name,
            Organization.organization_type,
            Organization.address,
            Organization.phone,
            Organization.latitude,
            Organization.longitude,
        )
        .having(func.count(BloodUnit.id) > 0)
        .order_by(distance_column)
        .limit(limit)
    )

    # Filter by radius
    query = query.having(6371.0 * func.acos(clamped_acos) <= radius_km)

    result = await db.execute(query)
    rows = result.all()

    return [
        {
            "organization_id": row.organization_id,
            "organization_name": row.organization_name,
            "organization_type": row.organization_type.value if row.organization_type else None,
            "address": row.address,
            "phone": row.phone,
            "latitude": float(row.latitude) if row.latitude else None,
            "longitude": float(row.longitude) if row.longitude else None,
            "available_units": row.available_units,
            "distance_km": round(float(row.distance_km), 2),
        }
        for row in rows
    ]
