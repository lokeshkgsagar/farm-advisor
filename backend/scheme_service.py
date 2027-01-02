"""
Shared Database Service Layer for Farmer Landholding, Eligibility Evaluation,
and Document Checklists. Used uniformly by Web API routers, WhatsApp Bot,
Bhoomi RTC Vision Scanner, and Deadline Alert Dispatcher.
"""
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from database import utc_now
import models
from eligibility_engine import (
    ALL_OWNERSHIP_TYPES,
    GUNTAS_PER_ACRE,
    VALID_OWNERSHIP_TYPES,
    VALID_SOCIAL_CATEGORIES,
    classify_farmer_category,
    compute_land_hectares,
    derive_landholding_farmer_category,
    evaluate_scheme_eligibility,
)
from services.schemes_i18n import localize_scheme_item


def _compute_total_acres(rec: models.UserLocation) -> float:
    acres = float(rec.land_acres or 0.0)
    guntas = float(rec.land_guntas or 0.0)
    return round(max(0.0, acres + guntas / GUNTAS_PER_ACRE), 4)


def _to_landholding_ownership(raw_val: Optional[str]) -> str:
    val = (raw_val or "sole_owner").strip().lower()
    if val in ("sole_owner", "joint_holder", "tenant", "sharecropper"):
        return val
    if val == "joint_family":
        return "joint_holder"
    if val in ("lease_tenant", "landless"):
        return "tenant"
    return "sole_owner"


def serialize_farmer_profile(rec: models.UserLocation) -> Dict[str, Any]:
    total_acres = _compute_total_acres(rec)
    raw_own = rec.rtc_ownership_type or "landless"
    return {
        "id": rec.id,
        "user_id": rec.user_id,
        "phone_number": rec.phone_number,
        "latitude": rec.latitude,
        "longitude": rec.longitude,
        "district": rec.district,
        "taluk": rec.taluk,
        "hobli": rec.hobli,
        "village": rec.village,
        "state": rec.state,
        "location_name": rec.location_name,
        "language_code": rec.language_code,
        "language": rec.language_code,
        "rtc_ownership_type": raw_own,
        "ownership_type": _to_landholding_ownership(raw_own),
        "survey_number": rec.survey_number,
        "hissa_number": rec.hissa_number,
        "land_acres": float(rec.land_acres or 0.0),
        "land_guntas": float(rec.land_guntas or 0.0),
        "total_acres": total_acres,
        "land_hectares": float(rec.land_hectares or 0.0),
        "farmer_category": rec.farmer_category or "landless",
        "landholding_farmer_category": derive_landholding_farmer_category(total_acres),
        "irrigation_type": rec.irrigation_type,
        "soil_type": rec.soil_type,
        "has_fruits_id": bool(rec.has_fruits_id or rec.fruits_fid),
        "fruits_fid": rec.fruits_fid,
        "primary_crops": list(rec.primary_crops or []),
        "social_category": rec.social_category or "general",
        "whatsapp_onboarding_step": rec.whatsapp_onboarding_step,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


def find_farmer_profile(
    db: Session,
    user_id: Optional[str] = None,
    phone_number: Optional[str] = None,
) -> Optional[models.UserLocation]:
    lookup = (user_id or phone_number or "").strip()
    if lookup:
        rec = (
            db.query(models.UserLocation)
            .filter(
                or_(
                    models.UserLocation.user_id == lookup,
                    models.UserLocation.phone_number == lookup,
                )
            )
            .first()
        )
        if rec:
            return rec

    if phone_number and phone_number.strip() and phone_number.strip() != lookup:
        rec = (
            db.query(models.UserLocation)
            .filter(
                or_(
                    models.UserLocation.user_id == phone_number.strip(),
                    models.UserLocation.phone_number == phone_number.strip(),
                )
            )
            .first()
        )
        if rec:
            return rec

    return None


def upsert_farmer_land_profile(
    db: Session,
    user_id: Optional[str] = None,
    phone_number: Optional[str] = None,
    rtc_ownership_type: str = "sole_owner",
    land_acres: float = 0.0,
    land_guntas: float = 0.0,
    has_fruits_id: Optional[bool] = None,
    social_category: Optional[str] = None,
    whatsapp_onboarding_step: Optional[str] = None,
    state: Optional[str] = None,
    district: Optional[str] = None,
    taluk: Optional[str] = None,
    hobli: Optional[str] = None,
    village: Optional[str] = None,
    survey_number: Optional[str] = None,
    hissa_number: Optional[str] = None,
    irrigation_type: Optional[str] = None,
    soil_type: Optional[str] = None,
    fruits_fid: Optional[str] = None,
    primary_crops: Optional[List[str]] = None,
    location_name: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    language_code: Optional[str] = None,
    awaiting_language_choice: Optional[bool] = None,
) -> Dict[str, Any]:
    """Upsert farmer landholding & RTC profile, auto-computing hectares & farmer category."""
    ownership = (rtc_ownership_type or "").strip().lower()
    if ownership not in ALL_OWNERSHIP_TYPES:
        raise ValueError(
            f"Invalid rtc_ownership_type '{rtc_ownership_type}'. Must be one of {ALL_OWNERSHIP_TYPES}."
        )

    eff_social = (social_category or "general").strip().lower()
    if eff_social not in VALID_SOCIAL_CATEGORIES:
        raise ValueError(
            f"Invalid social_category '{social_category}'. Must be one of {VALID_SOCIAL_CATEGORIES}."
        )

    effective_id = (user_id or phone_number or "default_farmer").strip()
    acres = max(0.0, float(land_acres or 0.0))
    guntas = max(0.0, float(land_guntas or 0.0))
    if ownership == "landless":
        acres = 0.0
        guntas = 0.0

    hectares = compute_land_hectares(acres, guntas)
    farmer_cat = classify_farmer_category(hectares)

    clean_fid = fruits_fid.strip() if isinstance(fruits_fid, str) and fruits_fid.strip() else None
    eff_has_fid = has_fruits_id if has_fruits_id is not None else (True if clean_fid else None)

    rec = find_farmer_profile(db, user_id=effective_id, phone_number=phone_number)
    if rec:
        if phone_number:
            rec.phone_number = phone_number.strip()
        if state:
            rec.state = state.strip()
        if district is not None:
            rec.district = district.strip() or None
        if taluk is not None:
            rec.taluk = taluk.strip() or None
        if hobli is not None:
            rec.hobli = hobli.strip() or None
        if village is not None:
            rec.village = village.strip() or None
        if survey_number is not None:
            rec.survey_number = survey_number.strip() or None
        if hissa_number is not None:
            rec.hissa_number = hissa_number.strip() or None
        if irrigation_type is not None:
            rec.irrigation_type = irrigation_type.strip() or None
        if soil_type is not None:
            rec.soil_type = soil_type.strip() or None
        if fruits_fid is not None:
            rec.fruits_fid = clean_fid
        if primary_crops is not None:
            rec.primary_crops = list(primary_crops)
            flag_modified(rec, "primary_crops")
        if location_name:
            rec.location_name = location_name.strip()
        if latitude is not None:
            rec.latitude = float(latitude)
        if longitude is not None:
            rec.longitude = float(longitude)
        if language_code is not None:
            rec.language_code = language_code
        if awaiting_language_choice is not None:
            rec.awaiting_language_choice = awaiting_language_choice
        rec.rtc_ownership_type = ownership
        rec.land_acres = acres
        rec.land_guntas = guntas
        rec.land_hectares = hectares
        rec.farmer_category = farmer_cat
        if eff_has_fid is not None:
            rec.has_fruits_id = bool(eff_has_fid)
        if social_category is not None:
            rec.social_category = eff_social
        elif not rec.social_category:
            rec.social_category = "general"
        if whatsapp_onboarding_step is not None:
            rec.whatsapp_onboarding_step = whatsapp_onboarding_step
        rec.updated_at = utc_now()
    else:
        rec = models.UserLocation(
            user_id=effective_id,
            phone_number=phone_number.strip() if phone_number else None,
            latitude=float(latitude) if latitude is not None else 0.0,
            longitude=float(longitude) if longitude is not None else 0.0,
            state=state.strip() if state else "Karnataka",
            district=district.strip() if district else None,
            taluk=taluk.strip() if taluk else None,
            hobli=hobli.strip() if hobli else None,
            village=village.strip() if village else None,
            survey_number=survey_number.strip() if survey_number else None,
            hissa_number=hissa_number.strip() if hissa_number else None,
            irrigation_type=irrigation_type.strip() if irrigation_type else None,
            soil_type=soil_type.strip() if soil_type else None,
            fruits_fid=clean_fid,
            primary_crops=list(primary_crops) if primary_crops is not None else None,
            location_name=location_name.strip() if location_name else None,
            language_code=language_code,
            awaiting_language_choice=bool(awaiting_language_choice) if awaiting_language_choice is not None else False,
            rtc_ownership_type=ownership,
            land_acres=acres,
            land_guntas=guntas,
            land_hectares=hectares,
            farmer_category=farmer_cat,
            has_fruits_id=bool(eff_has_fid) if eff_has_fid is not None else False,
            social_category=eff_social,
            whatsapp_onboarding_step=whatsapp_onboarding_step,
            updated_at=utc_now(),
        )
        db.add(rec)

    db.commit()
    db.refresh(rec)
    return serialize_farmer_profile(rec)


def get_farmer_eligible_schemes(
    db: Session,
    user_id: Optional[str] = None,
    phone_number: Optional[str] = None,
    state: Optional[str] = None,
    category: str = "all",
    today: Optional[date] = None,
    language: str = "en",
) -> Dict[str, Any]:
    """Evaluate all schemes in SQLite against the farmer's profile & checklists."""
    effective_farmer_id = (user_id or phone_number or "default_farmer").strip()
    farmer_row = find_farmer_profile(db, user_id=effective_farmer_id, phone_number=phone_number)

    if farmer_row:
        farmer_profile = serialize_farmer_profile(farmer_row)
    else:
        wa_session = None
        if phone_number or effective_farmer_id:
            wa_lookup = (phone_number or effective_farmer_id).strip()
            wa_session = (
                db.query(models.WhatsAppUserSession)
                .filter(models.WhatsAppUserSession.phone_number == wa_lookup)
                .first()
            )
        if wa_session and (wa_session.total_acres is not None or wa_session.ownership_type):
            sess_acres = float(wa_session.total_acres or 0.0)
            sess_ha = compute_land_hectares(sess_acres, 0.0)
            sess_own = wa_session.ownership_type or "sole_owner"
            farmer_profile = {
                "user_id": effective_farmer_id,
                "phone_number": wa_session.phone_number,
                "state": state or "Karnataka",
                "district": wa_session.district,
                "village": wa_session.village,
                "rtc_ownership_type": sess_own,
                "ownership_type": _to_landholding_ownership(sess_own),
                "land_acres": sess_acres,
                "land_guntas": 0.0,
                "total_acres": sess_acres,
                "land_hectares": sess_ha,
                "farmer_category": classify_farmer_category(sess_ha),
                "landholding_farmer_category": derive_landholding_farmer_category(sess_acres),
                "primary_crops": list(wa_session.primary_crops or []),
                "has_fruits_id": False,
                "social_category": "general",
                "whatsapp_onboarding_step": (
                    "completed" if wa_session.onboarding_state == "COMPLETED" else None
                ),
            }
        else:
            farmer_profile = {
                "user_id": effective_farmer_id,
                "phone_number": phone_number,
                "state": state or "Karnataka",
                "rtc_ownership_type": "landless",
                "ownership_type": "tenant",
                "land_acres": 0.0,
                "land_guntas": 0.0,
                "total_acres": 0.0,
                "land_hectares": 0.0,
                "farmer_category": "landless",
                "landholding_farmer_category": "Marginal",
                "has_fruits_id": False,
                "social_category": "general",
                "whatsapp_onboarding_step": None,
            }

    q = db.query(models.Notification)
    cat_norm = (category or "all").lower().strip()
    cat_filter = {"fellowships": "training", "drought": "relief"}.get(cat_norm, cat_norm)
    if cat_filter != "all":
        q = q.filter(models.Notification.category == cat_filter)

    schemes = q.order_by(models.Notification.id.asc()).all()

    if state and state.strip():
        resolved_state = state.strip()
        schemes = [
            s for s in schemes
            if (s.state or "All India") in ("All India", resolved_state)
        ]

    # Deduplicate repeated entries (e.g. legacy rows with same scheme_code or title), keeping latest deadline/id
    deduped_by_key: Dict[str, models.Notification] = {}
    for s in schemes:
        key = (
            f"code:{(s.scheme_code or '').strip().lower()}"
            if (s.scheme_code and s.scheme_code.strip())
            else f"title:{(s.title or '').strip().lower()}"
        )
        prev = deduped_by_key.get(key)
        if prev is None:
            deduped_by_key[key] = s
        else:
            prev_key = ((prev.application_end_date or ""), prev.id or 0)
            cur_key = ((s.application_end_date or ""), s.id or 0)
            if cur_key > prev_key:
                deduped_by_key[key] = s
    schemes = list(deduped_by_key.values())

    lookup_ids = {effective_farmer_id}
    if farmer_row and farmer_row.user_id:
        lookup_ids.add(farmer_row.user_id)
    if farmer_row and farmer_row.phone_number:
        lookup_ids.add(farmer_row.phone_number)

    checklist_rows = (
        db.query(models.FarmerSchemeChecklist)
        .filter(models.FarmerSchemeChecklist.farmer_id.in_(list(lookup_ids)))
        .all()
    )
    checklist_map: Dict[int, List[str]] = {}
    for row in checklist_rows:
        existing_list = checklist_map.setdefault(row.scheme_id, [])
        for d in (row.checked_documents or []):
            if d not in existing_list:
                existing_list.append(d)

    evaluated: List[Dict[str, Any]] = []
    for scheme in schemes:
        saved_checked = checklist_map.get(scheme.id, [])
        item = evaluate_scheme_eligibility(
            scheme=scheme,
            farmer_profile=farmer_profile,
            checked_documents=saved_checked,
            today=today,
        )
        evaluated.append(localize_scheme_item(item, language=language))

    evaluated.sort(key=lambda s: (not s["is_eligible"], s["days_to_start"], s["days_left"]))
    eligible_list = [s for s in evaluated if s["is_eligible"]]
    ineligible_list = [s for s in evaluated if not s["is_eligible"]]

    return {
        "farmer_id": effective_farmer_id,
        "profile_found": farmer_row is not None,
        "profile": farmer_profile,
        "total": len(evaluated),
        "eligible_count": len(eligible_list),
        "ineligible_count": len(ineligible_list),
        "schemes": evaluated,
        "eligible_schemes": eligible_list,
        "ineligible_schemes": ineligible_list,
    }


def resolve_scheme(db: Session, scheme_id: str) -> Optional[models.Notification]:
    cleaned = str(scheme_id).strip()
    if cleaned.isdigit():
        found = db.query(models.Notification).filter(models.Notification.id == int(cleaned)).first()
        if found:
            return found
    return (
        db.query(models.Notification)
        .filter(models.Notification.scheme_code == cleaned)
        .order_by(models.Notification.application_end_date.desc(), models.Notification.id.desc())
        .first()
    )


def toggle_scheme_checklist(
    db: Session,
    scheme: models.Notification,
    document_name: str,
    farmer_id: str = "default_farmer",
    checked: Optional[bool] = None,
) -> Dict[str, Any]:
    """Toggle or set a document in farmer_scheme_checklists."""
    row = (
        db.query(models.FarmerSchemeChecklist)
        .filter(
            models.FarmerSchemeChecklist.farmer_id == farmer_id,
            models.FarmerSchemeChecklist.scheme_id == scheme.id,
        )
        .first()
    )

    if not row:
        current_docs: List[str] = []
        row = models.FarmerSchemeChecklist(
            farmer_id=farmer_id,
            scheme_id=scheme.id,
            checked_documents=[],
        )
        db.add(row)
    else:
        current_docs = list(row.checked_documents or [])

    if checked is None:
        if document_name in current_docs:
            updated_docs = [d for d in current_docs if d != document_name]
        else:
            updated_docs = current_docs + [document_name]
    elif checked:
        updated_docs = current_docs if document_name in current_docs else current_docs + [document_name]
    else:
        updated_docs = [d for d in current_docs if d != document_name]

    row.checked_documents = updated_docs
    row.updated_at = utc_now()
    flag_modified(row, "checked_documents")
    db.commit()
    db.refresh(row)

    required_docs = list(scheme.required_documents or [])
    total_count = len(required_docs)
    ready_count = (
        sum(1 for d in required_docs if d in updated_docs)
        if required_docs
        else len(updated_docs)
    )

    return {
        "success": True,
        "farmer_id": farmer_id,
        "scheme_id": scheme.id,
        "scheme_code": scheme.scheme_code,
        "document_name": document_name,
        "is_checked": document_name in updated_docs,
        "checked_documents": updated_docs,
        "ready_count": ready_count,
        "total_count": total_count,
    }


def mark_rtc_document_checked_for_farmer(
    db: Session,
    farmer_id: str,
    doc_label: str = "Digitally Signed RTC",
) -> int:
    """
    Mark 'Digitally Signed RTC' (and any matching Bhoomi RTC item in required_documents)
    as checked across all schemes in farmer_scheme_checklists for the farmer.
    Returns count of schemes updated.
    """
    schemes = db.query(models.Notification).all()
    existing_rows = {
        r.scheme_id: r
        for r in db.query(models.FarmerSchemeChecklist)
        .filter(models.FarmerSchemeChecklist.farmer_id == farmer_id)
        .all()
    }

    updated_count = 0
    for scheme in schemes:
        row = existing_rows.get(scheme.id)
        if not row:
            docs: List[str] = []
            row = models.FarmerSchemeChecklist(
                farmer_id=farmer_id,
                scheme_id=scheme.id,
                checked_documents=[],
            )
            db.add(row)
        else:
            docs = list(row.checked_documents or [])

        changed = False
        if doc_label not in docs:
            docs.append(doc_label)
            changed = True

        # Also check matching RTC item in scheme.required_documents so progress bar reflects it
        for req_doc in (scheme.required_documents or []):
            if "rtc" in req_doc.lower() or "pahani" in req_doc.lower():
                if req_doc not in docs:
                    docs.append(req_doc)
                    changed = True

        if changed:
            row.checked_documents = docs
            row.updated_at = utc_now()
            flag_modified(row, "checked_documents")
            updated_count += 1

    db.commit()
    return updated_count


def apply_rtc_scan_to_profile(
    db: Session,
    farmer_id: str,
    rtc_acres: float,
    rtc_guntas: float,
    rtc_ownership_type: str = "sole_owner",
    phone_number: Optional[str] = None,
) -> Dict[str, Any]:
    """Update farmer land profile from scanned Bhoomi RTC and check off Digitally Signed RTC."""
    existing = find_farmer_profile(db, user_id=farmer_id, phone_number=phone_number)
    ownership = (rtc_ownership_type or "sole_owner").strip().lower()
    if ownership not in ("sole_owner", "joint_family"):
        ownership = "sole_owner"

    profile = upsert_farmer_land_profile(
        db=db,
        user_id=farmer_id,
        phone_number=phone_number or (existing.phone_number if existing else None),
        rtc_ownership_type=ownership,
        land_acres=max(0.0, float(rtc_acres or 0.0)),
        land_guntas=max(0.0, float(rtc_guntas or 0.0)),
        has_fruits_id=bool(existing.has_fruits_id) if existing else False,
        social_category=(existing.social_category if existing else "general"),
        state=(existing.state if (existing and existing.state) else "Karnataka"),
        district=existing.district if existing else None,
        location_name=existing.location_name if existing else None,
        language_code=existing.language_code if existing else None,
    )
    schemes_marked = mark_rtc_document_checked_for_farmer(
        db=db,
        farmer_id=profile["user_id"],
        doc_label="Digitally Signed RTC",
    )
    return {
        "profile": profile,
        "rtc_checklist_marked": True,
        "schemes_marked_count": schemes_marked,
    }
