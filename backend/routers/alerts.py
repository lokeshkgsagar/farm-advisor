"""
WhatsApp Scheme Deadline & Start-Date Alert Dispatcher Router.
Finds schemes opening today (application_start_date == today) or closing
within 5 days (0 <= days_left <= 5), matches eligible farmers, computes
pending documents, and sends WhatsApp text (within 24h CSW) or template
messages (outside 24h CSW).
"""
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

import config
import database
from database import get_db
import models
import scheme_service

logger = logging.getLogger("alerts")
router = APIRouter(prefix="/api/alerts", tags=["alerts"])

GRAPH_API_VERSION = "v26.0"
_LAST_DAILY_CHECK_DATE: Optional[str] = None


class DispatchAlertsRequest(BaseModel):
    target_date: Optional[str] = None  # YYYY-MM-DD, defaults to today
    farmer_id: Optional[str] = None
    dry_run: bool = False


def _qualifying_scheme_reason(scheme: models.Notification, ref_date: date) -> Optional[str]:
    """
    Return alert trigger reason if scheme opens today or closes within 5 days, else None.
    """
    today_str = ref_date.isoformat()
    start_str = (scheme.application_start_date or "").strip()[:10]
    end_str = (scheme.application_end_date or "").strip()[:10]

    if start_str and start_str == today_str:
        return "Opening Today"

    if end_str:
        try:
            end_dt = date.fromisoformat(end_str)
            days_left = (end_dt - ref_date).days
            if 0 <= days_left <= 5:
                if days_left == 0:
                    return "Closing Today"
                return f"Closing in {days_left} day(s)"
        except ValueError:
            pass

    return None


def _is_within_24h_window(
    farmer: models.UserLocation,
    wa_state: Optional[models.WhatsAppUserState],
    now: datetime,
) -> bool:
    timestamps = [ts for ts in (farmer.updated_at, wa_state.updated_at if wa_state else None) if ts is not None]
    if not timestamps:
        return False
    last_seen = max(timestamps)
    return (now - last_seen) <= timedelta(hours=24)


def _build_whatsapp_alert_payload(
    recipient_phone: str,
    scheme_dict: Dict[str, Any],
    alert_reason: str,
    pending_docs: List[str],
    within_24h: bool,
    language_code: str = "en_US",
) -> Dict[str, Any]:
    title = scheme_dict.get("title") or "Government Scheme"
    deadline = scheme_dict.get("application_end_date") or scheme_dict.get("deadline_date") or "Soon"
    est_benefit = scheme_dict.get("estimated_benefit_text") or scheme_dict.get("benefit_amount") or "See portal"
    pending_text = ", ".join(pending_docs) if pending_docs else "All documents ready!"

    if within_24h:
        body_text = (
            f"🔔 *Scheme Alert ({alert_reason})*\n"
            f"• *Scheme:* {title}\n"
            f"• *Est. Benefit:* {est_benefit}\n"
            f"• *Deadline:* {deadline}\n"
            f"• *Pending Docs:* {pending_text}"
        )
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_phone,
            "type": "text",
            "text": {"body": body_text},
        }

    # Outside 24-hour customer service window -> use Meta approved template payload
    wa_lang = "en_US" if (language_code or "").startswith("en") else (language_code or "en_US").replace("-", "_")
    return {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "template",
        "template": {
            "name": "scheme_deadline_alert",
            "language": {"code": wa_lang},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": title[:120]},
                        {"type": "text", "text": alert_reason},
                        {"type": "text", "text": deadline},
                        {"type": "text", "text": pending_text[:200]},
                    ],
                }
            ],
        },
    }


async def _send_graph_payload(payload: Dict[str, Any], dry_run: bool) -> Dict[str, Any]:
    if dry_run or not config.has_whatsapp():
        return {"status": "dry_run" if dry_run else "simulated", "sent": False}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    try:
        timeout = httpx.Timeout(connect=3.0, read=10.0, write=10.0, pool=12.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return {"status": "sent", "sent": True, "response": resp.json()}
    except Exception as exc:
        logger.warning("[Alerts Dispatch] Meta Graph API error for %s: %s", payload.get("to"), exc)
        return {"status": "error", "sent": False, "error": str(exc)}


async def dispatch_whatsapp_alerts(
    db: Session,
    target_date: Optional[str] = None,
    farmer_id: Optional[str] = None,
    dry_run: bool = False,
    now_override: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Core dispatcher: match schemes opening today or closing within 5 days to eligible farmers
    and send personalized WhatsApp notifications (respecting 24h CSW).
    """
    if target_date:
        try:
            ref_date = date.fromisoformat(target_date.strip()[:10])
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid target_date '{target_date}'. Expected YYYY-MM-DD.")
    else:
        ref_date = date.today()

    now = now_override or datetime.utcnow()

    all_schemes = db.query(models.Notification).order_by(models.Notification.id.asc()).all()
    qualifying_reasons: Dict[int, str] = {}
    for s in all_schemes:
        reason = _qualifying_scheme_reason(s, ref_date)
        if reason:
            qualifying_reasons[s.id] = reason

    q_farmers = db.query(models.UserLocation)
    if farmer_id:
        q_farmers = q_farmers.filter(
            (models.UserLocation.user_id == farmer_id) | (models.UserLocation.phone_number == farmer_id)
        )
    farmers = q_farmers.all()

    dispatched: List[Dict[str, Any]] = []
    skipped_farmers: int = 0

    for farmer in farmers:
        phone = (farmer.phone_number or "").strip()
        if not phone and farmer.user_id and farmer.user_id.strip().isdigit():
            phone = farmer.user_id.strip()
        if not phone:
            skipped_farmers += 1
            continue

        wa_state = (
            db.query(models.WhatsAppUserState)
            .filter(models.WhatsAppUserState.phone_number == phone)
            .first()
        )
        within_24h = _is_within_24h_window(farmer, wa_state, now)

        elig_res = scheme_service.get_farmer_eligible_schemes(
            db=db,
            user_id=farmer.user_id,
            phone_number=phone,
            today=ref_date,
        )

        for sch in elig_res.get("eligible_schemes", []):
            sch_id = sch["id"]
            if sch_id not in qualifying_reasons:
                continue

            alert_reason = qualifying_reasons[sch_id]
            req_docs = sch.get("required_documents") or []
            checked_docs = set(sch.get("checked_documents") or [])
            pending_docs = [d for d in req_docs if d not in checked_docs]

            lang_code = farmer.language_code or (wa_state.preferred_language if wa_state else "en-IN") or "en-IN"
            payload = _build_whatsapp_alert_payload(
                recipient_phone=phone,
                scheme_dict=sch,
                alert_reason=alert_reason,
                pending_docs=pending_docs,
                within_24h=within_24h,
                language_code=lang_code,
            )
            send_result = await _send_graph_payload(payload, dry_run=dry_run)

            dispatched.append({
                "farmer_id": farmer.user_id,
                "phone_number": phone,
                "scheme_id": sch_id,
                "scheme_code": sch.get("scheme_code"),
                "scheme_title": sch.get("title"),
                "alert_reason": alert_reason,
                "deadline": sch.get("application_end_date"),
                "pending_documents": pending_docs,
                "within_24h_window": within_24h,
                "delivery_mode": "text" if within_24h else "template",
                "payload": payload,
                "send_result": send_result,
            })

    return {
        "success": True,
        "target_date": ref_date.isoformat(),
        "qualifying_schemes_count": len(qualifying_reasons),
        "dispatched_count": len(dispatched),
        "skipped_farmers_without_phone": skipped_farmers,
        "alerts": dispatched,
    }


@router.post("/dispatch-whatsapp")
async def trigger_dispatch_whatsapp(
    payload: Optional[DispatchAlertsRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Find schemes opening today or closing within 5 days and dispatch personalized
    WhatsApp alerts to eligible farmers.
    """
    req = payload or DispatchAlertsRequest()
    return await dispatch_whatsapp_alerts(
        db=db,
        target_date=req.target_date,
        farmer_id=req.farmer_id,
        dry_run=req.dry_run,
    )


async def run_daily_alert_check_if_due() -> Optional[Dict[str, Any]]:
    """Lightweight daily check: runs once per calendar day on server startup."""
    global _LAST_DAILY_CHECK_DATE
    today_str = date.today().isoformat()
    if _LAST_DAILY_CHECK_DATE == today_str:
        return None
    _LAST_DAILY_CHECK_DATE = today_str
    db = database.SessionLocal()
    try:
        return await dispatch_whatsapp_alerts(
            db=db,
            target_date=today_str,
            dry_run=not config.has_whatsapp(),
        )
    except Exception as exc:
        logger.warning("[Daily Alert Check] Skipped due to error: %s", exc)
        return None
    finally:
        db.close()
