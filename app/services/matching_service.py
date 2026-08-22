"""Intelligent Blood Matching Engine Service.

Provides a rule-based, deterministic matching algorithm for ranking candidate blood sources
(Blood Banks, Hospitals with surplus inventory, and Individual Donors) based on:
1. Blood compatibility (database compatibility matrix)
2. Inventory availability / sufficient units
3. Geodetic distance (Haversine formula)
4. Urgency / Priority weighting
5. Source verification status & Expiry prioritization (FEFO)
"""
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import RecordNotFoundException
from app.intelligence.geo import haversine_km
from app.models.blood_requests import BloodRequest, RequestPriority
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.donors import Donor
from app.models.organizations import Organization, OrganizationType
from app.models.reference_tables import BloodCompatibility, BloodComponent, BloodGroup
from app.models.users import User
from app.schemas.matching import (
    MatchRequestInput,
    MatchResultItem,
    MatchSourceType,
    MatchType,
    MatchingEngineResponse,
)
from app.services import compatibility_service


def calculate_match_score(
    is_exact_match: bool,
    available_units: int,
    units_requested: int,
    distance_km: float,
    is_verified: bool,
    priority: RequestPriority,
    has_expiring_soon_units: bool = False,
    radius_km: float = 50.0,
) -> Tuple[float, List[str]]:
    """
    Calculate deterministic match score (0-100) and generate human-readable reasons.
    """
    reasons: List[str] = []

    # 1. Compatibility Score (35% base weight)
    if is_exact_match:
        compat_score = 100.0
        reasons.append("✓ Exact Blood Group Match")
    else:
        compat_score = 85.0
        reasons.append("✓ Compatible Blood Group Match")

    # 2. Availability Score (30% base weight)
    ratio = min(1.0, available_units / max(1, units_requested))
    avail_score = ratio * 100.0
    if available_units >= units_requested:
        reasons.append(f"✓ Sufficient stock ({available_units} units available)")
    else:
        reasons.append(f"⚠ Partial stock ({available_units}/{units_requested} units available)")

    # 3. Distance Score (25% base weight)
    if distance_km <= 2.0:
        dist_score = 100.0
        reasons.append(f"✓ Extremely nearby ({distance_km:.1f} km)")
    elif distance_km <= radius_km:
        # Linear decay from 100 at 2km down to 20 at radius_km
        effective_range = max(1.0, radius_km - 2.0)
        dist_score = max(20.0, 100.0 - ((distance_km - 2.0) / effective_range) * 80.0)
        reasons.append(f"✓ Nearby ({distance_km:.1f} km)")
    else:
        dist_score = max(0.0, 20.0 - (distance_km - radius_km) * 0.5)
        reasons.append(f"⚠ Distant location ({distance_km:.1f} km)")

    # 4. Verification Score (10% base weight)
    if is_verified:
        verif_score = 100.0
        reasons.append("✓ Verified Source")
    else:
        verif_score = 60.0
        reasons.append("⚠ Unverified Source")

    # Dynamic Weighting based on Urgency
    if priority in (RequestPriority.CRITICAL, RequestPriority.URGENT):
        w_compat = 0.30
        w_avail = 0.25
        w_dist = 0.35  # Heavily boost proximity for emergency critical requests
        w_verif = 0.10
    else:
        w_compat = 0.35
        w_avail = 0.30
        w_dist = 0.25
        w_verif = 0.10

    raw_score = (
        (compat_score * w_compat)
        + (avail_score * w_avail)
        + (dist_score * w_dist)
        + (verif_score * w_verif)
    )

    # 5. Bonus: Inventory near expiry bonus (prioritize FEFO to prevent wastage)
    if has_expiring_soon_units:
        raw_score = min(100.0, raw_score + 5.0)
        reasons.append("⚡ Prioritizes inventory units near expiry (prevents wastage)")

    final_score = round(min(100.0, max(0.0, raw_score)), 1)
    return final_score, reasons


async def find_matches(
    db: AsyncSession,
    input_data: MatchRequestInput,
) -> MatchingEngineResponse:
    """
    Execute Intelligent Blood Matching Engine for given request criteria.
    """
    # 1. Resolve Recipient Blood Group
    recipient_group: Optional[BloodGroup] = None
    if input_data.blood_group_id:
        res = await db.execute(select(BloodGroup).where(BloodGroup.id == input_data.blood_group_id))
        recipient_group = res.scalars().first()
    elif input_data.blood_group_code:
        res = await db.execute(select(BloodGroup).where(BloodGroup.code == input_data.blood_group_code))
        recipient_group = res.scalars().first()

    if not recipient_group:
        raise RecordNotFoundException("Recipient blood group not found")

    # 2. Resolve Blood Component
    component: Optional[BloodComponent] = None
    if input_data.blood_component_id:
        res = await db.execute(select(BloodComponent).where(BloodComponent.id == input_data.blood_component_id))
        component = res.scalars().first()
    elif input_data.blood_component_code:
        res = await db.execute(select(BloodComponent).where(BloodComponent.code == input_data.blood_component_code))
        component = res.scalars().first()

    if not component:
        # Default to Whole Blood if component not specified
        res = await db.execute(select(BloodComponent).where(BloodComponent.code == "WHOLE_BLOOD"))
        component = res.scalars().first()
        if not component:
            raise RecordNotFoundException("Blood component not found")

    # 3. Resolve Request Location
    req_lat = input_data.latitude
    req_lon = input_data.longitude

    if (req_lat is None or req_lon is None) and input_data.organization_id:
        org_res = await db.execute(select(Organization).where(Organization.id == input_data.organization_id))
        org = org_res.scalars().first()
        if org and org.latitude is not None and org.longitude is not None:
            req_lat = float(org.latitude)
            req_lon = float(org.longitude)

    # Fallback to default city center (0.0, 0.0) if missing
    center_lat = req_lat if req_lat is not None else 0.0
    center_lon = req_lon if req_lon is not None else 0.0

    # 4. Get Compatible Donor Blood Group IDs
    compatible_group_ids = await compatibility_service.get_compatible_donor_group_ids(
        db=db,
        recipient_blood_group_id=recipient_group.id,
        component_code=component.code,
    )

    if not compatible_group_ids:
        return MatchingEngineResponse(
            recipient_blood_group=recipient_group.name,
            requested_component=component.name,
            units_requested=input_data.units_requested,
            priority=input_data.priority,
            request_latitude=req_lat,
            request_longitude=req_lon,
            total_matches_found=0,
            matches=[],
        )

    # Build Map of Blood Group IDs -> Code / Name
    bg_res = await db.execute(select(BloodGroup).where(BloodGroup.id.in_(compatible_group_ids)))
    bg_map = {bg.id: bg for bg in bg_res.scalars().all()}

    results: List[MatchResultItem] = []
    now_utc = datetime.now(timezone.utc)

    # -------------------------------------------------------------------------
    # SOURCE TYPE A & B: Blood Banks & Hospitals (Inventory Sources)
    # -------------------------------------------------------------------------
    units_query = (
        select(BloodUnit)
        .options(
            selectinload(BloodUnit.organization),
            selectinload(BloodUnit.blood_group),
        )
        .where(
            BloodUnit.status == BloodUnitStatus.AVAILABLE,
            BloodUnit.blood_component_id == component.id,
            BloodUnit.blood_group_id.in_(compatible_group_ids),
            BloodUnit.expiry_date > now_utc,
        )
    )
    units_res = await db.execute(units_query)
    units = units_res.scalars().all()

    # Group units by organization & donor blood group
    org_groups: dict[Tuple[uuid.UUID, uuid.UUID], List[BloodUnit]] = {}
    for unit in units:
        if unit.organization and unit.organization.latitude is not None and unit.organization.longitude is not None:
            key = (unit.organization_id, unit.blood_group_id)
            org_groups.setdefault(key, []).append(unit)

    for (org_id, group_id), group_units in org_groups.items():
        sample_unit = group_units[0]
        org = sample_unit.organization
        org_lat = float(org.latitude) if org.latitude is not None else 0.0
        org_lon = float(org.longitude) if org.longitude is not None else 0.0

        dist = haversine_km(center_lat, center_lon, org_lat, org_lon)
        if dist > input_data.radius_km * 2:  # allow search range
            continue

        is_exact = (group_id == recipient_group.id)
        match_type = MatchType.EXACT_MATCH if is_exact else MatchType.COMPATIBLE_MATCH
        source_type = (
            MatchSourceType.BLOOD_BANK
            if org.organization_type == OrganizationType.BLOOD_BANK
            else MatchSourceType.HOSPITAL
        )

        # Check for units expiring soon (within 7 days)
        expiring_soon = any(
            (u.expiry_date - now_utc).days <= 7 for u in group_units
        )

        score, reasons = calculate_match_score(
            is_exact_match=is_exact,
            available_units=len(group_units),
            units_requested=input_data.units_requested,
            distance_km=dist,
            is_verified=org.is_verified,
            priority=input_data.priority,
            has_expiring_soon_units=expiring_soon,
            radius_km=input_data.radius_km,
        )

        results.append(
            MatchResultItem(
                source_type=source_type,
                source_id=org.id,
                source_name=org.name,
                blood_group=sample_unit.blood_group.name if sample_unit.blood_group else "Unknown",
                component=component.name,
                available_units=len(group_units),
                distance_km=round(dist, 2),
                match_score=score,
                match_type=match_type,
                is_verified=org.is_verified,
                reasons=reasons,
                contact_phone=org.phone,
                address=org.address,
                latitude=org_lat,
                longitude=org_lon,
            )
        )

    # -------------------------------------------------------------------------
    # SOURCE TYPE C: Individual Donors
    # -------------------------------------------------------------------------
    donors_query = (
        select(Donor)
        .options(selectinload(Donor.blood_group), selectinload(Donor.user))
        .join(User, Donor.user_id == User.id)
        .where(
            Donor.is_eligible == True,  # noqa: E712
            User.is_active == True,      # noqa: E712
            Donor.blood_group_id.in_(compatible_group_ids),
            Donor.latitude.isnot(None),
            Donor.longitude.isnot(None),
        )
    )
    donors_res = await db.execute(donors_query)
    donors = donors_res.scalars().all()

    for donor in donors:
        d_lat = float(donor.latitude) if donor.latitude is not None else 0.0
        d_lon = float(donor.longitude) if donor.longitude is not None else 0.0

        dist = haversine_km(center_lat, center_lon, d_lat, d_lon)
        if dist > input_data.radius_km * 2:
            continue

        is_exact = (donor.blood_group_id == recipient_group.id)
        match_type = MatchType.EXACT_MATCH if is_exact else MatchType.COMPATIBLE_MATCH
        is_verif = donor.user.is_verified if donor.user else False

        score, reasons = calculate_match_score(
            is_exact_match=is_exact,
            available_units=1,  # 1 donor = 1 potential unit
            units_requested=input_data.units_requested,
            distance_km=dist,
            is_verified=is_verif,
            priority=input_data.priority,
            has_expiring_soon_units=False,
            radius_km=input_data.radius_km,
        )

        results.append(
            MatchResultItem(
                source_type=MatchSourceType.DONOR,
                source_id=donor.id,
                source_name=donor.full_name,
                blood_group=donor.blood_group.name if donor.blood_group else "Unknown",
                component=component.name,
                available_units=1,
                distance_km=round(dist, 2),
                match_score=score,
                match_type=match_type,
                is_verified=is_verif,
                reasons=reasons,
                contact_phone=donor.phone,
                address=donor.address,
                latitude=d_lat,
                longitude=d_lon,
            )
        )

    # 5. Rank Results: Primary by match_score DESC, Secondary by distance_km ASC
    results.sort(key=lambda item: (-item.match_score, item.distance_km))

    # Apply Limit
    limited_results = results[: input_data.limit]

    return MatchingEngineResponse(
        recipient_blood_group=recipient_group.name,
        requested_component=component.name,
        units_requested=input_data.units_requested,
        priority=input_data.priority,
        request_latitude=req_lat,
        request_longitude=req_lon,
        total_matches_found=len(results),
        matches=limited_results,
    )


async def find_matches_for_request(
    db: AsyncSession,
    request_id: uuid.UUID,
    radius_km: float = 50.0,
    limit: int = 20,
) -> MatchingEngineResponse:
    """
    Execute matching engine using an existing BloodRequest database record ID.
    """
    req_query = (
        select(BloodRequest)
        .options(
            selectinload(BloodRequest.requesting_organization),
            selectinload(BloodRequest.blood_group),
            selectinload(BloodRequest.blood_component),
        )
        .where(BloodRequest.id == request_id)
    )
    res = await db.execute(req_query)
    req = res.scalars().first()

    if not req:
        raise RecordNotFoundException(f"Blood request with ID {request_id} not found")

    lat: Optional[float] = None
    lon: Optional[float] = None
    if req.requesting_organization and req.requesting_organization.latitude is not None:
        lat = float(req.requesting_organization.latitude)
        lon = float(req.requesting_organization.longitude)

    input_data = MatchRequestInput(
        blood_group_id=req.blood_group_id,
        blood_component_id=req.blood_component_id,
        units_requested=req.units_requested,
        priority=req.priority,
        latitude=lat,
        longitude=lon,
        organization_id=req.requesting_organization_id,
        radius_km=radius_km,
        limit=limit,
    )

    response = await find_matches(db, input_data)
    response.request_id = req.id
    return response
