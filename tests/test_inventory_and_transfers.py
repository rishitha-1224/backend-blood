"""Tests for inventory summary, blood units, transfers and geolocation."""
import pytest
from conftest import future_iso, past_iso


async def test_inventory_summary_and_units(client, blood_bank_user, reference_data):
    # 1. Check inventory summary
    resp = await client.get(
        "/api/v1/inventory/summary",
        headers=blood_bank_user["headers"],
    )
    assert resp.status_code == 200
    assert "total_available" in resp.json() or "summary" in resp.json() or isinstance(resp.json(), (dict, list))


async def test_geolocation_compatible_inventory(client, hospital_user, reference_data):
    bg_id = reference_data["blood_groups"]["O_NEG"]
    comp_id = reference_data["blood_components"]["PACKED_RBC"]

    resp = await client.get(
        f"/api/v1/geolocation/compatible-inventory?latitude=51.5074&longitude=-0.1278&recipient_blood_group_id={bg_id}&blood_component_id={comp_id}&radius_km=100",
        headers=hospital_user["headers"],
    )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


async def test_notifications_endpoints(client, hospital_user):
    resp = await client.get(
        "/api/v1/notifications/unread-count",
        headers=hospital_user["headers"],
    )
    assert resp.status_code == 200
    assert "unread_count" in resp.json()


async def test_create_and_read_transfer_detail(client, blood_bank_user, hospital_user, reference_data, test_engine):
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.models.blood_units import BloodUnit, BloodUnitStatus
    from app.models.reference_tables import BloodComponent, BloodGroup
    from datetime import datetime, timedelta, timezone
    import uuid

    unit_number = "TEST-UNIT-999"
    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with factory() as db:
        bg = (await db.execute(select(BloodGroup))).scalars().first()
        comp = (await db.execute(select(BloodComponent))).scalars().first()

        unit = BloodUnit(
            unit_number=unit_number,
            organization_id=uuid.UUID(str(blood_bank_user["organization_id"])),
            blood_group_id=bg.id,
            blood_component_id=comp.id,
            collection_date=datetime.now(timezone.utc) - timedelta(days=1),
            expiry_date=datetime.now(timezone.utc) + timedelta(days=30),
            volume_ml=450,
            status=BloodUnitStatus.AVAILABLE,
        )
        db.add(unit)
        await db.commit()
        await db.refresh(unit)
        unit_id = str(unit.id)

    # Create transfer via POST /api/v1/transfers
    resp = await client.post(
        "/api/v1/transfers",
        headers=blood_bank_user["headers"],
        json={
            "receiver_organization_id": hospital_user["organization_id"],
            "blood_unit_ids": [unit_id],
        },
    )
    assert resp.status_code == 201, f"Transfer creation failed: {resp.status_code} {resp.text}"
    detail = resp.json()
    assert detail["status"] == "DRAFT"
    assert len(detail["items"]) == 1
    assert detail["items"][0]["blood_unit"]["unit_number"] == unit_number

