"""
Tests verifying that GET /api/notifications and GET /api/notifications/unread-count
attach the logged-in farmer's active Dairy SNF & Yield Health Alert (dairy_snf_alert)
and reflect it in the unread badge count, while leaving normal-SNF farmers,
farmers with no pours, and non-farmer roles unaffected.
"""
import asyncio
from datetime import datetime
from pathlib import Path
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
import models  # noqa: E402
from main import app  # noqa: E402
from routers import auth, dairy  # noqa: E402


@pytest.fixture()
def notif_dairy_env(monkeypatch):
    """Isolated in-memory SQLite DB with farmer users, non-farmer user, and notifications."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        farmer_low = models.User(
            role="farmer",
            full_name="Low SNF Farmer",
            phone_number="+919800000101",
            pin_hash=database.hash_pin_salted("1111"),
            village_or_city="Honnali",
            linked_entity_id="DCS-501",
            is_verified=True,
        )
        farmer_normal = models.User(
            role="farmer",
            full_name="Normal SNF Farmer",
            phone_number="+919800000102",
            pin_hash=database.hash_pin_salted("2222"),
            village_or_city="Sagara",
            linked_entity_id="DCS-502",
            is_verified=True,
        )
        farmer_empty = models.User(
            role="farmer",
            full_name="No Pours Farmer",
            phone_number="+919800000103",
            pin_hash=database.hash_pin_salted("3333"),
            village_or_city="Mandya",
            linked_entity_id="DCS-503",
            is_verified=True,
        )
        amcs_op = models.User(
            role="amcs_operator",
            full_name="AMCS Operator",
            phone_number="+919800000104",
            pin_hash=database.hash_pin_salted("4444"),
            village_or_city="Honnali MPCS",
            linked_entity_id="DCS-KA-101",
            is_verified=True,
        )
        notif_unread = models.Notification(
            category="subsidies",
            title="Ksheera Dhare Dairy Subsidy",
            summary="Rs. 5/L dairy incentive",
            benefit_amount="Rs. 5/L",
            deadline_date="2026-12-31",
            scheme_code="ka-ksheera-dhare",
            state="Karnataka",
            is_read=False,
        )
        notif_read = models.Notification(
            category="insurance",
            title="Livestock Insurance Scheme",
            summary="Cattle insurance",
            benefit_amount="Up to Rs. 50,000",
            deadline_date="2026-12-31",
            scheme_code="ka-livestock-ins",
            state="Karnataka",
            is_read=True,
        )
        db.add_all([farmer_low, farmer_normal, farmer_empty, amcs_op, notif_unread, notif_read])

        # Consecutive low-SNF (< 8.5%) pours with yield drop for DCS-501
        low_pours = [
            ("2026-12-10", "AM", 12.0, 4.4, 8.7),
            ("2026-12-11", "AM", 11.5, 4.2, 8.3),
            ("2026-12-12", "AM", 10.5, 4.1, 8.2),
            ("2026-12-13", "AM", 9.6, 4.0, 8.1),
        ]
        for c_date, shift, litres, fat, snf in low_pours:
            db.add(
                models.DairyCollectionLog(
                    collection_date=c_date,
                    shift=shift,
                    farmer_id="DCS-501",
                    society_code="DCS-KA-101",
                    litres=litres,
                    fat_pct=fat,
                    snf_pct=snf,
                    base_rate=40.0,
                    state_incentive=5.0 if snf >= 8.5 else 0.0,
                    total_amount=round(litres * (45.0 if snf >= 8.5 else 40.0), 2),
                    is_locked=True,
                )
            )

        # Normal pours (SNF >= 8.5%) for DCS-502
        normal_pours = [
            ("2026-12-11", "AM", 12.0, 4.4, 8.6),
            ("2026-12-12", "AM", 12.0, 4.5, 8.5),
            ("2026-12-13", "AM", 12.0, 4.5, 8.7),
        ]
        for c_date, shift, litres, fat, snf in normal_pours:
            db.add(
                models.DairyCollectionLog(
                    collection_date=c_date,
                    shift=shift,
                    farmer_id="DCS-502",
                    society_code="DCS-KA-101",
                    litres=litres,
                    fat_pct=fat,
                    snf_pct=snf,
                    base_rate=42.0,
                    state_incentive=5.0,
                    total_amount=round(litres * 47.0, 2),
                    is_locked=True,
                )
            )

        db.commit()
        for obj in (farmer_low, farmer_normal, farmer_empty, amcs_op):
            db.refresh(obj)

        headers = {
            "farmer_low": {"Authorization": f"Bearer {auth.create_access_token(farmer_low)}"},
            "farmer_normal": {"Authorization": f"Bearer {auth.create_access_token(farmer_normal)}"},
            "farmer_empty": {"Authorization": f"Bearer {auth.create_access_token(farmer_empty)}"},
            "amcs": {"Authorization": f"Bearer {auth.create_access_token(amcs_op)}"},
        }
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(dairy, "engine", test_engine)
    monkeypatch.setattr(dairy, "_now_ist", lambda: datetime(2026, 12, 13, 18, 0))
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, headers
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_notifications_include_active_dairy_snf_alert_and_unread_count(notif_dairy_env):
    """
    Farmer with consecutive low-SNF pours (< 8.5%) receives dairy_snf_alert with active == True
    on GET /api/notifications and +1 on GET /api/notifications/unread-count.
    """
    client, headers = notif_dairy_env

    # 1. Main notifications list preserves existing fields and attaches dairy_snf_alert
    resp = client.get("/api/notifications", headers=headers["farmer_low"])
    assert resp.status_code == 200
    data = resp.json()

    assert data["total"] == 2
    assert len(data["notifications"]) == 2
    # 1 unread DB notification + 1 active dairy SNF alert = 2
    assert data["unread_count"] == 2

    alert = data["dairy_snf_alert"]
    assert alert is not None
    assert alert["active"] is True
    assert alert["severity"] == "critical"
    assert alert["consecutive_low_snf_days"] == 3
    assert alert["consecutive_low_snf_pours"] == 3
    assert alert["streak_avg_snf"] == 8.2
    assert alert["low_snf_pours"] == 3
    assert alert["missed_incentive"] == pytest.approx((11.5 + 10.5 + 9.6) * 5.0, abs=0.01)
    assert alert["yield_drop_detected"] is True
    assert alert["baseline_yield_litres"] == 12.0
    assert alert["latest_yield_litres"] == 9.6
    assert alert["yield_drop_pct"] == 20.0
    assert "3 continuous days" in alert["headline"]
    assert len(alert["health_checks"]) >= 3
    assert len(alert["nutrition_plan"]) == 4

    # 2. Header bell badge endpoint includes +1 for the active SNF alert
    badge_resp = client.get("/api/notifications/unread-count", headers=headers["farmer_low"])
    assert badge_resp.status_code == 200
    assert badge_resp.json()["unread_count"] == 2

    # 3. Even after marking all scheme notifications read, active SNF alert keeps unread_count == 1
    mark_resp = client.post("/api/notifications/mark-all-read", headers=headers["farmer_low"])
    assert mark_resp.status_code == 200
    badge_after = client.get("/api/notifications/unread-count", headers=headers["farmer_low"])
    assert badge_after.status_code == 200
    assert badge_after.json()["unread_count"] == 1


def test_notifications_normal_snf_no_pours_and_non_farmer(notif_dairy_env):
    """
    Normal pours (SNF >= 8.5%) -> dairy_snf_alert is inactive (active == False) and not counted in unread_count.
    Farmers with no pours and non-farmer roles -> dairy_snf_alert is None and not counted in unread_count.
    """
    client, headers = notif_dairy_env

    # Normal SNF farmer (DCS-502): 1 unread DB notification, inactive SNF alert -> unread_count == 1
    norm_resp = client.get("/api/notifications", headers=headers["farmer_normal"])
    assert norm_resp.status_code == 200
    norm_data = norm_resp.json()
    assert norm_data["unread_count"] == 1
    assert norm_data["dairy_snf_alert"] is not None
    assert norm_data["dairy_snf_alert"]["active"] is False
    assert norm_data["dairy_snf_alert"]["missed_incentive"] == 0.0
    assert norm_data["dairy_snf_alert"]["low_snf_pours"] == 0

    norm_badge = client.get("/api/notifications/unread-count", headers=headers["farmer_normal"])
    assert norm_badge.status_code == 200
    assert norm_badge.json()["unread_count"] == 1

    # Farmer with no milk pours (DCS-503): dairy_snf_alert is None, unread_count == 1
    empty_resp = client.get("/api/notifications", headers=headers["farmer_empty"])
    assert empty_resp.status_code == 200
    assert empty_resp.json()["dairy_snf_alert"] is None
    assert empty_resp.json()["unread_count"] == 1

    empty_badge = client.get("/api/notifications/unread-count", headers=headers["farmer_empty"])
    assert empty_badge.status_code == 200
    assert empty_badge.json()["unread_count"] == 1

    # Non-farmer role (amcs_operator): dairy_snf_alert is None, unread_count == 1
    amcs_resp = client.get("/api/notifications", headers=headers["amcs"])
    assert amcs_resp.status_code == 200
    assert amcs_resp.json()["dairy_snf_alert"] is None
    assert amcs_resp.json()["unread_count"] == 1

    amcs_badge = client.get("/api/notifications/unread-count", headers=headers["amcs"])
    assert amcs_badge.status_code == 200
    assert amcs_badge.json()["unread_count"] == 1


def _has_kannada_script(text: str) -> bool:
    return any("\u0c80" <= ch <= "\u0cff" for ch in (text or ""))


def test_notifications_dairy_snf_alert_kannada_localization_and_english_default(notif_dairy_env):
    """
    GET /api/notifications/?lang=kn returns Kannada script characters across headline,
    every health_checks item, and nutrient/supplements/dosage_hint in nutrition_plan,
    while GET /api/notifications/ (default) continues to return English.
    """
    client, headers = notif_dairy_env

    # Default (English)
    en_resp = client.get("/api/notifications/", headers=headers["farmer_low"])
    assert en_resp.status_code == 200
    en_alert = en_resp.json()["dairy_snf_alert"]
    assert en_alert is not None
    assert en_alert["active"] is True
    assert "3 continuous days" in en_alert["headline"]
    assert not _has_kannada_script(en_alert["headline"])
    assert all(not _has_kannada_script(c) for c in en_alert["health_checks"])
    assert all(
        not _has_kannada_script(item["nutrient"])
        and not _has_kannada_script(item["supplements"])
        and not _has_kannada_script(item["dosage_hint"])
        for item in en_alert["nutrition_plan"]
    )

    # Kannada (?lang=kn)
    kn_resp = client.get("/api/notifications/?lang=kn", headers=headers["farmer_low"])
    assert kn_resp.status_code == 200
    kn_alert = kn_resp.json()["dairy_snf_alert"]
    assert kn_alert is not None
    assert kn_alert["active"] is True
    assert _has_kannada_script(kn_alert["headline"])
    assert "8.5%" in kn_alert["headline"]
    assert "12.0 L -> 9.6 L" in kn_alert["headline"]

    assert len(kn_alert["health_checks"]) == 4
    for check in kn_alert["health_checks"]:
        assert _has_kannada_script(check)
    assert any("1962" in check for check in kn_alert["health_checks"])

    assert len(kn_alert["nutrition_plan"]) == 4
    for item in kn_alert["nutrition_plan"]:
        assert {"nutrient", "supplements", "dosage_hint"} <= set(item.keys())
        assert _has_kannada_script(item["nutrient"])
        assert _has_kannada_script(item["supplements"])
        assert _has_kannada_script(item["dosage_hint"])
    plan_supplements = " ".join(item["supplements"] for item in kn_alert["nutrition_plan"])
    assert "KMF Nandini" in plan_supplements
    assert "NDDB Samvriddhi" in plan_supplements
