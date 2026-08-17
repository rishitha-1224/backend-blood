import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import Boolean, CheckConstraint, Enum, ForeignKey, Integer, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.organizations import Organization
    from app.models.reference_tables import BloodGroup, BloodComponent
    from app.models.transfers import Transfer
    from app.models.users import User


class RequestPriority(str, enum.Enum):
    NORMAL = "NORMAL"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"
    CRITICAL = "CRITICAL"


class RequestStatus(str, enum.Enum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    VERIFIED = "VERIFIED"
    MATCHING_DONORS = "MATCHING_DONORS"
    DONOR_ACCEPTED = "DONOR_ACCEPTED"
    DONOR_FOUND = "DONOR_FOUND"
    BLOOD_COLLECTED = "BLOOD_COLLECTED"
    FULFILLED = "FULFILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    # Legacy statuses for backwards compatibility
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    PARTIALLY_FULFILLED = "PARTIALLY_FULFILLED"


class BloodRequest(Base, TimestampMixin):
    __tablename__ = "blood_requests"
    __table_args__ = (
        CheckConstraint("units_requested > 0", name="units_requested_positive"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    requesting_organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), nullable=False
    )
    blood_group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("blood_groups.id"), nullable=False)
    blood_component_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_components.id"), nullable=False
    )

    # Quantity & Priority
    units_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    priority: Mapped[RequestPriority] = mapped_column(
        Enum(RequestPriority, native_enum=False), default=RequestPriority.MEDIUM, nullable=False
    )
    clinical_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    required_by: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, native_enum=False), default=RequestStatus.PENDING_VERIFICATION, nullable=False
    )

    # Patient-Specific & Relative Details
    patient_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    patient_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    relationship_to_patient: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    contact_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    additional_notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Hospital Verification & Lifecycle
    hospital_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hospital_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    hospital_verified_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    fulfilled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    requesting_organization: Mapped["Organization"] = relationship(
        "Organization", back_populates="blood_requests"
    )
    blood_group: Mapped["BloodGroup"] = relationship("BloodGroup")
    blood_component: Mapped["BloodComponent"] = relationship("BloodComponent")
    transfers: Mapped[list["Transfer"]] = relationship("Transfer", back_populates="request")
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[created_by_user_id]
    )
    hospital_verified_by_user: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[hospital_verified_by_user_id]
    )

