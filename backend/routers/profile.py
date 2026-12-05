"""
Farmer Landholding & RTC Profile Router.
Manages farmer RTC ownership, land area (acres + guntas -> hectares),
farmer category classification, FRUITS ID, and social category.
"""
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from routers.auth import require_role
from scheme_service import (
    find_farmer_profile,
    serialize_farmer_profile as _serialize_profile,
    upsert_farmer_land_profile,
)

router = APIRouter(prefix="/api/profile", tags=["profile"])


def _resolve_authenticated_farmer_id(
    current_user: Dict[str, Any],
    requested_user_id: Optional[str] = None,
    requested_farmer_id: Optional[str] = None,
    requested_phone: Optional[str] = None,
) -> tuple[str, Optional[str]]:
    allowed_ids = {
        str(val).strip()
        for val in (
            current_user.get("linked_entity_id"),
            current_user.get("phone_number"),
            current_user.get("id"),
        )
        if val is not None and str(val).strip()
    }
    for candidate in (requested_user_id, requested_farmer_id):
        cleaned = (candidate or "").strip()
        if cleaned and cleaned not in allowed_ids:
            raise HTTPException(
                status_code=403,
                detail="Cannot access or modify another farmer's land profile.",
            )
    if requested_phone and requested_phone.strip():
        if requested_phone.strip() != (current_user.get("phone_number") or "").strip():
            raise HTTPException(
                status_code=403,
                detail="Cannot access or modify another farmer's land profile.",
            )

    canonical_id = (
        (requested_user_id or "").strip()
        or (requested_farmer_id or "").strip()
        or (current_user.get("linked_entity_id") or "").strip()
        or (current_user.get("phone_number") or "").strip()
        or str(current_user["id"])
    )
    eff_phone = (requested_phone or current_user.get("phone_number") or "").strip() or None
    return canonical_id, eff_phone


class LandProfileUpsertRequest(BaseModel):
    user_id: Optional[str] = None
    farmer_id: Optional[str] = None
    phone_number: Optional[str] = None
    rtc_ownership_type: str = Field(..., description="sole_owner, joint_family, lease_tenant, or landless")
    land_acres: float = Field(0.0, ge=0.0)
    land_guntas: float = Field(0.0, ge=0.0)
    has_fruits_id: bool = False
    social_category: str = Field("general", description="general, sc, or st")
    whatsapp_onboarding_step: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@router.get("/land")
def get_land_profile(
    user_id: Optional[str] = Query(None),
    farmer_id: Optional[str] = Query(None),
    phone_number: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer", "admin")),
):
    """Fetch the authenticated farmer's RTC landholding profile (or default unsaved profile)."""
    effective_id, eff_phone = _resolve_authenticated_farmer_id(
        current_user,
        requested_user_id=user_id,
        requested_farmer_id=farmer_id,
        requested_phone=phone_number,
    )
    rec = find_farmer_profile(db, user_id=effective_id, phone_number=eff_phone)
    if not rec:
        return {
            "exists": False,
            "user_id": effective_id,
            "rtc_ownership_type": "landless",
            "land_acres": 0.0,
            "land_guntas": 0.0,
            "land_hectares": 0.0,
            "farmer_category": "landless",
            "has_fruits_id": False,
            "social_category": "general",
            "whatsapp_onboarding_step": None,
        }
    return {"exists": True, **_serialize_profile(rec)}


@router.post("/land")
def upsert_land_profile(
    payload: LandProfileUpsertRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer")),
):
    """Upsert authenticated farmer landholding & RTC profile, auto-computing hectares & farmer category."""
    effective_id, eff_phone = _resolve_authenticated_farmer_id(
        current_user,
        requested_user_id=payload.user_id,
        requested_farmer_id=payload.farmer_id,
        requested_phone=payload.phone_number,
    )
    try:
        profile_data = upsert_farmer_land_profile(
            db=db,
            user_id=effective_id,
            phone_number=eff_phone,
            rtc_ownership_type=payload.rtc_ownership_type,
            land_acres=payload.land_acres,
            land_guntas=payload.land_guntas,
            has_fruits_id=payload.has_fruits_id,
            social_category=payload.social_category,
            whatsapp_onboarding_step=payload.whatsapp_onboarding_step,
            state=payload.state,
            district=payload.district,
            location_name=payload.location_name,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return {
        "success": True,
        "profile": profile_data,
        **profile_data,
    }
