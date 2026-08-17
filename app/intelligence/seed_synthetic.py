"""Seed ~120 days of synthetic network history plus current inventory.

Usage (from backend/):
    python -m app.intelligence.seed_synthetic
"""
from __future__ import annotations

import asyncio
import random
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.core.security import get_password_hash
from app.db.session import SessionLocal
from app.models.blood_requests import BloodRequest, RequestPriority, RequestStatus
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.donations import Donation, DonationStatus
from app.models.donors import Donor
from app.models.intelligence import IntelligenceDailyFact
from app.models.organizations import BloodBank, Hospital, Organization, OrganizationType
from app.models.reference_tables import BloodComponent, BloodGroup
from app.models.users import User, UserRole


SITES = [
    ("North General Hospital", OrganizationType.HOSPITAL, 51.52, -0.12, True),
    ("East Trauma Center", OrganizationType.HOSPITAL, 51.51, -0.05, True),
    ("West Community Hospital", OrganizationType.HOSPITAL, 51.49, -0.18, False),
    ("Central Blood Bank", OrganizationType.BLOOD_BANK, 51.507, -0.10, False),
    ("South Blood Center", OrganizationType.BLOOD_BANK, 51.47, -0.13, False),
    ("East Donor Hub", OrganizationType.BLOOD_BANK, 51.515, -0.02, False),
]


async def seed(days: int = 120) -> None:
    rng = random.Random(7)
    async with SessionLocal() as db:
        groups = (await db.execute(select(BloodGroup))).scalars().all()
        comps = (await db.execute(select(BloodComponent))).scalars().all()
        if not groups or not comps:
            raise RuntimeError("Seed reference data first (start the API once).")

        existing = (await db.execute(select(Organization).where(Organization.name == SITES[0][0]))).scalars().first()
        if existing:
            print("Synthetic sites already present; adding extra facts skipped.")
            return

        orgs = []
        for i, (name, typ, lat, lon, trauma) in enumerate(SITES):
            org = Organization(
                name=name,
                organization_type=typ,
                address=f"{i+1} Synthetic Way",
                phone=f"555-9{i:03d}",
                latitude=lat,
                longitude=lon,
                is_verified=True,
            )
            db.add(org)
            await db.flush()
            if typ == OrganizationType.HOSPITAL:
                db.add(
                    Hospital(
                        organization_id=org.id,
                        license_number=f"SYN-H-{i:03d}",
                        beds_count=150 + i * 40,
                        has_icu=True,
                        has_trauma=trauma,
                        surgical_volume_monthly=40 + i * 10,
                    )
                )
            else:
                db.add(
                    BloodBank(
                        organization_id=org.id,
                        license_number=f"SYN-B-{i:03d}",
                        storage_capacity_liters=800 + i * 100,
                        operating_hours="08:00-20:00",
                    )
                )
            orgs.append(org)

        today = date.today()
        rbc = next(c for c in comps if c.code == "PACKED_RBC")
        focus_groups = [g for g in groups if g.code in {"O_NEG", "O_POS", "A_POS", "B_POS"}]

        for d_offset in range(days, 0, -1):
            d = today - timedelta(days=d_offset)
            weekend = 1.35 if d.weekday() >= 5 else 1.0
            for org in orgs:
                for g in focus_groups:
                    base = 8 if g.code == "O_POS" else 4 if g.code == "O_NEG" else 3
                    if org.organization_type == OrganizationType.HOSPITAL:
                        demand = max(0, int(rng.gauss(base * weekend, 2)))
                        emerg = 1 if rng.random() < (0.25 if g.code == "O_NEG" else 0.1) else 0
                    else:
                        demand = max(0, int(rng.gauss(1, 1)))
                        emerg = 0
                    available = max(0, int(rng.gauss(12 if org.organization_type == OrganizationType.BLOOD_BANK else 5, 4)))
                    db.add(
                        IntelligenceDailyFact(
                            fact_date=d,
                            organization_id=org.id,
                            blood_group_id=g.id,
                            blood_component_id=rbc.id,
                            demand_units=demand,
                            emergency_request_count=emerg,
                            request_count=max(demand, 1) if demand else 0,
                            avg_units_per_request=float(demand or 0),
                            donations_units=max(0, int(rng.gauss(3 if org.organization_type == OrganizationType.BLOOD_BANK else 0.5, 1))),
                            issued_units=max(0, demand - rng.randint(0, 2)),
                            expired_units=1 if rng.random() < 0.08 else 0,
                            discarded_units=1 if rng.random() < 0.03 else 0,
                            available_units=available,
                            reserved_units=rng.randint(0, 2),
                            quarantined_units=rng.randint(0, 1),
                            dispatched_units=rng.randint(0, 2),
                        )
                    )

        now = datetime.now(timezone.utc)
        unit_n = 0
        banks = [o for o in orgs if o.organization_type == OrganizationType.BLOOD_BANK]
        hospitals = [o for o in orgs if o.organization_type == OrganizationType.HOSPITAL]
        # Surplus at South with near-expiry O-; deficit at East Trauma
        south = next(o for o in banks if "South" in o.name)
        east = next(o for o in hospitals if "East Trauma" in o.name)
        o_neg = next(g for g in groups if g.code == "O_NEG")

        for i in range(15):
            unit_n += 1
            db.add(
                BloodUnit(
                    unit_number=f"SYN-{unit_n:06d}",
                    organization_id=south.id,
                    blood_group_id=o_neg.id,
                    blood_component_id=rbc.id,
                    collection_date=now - timedelta(days=38),
                    expiry_date=now + timedelta(days=2 + (i % 4)),
                    volume_ml=280,
                    status=BloodUnitStatus.AVAILABLE,
                    storage_location="SYN-A",
                )
            )
        for i in range(2):
            unit_n += 1
            db.add(
                BloodUnit(
                    unit_number=f"SYN-{unit_n:06d}",
                    organization_id=east.id,
                    blood_group_id=o_neg.id,
                    blood_component_id=rbc.id,
                    collection_date=now - timedelta(days=5),
                    expiry_date=now + timedelta(days=30),
                    volume_ml=280,
                    status=BloodUnitStatus.AVAILABLE,
                    storage_location="SYN-B",
                )
            )
        db.add(
            BloodRequest(
                requesting_organization_id=east.id,
                blood_group_id=o_neg.id,
                blood_component_id=rbc.id,
                units_requested=10,
                priority=RequestPriority.URGENT,
                clinical_reason="trauma",
                required_by=now + timedelta(hours=6),
                status=RequestStatus.PENDING,
            )
        )

        # Dummy eligible / ineligible donors
        o_pos = next(g for g in groups if g.code == "O_POS")
        for i, eligible in enumerate([True, True, False, True]):
            user = User(
                email=f"syn-donor-{i}@example.org",
                hashed_password=get_password_hash("SyntheticPass123!"),
                role=UserRole.DONOR,
                is_active=True,
                is_verified=True,
            )
            db.add(user)
            await db.flush()
            db.add(
                Donor(
                    user_id=user.id,
                    full_name=f"Synthetic Donor {i}",
                    phone=f"555-7{i:03d}",
                    date_of_birth=date(1990, 1, 1),
                    gender="OTHER",
                    blood_group_id=o_neg.id if i % 2 == 0 else o_pos.id,
                    address="Synthetic",
                    latitude=51.50 + i * 0.01,
                    longitude=-0.10,
                    last_donation_date=today - timedelta(days=100 + i * 10),
                    is_eligible=eligible,
                )
            )
            db.add(
                Donation(
                    donor_id=None,  # filled after flush - need donor id
                    organization_id=south.id,
                    donation_date=now - timedelta(days=100),
                    status=DonationStatus.APPROVED,
                    volume_ml=450,
                )
            )

        await db.flush()
        # Fix donations with real donor ids
        donors = (await db.execute(select(Donor).where(Donor.full_name.like("Synthetic Donor %")))).scalars().all()
        dangling = (
            await db.execute(select(Donation).where(Donation.donor_id.is_(None)))
        ).scalars().all()
        # The above donor_id=None will fail FK. Don't insert donations that way.

        await db.commit()
        print(f"Seeded {len(orgs)} sites, {days} days of facts, current O- inventory, and donors.")


async def _seed_fixed():
    """Cleaner seeder without invalid donation FKs."""
    rng = random.Random(7)
    async with SessionLocal() as db:
        groups = (await db.execute(select(BloodGroup))).scalars().all()
        comps = (await db.execute(select(BloodComponent))).scalars().all()
        if not groups or not comps:
            raise RuntimeError("Seed reference data first (start the API once).")

        existing = (await db.execute(select(Organization).where(Organization.name == SITES[0][0]))).scalars().first()
        if existing:
            print("Synthetic sites already present.")
            return

        orgs = []
        for i, (name, typ, lat, lon, trauma) in enumerate(SITES):
            org = Organization(
                name=name,
                organization_type=typ,
                address=f"{i+1} Synthetic Way",
                phone=f"555-9{i:03d}",
                latitude=lat,
                longitude=lon,
                is_verified=True,
            )
            db.add(org)
            await db.flush()
            if typ == OrganizationType.HOSPITAL:
                db.add(
                    Hospital(
                        organization_id=org.id,
                        license_number=f"SYN-H-{i:03d}",
                        beds_count=150 + i * 40,
                        has_icu=True,
                        has_trauma=trauma,
                        surgical_volume_monthly=40 + i * 10,
                    )
                )
            else:
                db.add(
                    BloodBank(
                        organization_id=org.id,
                        license_number=f"SYN-B-{i:03d}",
                        storage_capacity_liters=800 + i * 100,
                        operating_hours="08:00-20:00",
                    )
                )
            orgs.append(org)

        today = date.today()
        rbc = next(c for c in comps if c.code == "PACKED_RBC")
        focus_groups = [g for g in groups if g.code in {"O_NEG", "O_POS", "A_POS", "B_POS"}]
        days = 120
        for d_offset in range(days, 0, -1):
            d = today - timedelta(days=d_offset)
            weekend = 1.35 if d.weekday() >= 5 else 1.0
            for org in orgs:
                for g in focus_groups:
                    base = 8 if g.code == "O_POS" else 4 if g.code == "O_NEG" else 3
                    if org.organization_type == OrganizationType.HOSPITAL:
                        demand = max(0, int(rng.gauss(base * weekend, 2)))
                        emerg = 1 if rng.random() < (0.25 if g.code == "O_NEG" else 0.1) else 0
                    else:
                        demand = max(0, int(rng.gauss(1, 1)))
                        emerg = 0
                    available = max(0, int(rng.gauss(12 if org.organization_type == OrganizationType.BLOOD_BANK else 5, 4)))
                    db.add(
                        IntelligenceDailyFact(
                            fact_date=d,
                            organization_id=org.id,
                            blood_group_id=g.id,
                            blood_component_id=rbc.id,
                            demand_units=demand,
                            emergency_request_count=emerg,
                            request_count=max(1, demand) if demand else 0,
                            avg_units_per_request=float(demand or 0),
                            donations_units=max(0, int(rng.gauss(3 if org.organization_type == OrganizationType.BLOOD_BANK else 0.5, 1))),
                            issued_units=max(0, demand - rng.randint(0, 2)),
                            expired_units=1 if rng.random() < 0.08 else 0,
                            discarded_units=1 if rng.random() < 0.03 else 0,
                            available_units=available,
                            reserved_units=rng.randint(0, 2),
                            quarantined_units=rng.randint(0, 1),
                            dispatched_units=rng.randint(0, 2),
                        )
                    )

        now = datetime.now(timezone.utc)
        unit_n = 0
        banks = [o for o in orgs if o.organization_type == OrganizationType.BLOOD_BANK]
        hospitals = [o for o in orgs if o.organization_type == OrganizationType.HOSPITAL]
        south = next(o for o in banks if "South" in o.name)
        east = next(o for o in hospitals if "East Trauma" in o.name)
        o_neg = next(g for g in groups if g.code == "O_NEG")
        o_pos = next(g for g in groups if g.code == "O_POS")

        for i in range(15):
            unit_n += 1
            db.add(
                BloodUnit(
                    unit_number=f"SYN-{unit_n:06d}",
                    organization_id=south.id,
                    blood_group_id=o_neg.id,
                    blood_component_id=rbc.id,
                    collection_date=now - timedelta(days=38),
                    expiry_date=now + timedelta(days=2 + (i % 4)),
                    volume_ml=280,
                    status=BloodUnitStatus.AVAILABLE,
                    storage_location="SYN-A",
                )
            )
        for _ in range(2):
            unit_n += 1
            db.add(
                BloodUnit(
                    unit_number=f"SYN-{unit_n:06d}",
                    organization_id=east.id,
                    blood_group_id=o_neg.id,
                    blood_component_id=rbc.id,
                    collection_date=now - timedelta(days=5),
                    expiry_date=now + timedelta(days=30),
                    volume_ml=280,
                    status=BloodUnitStatus.AVAILABLE,
                    storage_location="SYN-B",
                )
            )
        db.add(
            BloodRequest(
                requesting_organization_id=east.id,
                blood_group_id=o_neg.id,
                blood_component_id=rbc.id,
                units_requested=10,
                priority=RequestPriority.URGENT,
                clinical_reason="trauma",
                required_by=now + timedelta(hours=6),
                status=RequestStatus.PENDING,
            )
        )

        for i, eligible in enumerate([True, True, False, True]):
            user = User(
                email=f"syn-donor-{uuid.uuid4().hex[:8]}@example.org",
                hashed_password=get_password_hash("SyntheticPass123!"),
                role=UserRole.DONOR,
                is_active=True,
                is_verified=True,
            )
            db.add(user)
            await db.flush()
            donor = Donor(
                user_id=user.id,
                full_name=f"Synthetic Donor {i}",
                phone=f"555-7{i:03d}",
                date_of_birth=date(1990, 1, 1),
                gender="OTHER",
                blood_group_id=o_neg.id if i % 2 == 0 else o_pos.id,
                address="Synthetic",
                latitude=51.50 + i * 0.01,
                longitude=-0.10,
                last_donation_date=today - timedelta(days=100 + i * 10),
                is_eligible=eligible,
            )
            db.add(donor)
            await db.flush()
            db.add(
                Donation(
                    donor_id=donor.id,
                    organization_id=south.id,
                    donation_date=now - timedelta(days=100),
                    status=DonationStatus.APPROVED,
                    volume_ml=450,
                )
            )

        await db.commit()
        print(f"Seeded {len(orgs)} sites, {days} days of facts, current O- inventory, and donors.")


if __name__ == "__main__":
    asyncio.run(_seed_fixed())
