import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api import deps
from app.db.session import get_db
from app.models.users import User
from app.schemas.users import UserResponse

router = APIRouter()


@router.get("/me", response_model=UserResponse)
async def read_user_me(
    current_user: User = Depends(deps.get_current_user),
):
    """Retrieve details of the currently authenticated user."""
    return current_user


@router.get("", response_model=List[UserResponse])
async def read_users(
    email: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_admin),
):
    """Admin-only endpoint to list all users with optional email search."""
    query = select(User)
    if email:
        query = query.filter(User.email.ilike(f"%{email}%"))
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    users = result.scalars().all()
    return list(users)


@router.get("/{id}", response_model=UserResponse)
async def read_user_by_id(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.require_admin), # Restrict to Admins
):
    """Admin-only endpoint to retrieve user details by ID."""
    result = await db.execute(select(User).filter(User.id == id))
    user = result.scalars().first()
    if user is None:
        from app.core import exceptions
        raise exceptions.RecordNotFoundException("User not found")
    return user
