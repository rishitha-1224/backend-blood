"""Tests for authentication and user management endpoints."""
import pytest


async def test_register_duplicate_email(client):
    email = "duplicate@test.org"
    resp1 = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "role": "ADMIN", "profile": {}},
    )
    assert resp1.status_code == 201

    resp2 = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "role": "ADMIN", "profile": {}},
    )
    assert resp2.status_code == 409


async def test_login_invalid_password(client):
    email = "testuser@test.org"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "CorrectPassword123!", "role": "ADMIN", "profile": {}},
    )
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "WrongPassword!"},
    )
    assert resp.status_code == 401


async def test_token_refresh(client):
    email = "refreshtest@test.org"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "role": "ADMIN", "profile": {}},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "Password123!"},
    )
    refresh_token = login_resp.json()["refresh_token"]

    resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert resp.status_code == 200
    assert "access_token" in resp.json()


async def test_get_current_user_me(client, hospital_user):
    resp = await client.get("/api/v1/users/me", headers=hospital_user["headers"])
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == hospital_user["email"]
    assert data["role"] == "HOSPITAL"
