"""Integration tests for the Intelligent Blood Matching Engine."""
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.blood_requests import BloodRequest, RequestPriority, RequestStatus
from app.models.blood_units import BloodUnit, BloodUnitStatus
from app.models.donors import Donor
from app.models.organizations import BloodBank, Hospital, Organization, OrganizationType
from app.models.users import User, UserRole
from app.schemas.matching import MatchRequestInput
from app.services import matching_service


@pytest.mark.asyncio
async def test_matching_engine_service_direct(test_app, reference_data, test_engine):
    """Test core matching engine calculations directly on DB session."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with factory() as db:
        o_pos_id = uuid.UUID(reference_data["blood_groups"]["O_POS"])
        o_neg_id = uuid.UUID(reference_data["blood_groups"]["O_NEG"])
        whole_blood_id = uuid.UUID(reference_data["blood_components"]["WHOLE_BLOOD"])

        # Create Organization 1: Verified Blood Bank 2km away
        org1 = Organization(
            name="Central Blood Bank",
            organization_type=OrganizationType.BLOOD_BANK,
            address="123 Main St",
            phone="555-1111",
            latitude=12.9716,
            longitude=77.5946,
            is_verified=True,
        )
        db.add(org1)
        await db.flush()

        bb1 = BloodBank(
            organization_id=org1.id,
            license_number=f"BB-{uuid.uuid4().hex[:6]}",
        )
        db.add(bb1)

        # Create 2 available O+ units for org1
        for i in range(2):
            unit = BloodUnit(
                unit_number=f"U-OPOS-{uuid.uuid4().hex[:6]}",
                organization_id=org1.id,
                blood_group_id=o_pos_id,
                blood_component_id=whole_blood_id,
                collection_date=datetime.now(timezone.utc) - timedelta(days=5),
                expiry_date=datetime.now(timezone.utc) + timedelta(days=30),
                volume_ml=450,
                status=BloodUnitStatus.AVAILABLE,
            )
            db.add(unit)

        # Create Organization 2: Verified Hospital 15km away with O- units (Universal Donor)
        org2 = Organization(
            name="St Jude Hospital",
            organization_type=OrganizationType.HOSPITAL,
            address="456 Oak Rd",
            phone="555-2222",
            latitude=13.0827,
            longitude=80.2707,
            is_verified=True,
        )
        db.add(org2)
        await db.flush()

        hosp2 = Hospital(
            organization_id=org2.id,
            license_number=f"HOSP-{uuid.uuid4().hex[:6]}",
        )
        db.add(hosp2)

        for i in range(2):
            unit = BloodUnit(
                unit_number=f"U-ONEG-{uuid.uuid4().hex[:6]}",
                organization_id=org2.id,
                blood_group_id=o_neg_id,
                blood_component_id=whole_blood_id,
                collection_date=datetime.now(timezone.utc) - timedelta(days=2),
                expiry_date=datetime.now(timezone.utc) + timedelta(days=33),
                volume_ml=450,
                status=BloodUnitStatus.AVAILABLE,
            )
            db.add(unit)

        # Create Donor: Eligible O+ donor nearby
        user_donor = User(
            email=f"donor-{uuid.uuid4().hex[:6]}@test.com",
            hashed_password="hash",
            role=UserRole.DONOR,
            is_active=True,
            is_verified=True,
        )
        db.add(user_donor)
        await db.flush()

        donor = Donor(
            user_id=user_donor.id,
            full_name="John Doe",
            phone="555-3333",
            date_of_birth=datetime.now(timezone.utc).date() - timedelta(days=10000),
            gender="MALE",
            blood_group_id=o_pos_id,
            latitude=12.9720,
            longitude=77.5950,
            is_eligible=True,
        )
        db.add(donor)
        await db.commit()

        # Run Engine for O+ recipient
        inp = MatchRequestInput(
            blood_group_id=o_pos_id,
            blood_component_id=whole_blood_id,
            units_requested=2,
            priority=RequestPriority.HIGH,
            latitude=12.9716,
            longitude=77.5946,
            radius_km=500.0,
            limit=10,
        )

        response = await matching_service.find_matches(db, inp)

        assert response.total_matches_found >= 3
        assert len(response.matches) >= 3

        # Highest score should be Central Blood Bank (Exact O+ match + sufficient stock + 0km away)
        top_match = response.matches[0]
        assert top_match.source_name == "Central Blood Bank"
        assert top_match.match_type == "EXACT_MATCH"
        assert top_match.available_units == 2
        assert top_match.match_score >= 90.0
        assert any("Exact Blood Group Match" in r for r in top_match.reasons)

        # Verify donor is included
        donor_matches = [m for m in response.matches if m.source_type == "DONOR"]
        assert len(donor_matches) > 0
        assert donor_matches[0].source_name == "John Doe"


@pytest.mark.asyncio
async def test_matching_api_endpoints(client, hospital_user, reference_data):
    """Test API router endpoints /api/v1/matching/find-matches and /api/v1/matching/request/{id}."""
    headers = hospital_user["headers"]
    org_id = hospital_user["organization_id"]
    o_pos_id = reference_data["blood_groups"]["O_POS"]
    whole_blood_id = reference_data["blood_components"]["WHOLE_BLOOD"]

    # 1. Post request to /api/v1/matching/find-matches
    payload = {
        "blood_group_id": o_pos_id,
        "blood_component_id": whole_blood_id,
        "units_requested": 1,
        "priority": "URGENT",
        "latitude": 51.5074,
        "longitude": -0.1278,
        "radius_km": 100.0,
        "limit": 10,
    }

    res = await client.post("/api/v1/matching/find-matches", json=payload, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "recipient_blood_group" in data
    assert "requested_component" in data
    assert "matches" in data

    # 2. Create a Blood Request and query matching by request_id
    br_payload = {
        "hospital_id": org_id,
        "blood_group_id": o_pos_id,
        "blood_component_id": whole_blood_id,
        "units_requested": 2,
        "priority": "CRITICAL",
        "required_by": (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        "clinical_reason": "Emergency surgery",
    }
    br_res = await client.post("/api/v1/blood_requests", json=br_payload, headers=headers)
    assert br_res.status_code == 201
    br_id = br_res.json()["id"]

    req_match_res = await client.get(f"/api/v1/matching/request/{br_id}", headers=headers)
    assert req_match_res.status_code == 200
    req_match_data = req_match_res.json()
    assert req_match_data["request_id"] == br_id
    assert req_match_data["units_requested"] == 2
    assert req_match_data["priority"] == "CRITICAL"
