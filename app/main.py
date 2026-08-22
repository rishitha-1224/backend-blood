"""
Blood Bank & Hospital Management System — FastAPI Application Entry Point
"""
import asyncio
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models.base import Base
from app.models.reference_tables import BloodComponent, BloodCompatibility, BloodGroup
from app.models.users import User, UserRole
from app.core.security import get_password_hash


# ---------------------------------------------------------------------------
# Reference data seeding (idempotent)
# ---------------------------------------------------------------------------

BLOOD_GROUPS = [
    {"code": "A_POS",  "name": "A+"},
    {"code": "A_NEG",  "name": "A-"},
    {"code": "B_POS",  "name": "B+"},
    {"code": "B_NEG",  "name": "B-"},
    {"code": "AB_POS", "name": "AB+"},
    {"code": "AB_NEG", "name": "AB-"},
    {"code": "O_POS",  "name": "O+"},
    {"code": "O_NEG",  "name": "O-"},
]

BLOOD_COMPONENTS = [
    {"code": "WHOLE_BLOOD",     "name": "Whole Blood",     "description": "Unprocessed whole blood",       "default_volume_ml": 450, "shelf_life_days": 35},
    {"code": "PACKED_RBC",      "name": "Packed RBC",      "description": "Packed red blood cells",        "default_volume_ml": 280, "shelf_life_days": 42},
    {"code": "PLASMA",          "name": "Plasma",          "description": "Fresh frozen plasma",           "default_volume_ml": 200, "shelf_life_days": 365},
    {"code": "PLATELETS",       "name": "Platelets",       "description": "Platelet concentrate",          "default_volume_ml": 50,  "shelf_life_days": 5},
    {"code": "CRYOPRECIPITATE", "name": "Cryoprecipitate", "description": "Cryoprecipitate from plasma",  "default_volume_ml": 15,  "shelf_life_days": 365},
]

# Standard RBC/Whole-Blood compatibility matrix (donor → recipient)
# O- is universal donor for RBC; AB+ is universal recipient for RBC
RBC_COMPATIBILITY = {
    "O_NEG":  ["A_POS","A_NEG","B_POS","B_NEG","AB_POS","AB_NEG","O_POS","O_NEG"],
    "O_POS":  ["A_POS","B_POS","AB_POS","O_POS"],
    "A_NEG":  ["A_POS","A_NEG","AB_POS","AB_NEG"],
    "A_POS":  ["A_POS","AB_POS"],
    "B_NEG":  ["B_POS","B_NEG","AB_POS","AB_NEG"],
    "B_POS":  ["B_POS","AB_POS"],
    "AB_NEG": ["AB_POS","AB_NEG"],
    "AB_POS": ["AB_POS"],
}

# Plasma compatibility is reversed (AB is universal donor for plasma)
PLASMA_COMPATIBILITY = {
    "AB_POS": ["A_POS","A_NEG","B_POS","B_NEG","AB_POS","AB_NEG","O_POS","O_NEG"],
    "AB_NEG": ["A_POS","A_NEG","B_POS","B_NEG","AB_POS","AB_NEG","O_POS","O_NEG"],
    "A_POS":  ["A_POS","A_NEG","O_POS","O_NEG"],
    "A_NEG":  ["A_POS","A_NEG","O_POS","O_NEG"],
    "B_POS":  ["B_POS","B_NEG","O_POS","O_NEG"],
    "B_NEG":  ["B_POS","B_NEG","O_POS","O_NEG"],
    "O_POS":  ["O_POS","O_NEG"],
    "O_NEG":  ["O_POS","O_NEG"],
}


async def seed_reference_data() -> None:
    """Seed blood groups, components, compatibility matrix, and initial admin user."""
    async with SessionLocal() as db:
        # --- Blood Groups ---
        existing = (await db.execute(select(BloodGroup))).scalars().all()
        existing_codes = {bg.code for bg in existing}
        group_map: dict[str, uuid.UUID] = {bg.code: bg.id for bg in existing}

        for bg in BLOOD_GROUPS:
            if bg["code"] not in existing_codes:
                obj = BloodGroup(**bg)
                db.add(obj)
                await db.flush()
                group_map[obj.code] = obj.id
        await db.commit()

        # Refresh the map
        all_groups = (await db.execute(select(BloodGroup))).scalars().all()
        group_map = {bg.code: bg.id for bg in all_groups}

        # --- Blood Components ---
        existing_comps = (await db.execute(select(BloodComponent))).scalars().all()
        existing_comp_codes = {c.code for c in existing_comps}

        for comp in BLOOD_COMPONENTS:
            if comp["code"] not in existing_comp_codes:
                db.add(BloodComponent(**comp))
        await db.commit()

        # --- Compatibility Matrix ---
        existing_compat = (await db.execute(select(BloodCompatibility))).scalars().all()
        existing_compat_set = {
            (c.donor_blood_group_id, c.recipient_blood_group_id, c.component_type)
            for c in existing_compat
        }

        # RBC compatibility (applies to WHOLE_BLOOD and PACKED_RBC)
        for donor_code, recipients in RBC_COMPATIBILITY.items():
            donor_id = group_map.get(donor_code)
            if not donor_id:
                continue
            for recipient_code in recipients:
                recipient_id = group_map.get(recipient_code)
                if not recipient_id:
                    continue
                for comp_type in ["WHOLE_BLOOD", "PACKED_RBC"]:
                    key = (donor_id, recipient_id, comp_type)
                    if key not in existing_compat_set:
                        db.add(BloodCompatibility(
                            donor_blood_group_id=donor_id,
                            recipient_blood_group_id=recipient_id,
                            component_type=comp_type,
                            is_compatible=True,
                        ))
                        existing_compat_set.add(key)

        # Plasma compatibility (applies to PLASMA and CRYOPRECIPITATE)
        for donor_code, recipients in PLASMA_COMPATIBILITY.items():
            donor_id = group_map.get(donor_code)
            if not donor_id:
                continue
            for recipient_code in recipients:
                recipient_id = group_map.get(recipient_code)
                if not recipient_id:
                    continue
                for comp_type in ["PLASMA", "CRYOPRECIPITATE"]:
                    key = (donor_id, recipient_id, comp_type)
                    if key not in existing_compat_set:
                        db.add(BloodCompatibility(
                            donor_blood_group_id=donor_id,
                            recipient_blood_group_id=recipient_id,
                            component_type=comp_type,
                            is_compatible=True,
                        ))
                        existing_compat_set.add(key)

        # Platelet compatibility (same as RBC for simplicity)
        for donor_code, recipients in RBC_COMPATIBILITY.items():
            donor_id = group_map.get(donor_code)
            if not donor_id:
                continue
            for recipient_code in recipients:
                recipient_id = group_map.get(recipient_code)
                if not recipient_id:
                    continue
                key = (donor_id, recipient_id, "PLATELETS")
                if key not in existing_compat_set:
                    db.add(BloodCompatibility(
                        donor_blood_group_id=donor_id,
                        recipient_blood_group_id=recipient_id,
                        component_type="PLATELETS",
                        is_compatible=True,
                    ))
                    existing_compat_set.add(key)

        await db.commit()

        # --- Admin User ---
        admin_exists = (
            await db.execute(
                select(User).filter(User.email == settings.INITIAL_ADMIN_EMAIL)
            )
        ).scalars().first()

        if not admin_exists:
            admin = User(
                email=settings.INITIAL_ADMIN_EMAIL,
                hashed_password=get_password_hash(settings.INITIAL_ADMIN_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
            db.add(admin)
            await db.commit()


# ---------------------------------------------------------------------------
# Application lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_reference_data()
    stop = asyncio.Event()

    async def _intelligence_loop():
        # Quiet background scoring; skipped under pytest.
        import sys

        if not settings.INTELLIGENCE_BACKGROUND_ENABLED or "pytest" in sys.modules:
            return
        await asyncio.sleep(8)
        while not stop.is_set():
            try:
                async with SessionLocal() as db:
                    from app.intelligence.engine import run_engine

                    await run_engine(db)
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.INTELLIGENCE_REFRESH_SECONDS)
            except asyncio.TimeoutError:
                continue

    task = asyncio.create_task(_intelligence_loop())
    yield
    stop.set()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


# ---------------------------------------------------------------------------
# FastAPI app factory
# ---------------------------------------------------------------------------

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="Professional Blood Bank & Hospital Management System REST API",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if settings.CORS_ORIGINS else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Register all v1 routers
# ---------------------------------------------------------------------------

from app.api.v1 import auth, users, donors, organizations, donations, blood_units, inventory  # noqa: E402

app.include_router(auth.router,          prefix=f"{settings.API_V1_STR}/auth",          tags=["Authentication"])
app.include_router(users.router,         prefix=f"{settings.API_V1_STR}/users",         tags=["Users"])
app.include_router(donors.router,        prefix=f"{settings.API_V1_STR}/donors",        tags=["Donors"])
app.include_router(organizations.router, prefix=f"{settings.API_V1_STR}/organizations", tags=["Organizations"])
app.include_router(donations.router,     prefix=f"{settings.API_V1_STR}/donations",     tags=["Donations"])
app.include_router(blood_units.router,   prefix=f"{settings.API_V1_STR}/blood_units",   tags=["Blood Units"])
app.include_router(inventory.router,     prefix=f"{settings.API_V1_STR}/inventory",     tags=["Inventory"])

# Phase 7+8 routers — will be imported after creation
# (see register_remaining_routers below)


def register_remaining_routers() -> None:
    """Import and register routers added in later phases (called at module load)."""
    try:
        from app.api.v1 import blood_requests  # noqa: E402
        app.include_router(blood_requests.router, prefix=f"{settings.API_V1_STR}/blood_requests", tags=["Blood Requests"])
        app.include_router(blood_requests.router, prefix=f"{settings.API_V1_STR}/blood-requests", tags=["Blood Requests"])
        app.include_router(blood_requests.router, prefix=f"{settings.API_V1_STR}/hospital/blood-requests", tags=["Hospital Blood Requests"])
    except ImportError:
        pass

    try:
        from app.api.v1 import transfers  # noqa: E402
        app.include_router(transfers.router, prefix=f"{settings.API_V1_STR}/transfers", tags=["Transfers"])
    except ImportError:
        pass

    try:
        from app.api.v1 import notifications  # noqa: E402
        app.include_router(notifications.router, prefix=f"{settings.API_V1_STR}/notifications", tags=["Notifications"])
    except ImportError:
        pass

    try:
        from app.api.v1 import audit_logs  # noqa: E402
        app.include_router(audit_logs.router, prefix=f"{settings.API_V1_STR}/audit_logs", tags=["Audit Logs"])
    except ImportError:
        pass

    try:
        from app.api.v1 import reference_data  # noqa: E402
        app.include_router(reference_data.router, prefix=f"{settings.API_V1_STR}/reference", tags=["Reference Data"])
    except ImportError:
        pass

    try:
        from app.api.v1 import geolocation
        app.include_router(
            geolocation.router,
            prefix=f"{settings.API_V1_STR}/geolocation",
            tags=["Geolocation"],
        )
    except ImportError:
        pass

    try:
        from app.api.v1 import intelligence
        app.include_router(
            intelligence.router,
            prefix=f"{settings.API_V1_STR}/intelligence",
            tags=["Blood Intelligence"],
        )
    except ImportError:
        pass

    try:
        from app.api.v1 import ai_triage
        app.include_router(
            ai_triage.router,
            prefix=f"{settings.API_V1_STR}/ai",
            tags=["AI"],
        )
    except ImportError:
        pass

    try:
        from app.api.v1 import matching
        app.include_router(
            matching.router,
            prefix=f"{settings.API_V1_STR}/matching",
            tags=["Intelligent Blood Matching"],
        )
    except ImportError:
        pass


register_remaining_routers()


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "ok", "service": settings.PROJECT_NAME}


if __name__ == "__main__":
    import uvicorn
    import sys
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parent.parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, reload=settings.DEBUG)

