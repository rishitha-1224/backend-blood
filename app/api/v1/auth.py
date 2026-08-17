from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import settings
from app.core.exceptions import CreditialsException
from app.db.session import get_db
from app.schemas.users import Token, TokenRefreshRequest, UserResponse
from app.services import auth_service
from app.models.users import UserRole

# Define register schema directly here for easy usage
from pydantic import BaseModel, EmailStr, Field


class UserRegistrationRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=100)
    role: UserRole
    # Profile dict holds fields for Donor (full_name, phone, date_of_birth, gender, blood_group_id, address)
    # or Organization (name, address, phone, license_number, latitude, longitude, beds_count, has_icu, etc.)
    profile: dict = Field(default={})


router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: UserRegistrationRequest, db: AsyncSession = Depends(get_db)
):
    """Register a new user account alongside their specialized profile in a single transaction."""
    try:
        user = await auth_service.register_new_user(
            db=db,
            email=request.email,
            password=request.password,
            role=request.role,
            profile_data=request.profile,
        )
        return user
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from e


async def get_login_credentials(request: Request) -> tuple[str, str]:
    content_type = request.headers.get("content-type", "")
    email = None
    password = None
    if "application/json" in content_type:
        try:
            body = await request.json()
            email = body.get("email") or body.get("username")
            password = body.get("password")
        except Exception:
            pass
    if not email or not password:
        try:
            form = await request.form()
            email = form.get("username") or form.get("email")
            password = form.get("password")
        except Exception:
            pass

    if not email or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email/username and password are required",
        )
    return str(email), str(password)


@router.post("/login", response_model=Token)
async def login_for_access_token(
    credentials: tuple[str, str] = Depends(get_login_credentials),
    db: AsyncSession = Depends(get_db),
):
    """OAuth2 & JSON compatible token login, retrieve access and refresh tokens."""
    email, password = credentials
    user = await auth_service.verify_user_credentials(
        db=db, email=email, password=password
    )

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    refresh_token_expires = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    access_token = security.create_access_token(
        subject=user.id, expires_delta=access_token_expires
    )
    refresh_token = security.create_refresh_token(
        subject=user.id, expires_delta=refresh_token_expires
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.post("/refresh", response_model=Token)
async def refresh_access_token(
    body: TokenRefreshRequest, db: AsyncSession = Depends(get_db)
):
    """Renew expired access tokens using a valid refresh token."""
    try:
        payload = security.decode_token(body.refresh_token)
        user_id_str = payload.get("sub")
        token_type = payload.get("type")

        if user_id_str is None or token_type != "refresh":
            raise CreditialsException("Invalid refresh token")

        # Create new tokens
        access_token = security.create_access_token(subject=user_id_str)
        refresh_token = security.create_refresh_token(subject=user_id_str)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
        }
    except Exception as e:
        raise CreditialsException("Refresh token validation failed") from e


@router.post("/logout")
async def logout():
    """Logical user session termination (handled on the client by destroying tokens)."""
    return {"detail": "Logged out successfully"}
