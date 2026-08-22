"""Intelligent Blood Matching API Router."""
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.users import User
from app.schemas.matching import MatchRequestInput, MatchingEngineResponse
from app.services import matching_service

router = APIRouter()


@router.post(
    "/find-matches",
    response_model=MatchingEngineResponse,
    status_code=status.HTTP_200_OK,
)
async def find_matching_sources(
    input_data: MatchRequestInput,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """
    Execute rule-based Intelligent Blood Matching Engine for given request criteria.

    - **Blood Compatibility**: Matches compatible donor groups from reference tables.
    - **Availability**: Evaluates inventory stock across blood banks/hospitals & active eligible donors.
    - **Distance**: Calculates Haversine geodetic distance in kilometers.
    - **Urgency & Verification**: Weighs urgency level and source verification status.
    """
    return await matching_service.find_matches(db=db, input_data=input_data)


@router.get(
    "/request/{request_id}",
    response_model=MatchingEngineResponse,
    status_code=status.HTTP_200_OK,
)
async def find_matches_for_blood_request(
    request_id: uuid.UUID,
    radius_km: float = Query(50.0, gt=0, description="Search radius in kilometers"),
    limit: int = Query(20, ge=1, le=100, description="Max number of ranked results"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """
    Execute Intelligent Blood Matching Engine for an existing blood request ID.
    """
    return await matching_service.find_matches_for_request(
        db=db,
        request_id=request_id,
        radius_km=radius_km,
        limit=limit,
    )
