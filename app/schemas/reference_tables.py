import uuid
from typing import Optional
from pydantic import BaseModel, Field


# Blood Group Schemas
class BloodGroupBase(BaseModel):
    code: str
    name: str
    is_active: bool = True


class BloodGroupResponse(BloodGroupBase):
    id: uuid.UUID

    class Config:
        from_attributes = True


# Blood Component Schemas
class BloodComponentBase(BaseModel):
    code: str
    name: str
    description: Optional[str] = None
    default_volume_ml: int = Field(..., ge=0)
    shelf_life_days: int = Field(..., ge=0)
    is_active: bool = True


class BloodComponentResponse(BloodComponentBase):
    id: uuid.UUID

    class Config:
        from_attributes = True


# Blood Compatibility Schemas
class BloodCompatibilityResponse(BaseModel):
    id: uuid.UUID
    donor_blood_group_id: uuid.UUID
    recipient_blood_group_id: uuid.UUID
    component_type: str
    is_compatible: bool

    donor_blood_group: BloodGroupResponse
    recipient_blood_group: BloodGroupResponse

    class Config:
        from_attributes = True
