import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    InvalidStatusTransitionException,
    PermissionDeniedException,
    RecordNotFoundException,
)
from app.models.donations import Donation, DonationStatus
from app.models.donors import Donor
from app.models.organizations import Organization
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.reference_tables import BloodComponent
from app.schemas.donations import DonationCreate, DonationStatusUpdate


async def get_donation_by_id(db: AsyncSession, donation_id: uuid.UUID) -> Donation:
    """Retrieve donation and preload related donor and Organization child items."""
    result = await db.execute(
        select(Donation)
        .options(
            selectinload(Donation.donor),
            selectinload(Donation.organization),
            selectinload(Donation.blood_units),
        )
        .filter(Donation.id == donation_id)
    )
    donation = result.scalars().first()
    if not donation:
        raise RecordNotFoundException("Donation record not found")
    return donation


async def create_donation_record(
    db: AsyncSession, donation_in: DonationCreate
) -> Donation:
    """Create a new donation appointment record. Validates donor eligibility."""
    # Verify donor exists and is eligible
    result_donor = await db.execute(
        select(Donor).filter(Donor.id == donation_in.donor_id)
    )
    donor = result_donor.scalars().first()
    if not donor:
        raise RecordNotFoundException("Donor not found")

    if not donor.is_eligible:
        raise PermissionDeniedException("Donor is currently ineligible for donation")

    # Verify organization exists
    result_org = await db.execute(
        select(Organization).filter(Organization.id == donation_in.organization_id)
    )
    if not result_org.scalars().first():
        raise RecordNotFoundException("Receiving organization not found")

    donation = Donation(
        donor_id=donation_in.donor_id,
        organization_id=donation_in.organization_id,
        donation_date=donation_in.donation_date,
        status=DonationStatus.APPOINTMENT,
        notes=donation_in.notes,
    )
    db.add(donation)
    await db.commit()
    await db.refresh(donation)
    return donation


async def transition_donation_status(
    db: AsyncSession, donation_id: uuid.UUID, update: DonationStatusUpdate
) -> Donation:
    """Execute logical validation checks to transition donation statuses along physical collection lifecycle."""
    donation = await get_donation_by_id(db, donation_id)
    old_status = donation.status
    new_status = update.status

    # Validate status flow transitions
    allowed_transitions = {
        DonationStatus.APPOINTMENT: [DonationStatus.SCREENING, DonationStatus.REJECTED],
        DonationStatus.SCREENING: [DonationStatus.COLLECTION, DonationStatus.REJECTED],
        DonationStatus.COLLECTION: [DonationStatus.TESTING, DonationStatus.REJECTED],
        DonationStatus.TESTING: [DonationStatus.APPROVED, DonationStatus.REJECTED],
        DonationStatus.APPROVED: [],  # Terminal state
        DonationStatus.REJECTED: [],  # Terminal state
    }

    if new_status not in allowed_transitions.get(old_status, []):
        raise InvalidStatusTransitionException(
            f"Cannot transition donation from status {old_status} to {new_status}"
        )

    # Validate screening payload requirements
    if new_status == DonationStatus.COLLECTION and not update.screening_results:
        raise ValueError("Screening results are required to transition to Collection phase")

    # Validate testing payload requirements
    if new_status == DonationStatus.APPROVED and not update.testing_results:
        raise ValueError("Testing results are required to approve the donation")

    # Apply properties
    if update.notes is not None:
        donation.notes = update.notes

    if update.volume_ml is not None:
        donation.volume_ml = update.volume_ml

    if update.screening_results:
        donation.screening_results = update.screening_results.model_dump()

    if update.testing_results:
        donation.testing_results = update.testing_results.model_dump()

    donation.status = new_status
    db.add(donation)

    # Trigger Blood Unit creation AND donor stats updates if APPROVED
    if new_status == DonationStatus.APPROVED:
        # Update donor's last donation date and eligibility limits
        donor = donation.donor
        donor.last_donation_date = donation.donation_date.date()
        # Set next eligibility check (e.g. 56 days for whole blood)
        # We can implement standard eligibility calculation or check off True
        db.add(donor)

        # Get default Blood Component (Whole Blood)
        result_comp = await db.execute(
            select(BloodComponent).filter(BloodComponent.code == "WHOLE_BLOOD")
        )
        component = result_comp.scalars().first()
        if not component:
            raise RecordNotFoundException("Default WHOLE_BLOOD component reference parameters not seeded")

        # Generate unique bag unit number
        bag_number = f"BAG-{donation.id.hex[:12].upper()}-{uuid.uuid4().hex[:4].upper()}"

        collection_time = donation.donation_date
        expiry_time = collection_time + timedelta(days=component.shelf_life_days)

        unit = BloodUnit(
            unit_number=bag_number,
            organization_id=donation.organization_id,
            donation_id=donation.id,
            blood_group_id=donor.blood_group_id,
            blood_component_id=component.id,
            collection_date=collection_time,
            expiry_date=expiry_time,
            volume_ml=donation.volume_ml or component.default_volume_ml,
            status=BloodUnitStatus.AVAILABLE,  # Approved donation makes the unit Available!
        )
        db.add(unit)

        # Create notifications and audit log
        from app.services.notification_service import create_notification_record
        from app.models.system import NotificationType
        # Notify donor user
        await create_notification_record(
            db=db,
            user_id=donor.user_id,
            title="Donation Approved",
            message="Your blood donation has been tested, approved, and added to save lives!",
            notification_type=NotificationType.DONATION,
        )

    await db.commit()
    await db.refresh(donation)
    return donation
