"""
Tests for Dairy Pour Health Advisory & Missed Government Incentive (Ksheera Dhare) engine,
Passbook API wiring, and single-line GSM-7 SMS outbox reminders & deduplication.
"""
import asyncio
from datetime import date, datetime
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

import config  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import dairy  # noqa: E402
from services.dairy_health_advisory import (  # noqa: E402
    KSHEERA_DHARE_RATE_PER_LITRE,
    MIN_INCENTIVE_SNF,
    analyze_dairy_health,
    compute_incentive_summary,
)


@pytest.fixture()
def dairy_env(monkeypatch):
    """Isolated in-memory SQLite DB with seeded dairy rates & members."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_dairy_module(db)
        seed_data.seed_dairy_members(db)
        member = (
            db.query(models.DairyMember)
            .filter(models.DairyMember.farmer_id == "DCS-101")
            .first()
        )
        if not member:
            db.add(
                models.DairyMember(
                    farmer_id="DCS-101",
                    user_id="default_farmer",
                    name="Ramesh Gowda",
                    phone_number="+919845011223",
                    village="Sagara",
                    cattle_count=3,
                )
            )
            db.commit()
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
    monkeypatch.setattr(config, "AMCS_API_KEY", "test-amcs-health-key")
    monkeypatch.setattr(dairy, "_now_ist", lambda: datetime(2026, 12, 13, 18, 0))
    monkeypatch.setenv("SMS_PROVIDER", "local")
    monkeypatch.setenv("FRONTEND_BASE_URL", "https://farm-advisor-2ni.pages.dev")
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_3day_warning_and_4day_critical_health_advisory(dairy_env):
    """
    1. 3-day continuous yield + SNF decline triggers 'warning';
       4-day decline triggers 'critical' with bypass protein & mineral recommendations.
    """
    client, SessionMaker = dairy_env

    pours_3d = [
        {"id": 1, "pour_date": "2026-12-10", "shift": "AM", "litres": 12.0, "fat_pct": 4.4, "snf_pct": 8.8},
        {"id": 2, "pour_date": "2026-12-10", "shift": "PM", "litres": 10.0, "fat_pct": 4.5, "snf_pct": 8.8},
        # Day 1 drop: 22.0 -> 20.0 L, 8.8 -> 8.7%
        {"id": 3, "pour_date": "2026-12-11", "shift": "AM", "litres": 11.0, "fat_pct": 4.3, "snf_pct": 8.7},
        {"id": 4, "pour_date": "2026-12-11", "shift": "PM", "litres": 9.0, "fat_pct": 4.4, "snf_pct": 8.7},
        # Day 2 drop: 20.0 -> 18.0 L, 8.7 -> 8.6%
        {"id": 5, "pour_date": "2026-12-12", "shift": "AM", "litres": 10.0, "fat_pct": 4.2, "snf_pct": 8.6},
        {"id": 6, "pour_date": "2026-12-12", "shift": "PM", "litres": 8.0, "fat_pct": 4.3, "snf_pct": 8.6},
        # Day 3 drop: 18.0 -> 16.0 L, 8.6 -> 8.5%
        {"id": 7, "pour_date": "2026-12-13", "shift": "AM", "litres": 9.0, "fat_pct": 4.1, "snf_pct": 8.5},
        {"id": 8, "pour_date": "2026-12-13", "shift": "PM", "litres": 7.0, "fat_pct": 4.2, "snf_pct": 8.5},
    ]

    warn_res = analyze_dairy_health(pours_3d)
    assert warn_res["has_health_alert"] is True
    assert warn_res["severity"] == "warning"
    assert warn_res["alert_type"] == "both_yield_and_snf"
    assert warn_res["yield_decline_days"] == 3
    assert warn_res["snf_decline_days"] == 3
    assert warn_res["partial_day_excluded"] is False

    # Day 4 drop: 16.0 -> 13.5 L, 8.5 -> 8.2% => critical
    pours_4d = pours_3d + [
        {"id": 9, "pour_date": "2026-12-14", "shift": "AM", "litres": 7.5, "fat_pct": 4.0, "snf_pct": 8.2},
        {"id": 10, "pour_date": "2026-12-14", "shift": "PM", "litres": 6.0, "fat_pct": 4.1, "snf_pct": 8.2},
    ]
    crit_res = analyze_dairy_health(pours_4d)
    assert crit_res["has_health_alert"] is True
    assert crit_res["severity"] == "critical"
    assert crit_res["alert_type"] == "both_yield_and_snf"
    assert crit_res["yield_decline_days"] == 4
    assert crit_res["snf_decline_days"] == 4

    supp_titles = " ".join(s["title"].lower() for s in crit_res["supplement_recommendations"])
    assert "bypass protein" in supp_titles
    assert "mineral mixture" in supp_titles
    assert "bypass fat" in supp_titles
    assert "rumen buffer" in supp_titles
    assert len(crit_res["suspected_causes"]) >= 3
    assert any("1962" in c["title"] for c in crit_res["immediate_checks"])
    assert crit_res["summary_en"] and crit_res["summary_kn"]

    # Also verify Passbook API wires health_advisory + incentive_summary end-to-end
    db = SessionMaker()
    try:
        for p in pours_4d:
            db.add(
                models.DairyCollectionLog(
                    collection_date=p["pour_date"],
                    shift=p["shift"],
                    farmer_id="DCS-301",
                    society_code="DCS-KA-101",
                    litres=p["litres"],
                    fat_pct=p["fat_pct"],
                    snf_pct=p["snf_pct"],
                    base_rate=42.0,
                    state_incentive=5.0,
                    total_amount=round(p["litres"] * 47.0, 2),
                    is_locked=True,
                )
            )
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/dairy/passbook/DCS-301")
    assert resp.status_code == 200
    body = resp.json()
    assert body["health_advisory"]["has_health_alert"] is True
    assert body["health_advisory"]["severity"] == "critical"
    assert body["health_advisory"]["yield_decline_days"] == 4
    assert "incentive_summary" in body


def test_partial_day_guard_prevents_false_yield_alert():
    """
    2. Partial current day (1 AM shift logged for a 2-shift/day member) does NOT
       trigger a false yield-decline alert, while still checking SNF & missed incentives.
    """
    pours = [
        # Baseline Day 0 (22L)
        {"id": 1, "pour_date": "2026-12-10", "shift": "AM", "litres": 12.0, "fat_pct": 4.4, "snf_pct": 8.7},
        {"id": 2, "pour_date": "2026-12-10", "shift": "PM", "litres": 10.0, "fat_pct": 4.5, "snf_pct": 8.7},
        # Day 1 (20L -> 1st drop)
        {"id": 3, "pour_date": "2026-12-11", "shift": "AM", "litres": 11.0, "fat_pct": 4.4, "snf_pct": 8.7},
        {"id": 4, "pour_date": "2026-12-11", "shift": "PM", "litres": 9.0, "fat_pct": 4.5, "snf_pct": 8.7},
        # Day 2 (18L -> 2nd drop)
        {"id": 5, "pour_date": "2026-12-12", "shift": "AM", "litres": 10.0, "fat_pct": 4.4, "snf_pct": 8.6},
        {"id": 6, "pour_date": "2026-12-12", "shift": "PM", "litres": 8.0, "fat_pct": 4.5, "snf_pct": 8.6},
        # Day 3 AM ONLY (10.5L morning only -> would look like 18L->10.5L crash without guard!)
        {"id": 7, "pour_date": "2026-12-13", "shift": "AM", "litres": 10.5, "fat_pct": 4.5, "snf_pct": 8.4},
    ]

    res = analyze_dairy_health(pours)
    assert res["partial_day_excluded"] is True
    assert res["partial_day_date"] == "2026-12-13"
    assert res["yield_decline_days"] == 2
    assert res["snf_decline_days"] == 2
    assert res["has_health_alert"] is False
    assert res["severity"] == "none"

    # Partial day IS still included in missed-incentive totals (10.5 L * Rs.5 = Rs.52.50)
    inc = compute_incentive_summary(pours, reference_date=date(2026, 12, 13))
    assert inc["current_month"]["low_snf_litres"] == 10.5
    assert inc["current_month"]["missed_incentive_rs"] == 52.5
    assert inc["current_month"]["low_snf_pour_ids"] == [7]


def test_missed_ksheera_dhare_incentive_math_and_passbook_annotations(dairy_env):
    """
    3. Missed Ksheera Dhare math: 2 pours with SNF < 8.5 (12.5 L + 10.0 L = 22.5 L)
       compute exactly Rs.112.50 missed incentive while SNF >= 8.5 pours count
       toward earned_incentive_rs, including Passbook row annotations.
    """
    client, SessionMaker = dairy_env
    assert KSHEERA_DHARE_RATE_PER_LITRE == 5.0
    assert MIN_INCENTIVE_SNF == 8.5

    db = SessionMaker()
    try:
        rows = [
            models.DairyCollectionLog(
                collection_date="2026-12-10",
                shift="AM",
                farmer_id="DCS-202",
                litres=15.0,
                fat_pct=4.4,
                snf_pct=8.6,
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=705.0,
                is_locked=True,
            ),
            models.DairyCollectionLog(
                collection_date="2026-12-11",
                shift="AM",
                farmer_id="DCS-202",
                litres=12.5,
                fat_pct=4.1,
                snf_pct=8.1,
                base_rate=40.0,
                state_incentive=0.0,
                total_amount=500.0,
                is_locked=True,
            ),
            models.DairyCollectionLog(
                collection_date="2026-12-12",
                shift="PM",
                farmer_id="DCS-202",
                litres=10.0,
                fat_pct=4.0,
                snf_pct=8.3,
                base_rate=40.0,
                state_incentive=0.0,
                total_amount=400.0,
                is_locked=True,
            ),
            models.DairyCollectionLog(
                collection_date="2026-12-13",
                shift="AM",
                farmer_id="DCS-202",
                litres=10.0,
                fat_pct=4.5,
                snf_pct=8.5,  # boundary: exact 8.5% IS eligible
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=470.0,
                is_locked=True,
            ),
        ]
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/dairy/passbook/DCS-202")
    assert resp.status_code == 200
    data = resp.json()

    inc = data["incentive_summary"]
    assert inc["threshold_snf_pct"] == 8.5
    assert inc["rate_per_litre_rs"] == 5.0
    for window_key in ("current_month", "last_30_days"):
        w = inc[window_key]
        assert w["eligible_litres"] == 25.0
        assert w["earned_incentive_rs"] == 125.0
        assert w["low_snf_litres"] == 22.5
        assert w["low_snf_pour_count"] == 2
        assert w["missed_incentive_rs"] == 112.5
        assert len(w["low_snf_pour_ids"]) == 2
        assert w["projected_monthly_missed_rs"] > 0

    # Verify per-pour annotations in Passbook pours list
    pours_by_date = {p["collection_date"]: p for p in data["pours"]}
    assert pours_by_date["2026-12-10"]["incentive_eligible"] is True
    assert pours_by_date["2026-12-10"]["missed_incentive_rs"] == 0.0
    assert pours_by_date["2026-12-11"]["incentive_eligible"] is False
    assert pours_by_date["2026-12-11"]["missed_incentive_rs"] == 62.5
    assert pours_by_date["2026-12-12"]["incentive_eligible"] is False
    assert pours_by_date["2026-12-12"]["missed_incentive_rs"] == 50.0
    assert pours_by_date["2026-12-13"]["incentive_eligible"] is True
    assert pours_by_date["2026-12-13"]["missed_incentive_rs"] == 0.0


def test_sms_outbox_missed_incentive_and_health_alert_deduplication(dairy_env):
    """
    4. SMS outbox appends missed-incentive text on SNF < 8.5 pour and deduplicates
       the health-decline SMS to once per member per calendar day (AM + PM).
    """
    client, SessionMaker = dairy_env

    # Seed 3 prior complete 2-shift days showing baseline -> 2 days of decline
    db = SessionMaker()
    try:
        prior_pours = [
            ("2026-12-10", "AM", 12.0, 4.4, 8.8),
            ("2026-12-10", "PM", 10.0, 4.5, 8.8),
            ("2026-12-11", "AM", 11.0, 4.3, 8.7),
            ("2026-12-11", "PM", 9.0, 4.4, 8.7),
            ("2026-12-12", "AM", 10.0, 4.2, 8.6),
            ("2026-12-12", "PM", 8.0, 4.3, 8.6),
        ]
        for c_date, shift, litres, fat, snf in prior_pours:
            db.add(
                models.DairyCollectionLog(
                    collection_date=c_date,
                    shift=shift,
                    farmer_id="DCS-101",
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
    finally:
        db.close()

    # Day 3 AM pour (SNF = 8.1 < 8.5, 12.5L => triggers SNF 3-day decline alert + Rs.62.50 missed incentive SMS)
    am_resp = client.post(
        "/api/dairy/collection-sync",
        json={
            "collection_date": "2026-12-13",
            "shift": "AM",
            "farmer_id": "DCS-101",
            "litres": 12.5,
            "fat_pct": 4.2,
            "snf_pct": 8.1,
        },
    )
    assert am_resp.status_code == 201
    am_data = am_resp.json()

    receipt_msg = am_data["sms_receipt"]["message_text"]
    assert "SNF 8.1%" in receipt_msg
    assert "Missed Rs.62.50" in receipt_msg
    assert "https://farm-advisor-2ni.pages.dev/dairy?tab=passbook" in receipt_msg
    assert "localhost" not in receipt_msg
    assert "\n" not in receipt_msg
    assert len(receipt_msg) <= 160

    health_sms = am_data["health_alert_sms_receipt"]
    assert health_sms is not None
    assert "HEALTH [DCS-101 2026-12-13]" in health_sms["message_text"]
    assert "Bypass Protein+Mineral" in health_sms["message_text"]
    assert "https://farm-advisor-2ni.pages.dev/dairy?tab=passbook" in health_sms["message_text"]
    assert "localhost" not in health_sms["message_text"]
    assert len(health_sms["message_text"]) <= 160
    assert am_data["health_alert_deduplicated"] is False

    # Day 3 PM pour via AMCS operator confirm (also low SNF 8.2 < 8.5, still has_health_alert=True)
    # Receipt SMS should include missed incentive, while Health SMS MUST be deduplicated for 2026-12-13!
    pm_resp = client.post(
        "/api/dairy/amcs-sync",
        headers={"X-AMCS-API-Key": "test-amcs-health-key"},
        json={
            "entries": [
                {
                    "society_code": "DCS-KA-101",
                    "farmer_id": "DCS-101",
                    "collection_date": "2026-12-13",
                    "shift": "PM",
                    "litres": 4.0,
                    "fat": 4.1,
                    "snf": 8.2,
                    "confirmed": True,
                }
            ]
        },
    )
    assert pm_resp.status_code == 201
    pm_entry = pm_resp.json()["results"][0]
    pm_receipt_msg = pm_entry["sms_receipt"]["message_text"]
    assert "Missed Rs.20.00" in pm_receipt_msg
    assert len(pm_receipt_msg) <= 160

    # Verify SMS outbox logs: 2 pour receipt SMS + exactly 1 health-decline SMS for DCS-101 on 2026-12-13
    db = SessionMaker()
    try:
        all_sms = db.query(models.SmsOutboxLog).order_by(models.SmsOutboxLog.id.asc()).all()
        health_rows = [s for s in all_sms if "HEALTH [DCS-101 2026-12-13]" in s.message_text]
        receipt_rows = [s for s in all_sms if "Missed Rs." in s.message_text]
        assert len(health_rows) == 1
        assert len(receipt_rows) == 2
    finally:
        db.close()
