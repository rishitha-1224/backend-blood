"""
Pytest configuration for the Blood Bank & Hospital Management System backend.

Uses a dedicated PostgreSQL test database (`blood_mngmnt_test`):
- creates the database if missing
- applies Alembic migrations (source of truth)
- seeds reference data (blood groups / components / compatibility / admin)
- provides an ASGI HTTP client with the DB session dependency overridden
to the test database, so production data is never touched.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# ---------------------------------------------------------------------------
# Paths & URLs
# ---------------------------------------------------------------------------
BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DB_NAME = "blood_mngmnt_test"

from app.core.config import settings  # noqa: E402

_DB_URL_RAW = settings.DATABASE_URL


def _swap_database(url: str, new_db: str) -> str:
    """Replace only the database name segment of a connection URL.

    Uses raw string manipulation instead of SQLAlchemy URL re-rendering so that
    credentials (which may contain special characters) survive unchanged.
    """
    head, _, _ = url.rpartition("/")
    return f"{head}/{new_db}"


TEST_DB_URL = _swap_database(_DB_URL_RAW, TEST_DB_NAME)
ADMIN_DB_URL = _swap_database(_DB_URL_RAW, "postgres")

# Tables holding transactional business data. Reference data is seeded once
# per session and deliberately NOT truncated between tests.
TRUNCATE_TABLES = [
    "transfer_items",
    "transfers",
    "blood_units",
    "donations",
    "blood_requests",
    "donors",
    "hospitals",
    "blood_banks",
    # "users",        # keep seeded users (e.g. admin) across tests
    "organizations",
    "notifications",
    "audit_logs",
]

# ---------------------------------------------------------------------------
# Reference data constants (mirror app.main seed values)
# ---------------------------------------------------------------------------
BLOOD_GROUPS = [
    {"code": "A_POS", "name": "A+"},
    {"code": "A_NEG", "name": "A-"},
    {"code": "B_POS", "name": "B+"},
    {"code": "B_NEG", "name": "B-"},
    {"code": "AB_POS", "name": "AB+"},
    {"code": "AB_NEG", "name": "AB-"},
    {"code": "O_POS", "name": "O+"},
    {"code": "O_NEG", "name": "O-"},
]

BLOOD_COMPONENTS = [
    {"code": "WHOLE_BLOOD", "name": "Whole Blood", "description": "Unprocessed whole blood", "default_volume_ml": 450, "shelf_life_days": 35},
    {"code": "PACKED_RBC", "name": "Packed RBC", "description": "Packed red blood cells", "default_volume_ml": 280, "shelf_life_days": 42},
    {"code": "PLASMA", "name": "Plasma", "description": "Fresh frozen plasma", "default_volume_ml": 200, "shelf_life_days": 365},
    {"code": "PLATELETS", "name": "Platelets", "description": "Platelet concentrate", "default_volume_ml": 50, "shelf_life_days": 5},
    {"code": "CRYOPRECIPITATE", "name": "Cryoprecipitate", "description": "Cryoprecipitate from plasma", "default_volume_ml": 15, "shelf_life_days": 365},
]

RBC_COMPAT = {
    "O_NEG": ["A_POS", "A_NEG", "B_POS", "B_NEG", "AB_POS", "AB_NEG", "O_POS", "O_NEG"],
    "O_POS": ["A_POS", "B_POS", "AB_POS", "O_POS"],
    "A_NEG": ["A_POS", "A_NEG", "AB_POS", "AB_NEG"],
    "A_POS": ["A_POS", "AB_POS"],
    "B_NEG": ["B_POS", "B_NEG", "AB_POS", "AB_NEG"],
    "B_POS": ["B_POS", "AB_POS"],
    "AB_NEG": ["AB_POS", "AB_NEG"],
    "AB_POS": ["AB_POS"],
}

PLASMA_COMPAT = {
    "AB_POS": ["A_POS", "A_NEG", "B_POS", "B_NEG", "AB_POS", "AB_NEG", "O_POS", "O_NEG"],
    "AB_NEG": ["A_POS", "A_NEG", "B_POS", "B_NEG", "AB_POS", "AB_NEG", "O_POS", "O_NEG"],
    "A_POS": ["A_POS", "A_NEG", "O_POS", "O_NEG"],
    "A_NEG": ["A_POS", "A_NEG", "O_POS", "O_NEG"],
    "B_POS": ["B_POS", "B_NEG", "O_POS", "O_NEG"],
    "B_NEG": ["B_POS", "B_NEG", "O_POS", "O_NEG"],
    "O_POS": ["O_POS", "O_NEG"],
    "O_NEG": ["O_POS", "O_NEG"],
}

# ---------------------------------------------------------------------------
# Session-scoped test database: create -> Alembic migrate -> seed
# ---------------------------------------------------------------------------
async def _ensure_test_database() -> None:
    """Create the test database if it does not exist yet."""
    if "sqlite" in TEST_DB_URL:
        return
    engine = create_async_engine(ADMIN_DB_URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            exists = await conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": TEST_DB_NAME},
            )
            if exists.scalar() is None:
                await conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    finally:
        await engine.dispose()


async def _seed_reference_data(db) -> None:
    from app.models.reference_tables import BloodCompatibility, BloodComponent, BloodGroup
    from app.models.users import User, UserRole
    from sqlalchemy import select
    from app.core.security import get_password_hash

    existing = (await db.execute(select(BloodGroup))).scalars().all()
    group_map = {g.code: g.id for g in existing}
    for bg in BLOOD_GROUPS:
        if bg["code"] not in group_map:
            obj = BloodGroup(**bg)
            db.add(obj)
            await db.flush()
            group_map[obj.code] = obj.id
    await db.commit()

    existing_comps = (await db.execute(select(BloodComponent))).scalars().all()
    comp_codes = {c.code for c in existing_comps}
    for comp in BLOOD_COMPONENTS:
        if comp["code"] not in comp_codes:
            db.add(BloodComponent(**comp))
    await db.commit()

    existing_compats = (await db.execute(select(BloodCompatibility))).scalars().all()
    existing_keys = {
        (c.donor_blood_group_id, c.recipient_blood_group_id, c.component_type)
        for c in existing_compats
    }
    for donor_code, recipients in RBC_COMPAT.items():
        for rec_code in recipients:
            for comp_type in ("WHOLE_BLOOD", "PACKED_RBC", "PLATELETS"):
                key = (group_map[donor_code], group_map[rec_code], comp_type)
                if key not in existing_keys:
                    db.add(BloodCompatibility(
                        donor_blood_group_id=group_map[donor_code],
                        recipient_blood_group_id=group_map[rec_code],
                        component_type=comp_type,
                        is_compatible=True,
                    ))
                    existing_keys.add(key)
    for donor_code, recipients in PLASMA_COMPAT.items():
        for rec_code in recipients:
            for comp_type in ("PLASMA", "CRYOPRECIPITATE"):
                key = (group_map[donor_code], group_map[rec_code], comp_type)
                if key not in existing_keys:
                    db.add(BloodCompatibility(
                        donor_blood_group_id=group_map[donor_code],
                        recipient_blood_group_id=group_map[rec_code],
                        component_type=comp_type,
                        is_compatible=True,
                    ))
                    existing_keys.add(key)
    await db.commit()

    admin = (await db.execute(
        select(User).filter(User.email == settings.INITIAL_ADMIN_EMAIL)
    )).scalars().first()
    if admin is None:
        db.add(User(
            email=settings.INITIAL_ADMIN_EMAIL,
            hashed_password=get_password_hash(settings.INITIAL_ADMIN_PASSWORD),
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        ))
        await db.commit()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _setup_test_database():
    """Create + migrate + seed the test database once per session."""
    await _ensure_test_database()

    engine = create_async_engine(TEST_DB_URL, future=True, pool_pre_ping=True)
    async with engine.begin() as conn:
        from app.models.base import Base
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as db:
        await _seed_reference_data(db)
    await engine.dispose()
    yield


# ---------------------------------------------------------------------------
# Test engine / sessions / app / client
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture(scope="session")
async def test_engine():
    engine = create_async_engine(TEST_DB_URL, future=True, pool_pre_ping=True)
    yield engine
    await engine.dispose()


async def _cleanup_tables(test_engine) -> None:
    async with test_engine.begin() as conn:
        if test_engine.dialect.name == "sqlite":
            for table in TRUNCATE_TABLES:
                await conn.execute(text(f"DELETE FROM {table}"))
        else:
            await conn.execute(
                text(f"TRUNCATE {', '.join(TRUNCATE_TABLES)} RESTART IDENTITY CASCADE")
            )


@pytest_asyncio.fixture(autouse=True)
async def _clean_between_tests(test_engine):
    """Cleans transient business data before every test (reference data kept)."""
    await _cleanup_tables(test_engine)
    yield


@pytest_asyncio.fixture(scope="session")
async def test_app(test_engine, _setup_test_database):
    from app.main import app
    from app.db.session import get_db

    factory = async_sessionmaker(test_engine, expire_on_commit=False, autoflush=False)

    async def _override_get_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    yield app
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(test_app):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------------------
# Reference data helper
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture(scope="session")
async def reference_data(test_engine):
    """Map of blood group/component codes to their seeded UUIDs."""
    from sqlalchemy import select
    from app.models.reference_tables import BloodComponent, BloodGroup

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_factory() as db:
        groups = (await db.execute(select(BloodGroup))).scalars().all()
        comps = (await db.execute(select(BloodComponent))).scalars().all()
        return {
            "blood_groups": {g.code: str(g.id) for g in groups},
            "blood_components": {c.code: str(c.id) for c in comps},
        }


# ---------------------------------------------------------------------------
# Auth / profile helpers
# ---------------------------------------------------------------------------
ADMIN_EMAIL = "admin@bloodlink.org"
ADMIN_PASSWORD = "AdminSecurePassword123!"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def register_user(client, email, password, role, profile):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "role": role, "profile": profile},
    )
    assert resp.status_code == 201, f"register failed: {resp.status_code} {resp.text}"
    return resp.json()


async def login_user(client, email, password):
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )
    assert resp.status_code == 200, f"login failed: {resp.status_code} {resp.text}"
    return resp.json()


@pytest_asyncio.fixture
async def admin_headers(client):
    """Get admin auth headers by ensuring admin exists and logging in."""
    # Ensure admin exists by attempting registration
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD,
            "role": "ADMIN",
            "profile": {},
        },
    )

    tokens = await login_user(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    return bearer(tokens["access_token"])


def _hospital_profile():
    return {
        "name": "City General Hospital",
        "address": "1 Hospital Road, Springfield",
        "phone": "555-0100",
        "license_number": f"LIC-H-{uuid.uuid4().hex[:8].upper()}",
        "beds_count": 200,
        "has_icu": True,
        "latitude": 51.5074,
        "longitude": -0.1278,
    }


def _blood_bank_profile():
    return {
        "name": "Metro Blood Bank",
        "address": "2 Donor Ave, Springfield",
        "phone": "555-0200",
        "license_number": f"LIC-B-{uuid.uuid4().hex[:8].upper()}",
        "storage_capacity_liters": 1000,
        "operating_hours": "08:00-20:00",
        "latitude": 51.5000,
        "longitude": -0.1000,
    }


@pytest_asyncio.fixture
async def hospital_user(client):
    """Register a HOSPITAL user + organization; returns ids + auth headers."""
    email = f"hospital-{uuid.uuid4().hex[:8]}@test.org"
    user = await register_user(client, email, "StrongPass123!", "HOSPITAL", _hospital_profile())
    tokens = await login_user(client, email, "StrongPass123!")
    return {
        "email": email,
        "user_id": user["id"],
        "organization_id": user["organization_id"],
        "headers": bearer(tokens["access_token"]),
    }


@pytest_asyncio.fixture
async def blood_bank_user(client):
    """Register a BLOOD_BANK user + organization; returns ids + auth headers."""
    email = f"bloodbank-{uuid.uuid4().hex[:8]}@test.org"
    user = await register_user(client, email, "StrongPass123!", "BLOOD_BANK", _blood_bank_profile())
    tokens = await login_user(client, email, "StrongPass123!")
    return {
        "email": email,
        "user_id": user["id"],
        "organization_id": user["organization_id"],
        "headers": bearer(tokens["access_token"]),
    }


@pytest_asyncio.fixture
async def donor_user(client, reference_data):
    """Register a DONOR user + profile using a seeded blood group."""
    email = f"donor-{uuid.uuid4().hex[:8]}@test.org"
    profile = {
        "full_name": "Jane Donor",
        "phone": "555-0300",
        "date_of_birth": "1990-04-12",
        "gender": "FEMALE",
        "blood_group_id": reference_data["blood_groups"]["O_POS"],
        "address": "3 Donor Lane, Springfield",
    }
    user = await register_user(client, email, "StrongPass123!", "DONOR", profile)
    tokens = await login_user(client, email, "StrongPass123!")
    return {
        "email": email,
        "user_id": user["id"],
        "headers": bearer(tokens["access_token"]),
    }


def future_iso(days: int = 7) -> str:
    """ISO datetime `days` from now in UTC."""
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def past_iso(days: int = 1) -> str:
    """ISO datetime `days` before now in UTC."""
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()