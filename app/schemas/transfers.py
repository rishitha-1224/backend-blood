import datetime
import uuid
from typing import List, Optional
from pydantic import BaseModel, Field

from app.models.transfers import TransferStatus
from app.schemas.blood_units import BloodUnitResponse


class TransferItemBase(BaseModel):
    blood_unit_id: uuid.UUID


class TransferItemResponse(TransferItemBase):
    id: uuid.UUID
    transfer_id: uuid.UUID

    class Config:
        from_attributes = True


class TransferBase(BaseModel):
    receiver_organization_id: uuid.UUID
    request_id: Optional[uuid.UUID] = None


class TransferCreate(TransferBase):
    blood_unit_ids: List[uuid.UUID] = Field(..., min_length=1)


class TransferResponse(TransferBase):
    id: uuid.UUID
    sender_organization_id: uuid.UUID
    status: TransferStatus
    tracking_number: str
    dispatched_at: Optional[datetime.datetime] = None
    received_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    items: List[TransferItemResponse] = []

    class Config:
        from_attributes = True


class TransferDetailResponse(TransferResponse):
    # Retrieve transfer including full unit models
    class ItemDetail(BaseModel):
        id: uuid.UUID
        blood_unit: BloodUnitResponse

        class Config:
            from_attributes = True

    items: List[ItemDetail] = []
