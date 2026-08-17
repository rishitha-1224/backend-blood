import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field


class DonorBase(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    phone: str = Field(..., min_length=5, max_length=50)
    date_of_birth: datetime.date
    gender: str = Field(..., max_length=20)  # MALE, FEMALE, OTHER
    blood_group_id: uuid.UUID
    address: Optional[str] = Field(None, max_length=500)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


class DonorCreate(DonorBase):
    pass


class DonorUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=255)
    phone: Optional[str] = Field(None, min_length=5, max_length=50)
    date_of_birth: Optional[datetime.date] = None
    gender: Optional[str] = Field(None, max_length=20)
    blood_group_id: Optional[uuid.UUID] = None
    address: Optional[str] = Field(None, max_length=500)
    is_eligible: Optional[bool] = None
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


class DonorResponse(DonorBase):
    id: uuid.UUID
    user_id: uuid.UUID
    last_donation_date: Optional[datetime.date] = None
    is_eligible: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime

    class Config:
        from_attributes = True
