import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field


class IntelligenceRunRequest(BaseModel):
    organization_id: Optional[uuid.UUID] = None
    use_llm: bool = False


class IntelligenceRunResponse(BaseModel):
    run_id: str
    overall_status: str
    conclusions: list[dict[str, Any]]
    contributing_factors: list[dict[str, Any]] = Field(default_factory=list)
    narrative: str = ""
    recommended_transfers: list[dict[str, Any]] = Field(default_factory=list)
    hotspot: Optional[dict[str, Any]] = None
