"""LLM is narrative-only. Numbers always come from the ML/optimizer JSON."""
from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)


def template_narrative(payload: dict) -> str:
    status = payload.get("overall_status", "STABLE").replace("_", " ")
    hot = payload.get("hotspot") or {}
    tx = (payload.get("recommended_transfers") or [None])[0]
    line = (
        f"The blood network is currently {status}. "
        f"{hot.get('blood_group_code', 'O_NEG')} {hot.get('blood_component_code', 'PACKED_RBC')} "
        f"at {hot.get('organization_name', 'the hotspot site')} has a "
        f"{int((hot.get('shortage_probability') or 0) * 100)}% shortage probability, "
        f"with {hot.get('available_units', 0):.0f} units on hand against a predicted "
        f"{hot.get('predicted_demand_7d', 0):.0f}-unit seven-day demand. "
    )
    if tx:
        line += (
            f"Recommended movement: {tx['units']} units from {tx['from_organization_name']} "
            f"to {tx['to_organization_name']} (ETA {tx['travel_time_min']:.0f} min). "
        )
    line += (
        "This is operational network intelligence, not a clinical transfusion or donor-eligibility decision."
    )
    return line


async def narrate(payload: dict) -> str:
    from app.core.config import settings

    key = getattr(settings, "ANTHROPIC_API_KEY", None)
    if not key:
        return template_narrative(payload)
    try:
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=key)
        compact = {
            "overall_status": payload.get("overall_status"),
            "hotspot": payload.get("hotspot"),
            "conclusions": [
                {"id": c.get("id"), "body": c.get("body")}
                for c in (payload.get("conclusions") or [])[:10]
            ],
            "contributing_factors": payload.get("contributing_factors"),
            "recommended_transfers": payload.get("recommended_transfers"),
        }
        response = await client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=400,
            system=(
                "Rewrite the structured blood-network intelligence JSON as 1-2 short paragraphs "
                "for hospital blood-bank staff. Do not invent numbers. Do not recommend a "
                "clinical transfusion. Do not declare a donor medically eligible or ineligible."
            ),
            messages=[{"role": "user", "content": json.dumps(compact)}],
        )
        return response.content[0].text.strip()
    except Exception:
        logger.exception("LLM narrative failed; using template")
        return template_narrative(payload)
