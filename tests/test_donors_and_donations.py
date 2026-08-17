"""Tests for Donor profile and Donation workflow."""
import pytest


async def test_get_donor_me(client, donor_user, reference_data):
    resp = await client.get("/api/v1/donors/me", headers=donor_user["headers"])
    assert resp.status_code == 200
    data = resp.json()
    assert data["full_name"] == "Jane Donor"
    assert data["is_eligible"] is True


async def test_update_donor_profile(client, donor_user):
    resp = await client.patch(
        "/api/v1/donors/me",
        headers=donor_user["headers"],
        json={"phone": "555-9999", "address": "99 New Address St"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["phone"] == "555-9999"
    assert data["address"] == "99 New Address St"


async def test_donation_lifecycle(client, blood_bank_user, donor_user):
    # 1. Schedule a donation
    donor_profile = (await client.get("/api/v1/donors/me", headers=donor_user["headers"])).json()
    donor_id = donor_profile["id"]

    create_resp = await client.post(
        "/api/v1/donations",
        headers=blood_bank_user["headers"],
        json={
            "donor_id": donor_id,
            "organization_id": blood_bank_user["organization_id"],
            "donation_date": "2026-08-15T10:00:00Z",
            "volume_ml": 450,
        },
    )
    assert create_resp.status_code == 201
    donation = create_resp.json()
    donation_id = donation["id"]

    # 2. Update status to SCREENING
    screen_resp = await client.patch(
        f"/api/v1/donations/{donation_id}/status",
        headers=blood_bank_user["headers"],
        json={"status": "SCREENING"},
    )
    assert screen_resp.status_code == 200
    assert screen_resp.json()["status"] == "SCREENING"

    # 3. Transition SCREENING -> COLLECTION (with valid screening results)
    collect_resp = await client.patch(
        f"/api/v1/donations/{donation_id}/status",
        headers=blood_bank_user["headers"],
        json={
            "status": "COLLECTION",
            "volume_ml": 450,
            "screening_results": {
                "weight_kg": 65.0,
                "temperature_c": 36.6,
                "pulse_bpm": 72,
                "systolic_bp": 120,
                "diastolic_bp": 80,
                "hemoglobin_g_dl": 14.2,
                "general_eligibility": True,
            },
        },
    )
    assert collect_resp.status_code == 200
    assert collect_resp.json()["status"] == "COLLECTION"


async def test_donor_can_view_own_donations(client, blood_bank_user, donor_user):
    donor_profile = (await client.get("/api/v1/donors/me", headers=donor_user["headers"])).json()
    donor_id = donor_profile["id"]

    # Create donation record
    create_resp = await client.post(
        "/api/v1/donations",
        headers=blood_bank_user["headers"],
        json={
            "donor_id": donor_id,
            "organization_id": blood_bank_user["organization_id"],
            "donation_date": "2026-08-15T10:00:00Z",
            "volume_ml": 450,
        },
    )
    assert create_resp.status_code == 201

    # DONOR role fetches donations without donor_id query param
    resp1 = await client.get("/api/v1/donations", headers=donor_user["headers"])
    assert resp1.status_code == 200
    donations1 = resp1.json()
    assert len(donations1) >= 1
    assert donations1[0]["donor_id"] == donor_id

    # DONOR role fetches donations with own donor_id query param
    resp2 = await client.get(f"/api/v1/donations?donor_id={donor_id}", headers=donor_user["headers"])
    assert resp2.status_code == 200
    donations2 = resp2.json()
    assert len(donations2) >= 1
    assert donations2[0]["donor_id"] == donor_id

    # DONOR role fetches via /api/v1/donations/my
    resp3 = await client.get("/api/v1/donations/my", headers=donor_user["headers"])
    assert resp3.status_code == 200
    assert len(resp3.json()) >= 1

    # DONOR role trying to fetch another donor_id gets 403 Forbidden
    import uuid
    fake_donor_id = str(uuid.uuid4())
    resp_forbidden = await client.get(f"/api/v1/donations?donor_id={fake_donor_id}", headers=donor_user["headers"])
    assert resp_forbidden.status_code == 403

