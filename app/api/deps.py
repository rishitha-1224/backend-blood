import uuid
from typing import List, Optional
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.core import security
from app.core.exceptions import CreditialsException, PermissionDeniedException, RecordNotFoundException
from app.db.session import get_db
from app.models.users import User, UserRole

# Config oauth2 schema schema URL matching auth/login
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login"
)


async def get_current_user(
    db: AsyncSession = Depends(get_db), token: str = Depends(oauth2_scheme)
) -> User:
    """Validate access token and return the authenticated User object from database."""
    try:
        payload = security.decode_token(token)
        user_id_str: Optional[str] = payload.get("sub")
        token_type: Optional[str] = payload.get("type")

        if user_id_str is None or token_type != "access":
            raise CreditialsException()

        user_id = uuid.UUID(user_id_str)
    except (JWTError, ValueError) as e:
        raise CreditialsException() from e

    # Query user
    result = await db.execute(select(User).filter(User.id == user_id))
    user = result.scalars().first()
    if user is None:
        raise CreditialsException()

    if not user.is_active:
        raise PermissionDeniedException("User is inactive")

    return user


async def get_current_active_verified_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Enforce user is active and email verified."""
    if not current_user.is_verified and current_user.role != UserRole.ADMIN:
        raise PermissionDeniedException("User email or account is not verified")
    return current_user


class RoleChecker:
    """Reusable dependency to restrict access to specific roles."""

    def __init__(self, allowed_roles: List[UserRole]):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in self.allowed_roles:
            raise PermissionDeniedException("Role not authorized for this resource")
        return current_user


# Preset dependencies
require_admin = RoleChecker([UserRole.ADMIN])
require_organization = RoleChecker([UserRole.HOSPITAL, UserRole.BLOOD_BANK, UserRole.ADMIN])
require_hospital = RoleChecker([UserRole.HOSPITAL, UserRole.ADMIN])
require_blood_bank = RoleChecker([UserRole.BLOOD_BANK, UserRole.ADMIN])
require_donor = RoleChecker([UserRole.DONOR, UserRole.ADMIN])
