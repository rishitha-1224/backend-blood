"""Pydantic schemas for the Intelligent Blood Matching Engine."""
import uuid
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

from app.models.blood_requests import RequestPriority


class MatchSourceType(str, Enum):
    DONOR = "DONOR"
    BLOOD_BANK = "BLOOD_BANK"
    HOSPITAL = "HOSPITAL"


class MatchType(str, Enum):
    EXACT_MATCH = "EXACT_MATCH"
    COMPATIBLE_MATCH = "COMPATIBLE_MATCH"


class MatchRequestInput(BaseModel):
    blood_group_id: Optional[uuid.UUID] = Field(None, description="Recipient blood group ID")
    blood_group_code: Optional[str] = Field(None, description="Recipient blood group code (e.g. O_POS, A_NEG)")
    blood_component_id: Optional[uuid.UUID] = Field(None, description="Blood component ID")
    blood_component_code: Optional[str] = Field(None, description="Blood component code (e.g. WHOLE_BLOOD, PACKED_RBC)")
    units_requested: int = Field(1, ge=1, description="Number of blood units needed")
    priority: RequestPriority = Field(RequestPriority.MEDIUM, description="Urgency priority level")
    latitude: Optional[float] = Field(None, description="Latitude of request location")
    longitude: Optional[float] = Field(None, description="Longitude of request location")
    organization_id: Optional[uuid.UUID] = Field(None, description="Optional requesting hospital/organization ID")
    radius_km: float = Field(50.0, gt=0, description="Search radius in kilometers")
    limit: int = Field(20, ge=1, le=100, description="Max number of ranked results")


class MatchResultItem(BaseModel):
    source_type: MatchSourceType = Field(..., description="DONOR, BLOOD_BANK, or HOSPITAL")
    source_id: uuid.UUID = Field(..., description="ID of organization or donor")
    source_name: str = Field(..., description="Name of blood bank, hospital, or donor")
    blood_group: str = Field(..., description="Blood group code or display name (e.g. O+)")
    component: str = Field(..., description="Blood component name or code (e.g. Packed RBC)")
    available_units: int = Field(..., description="Number of compatible available units (1 for donors)")
    distance_km: float = Field(..., description="Distance in kilometers")
    match_score: float = Field(..., description="Overall match percentage score (0-100)")
    match_type: MatchType = Field(..., description="EXACT_MATCH or COMPATIBLE_MATCH")
    is_verified: bool = Field(..., description="Verification status of the source")
    reasons: List[str] = Field(..., description="Human-readable explanation points for the match score")
    contact_phone: Optional[str] = Field(None, description="Contact phone number")
    address: Optional[str] = Field(None, description="Physical address")
    latitude: Optional[float] = Field(None, description="Latitude coordinate")
    longitude: Optional[float] = Field(None, description="Longitude coordinate")


class MatchingEngineResponse(BaseModel):
    request_id: Optional[uuid.UUID] = Field(None, description="Associated BloodRequest ID if queried by request")
    recipient_blood_group: str = Field(..., description="Recipient blood group code/name")
    requested_component: str = Field(..., description="Requested component code/name")
    units_requested: int = Field(..., description="Total units requested")
    priority: RequestPriority = Field(..., description="Urgency level")
    request_latitude: Optional[float] = Field(None, description="Request location latitude")
    request_longitude: Optional[float] = Field(None, description="Request location longitude")
    total_matches_found: int = Field(..., description="Total matching candidates found")
    matches: List[MatchResultItem] = Field(..., description="Ranked best matches list")
