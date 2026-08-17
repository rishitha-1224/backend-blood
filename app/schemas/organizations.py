import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field, field_validator

from app.models.organizations import OrganizationType


# Specialized Profile Schemas
class HospitalBase(BaseModel):
    license_number: str
    beds_count: Optional[int] = None
    has_icu: bool = False
    has_trauma: bool = False
    surgical_volume_monthly: Optional[int] = None


class HospitalResponse(HospitalBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime.datetime

    class Config:
        from_attributes = True


class BloodBankBase(BaseModel):
    license_number: str
    storage_capacity_liters: Optional[int] = None
    operating_hours: Optional[str] = None


class BloodBankResponse(BloodBankBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime.datetime

    class Config:
        from_attributes = True


# Organization Schemas
class OrganizationBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    organization_type: OrganizationType
    address: str = Field(..., min_length=5, max_length=500)
    phone: str = Field(..., min_length=5, max_length=50)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


class OrganizationCreate(OrganizationBase):
    license_number: str = Field(..., min_length=4, max_length=100)
    # Hospital specific fields (ignored if type is BLOOD_BANK)
    beds_count: Optional[int] = Field(None, ge=0)
    has_icu: Optional[bool] = False
    has_trauma: Optional[bool] = False
    surgical_volume_monthly: Optional[int] = Field(None, ge=0)
    # Blood bank specific fields (ignored if type is HOSPITAL)
    storage_capacity_liters: Optional[int] = Field(None, ge=0)
    operating_hours: Optional[str] = Field(None, max_length=255)


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    address: Optional[str] = Field(None, min_length=5, max_length=500)
    phone: Optional[str] = Field(None, min_length=5, max_length=50)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    is_verified: Optional[bool] = None

    # Specialized edits
    beds_count: Optional[int] = Field(None, ge=0)
    has_icu: Optional[bool] = None
    has_trauma: Optional[bool] = None
    surgical_volume_monthly: Optional[int] = Field(None, ge=0)
    storage_capacity_liters: Optional[int] = Field(None, ge=0)
    operating_hours: Optional[str] = Field(None, max_length=255)


class OrganizationResponse(OrganizationBase):
    id: uuid.UUID
    is_verified: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime

    # Embedded profiles
    hospital: Optional[HospitalResponse] = None
    blood_bank: Optional[BloodBankResponse] = None

    class Config:
        from_attributes = True


class NearBySearchResponse(OrganizationResponse):
    distance_km: float

    class Config:
        from_attributes = True
