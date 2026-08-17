import datetime
import uuid
from typing import Optional
from pydantic import BaseModel, Field

from app.models.donations import DonationStatus


class ScreeningResults(BaseModel):
    weight_kg: float = Field(..., ge=0.0)
    temperature_c: float = Field(..., ge=0.0)
    pulse_bpm: int = Field(..., ge=0)
    systolic_bp: int = Field(..., ge=0)
    diastolic_bp: int = Field(..., ge=0)
    hemoglobin_g_dl: float = Field(..., ge=0.0)
    general_eligibility: bool = True


class TestingResults(BaseModel):
    hiv: str = Field(..., pattern=r"^(NEGATIVE|POSITIVE|INDETERMINATE)$")
    hepatitis_b: str = Field(..., pattern=r"^(NEGATIVE|POSITIVE)$")
    hepatitis_c: str = Field(..., pattern=r"^(NEGATIVE|POSITIVE)$")
    syphilis: str = Field(..., pattern=r"^(NEGATIVE|POSITIVE)$")
    malaria: str = Field(..., pattern=r"^(NEGATIVE|POSITIVE)$")


class DonationBase(BaseModel):
    donor_id: uuid.UUID
    organization_id: uuid.UUID
    donation_date: datetime.datetime
    volume_ml: Optional[int] = Field(None, ge=0)
    notes: Optional[str] = Field(None, max_length=500)


class DonationCreate(DonationBase):
    pass


class DonationStatusUpdate(BaseModel):
    status: DonationStatus
    volume_ml: Optional[int] = Field(None, ge=0)
    notes: Optional[str] = Field(None, max_length=500)
    screening_results: Optional[ScreeningResults] = None
    testing_results: Optional[TestingResults] = None


class DonationResponse(DonationBase):
    id: uuid.UUID
    status: DonationStatus
    screening_results: Optional[dict] = None
    testing_results: Optional[dict] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    class Config:
        from_attributes = True
