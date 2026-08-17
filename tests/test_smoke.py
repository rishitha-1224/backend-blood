"""Smoke tests: app boots, health + OpenAPI behave, and high-level routes exist."""


async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


async def test_openapi_schema(client):
    resp = await client.get("/api/v1/openapi.json")
    assert resp.status_code == 200
    paths = resp.json()["paths"]
    for required in [
        "/api/v1/auth/register",
        "/api/v1/blood_requests",
        "/api/v1/transfers",
        "/api/v1/reference/blood-groups",
        "/api/v1/geolocation/compatible-inventory",
        "/api/v1/notifications",
        "/api/v1/audit_logs",
    ]:
        assert required in paths, f"missing route {required}"


async def test_reference_data_public(client, reference_data):
    resp = await client.get("/api/v1/reference/blood-groups")
    assert resp.status_code == 200
    codes = {g["code"] for g in resp.json()}
    assert codes == {"A_POS", "A_NEG", "B_POS", "B_NEG", "AB_POS", "AB_NEG", "O_POS", "O_NEG"}

    resp2 = await client.get("/api/v1/reference/blood-components")
    assert resp2.status_code == 200
    comps = {c["code"] for c in resp2.json()}
    assert "WHOLE_BLOOD" in comps and "PACKED_RBC" in comps


async def test_admin_seeded(client, admin_headers):
    resp = await client.get("/api/v1/users/me", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["role"] == "ADMIN"