"""
Scheme, Insurance & Relief Notification Center Router.
Covers:
1. Four essential notification categories:
   a) Fellowships & Farmer Training Programs
   b) Government Subsidies
   c) Crop Insurance Schemes & Premium Dues
   d) Drought & Flood Relief Fund Application Deadlines
2. Document checklist status persistence (Aadhaar, Bhoomi RTC, Bank Passbook, Sowing Cert)
3. Unread count and mark-as-read endpoints
"""
from typing import Any, Dict, Optional, List
import json
from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db, utc_now
from eligibility_engine import compute_window_status_detail
import models
from routers.auth import get_current_user

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

_DEFAULT_CHECKLIST_DOCS = [
    {"doc_key": "aadhaar", "doc_name": "Farmer Aadhaar Card", "doc_name_kannada": "ರೈತರ ಆಧಾರ್ ಕಾರ್ಡ್"},
    {"doc_key": "bhoomi_rtc", "doc_name": "Bhoomi RTC / Pahani Land Record", "doc_name_kannada": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ / ಪಹಣಿ ಜಮೀನು ದಾಖಲೆ"},
    {"doc_key": "bank_passbook", "doc_name": "Aadhaar-Seeded Bank Passbook / NPCI Linked", "doc_name_kannada": "ಆಧಾರ್ ಲಿಂಕ್ ಆದ ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್"},
    {"doc_key": "sowing_cert", "doc_name": "Village Accountant / Crop Sowing Certificate", "doc_name_kannada": "ಬೆಳೆ ದೃಢೀಕರಣ ಪ್ರಮಾಣಪತ್ರ (ಫ್ರೂಟ್ಸ್ ತಂತ್ರಾಂಶ)"},
]


class ChecklistToggleRequest(BaseModel):
    is_completed: bool


@router.get("")
@router.get("/")
def get_notifications(
    category: Optional[str] = Query(None, description="training, subsidies, insurance, relief"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """
    Fetch all notifications with the authenticated user's persistent document checklist progress.
    """
    uid = current_user["id"]
    q = db.query(models.Notification)
    if category and category != "all":
        q = q.filter(models.Notification.category == category)

    notifications = q.order_by(models.Notification.id.desc()).all()

    # Deduplicate by scheme_code or normalized title, keeping latest deadline/id
    deduped_map: Dict[str, models.Notification] = {}
    for n in notifications:
        key = (
            f"code:{(n.scheme_code or '').strip().lower()}"
            if (n.scheme_code and n.scheme_code.strip())
            else f"title:{(n.title or '').strip().lower()}"
        )
        prev = deduped_map.get(key)
        if prev is None or ((n.application_end_date or ""), n.id or 0) > ((prev.application_end_date or ""), prev.id or 0):
            deduped_map[key] = n
    notifications = list(deduped_map.values())

    result = []
    for n in notifications:
        # Load checklist items and completion states scoped strictly to this user
        progress_items = db.query(models.NotificationChecklistProgress).filter(
            models.NotificationChecklistProgress.notification_id == n.id,
            models.NotificationChecklistProgress.user_id == uid,
        ).all()

        if progress_items:
            checklist = [
                {
                    "id": p.id,
                    "doc_key": p.doc_key,
                    "doc_name": p.doc_name,
                    "doc_name_kannada": p.doc_name_kannada,
                    "is_completed": p.is_completed,
                }
                for p in progress_items
            ]
        else:
            checklist = [
                {
                    "id": None,
                    "doc_key": doc["doc_key"],
                    "doc_name": doc["doc_name"],
                    "doc_name_kannada": doc["doc_name_kannada"],
                    "is_completed": False,
                }
                for doc in _DEFAULT_CHECKLIST_DOCS
            ]

        eligibility = []
        if n.eligibility_rules:
            try:
                eligibility = json.loads(n.eligibility_rules)
            except Exception:
                eligibility = [n.eligibility_rules]

        completed_count = sum(1 for c in checklist if c["is_completed"])
        total_docs = len(checklist)
        doc_progress_pct = int((completed_count / total_docs * 100)) if total_docs > 0 else 0

        status_badge, days_to_start, days_left, is_expired = compute_window_status_detail(
            getattr(n, "application_start_date", None),
            getattr(n, "application_end_date", None),
        )

        result.append({
            "id": n.id,
            "scheme_code": n.scheme_code,
            "category": n.category,
            "title": n.title,
            "title_kannada": n.title_kannada,
            "summary": n.summary,
            "summary_kannada": n.summary_kannada,
            "benefit_amount": n.benefit_amount,
            "deadline_date": n.deadline_date,
            "deadline_timestamp": n.deadline_timestamp,
            "application_start_date": n.application_start_date,
            "application_end_date": n.application_end_date,
            "status_badge": status_badge,
            "is_expired": is_expired,
            "days_to_start": days_to_start,
            "days_left": days_left,
            "urgency": n.urgency,
            "authority": n.authority,
            "portal_url": n.portal_url,
            "helpline": n.helpline,
            "eligibility_rules": eligibility,
            "is_read": n.is_read,
            "checklist": checklist,
            "completed_docs": completed_count,
            "total_docs": total_docs,
            "doc_progress_pct": doc_progress_pct,
        })

    unread_count = db.query(models.Notification).filter(models.Notification.is_read == False).count()

    return {
        "unread_count": unread_count,
        "total": len(result),
        "notifications": result,
    }


@router.get("/unread-count")
def get_unread_count(
    db: Session = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Quick lookup for header bell badge."""
    count = db.query(models.Notification).filter(models.Notification.is_read == False).count()
    return {"unread_count": count}


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Mark a notification as read."""
    n = db.query(models.Notification).filter(models.Notification.id == notification_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.is_read = True
    db.commit()
    return {"success": True, "notification_id": notification_id, "is_read": True}


@router.post("/mark-all-read")
def mark_all_read(
    db: Session = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Mark all notifications as read."""
    db.query(models.Notification).update({models.Notification.is_read: True})
    db.commit()
    return {"success": True}


@router.post("/{notification_id}/checklist/{doc_key}")
def toggle_checklist_item(
    notification_id: int,
    doc_key: str,
    req: ChecklistToggleRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """
    Toggle and persist the authenticated user's check-off progress for a required document.
    """
    notif = db.query(models.Notification).filter(models.Notification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    uid = current_user["id"]
    existing_items = db.query(models.NotificationChecklistProgress).filter(
        models.NotificationChecklistProgress.notification_id == notification_id,
        models.NotificationChecklistProgress.user_id == uid,
    ).all()

    if not existing_items:
        for doc in _DEFAULT_CHECKLIST_DOCS:
            db.add(models.NotificationChecklistProgress(
                notification_id=notification_id,
                user_id=uid,
                doc_key=doc["doc_key"],
                doc_name=doc["doc_name"],
                doc_name_kannada=doc["doc_name_kannada"],
                is_completed=False,
                updated_at=utc_now(),
            ))
        db.flush()

    item = db.query(models.NotificationChecklistProgress).filter(
        models.NotificationChecklistProgress.notification_id == notification_id,
        models.NotificationChecklistProgress.user_id == uid,
        models.NotificationChecklistProgress.doc_key == doc_key,
    ).first()

    if not item:
        item = models.NotificationChecklistProgress(
            notification_id=notification_id,
            user_id=uid,
            doc_key=doc_key,
            doc_name=doc_key.replace("_", " ").title(),
            is_completed=req.is_completed,
            updated_at=utc_now(),
        )
        db.add(item)
    else:
        item.is_completed = req.is_completed
        item.updated_at = utc_now()

    db.commit()

    # Calculate overall progress for this notification for the authenticated user
    total = db.query(models.NotificationChecklistProgress).filter(
        models.NotificationChecklistProgress.notification_id == notification_id,
        models.NotificationChecklistProgress.user_id == uid,
    ).count()
    completed = db.query(models.NotificationChecklistProgress).filter(
        models.NotificationChecklistProgress.notification_id == notification_id,
        models.NotificationChecklistProgress.user_id == uid,
        models.NotificationChecklistProgress.is_completed == True,
    ).count()

    pct = int((completed / total * 100)) if total > 0 else 0

    return {
        "success": True,
        "notification_id": notification_id,
        "doc_key": doc_key,
        "is_completed": item.is_completed,
        "completed_count": completed,
        "total_count": total,
        "progress_pct": pct,
    }
