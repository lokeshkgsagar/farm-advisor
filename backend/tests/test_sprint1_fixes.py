"""
Sprint 1 Production Fixes Verification Suite.
Covers:
1. Markets: unified percentile source, ordinal formatting (92nd, 11th-13th),
   strict advisory gating (>=70 / 40..69 / <40), staleness detection (>7d), and variety-scoped 15d spreads.
2. Schemes: idempotent Alembic deduplication + unique constraint, live IST expiry ("Closed" vs "Closing Soon"),
   and ka-ganga-kalyana badge consistency.
3. Dairy & AMCS: FRONTEND_BASE_URL env URL in SMS templates, Karnataka Cow SNF 8.5% board fix,
   and IST calendar-month MTD passbook SQL aggregation.
4. Cattle Market: default state scoping (filtering out Ludhiana, Punjab) and include_all_india toggle.
5. Finances & Demo Controls: SGB replaced with Gold ETFs / Gold MF SIPs + PPF/NSC/SSY,
   ENABLE_DEMO_CONTROLS exposed via /api/config & /api/health, and HTTP 403 guard for non-admins.
"""
import asyncio
from datetime import date, datetime, timedelta
import json
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from alembic import command
from alembic.config import Config
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import database  # noqa: E402
import eligibility_engine  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from database import hash_pin_salted, utc_now  # noqa: E402
from main import app  # noqa: E402
from routers import auth, dairy  # noqa: E402
from services import agmarknet  # noqa: E402


@pytest.fixture()
def sprint1_env(monkeypatch, tmp_path):
    """Isolated in-memory SQLite DB with seeded users, commodities, dairy rates, cattle, and schemes."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        farmer = models.User(
            role="farmer",
            full_name="Ramesh Gowda",
            phone_number="+919845011223",
            pin_hash=hash_pin_salted("1234"),
            linked_entity_id="DCS-101",
            is_verified=True,
        )
        amcs_op = models.User(
            role="amcs_operator",
            full_name="Suresh Naik",
            phone_number="+919845099887",
            pin_hash=hash_pin_salted("1234"),
            linked_entity_id="DCS-KA-101",
            is_verified=True,
        )
        admin = models.User(
            role="admin",
            full_name="Platform Admin",
            phone_number="+919900000001",
            pin_hash=hash_pin_salted("1234"),
            linked_entity_id="ADMIN-KA-01",
            is_verified=True,
        )
        areca = models.Commodity(
            name="Areca Nut",
            category="oilseeds_plantation",
            unit="quintal",
            current_price=50000.0,
            previous_price=49500.0,
            min_price=48000.0,
            max_price=52000.0,
            market="Sagar APMC",
            state="Karnataka",
        )
        db.add_all([farmer, amcs_op, admin, areca])
        db.commit()
        for obj in (farmer, amcs_op, admin, areca):
            db.refresh(obj)

        seed_data.seed_dairy_module(db)
        seed_data.seed_dairy_members(db)
        seed_data.seed_notifications(db)
        seed_data.seed_cattle_listings(db)
        dairy._ensure_multi_state_cattle(db)

        headers = {
            "farmer": {"Authorization": f"Bearer {auth.create_access_token(farmer)}"},
            "amcs": {"Authorization": f"Bearer {auth.create_access_token(amcs_op)}"},
            "admin": {"Authorization": f"Bearer {auth.create_access_token(admin)}"},
        }
        areca_id = areca.id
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
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    monkeypatch.setattr(config, "AMCS_API_KEY", "test-amcs-sprint1-secret")
    monkeypatch.setattr(config, "ENABLE_DEMO_CONTROLS", False)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, headers, areca_id, tmp_path
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


# ---------------------------------------------------------------------------
# 1. MARKETS — PERCENTILES, ORDINALS, GATING, STALENESS & VARIETY SPREADS
# ---------------------------------------------------------------------------

def test_ordinal_formatter_handles_teens_and_92nd():
    cases = {
        1: "1st",
        2: "2nd",
        3: "3rd",
        4: "4th",
        11: "11th",
        12: "12th",
        13: "13th",
        21: "21st",
        22: "22nd",
        23: "23rd",
        92: "92nd",
        100: "100th",
    }
    for val, expected in cases.items():
        assert agmarknet.format_ordinal(val) == expected
    assert "92th" not in agmarknet.format_ordinal(92.0)


def test_markets_unified_percentile_gating_staleness_and_variety_spreads(sprint1_env, monkeypatch):
    client, SessionMaker, _, _, tmp_path = sprint1_env

    # Write a minimal forecast artifact whose commodity-wide quantiles differ sharply
    # from the variety series so any commodity-wide fallback leak is caught immediately.
    forecast_artifact = {
        "commodities": {
            "Areca Nut": {
                "months_count": 36,
                "first_month": "2023-01",
                "latest_month": "2025-12",
                "peak_months": ["May", "Jun", "Jul"],
                "trough_months": ["Nov", "Dec", "Jan"],
                "default_projections_pct": {"15d": 1.2, "30d": 2.4, "90d": 4.5},
                "historical_stats": {
                    "quantiles": {"0.0": 20000.0, "50.0": 35000.0, "100.0": 40000.0}
                },
                "metrics": {"horizon_30d": {"mape_pct": 5.0}, "horizon_90d": {"mape_pct": 7.0}},
                "models": {},
            }
        },
        "by_state": {},
        "varieties": {
            "Areca Nut": {
                "Rashi": {
                    "variety": "Rashi",
                    "months_count": 36,
                    "first_month": "2023-01",
                    "latest_month": "2025-12",
                    "peak_months": ["May", "Jun"],
                    "trough_months": ["Nov", "Dec"],
                    "default_projections_pct": {"15d": 1.0, "30d": 2.0, "90d": 4.0},
                    "historical_stats": {
                        "quantiles": {"0.0": 60000.0, "50.0": 70000.0, "100.0": 80000.0}
                    },
                    "metrics": {"horizon_30d": {"mape_pct": 4.5}, "horizon_90d": {"mape_pct": 6.5}},
                    "models": {},
                }
            }
        },
    }
    fc_path = tmp_path / "trained_price_forecasts.json"
    fc_path.write_text(json.dumps(forecast_artifact), encoding="utf-8")
    monkeypatch.setattr(agmarknet, "FORECAST_ARTIFACT_PATH", fc_path)
    agmarknet.load_trained_price_forecasts(path=fc_path, force_reload=True)

    # Seed 25 daily points for Sagar APMC + Rashi Idi where latest is rank 23/25 = 92nd percentile
    # Also seed Sippegotu at ~14,000 in Sagar APMC to verify cross-variety spreads don't leak.
    db = SessionMaker()
    try:
        rows = []
        base_d = date(2026, 4, 20)
        # 25 points: values 40000..42400 step 100, except last point = 42200 (23 of 25 <= 42200 -> 92.0%)
        prices = [40000.0 + i * 100.0 for i in range(25)]
        prices[-1], prices[-3] = 42200.0, 42400.0  # latest = 42200 -> 23/25 = 92.0%
        for idx, modal_p in enumerate(prices):
            d = base_d + timedelta(days=idx)
            rows.append(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Rashi Idi",
                    market_name="Sagar APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=modal_p,
                    min_price_inr=modal_p - 800.0,
                    max_price_inr=modal_p + 800.0,
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )
        # Disjoint low-value variety Sippegotu in the same Sagar APMC
        for idx in range(5):
            d = base_d + timedelta(days=20 + idx)
            rows.append(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Sippegotu",
                    market_name="Sagar APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=14000.0 + idx * 100.0,
                    min_price_inr=12500.0,
                    max_price_inr=15200.0,
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    # Anchor IST today to 2026-12-13 so May 14, 2026 data is stale (213 days old > 7)
    monkeypatch.setattr(agmarknet, "get_ist_today", lambda: date(2026, 12, 13))

    r_92 = client.get(
        "/api/markets/mandi-variety-analytics",
        params={
            "commodity": "Areca Nut",
            "market_name": "Sagar APMC",
            "variety": "Rashi Idi",
            "language": "en-IN",
        },
    )
    assert r_92.status_code == 200
    d92 = r_92.json()

    # Unified percentile strictly from (Areca Nut, Sagar APMC, Rashi Idi) series -> 92.0%
    assert d92["price_forecast"]["historical_percentile"] == 92.0
    assert d92["price_forecast"]["hold_sell_advisory"]["historical_percentile"] == 92.0
    assert d92["advice_suggestion"]["current_price_percentile"] == 92.0

    # Proper ordinal '92nd' everywhere, never '92th'
    serialized = json.dumps(d92)
    assert "92th" not in serialized
    assert "92nd" in d92["price_forecast"]["hold_sell_advisory"]["rationale"]
    assert "92nd" in d92["advice_suggestion"]["summary"]

    # Strict gating: >= 70 -> Favorable to Sell Now
    assert d92["price_forecast"]["hold_sell_advisory"]["action_label"] == "Favorable to Sell Now"
    assert d92["advice_suggestion"]["action_label"] == "Favorable to Sell Now"

    # Staleness detection & anchored May projection labels
    assert d92["latest_rate_date"] == "2026-05-14"
    assert d92["data_age_days"] == (date(2026, 12, 13) - date(2026, 5, 14)).days
    assert d92["is_stale"] is True
    assert d92["stale_warning"] and "14 May 2026" in d92["stale_warning"]
    assert d92["price_forecast"]["is_stale"] is True
    assert "14 May 2026" in d92["price_forecast"]["forecast_15d"]["horizon_label"]

    # 15-day High/Low & Spread scoped strictly to Rashi Idi (not inflated by Sippegotu 14k)
    assert d92["low_15d"] >= 40000.0
    assert d92["high_15d"] <= 43000.0
    assert d92["spread_15d"] <= 3000.0
    assert d92["min_max_spread"] == 1600.0

    # Commodity-level /api/markets/Areca spread also does not mix Sippegotu (14k) with Rashi Idi (42k)
    r_comm = client.get("/api/markets/Areca", params={"language": "en-IN"})
    assert r_comm.status_code == 200
    c_data = r_comm.json()
    assert c_data["min_max_spread"] < 5000.0
    assert c_data["momentum_15d"]["low_15d"] >= 40000.0
    assert c_data["is_stale"] is True

    # Test 40 <= percentile < 70 -> Neutral / Hold, and < 40 -> Wait / Unfavorable to Sell
    # and fresh data (<= 7 days old -> is_stale is False)
    db = SessionMaker()
    try:
        # Insert fresh Chali series in Sagar APMC (latest date = 2026-12-10, 3 days old)
        # 10 distinct points: [30k..34k, 36k..39k, 35k] -> 6/10 <= 35000 = 60.0% -> Neutral / Hold
        chali_vals = [30000.0, 31000.0, 32000.0, 33000.0, 34000.0, 36000.0, 37000.0, 38000.0, 39000.0, 35000.0]
        for i, val in enumerate(chali_vals):
            d = date(2026, 12, 1) + timedelta(days=i)
            db.add(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Chali",
                    market_name="Sagar APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=val,
                    min_price_inr=val - 500.0,
                    max_price_inr=val + 500.0,
                    source="agmarknet_live",
                    recorded_at=utc_now(),
                )
            )
        # Insert B.Gotu series where latest is 20th percentile (2/10 = 20.0% -> Wait / Unfavorable to Sell)
        bgotu_vals = [20000.0, 22000.0, 23000.0, 24000.0, 25000.0, 26000.0, 27000.0, 28000.0, 29000.0, 21000.0]
        for i, val in enumerate(bgotu_vals):
            d = date(2026, 12, 1) + timedelta(days=i)
            db.add(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="B.Gotu",
                    market_name="Sagar APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=val,
                    min_price_inr=val - 400.0,
                    max_price_inr=val + 400.0,
                    source="agmarknet_live",
                    recorded_at=utc_now(),
                )
            )
        db.commit()
    finally:
        db.close()

    r_mid = client.get(
        "/api/markets/mandi-variety-analytics",
        params={"commodity": "Areca Nut", "market_name": "Sagar APMC", "variety": "Chali", "language": "en-IN"},
    ).json()
    assert r_mid["is_stale"] is False
    assert r_mid["data_age_days"] == 3
    assert r_mid["stale_warning"] is None
    assert r_mid["advice_suggestion"]["current_price_percentile"] == 60.0
    assert r_mid["advice_suggestion"]["action_label"] == "Neutral / Hold"
    assert r_mid["price_forecast"]["hold_sell_advisory"]["action_label"] == "Neutral / Hold"

    r_low = client.get(
        "/api/markets/mandi-variety-analytics",
        params={"commodity": "Areca Nut", "market_name": "Sagar APMC", "variety": "B.Gotu", "language": "en-IN"},
    ).json()
    assert r_low["advice_suggestion"]["current_price_percentile"] == 20.0
    assert r_low["advice_suggestion"]["action_label"] == "Wait / Unfavorable to Sell"
    assert r_low["price_forecast"]["hold_sell_advisory"]["action_label"] == "Wait / Unfavorable to Sell"


# ---------------------------------------------------------------------------
# 2. SCHEMES — DEDUPLICATION, ALEMBIC MIGRATION & IST EXPIRY STATUS
# ---------------------------------------------------------------------------

def test_schemes_alembic_dedup_migration_and_live_ist_expiry(tmp_path, monkeypatch):
    # 1. Test idempotent Alembic migration removing duplicate Parihara rows
    db_path = tmp_path / "schemes_dedup.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    # Upgrade to the revision just before our Sprint 1 migration
    command.upgrade(cfg, "j6f7a8b9c0d1")

    eng = create_engine(db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO notifications (
                        category, title, summary, benefit_amount, deadline_date,
                        urgency, scheme_code, state, application_start_date, application_end_date
                    ) VALUES (
                        'relief', 'Karnataka Parihara Drought & Flood Input Subsidy Relief',
                        'Older cycle', 'Rs 8500/ha', '15 Nov 2026',
                        'Urgent', 'ka-parihara', 'Karnataka', '2026-10-01', '2026-11-15'
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO notifications (
                        category, title, summary, benefit_amount, deadline_date,
                        urgency, scheme_code, state, application_start_date, application_end_date
                    ) VALUES (
                        'relief', 'Karnataka Parihara Drought & Flood Input Subsidy Relief',
                        'Latest cycle', 'Rs 8500/ha', '05 Dec 2026',
                        'Urgent', 'ka-parihara', 'Karnataka', '2026-10-15', '2026-12-05'
                    )
                    """
                )
            )
            old_id = conn.execute(
                text("SELECT id FROM notifications WHERE application_end_date = '2026-11-15'")
            ).scalar()
            conn.execute(
                text(
                    "INSERT INTO farmer_scheme_checklists (farmer_id, scheme_id, checked_documents) "
                    "VALUES ('f_dedup', :sid, '[\"Aadhaar Card\"]')"
                ),
                {"sid": old_id},
            )

        # Run upgrade to head (k7a8b9c0d1e2)
        command.upgrade(cfg, "head")
        command.check(cfg)

        with eng.connect() as conn:
            rows = conn.execute(
                text("SELECT id, application_end_date FROM notifications WHERE scheme_code = 'ka-parihara'")
            ).fetchall()
            assert len(rows) == 1
            assert rows[0][1] == "2026-12-05"
            kept_id = rows[0][0]

            migrated_chk = conn.execute(
                text("SELECT scheme_id FROM farmer_scheme_checklists WHERE farmer_id = 'f_dedup'")
            ).scalar()
            assert migrated_chk == kept_id

        uqs = {uq.get("name") for uq in inspect(eng).get_unique_constraints("notifications")}
        assert "uq_notifications_scheme_code_deadline" in uqs
    finally:
        eng.dispose()


def test_schemes_live_ist_closed_badge_and_ganga_kalyana(sprint1_env, monkeypatch):
    client, SessionMaker, headers, _, _ = sprint1_env

    # On 2026-12-13 IST: ka-parihara (deadline 2026-12-05) MUST be Closed & is_expired=True (never Closing Soon)
    # and ka-ganga-kalyana (start 2026-12-10, end 2027-02-28) MUST be Open Now.
    monkeypatch.setattr(eligibility_engine, "get_current_ist_date", lambda: date(2026, 12, 13))

    client.post(
        "/api/profile/land",
        json={
            "user_id": "sprint1_scheme_farmer",
            "rtc_ownership_type": "sole_owner",
            "land_acres": 3.0,
            "land_guntas": 0.0,
            "has_fruits_id": True,
            "social_category": "sc",
        },
        headers=headers["farmer"],
    )

    resp = client.get("/api/schemes/eligible", params={"user_id": "sprint1_scheme_farmer"})
    assert resp.status_code == 200
    schemes = resp.json()["schemes"]
    parihara_matches = [s for s in schemes if s["scheme_code"] == "ka-parihara"]
    assert len(parihara_matches) == 1
    parihara = parihara_matches[0]
    assert parihara["is_expired"] is True
    assert parihara["days_left"] == 0
    assert parihara["status_badge"] == "Closed"

    ganga = next(s for s in schemes if s["scheme_code"] == "ka-ganga-kalyana")
    assert ganga["is_expired"] is False
    assert ganga["status_badge"] == "Open Now"

    # Also verify /api/notifications returns deduplicated schemes with live status_badge & is_expired
    n_resp = client.get("/api/notifications", headers=headers["farmer"])
    assert n_resp.status_code == 200
    n_list = n_resp.json()["notifications"]
    n_parihara = [n for n in n_list if n.get("scheme_code") == "ka-parihara"]
    assert len(n_parihara) == 1
    assert n_parihara[0]["status_badge"] == "Closed"
    assert n_parihara[0]["is_expired"] is True
    assert n_parihara[0]["days_left"] == 0


# ---------------------------------------------------------------------------
# 3. DAIRY & AMCS — ENV URL, SNF BOARD & IST MTD PASSBOOK SQL
# ---------------------------------------------------------------------------

def test_dairy_env_url_snf_board_and_ist_mtd_passbook(sprint1_env, monkeypatch):
    client, SessionMaker, headers, _, _ = sprint1_env

    # A. Env-based FRONTEND_BASE_URL in SMS templates (no hardcoded localhost:5173)
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    sms_default = dairy._format_single_line_dairy_sms(
        collection_date="2026-12-13",
        shift="AM",
        litres=14.0,
        fat_pct=4.3,
        snf_pct=8.6,
        amount=658.0,
        month_total=1200.0,
    )
    assert "http://localhost:5173" not in sms_default
    assert "https://farm-advisor-2ni.pages.dev/dairy?tab=passbook" in sms_default
    assert len(sms_default) <= 160

    monkeypatch.setenv("FRONTEND_BASE_URL", "https://custom-prod.pages.dev/")
    sms_custom = dairy._format_correction_dairy_sms(
        collection_date="2026-12-13",
        shift="AM",
        old_litres=10.0,
        new_litres=12.0,
        new_fat=4.4,
        new_snf=8.6,
        old_amount=470.0,
        new_amount=564.0,
        month_total=1000.0,
    )
    assert "https://custom-prod.pages.dev/dairy?tab=passbook" in sms_custom
    assert len(sms_custom) <= 160

    # B. Karnataka Dairy Procurement Rate Board SNF is 8.5% for Cow slabs (never 3.5%/3.5%)
    rates_resp = client.get("/api/dairy/procurement-rates", params={"state": "Karnataka"})
    assert rates_resp.status_code == 200
    cow_rates = [r for r in rates_resp.json() if r["milk_type"] == "Cow"]
    assert len(cow_rates) >= 1
    for r in cow_rates:
        assert r["base_fat_pct"] == 3.5
        assert r["base_snf_pct"] == 8.5

    # Also verify sanitizer fixes corrupted cached SNF (e.g. 3.5 / 3.5)
    bad_row = dairy._sanitize_procurement_rate_row({
        "milk_type": "Cow",
        "base_fat_pct": 3.5,
        "base_snf_pct": 3.5,
    })
    assert bad_row["base_snf_pct"] == 8.5

    # C. MTD Passbook SQL aggregates verified IST December pours for DCS-101
    monkeypatch.setattr(dairy, "_now_ist", lambda: datetime(2026, 12, 13, 8, 30))
    db = SessionMaker()
    try:
        db.add_all([
            models.DairyCollectionLog(
                collection_date="2026-12-05",
                shift="AM",
                farmer_id="DCS-101",
                litres=14.0,
                fat_pct=4.3,
                snf_pct=8.6,
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=658.0,
                is_locked=True,
            ),
            models.DairyCollectionLog(
                collection_date="2026-12-12",
                shift="PM",
                farmer_id="DCS-101",
                litres=11.5,
                fat_pct=4.5,
                snf_pct=8.7,
                base_rate=43.0,
                state_incentive=5.0,
                total_amount=552.0,
                is_locked=True,
            ),
            # Previous month pour for DCS-101 -> excluded from December MTD
            models.DairyCollectionLog(
                collection_date="2026-11-28",
                shift="AM",
                farmer_id="DCS-101",
                litres=10.0,
                fat_pct=4.2,
                snf_pct=8.5,
                base_rate=42.0,
                state_incentive=5.0,
                total_amount=470.0,
                is_locked=True,
            ),
            # Different member DCS-102 -> excluded from DCS-101 MTD
            models.DairyCollectionLog(
                collection_date="2026-12-10",
                shift="AM",
                farmer_id="DCS-102",
                litres=9.5,
                fat_pct=4.6,
                snf_pct=8.7,
                base_rate=44.0,
                state_incentive=5.0,
                total_amount=465.5,
                is_locked=True,
            ),
        ])
        db.commit()
    finally:
        db.close()

    logs_resp = client.get(
        "/api/dairy/collection-logs",
        params={"mine_only": True, "farmer_id": "DCS-101"},
    )
    assert logs_resp.status_code == 200
    payload = logs_resp.json()
    assert payload["current_month"] == "2026-12"
    assert payload["month_to_date_litres"] == 25.5
    assert payload["month_to_date_total"] == 1210.0


# ---------------------------------------------------------------------------
# 4. CATTLE MARKET — DEFAULT STATE SCOPING & INCLUDE_ALL_INDIA
# ---------------------------------------------------------------------------

def test_cattle_market_default_state_scoping(sprint1_env):
    client, _, _, _, _ = sprint1_env

    # Default /api/dairy/cattle scopes to Karnataka and excludes Ludhiana, Punjab
    r_def = client.get("/api/dairy/cattle")
    assert r_def.status_code == 200
    locs_def = [item["location"] for item in r_def.json()]
    assert len(locs_def) > 0
    assert not any("Punjab" in loc or "Ludhiana" in loc for loc in locs_def)

    # include_all_india=True includes out-of-state listings like Ludhiana, Punjab
    r_all = client.get("/api/dairy/cattle", params={"include_all_india": True})
    assert r_all.status_code == 200
    locs_all = [item["location"] for item in r_all.json()]
    assert any("Ludhiana, Punjab" in loc for loc in locs_all)

    # /api/dairy/cattle-market also scopes listings to state by default unless include_all_india=True
    cm_ka = client.get("/api/dairy/cattle-market")
    assert cm_ka.status_code == 200
    cm_ka_body = cm_ka.json()
    assert cm_ka_body["state"] == "Karnataka"
    assert cm_ka_body["include_all_india"] is False
    assert cm_ka_body["listings_count"] > 0
    assert not any("Ludhiana" in item["location"] for item in cm_ka_body["listings"])

    cm_all = client.get("/api/dairy/cattle-market", params={"include_all_india": True})
    assert cm_all.status_code == 200
    assert cm_all.json()["include_all_india"] is True
    assert any("Ludhiana, Punjab" in item["location"] for item in cm_all.json()["listings"])


# ---------------------------------------------------------------------------
# 5. FINANCES — SGB REPLACEMENT & ENABLE_DEMO_CONTROLS GUARD
# ---------------------------------------------------------------------------

def test_finance_replaces_sgb_with_gold_etf_and_ppf_nsc_ssy(sprint1_env):
    client, _, headers, _, _ = sprint1_env

    client.post(
        "/api/finance/wealth/allocate",
        json={"net_profit": 400000.0, "household_reserve": 100000.0},
        headers=headers["farmer"],
    )
    resp = client.post(
        "/api/finance/wealth/invest-plan",
        json={"risk_profile": "moderate", "commitments": ["marriage", "child_education"]},
        headers=headers["farmer"],
    )
    assert resp.status_code == 200
    body_text = json.dumps(resp.json())
    assert "Sovereign Gold Bond" not in body_text
    assert "SGB" not in body_text
    assert "Gold ETFs / Gold Mutual Fund SIPs" in body_text
    assert "PPF" in body_text and "NSC" in body_text and "SSY" in body_text


def test_enable_demo_controls_config_and_endpoint_guards(sprint1_env, monkeypatch):
    client, _, headers, areca_id, _ = sprint1_env

    # Default: ENABLE_DEMO_CONTROLS is false
    cfg_off = client.get("/api/config").json()
    assert cfg_off["enable_demo_controls"] is False
    assert client.get("/api/health").json()["enable_demo_controls"] is False

    # Non-admin / unauthenticated callers get HTTP 403 on test-only endpoints
    assert client.post("/api/schemes/cow-insurance/test-reminder", json={}).status_code == 403
    assert client.post(
        "/api/schemes/cow-insurance/test-reminder",
        json={},
        headers=headers["farmer"],
    ).status_code == 403

    amcs_payload = {
        "entries": [
            {
                "society_code": "DCS-KA-101",
                "farmer_id": "DCS-101",
                "shift": "AM",
                "litres": 12.0,
                "fat": 4.4,
                "snf": 8.6,
                "confirmed": True,
            }
        ]
    }
    assert client.post("/api/dairy/amcs-sync", json=amcs_payload).status_code == 403
    assert client.post("/api/dairy/amcs-sync", json=amcs_payload, headers=headers["farmer"]).status_code == 403
    assert client.post("/api/dairy/amcs-sync", json=amcs_payload, headers=headers["amcs"]).status_code == 403
    assert client.post(f"/api/commodities/{areca_id}/simulate-tick", headers=headers["farmer"]).status_code == 403

    # Admin user IS allowed even when ENABLE_DEMO_CONTROLS=false
    r_admin_sms = client.post(
        "/api/schemes/cow-insurance/test-reminder",
        json={},
        headers=headers["admin"],
    )
    assert r_admin_sms.status_code == 200
    assert "https://farm-advisor-2ni.pages.dev/dairy" in r_admin_sms.json()["sms_receipt"]["message_text"]

    r_admin_amcs = client.post(
        "/api/dairy/amcs-sync",
        json=amcs_payload,
        headers=headers["admin"],
    )
    assert r_admin_amcs.status_code == 201

    # Hardware AMCS bridge with X-AMCS-API-Key remains allowed
    r_hw = client.post(
        "/api/dairy/amcs-sync",
        json=amcs_payload,
        headers={"X-AMCS-API-Key": "test-amcs-sprint1-secret"},
    )
    assert r_hw.status_code == 201

    # When ENABLE_DEMO_CONTROLS=true, /api/config reflects it and demo controls are unlocked
    monkeypatch.setattr(config, "ENABLE_DEMO_CONTROLS", True)
    assert client.get("/api/config").json()["enable_demo_controls"] is True
    assert client.post("/api/schemes/cow-insurance/test-reminder", json={}, headers=headers["farmer"]).status_code == 200
    assert client.post("/api/dairy/amcs-sync", json=amcs_payload, headers=headers["amcs"]).status_code == 201
