import enum
import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import CheckConstraint, Enum, ForeignKey, String, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.organizations import Organization
    from app.models.blood_requests import BloodRequest
    from app.models.blood_units import BloodUnit



class TransferStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    DISPATCHED = "DISPATCHED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


class Transfer(Base, TimestampMixin):
    __tablename__ = "transfers"
    __table_args__ = (
        CheckConstraint(
            "sender_organization_id <> receiver_organization_id",
            name="sender_not_receiver",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    sender_organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), nullable=False
    )
    receiver_organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), nullable=False
    )
    request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("blood_requests.id"), nullable=True
    )
    status: Mapped[TransferStatus] = mapped_column(
        Enum(TransferStatus), default=TransferStatus.DRAFT, nullable=False
    )
    tracking_number: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)

    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    sender_organization: Mapped["Organization"] = relationship(
        "Organization",
        foreign_keys=[sender_organization_id],
        back_populates="transfers_sent",
    )
    receiver_organization: Mapped["Organization"] = relationship(
        "Organization",
        foreign_keys=[receiver_organization_id],
        back_populates="transfers_received",
    )
    request: Mapped[Optional["BloodRequest"]] = relationship("BloodRequest", back_populates="transfers")
    items: Mapped[list["TransferItem"]] = relationship(
        "TransferItem", back_populates="transfer", cascade="all, delete-orphan"
    )


class TransferItem(Base):
    __tablename__ = "transfer_items"
    __table_args__ = (
        UniqueConstraint(
            "transfer_id", "blood_unit_id", name="uq_transfer_item_blood_unit"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    transfer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transfers.id", ondelete="CASCADE"), nullable=False
    )
    blood_unit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_units.id"), nullable=False
    )

    # Relationships
    transfer: Mapped["Transfer"] = relationship("Transfer", back_populates="items")
    blood_unit: Mapped["BloodUnit"] = relationship("BloodUnit", back_populates="transfer_items")
