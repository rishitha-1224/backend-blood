import uuid
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, uuid_pk


class BloodGroup(Base):
    __tablename__ = "blood_groups"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)  # "A_POS"
    name: Mapped[str] = mapped_column(String(20), nullable=False)  # "A+"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BloodComponent(Base):
    __tablename__ = "blood_components"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)  # "WHOLE_BLOOD"
    name: Mapped[str] = mapped_column(String(100), nullable=False)  # "Whole Blood"
    description: Mapped[str] = mapped_column(String(500), nullable=True)
    default_volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BloodCompatibility(Base):
    __tablename__ = "blood_compatibility"

    id: Mapped[uuid.UUID] = uuid_pk()
    donor_blood_group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_groups.id"), nullable=False
    )
    recipient_blood_group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_groups.id"), nullable=False
    )
    # Component specific compatibility (e.g. WHOLE_BLOOD, PACKED_RBC, PLASMA, etc., or "ALL")
    component_type: Mapped[str] = mapped_column(String(50), default="ALL", nullable=False)
    is_compatible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    donor_blood_group: Mapped["BloodGroup"] = relationship(
        "BloodGroup", foreign_keys=[donor_blood_group_id]
    )
    recipient_blood_group: Mapped["BloodGroup"] = relationship(
        "BloodGroup", foreign_keys=[recipient_blood_group_id]
    )
