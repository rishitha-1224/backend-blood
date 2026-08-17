"""Blood Requests API router — patient-specific request system, hospital verification, and lifecycle state management."""
import uuid
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api import deps
from app.core.exceptions import PermissionDeniedException, RecordNotFoundException
from app.db.session import get_db
from app.models.blood_requests import BloodRequest, RequestPriority, RequestStatus
from app.models.users import User, UserRole
from app.schemas.blood_requests import (
    BloodRequestCreate,
    BloodRequestResponse,
    BloodRequestStatusUpdate,
    DonorAnonymizedBloodRequestResponse,
    HospitalVerificationApprove,
    HospitalVerificationReject,
    PatientBloodRequestCreate,
)
from app.services import audit_service, blood_request_service

router = APIRouter()


@router.post("", response_model=BloodRequestResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=BloodRequestResponse, status_code=status.HTTP_201_CREATED)
async def create_blood_request(
    request: Union[PatientBloodRequestCreate, BloodRequestCreate],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Create a new blood request.

    - **Patient Relative / Caretaker**: Submits patient details, hospital ID, relationship, and contact number. Initial status is `PENDING_VERIFICATION`.
    - **Hospital / Admin**: Creates an immediate verified/approved blood request on behalf of their organization.
    """
    if isinstance(request, PatientBloodRequestCreate):
        entity = await blood_request_service.create_patient_blood_request(
            db=db,
            request_in=request,
            created_by_user_id=current_user.id,
        )
    else:
        requesting_org_id = current_user.organization_id or request.hospital_id
        if requesting_org_id is None:
            raise PermissionDeniedException(
                "Blood requests must specify or be created on behalf of a target hospital organization"
            )
        entity = await blood_request_service.create_blood_request(
            db=db,
            request_in=request,
            requesting_organization_id=requesting_org_id,
            created_by_user_id=current_user.id,
        )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_REQUEST_CREATED",
        entity_type="blood_request",
        entity_id=str(entity.id),
        new_values={
            "requesting_organization_id": str(entity.requesting_organization_id),
            "blood_group_id": str(entity.blood_group_id),
            "blood_component_id": str(entity.blood_component_id),
            "units_requested": entity.units_requested,
            "status": entity.status.value,
        },
    )
    await db.commit()
    return await blood_request_service.get_request_by_id(db, entity.id)


@router.get("/my-requests", response_model=List[BloodRequestResponse])
async def list_my_blood_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Retrieve blood requests created by the current authenticated user (relative/caretaker/staff)."""
    return await blood_request_service.list_my_blood_requests(
        db=db, user_id=current_user.id, skip=skip, limit=limit
    )


@router.get("/hospital/pending", response_model=List[BloodRequestResponse])
async def list_hospital_pending_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Retrieve pending patient requests assigned to the caller's hospital for verification."""
    org_id = current_user.organization_id
    if not org_id:
        raise PermissionDeniedException("User must belong to a hospital organization to view pending verification requests")
    return await blood_request_service.list_hospital_pending_requests(
        db=db, hospital_organization_id=org_id, skip=skip, limit=limit
    )


@router.get("", response_model=List[BloodRequestResponse])
@router.get("/", response_model=List[BloodRequestResponse])
async def list_blood_requests(
    organization_id: Optional[uuid.UUID] = Query(None),
    status_: Optional[RequestStatus] = Query(None, alias="status"),
    priority: Optional[RequestPriority] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """List blood requests with authorization filtering."""
    if current_user.role == UserRole.DONOR:
        # Donors can only query matching verified requests
        status_ = RequestStatus.MATCHING_DONORS
    elif current_user.role != UserRole.ADMIN:
        if current_user.organization_id:
            organization_id = current_user.organization_id
        else:
            return await blood_request_service.list_my_blood_requests(
                db=db, user_id=current_user.id, skip=skip, limit=limit
            )

    return await blood_request_service.list_blood_requests(
        db=db,
        organization_id=organization_id,
        status=status_,
        priority=priority,
        skip=skip,
        limit=limit,
    )


@router.get("/{id}")
async def read_blood_request(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Retrieve a single blood request with strict privacy controls.

    - Creator relative, Hospital staff, and Admin get full details (patient name, contact, notes).
    - Potential donors get an anonymized response hiding sensitive patient PHI.
    """
    entity = await blood_request_service.get_request_by_id(db=db, request_id=id)

    is_creator = entity.created_by_user_id == current_user.id
    is_hospital_staff = (
        current_user.organization_id is not None
        and entity.requesting_organization_id == current_user.organization_id
    )
    is_admin = current_user.role == UserRole.ADMIN

    if is_creator or is_hospital_staff or is_admin:
        resp = BloodRequestResponse.model_validate(entity)
        if entity.requesting_organization:
            resp.hospital_name = entity.requesting_organization.name
        return resp

    # For potential donors, return anonymized view (zero patient PHI exposed)
    if current_user.role == UserRole.DONOR:
        org = entity.requesting_organization
        bg = entity.blood_group
        comp = entity.blood_component
        return DonorAnonymizedBloodRequestResponse(
            id=entity.id,
            hospital_name=org.name if org else None,
            hospital_location=org.address if org else None,
            blood_group_code=bg.code if bg else None,
            blood_component_name=comp.name if comp else None,
            units_requested=entity.units_requested,
            priority=entity.priority,
            required_by=entity.required_by,
            status=entity.status,
            created_at=entity.created_at,
        )

    raise PermissionDeniedException("Not authorized to view this blood request")


@router.patch("/{id}/verify-approve", response_model=BloodRequestResponse)
async def verify_and_approve_request(
    id: uuid.UUID,
    payload: Optional[HospitalVerificationApprove] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Hospital verifies patient requirement & approves request.

    Transitions `PENDING_VERIFICATION` -> `VERIFIED` -> `MATCHING_DONORS`, and triggers AI donor matching & donor alerts.
    """
    org_id = current_user.organization_id
    if not org_id:
        raise PermissionDeniedException("Hospital staff user must belong to an organization")

    updated = await blood_request_service.verify_and_approve_request(
        db=db,
        request_id=id,
        verifier_user_id=current_user.id,
        verifier_org_id=org_id,
        payload=payload,
    )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_REQUEST_HOSPITAL_VERIFIED",
        entity_type="blood_request",
        entity_id=str(id),
        new_values={"status": updated.status.value, "hospital_verified": True},
    )
    await db.commit()
    return updated


@router.patch("/{id}/verify-reject", response_model=BloodRequestResponse)
async def verify_and_reject_request(
    id: uuid.UUID,
    payload: HospitalVerificationReject,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_organization),
):
    """Hospital rejects a patient blood request (`PENDING_VERIFICATION` -> `REJECTED`)."""
    org_id = current_user.organization_id
    if not org_id:
        raise PermissionDeniedException("Hospital staff user must belong to an organization")

    updated = await blood_request_service.reject_patient_request(
        db=db,
        request_id=id,
        verifier_user_id=current_user.id,
        verifier_org_id=org_id,
        payload=payload,
    )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_REQUEST_HOSPITAL_REJECTED",
        entity_type="blood_request",
        entity_id=str(id),
        new_values={"status": updated.status.value, "reason": payload.reason},
    )
    await db.commit()
    return updated


@router.patch("/{id}/accept", response_model=BloodRequestResponse)
async def accept_donor_request(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Donor accepts emergency blood request notification (`MATCHING_DONORS` -> `DONOR_ACCEPTED`)."""
    entity = await blood_request_service.get_request_by_id(db, id)
    updated = await blood_request_service.transition_request_status(
        db=db,
        request_id=id,
        update=BloodRequestStatusUpdate(status=RequestStatus.DONOR_ACCEPTED),
    )

    # Notify request creator relative
    if entity.created_by_user_id:
        from app.models.system import NotificationType
        from app.services import notification_service
        await notification_service.create_notification_record(
            db=db,
            user_id=entity.created_by_user_id,
            title="Donor Accepted Your Blood Request!",
            message=f"A compatible donor has accepted your blood request for {entity.patient_name or 'the patient'}.",
            notification_type=NotificationType.DONATION,
        )
        await db.commit()

    return updated


@router.patch("/{id}/cancel", response_model=BloodRequestResponse)
async def cancel_blood_request(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Cancel a blood request (only allowed for creator relative, hospital staff, or admin)."""
    entity = await blood_request_service.get_request_by_id(db=db, request_id=id)

    is_creator = entity.created_by_user_id == current_user.id
    is_hospital = (
        current_user.organization_id is not None
        and entity.requesting_organization_id == current_user.organization_id
    )
    is_admin = current_user.role == UserRole.ADMIN

    if not (is_creator or is_hospital or is_admin):
        raise PermissionDeniedException("Only the request creator, assigned hospital, or admin can cancel this request")

    updated = await blood_request_service.transition_request_status(
        db=db,
        request_id=id,
        update=BloodRequestStatusUpdate(status=RequestStatus.CANCELLED),
    )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_REQUEST_CANCELLED",
        entity_type="blood_request",
        entity_id=str(id),
        new_values={"status": RequestStatus.CANCELLED.value},
    )
    await db.commit()
    return updated


@router.patch("/{id}/status", response_model=BloodRequestResponse)
async def update_blood_request_status(
    id: uuid.UUID,
    request: BloodRequestStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """Transition a blood request along its state machine."""
    entity = await blood_request_service.get_request_by_id(db=db, request_id=id)
    old_status = entity.status.value

    updated = await blood_request_service.transition_request_status(
        db=db, request_id=id, update=request
    )

    await audit_service.create_audit_log(
        db=db,
        user_id=current_user.id,
        action="BLOOD_REQUEST_STATUS_CHANGED",
        entity_type="blood_request",
        entity_id=str(id),
        old_values={"status": old_status},
        new_values={"status": request.status.value},
    )
    await db.commit()
    return updated