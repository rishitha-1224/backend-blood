import enum
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import JSON, Date, DateTime, Enum, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, uuid_pk


class IntelligenceRunStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class IntelligenceDailyFact(Base):
    """One row per calendar day × organization × blood group × component."""

    __tablename__ = "intelligence_daily_facts"
    __table_args__ = (
        UniqueConstraint(
            "fact_date",
            "organization_id",
            "blood_group_id",
            "blood_component_id",
            name="uq_intelligence_daily_facts_grain",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    fact_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    blood_group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_groups.id"), nullable=False
    )
    blood_component_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("blood_components.id"), nullable=False
    )

    demand_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    emergency_request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_units_per_request: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    donations_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    issued_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expired_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    discarded_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    available_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quarantined_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dispatched_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class IntelligenceRun(Base):
    __tablename__ = "intelligence_runs"

    id: Mapped[uuid.UUID] = uuid_pk()
    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[IntelligenceRunStatus] = mapped_column(
        Enum(IntelligenceRunStatus), default=IntelligenceRunStatus.RUNNING, nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    summary: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class IntelligencePrediction(Base):
    __tablename__ = "intelligence_predictions"

    id: Mapped[uuid.UUID] = uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("intelligence_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    blood_group_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("blood_groups.id"), nullable=True
    )
    blood_component_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("blood_components.id"), nullable=True
    )
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    contributing_factors: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
