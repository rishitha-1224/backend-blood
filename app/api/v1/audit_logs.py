"""Audit logs API router — admin-only audit trail access."""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.schemas.system import AuditLogResponse
from app.services import audit_service

router = APIRouter()


@router.get("", response_model=List[AuditLogResponse])
async def list_audit_logs(
    user_id: Optional[uuid.UUID] = Query(None, description="Filter by actor user id"),
    action: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _current_user=Depends(deps.require_admin),
):
    """List audit log entries (admin only) with optional filtering."""
    return await audit_service.list_audit_logs(
        db=db,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        skip=skip,
        limit=limit,
    )