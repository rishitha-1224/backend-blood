import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field

from app.models.blood_requests import RequestPriority, RequestStatus
from app.schemas.reference_tables import BloodGroupResponse, BloodComponentResponse


import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field

from app.models.blood_requests import RequestPriority, RequestStatus
from app.schemas.reference_tables import BloodGroupResponse, BloodComponentResponse


class BloodRequestBase(BaseModel):
    blood_group_id: uuid.UUID
    blood_component_id: uuid.UUID
    units_requested: int = Field(..., ge=1)
    priority: RequestPriority = RequestPriority.MEDIUM
    clinical_reason: Optional[str] = Field(None, max_length=500)
    required_by: datetime.datetime

    # Patient & relative details
    patient_id: Optional[str] = Field(None, max_length=100)
    patient_name: Optional[str] = Field(None, max_length=200)
    relationship_to_patient: Optional[str] = Field(None, max_length=100)
    contact_number: Optional[str] = Field(None, max_length=50)
    additional_notes: Optional[str] = Field(None, max_length=500)


class BloodRequestCreate(BloodRequestBase):
    hospital_id: Optional[uuid.UUID] = None


class PatientBloodRequestCreate(BaseModel):
    patient_name: str = Field(..., min_length=2, max_length=200)
    patient_id: Optional[str] = Field(None, max_length=100)
    blood_group_id: uuid.UUID
    blood_component_id: uuid.UUID
    units_requested: int = Field(..., ge=1, le=50)
    hospital_id: uuid.UUID
    required_by: datetime.datetime
    priority: RequestPriority = RequestPriority.URGENT
    relationship_to_patient: str = Field(..., min_length=2, max_length=100)
    contact_number: str = Field(..., min_length=5, max_length=50)
    clinical_reason: str = Field(..., min_length=5, max_length=500)
    additional_notes: Optional[str] = Field(None, max_length=500)


class HospitalVerificationApprove(BaseModel):
    confirmed_blood_group_id: Optional[uuid.UUID] = None
    confirmed_units: Optional[int] = Field(None, ge=1)
    notes: Optional[str] = Field(None, max_length=500)


class HospitalVerificationReject(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class BloodRequestStatusUpdate(BaseModel):
    status: RequestStatus


class BloodRequestResponse(BloodRequestBase):
    id: uuid.UUID
    requesting_organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    status: RequestStatus
    hospital_verified: bool = False
    hospital_verified_at: Optional[datetime.datetime] = None
    fulfilled_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    blood_group: Optional[BloodGroupResponse] = None
    blood_component: Optional[BloodComponentResponse] = None
    hospital_name: Optional[str] = None

    class Config:
        from_attributes = True


class DonorAnonymizedBloodRequestResponse(BaseModel):
    """Anonymized blood request view for potential donors. Contains zero sensitive patient PHI."""
    id: uuid.UUID
    hospital_name: Optional[str] = None
    hospital_location: Optional[str] = None
    blood_group_code: Optional[str] = None
    blood_component_name: Optional[str] = None
    units_requested: int
    priority: RequestPriority
    required_by: datetime.datetime
    status: RequestStatus
    created_at: datetime.datetime

    class Config:
        from_attributes = True

