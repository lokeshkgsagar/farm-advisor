"""
Sprint 1 Security, RBAC Enforcement, Multi-Tenant Scoping & Secrets/Cron Hardening tests.
Uses an isolated in-memory SQLite database so tests never mutate on-disk farm_advisor.db.
"""
import io
import sys
from datetime import datetime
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
from main import app  # noqa: E402
from routers import auth  # noqa: E402


@pytest.fixture()
def sec_env(monkeypatch):
    """Isolated in-memory SQLite DB with seeded users of all 4 roles + 2nd farmer for tenant isolation tests."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        farmer_a = models.User(
            role="farmer",
            full_name="Farmer Alpha",
            phone_number="+919800000001",
            pin_hash=database.hash_pin_salted("1111"),
            village_or_city="Honnali",
            linked_entity_id="DCS-201",
            is_verified=True,
        )
        farmer_b = models.User(
            role="farmer",
            full_name="Farmer Beta",
            phone_number="+919800000002",
            pin_hash=database.hash_pin_salted("2222"),
            village_or_city="Sagar",
            linked_entity_id="DCS-202",
            is_verified=True,
        )
        amcs_op = models.User(
            role="amcs_operator",
            full_name="AMCS Operator",
            phone_number="+919800000003",
            pin_hash=database.hash_pin_salted("3333"),
            village_or_city="Honnali MPCS",
            linked_entity_id="DCS-KA-101",
            is_verified=True,
        )
        agri_shop = models.User(
            role="agri_shop",
            full_name="Shop Owner",
            phone_number="+919800000004",
            pin_hash=database.hash_pin_salted("4444"),
            village_or_city="Hassan",
            linked_entity_id="SHOP-KA-01",
            is_verified=True,
        )
        service_pro = models.User(
            role="service_provider",
            full_name="Service Provider",
            phone_number="+919800000005",
            pin_hash=database.hash_pin_salted("5555"),
            village_or_city="Tumakuru",
            linked_entity_id="SRV-KA-01",
            is_verified=True,
        )
        notif = models.Notification(
            category="subsidies",
            title="Test Scheme",
            summary="Test summary",
            benefit_amount="Rs. 5,000",
            deadline_date="2026-12-31",
            scheme_code="test-scheme-1",
            state="Karnataka",
        )
        db.add_all([farmer_a, farmer_b, amcs_op, agri_shop, service_pro, notif])
        db.commit()
        for obj in (farmer_a, farmer_b, amcs_op, agri_shop, service_pro, notif):
            db.refresh(obj)

        users = {
            "farmer_a": farmer_a,
            "farmer_b": farmer_b,
            "amcs": amcs_op,
            "shop": agri_shop,
            "service": service_pro,
        }
        tokens = {k: auth.create_access_token(v) for k, v in users.items()}
        headers = {k: {"Authorization": f"Bearer {tok}"} for k, tok in tokens.items()}
        notif_id = notif.id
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
    monkeypatch.setattr(config, "AMCS_API_KEY", "test-amcs-bridge-secret-123")
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, users, headers, notif_id
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


# ---------------------------------------------------------------------------
# 1. Authentication (401) & RBAC (403) across sensitive endpoints
# ---------------------------------------------------------------------------

def test_rbac_dairy_sensitive_endpoints(sec_env):
    client, SessionMaker, _, headers, _ = sec_env
    bad_headers = {"Authorization": "Bearer invalid.jwt.token"}

    # Seed a locked pour for PATCH test
    db = SessionMaker()
    try:
        pour = models.DairyCollectionLog(
            collection_date="2026-12-01",
            shift="AM",
            farmer_id="DCS-201",
            litres=10.0,
            fat_pct=4.2,
            snf_pct=8.5,
            base_rate=42.0,
            state_incentive=5.0,
            total_amount=470.0,
            is_locked=True,
        )
        db.add(pour)
        db.commit()
        db.refresh(pour)
        pour_id = pour.id
    finally:
        db.close()

    csv_bytes = b"farmer_id,shift,litres,fat,snf\nDCS-201,AM,12.0,4.5,8.6\n"

    # POST /api/dairy/amcs-csv
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}).status_code == 401
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}, headers=bad_headers).status_code == 401
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}, headers={"X-AMCS-API-Key": "wrong"}).status_code == 401
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}, headers=headers["farmer_a"]).status_code == 403
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}, headers=headers["amcs"]).status_code == 201
    assert client.post("/api/dairy/amcs-csv", files={"file": ("pours.csv", io.BytesIO(csv_bytes), "text/csv")}, headers={"X-AMCS-API-Key": "test-amcs-bridge-secret-123"}).status_code == 201

    # PATCH /api/dairy/pours/{pour_id}
    assert client.patch(f"/api/dairy/pours/{pour_id}", json={"litres": 20.0}).status_code == 401
    assert client.patch(f"/api/dairy/pours/{pour_id}", json={"litres": 20.0}, headers=bad_headers).status_code == 401
    assert client.patch(f"/api/dairy/pours/{pour_id}", json={"litres": 20.0}, headers=headers["farmer_a"]).status_code == 403
    # AMCS operator passes auth check and hits immutable IoT guard (403 with TAMPER_ATTEMPT detail)
    amcs_patch = client.patch(f"/api/dairy/pours/{pour_id}", json={"litres": 20.0}, headers=headers["amcs"])
    assert amcs_patch.status_code == 403
    assert "immutable" in amcs_patch.json()["detail"].lower()

    # GET /api/dairy/security-alerts & GET /api/dairy/sms-logs
    for path in ("/api/dairy/security-alerts", "/api/dairy/sms-logs"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=bad_headers).status_code == 401
        assert client.get(path, headers=headers["farmer_a"]).status_code == 403
        assert client.get(path, headers=headers["shop"]).status_code == 403
        assert client.get(path, headers=headers["amcs"]).status_code == 200

    # POST /api/dairy/settle-month-to-finance
    assert client.post("/api/dairy/settle-month-to-finance").status_code == 401
    assert client.post("/api/dairy/settle-month-to-finance", headers=bad_headers).status_code == 401
    assert client.post("/api/dairy/settle-month-to-finance", headers=headers["shop"]).status_code == 403
    assert client.post("/api/dairy/settle-month-to-finance", headers=headers["service"]).status_code == 403
    assert client.post("/api/dairy/settle-month-to-finance", headers=headers["farmer_a"]).status_code == 200


def test_rbac_business_ledger_and_profile_endpoints(sec_env):
    client, _, _, headers, _ = sec_env
    bad_headers = {"Authorization": "Bearer invalid.jwt.token"}

    biz_payload = {
        "business_role": "shop_owner",
        "business_name": "Shop Owner",
        "district": "Hassan",
        "entry_date": "2026-12-01",
        "item_or_service_name": "Sprayer 16L",
        "quantity_or_units": 2,
        "revenue_amount": 4000,
        "expense_cost": 3000,
    }

    # GET & POST /api/business-ledger
    assert client.get("/api/business-ledger").status_code == 401
    assert client.get("/api/business-ledger", headers=headers["farmer_a"]).status_code == 403
    assert client.post("/api/business-ledger", json=biz_payload).status_code == 401
    assert client.post("/api/business-ledger", json=biz_payload, headers=bad_headers).status_code == 401
    assert client.post("/api/business-ledger", json=biz_payload, headers=headers["farmer_a"]).status_code == 403
    assert client.post("/api/business-ledger", json=biz_payload, headers=headers["amcs"]).status_code == 403

    created_shop = client.post("/api/business-ledger", json=biz_payload, headers=headers["shop"])
    assert created_shop.status_code == 201
    entry_id = created_shop.json()["entry"]["id"]

    assert client.get("/api/business-ledger", headers=headers["shop"]).status_code == 200
    assert client.delete(f"/api/business-ledger/{entry_id}").status_code == 401
    assert client.delete(f"/api/business-ledger/{entry_id}", headers=headers["farmer_a"]).status_code == 403
    assert client.delete(f"/api/business-ledger/{entry_id}", headers=headers["shop"]).status_code == 200

    # POST /api/profile/land & GET /api/profile/land
    land_payload = {"rtc_ownership_type": "sole_owner", "land_acres": 2.0, "land_guntas": 0.0}
    assert client.post("/api/profile/land", json=land_payload).status_code == 401
    assert client.post("/api/profile/land", json=land_payload, headers=bad_headers).status_code == 401
    assert client.post("/api/profile/land", json=land_payload, headers=headers["amcs"]).status_code == 403
    assert client.post("/api/profile/land", json=land_payload, headers=headers["shop"]).status_code == 403
    assert client.post("/api/profile/land", json=land_payload, headers=headers["farmer_a"]).status_code == 200
    # Farmer A cannot write Farmer B's profile
    assert client.post("/api/profile/land", json={**land_payload, "user_id": "DCS-202"}, headers=headers["farmer_a"]).status_code == 403
    assert client.get("/api/profile/land", params={"user_id": "DCS-202"}, headers=headers["farmer_a"]).status_code == 403

    # DELETE /api/finance/ledger/{id}
    assert client.delete("/api/finance/ledger/1").status_code == 401
    assert client.delete("/api/finance/ledger/1", headers=headers["shop"]).status_code == 403


# ---------------------------------------------------------------------------
# 2. Multi-Tenant Per-User Scoping Isolation
# ---------------------------------------------------------------------------

def test_multi_tenant_scoping_isolation(sec_env):
    client, SessionMaker, users, headers, notif_id = sec_env

    # A. FarmLedgerEntry isolation
    res_a = client.post(
        "/api/finance/ledger",
        json={
            "entry_date": "2026-12-01",
            "crop_tag": "Paddy",
            "entry_type": "expense",
            "category": "cultivation",
            "description": "Farmer A private seeds",
            "amount": 5000.0,
        },
        headers=headers["farmer_a"],
    )
    assert res_a.status_code == 200
    a_entry_id = res_a.json()["entry_id"]

    ledger_b = client.get("/api/finance/ledger", headers=headers["farmer_b"])
    assert ledger_b.status_code == 200
    assert ledger_b.json()["entries"] == []
    assert ledger_b.json()["balance_sheet"]["total_cultivation_cost"] == 0.0

    # Farmer B cannot delete Farmer A's entry
    del_b = client.delete(f"/api/finance/ledger/{a_entry_id}", headers=headers["farmer_b"])
    assert del_b.status_code == 404

    # B. UserLoan isolation
    loan_a = client.post(
        "/api/finance/wealth/loans",
        json={
            "pan": "ABCDE1234F",
            "lender_name": "Alpha Bank",
            "loan_type": "KCC",
            "principal_amount": 50000.0,
            "interest_rate_annual": 4.0,
            "next_due_date": "2027-01-15",
        },
        headers=headers["farmer_a"],
    )
    assert loan_a.status_code == 200
    loan_a_id = loan_a.json()["loan"]["id"]

    # Farmer B checking same PAN only sees their own loans (seeded for Farmer B), never Alpha Bank
    loans_b = client.post("/api/finance/wealth/pan-loans", json={"pan": "ABCDE1234F"}, headers=headers["farmer_b"])
    assert loans_b.status_code == 200
    assert all(l["id"] != loan_a_id and l["lender_name"] != "Alpha Bank" for l in loans_b.json()["loans"])

    # Farmer B cannot close Farmer A's loan
    close_b = client.patch(f"/api/finance/wealth/loans/{loan_a_id}/close", headers=headers["farmer_b"])
    assert close_b.status_code == 404

    # C. WealthPlanProfile isolation
    alloc_a = client.post(
        "/api/finance/wealth/allocate",
        json={"net_profit": 900000.0, "household_reserve": 100000.0},
        headers=headers["farmer_a"],
    )
    assert alloc_a.status_code == 200
    assert alloc_a.json()["investable_surplus"] == 800000.0

    # Farmer B has no wealth profile yet -> invest-plan falls back to 0.0, not Farmer A's 800000
    plan_b = client.post(
        "/api/finance/wealth/invest-plan",
        json={"risk_profile": "moderate", "commitments": []},
        headers=headers["farmer_b"],
    )
    assert plan_b.status_code == 200
    assert plan_b.json()["annual_investment_budget"] == 0.0

    # D. NotificationChecklistProgress isolation
    tog_a = client.post(
        f"/api/notifications/{notif_id}/checklist/aadhaar",
        json={"is_completed": True},
        headers=headers["farmer_a"],
    )
    assert tog_a.status_code == 200
    assert tog_a.json()["is_completed"] is True

    notif_b = client.get("/api/notifications", headers=headers["farmer_b"])
    assert notif_b.status_code == 200
    b_item = next(c for c in notif_b.json()["notifications"][0]["checklist"] if c["doc_key"] == "aadhaar")
    assert b_item["is_completed"] is False

    # E. Dairy month settlement isolation
    db = SessionMaker()
    try:
        db.add_all([
            models.DairyCollectionLog(
                collection_date="2026-12-02",
                shift="AM",
                farmer_id="DCS-201",
                litres=10.0,
                fat_pct=4.5,
                snf_pct=8.5,
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=470.0,
                settled_to_finance=False,
            ),
            models.DairyCollectionLog(
                collection_date="2026-12-02",
                shift="AM",
                farmer_id="DCS-202",
                litres=20.0,
                fat_pct=4.5,
                snf_pct=8.5,
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=940.0,
                settled_to_finance=False,
            ),
        ])
        db.commit()
    finally:
        db.close()

    settle_a = client.post("/api/dairy/settle-month-to-finance", headers=headers["farmer_a"])
    assert settle_a.status_code == 200
    assert settle_a.json()["settled"] is True
    assert len(settle_a.json()["created_entries"]) == 1
    assert settle_a.json()["created_entries"][0]["total_amount"] == 470.0

    # Farmer B still has their own unsettled 940.0 pour and sees only their own ledger entries
    ledger_a_after = client.get("/api/finance/ledger", headers=headers["farmer_a"]).json()
    assert any(e["amount"] == 470.0 for e in ledger_a_after["entries"])
    assert not any(e["amount"] == 940.0 for e in ledger_a_after["entries"])


# ---------------------------------------------------------------------------
# 3. OTP Preview Suppression, Rate Limiting, Secrets & Cron Auth
# ---------------------------------------------------------------------------

def test_otp_preview_suppressed_outside_local_dev(sec_env, monkeypatch):
    client, _, _, _, _ = sec_env

    # Local dev -> local_preview_otp returned
    r_dev = client.post("/api/auth/request-otp", json={"role": "farmer", "phone_number": "+919811112222"})
    assert r_dev.status_code == 200
    assert "local_preview_otp" in r_dev.json()

    # Production -> local_preview_otp suppressed
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "DEBUG", False)
    r_prod = client.post("/api/auth/request-otp", json={"role": "farmer", "phone_number": "+919811113333"})
    assert r_prod.status_code == 200
    assert "local_preview_otp" not in r_prod.json()


def test_otp_rate_limiting_and_pin_lockout(sec_env, monkeypatch):
    client, _, _, _, _ = sec_env
    monkeypatch.setattr(config, "OTP_RATE_LIMIT_MAX", 3)
    monkeypatch.setattr(config, "PIN_MAX_FAILED_ATTEMPTS", 3)

    # 3 OTP requests succeed; 4th returns 429
    for _ in range(3):
        r = client.post("/api/auth/request-otp", json={"role": "farmer", "phone_number": "+919800000001"})
        assert r.status_code == 200
    r_limited = client.post("/api/auth/request-otp", json={"role": "farmer", "phone_number": "+919800000001"})
    assert r_limited.status_code == 429
    assert "Retry-After" in r_limited.headers

    # Wrong PIN attempts trigger lockout (401 -> 401 -> 429 -> 429 even with correct PIN)
    r1 = client.post("/api/auth/login", json={"role": "farmer", "phone_number": "+919800000001", "pin": "9999"})
    r2 = client.post("/api/auth/login", json={"role": "farmer", "phone_number": "+919800000001", "pin": "9999"})
    r3 = client.post("/api/auth/login", json={"role": "farmer", "phone_number": "+919800000001", "pin": "9999"})
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 429

    # Subsequent login even with correct PIN stays locked until window expires
    r_locked = client.post("/api/auth/login", json={"role": "farmer", "phone_number": "+919800000001", "pin": "1111"})
    assert r_locked.status_code == 429


def test_production_secrets_validation_fails_fast(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "JWT_SECRET", config._DEFAULT_JWT_SECRET_FALLBACK)
    monkeypatch.setattr(config, "AMCS_API_KEY", "strong-explicit-amcs-key-2026")
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        config.validate_security_config()

    monkeypatch.setattr(config, "JWT_SECRET", "strong-explicit-jwt-secret-key-2026")
    monkeypatch.setattr(config, "AMCS_API_KEY", config._DEFAULT_AMCS_KEY_FALLBACK)
    with pytest.raises(RuntimeError, match="AMCS_API_KEY"):
        config.validate_security_config()

    monkeypatch.setattr(config, "AMCS_API_KEY", "strong-explicit-amcs-key-2026")
    config.validate_security_config()  # passes with explicit strong secrets


def test_cron_secret_required_on_dispatch_daily(sec_env, monkeypatch):
    client, _, _, _, _ = sec_env

    # When CRON_SECRET is unset -> fail closed (503)
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.setattr(config, "CRON_SECRET", "")
    r_unset = client.post("/api/alerts/dispatch-daily", json={"target_date": "2026-12-02", "dry_run": True})
    assert r_unset.status_code == 503

    # When CRON_SECRET is set -> supports X-Cron-Secret, Authorization: Bearer, and cron_secret query
    monkeypatch.setattr(config, "CRON_SECRET", "prod-cron-secret-9am")
    assert client.post("/api/alerts/dispatch-daily", json={"target_date": "2026-12-02", "dry_run": True}).status_code == 403
    assert client.post("/api/alerts/dispatch-daily", headers={"X-Cron-Secret": "wrong"}, json={"target_date": "2026-12-02", "dry_run": True}).status_code == 403

    assert client.post("/api/alerts/dispatch-daily", headers={"X-Cron-Secret": "prod-cron-secret-9am"}, json={"target_date": "2026-12-02", "dry_run": True}).status_code == 200
    assert client.post("/api/alerts/dispatch-daily", headers={"Authorization": "Bearer prod-cron-secret-9am"}, json={"target_date": "2026-12-02", "dry_run": True}).status_code == 200
    assert client.post("/api/alerts/dispatch-daily?cron_secret=prod-cron-secret-9am", json={"target_date": "2026-12-02", "dry_run": True}).status_code == 200

    # /health remains unaffected
    assert client.get("/health").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
