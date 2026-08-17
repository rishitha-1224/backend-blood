"""Blood Request Service — state transitions, hospital verification, and lifecycle management."""
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    InvalidStatusTransitionException,
    PermissionDeniedException,
    RecordNotFoundException,
)
from app.models.blood_requests import BloodRequest, RequestPriority, RequestStatus
from app.models.donors import Donor
from app.models.organizations import Organization
from app.models.reference_tables import BloodComponent, BloodGroup
from app.models.system import NotificationType
from app.schemas.blood_requests import (
    BloodRequestCreate,
    BloodRequestStatusUpdate,
    HospitalVerificationApprove,
    HospitalVerificationReject,
    PatientBloodRequestCreate,
)
from app.services import notification_service

# Valid state transitions map
VALID_TRANSITIONS: dict[RequestStatus, list[RequestStatus]] = {
    RequestStatus.PENDING_VERIFICATION: [
        RequestStatus.VERIFIED,
        RequestStatus.MATCHING_DONORS,
        RequestStatus.REJECTED,
        RequestStatus.CANCELLED,
    ],
    RequestStatus.VERIFIED: [
        RequestStatus.MATCHING_DONORS,
        RequestStatus.DONOR_ACCEPTED,
        RequestStatus.DONOR_FOUND,
        RequestStatus.CANCELLED,
        RequestStatus.EXPIRED,
    ],
    RequestStatus.MATCHING_DONORS: [
        RequestStatus.DONOR_ACCEPTED,
        RequestStatus.DONOR_FOUND,
        RequestStatus.BLOOD_COLLECTED,
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
        RequestStatus.EXPIRED,
    ],
    RequestStatus.DONOR_ACCEPTED: [
        RequestStatus.DONOR_FOUND,
        RequestStatus.BLOOD_COLLECTED,
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
    ],
    RequestStatus.DONOR_FOUND: [
        RequestStatus.BLOOD_COLLECTED,
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
    ],
    RequestStatus.BLOOD_COLLECTED: [
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
    ],
    RequestStatus.FULFILLED: [],
    RequestStatus.REJECTED: [],
    RequestStatus.CANCELLED: [],
    RequestStatus.EXPIRED: [],
    # Legacy transitions
    RequestStatus.PENDING: [
        RequestStatus.APPROVED,
        RequestStatus.REJECTED,
        RequestStatus.CANCELLED,
        RequestStatus.VERIFIED,
        RequestStatus.MATCHING_DONORS,
    ],
    RequestStatus.APPROVED: [
        RequestStatus.PARTIALLY_FULFILLED,
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
        RequestStatus.MATCHING_DONORS,
    ],
    RequestStatus.PARTIALLY_FULFILLED: [
        RequestStatus.FULFILLED,
        RequestStatus.CANCELLED,
    ],
}


async def get_request_by_id(db: AsyncSession, request_id: uuid.UUID) -> BloodRequest:
    """Retrieve a blood request with related entities preloaded."""
    result = await db.execute(
        select(BloodRequest)
        .options(
            selectinload(BloodRequest.blood_group),
            selectinload(BloodRequest.blood_component),
            selectinload(BloodRequest.requesting_organization),
            selectinload(BloodRequest.created_by_user),
        )
        .filter(BloodRequest.id == request_id)
    )
    req = result.scalars().first()
    if not req:
        raise RecordNotFoundException("Blood request not found")
    return req


async def list_blood_requests(
    db: AsyncSession,
    organization_id: Optional[uuid.UUID] = None,
    created_by_user_id: Optional[uuid.UUID] = None,
    status: Optional[RequestStatus] = None,
    priority: Optional[RequestPriority] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[BloodRequest]:
    """List blood requests with optional filtering."""
    query = select(BloodRequest).options(
        selectinload(BloodRequest.blood_group),
        selectinload(BloodRequest.blood_component),
        selectinload(BloodRequest.requesting_organization),
    )
    if organization_id:
        query = query.filter(BloodRequest.requesting_organization_id == organization_id)
    if created_by_user_id:
        query = query.filter(BloodRequest.created_by_user_id == created_by_user_id)
    if status:
        query = query.filter(BloodRequest.status == status)
    if priority:
        query = query.filter(BloodRequest.priority == priority)
    query = query.order_by(BloodRequest.created_at.desc()).offset(skip).limit(limit)

    result = await db.execute(query)
    return list(result.scalars().all())


async def create_patient_blood_request(
    db: AsyncSession,
    request_in: PatientBloodRequestCreate,
    created_by_user_id: uuid.UUID,
) -> BloodRequest:
    """Create a new blood request submitted by a patient's relative/caretaker."""
    # 1. Validate hospital organization exists
    org_result = await db.execute(
        select(Organization).filter(Organization.id == request_in.hospital_id)
    )
    hospital_org = org_result.scalars().first()
    if not hospital_org:
        raise RecordNotFoundException("Selected hospital organization not found")

    # 2. Validate blood group & component
    bg_result = await db.execute(
        select(BloodGroup).filter(BloodGroup.id == request_in.blood_group_id)
    )
    if not bg_result.scalars().first():
        raise RecordNotFoundException("Blood group not found")

    comp_result = await db.execute(
        select(BloodComponent).filter(BloodComponent.id == request_in.blood_component_id)
    )
    if not comp_result.scalars().first():
        raise RecordNotFoundException("Blood component not found")

    blood_request = BloodRequest(
        requesting_organization_id=request_in.hospital_id,
        blood_group_id=request_in.blood_group_id,
        blood_component_id=request_in.blood_component_id,
        units_requested=request_in.units_requested,
        priority=request_in.priority,
        clinical_reason=request_in.clinical_reason,
        required_by=request_in.required_by,
        patient_name=request_in.patient_name,
        patient_id=request_in.patient_id,
        relationship_to_patient=request_in.relationship_to_patient,
        contact_number=request_in.contact_number,
        additional_notes=request_in.additional_notes,
        created_by_user_id=created_by_user_id,
        status=RequestStatus.PENDING_VERIFICATION,
        hospital_verified=False,
    )
    db.add(blood_request)
    await db.commit()
    await db.refresh(blood_request)
    return await get_request_by_id(db, blood_request.id)


async def create_blood_request(
    db: AsyncSession,
    request_in: BloodRequestCreate,
    requesting_organization_id: uuid.UUID,
    created_by_user_id: Optional[uuid.UUID] = None,
) -> BloodRequest:
    """Create a new blood request on behalf of an organization."""
    target_org_id = request_in.hospital_id or requesting_organization_id

    org_result = await db.execute(
        select(Organization).filter(Organization.id == target_org_id)
    )
    if not org_result.scalars().first():
        raise RecordNotFoundException("Requesting organization not found")

    bg_result = await db.execute(
        select(BloodGroup).filter(BloodGroup.id == request_in.blood_group_id)
    )
    if not bg_result.scalars().first():
        raise RecordNotFoundException("Blood group not found")

    comp_result = await db.execute(
        select(BloodComponent).filter(BloodComponent.id == request_in.blood_component_id)
    )
    if not comp_result.scalars().first():
        raise RecordNotFoundException("Blood component not found")

    blood_request = BloodRequest(
        requesting_organization_id=target_org_id,
        blood_group_id=request_in.blood_group_id,
        blood_component_id=request_in.blood_component_id,
        units_requested=request_in.units_requested,
        priority=request_in.priority,
        clinical_reason=request_in.clinical_reason,
        required_by=request_in.required_by,
        patient_name=request_in.patient_name,
        patient_id=request_in.patient_id,
        relationship_to_patient=request_in.relationship_to_patient,
        contact_number=request_in.contact_number,
        additional_notes=request_in.additional_notes,
        created_by_user_id=created_by_user_id,
        status=RequestStatus.PENDING_VERIFICATION if request_in.patient_name else RequestStatus.APPROVED,
        hospital_verified=True if not request_in.patient_name else False,
    )
    db.add(blood_request)
    await db.commit()
    await db.refresh(blood_request)
    return await get_request_by_id(db, blood_request.id)


async def list_my_blood_requests(
    db: AsyncSession,
    user_id: uuid.UUID,
    skip: int = 0,
    limit: int = 100,
) -> List[BloodRequest]:
    """Retrieve all blood requests created by a specific user."""
    return await list_blood_requests(db, created_by_user_id=user_id, skip=skip, limit=limit)


async def list_hospital_pending_requests(
    db: AsyncSession,
    hospital_organization_id: uuid.UUID,
    skip: int = 0,
    limit: int = 100,
) -> List[BloodRequest]:
    """Retrieve pending verification requests for a specific hospital."""
    query = (
        select(BloodRequest)
        .options(
            selectinload(BloodRequest.blood_group),
            selectinload(BloodRequest.blood_component),
            selectinload(BloodRequest.created_by_user),
        )
        .filter(
            BloodRequest.requesting_organization_id == hospital_organization_id,
            BloodRequest.status == RequestStatus.PENDING_VERIFICATION,
        )
        .order_by(BloodRequest.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def verify_and_approve_request(
    db: AsyncSession,
    request_id: uuid.UUID,
    verifier_user_id: uuid.UUID,
    verifier_org_id: uuid.UUID,
    payload: Optional[HospitalVerificationApprove] = None,
) -> BloodRequest:
    """Hospital verifies & approves a patient blood request -> MATCHING_DONORS."""
    req = await get_request_by_id(db, request_id)
    if req.requesting_organization_id != verifier_org_id:
        raise PermissionDeniedException("Only authorized staff at the assigned hospital can verify this request")

    if payload:
        if payload.confirmed_blood_group_id:
            req.blood_group_id = payload.confirmed_blood_group_id
        if payload.confirmed_units:
            req.units_requested = payload.confirmed_units
        if payload.notes:
            req.additional_notes = f"{req.additional_notes or ''}\n[Hospital Note]: {payload.notes}".strip()

    req.hospital_verified = True
    req.hospital_verified_at = datetime.now(timezone.utc)
    req.hospital_verified_by_user_id = verifier_user_id
    req.status = RequestStatus.MATCHING_DONORS

    db.add(req)
    await db.commit()

    # Trigger AI Donor Matching & notify donors
    await match_and_notify_donors(db, req)
    return await get_request_by_id(db, request_id)


async def reject_patient_request(
    db: AsyncSession,
    request_id: uuid.UUID,
    verifier_user_id: uuid.UUID,
    verifier_org_id: uuid.UUID,
    payload: HospitalVerificationReject,
) -> BloodRequest:
    """Hospital rejects a patient blood request -> REJECTED."""
    req = await get_request_by_id(db, request_id)
    if req.requesting_organization_id != verifier_org_id:
        raise PermissionDeniedException("Only authorized staff at the assigned hospital can reject this request")

    req.status = RequestStatus.REJECTED
    req.additional_notes = f"{req.additional_notes or ''}\n[Rejection Reason]: {payload.reason}".strip()
    db.add(req)

    # Notify creator relative if present
    if req.created_by_user_id:
        await notification_service.create_notification_record(
            db=db,
            user_id=req.created_by_user_id,
            title="Blood Request Rejected",
            message=f"Your blood request for {req.patient_name or 'the patient'} was rejected by the hospital: {payload.reason}",
            notification_type=NotificationType.SYSTEM,
        )

    await db.commit()
    return await get_request_by_id(db, request_id)


async def match_and_notify_donors(
    db: AsyncSession,
    blood_request: BloodRequest,
) -> int:
    """Run AI donor matching and notify compatible nearby donors.

    Does NOT expose sensitive patient PHI to donors.
    """
    from app.intelligence.features import build_donor_features
    from app.intelligence.models.donor_response import predict_response_probability

    org = blood_request.requesting_organization
    center_lat = float(org.latitude) if org and org.latitude is not None else None
    center_lon = float(org.longitude) if org and org.longitude is not None else None

    # Retrieve all eligible donors
    donors_raw = await build_donor_features(
        db,
        blood_group_id=blood_request.blood_group_id,
        center_lat=center_lat,
        center_lon=center_lon,
    )
    eligible = [d for d in donors_raw if d["is_eligible"]]

    ranked = []
    for d in eligible:
        p_resp = predict_response_probability(d["values"])
        dist = float(d["values"].get("distance_to_center") or 20.0)
        # Composite matching score
        score = 0.4 * p_resp + 0.3 + 0.2 * max(0.0, 1.0 - dist / 50.0)
        ranked.append({**d, "score": score, "distance": dist})

    ranked.sort(key=lambda x: -x["score"])

    # Notify top ranked compatible donors
    notified_count = 0
    bg_code = blood_request.blood_group.code if blood_request.blood_group else "Emergency"
    comp_name = blood_request.blood_component.name if blood_request.blood_component else "Blood"
    org_name = org.name if org else "Hospital"
    city_location = org.address or "Nearby"
    urgency_text = blood_request.priority.value if blood_request.priority else "CRITICAL"

    notification_body = (
        f"Emergency Blood Request\n"
        f"Blood Group: {bg_code}\n"
        f"Units Required: {blood_request.units_requested}\n"
        f"Hospital: {org_name}\n"
        f"Location: {city_location}\n"
        f"Urgency: {urgency_text}\n"
        f"Can you donate?"
    )

    # Find User IDs associated with donor records
    from app.models.donors import Donor
    donor_uuids = [uuid.UUID(d["donor_id"]) for d in ranked[:20]]
    if donor_uuids:
        rows = (
            await db.execute(select(Donor.user_id).where(Donor.id.in_(donor_uuids)))
        ).scalars().all()
        for user_id in rows:
            if user_id:
                await notification_service.create_notification_record(
                    db=db,
                    user_id=user_id,
                    title=f"🚨 Emergency Blood Request ({bg_code})",
                    message=notification_body,
                    notification_type=NotificationType.SYSTEM,
                )
                notified_count += 1

    return notified_count


async def transition_request_status(
    db: AsyncSession,
    request_id: uuid.UUID,
    update: BloodRequestStatusUpdate,
) -> BloodRequest:
    """Transition a blood request status with validation."""
    blood_request = await get_request_by_id(db, request_id)
    old_status = blood_request.status
    new_status = update.status

    allowed = VALID_TRANSITIONS.get(old_status, [])
    if new_status not in allowed:
        raise InvalidStatusTransitionException(
            f"Cannot transition blood request from {old_status.value} to {new_status.value}"
        )

    blood_request.status = new_status
    if new_status == RequestStatus.FULFILLED:
        blood_request.fulfilled_at = datetime.now(timezone.utc)

    db.add(blood_request)
    await db.commit()
    return await get_request_by_id(db, request_id)

