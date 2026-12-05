"""
Tests for Cow & Vet Doctors directory RBAC, pending application queue,
admin approval/rejection workflow, and Alembic migration default backfill.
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
def vet_env(monkeypatch):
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
        seed_data.seed_vet_doctors(db)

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


def test_farmer_and_non_admin_cannot_directly_create_vet_doctor(vet_env):
    client, headers, _ = vet_env
    payload = {
        "name": "Unverified Farmer Entry",
        "doctor_type": "Local Cow Doctor",
        "specialization": "General First Aid",
        "phone": "+91 98450 11111",
        "location": "Mandya",
        "availability": "9 AM - 6 PM",
        "emergency_available": False,
    }

    # Unauthenticated request must fail with 401
    assert client.post("/api/dairy/doctors", json=payload).status_code == 401

    # Farmer, AMCS operator, Agri-shop, and Service Provider cannot bypass admin approval
    for role in ("farmer", "amcs", "shop", "service"):
        res = client.post("/api/dairy/doctors", json=payload, headers=headers[role])
        assert res.status_code == 403, f"Expected 403 for role={role}, got {res.status_code}"

    # Alias route on /api/help-directory/vet-doctors is equally locked
    assert client.post("/api/help-directory/vet-doctors", json=payload, headers=headers["farmer"]).status_code == 403


def test_admin_can_create_verified_doctor_directly(vet_env):
    client, headers, user_info = vet_env
    payload = {
        "name": "Dr. Ananya Rao (BVSc)",
        "doctor_type": "Veterinary Doctor",
        "specialization": "Mastitis & Emergency Obstetrics",
        "phone": "+91 98450 22222",
        "location": "Tumakuru",
        "availability": "24/7 On-Call",
        "registration_number": "KVC-2026-4091",
        "emergency_available": True,
    }
    res = client.post("/api/dairy/doctors", json=payload, headers=headers["admin"])
    assert res.status_code == 201
    body = res.json()
    assert body["verification_status"] == "approved"
    assert body["registration_number"] == "KVC-2026-4091"
    assert body["verified_by_admin"] == user_info["admin"]["full_name"]

    public_res = client.get("/api/dairy/doctors")
    assert public_res.status_code == 200
    names = {doc["name"] for doc in public_res.json()}
    assert "Dr. Ananya Rao (BVSc)" in names


def test_pending_vet_doctors_hidden_until_approved_by_admin(vet_env):
    client, headers, user_info = vet_env

    # Farmers cannot submit via the service_provider application endpoint
    res_farmer_apply = client.post(
        "/api/help-directory/vet-doctors/apply",
        json={
            "name": "Rogue Farmer Vet",
            "doctor_type": "Local Cow Doctor",
            "phone": "+91 98450 33333",
            "location": "Hassan",
        },
        headers=headers["farmer"],
    )
    assert res_farmer_apply.status_code == 403

    # Veterinary Doctor applications require a registration_number
    res_missing_reg = client.post(
        "/api/help-directory/vet-doctors/apply",
        json={
            "name": "Dr. Missing Reg",
            "doctor_type": "Veterinary Doctor",
            "phone": "+91 98450 44444",
            "location": "Hassan",
        },
        headers=headers["service"],
    )
    assert res_missing_reg.status_code == 422

    # Valid service_provider application enters pending state
    apply_res = client.post(
        "/api/help-directory/vet-doctors/apply",
        json={
            "name": "Dr. Vikram Hegde (MVSc)",
            "doctor_type": "Veterinary Doctor",
            "specialization": "Rumen Surgery & Reproductive Care",
            "phone": "+91 98450 55555",
            "location": "Shivamogga",
            "availability": "8 AM - 8 PM",
            "registration_number": "KVC-2026-8821",
            "emergency_available": True,
        },
        headers=headers["service"],
    )
    assert apply_res.status_code == 201
    created = apply_res.json()
    assert created["verification_status"] == "pending"
    assert created["submitted_by_user_id"] == user_info["service"]["id"]
    assert created["verified_by_admin"] is None
    doc_id = created["id"]

    # Public farmer directory must NOT expose pending doctors
    before_names = {d["name"] for d in client.get("/api/dairy/doctors").json()}
    assert "Dr. Vikram Hegde (MVSc)" not in before_names

    # Admin overview lists the pending application
    ov_before = client.get("/api/admin/overview", headers=headers["admin"])
    assert ov_before.status_code == 200
    pending_list = ov_before.json()["pending_vet_doctors"]
    assert any(d["id"] == doc_id and d["registration_number"] == "KVC-2026-8821" for d in pending_list)

    # Non-admin cannot approve
    assert (
        client.post(
            f"/api/admin/vet-doctors/{doc_id}/review",
            json={"action": "approve"},
            headers=headers["farmer"],
        ).status_code
        == 403
    )

    # Admin approves -> immediately visible in public farmer directory & removed from pending queue
    review_res = client.post(
        f"/api/admin/vet-doctors/{doc_id}/review",
        json={"action": "approve"},
        headers=headers["admin"],
    )
    assert review_res.status_code == 200
    reviewed = review_res.json()["doctor"]
    assert reviewed["verification_status"] == "approved"
    assert reviewed["verified_by_admin"] == user_info["admin"]["full_name"]

    after_docs = client.get("/api/dairy/doctors").json()
    matched = [d for d in after_docs if d["id"] == doc_id]
    assert len(matched) == 1
    assert matched[0]["verification_status"] == "approved"
    assert matched[0]["registration_number"] == "KVC-2026-8821"

    ov_after = client.get("/api/admin/overview", headers=headers["admin"]).json()
    assert all(d["id"] != doc_id for d in ov_after["pending_vet_doctors"])


def test_admin_reject_keeps_pending_doctor_out_of_public_directory(vet_env):
    client, headers, _ = vet_env
    apply_res = client.post(
        "/api/help-directory/vet-doctors/apply",
        json={
            "name": "Unverified Paravet Candidate",
            "doctor_type": "Local Cow Doctor",
            "phone": "+91 98450 66666",
            "location": "Belagavi",
        },
        headers=headers["service"],
    )
    assert apply_res.status_code == 201
    doc_id = apply_res.json()["id"]

    reject_res = client.post(
        f"/api/admin/vet-doctors/{doc_id}/review",
        json={"action": "reject"},
        headers=headers["admin"],
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["doctor"]["verification_status"] == "rejected"

    public_ids = {d["id"] for d in client.get("/api/dairy/doctors").json()}
    assert doc_id not in public_ids

    ov = client.get("/api/admin/overview", headers=headers["admin"]).json()
    assert all(d["id"] != doc_id for d in ov["pending_vet_doctors"])


def test_alembic_migration_backfills_existing_vet_doctors_to_approved(tmp_path, monkeypatch):
    db_path = tmp_path / "vet_migration_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    # Upgrade to the revision immediately prior to VetDoctor verification columns
    command.upgrade(cfg, "9e4b2c71a8d3")

    eng = create_engine(db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO vet_doctors (name, doctor_type, phone, location, emergency_available) "
                    "VALUES ('Seeded Vet', 'Veterinary Doctor', '1962', 'Bengaluru', 1)"
                )
            )
    finally:
        eng.dispose()

    # Upgrade to head and ensure existing row receives verification_status='approved'
    command.upgrade(cfg, "head")
    command.check(cfg)

    eng = create_engine(db_url)
    try:
        with eng.connect() as conn:
            status_val = conn.execute(
                text("SELECT verification_status FROM vet_doctors WHERE name = 'Seeded Vet'")
            ).scalar()
            assert status_val == "approved"
    finally:
        eng.dispose()
