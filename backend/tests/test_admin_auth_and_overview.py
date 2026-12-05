"""
Tests for Platform Admin authentication, env-var seeding, RBAC, and Admin Overview API.
Uses an isolated in-memory SQLite database so tests never mutate on-disk farm_advisor.db.
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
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
def admin_env(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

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
            yield client, TestingSessionLocal
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_admin_seed_and_login_by_id_email_and_phone(admin_env, monkeypatch):
    client, SessionMaker = admin_env
    monkeypatch.setenv("ADMIN_LOGIN_ID", "GOV-ADMIN-99")
    monkeypatch.setenv("ADMIN_PIN", "7890")
    monkeypatch.setenv("ADMIN_EMAIL", "gov-admin@farmadvisor.in")

    db = SessionMaker()
    try:
        seed_data.seed_users(db)
    finally:
        db.close()

    # Login using Admin ID
    res_id = client.post(
        "/api/auth/login",
        json={"role": "admin", "phone_number": "GOV-ADMIN-99", "pin": "7890"},
    )
    assert res_id.status_code == 200
    body = res_id.json()
    assert body["role"] == "admin"
    assert body["user"]["role"] == "admin"
    assert body["user"]["linked_entity_id"] == "GOV-ADMIN-99"
    decoded = auth.decode_access_token(body["access_token"])
    assert decoded["role"] == "admin"

    # Login using identifier field + email
    res_email = client.post(
        "/api/auth/login",
        json={"role": "admin", "identifier": "gov-admin@farmadvisor.in", "pin": "7890"},
    )
    assert res_email.status_code == 200
    assert res_email.json()["role"] == "admin"

    # Login using phone number
    res_phone = client.post(
        "/api/auth/login",
        json={"role": "admin", "phone_number": "+919900000001", "pin": "7890"},
    )
    assert res_phone.status_code == 200
    assert res_phone.json()["role"] == "admin"

    # Wrong PIN fails with 401
    res_bad = client.post(
        "/api/auth/login",
        json={"role": "admin", "phone_number": "GOV-ADMIN-99", "pin": "0000"},
    )
    assert res_bad.status_code == 401


def test_admin_cannot_self_register_and_overview_is_admin_only(admin_env):
    client, SessionMaker = admin_env
    db = SessionMaker()
    try:
        seed_data.seed_users(db)
    finally:
        db.close()

    # Public registration as admin must be rejected (422)
    reg_res = client.post(
        "/api/auth/register",
        json={
            "role": "admin",
            "full_name": "Rogue Admin",
            "phone_number": "+919911223344",
            "pin": "1234",
            "village_or_city": "Bengaluru",
        },
    )
    assert reg_res.status_code == 422

    # Unauthenticated request to /api/admin/overview -> 401
    assert client.get("/api/admin/overview").status_code == 401

    # Farmer token -> 403 on /api/admin/overview
    farmer_login = client.post(
        "/api/auth/login",
        json={"role": "farmer", "phone_number": "DCS-101", "pin": "1234"},
    )
    assert farmer_login.status_code == 200
    farmer_headers = {"Authorization": f"Bearer {farmer_login.json()['access_token']}"}
    assert client.get("/api/admin/overview", headers=farmer_headers).status_code == 403

    # Admin token -> 200 on /api/admin/overview + read-only portal inspection endpoints
    admin_login = client.post(
        "/api/auth/login",
        json={"role": "admin", "phone_number": "ADMIN-KA-01", "pin": "1234"},
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    ov = client.get("/api/admin/overview", headers=admin_headers)
    assert ov.status_code == 200
    data = ov.json()
    assert data["users"]["total"] >= 5
    assert data["users"]["by_role"]["admin"] == 1
    assert data["users"]["by_role"]["farmer"] >= 1
    assert "alerts" in data and "today_ist" in data["alerts"]
    assert "audit_logs" in data and "security_alerts" in data["audit_logs"]

    # Admin can inspect portal read endpoints
    assert client.get("/api/dairy/security-alerts", headers=admin_headers).status_code == 200
    assert client.get("/api/dairy/sms-logs", headers=admin_headers).status_code == 200
    assert client.get("/api/business-ledger", headers=admin_headers).status_code == 200
    assert client.get("/api/finance/ledger", headers=admin_headers).status_code == 200
