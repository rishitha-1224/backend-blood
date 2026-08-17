from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.users import User
from app.services.ai_triage import get_ai_triage


router = APIRouter()


@router.get("/triage/{request_id}")
async def triage(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    return await get_ai_triage(
        db=db,
        request_id=request_id,
    )