"""Tests for Blood Requests and AI Operational Triage Assist."""
import pytest
from conftest import future_iso


async def test_create_blood_request_and_ai_triage(client, hospital_user, reference_data):
    # 1. Create a blood request
    bg_id = reference_data["blood_groups"]["O_NEG"]
    comp_id = reference_data["blood_components"]["PACKED_RBC"]

    req_resp = await client.post(
        "/api/v1/blood_requests",
        headers=hospital_user["headers"],
        json={
            "blood_group_id": bg_id,
            "blood_component_id": comp_id,
            "units_requested": 4,
            "priority": "URGENT",
            "clinical_reason": "Emergency Trauma Room 3",
            "required_by": future_iso(days=1),
        },
    )
    assert req_resp.status_code == 201
    req_data = req_resp.json()
    req_id = req_data["id"]

    # 2. Call AI Triage operational assist endpoint
    triage_resp = await client.get(
        f"/api/v1/ai/triage/{req_id}",
        headers=hospital_user["headers"],
    )
    assert triage_resp.status_code == 200
    triage_data = triage_resp.json()

    assert "shortfall_units" in triage_data
    assert "can_fulfill_from_inventory" in triage_data
    assert "recommended_donors" in triage_data
    assert "recommended_transfers" in triage_data
    assert triage_data["source"] == "blood_intelligence_engine"
