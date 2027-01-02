"""
Farmer Help & Service Directory Router.
Covers local agricultural service contacts across 10 Karnataka categories
with category filtering, text search, creation, and deletion.
"""
from datetime import datetime
from typing import Any, Dict, Optional, List
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field, field_validator

from database import get_db
import models
from routers.auth import require_role
from routers.dairy import (
    VetDoctorCreate,
    VetDoctorOut,
    create_vet_doctor,
    get_vet_doctors,
    submit_vet_doctor_application,
)
from services.help_i18n import localize_service_contact

router = APIRouter(prefix="/api/help", tags=["help"])
vet_directory_router = APIRouter(prefix="/api/help-directory", tags=["help"])


class ServiceContactCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    category: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=3, max_length=50)
    location: str = Field(..., min_length=1, max_length=150)
    notes: Optional[str] = None
    specialization: Optional[str] = Field(None, max_length=200)
    qualification_or_reg: Optional[str] = Field(None, max_length=150)

    @field_validator("name", "category", "phone", "location")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace")
        return cleaned

    @field_validator("notes", "specialization", "qualification_or_reg")
    @classmethod
    def strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ServiceContactOut(BaseModel):
    id: int
    name: str
    category: str
    phone: str
    location: str
    notes: Optional[str] = None
    verification_status: str = "approved"
    specialization: Optional[str] = None
    qualification_or_reg: Optional[str] = None
    crop_domains: Optional[List[str]] = None
    specific_crops: Optional[List[str]] = None
    whatsapp_number: Optional[str] = None
    languages: Optional[List[str]] = None
    is_verified: bool = True
    submitted_by_user_id: Optional[int] = None
    verified_by_admin: Optional[str] = None
    created_at: datetime
    localized_name: Optional[str] = None
    localized_location: Optional[str] = None
    localized_notes: Optional[str] = None
    localized_specialization: Optional[str] = None
    localized_qualification_or_reg: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


def _list_approved_service_contacts(
    category: Optional[str],
    search: Optional[str],
    db: Session,
) -> List[models.ServiceContact]:
    q = db.query(models.ServiceContact).filter(
        models.ServiceContact.verification_status == "approved"
    )

    if category and category.strip().lower() != "all":
        q = q.filter(models.ServiceContact.category.ilike(f"%{category.strip()}%"))

    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                models.ServiceContact.name.ilike(term),
                models.ServiceContact.location.ilike(term),
                models.ServiceContact.notes.ilike(term),
                models.ServiceContact.specialization.ilike(term),
                models.ServiceContact.qualification_or_reg.ilike(term),
            )
        )

    return q.order_by(models.ServiceContact.id.desc()).all()


def _create_approved_service_contact(
    payload: ServiceContactCreate,
    db: Session,
    current_admin: Dict[str, Any],
) -> models.ServiceContact:
    contact = models.ServiceContact(
        name=payload.name,
        category=payload.category,
        phone=payload.phone,
        location=payload.location,
        notes=payload.notes,
        specialization=payload.specialization,
        qualification_or_reg=payload.qualification_or_reg,
        verification_status="approved",
        is_verified=True,
        submitted_by_user_id=current_admin.get("id"),
        verified_by_admin=current_admin["full_name"],
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


def _submit_service_contact_application(
    payload: ServiceContactCreate,
    db: Session,
    current_provider: Dict[str, Any],
) -> models.ServiceContact:
    if "agronomist" in payload.category.strip().lower() and not payload.qualification_or_reg:
        raise HTTPException(
            status_code=422,
            detail="qualification_or_reg is required when applying as an Agronomist",
        )

    contact = models.ServiceContact(
        name=payload.name,
        category=payload.category,
        phone=payload.phone,
        location=payload.location,
        notes=payload.notes,
        specialization=payload.specialization,
        qualification_or_reg=payload.qualification_or_reg,
        verification_status="pending",
        is_verified=False,
        submitted_by_user_id=current_provider["id"],
        verified_by_admin=None,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


def _delete_service_contact_by_id(contact_id: int, db: Session) -> Dict[str, Any]:
    contact = db.query(models.ServiceContact).filter(models.ServiceContact.id == contact_id).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Service contact not found")
    db.delete(contact)
    db.commit()
    return {"success": True, "deleted_id": contact_id}


@router.get("/contacts", response_model=List[ServiceContactOut])
def get_service_contacts(
    category: Optional[str] = Query(None, description="Filter by service category"),
    search: Optional[str] = Query(None, description="Search by name, location, specialization, or notes"),
    language: str = Query("en-IN", description="Response language code"),
    db: Session = Depends(get_db),
):
    """Return approved agricultural service contacts, optionally filtered by category or search query."""
    contacts = _list_approved_service_contacts(category=category, search=search, db=db)
    return [localize_service_contact(c, language) for c in contacts]


@vet_directory_router.get("/contacts", response_model=List[ServiceContactOut])
def list_help_directory_contacts(
    category: Optional[str] = Query(None, description="Filter by service category (e.g. Agronomist)"),
    search: Optional[str] = Query(None, description="Search by name, location, specialization, or notes"),
    language: str = Query("en-IN", description="Response language code"),
    db: Session = Depends(get_db),
):
    """Return approved agricultural service contacts & verified agronomists for the public farmer directory."""
    contacts = _list_approved_service_contacts(category=category, search=search, db=db)
    return [localize_service_contact(c, language) for c in contacts]


@router.post("/contacts", response_model=ServiceContactOut, status_code=201)
def create_service_contact(
    payload: ServiceContactCreate,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Create an approved agricultural service contact or verified agronomist (Admin only)."""
    return _create_approved_service_contact(payload=payload, db=db, current_admin=current_admin)


@vet_directory_router.post("/contacts", response_model=ServiceContactOut, status_code=201)
def create_help_directory_contact(
    payload: ServiceContactCreate,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Create an approved agricultural service contact or verified agronomist (Admin only)."""
    return _create_approved_service_contact(payload=payload, db=db, current_admin=current_admin)


@vet_directory_router.post("/contacts/apply", response_model=ServiceContactOut, status_code=201)
def apply_help_directory_contact(
    payload: ServiceContactCreate,
    db: Session = Depends(get_db),
    current_provider: Dict[str, Any] = Depends(require_role("service_provider")),
):
    """Submit a pending service contact or agronomist application (authenticated service_provider only)."""
    return _submit_service_contact_application(payload=payload, db=db, current_provider=current_provider)


@router.post("/contacts/apply", response_model=ServiceContactOut, status_code=201)
def apply_service_contact(
    payload: ServiceContactCreate,
    db: Session = Depends(get_db),
    current_provider: Dict[str, Any] = Depends(require_role("service_provider")),
):
    """Submit a pending service contact or agronomist application (authenticated service_provider only)."""
    return _submit_service_contact_application(payload=payload, db=db, current_provider=current_provider)


@router.delete("/contacts/{contact_id}")
def delete_service_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Delete a service contact by ID (Admin only)."""
    return _delete_service_contact_by_id(contact_id=contact_id, db=db)


@vet_directory_router.delete("/contacts/{contact_id}")
def delete_help_directory_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Delete a service contact by ID (Admin only)."""
    return _delete_service_contact_by_id(contact_id=contact_id, db=db)


@vet_directory_router.get("/vet-doctors", response_model=List[VetDoctorOut])
def list_help_directory_vet_doctors(
    doctor_type: Optional[str] = Query(None, description="Local Cow Doctor or Veterinary Doctor"),
    search: Optional[str] = Query(None, description="Search by name, specialization, location, or phone"),
    db: Session = Depends(get_db),
):
    """Return approved vet doctors for the public farmer directory."""
    return get_vet_doctors(doctor_type=doctor_type, search=search, db=db)


@vet_directory_router.post("/vet-doctors", response_model=VetDoctorOut, status_code=201)
def create_help_directory_vet_doctor(
    payload: VetDoctorCreate,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Create a verified vet doctor directly (Admin only)."""
    return create_vet_doctor(payload=payload, db=db, current_admin=current_admin)


@vet_directory_router.post("/vet-doctors/apply", response_model=VetDoctorOut, status_code=201)
def apply_help_directory_vet_doctor(
    payload: VetDoctorCreate,
    db: Session = Depends(get_db),
    current_provider: Dict[str, Any] = Depends(require_role("service_provider")),
):
    """Submit a pending vet doctor application (authenticated service_provider only)."""
    return submit_vet_doctor_application(
        payload=payload,
        db=db,
        current_provider=current_provider,
    )
