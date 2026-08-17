import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field

from app.models.blood_units import BloodUnitStatus
from app.schemas.reference_tables import BloodGroupResponse, BloodComponentResponse


class BloodUnitBase(BaseModel):
    unit_number: str = Field(..., max_length=100)
    organization_id: uuid.UUID
    donation_id: Optional[uuid.UUID] = None
    blood_group_id: uuid.UUID
    blood_component_id: uuid.UUID
    collection_date: datetime.datetime
    expiry_date: datetime.datetime
    volume_ml: int = Field(..., ge=0)
    storage_location: Optional[str] = Field(None, max_length=100)


class BloodUnitCreate(BloodUnitBase):
    pass


class BloodUnitStatusUpdate(BaseModel):
    status: BloodUnitStatus
    storage_location: Optional[str] = Field(None, max_length=100)


class BloodUnitResponse(BloodUnitBase):
    id: uuid.UUID
    status: BloodUnitStatus
    created_at: datetime.datetime
    updated_at: datetime.datetime

    # Optional nested details
    blood_group: Optional[BloodGroupResponse] = None
    blood_component: Optional[BloodComponentResponse] = None

    class Config:
        from_attributes = True


class BloodInventorySummary(BaseModel):
    blood_group_name: str
    blood_component_name: str
    blood_group_id: uuid.UUID
    blood_component_id: uuid.UUID
    available_units: int
