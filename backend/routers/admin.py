"""
Platform Admin Governance & System Overview Router.
Strictly restricted to authenticated `role="admin"` JWT sessions.
"""
from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

import config
from database import get_db, utc_now
import models
from routers.alerts import get_current_ist_date
from routers.auth import mask_phone_number, require_role, serialize_user
from routers.business_portal import is_monthly_pass_active

router = APIRouter(prefix="/api/admin", tags=["admin"])


class VetDoctorReviewPayload(BaseModel):
    action: str

    @field_validator("action")
    @classmethod
    def check_action(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if cleaned not in ("approve", "reject"):
            raise ValueError("action must be 'approve' or 'reject'")
        return cleaned


class UserSubscriptionPayload(BaseModel):
    plan: str
    days: int = Field(30, ge=1, le=365)

    @field_validator("plan")
    @classmethod
    def check_plan(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if cleaned not in ("free", "monthly_pass"):
            raise ValueError("plan must be 'free' or 'monthly_pass'")
        return cleaned


def _serialize_vet_doctor(
    doctor: models.VetDoctor,
    submitted_by_name: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "id": doctor.id,
        "name": doctor.name,
        "doctor_type": doctor.doctor_type,
        "specialization": doctor.specialization,
        "phone": doctor.phone,
        "location": doctor.location,
        "availability": doctor.availability,
        "emergency_available": bool(doctor.emergency_available),
        "verification_status": doctor.verification_status,
        "registration_number": doctor.registration_number,
        "submitted_by_user_id": doctor.submitted_by_user_id,
        "submitted_by_name": submitted_by_name,
        "verified_by_admin": doctor.verified_by_admin,
    }


def _serialize_service_contact(
    contact: models.ServiceContact,
    submitted_by_name: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "id": contact.id,
        "name": contact.name,
        "category": contact.category,
        "phone": contact.phone,
        "location": contact.location,
        "notes": contact.notes,
        "verification_status": contact.verification_status,
        "specialization": contact.specialization,
        "qualification_or_reg": contact.qualification_or_reg,
        "submitted_by_user_id": contact.submitted_by_user_id,
        "submitted_by_name": submitted_by_name,
        "verified_by_admin": contact.verified_by_admin,
        "created_at": contact.created_at.isoformat() if contact.created_at else None,
    }


@router.get("/overview")
def get_admin_overview(
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """
    Return system-wide governance metrics:
    - User directory counts & breakdown by role
    - Platform operational counters (dairy, ledger, certificates, schemes, reviews)
    - Daily WhatsApp alert dispatch status & recent dispatches
    - Security tamper alerts, immutable pour edits & SMS outbox logs
    """
    role_rows = (
        db.query(models.User.role, func.count(models.User.id))
        .group_by(models.User.role)
        .all()
    )
    by_role: Dict[str, int] = {
        "farmer": 0,
        "amcs_operator": 0,
        "agri_shop": 0,
        "service_provider": 0,
        "admin": 0,
    }
    for role_name, count in role_rows:
        by_role[str(role_name)] = int(count or 0)

    total_users = sum(by_role.values())
    verified_users = int(
        db.query(func.count(models.User.id))
        .filter(models.User.is_verified == True)  # noqa: E712
        .scalar()
        or 0
    )

    recent_users_rows = (
        db.query(models.User)
        .order_by(models.User.id.desc())
        .limit(25)
        .all()
    )
    recent_users: List[Dict[str, Any]] = [
        {
            "id": u.id,
            "role": u.role,
            "full_name": u.full_name,
            "masked_phone": mask_phone_number(u.phone_number),
            "linked_entity_id": u.linked_entity_id,
            "village_or_city": u.village_or_city,
            "business_or_license_info": u.business_or_license_info,
            "is_verified": bool(u.is_verified),
            "subscription_plan": getattr(u, "subscription_plan", "free") or "free",
            "subscription_expires_at": (
                u.subscription_expires_at.isoformat()
                if getattr(u, "subscription_expires_at", None)
                else None
            ),
            "is_monthly_pass": is_monthly_pass_active(u),
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        for u in recent_users_rows
    ]

    dairy_members = int(db.query(func.count(models.DairyMember.id)).scalar() or 0)
    dairy_pours = int(db.query(func.count(models.DairyCollectionLog.id)).scalar() or 0)
    dairy_litres_total = round(
        float(db.query(func.coalesce(func.sum(models.DairyCollectionLog.litres), 0.0)).scalar() or 0.0),
        2,
    )
    certificates = int(db.query(func.count(models.MilkYieldCertificate.id)).scalar() or 0)
    commodities = int(db.query(func.count(models.Commodity.id)).scalar() or 0)
    schemes = int(db.query(func.count(models.Notification.id)).scalar() or 0)
    business_ledger_entries = int(db.query(func.count(models.BusinessLedgerEntry.id)).scalar() or 0)
    farm_ledger_entries = int(db.query(func.count(models.FarmLedgerEntry.id)).scalar() or 0)
    verified_reviews = int(db.query(func.count(models.VerifiedReview.id)).scalar() or 0)
    sms_outbox = int(db.query(func.count(models.SmsOutboxLog.id)).scalar() or 0)

    today_ist = get_current_ist_date()
    today_dispatched = int(
        db.query(func.count(models.DailyAlertDispatchLog.id))
        .filter(models.DailyAlertDispatchLog.alert_date_ist == today_ist)
        .scalar()
        or 0
    )
    total_dispatched = int(db.query(func.count(models.DailyAlertDispatchLog.id)).scalar() or 0)
    active_whatsapp_sessions = int(db.query(func.count(models.WhatsAppUserSession.phone_number)).scalar() or 0)

    recent_dispatch_rows = (
        db.query(models.DailyAlertDispatchLog)
        .order_by(models.DailyAlertDispatchLog.id.desc())
        .limit(15)
        .all()
    )
    recent_dispatches = [
        {
            "id": d.id,
            "masked_phone": mask_phone_number(d.phone_number),
            "alert_type": d.alert_type,
            "alert_date_ist": d.alert_date_ist.isoformat() if d.alert_date_ist else None,
            "scheme_code": d.scheme_code,
            "delivery_status": d.delivery_status,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in recent_dispatch_rows
    ]

    security_alert_rows = (
        db.query(models.DairySecurityAlert)
        .order_by(models.DairySecurityAlert.id.desc())
        .limit(20)
        .all()
    )
    security_alerts = [
        {
            "id": a.id,
            "alert_type": a.alert_type,
            "farmer_id": a.farmer_id,
            "pour_id": a.pour_id,
            "details": a.details,
            "operator_name": a.operator_name,
            "sms_dispatched": bool(a.sms_dispatched),
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in security_alert_rows
    ]

    pour_audit_rows = (
        db.query(models.DairyPourAudit)
        .order_by(models.DairyPourAudit.id.desc())
        .limit(20)
        .all()
    )
    pour_audits = [
        {
            "id": p.id,
            "pour_id": p.pour_id,
            "farmer_id": p.farmer_id,
            "old_litres": p.old_litres,
            "new_litres": p.new_litres,
            "old_amount": p.old_amount,
            "new_amount": p.new_amount,
            "reason": p.reason,
            "edited_by": p.edited_by,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in pour_audit_rows
    ]

    sms_rows = (
        db.query(models.SmsOutboxLog)
        .order_by(models.SmsOutboxLog.id.desc())
        .limit(12)
        .all()
    )
    sms_logs = [
        {
            "id": s.id,
            "masked_phone": mask_phone_number(s.recipient_phone),
            "message_text": s.message_text,
            "provider": s.provider,
            "status": s.status,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in sms_rows
    ]

    pending_vet_rows = (
        db.query(models.VetDoctor)
        .filter(models.VetDoctor.verification_status == "pending")
        .order_by(models.VetDoctor.id.desc())
        .all()
    )
    pending_service_rows = (
        db.query(models.ServiceContact)
        .filter(models.ServiceContact.verification_status == "pending")
        .order_by(models.ServiceContact.id.desc())
        .all()
    )
    submitter_ids = {
        row.submitted_by_user_id
        for row in [*pending_vet_rows, *pending_service_rows]
        if row.submitted_by_user_id is not None
    }
    submitter_names: Dict[int, str] = {}
    if submitter_ids:
        submitter_names = {
            uid: full_name
            for uid, full_name in db.query(models.User.id, models.User.full_name)
            .filter(models.User.id.in_(submitter_ids))
            .all()
        }
    pending_vet_doctors = [
        _serialize_vet_doctor(
            doc,
            submitter_names.get(doc.submitted_by_user_id) if doc.submitted_by_user_id else None,
        )
        for doc in pending_vet_rows
    ]
    pending_service_contacts = [
        _serialize_service_contact(
            contact,
            submitter_names.get(contact.submitted_by_user_id) if contact.submitted_by_user_id else None,
        )
        for contact in pending_service_rows
    ]

    return {
        "admin": {
            "id": current_admin.get("id"),
            "full_name": current_admin.get("full_name"),
            "linked_entity_id": current_admin.get("linked_entity_id"),
            "email": current_admin.get("business_or_license_info"),
        },
        "users": {
            "total": total_users,
            "verified": verified_users,
            "by_role": by_role,
            "recent": recent_users,
        },
        "stats": {
            "dairy_members": dairy_members,
            "dairy_pours": dairy_pours,
            "dairy_litres_total": dairy_litres_total,
            "certificates": certificates,
            "commodities": commodities,
            "schemes": schemes,
            "business_ledger_entries": business_ledger_entries,
            "farm_ledger_entries": farm_ledger_entries,
            "verified_reviews": verified_reviews,
            "sms_outbox": sms_outbox,
            "pending_vet_doctors": len(pending_vet_doctors),
            "pending_service_contacts": len(pending_service_contacts),
        },
        "pending_vet_doctors": pending_vet_doctors,
        "pending_service_contacts": pending_service_contacts,
        "alerts": {
            "today_ist": today_ist.isoformat(),
            "cron_secret_configured": bool(getattr(config, "CRON_SECRET", "")),
            "whatsapp_configured": config.has_whatsapp(),
            "today_dispatched": today_dispatched,
            "total_dispatched": total_dispatched,
            "active_whatsapp_sessions": active_whatsapp_sessions,
            "recent_dispatches": recent_dispatches,
        },
        "audit_logs": {
            "security_alerts": security_alerts,
            "pour_audits": pour_audits,
            "sms_logs": sms_logs,
        },
        "system": {
            "env": config._effective_env_name(),
            "api_status": config.api_status_pill(),
        },
    }


@router.post("/vet-doctors/{doctor_id}/review")
def review_vet_doctor(
    doctor_id: int,
    payload: VetDoctorReviewPayload,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Approve or reject a pending Cow & Vet Doctor directory submission (Admin only)."""
    doctor = db.query(models.VetDoctor).filter(models.VetDoctor.id == doctor_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail=f"Vet doctor #{doctor_id} not found")

    doctor.verification_status = "approved" if payload.action == "approve" else "rejected"
    doctor.verified_by_admin = current_admin["full_name"]
    db.commit()
    db.refresh(doctor)

    submitter_name = None
    if doctor.submitted_by_user_id is not None:
        submitter_name = (
            db.query(models.User.full_name)
            .filter(models.User.id == doctor.submitted_by_user_id)
            .scalar()
        )

    return {
        "success": True,
        "action": payload.action,
        "doctor": _serialize_vet_doctor(doctor, submitter_name),
    }


@router.post("/service-contacts/{contact_id}/review")
def review_service_contact(
    contact_id: int,
    payload: VetDoctorReviewPayload,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Approve or reject a pending Agronomist / Service Contact directory submission (Admin only)."""
    contact = db.query(models.ServiceContact).filter(models.ServiceContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail=f"Service contact #{contact_id} not found")

    contact.verification_status = "approved" if payload.action == "approve" else "rejected"
    contact.is_verified = payload.action == "approve"
    contact.verified_by_admin = current_admin["full_name"]
    db.commit()
    db.refresh(contact)

    submitter_name = None
    if contact.submitted_by_user_id is not None:
        submitter_name = (
            db.query(models.User.full_name)
            .filter(models.User.id == contact.submitted_by_user_id)
            .scalar()
        )

    return {
        "success": True,
        "action": payload.action,
        "contact": _serialize_service_contact(contact, submitter_name),
    }


@router.post("/users/{user_id}/subscription")
def update_user_subscription(
    user_id: int,
    payload: UserSubscriptionPayload,
    db: Session = Depends(get_db),
    _current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Activate or revoke a Monthly Pass for an Agri-Shop or Service Provider (Admin only)."""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User #{user_id} not found")

    if payload.plan == "monthly_pass":
        user.subscription_plan = "monthly_pass"
        user.subscription_expires_at = utc_now() + timedelta(days=payload.days)
    else:
        user.subscription_plan = "free"
        user.subscription_expires_at = None

    db.commit()
    db.refresh(user)
    return {
        "success": True,
        "user": serialize_user(user),
    }
