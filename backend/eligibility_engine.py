"""
RTC Landholding & Scheme Eligibility Engine.
Pure functions for land area conversion (acres + guntas -> hectares),
farmer category classification, application window status badges,
subsidy/benefit estimation, and scheme eligibility evaluation.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

_STD_DATE = date


def get_current_ist_date() -> date:
    """Return current IST date, respecting test monkeypatches on eligibility_engine.date."""
    if date is not _STD_DATE:
        return date.today()
    return datetime.now(IST_TZ).date()

ACRE_TO_HECTARE = 0.404686
GUNTAS_PER_ACRE = 40.0

VALID_OWNERSHIP_TYPES = ("sole_owner", "joint_family", "lease_tenant", "landless")
VALID_SOCIAL_CATEGORIES = ("general", "sc", "st")

OWNERSHIP_LABELS = {
    "sole_owner": "Sole RTC Owner",
    "joint_family": "Joint Family RTC",
    "lease_tenant": "Lease / Tenant Cultivator",
    "landless": "Landless",
}


def compute_land_hectares(land_acres: float = 0.0, land_guntas: float = 0.0) -> float:
    """Convert acres and guntas (40 guntas = 1 acre) into hectares."""
    acres = max(0.0, float(land_acres or 0.0))
    guntas = max(0.0, float(land_guntas or 0.0))
    return round((acres + guntas / GUNTAS_PER_ACRE) * ACRE_TO_HECTARE, 4)


def classify_farmer_category(land_hectares: float) -> str:
    """Classify farmer landholding category per standard agricultural census slabs."""
    ha = float(land_hectares or 0.0)
    if ha <= 0.0:
        return "landless"
    if ha < 1.0:
        return "marginal"
    if ha <= 2.0:
        return "small"
    if ha <= 4.0:
        return "semi_medium"
    if ha <= 10.0:
        return "medium"
    return "large"


def compute_window_status_detail(
    start_date_str: Optional[str],
    end_date_str: Optional[str],
    today: Optional[date] = None,
) -> Tuple[str, int, int, bool]:
    """
    Compute (status_badge, days_to_start, days_left, is_expired) from YYYY-MM-DD dates in IST.
    status_badge is one of: "Closed", "Upcoming", "Open Now", "Closing Soon".
    """
    ref = today or get_current_ist_date()
    start_dt = ref
    end_dt = ref

    if start_date_str:
        try:
            start_dt = date.fromisoformat(str(start_date_str).strip()[:10])
        except ValueError:
            start_dt = ref

    if end_date_str:
        try:
            end_dt = date.fromisoformat(str(end_date_str).strip()[:10])
        except ValueError:
            end_dt = ref

    if ref > end_dt:
        return "Closed", 0, 0, True

    if ref < start_dt:
        days_to_start = (start_dt - ref).days
        days_left = max(0, (end_dt - ref).days)
        return "Upcoming", days_to_start, days_left, False

    days_to_start = 0
    days_left = max(0, (end_dt - ref).days)
    status_badge = "Closing Soon" if days_left <= 7 else "Open Now"
    return status_badge, days_to_start, days_left, False


def compute_window_status(
    start_date_str: Optional[str],
    end_date_str: Optional[str],
    today: Optional[date] = None,
) -> Tuple[str, int, int]:
    """
    Compute (status_badge, days_to_start, days_left) from YYYY-MM-DD dates.
    status_badge is one of: "Closed", "Upcoming", "Open Now", "Closing Soon".
    """
    status_badge, days_to_start, days_left, _is_expired = compute_window_status_detail(
        start_date_str, end_date_str, today=today
    )
    return status_badge, days_to_start, days_left


def compute_estimated_benefit(
    scheme: Any,
    land_hectares: float,
    farmer_category: str,
    social_category: str,
    is_eligible: bool,
) -> Optional[str]:
    """Compute a farmer-specific estimated benefit string capped at max_subsidy_hectares."""
    if not is_eligible:
        return None

    ha = max(0.0, float(land_hectares or 0.0))
    benefit_per_ha = getattr(scheme, "benefit_per_hectare", None)
    max_sub_ha = getattr(scheme, "max_subsidy_hectares", None)
    slabs = getattr(scheme, "subsidy_slabs", None) or {}
    fallback_benefit = getattr(scheme, "benefit_amount", None)

    if benefit_per_ha and float(benefit_per_ha) > 0 and ha > 0:
        cap_ha = float(max_sub_ha) if max_sub_ha and float(max_sub_ha) > 0 else ha
        effective_ha = min(ha, cap_ha)
        est_amount = round(effective_ha * float(benefit_per_ha))
        if ha > cap_ha:
            return f"Est. ₹{est_amount:,} for {effective_ha:.2f} ha (capped at {cap_ha:.1f} ha)"
        return f"Est. ₹{est_amount:,} for {effective_ha:.2f} ha"

    if isinstance(slabs, dict) and slabs:
        if "annual_dbt_inr" in slabs:
            return f"Est. ₹{int(slabs['annual_dbt_inr']):,}/year DBT"
        if "monthly_stipend_inr" in slabs:
            return f"Est. ₹{int(slabs['monthly_stipend_inr']):,}/month stipend"

        candidate_pcts = []
        if social_category in slabs and isinstance(slabs[social_category], (int, float)):
            candidate_pcts.append(int(slabs[social_category]))
        if farmer_category in slabs and isinstance(slabs[farmer_category], (int, float)):
            candidate_pcts.append(int(slabs[farmer_category]))
        if not candidate_pcts and "general" in slabs and isinstance(slabs["general"], (int, float)):
            candidate_pcts.append(int(slabs["general"]))

        if candidate_pcts:
            pct = max(candidate_pcts)
            if "max_unit_cost_inr" in slabs:
                est_amt = round(int(slabs["max_unit_cost_inr"]) * pct / 100)
                return f"Est. {pct}% subsidy (up to ₹{est_amt:,})"
            if "max_grant_inr" in slabs:
                return f"Est. {pct}% subsidy (up to ₹{int(slabs['max_grant_inr']):,})"
            return f"Est. {pct}% subsidy"

    return fallback_benefit


def evaluate_scheme_eligibility(
    scheme: Any,
    farmer_profile: Dict[str, Any],
    checked_documents: Optional[List[str]] = None,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """Evaluate a single scheme row against the farmer's landholding & RTC profile."""
    ownership = (farmer_profile.get("rtc_ownership_type") or "landless").lower()
    ha = float(farmer_profile.get("land_hectares") or 0.0)
    farmer_cat = farmer_profile.get("farmer_category") or classify_farmer_category(ha)
    social_cat = (farmer_profile.get("social_category") or "general").lower()

    reasons: List[str] = []

    requires_rtc = bool(getattr(scheme, "requires_rtc_ownership", False))
    allowed_types = list(getattr(scheme, "eligible_ownership_types", None) or [])

    if requires_rtc and ownership not in ("sole_owner", "joint_family"):
        ownership_label = OWNERSHIP_LABELS.get(ownership, ownership)
        reasons.append(
            f"Requires RTC land ownership (Sole Owner or Joint Family); current status is {ownership_label}"
        )
    elif allowed_types and ownership not in allowed_types:
        allowed_labels = ", ".join(OWNERSHIP_LABELS.get(t, t) for t in allowed_types)
        reasons.append(
            f"Ownership type '{OWNERSHIP_LABELS.get(ownership, ownership)}' is not eligible (requires: {allowed_labels})"
        )

    min_ha = getattr(scheme, "min_hectares", None)
    max_ha = getattr(scheme, "max_hectares", None)

    if min_ha is not None and ha < float(min_ha):
        reasons.append(
            f"Minimum landholding of {float(min_ha):.2f} ha required (your holding: {ha:.2f} ha)"
        )
    if max_ha is not None and ha > float(max_ha):
        reasons.append(
            f"Maximum landholding limit is {float(max_ha):.2f} ha (your holding: {ha:.2f} ha)"
        )

    is_eligible = len(reasons) == 0
    ineligibility_reason = "; ".join(reasons) if reasons else None

    status_badge, days_to_start, days_left, is_expired = compute_window_status_detail(
        getattr(scheme, "application_start_date", None),
        getattr(scheme, "application_end_date", None),
        today=today,
    )

    estimated_benefit_text = compute_estimated_benefit(
        scheme=scheme,
        land_hectares=ha,
        farmer_category=farmer_cat,
        social_category=social_cat,
        is_eligible=is_eligible,
    )

    req_docs = list(getattr(scheme, "required_documents", None) or [])
    saved_checked = list(checked_documents or [])
    ready_count = sum(1 for d in req_docs if d in saved_checked)
    total_count = len(req_docs)

    slabs = getattr(scheme, "subsidy_slabs", None) or {}
    subsidy_pct = None
    if isinstance(slabs, dict):
        numeric_vals = [
            int(v)
            for k, v in slabs.items()
            if k in ("general", "marginal", "small", "sc", "st") and isinstance(v, (int, float))
        ]
        if numeric_vals:
            lo, hi = min(numeric_vals), max(numeric_vals)
            subsidy_pct = f"{lo}%-{hi}%" if lo != hi else f"{lo}%"

    return {
        "id": scheme.id,
        "scheme_code": getattr(scheme, "scheme_code", None),
        "state": getattr(scheme, "state", "Karnataka"),
        "category": scheme.category,
        "subsidy_percentage": subsidy_pct,
        "title": scheme.title,
        "title_kannada": scheme.title_kannada,
        "summary": scheme.summary,
        "description": scheme.summary,
        "benefit": scheme.benefit_amount,
        "benefit_amount": scheme.benefit_amount,
        "estimated_benefit_text": estimated_benefit_text,
        "is_eligible": is_eligible,
        "ineligibility_reason": ineligibility_reason,
        "status_badge": status_badge,
        "is_expired": is_expired,
        "days_to_start": days_to_start,
        "days_left": days_left,
        "application_start_date": getattr(scheme, "application_start_date", None),
        "application_end_date": getattr(scheme, "application_end_date", None),
        "deadline": getattr(scheme, "application_end_date", None) or scheme.deadline_date,
        "deadline_date": scheme.deadline_date,
        "min_hectares": getattr(scheme, "min_hectares", 0.0),
        "max_hectares": getattr(scheme, "max_hectares", None),
        "requires_rtc_ownership": requires_rtc,
        "eligible_ownership_types": allowed_types,
        "benefit_per_hectare": getattr(scheme, "benefit_per_hectare", None),
        "max_subsidy_hectares": getattr(scheme, "max_subsidy_hectares", 2.0),
        "subsidy_slabs": getattr(scheme, "subsidy_slabs", None),
        "required_documents": req_docs,
        "documents_required": req_docs,
        "checked_documents": saved_checked,
        "ready_count": ready_count,
        "total_count": total_count,
        "apply_url": getattr(scheme, "apply_url", None) or scheme.portal_url,
        "portal_url": scheme.portal_url or getattr(scheme, "apply_url", None),
        "authority": scheme.authority,
        "helpline": scheme.helpline,
        "urgency": scheme.urgency,
    }
