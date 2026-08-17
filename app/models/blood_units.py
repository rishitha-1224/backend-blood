import enum
import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import CheckConstraint, Enum, ForeignKey, Integer, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.organizations import Organization
    from app.models.donations import Donation
    from app.models.reference_tables import BloodGroup, BloodComponent
    from app.models.transfers import TransferItem



class BloodUnitStatus(str, enum.Enum):
    COLLECTED = "COLLECTED"
    UNDER_TESTING = "UNDER_TESTING"
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    ISSUED = "ISSUED"
    TRANSFERRED = "TRANSFERRED"
    RECEIVED = "RECEIVED"
    EXPIRED = "EXPIRED"
    DISCARDED = "DISCARDED"
    REJECTED = "REJECTED"


class BloodUnit(Base, TimestampMixin):
    __tablename__ = "blood_units"
    __table_args__ = (
        CheckConstraint("volume_ml >= 0", name="volume_ml_positive"),
        CheckConstraint("expiry_date > collection_date", name="expiry_after_collection"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    unit_number: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), nullable=False
    )
    donation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("donations.id", ondelete="SET NULL"), nullable=True
    )
    blood_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("blood_groups.id"), nullable=False)
    blood_component_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_components.id"), nullable=False
    )
    collection_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expiry_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[BloodUnitStatus] = mapped_column(
        Enum(BloodUnitStatus), default=BloodUnitStatus.COLLECTED, nullable=False
    )
    storage_location: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="blood_units")
    donation: Mapped[Optional["Donation"]] = relationship("Donation", back_populates="blood_units")
    blood_group: Mapped["BloodGroup"] = relationship("BloodGroup")
    blood_component: Mapped["BloodComponent"] = relationship("BloodComponent")
    transfer_items: Mapped[list["TransferItem"]] = relationship("TransferItem", back_populates="blood_unit")
