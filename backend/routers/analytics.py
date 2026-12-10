"""
Diversification Event Analytics Router.

Exposes:
  - POST /api/analytics/diversification-event
Computes intent_score strictly server-side (+1, +2, or +5) and records anonymized signals.
"""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from database import get_db
from routers.auth import get_optional_current_user
from services import diversification_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


class DiversificationEventRequest(BaseModel):
    district: Optional[str] = Field(default="Karnataka", max_length=150)
    taluk: Optional[str] = Field(default=None, max_length=150)
    soil_type: Optional[str] = Field(default=None, max_length=120)
    current_crops: Optional[List[str]] = None
    target_crop: str = Field(..., min_length=1, max_length=150)
    crop_category: Optional[str] = Field(default=None, max_length=100)
    water_requirement: Optional[str] = Field(default=None, max_length=100)
    event_type: Literal[
        "voice_advisor_click",
        "followup_question",
        "agronomist_call_click",
        "agronomist_whatsapp_click",
    ]
    agronomist_id: Optional[int] = None

    @field_validator("target_crop")
    @classmethod
    def validate_target_crop(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("target_crop cannot be empty")
        return cleaned


@router.post("/diversification-event")
def record_diversification_event(
    payload: DiversificationEventRequest,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_current_user),
):
    """Record a crop diversification exploration or agronomist click event with server-side intent scoring."""
    raw_uid = str(current_user["id"]) if current_user and current_user.get("id") is not None else None
    try:
        row = diversification_service.log_diversification_signal(
            db=db,
            district=payload.district or (current_user.get("village_or_city") if current_user else None) or "Karnataka",
            taluk=payload.taluk,
            soil_type=payload.soil_type,
            current_crops=payload.current_crops,
            target_crop=payload.target_crop,
            crop_category=payload.crop_category,
            water_requirement=payload.water_requirement,
            event_type=payload.event_type,
            agronomist_id=payload.agronomist_id,
            user_id=raw_uid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return {
        "success": True,
        "id": row.id,
        "district": row.district,
        "target_crop": row.target_crop,
        "crop_category": row.crop_category,
        "event_type": row.event_type,
        "intent_score": row.intent_score,
        "agronomist_id": row.agronomist_id,
    }
