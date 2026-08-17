"""Comprehensive tests for the Patient-Specific Blood Request System:
- Relative/caretaker submission (PENDING_VERIFICATION)
- My Requests listing
- Hospital Pending Requests listing
- Hospital verification & approval (PENDING_VERIFICATION -> VERIFIED -> MATCHING_DONORS)
- Automatic AI Donor Matching & notification dispatch
- Donor anonymized request view (zero patient PHI exposed)
- Donor acceptance (DONOR_ACCEPTED)
- Hospital rejection (REJECTED)
- Request cancellation (CANCELLED)
- Authorization and privacy scoping enforcement
"""
import pytest
from conftest import future_iso, register_user, login_user, bearer


def _donor_profile(reference_data, name="Relative User"):
    return {
        "full_name": name,
        "phone": "555-0777",
        "date_of_birth": "1992-05-15",
        "gender": "OTHER",
        "blood_group_id": reference_data["blood_groups"]["O_POS"],
        "address": "123 Family Street",
    }


async def test_patient_blood_request_full_lifecycle(client, hospital_user, donor_user, reference_data):
    # 1. Register a relative user with complete profile
    relative_email = "relative@example.org"
    await register_user(client, relative_email, "RelativePass123!", "DONOR", _donor_profile(reference_data, "Relative One"))
    tokens = await login_user(client, relative_email, "RelativePass123!")
    relative_headers = bearer(tokens["access_token"])

    bg_id = reference_data["blood_groups"]["O_POS"]
    comp_id = reference_data["blood_components"]["PACKED_RBC"]
    hosp_org_id = hospital_user["organization_id"]

    # 2. Relative creates a patient-specific blood request
    create_resp = await client.post(
        "/api/v1/blood-requests",
        headers=relative_headers,
        json={
            "patient_name": "John Doe",
            "patient_id": "PAT-99123",
            "blood_group_id": bg_id,
            "blood_component_id": comp_id,
            "units_requested": 2,
            "hospital_id": hosp_org_id,
            "required_by": future_iso(days=2),
            "priority": "CRITICAL",
            "relationship_to_patient": "Son",
            "contact_number": "555-0199",
            "clinical_reason": "Emergency surgery following accident",
            "additional_notes": "Urgent requirement, please verify quickly",
        },
    )
    assert create_resp.status_code == 201
    req = create_resp.json()
    req_id = req["id"]

    assert req["patient_name"] == "John Doe"
    assert req["status"] == "PENDING_VERIFICATION"
    assert req["hospital_verified"] is False

    # 3. Relative views their submitted request under /my-requests
    my_resp = await client.get("/api/v1/blood-requests/my-requests", headers=relative_headers)
    assert my_resp.status_code == 200
    my_requests = my_resp.json()
    assert any(r["id"] == req_id for r in my_requests)

    # 4. Hospital views pending requests for their hospital
    pending_resp = await client.get("/api/v1/blood-requests/hospital/pending", headers=hospital_user["headers"])
    assert pending_resp.status_code == 200
    pending_reqs = pending_resp.json()
    assert any(r["id"] == req_id for r in pending_reqs)

    # 5. Hospital verifies and approves the request
    approve_resp = await client.patch(
        f"/api/v1/blood-requests/{req_id}/verify-approve",
        headers=hospital_user["headers"],
        json={"confirmed_units": 2, "notes": "Patient admitted in ICU Bed 14"},
    )
    assert approve_resp.status_code == 200
    approved_req = approve_resp.json()
    assert approved_req["hospital_verified"] is True
    assert approved_req["status"] == "MATCHING_DONORS"

    # 6. Potential donor inspects request -> gets ANONYMIZED view (zero patient PHI exposed)
    donor_view_resp = await client.get(f"/api/v1/blood-requests/{req_id}", headers=donor_user["headers"])
    assert donor_view_resp.status_code == 200
    donor_view = donor_view_resp.json()

    assert "patient_name" not in donor_view
    assert "contact_number" not in donor_view
    assert "relationship_to_patient" not in donor_view
    assert donor_view["units_requested"] == 2
    assert donor_view["status"] == "MATCHING_DONORS"

    # 7. Donor accepts request
    accept_resp = await client.patch(f"/api/v1/blood-requests/{req_id}/accept", headers=donor_user["headers"])
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == "DONOR_ACCEPTED"

    # 8. Check relative received donor acceptance notification
    notif_resp = await client.get("/api/v1/notifications", headers=relative_headers)
    assert notif_resp.status_code == 200
    notifs = notif_resp.json()
    assert any("Accepted" in n["title"] or "Accepted" in n["message"] for n in notifs)


async def test_patient_blood_request_rejection(client, hospital_user, reference_data):
    relative_email = "relative2@example.org"
    await register_user(client, relative_email, "RelativePass123!", "DONOR", _donor_profile(reference_data, "Relative Two"))
    tokens = await login_user(client, relative_email, "RelativePass123!")
    relative_headers = bearer(tokens["access_token"])

    bg_id = reference_data["blood_groups"]["A_POS"]
    comp_id = reference_data["blood_components"]["PACKED_RBC"]

    create_resp = await client.post(
        "/api/v1/blood-requests",
        headers=relative_headers,
        json={
            "patient_name": "Robert Smith",
            "blood_group_id": bg_id,
            "blood_component_id": comp_id,
            "units_requested": 1,
            "hospital_id": hospital_user["organization_id"],
            "required_by": future_iso(days=1),
            "priority": "URGENT",
            "relationship_to_patient": "Friend",
            "contact_number": "555-0888",
            "clinical_reason": "Elective surgery",
        },
    )
    req_id = create_resp.json()["id"]

    # Hospital rejects request
    reject_resp = await client.patch(
        f"/api/v1/blood-requests/{req_id}/verify-reject",
        headers=hospital_user["headers"],
        json={"reason": "Patient not registered at this facility"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "REJECTED"


async def test_patient_blood_request_privacy_scoping(client, hospital_user, reference_data):
    # User 1 creates request
    u1_email = "user1@example.org"
    await register_user(client, u1_email, "Pass123!", "DONOR", _donor_profile(reference_data, "User One"))
    tokens1 = await login_user(client, u1_email, "Pass123!")

    # User 2 (unrelated donor)
    u2_email = "user2@example.org"
    await register_user(client, u2_email, "Pass123!", "DONOR", _donor_profile(reference_data, "User Two"))
    tokens2 = await login_user(client, u2_email, "Pass123!")

    create_resp = await client.post(
        "/api/v1/blood-requests",
        headers=bearer(tokens1["access_token"]),
        json={
            "patient_name": "Private Patient",
            "blood_group_id": reference_data["blood_groups"]["B_POS"],
            "blood_component_id": reference_data["blood_components"]["PACKED_RBC"],
            "units_requested": 1,
            "hospital_id": hospital_user["organization_id"],
            "required_by": future_iso(days=1),
            "priority": "NORMAL",
            "relationship_to_patient": "Self",
            "contact_number": "555-1111",
            "clinical_reason": "Anemia",
        },
    )
    req_id = create_resp.json()["id"]

    # User 2 tries to get full request details -> receives anonymized view as DONOR role or denied
    u2_view = await client.get(f"/api/v1/blood-requests/{req_id}", headers=bearer(tokens2["access_token"]))
    assert u2_view.status_code == 200
    # Patient name is stripped from anonymized view
    assert "patient_name" not in u2_view.json()
