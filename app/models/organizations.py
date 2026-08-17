import enum
import uuid
from typing import Optional, TYPE_CHECKING
from sqlalchemy import Boolean, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.users import User
    from app.models.donations import Donation
    from app.models.blood_units import BloodUnit
    from app.models.blood_requests import BloodRequest
    from app.models.transfers import Transfer



class OrganizationType(str, enum.Enum):
    HOSPITAL = "HOSPITAL"
    BLOOD_BANK = "BLOOD_BANK"


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    organization_type: Mapped[OrganizationType] = mapped_column(
        Enum(OrganizationType), nullable=False
    )
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), nullable=False)

    # Store latitude/longitude as Decimal (Numeric(9, 6) / Numeric(9, 6))
    latitude: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Numeric(9, 6), nullable=True)

    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    users: Mapped[list["User"]] = relationship("User", back_populates="organization")

    # One-to-one specialized profiles
    hospital: Mapped[Optional["Hospital"]] = relationship(
        "Hospital", back_populates="organization", uselist=False, cascade="all, delete-orphan"
    )
    blood_bank: Mapped[Optional["BloodBank"]] = relationship(
        "BloodBank", back_populates="organization", uselist=False, cascade="all, delete-orphan"
    )

    donations: Mapped[list["Donation"]] = relationship("Donation", back_populates="organization")
    blood_units: Mapped[list["BloodUnit"]] = relationship("BloodUnit", back_populates="organization")
    blood_requests: Mapped[list["BloodRequest"]] = relationship(
        "BloodRequest", back_populates="requesting_organization"
    )

    transfers_sent: Mapped[list["Transfer"]] = relationship(
        "Transfer",
        foreign_keys="[Transfer.sender_organization_id]",
        back_populates="sender_organization",
    )
    transfers_received: Mapped[list["Transfer"]] = relationship(
        "Transfer",
        foreign_keys="[Transfer.receiver_organization_id]",
        back_populates="receiver_organization",
    )


class Hospital(Base, TimestampMixin):
    __tablename__ = "hospitals"

    id: Mapped[uuid.UUID] = uuid_pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    license_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    # Specialized fields
    beds_count: Mapped[Optional[int]] = mapped_column(nullable=True)
    has_icu: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_trauma: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    surgical_volume_monthly: Mapped[Optional[int]] = mapped_column(nullable=True)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="hospital")


class BloodBank(Base, TimestampMixin):
    __tablename__ = "blood_banks"

    id: Mapped[uuid.UUID] = uuid_pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    license_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    # Specialized fields
    storage_capacity_liters: Mapped[Optional[int]] = mapped_column(nullable=True)
    operating_hours: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="blood_bank")
