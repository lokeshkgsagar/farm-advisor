"""
Farmer Landholding & RTC Profile Router.
Manages farmer RTC ownership, land area (acres + guntas -> hectares),
farmer category classification, FRUITS ID, social category, and Gemini Vision RTC OCR extraction.
"""
import json
import logging
from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from database import get_db
from eligibility_engine import (
    LANDHOLDING_OWNERSHIP_TYPES,
    compute_land_hectares,
    derive_landholding_farmer_category,
)
from routers.auth import get_optional_current_user, require_role
from scheme_service import (
    _to_landholding_ownership,
    find_farmer_profile,
    serialize_farmer_profile as _serialize_profile,
    upsert_farmer_land_profile,
)
from services import demand_intelligence

logger = logging.getLogger("profile")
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


def _format_landholding_response(
    user_id: str,
    rec_dict: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    if not rec_dict:
        return {
            "exists": False,
            "user_id": user_id,
            "state": "Karnataka",
            "district": None,
            "taluk": None,
            "hobli": None,
            "village": None,
            "survey_number": None,
            "hissa_number": None,
            "total_acres": 0.0,
            "land_hectares": 0.0,
            "ownership_type": "sole_owner",
            "irrigation_type": None,
            "soil_type": None,
            "fruits_fid": None,
            "has_fruits_id": False,
            "primary_crops": [],
            "social_category": "general",
            "farmer_category": derive_landholding_farmer_category(0.0),
        }

    total_acres = float(rec_dict.get("total_acres") or 0.0)
    return {
        "exists": True,
        "user_id": rec_dict.get("user_id") or user_id,
        "phone_number": rec_dict.get("phone_number"),
        "state": rec_dict.get("state") or "Karnataka",
        "district": rec_dict.get("district"),
        "taluk": rec_dict.get("taluk"),
        "hobli": rec_dict.get("hobli"),
        "village": rec_dict.get("village"),
        "survey_number": rec_dict.get("survey_number"),
        "hissa_number": rec_dict.get("hissa_number"),
        "total_acres": total_acres,
        "land_hectares": float(rec_dict.get("land_hectares") or 0.0),
        "ownership_type": rec_dict.get("ownership_type") or _to_landholding_ownership(rec_dict.get("rtc_ownership_type")),
        "irrigation_type": rec_dict.get("irrigation_type"),
        "soil_type": rec_dict.get("soil_type"),
        "fruits_fid": rec_dict.get("fruits_fid"),
        "has_fruits_id": bool(rec_dict.get("has_fruits_id") or rec_dict.get("fruits_fid")),
        "primary_crops": list(rec_dict.get("primary_crops") or []),
        "social_category": rec_dict.get("social_category") or "general",
        "farmer_category": derive_landholding_farmer_category(total_acres),
        "updated_at": rec_dict.get("updated_at"),
    }


class LandholdingUpsertRequest(BaseModel):
    user_id: Optional[str] = None
    farmer_id: Optional[str] = None
    phone_number: Optional[str] = None
    state: Optional[str] = "Karnataka"
    district: Optional[str] = None
    taluk: Optional[str] = None
    hobli: Optional[str] = None
    village: Optional[str] = None
    survey_number: Optional[str] = None
    hissa_number: Optional[str] = None
    total_acres: float = Field(..., ge=0.0)
    ownership_type: Literal["sole_owner", "joint_holder", "tenant", "sharecropper"]
    irrigation_type: Optional[str] = None
    soil_type: Optional[str] = None
    fruits_fid: Optional[str] = None
    primary_crops: Optional[List[str]] = None
    social_category: str = Field("general", description="general, sc, or st")


@router.get("/landholding")
def get_landholding(
    user_id: Optional[str] = Query(None),
    farmer_id: Optional[str] = Query(None),
    phone_number: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer", "admin")),
):
    """Return normalized Karnataka RTC landholding profile for the authenticated farmer."""
    effective_id, eff_phone = _resolve_authenticated_farmer_id(
        current_user,
        requested_user_id=user_id,
        requested_farmer_id=farmer_id,
        requested_phone=phone_number,
    )
    rec = find_farmer_profile(db, user_id=effective_id, phone_number=eff_phone)
    return _format_landholding_response(effective_id, _serialize_profile(rec) if rec else None)


@router.put("/landholding")
def put_landholding(
    payload: LandholdingUpsertRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer")),
):
    """Store and return normalized Karnataka RTC landholding fields and derived farmer_category."""
    effective_id, eff_phone = _resolve_authenticated_farmer_id(
        current_user,
        requested_user_id=payload.user_id,
        requested_farmer_id=payload.farmer_id,
        requested_phone=payload.phone_number,
    )
    norm_district = (
        demand_intelligence.normalize_district_name(payload.district)
        if payload.district and payload.district.strip()
        else None
    )
    norm_crops = None
    if payload.primary_crops is not None:
        norm_crops = [
            demand_intelligence.canonicalize_crop_name(c) or c.strip()
            for c in payload.primary_crops
            if c and str(c).strip()
        ]

    loc_parts = [p for p in (payload.village, payload.taluk, norm_district, payload.state or "Karnataka") if p and str(p).strip()]
    loc_name = ", ".join(str(p).strip() for p in loc_parts) if loc_parts else None

    try:
        profile_data = upsert_farmer_land_profile(
            db=db,
            user_id=effective_id,
            phone_number=eff_phone,
            rtc_ownership_type=payload.ownership_type,
            land_acres=float(payload.total_acres),
            land_guntas=0.0,
            has_fruits_id=bool(payload.fruits_fid and payload.fruits_fid.strip()),
            social_category=payload.social_category,
            state=payload.state or "Karnataka",
            district=norm_district,
            taluk=payload.taluk,
            hobli=payload.hobli,
            village=payload.village,
            survey_number=payload.survey_number,
            hissa_number=payload.hissa_number,
            irrigation_type=payload.irrigation_type,
            soil_type=payload.soil_type,
            fruits_fid=payload.fruits_fid,
            primary_crops=norm_crops,
            location_name=loc_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    formatted = _format_landholding_response(effective_id, profile_data)
    return {
        "success": True,
        "landholding": formatted,
        **formatted,
    }


class RtcExtractionSchema(BaseModel):
    district: Optional[str] = None
    taluk: Optional[str] = None
    village: Optional[str] = None
    survey_number: Optional[str] = None
    hissa_number: Optional[str] = None
    total_acres: Optional[float] = Field(default=None, ge=0.0)
    ownership_type: Optional[Literal["sole_owner", "joint_holder", "tenant", "sharecropper"]] = None
    crops: List[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    retake_reason: Optional[str] = None


def _call_gemini_rtc_ocr(image_bytes: bytes, language: str = "en-IN") -> RtcExtractionSchema:
    import google.genai as genai
    from google.genai import types as gtypes
    from routers import scan as scan_router

    if not config.has_gemini():
        raise RuntimeError("GEMINI_API_KEY is missing; cannot run RTC OCR extraction.")

    compressed_bytes, mime_type = scan_router._compress_image_for_gemini(image_bytes)
    lang_label = scan_router._resolve_language_label(language)

    prompt = (
        "You are an expert Karnataka Bhoomi RTC (Pahani / Record of Rights, Tenancy & Crops) OCR extractor.\n"
        "Inspect the uploaded document image carefully.\n"
        "If the image is blurry, too dark, cropped, or not an RTC/Pahani document, set `confidence` < 0.55 and provide a clear `retake_reason` "
        f"in {lang_label} explaining what needs to be recaptured; leave uncertain fields null.\n"
        "Otherwise extract:\n"
        "- `district`, `taluk`, `village` (in English/transliterated canonical spelling)\n"
        "- `survey_number` and `hissa_number`\n"
        "- `total_acres` as decimal acres (convert Acres & Guntas using acres + guntas/40.0)\n"
        "- `ownership_type`: strictly one of 'sole_owner', 'joint_holder', 'tenant', 'sharecropper'\n"
        "- `crops`: list of crop names listed in the RTC crop column\n"
        "- `confidence`: float between 0.0 and 1.0\n"
        "- `retake_reason`: null when readable.\n"
        "Return ONLY valid JSON matching the configured Pydantic response_schema."
    )

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=30000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )

    last_exc: Optional[Exception] = None
    for model_name in ("gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[
                    gtypes.Content(
                        role="user",
                        parts=[
                            gtypes.Part(text=prompt),
                            gtypes.Part.from_bytes(data=compressed_bytes, mime_type=mime_type),
                        ],
                    )
                ],
                config=gtypes.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RtcExtractionSchema,
                    max_output_tokens=1024,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            raw_json = (response.text or "").strip()
            if not raw_json:
                raise ValueError("Empty Gemini RTC OCR response")
            parsed = json.loads(raw_json)
            return RtcExtractionSchema.model_validate(parsed)
        except Exception as exc:
            last_exc = exc
            logger.warning("[RTC OCR] Model %s failed: %s", model_name, exc)
            continue

    raise RuntimeError(f"All Gemini models failed for RTC extraction: {last_exc}")


@router.post("/landholding/extract-rtc")
async def extract_rtc_landholding(
    file: Optional[UploadFile] = File(None),
    image: Optional[UploadFile] = File(None),
    language: str = Form("en-IN"),
    _current_user: Optional[Dict[str, Any]] = Depends(get_optional_current_user),
):
    """
    Extract Karnataka Bhoomi RTC (Pahani) fields via Gemini Vision with a strict Pydantic schema.
    Returns an editable draft WITHOUT auto-saving to the database.
    """
    upload = file or image
    if upload is None:
        raise HTTPException(status_code=400, detail="Uploaded RTC image file is required.")
    image_bytes = await upload.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded RTC image file is empty.")

    try:
        extracted = _call_gemini_rtc_ocr(image_bytes=image_bytes, language=language)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    norm_district = (
        demand_intelligence.normalize_district_name(extracted.district)
        if extracted.district and extracted.district.strip()
        else None
    )
    norm_crops = [
        demand_intelligence.canonicalize_crop_name(c) or c.strip()
        for c in (extracted.crops or [])
        if c and str(c).strip()
    ]
    needs_retake = bool(extracted.retake_reason) or float(extracted.confidence or 0.0) < 0.55
    retake_reason = (extracted.retake_reason or "").strip() or (
        "RTC/Pahani image is blurry or unreadable. Please retake a sharp, well-lit full-page photo."
        if needs_retake
        else None
    )

    draft = {
        "district": norm_district,
        "taluk": extracted.taluk.strip() if extracted.taluk else None,
        "village": extracted.village.strip() if extracted.village else None,
        "survey_number": extracted.survey_number.strip() if extracted.survey_number else None,
        "hissa_number": extracted.hissa_number.strip() if extracted.hissa_number else None,
        "total_acres": round(float(extracted.total_acres), 4) if extracted.total_acres is not None else None,
        "ownership_type": extracted.ownership_type,
        "crops": norm_crops,
        "confidence": round(float(extracted.confidence or 0.0), 4),
        "retake_reason": retake_reason,
    }
    return {
        "auto_saved": False,
        "needs_retake": needs_retake,
        "draft": draft,
        **draft,
    }
