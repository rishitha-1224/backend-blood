"""Request-scoped operational assist backed by the Blood Intelligence Engine.

The LLM is not used as a decision engine. Numbers come from specialized models
and the optimizer; this endpoint only returns structured operational guidance.
"""
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.intelligence.engine import assist_request


async def get_ai_triage(db: AsyncSession, request_id: UUID):
    return await assist_request(db, request_id)
