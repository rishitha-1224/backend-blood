import enum
import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import JSON, Enum, ForeignKey, Integer, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.donors import Donor
    from app.models.organizations import Organization
    from app.models.blood_units import BloodUnit



class DonationStatus(str, enum.Enum):
    APPOINTMENT = "APPOINTMENT"
    SCREENING = "SCREENING"
    COLLECTION = "COLLECTION"
    TESTING = "TESTING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class Donation(Base, TimestampMixin):
    __tablename__ = "donations"

    id: Mapped[uuid.UUID] = uuid_pk()
    donor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("donors.id"), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), nullable=False
    )
    donation_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[DonationStatus] = mapped_column(
        Enum(DonationStatus), default=DonationStatus.APPOINTMENT, nullable=False
    )
    volume_ml: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Optional JSON payloads for detailed parameters
    screening_results: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    testing_results: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Relationships
    donor: Mapped["Donor"] = relationship("Donor", back_populates="donations")
    organization: Mapped["Organization"] = relationship("Organization", back_populates="donations")
    blood_units: Mapped[list["BloodUnit"]] = relationship("BloodUnit", back_populates="donation")
