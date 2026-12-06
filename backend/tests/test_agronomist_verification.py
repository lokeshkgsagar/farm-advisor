"""
Tests for Agronomists & Crop Specialists / Service Contacts directory RBAC,
pending application queue, admin approval/rejection workflow, seeding, and
Alembic migration default backfill.
"""
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import auth  # noqa: E402


@pytest.fixture()
def agronomist_env(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_users(db)
        seed_data.seed_service_contacts(db)

        users = {
            "farmer": db.query(models.User).filter(models.User.role == "farmer").first(),
            "amcs": db.query(models.User).filter(models.User.role == "amcs_operator").first(),
            "shop": db.query(models.User).filter(models.User.role == "agri_shop").first(),
            "service": db.query(models.User).filter(models.User.role == "service_provider").first(),
            "admin": db.query(models.User).filter(models.User.role == "admin").first(),
        }
        headers = {
            role: {"Authorization": f"Bearer {auth.create_access_token(user)}"}
            for role, user in users.items()
        }
        user_info = {
            role: {"id": user.id, "full_name": user.full_name}
            for role, user in users.items()
        }
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    auth.reset_rate_limits()
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(config, "DEBUG", True)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, headers, user_info
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_seeded_karnataka_agronomists_are_verified_and_filterable(agronomist_env):
    client, _, _ = agronomist_env
    res = client.get("/api/help-directory/contacts", params={"category": "Agronomist"})
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 4
    assert all(item["category"] == "Agronomist" for item in items)
    assert all(item["verification_status"] == "approved" for item in items)
    assert all(item["qualification_or_reg"] for item in items)
    assert all(item["specialization"] for item in items)


def test_farmer_and_non_admin_cannot_directly_create_agronomist_or_contact(agronomist_env):
    client, headers, _ = agronomist_env
    payload = {
        "name": "Unverified Farmer Agronomist",
        "category": "Agronomist",
        "phone": "+91 98450 77777",
        "location": "Mandya",
        "specialization": "Paddy & Soil Health",
        "qualification_or_reg": "B.Sc. Agri",
        "notes": "Self-submitted unverified entry",
    }

    assert client.post("/api/help-directory/contacts", json=payload).status_code == 401
    assert client.post("/api/help/contacts", json=payload).status_code == 401

    for role in ("farmer", "amcs", "shop", "service"):
        res_dir = client.post("/api/help-directory/contacts", json=payload, headers=headers[role])
        assert res_dir.status_code == 403, f"Expected 403 for role={role}, got {res_dir.status_code}"
        res_help = client.post("/api/help/contacts", json=payload, headers=headers[role])
        assert res_help.status_code == 403, f"Expected 403 on /api/help/contacts for role={role}"


def test_admin_can_create_verified_agronomist_directly(agronomist_env):
    client, headers, user_info = agronomist_env
    payload = {
        "name": "Dr. Shashidhar Hegde",
        "category": "Agronomist",
        "phone": "+91 98450 88888",
        "location": "Sirsi, Uttara Kannada",
        "specialization": "Areca Nut, Pepper & Soil Micronutrients",
        "qualification_or_reg": "Ph.D. Agronomy (UAS Dharwad)",
        "notes": "Available Mon–Sat for Malnad crop diagnostics.",
    }
    res = client.post("/api/help-directory/contacts", json=payload, headers=headers["admin"])
    assert res.status_code == 201
    body = res.json()
    assert body["verification_status"] == "approved"
    assert body["verified_by_admin"] == user_info["admin"]["full_name"]
    assert body["qualification_or_reg"] == "Ph.D. Agronomy (UAS Dharwad)"

    public_items = client.get("/api/help-directory/contacts", params={"category": "Agronomist"}).json()
    assert any(c["name"] == "Dr. Shashidhar Hegde" for c in public_items)


def test_pending_agronomist_hidden_until_approved_by_admin(agronomist_env):
    client, headers, user_info = agronomist_env

    # Farmer cannot submit via service_provider application endpoint
    res_farmer_apply = client.post(
        "/api/help-directory/contacts/apply",
        json={
            "name": "Rogue Farmer Specialist",
            "category": "Agronomist",
            "phone": "+91 98450 99991",
            "location": "Hassan",
            "qualification_or_reg": "Self-claimed",
        },
        headers=headers["farmer"],
    )
    assert res_farmer_apply.status_code == 403

    # Agronomist applications require qualification_or_reg
    res_missing_qual = client.post(
        "/api/help-directory/contacts/apply",
        json={
            "name": "Unqualified Candidate",
            "category": "Agronomist",
            "phone": "+91 98450 99992",
            "location": "Hassan",
        },
        headers=headers["service"],
    )
    assert res_missing_qual.status_code == 422

    # Valid service_provider application enters pending state
    apply_res = client.post(
        "/api/help-directory/contacts/apply",
        json={
            "name": "Dr. Naveen Kumar K.V.",
            "category": "Agronomist",
            "phone": "+91 98450 99993",
            "location": "Davanagere",
            "specialization": "Corn, Paddy & Integrated Pest Control",
            "qualification_or_reg": "M.Sc. Agronomy (UAS Bengaluru) · KVK-DVG-19",
            "notes": "Specializes in Fall Armyworm and paddy blast recovery.",
        },
        headers=headers["service"],
    )
    assert apply_res.status_code == 201
    created = apply_res.json()
    assert created["verification_status"] == "pending"
    assert created["submitted_by_user_id"] == user_info["service"]["id"]
    assert created["verified_by_admin"] is None
    contact_id = created["id"]

    # Public Help & Service directory must NOT expose pending agronomists
    before_dir = client.get("/api/help-directory/contacts").json()
    before_ag = client.get("/api/help-directory/contacts", params={"category": "Agronomist"}).json()
    before_help = client.get("/api/help/contacts").json()
    assert all(c["id"] != contact_id for c in before_dir)
    assert all(c["id"] != contact_id for c in before_ag)
    assert all(c["id"] != contact_id for c in before_help)

    # Admin overview exposes pending application
    ov_before = client.get("/api/admin/overview", headers=headers["admin"])
    assert ov_before.status_code == 200
    pending_list = ov_before.json()["pending_service_contacts"]
    assert any(
        c["id"] == contact_id and c["qualification_or_reg"] == "M.Sc. Agronomy (UAS Bengaluru) · KVK-DVG-19"
        for c in pending_list
    )

    # Non-admin cannot approve
    assert (
        client.post(
            f"/api/admin/service-contacts/{contact_id}/review",
            json={"action": "approve"},
            headers=headers["farmer"],
        ).status_code
        == 403
    )

    # Admin approves -> immediately visible in public directory & removed from pending queue
    review_res = client.post(
        f"/api/admin/service-contacts/{contact_id}/review",
        json={"action": "approve"},
        headers=headers["admin"],
    )
    assert review_res.status_code == 200
    reviewed = review_res.json()["contact"]
    assert reviewed["verification_status"] == "approved"
    assert reviewed["verified_by_admin"] == user_info["admin"]["full_name"]

    after_ag = client.get("/api/help-directory/contacts", params={"category": "Agronomist"}).json()
    matched = [c for c in after_ag if c["id"] == contact_id]
    assert len(matched) == 1
    assert matched[0]["verification_status"] == "approved"

    ov_after = client.get("/api/admin/overview", headers=headers["admin"]).json()
    assert all(c["id"] != contact_id for c in ov_after["pending_service_contacts"])


def test_admin_reject_keeps_pending_agronomist_out_of_public_directory(agronomist_env):
    client, headers, _ = agronomist_env
    apply_res = client.post(
        "/api/help-directory/contacts/apply",
        json={
            "name": "Rejected Agronomist Candidate",
            "category": "Agronomist",
            "phone": "+91 98450 99994",
            "location": "Belagavi",
            "qualification_or_reg": "Unverified-ID-00",
        },
        headers=headers["service"],
    )
    assert apply_res.status_code == 201
    contact_id = apply_res.json()["id"]

    reject_res = client.post(
        f"/api/admin/service-contacts/{contact_id}/review",
        json={"action": "reject"},
        headers=headers["admin"],
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["contact"]["verification_status"] == "rejected"

    public_ids = {c["id"] for c in client.get("/api/help-directory/contacts").json()}
    assert contact_id not in public_ids

    ov = client.get("/api/admin/overview", headers=headers["admin"]).json()
    assert all(c["id"] != contact_id for c in ov["pending_service_contacts"])


def test_alembic_migration_backfills_existing_service_contacts_to_approved(tmp_path, monkeypatch):
    db_path = tmp_path / "agronomist_migration_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    # Upgrade to the revision immediately prior to ServiceContact agronomist verification columns
    command.upgrade(cfg, "5a270d84bb08")

    eng = create_engine(db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO service_contacts (name, category, phone, location) "
                    "VALUES ('Legacy Service Contact', 'Electricians', '+91 98450 00001', 'Mandya')"
                )
            )
    finally:
        eng.dispose()

    command.upgrade(cfg, "head")
    command.check(cfg)

    eng = create_engine(db_url)
    try:
        with eng.connect() as conn:
            status_val = conn.execute(
                text("SELECT verification_status FROM service_contacts WHERE name = 'Legacy Service Contact'")
            ).scalar()
            assert status_val == "approved"
    finally:
        eng.dispose()
