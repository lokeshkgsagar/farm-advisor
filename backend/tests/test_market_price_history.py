"""Tests for 100% real DB-backed MarketPriceHistory, Agmarknet batch sync, CSV import, and zero synthetic curves."""
import asyncio
from datetime import date
import io
import sys
from pathlib import Path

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
from database import hash_pin_salted, utc_now  # noqa: E402
from main import app  # noqa: E402
from routers import alerts  # noqa: E402
from routers.auth import create_access_token  # noqa: E402
from services import agmarknet  # noqa: E402


@pytest.fixture()
def markets_test_env(monkeypatch):
    """Isolated in-memory SQLite DB for testing real MarketPriceHistory and Agmarknet sync."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    seed_db = TestingSessionLocal()
    try:
        seed_db.add(
            models.Commodity(
                name="Areca Nut",
                category="oilseeds_plantation",
                unit="quintal",
                current_price=45000.0,
                previous_price=44500.0,
                min_price=43000.0,
                max_price=47000.0,
                market="Shivamogga APMC",
                state="Karnataka",
            )
        )
        seed_db.add(
            models.Commodity(
                name="Paddy (Fine)",
                category="grains_pulses",
                unit="quintal",
                current_price=2350.0,
                previous_price=2300.0,
                min_price=2200.0,
                max_price=2500.0,
                market="Gangavathi APMC",
                state="Karnataka",
            )
        )
        seed_db.add(
            models.User(
                role="admin",
                full_name="Test Admin",
                phone_number="+919900000001",
                pin_hash=hash_pin_salted("1234"),
                linked_entity_id="ADMIN-KA-01",
                is_verified=True,
            )
        )
        seed_db.add(
            models.User(
                role="farmer",
                full_name="Test Farmer",
                phone_number="+919900000002",
                pin_hash=hash_pin_salted("1234"),
                is_verified=True,
            )
        )
        seed_db.commit()
    finally:
        seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    agmarknet.reset_data_gov_circuit_breaker()

    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        agmarknet.reset_data_gov_circuit_breaker()
        app.dependency_overrides.clear()
        test_engine.dispose()


def _auth_headers(SessionMaker, role: str) -> dict:
    db = SessionMaker()
    try:
        user = db.query(models.User).filter(models.User.role == role).first()
        assert user is not None
        return {"Authorization": f"Bearer {create_access_token(user)}"}
    finally:
        db.close()


def test_official_agmarknet_commodity_alias_mapping():
    """Official Agmarknet strings normalize cleanly to Farm Advisor catalog commodity names."""
    cases = [
        ("Arecanut", "Areca Nut"),
        ("Arecanut(Betelnut/Supari)", "Areca Nut"),
        ("Paddy(Dhan)", "Paddy (Fine)"),
        ("Paddy(Dhan)(Common)", "Paddy (Fine)"),
        ("Maize", "Corn / Maize"),
        ("Maize (Corn)", "Corn / Maize"),
        ("Ginger(Green)", "Ginger (Fresh)"),
        ("Ginger(Dry)", "Ginger (Fresh)"),
        ("Mango", "Mango (Alphonso/Totapuri)"),
        ("Banana", "Banana (Yelakki/Robusta)"),
        ("Tomato", "Tomato"),
        ("Onion", "Onion"),
        ("Potato", "Potato"),
        ("Pomegranate", "Pomegranate"),
        ("Grapes", "Grapes"),
        ("Papaya", "Papaya"),
        ("Coconut", "Coconut (Copra)"),
        ("Turmeric", "Turmeric"),
        ("Pepper garbled", "Black Pepper"),
        ("Cotton", "Cotton (Kapas)"),
        ("Groundnut", "Groundnut"),
    ]
    for raw_name, expected in cases:
        assert agmarknet.resolve_canonical_commodity(raw_name) == expected


def test_zero_synthetic_curves_and_purge_seed_rows(markets_test_env):
    """No synthetic curves are generated; synthetic/seed rows are excluded and purged."""
    client, SessionMaker = markets_test_env

    # Empty DB: must return empty history & honest notice (never fabricate 2021-2026 or 14-day curves)
    resp_empty = client.get("/api/markets/history", params={"commodity": "Areca Nut"})
    assert resp_empty.status_code == 200
    d_empty = resp_empty.json()
    assert d_empty["history"] == []
    assert d_empty["monthly_history"] == []
    assert d_empty["latest_mandi_rates"] == []
    assert d_empty["recorded_dates_count"] == 0
    assert d_empty["has_real_data"] is False

    analytics_empty = client.get("/api/markets/Areca")
    assert analytics_empty.status_code == 200
    a_empty = analytics_empty.json()
    assert a_empty["recorded_history"] == []
    assert a_empty["two_week_history"] == []
    assert a_empty["cross_mandi_comparison"] == []
    assert a_empty["has_real_data"] is False
    assert "six_year_seasonal" not in a_empty
    assert "monthly_pattern" not in a_empty

    # Insert synthetic rows alongside one real agmarknet_live row
    db = SessionMaker()
    try:
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                market_name="Fake Seed APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2022, 5, 15),
                year=2022,
                month=5,
                modal_price_inr=39999.0,
                min_price_inr=38000.0,
                max_price_inr=41000.0,
                source="historical_benchmark",
                recorded_at=utc_now(),
            )
        )
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                market_name="Fake Legacy APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2023, 6, 15),
                year=2023,
                month=6,
                modal_price_inr=42000.0,
                min_price_inr=40000.0,
                max_price_inr=43000.0,
                source="seed",
                recorded_at=utc_now(),
            )
        )
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 7),
                year=2026,
                month=12,
                modal_price_inr=51200.0,
                min_price_inr=48500.0,
                max_price_inr=53400.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        db.commit()

        # Even before purge, queries exclude synthetic sources
        resp_hist = client.get("/api/markets/history", params={"commodity": "Areca Nut"})
        assert resp_hist.status_code == 200
        hist = resp_hist.json()["history"]
        assert len(hist) == 1
        assert hist[0]["date"] == "2026-12-07"
        assert hist[0]["source"] == "agmarknet_live"
        assert "Live Agmarknet tracking active since 2026-12-07" in resp_hist.json()["tracking_notice"]

        # Purge deletes synthetic rows while keeping agmarknet_live
        deleted = agmarknet.purge_synthetic_market_price_history(db)
        assert deleted == 2
        remaining = db.query(models.MarketPriceHistory).all()
        assert len(remaining) == 1
        assert remaining[0].source == "agmarknet_live"
    finally:
        db.close()


def test_market_history_updates_on_batch_agmarknet_ingestion(markets_test_env, monkeypatch):
    """Batch sync (filters[state]=Karnataka, limit=500) stores daily observations and builds real time series."""
    client, SessionMaker = markets_test_env
    captured_params = []
    batch_day = {"date": "07/12/2026", "sirsi_modal": "52400", "shiv_modal": "50200"}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "records": [
                    {
                        "state": "Karnataka",
                        "district": "Uttara Kannada",
                        "market": "Sirsi APMC",
                        "commodity": "Arecanut(Betelnut/Supari)",
                        "arrival_date": batch_day["date"],
                        "min_price": "49800",
                        "max_price": "54200",
                        "modal_price": batch_day["sirsi_modal"],
                    },
                    {
                        "state": "Karnataka",
                        "district": "Shivamogga",
                        "market": "Shivamogga APMC",
                        "commodity": "Arecanut(Betelnut/Supari)",
                        "arrival_date": batch_day["date"],
                        "min_price": "47900",
                        "max_price": "52100",
                        "modal_price": batch_day["shiv_modal"],
                    },
                    {
                        "state": "Karnataka",
                        "district": "Haveri",
                        "market": "Ranebennur APMC",
                        "commodity": "Maize",
                        "arrival_date": batch_day["date"],
                        "min_price": "2150",
                        "max_price": "2420",
                        "modal_price": "2310",
                    },
                    {
                        "state": "Karnataka",
                        "district": "Kodagu",
                        "market": "Madikeri APMC",
                        "commodity": "Pepper garbled",
                        "arrival_date": batch_day["date"],
                        "min_price": "62000",
                        "max_price": "67500",
                        "modal_price": "65800",
                    },
                ]
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            captured_params.append(dict(params or {}))
            return FakeResponse()

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-data-gov-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    # Day 1 sync: 07/12/2026
    sync_resp = client.post("/api/markets/sync-live")
    assert sync_resp.status_code == 200
    diag = sync_resp.json()
    assert diag["key_configured"] is True
    assert diag["live"] is True
    assert diag["records_fetched"] == 4
    assert diag["commodities_updated"] == 3
    assert diag["synced_count"] == 4
    assert "Areca Nut" in diag["commodities"]
    assert "Corn / Maize" in diag["commodities"]
    assert "Black Pepper" in diag["commodities"]

    assert len(captured_params) == 1
    assert captured_params[0]["filters[state]"] == "Karnataka"
    assert captured_params[0]["limit"] == 500
    assert "filters[commodity]" not in captured_params[0]

    # Verify DB rows keyed by arrival_date & source='agmarknet_live'
    db = SessionMaker()
    try:
        live_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.market_name == "Sirsi APMC",
                models.MarketPriceHistory.arrival_date == date(2026, 12, 7),
            )
            .first()
        )
        assert live_row is not None
        assert live_row.source == "agmarknet_live"
        assert live_row.modal_price_inr == 52400.0
    finally:
        db.close()

    # Verify GET /api/markets/Areca dynamically computes Top Regional Mandi, Modal Price, Spread, & Advisory
    areca_resp = client.get("/api/markets/Areca", params={"language": "en-IN"})
    assert areca_resp.status_code == 200
    assert len(captured_params) == 1  # Within 6h TTL, no redundant HTTP request
    a_data = areca_resp.json()
    assert a_data["data_source"] == "Live Agmarknet Synced"
    assert a_data["has_live_sync"] is True
    assert a_data["has_real_data"] is True
    assert a_data["best_mandi"] == "Sirsi APMC"
    assert a_data["highest_modal_price"] == 52400.0
    assert a_data["state_avg_modal_price"] == 51300.0
    assert a_data["state_min_price"] == 47900.0
    assert a_data["state_max_price"] == 54200.0
    assert a_data["min_max_spread"] == 6300.0
    assert a_data["commodity"]["current_price"] == 51300.0
    assert len(a_data["cross_mandi_comparison"]) == 2
    assert a_data["recorded_dates_count"] == 1
    assert a_data["first_recorded_date"] == "2026-12-07"
    assert "Live Agmarknet tracking active since 2026-12-07" in a_data["tracking_notice"]
    assert "Sirsi APMC" in a_data["selling_advisory"]["headline"]
    assert "52,400" in a_data["selling_advisory"]["advice"]

    # Day 2 sync: 08/12/2026 builds verified multi-day series without overwriting Day 1
    batch_day["date"] = "08/12/2026"
    batch_day["sirsi_modal"] = "53100"
    batch_day["shiv_modal"] = "50900"
    sync_day2 = client.post("/api/markets/sync-live")
    assert sync_day2.status_code == 200
    assert sync_day2.json()["live"] is True

    hist_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut", "sync_live": False})
    assert hist_resp.status_code == 200
    h_data = hist_resp.json()
    assert h_data["recorded_dates_count"] == 2
    assert h_data["tracking_notice"] is None
    assert [pt["date"] for pt in h_data["history"]] == ["2026-12-07", "2026-12-08"]
    assert h_data["history"][0]["modal_price_inr"] == 51300.0
    assert h_data["history"][1]["modal_price_inr"] == 52000.0


def test_admin_protected_import_agmarknet_csv(markets_test_env):
    """POST /api/markets/import-agmarknet-csv requires admin role and ingests official CSV rows."""
    client, SessionMaker = markets_test_env

    csv_content = (
        "State Name,District Name,Market Name,Commodity,Variety,Grade,Min Price (Rs./Quintal),Max Price (Rs./Quintal),Modal Price (Rs./Quintal),Arrival Date\n"
        "Karnataka,Kolar,Kolar APMC,Tomato,Hybrid,FAQ,1400,2100,1800,15-Jan-2024\n"
        "Karnataka,Kolar,Kolar APMC,Tomato,Hybrid,FAQ,2600,3400,3000,15-May-2024\n"
        "Karnataka,Bengaluru Urban,APMC Yeshwanthpur,Tomato,Local,FAQ,1900,2500,2200,15-Dec-2025\n"
        "Karnataka,Uttara Kannada,Sirsi APMC,Arecanut(Betelnut/Supari),Chali,FAQ,44000,48500,46800,10-Nov-2025\n"
    )

    # Unauthenticated -> 401/403
    unauth = client.post(
        "/api/markets/import-agmarknet-csv",
        files={"file": ("agmarknet.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
    )
    assert unauth.status_code in (401, 403)

    # Farmer role -> 403
    farmer_headers = _auth_headers(SessionMaker, "farmer")
    non_admin = client.post(
        "/api/markets/import-agmarknet-csv",
        headers=farmer_headers,
        files={"file": ("agmarknet.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
    )
    assert non_admin.status_code == 403

    # Admin role -> 200 & persists source='agmarknet_official_csv'
    admin_headers = _auth_headers(SessionMaker, "admin")
    ok = client.post(
        "/api/markets/import-agmarknet-csv",
        headers=admin_headers,
        files={"file": ("agmarknet.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
    )
    assert ok.status_code == 200
    res = ok.json()
    assert res["success"] is True
    assert res["source"] == "agmarknet_official_csv"
    assert res["imported_count"] == 4
    assert res["date_range"] == {"min_date": "2024-01-15", "max_date": "2025-12-15"}
    assert "Tomato" in res["commodities"]
    assert "Areca Nut" in res["commodities"]

    tomato_analytics = client.get("/api/markets/Tomato", params={"language": "en-IN"})
    assert tomato_analytics.status_code == 200
    t_data = tomato_analytics.json()
    assert t_data["data_source"] == "Agmarknet Official CSV"
    assert t_data["recorded_dates_count"] == 3
    assert t_data["tracking_notice"] is None
    assert [pt["date"] for pt in t_data["recorded_history"]] == ["2024-01-15", "2024-05-15", "2025-12-15"]
    assert t_data["best_mandi"] == "APMC Yeshwanthpur"
    assert t_data["highest_modal_price"] == 2200.0


def test_sync_live_diagnostics_when_key_missing_or_rate_limited(markets_test_env, monkeypatch):
    """POST /api/markets/sync-live returns clear diagnostics when key is unset or upstream fails."""
    client, _SessionMaker = markets_test_env

    # Case 1: key not configured
    resp_nokey = client.post("/api/markets/sync-live")
    assert resp_nokey.status_code == 200
    d1 = resp_nokey.json()
    assert d1["key_configured"] is False
    assert d1["records_fetched"] == 0
    assert d1["commodities_updated"] == 0
    assert "DATA_GOV_API_KEY" in d1["error"]

    # Case 2: upstream HTTP 429 rate-limited
    class Fake429Response:
        status_code = 429

        def json(self):
            return {"message": "API rate limit exceeded"}

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            return Fake429Response()

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-key-429")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    resp_429 = client.post("/api/markets/sync-live")
    assert resp_429.status_code == 200
    d2 = resp_429.json()
    assert d2["key_configured"] is True
    assert d2["live"] is False
    assert d2["records_fetched"] == 0
    assert d2["commodities_updated"] == 0
    assert "429" in d2["error"]
    assert "rate limit" in d2["error"].lower()


def test_dispatch_daily_triggers_agmarknet_sync_hook(markets_test_env, monkeypatch):
    """dispatch_daily_alerts triggers live Agmarknet batch sync into MarketPriceHistory."""
    _client, SessionMaker = markets_test_env

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "records": [
                    {
                        "state": "Karnataka",
                        "district": "Koppal",
                        "market": "Gangavathi APMC",
                        "commodity": "Paddy(Dhan)(Common)",
                        "arrival_date": "07/12/2026",
                        "min_price": "2410",
                        "max_price": "2690",
                        "modal_price": "2560",
                    }
                ]
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            return FakeResponse()

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-data-gov-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    db = SessionMaker()
    try:
        res = asyncio.run(alerts.dispatch_daily_alerts(db=db, target_date="2026-12-07", dry_run=True))
        assert res["status"] == "dispatched"
        assert res["agmarknet_sync"]["live"] is True
        assert res["agmarknet_sync"]["commodities_updated"] == 1
        assert "Paddy (Fine)" in res["agmarknet_sync"]["commodities"]

        synced_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Paddy (Fine)",
                models.MarketPriceHistory.arrival_date == date(2026, 12, 7),
                models.MarketPriceHistory.source == "agmarknet_live",
            )
            .first()
        )
        assert synced_row is not None
        assert synced_row.modal_price_inr == 2560.0
    finally:
        db.close()


def test_ingest_agmarknet_endpoint_auth_and_persistence(markets_test_env, monkeypatch):
    """POST /api/markets/ingest-agmarknet requires X-Sync-Key and stores real data.gov.in records as agmarknet_live."""
    client, SessionMaker = markets_test_env
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    monkeypatch.delenv("ADMIN_SECRET_KEY", raising=False)
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    monkeypatch.setattr(config, "ADMIN_SECRET_KEY", "")

    sample_records = [
        {
            "state": "Karnataka",
            "district": "Davanagere",
            "market": "Channagiri APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "arrival_date": "07/12/2026",
            "min_price": "48500",
            "max_price": "53900",
            "modal_price": "51800",
        },
        {
            "state": "Karnataka",
            "district": "Koppal",
            "market": "Gangavathi APMC",
            "commodity": "Paddy(Dhan)(Common)",
            "arrival_date": "07/12/2026",
            "min_price": "2380",
            "max_price": "2640",
            "modal_price": "2510",
        },
        {
            "state": "Karnataka",
            "district": "Kolar",
            "market": "Kolar APMC",
            "commodity": "Tomato",
            "arrival_date": "07/12/2026",
            "min_price": "1800",
            "max_price": "2600",
            "modal_price": "2250",
        },
        {
            "state": "Karnataka",
            "district": "Hassan",
            "market": "Hassan APMC",
            "commodity": "Ginger(Green)",
            "arrival_date": "07/12/2026",
            "min_price": "3800",
            "max_price": "4600",
            "modal_price": "4250",
        },
    ]

    # When neither key is configured on server -> 503
    unconfigured_resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": sample_records},
        headers={"X-Sync-Key": "any-key"},
    )
    assert unconfigured_resp.status_code == 503

    # Configure DATA_GOV_API_KEY & ADMIN_SECRET_KEY
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-data-gov-sync-key")
    monkeypatch.setattr(config, "ADMIN_SECRET_KEY", "test-admin-secret-key")

    # Missing or wrong X-Sync-Key -> 403
    missing_key_resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": sample_records},
    )
    assert missing_key_resp.status_code == 403

    bad_key_resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": sample_records},
        headers={"X-Sync-Key": "wrong-secret"},
    )
    assert bad_key_resp.status_code == 403

    # Valid X-Sync-Key matching DATA_GOV_API_KEY -> 200
    ok_resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": sample_records},
        headers={"X-Sync-Key": "test-data-gov-sync-key"},
    )
    assert ok_resp.status_code == 200
    diag = ok_resp.json()
    assert diag["live"] is True
    assert diag["records_fetched"] == 4
    assert diag["synced_count"] == 4
    assert diag["commodities_updated"] == 4
    assert set(diag["commodities"]) == {
        "Areca Nut",
        "Paddy (Fine)",
        "Tomato",
        "Ginger (Fresh)",
    }

    # Valid X-Sync-Key matching ADMIN_SECRET_KEY also accepted
    ok_admin_key = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": sample_records[:1]},
        headers={"X-Sync-Key": "test-admin-secret-key"},
    )
    assert ok_admin_key.status_code == 200
    assert ok_admin_key.json()["synced_count"] == 1

    db = SessionMaker()
    try:
        rows = db.query(models.MarketPriceHistory).all()
        assert len(rows) == 4
        for row in rows:
            assert row.source == "agmarknet_live"
            assert row.arrival_date == date(2026, 12, 7)

        areca_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.market_name == "Channagiri APMC",
            )
            .first()
        )
        assert areca_row is not None
        assert areca_row.modal_price_inr == 51800.0
    finally:
        db.close()


def test_ipv4_transport_and_enam_fallback_on_errno_113(markets_test_env, monkeypatch):
    """When api.data.gov.in fails with ConnectError ([Errno 113] No route to host), IPv4 transport & e-NAM fallback work."""
    client, SessionMaker = markets_test_env
    captured_client_kwargs = []
    captured_urls = []

    class FakeEnamResponse:
        status_code = 200

        def json(self):
            return {
                "status": "success",
                "data": [
                    {
                        "state": "Karnataka",
                        "apmc": "HUBBALLI",
                        "district": "Dharwad",
                        "commodity": "ONION",
                        "min_price": "1900",
                        "max_price": "2650",
                        "modal_price": "2300",
                        "created_at": "2026-12-07",
                    }
                ],
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            captured_client_kwargs.append(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            captured_urls.append(("GET", url))
            raise agmarknet.httpx.ConnectError("[Errno 113] No route to host")

        def post(self, url, data=None):
            captured_urls.append(("POST", url))
            return FakeEnamResponse()

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-data-gov-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    sync_resp = client.post("/api/markets/sync-live")
    assert sync_resp.status_code == 200
    res = sync_resp.json()
    assert res["live"] is True
    assert res["fallback_used"] is True
    assert res["upstream_source"] == "enam.gov.in"
    assert "No route to host" in res["data_gov_error"]
    assert "Onion" in res["commodities"]

    # Verify IPv4 transport and clean headers were passed to httpx.Client
    assert len(captured_client_kwargs) == 2
    for kw in captured_client_kwargs:
        assert "transport" in kw and kw["transport"] is not None
        assert kw["headers"]["User-Agent"] == "Mozilla/5.0"
        assert kw["headers"]["Accept"] == "application/json"

    assert captured_urls == [
        ("GET", agmarknet.DATA_GOV_URL),
        ("POST", agmarknet.ENAM_TRADE_DATA_URL),
    ]

    db = SessionMaker()
    try:
        onion_row = (
            db.query(models.MarketPriceHistory)
            .filter(models.MarketPriceHistory.commodity == "Onion")
            .first()
        )
        assert onion_row is not None
        assert onion_row.source == "agmarknet_live"
        assert onion_row.market_name == "HUBBALLI"
        assert onion_row.modal_price_inr == 2300.0
    finally:
        db.close()


def test_duplicate_lots_same_mandi_same_day_deduplicate_without_integrity_error(markets_test_env, monkeypatch):
    """Multiple variety/grade lots for the same (commodity, state, market_name, arrival_date) coalesce cleanly without UNIQUE constraint error."""
    client, SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-dup-key")

    duplicate_batch = [
        {
            "state": "Karnataka",
            "district": "Davanagere",
            "market": "Channagiri APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "Chali",
            "arrival_date": "07/12/2026",
            "min_price": "48000",
            "max_price": "53000",
            "modal_price": "51000",
        },
        {
            "state": "Karnataka",
            "district": "Davanagere",
            "market": "Channagiri APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "Bette",
            "arrival_date": "07/12/2026",
            "min_price": "46000",
            "max_price": "55000",
            "modal_price": "53000",
        },
    ]

    # First ingest with 2 lots for the exact same (commodity, state, market, arrival_date)
    r1 = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": duplicate_batch},
        headers={"X-Sync-Key": "test-dup-key"},
    )
    assert r1.status_code == 200
    assert r1.json()["live"] is True
    assert r1.json()["synced_count"] == 1

    # Re-ingest same date with updated modal prices -> ON CONFLICT DO UPDATE succeeds cleanly
    duplicate_batch[0]["modal_price"] = "52000"
    duplicate_batch[1]["modal_price"] = "54000"
    r2 = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": duplicate_batch},
        headers={"X-Sync-Key": "test-dup-key"},
    )
    assert r2.status_code == 200
    assert r2.json()["live"] is True

    db = SessionMaker()
    try:
        rows = db.query(models.MarketPriceHistory).filter(
            models.MarketPriceHistory.commodity == "Areca Nut",
            models.MarketPriceHistory.market_name == "Channagiri APMC",
            models.MarketPriceHistory.arrival_date == date(2026, 12, 7),
        ).all()
        assert len(rows) == 1
        assert rows[0].min_price_inr == 46000.0
        assert rows[0].max_price_inr == 55000.0
        assert rows[0].modal_price_inr == 53000.0
    finally:
        db.close()


def test_ceda_historical_backfill_aggregation_outliers_and_live_preservation(markets_test_env, monkeypatch):
    """CEDA historical backfill aggregates daily records by month, drops >5x outliers, and preserves agmarknet_live."""
    from scripts import backfill_historical_agmarknet as backfill

    client, SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-backfill-sync-key")

    # 1. Verify all 17 core commodities match cleanly in CEDA's verified commodity_id/commodity_name schema
    fake_ceda_commodities = [
        {
            "commodity_id": idx + 1,
            "commodity_name": ("Arecanut(Betelnut/Supari)" if name == "Arecanut" else name),
        }
        for idx, name in enumerate(backfill.CORE_AGMARKNET_COMMODITIES)
    ]
    for target in backfill.CORE_AGMARKNET_COMMODITIES:
        matched = backfill.match_ceda_commodity(target, fake_ceda_commodities)
        assert matched is not None, f"Failed to match {target}"
        assert matched["commodity_id"] >= 1

    # 1b. Verify CedaAgmarknetClient parses output.data + census_state_id / census_state_name
    class FakeCedaResponse:
        def __init__(self, data_obj, status_code=200):
            self._data = data_obj
            self.status_code = status_code
            self.headers = {}

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    class FakeCedaHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def get(self, url):
            if url.endswith("/agmarknet/commodities"):
                return FakeCedaResponse({"output": {"type": "success", "data": fake_ceda_commodities}})
            if url.endswith("/agmarknet/geographies"):
                return FakeCedaResponse({
                    "output": {
                        "type": "success",
                        "data": [
                            {
                                "census_state_id": 27,
                                "census_state_name": "Maharashtra",
                                "census_district_id": 500,
                                "census_district_name": "Pune",
                            },
                            {
                                "census_state_id": 29,
                                "census_state_name": "Karnataka",
                                "census_district_id": 555,
                                "census_district_name": "Belgaum",
                            },
                            {
                                "census_state_id": 29,
                                "census_state_name": "Karnataka",
                                "census_district_id": 565,
                                "census_district_name": "Shimoga",
                            },
                        ],
                    }
                })
            raise AssertionError(f"Unexpected GET {url}")

        def post(self, url, json=None):
            assert url.endswith("/agmarknet/prices")
            assert json["state_id"] == 29
            assert json["from_date"] == "2021-01-01"
            assert json["to_date"] == "2026-12-06"
            return FakeCedaResponse({
                "output": {
                    "type": "success",
                    "data": [
                        {"date": "2023-05-02T00:00:00.000Z", "commodity_id": 1, "census_state_id": 29, "min_price": 42000, "max_price": 46000, "modal_price": 44000},
                        {"date": "2023-05-10T00:00:00.000Z", "commodity_id": 1, "census_state_id": 29, "min_price": 43000, "max_price": 47000, "modal_price": 45000},
                        {"date": "2023-05-18T00:00:00.000Z", "commodity_id": 1, "census_state_id": 29, "min_price": 44000, "max_price": 48000, "modal_price": 46000},
                        {"date": "2023-05-25T00:00:00.000Z", "commodity_id": 1, "census_state_id": 29, "min_price": 450000, "max_price": 510000, "modal_price": 480000},
                    ],
                }
            })

        def close(self):
            return None

    monkeypatch.setattr(backfill.httpx, "Client", FakeCedaHttpxClient)
    with backfill.CedaAgmarknetClient(api_key="test-ceda-key", request_delay=0.0) as ceda_cli:
        client_monthly, client_summary = backfill.fetch_ceda_historical_monthly(
            client=ceda_cli,
            commodities=["Arecanut"],
            state="Karnataka",
            from_date=date(2021, 1, 1),
            to_date=date(2026, 12, 6),
        )
    assert client_summary["state_id"] == 29
    assert client_summary["commodities_matched"] == 1
    assert len(client_monthly) == 1
    assert client_monthly[0]["commodity"] == "Areca Nut"
    assert client_monthly[0]["modal_price"] == 45000.0

    # 2. Verify monthly aggregation & >5x median outlier filtering
    raw_daily = [
        {"date": "2023-05-02T00:00:00.000Z", "min_price": 42000, "max_price": 46000, "modal_price": 44000},
        {"date": "2023-05-10T00:00:00.000Z", "min_price": 43000, "max_price": 47000, "modal_price": 45000},
        {"date": "2023-05-18T00:00:00.000Z", "min_price": 44000, "max_price": 48000, "modal_price": 46000},
        # Obvious clerical typo (>5x median of 45,000)
        {"date": "2023-05-25T00:00:00.000Z", "min_price": 450000, "max_price": 510000, "modal_price": 480000},
        # Partial final month (Dec 2026 up to 2026-12-06)
        {"date": "2026-12-03T00:00:00.000Z", "min_price": 48000, "max_price": 52000, "modal_price": 50000},
        {"date": "2026-12-06T00:00:00.000Z", "min_price": 49000, "max_price": 53000, "modal_price": 51000},
    ]
    monthly, stats = backfill.aggregate_daily_records_to_monthly(
        raw_records=raw_daily,
        commodity_label="Arecanut",
        state="Karnataka",
        to_date=date(2026, 12, 6),
    )
    assert stats["valid_daily"] == 6
    assert stats["outliers_dropped"] == 1
    assert stats["months_output"] == 1
    assert stats["recent_daily_output"] == 2
    assert len(monthly) == 3

    may_2023 = monthly[0]
    assert may_2023["commodity"] == "Areca Nut"
    assert may_2023["market"] == "Shivamogga APMC"
    assert may_2023["arrival_date"] == "2023-05-15"
    assert may_2023["modal_price"] == 45000.0
    assert may_2023["min_price"] == 43000.0
    assert may_2023["max_price"] == 47000.0

    dec_03 = monthly[1]
    assert dec_03["arrival_date"] == "2026-12-03"
    assert dec_03["modal_price"] == 50000.0

    dec_06 = monthly[2]
    assert dec_06["arrival_date"] == "2026-12-06"
    assert dec_06["modal_price"] == 51000.0

    # 3. Seed an existing agmarknet_live row on 2026-12-06 at Shivamogga APMC
    db = SessionMaker()
    try:
        agmarknet.upsert_market_price_record(
            db=db,
            commodity="Areca Nut",
            modal_price_inr=52900.0,
            min_price_inr=49500.0,
            max_price_inr=54500.0,
            market_name="Shivamogga APMC",
            district="Shivamogga",
            state="Karnataka",
            arrival_date=date(2026, 12, 6),
            source="agmarknet_live",
        )
    finally:
        db.close()

    # 4. Ingest historical + recent daily records via /api/markets/ingest-agmarknet with source=ceda_agmarknet_historical
    resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={
            "state": "Karnataka",
            "source": "ceda_agmarknet_historical",
            "upstream_source": "ceda_agmarknet",
            "records": monthly,
        },
        headers={"X-Sync-Key": "test-backfill-sync-key"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "ceda_agmarknet_historical"
    assert body["synced_count"] == 2  # May 2023 + Dec 3 upserted; Dec 6 live row preserved

    db = SessionMaker()
    try:
        live_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.market_name == "Shivamogga APMC",
                models.MarketPriceHistory.arrival_date == date(2026, 12, 6),
            )
            .first()
        )
        assert live_row is not None
        assert live_row.source == "agmarknet_live"
        assert live_row.modal_price_inr == 52900.0

        hist_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.arrival_date == date(2023, 5, 15),
            )
            .first()
        )
        assert hist_row is not None
        assert hist_row.source == "ceda_agmarknet_historical"
        assert hist_row.modal_price_inr == 45000.0

        # purge_synthetic_market_price_history preserves ceda_agmarknet_historical
        assert agmarknet.purge_synthetic_market_price_history(db) == 0
    finally:
        db.close()

    # 5. Verify /api/markets/history returns both the 2023 historical month and 2026 daily dates
    hist_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut", "sync_live": False})
    assert hist_resp.status_code == 200
    h_json = hist_resp.json()
    assert h_json["has_real_data"] is True
    assert h_json["recorded_dates_count"] == 3
    assert [m["label"] for m in h_json["monthly_history"]] == ["May '23", "Dec '26"]
    assert [d["date"] for d in h_json["daily_30d"]] == ["2026-12-03", "2026-12-06"]


def test_daily_30d_momentum_15d_and_multi_apmc_latest_mandis(markets_test_env, monkeypatch):
    """GET /api/markets/history and /api/markets/{commodity} return 30D daily series, 15D momentum, and all latest APMCs."""
    from datetime import timedelta
    from scripts import backfill_historical_agmarknet as backfill

    client, _SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-momentum-key")

    # Verify backfill preserves multi-APMC daily rows in the recent 30-day window without collapsing
    start_day = date(2026, 11, 10)
    recent_ceda_rows = []
    for offset in range(28):
        d = start_day + timedelta(days=offset)
        base_p = 44000.0 + offset * 300.0  # Rising trend up to 52,100
        recent_ceda_rows.append({
            "date": d.isoformat(),
            "market": "Shivamogga APMC",
            "district": "Shivamogga",
            "min_price": base_p - 1500.0,
            "max_price": base_p + 1500.0,
            "modal_price": base_p,
        })
    # Add 2 more Karnataka APMCs on the latest day (2026-12-07)
    latest_d_str = (start_day + timedelta(days=27)).isoformat()
    recent_ceda_rows.extend([
        {
            "date": latest_d_str,
            "market": "Sirsi APMC",
            "district": "Uttara Kannada",
            "min_price": 51000.0,
            "max_price": 55200.0,
            "modal_price": 53800.0,
        },
        {
            "date": latest_d_str,
            "market": "Channagiri APMC",
            "district": "Davanagere",
            "min_price": 49500.0,
            "max_price": 53100.0,
            "modal_price": 51600.0,
        },
    ])
    # Also include an older >60-day historical month that must be excluded from daily_30d
    recent_ceda_rows.append({
        "date": "2024-03-10",
        "min_price": 38000.0,
        "max_price": 41000.0,
        "modal_price": 39500.0,
    })

    prepared, stats = backfill.aggregate_daily_records_to_monthly(
        raw_records=recent_ceda_rows,
        commodity_label="Arecanut",
        state="Karnataka",
        to_date=date(2026, 12, 7),
        recent_cutoff_days=60,
    )
    assert stats["months_output"] == 1
    assert stats["recent_daily_output"] == 30  # 28 days at Shivamogga + 2 extra APMCs on latest day

    resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={
            "state": "Karnataka",
            "source": "ceda_agmarknet_historical",
            "upstream_source": "ceda_agmarknet",
            "records": prepared,
        },
        headers={"X-Sync-Key": "test-momentum-key"},
    )
    assert resp.status_code == 200
    assert resp.json()["synced_count"] == 31

    # Query /api/markets/history
    hist_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut", "sync_live": False})
    assert hist_resp.status_code == 200
    h = hist_resp.json()

    assert len(h["daily_30d"]) == 28  # 28 daily dates, 2024-03-15 monthly aggregate excluded
    assert h["daily_30d"][0]["date"] == "2026-11-10"
    assert h["daily_30d"][-1]["date"] == latest_d_str
    assert h["daily_30d"][-1]["market_count"] == 3

    assert len(h["latest_mandis"]) == 3
    assert [m["market_name"] for m in h["latest_mandis"]] == [
        "Sirsi APMC",
        "Shivamogga APMC",
        "Channagiri APMC",
    ]

    mom = h["momentum_15d"]
    assert mom["has_data"] is True
    assert mom["days_15d"] == 15
    assert mom["days_30d"] == 28
    assert mom["high_15d"] > mom["low_15d"]
    assert mom["pct_change_15d"] > 0
    assert mom["signal"] == "sell"
    assert mom["action_label"] == "Favorable to Sell"

    # Query /api/markets/Areca analytics endpoint
    a_resp = client.get("/api/markets/Areca", params={"language": "en-IN"})
    assert a_resp.status_code == 200
    a = a_resp.json()
    assert len(a["daily_30d"]) == 28
    assert len(a["latest_mandis"]) == 3
    assert len(a["cross_mandi_comparison"]) == 3
    assert a["momentum_15d"]["signal"] == "sell"
    assert a["best_mandi"] == "Sirsi APMC"


def test_sync_agmarknet_local_chunks_75_retries_timeout_and_aggregates(monkeypatch, capsys):
    """sync_agmarknet_local.post_records_to_backend chunks 288 records into batches of 75, uses 90s read timeout, and retries once on ReadTimeout."""
    from scripts import sync_agmarknet_local as sync_script

    records = [
        {
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": f"APMC {idx}",
            "commodity": "Tomato" if idx % 2 == 0 else "Onion",
            "arrival_date": "07/12/2026",
            "min_price": "1800",
            "max_price": "2400",
            "modal_price": "2100",
        }
        for idx in range(288)
    ]

    captured_timeout = []
    batch_sizes = []
    call_count = {"n": 0}

    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise sync_script.httpx.HTTPStatusError(
                    f"HTTP {self.status_code}",
                    request=None,
                    response=self,
                )

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, *args, **kwargs):
            captured_timeout.append(kwargs.get("timeout"))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None):
            call_count["n"] += 1
            batch = (json or {}).get("records") or []
            # Simulate ReadTimeout on first attempt of Batch 1, and HTTP 503 cold start on first attempt of Batch 3
            if call_count["n"] == 1:
                raise sync_script.httpx.ReadTimeout("timed out")
            if call_count["n"] == 4:
                return FakeResp(503, {"detail": "cold start"})
            batch_sizes.append(len(batch))
            return FakeResp(
                200,
                {
                    "live": True,
                    "records_fetched": len(batch),
                    "synced_count": len(batch),
                    "commodities": ["Tomato", "Onion"],
                    "last_synced_at": "2026-12-07T08:00:00",
                },
            )

    monkeypatch.setattr(sync_script.httpx, "Client", FakeClient)

    res = sync_script.post_records_to_backend(
        target_url="https://example.invalid/api/markets/ingest-agmarknet",
        sync_key="secret",
        records=records,
        state="Karnataka",
        retry_delay_seconds=0.0,
    )

    assert len(captured_timeout) == 1
    t = captured_timeout[0]
    assert (t.connect, t.read, t.write, t.pool) == (15.0, 90.0, 30.0, 15.0)
    assert batch_sizes == [75, 75, 75, 63]
    assert call_count["n"] == 6  # 4 batches + 1 ReadTimeout retry + 1 503 retry
    assert res["batches"] == 4
    assert res["synced_count"] == 288
    assert res["commodities_updated"] == 2
    assert res["live"] is True

    stdout = capsys.readouterr().out
    assert "Batch 1/4 relayed: synced_count=75" in stdout
    assert "Batch 4/4 relayed: synced_count=63" in stdout


def test_ingest_agmarknet_records_batches_300_records_without_per_record_queries(markets_test_env):
    """ingest_agmarknet_records prefetches in a single SELECT and executes chunked batch upserts for 300 records."""
    from sqlalchemy import event

    _client, SessionMaker = markets_test_env
    records_300 = [
        {
            "state": "Karnataka",
            "district": f"District {idx % 10}",
            "market": f"APMC Market {idx}",
            "commodity": "Arecanut" if idx % 3 == 0 else ("Tomato" if idx % 3 == 1 else "Onion"),
            "arrival_date": "07/12/2026",
            "min_price": str(2000 + idx),
            "max_price": str(2500 + idx),
            "modal_price": str(2250 + idx),
        }
        for idx in range(300)
    ]

    db = SessionMaker()
    sql_statements = []
    engine = db.get_bind()

    def _count_sql(conn, cursor, statement, parameters, context, executemany):
        sql_statements.append(statement)

    event.listen(engine, "before_cursor_execute", _count_sql)
    try:
        res1 = agmarknet.ingest_agmarknet_records(db=db, records=records_300, state="Karnataka")
        assert res1["live"] is True
        assert res1["synced_count"] == 300
        assert res1["commodities_updated"] == 3
        first_pass_queries = len(sql_statements)
        # Expect far fewer than 300 SQL statements (prefetch + chunked multi-row inserts/updates)
        assert first_pass_queries <= 20, f"Too many SQL queries ({first_pass_queries}): {sql_statements}"

        # Re-ingest updated prices for all 300 records -> bulk CASE updates without N+1 queries
        sql_statements.clear()
        for idx, r in enumerate(records_300):
            r["modal_price"] = str(2350 + idx)
        res2 = agmarknet.ingest_agmarknet_records(db=db, records=records_300, state="Karnataka")
        assert res2["live"] is True
        assert res2["synced_count"] == 300
        second_pass_queries = len(sql_statements)
        assert second_pass_queries <= 25, f"Too many SQL queries on update ({second_pass_queries}): {sql_statements}"

        total_rows = db.query(models.MarketPriceHistory).count()
        assert total_rows == 300
        total_mandis = db.query(models.MandiPrice).count()
        assert total_mandis == 300
    finally:
        event.remove(engine, "before_cursor_execute", _count_sql)
        db.close()


def test_malnad_areca_varieties_normalization_and_filtering(markets_test_env, monkeypatch):
    """All 10 Malnad Areca Nut varieties normalize, store on MarketPriceHistory, filter analytics/history, and keep Pepper separate."""
    from scripts import sync_agmarknet_local as sync_script

    client, SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-areca-variety-key")

    # 1. Verify normalization of all 10 official Karnataka/Malnad Areca varieties and Pepper separation
    expected_pairs = [
        ("rashi idi", "Rashi Idi"),
        ("Rashi Old", "Rashi Old"),
        ("rashi new", "Rashi New"),
        ("Handbette", "Handbette"),
        ("kempgotu", "Kempgotu"),
        ("Chali", "Chali"),
        ("kalvara", "Kalvara"),
        ("b gotu", "B.Gotu"),
        ("Sippegotu", "Sippegotu"),
        ("sippegotu old", "Sippegotu Old"),
    ]
    for raw_v, canonical_v in expected_pairs:
        assert agmarknet.normalize_areca_variety(raw_v) == canonical_v

    assert agmarknet.resolve_canonical_commodity("Pepper") == "Black Pepper"
    assert agmarknet.resolve_canonical_commodity("Pepper garbled") == "Black Pepper"
    assert agmarknet.normalize_areca_variety("Pepper") is None

    # 2. Ingest cooperative society + APMC records with varieties (plus 1 overall Areca mandi without variety & 1 Pepper row)
    raw_feed = [
        {
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": "Sagar / APSCOS",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "rashi idi",
            "arrival_date": "07/12/2026",
            "min_price": "51500",
            "max_price": "55800",
            "modal_price": "54200",
        },
        {
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": "APMC THIRTHAHALLI",
            "commodity": "Arecanut",
            "variety": "Rashi Idi",
            "arrival_date": "07/12/2026",
            "min_price": "51000",
            "max_price": "55200",
            "modal_price": "53600",
        },
        {
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": "MAMCOS Shivamogga",
            "commodity": "Arecanut",
            "variety": "rashi old",
            "arrival_date": "07/12/2026",
            "min_price": "49500",
            "max_price": "53200",
            "modal_price": "51800",
        },
        {
            "state": "Karnataka",
            "district": "Uttara Kannada",
            "market": "TSS Sirsi",
            "commodity": "Arecanut",
            "variety": "Chali",
            "arrival_date": "07/12/2026",
            "min_price": "46000",
            "max_price": "49500",
            "modal_price": "48100",
        },
        {
            "state": "Karnataka",
            "district": "Chitradurga",
            "market": "Holalkere APMC",
            "commodity": "Arecanut",
            "variety": "",
            "arrival_date": "07/12/2026",
            "min_price": "47000",
            "max_price": "51000",
            "modal_price": "49200",
        },
        {
            "state": "Karnataka",
            "district": "Uttara Kannada",
            "market": "TSS Sirsi",
            "commodity": "Pepper",
            "variety": "Malabar",
            "arrival_date": "07/12/2026",
            "min_price": "62000",
            "max_price": "66000",
            "modal_price": "64500",
        },
    ]

    normalized_feed = sync_script.normalize_relay_records(raw_feed)
    assert normalized_feed[0]["variety"] == "Rashi Idi"
    assert normalized_feed[2]["variety"] == "Rashi Old"

    resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": normalized_feed},
        headers={"X-Sync-Key": "test-areca-variety-key"},
    )
    assert resp.status_code == 200
    assert resp.json()["synced_count"] == 6

    db = SessionMaker()
    try:
        sagar_row = (
            db.query(models.MarketPriceHistory)
            .filter(models.MarketPriceHistory.market_name == "Sagar / APSCOS")
            .first()
        )
        assert sagar_row is not None
        assert sagar_row.commodity == "Areca Nut"
        assert sagar_row.variety == "Rashi Idi"

        pepper_row = (
            db.query(models.MarketPriceHistory)
            .filter(models.MarketPriceHistory.commodity == "Black Pepper")
            .first()
        )
        assert pepper_row is not None
        assert pepper_row.modal_price_inr == 64500.0
    finally:
        db.close()

    # 3. Query /api/markets/history with variety=Rashi Idi
    hist_resp = client.get(
        "/api/markets/history",
        params={"commodity": "Areca Nut", "variety": "Rashi Idi", "sync_live": False},
    )
    assert hist_resp.status_code == 200
    h = hist_resp.json()
    assert h["selected_variety"] == "Rashi Idi"
    assert h["variety_fallback_used"] is False
    assert [v["variety"] for v in h["available_varieties"][:10]] == list(agmarknet.ARECA_MALNAD_VARIETIES)

    by_var = {v["variety"]: v for v in h["available_varieties"]}
    assert by_var["Rashi Idi"]["has_data"] is True
    assert by_var["Rashi Idi"]["modal_price"] == 53900.0  # avg of 54200 & 53600
    assert by_var["Rashi Old"]["modal_price"] == 51800.0
    assert by_var["Chali"]["modal_price"] == 48100.0
    assert by_var["Kalvara"]["has_data"] is False

    # Cross-mandi comparison includes Rashi Idi mandis + fallback overall mandi (Holalkere), excludes Chali/Rashi Old
    mandi_names = {m["market_name"]: m for m in h["latest_mandis"]}
    assert "Sagar / APSCOS" in mandi_names
    assert "APMC THIRTHAHALLI" in mandi_names
    assert "Holalkere APMC" in mandi_names
    assert mandi_names["Holalkere APMC"]["is_variety_fallback"] is True
    assert "TSS Sirsi" not in mandi_names
    assert "MAMCOS Shivamogga" not in mandi_names

    # 4. Query /api/markets/Areca?variety=Rashi Idi filters summary cards cleanly
    a_resp = client.get("/api/markets/Areca", params={"variety": "Rashi Idi", "language": "en-IN"})
    assert a_resp.status_code == 200
    a = a_resp.json()
    assert a["selected_variety"] == "Rashi Idi"
    assert a["best_mandi"] == "Sagar / APSCOS"
    assert a["highest_modal_price"] == 54200.0
    assert a["state_avg_modal_price"] == 53900.0
    assert len(a["available_varieties"]) == 10

    # 5. Unreported Malnad variety falls back cleanly to overall Areca Nut
    fallback_resp = client.get("/api/markets/Areca", params={"variety": "Kalvara", "language": "en-IN"})
    assert fallback_resp.status_code == 200
    fb = fallback_resp.json()
    assert fb["selected_variety"] == "Kalvara"
    assert fb["variety_fallback_used"] is True
    assert len(fb["cross_mandi_comparison"]) == 5


def test_per_mandi_15d_and_30d_drilldown_history(markets_test_env, monkeypatch):
    """GET /api/markets/mandi-history and /api/markets/history?market_name=... return 15D and 30D chronological daily series."""
    from datetime import timedelta

    client, _SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-mandi-drill-key")

    start_d = date(2026, 11, 8)
    records = []
    for offset in range(30):
        d = start_d + timedelta(days=offset)
        th_modal = 50000 + offset * 150
        records.append({
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": "APMC THIRTHAHALLI",
            "commodity": "Arecanut",
            "variety": "Rashi Idi",
            "arrival_date": d.isoformat(),
            "min_price": str(th_modal - 1200),
            "max_price": str(th_modal + 1200),
            "modal_price": str(th_modal),
        })
        sh_modal = 47000 + offset * 80
        records.append({
            "state": "Karnataka",
            "district": "Shivamogga",
            "market": "Shikaripura APMC",
            "commodity": "Arecanut",
            "variety": "Chali",
            "arrival_date": d.isoformat(),
            "min_price": str(sh_modal - 900),
            "max_price": str(sh_modal + 900),
            "modal_price": str(sh_modal),
        })

    ingest_resp = client.post(
        "/api/markets/ingest-agmarknet",
        json={"state": "Karnataka", "records": records},
        headers={"X-Sync-Key": "test-mandi-drill-key"},
    )
    assert ingest_resp.status_code == 200
    assert ingest_resp.json()["synced_count"] == 60

    # 30-day drill-down for APMC THIRTHAHALLI
    resp_30 = client.get(
        "/api/markets/mandi-history",
        params={
            "commodity": "Areca Nut",
            "market_name": "APMC THIRTHAHALLI",
            "days": 30,
            "variety": "Rashi Idi",
        },
    )
    assert resp_30.status_code == 200
    d30 = resp_30.json()
    assert d30["market_name"] == "APMC THIRTHAHALLI"
    assert d30["district"] == "Shivamogga"
    assert d30["selected_variety"] == "Rashi Idi"
    assert d30["variety_fallback_used"] is False
    assert d30["count"] == 30
    assert d30["history"][0]["arrival_date"] == "2026-11-08"
    assert d30["history"][-1]["arrival_date"] == "2026-12-07"
    assert d30["history"][0]["modal_price_inr"] == 50000.0
    assert d30["history"][-1]["modal_price_inr"] == 54350.0
    assert d30["momentum_15d"]["has_data"] is True
    assert d30["momentum_15d"]["pct_change_15d"] > 0

    # 15-day drill-down via /api/markets/history?market_name=...
    resp_15 = client.get(
        "/api/markets/history",
        params={
            "commodity": "Areca Nut",
            "market_name": "Shikaripura APMC",
            "days": 15,
        },
    )
    assert resp_15.status_code == 200
    d15 = resp_15.json()
    assert d15["market_name"] == "Shikaripura APMC"
    assert d15["count"] == 15
    assert d15["history"][0]["arrival_date"] == "2026-11-23"
    assert d15["history"][-1]["arrival_date"] == "2026-12-07"
    assert d15["history"][-1]["variety"] == "Chali"


def test_areca_nut_renamed_in_list_and_analytics(markets_test_env):
    """Commodity is renamed to 'Areca Nut' across /api/markets/commodities/list, /api/commodities/ticker, and analytics."""
    client, _ = markets_test_env

    list_resp = client.get("/api/markets/commodities/list", params={"language": "en-IN"})
    assert list_resp.status_code == 200
    names = [c["name"] for c in list_resp.json()]
    assert "Areca Nut" in names
    assert "Areca Nut (Chali)" not in names

    ticker_resp = client.get("/api/commodities/ticker", params={"language": "en-IN"})
    assert ticker_resp.status_code == 200
    t_names = [c["name"] for c in ticker_resp.json()]
    assert "Areca Nut" in t_names
    assert "Areca Nut (Chali)" not in t_names

    analytics_resp = client.get("/api/markets/Areca%20Nut", params={"language": "en-IN"})
    assert analytics_resp.status_code == 200
    assert analytics_resp.json()["commodity"]["name"] == "Areca Nut"


def test_mandi_varieties_endpoint_scopes_to_mandi_and_filters_junk(markets_test_env):
    """GET /api/markets/mandi-varieties returns only valid varieties recorded in that mandi (no 'api', no missing varieties)."""
    client, SessionMaker = markets_test_env
    db = SessionMaker()
    try:
        rows = [
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Rashi",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 5),
                year=2026,
                month=12,
                modal_price_inr=51200.0,
                min_price_inr=47000.0,
                max_price_inr=53500.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            ),
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Chali",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 4),
                year=2026,
                month=12,
                modal_price_inr=38500.0,
                min_price_inr=34000.0,
                max_price_inr=41000.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            ),
            # Junk variety string 'api' must be filtered out
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="api",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 5),
                year=2026,
                month=12,
                modal_price_inr=45000.0,
                min_price_inr=42000.0,
                max_price_inr=47000.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            ),
            # Variety in a different mandi must NOT appear under Shivamogga APMC
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Kalvara",
                market_name="Sirsi APMC",
                district="Uttara Kannada",
                state="Karnataka",
                arrival_date=date(2026, 12, 5),
                year=2026,
                month=12,
                modal_price_inr=44000.0,
                min_price_inr=41000.0,
                max_price_inr=46000.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            ),
        ]
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    resp = client.get(
        "/api/markets/mandi-varieties",
        params={"commodity": "Areca Nut", "market_name": "Shivamogga APMC"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["commodity"] == "Areca Nut"
    assert body["market_name"] == "Shivamogga APMC"
    assert body["district"] == "Shivamogga"
    assert body["latest_date"] == "2026-12-05"
    var_names = [v["variety"] for v in body["varieties"]]
    assert var_names == ["Rashi", "Chali"]
    assert "api" not in [v.lower() for v in var_names]
    assert "Kalvara" not in var_names
    assert body["varieties"][0]["min_price"] == 47000.0
    assert body["varieties"][0]["modal_price"] == 51200.0
    assert body["varieties"][0]["max_price"] == 53500.0


def test_mandi_variety_analytics_1y_6y_outliers_forecast_advice_and_history(markets_test_env):
    """GET /api/markets/mandi-variety-analytics scopes 1Y/6Y charts, sanitizes >120k outliers, computes forecast & advice, and returns 15/30d history."""
    from datetime import timedelta

    client, SessionMaker = markets_test_env
    db = SessionMaker()
    try:
        rows = []
        # Seed 24 monthly points (2024-01 to 2025-12) for Shivamogga APMC + Rashi
        for m_idx in range(24):
            yr = 2024 + (m_idx // 12)
            mo = (m_idx % 12) + 1
            base = 46000.0 + (3000.0 if mo in (5, 6, 7) else (-2000.0 if mo in (11, 12, 1) else 0.0))
            rows.append(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Rashi",
                    market_name="Shivamogga APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=date(yr, mo, 15),
                    year=yr,
                    month=mo,
                    modal_price_inr=base,
                    min_price_inr=base - 2500.0,
                    max_price_inr=base + 2500.0,
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )
        # Seed 35 recent daily points in Nov-Dec 2026 + an outlier > 1,20,000 max_price and an outlier modal > 1,20,000
        start_d = date(2026, 11, 1)
        for offset in range(35):
            d = start_d + timedelta(days=offset)
            modal_p = 49000.0 + offset * 120.0
            max_p = 475000.0 if offset == 10 else modal_p + 1800.0  # Clerical typo outlier on max_price
            rows.append(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Rashi",
                    market_name="Shivamogga APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=modal_p,
                    min_price_inr=modal_p - 1800.0,
                    max_price_inr=max_p,
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )
        # Corrupt row with modal_price > 1,20,000 must be dropped completely
        rows.append(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Rashi",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 10, 20),
                year=2026,
                month=10,
                modal_price_inr=510000.0,
                min_price_inr=490000.0,
                max_price_inr=530000.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            )
        )
        # Different variety / different mandi rows that must NOT leak into Shivamogga + Rashi
        rows.append(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Sippegotu",
                market_name="Shivamogga APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 5),
                year=2026,
                month=12,
                modal_price_inr=14000.0,
                min_price_inr=12000.0,
                max_price_inr=15500.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            )
        )
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    resp = client.get(
        "/api/markets/mandi-variety-analytics",
        params={
            "commodity": "Areca Nut",
            "market_name": "Shivamogga APMC",
            "variety": "Rashi",
            "language": "en-IN",
        },
    )
    assert resp.status_code == 200
    d = resp.json()
    assert d["has_data"] is True
    assert d["commodity"] == "Areca Nut"
    assert d["market_name"] == "Shivamogga APMC"
    assert d["variety"] == "Rashi"
    assert d["latest_date"] == "2026-12-05"

    # Outlier sanitization: no rate in 1Y, 6Y, or 30D history may exceed 1,20,000
    for pt in d["series_1y"]:
        assert pt["min_price_inr"] <= 120000.0
        assert pt["modal_price_inr"] <= 120000.0
        assert pt["max_price_inr"] <= 120000.0
        assert pt["date"] != "2026-10-20"
    for pt in d["series_6y"]:
        assert pt["modal_price_inr"] <= 120000.0
        assert pt["max_price_inr"] <= 120000.0

    # 1Y contains only 2025-12-05 .. 2026-12-05 observations; 6Y contains multi-year monthly curve
    assert len(d["series_1y"]) == 36  # Dec 2025 + 35 days in Nov-Dec 2026 (2026-10-20 outlier dropped)
    assert len(d["series_6y"]) == 26  # 24 months in 2024-2025 + Nov/Dec 2026

    # 15-30D history table contains latest 30 days strictly for Shivamogga + Rashi
    assert len(d["history_30d"]) == 30
    assert d["history_30d"][-1]["date"] == "2026-12-05"
    assert d["history_30d"][-1]["modal_price_inr"] == 53080.0

    # Forecast & Advice & Suggestion
    pf = d["price_forecast"]
    assert pf["available"] is True
    assert pf["anchor_modal_inr"] == 53080.0
    adv = d["advice_suggestion"]
    assert adv["recommendation"] in {"sell", "hold", "stagger_sell"}
    assert adv["action_label"]
    assert adv["summary"]
    assert len(adv["peak_selling_months"]) == 3
    assert len(adv["off_peak_months"]) == 3
    assert 0.0 <= adv["current_price_percentile"] <= 100.0
    assert adv["one_year_stats"]["observations"] == 36
    assert adv["six_year_stats"]["months_count"] == 26
    assert len(adv["bullets"]) >= 3


def test_generalized_multi_crop_drilldown_endpoints_and_single_variety_autoskip(markets_test_env):
    """Generalized slug routes work for Paddy, Pepper, and Areca Nut, including single-variety auto_skip_to_variety."""
    from datetime import timedelta

    client, SessionMaker = markets_test_env
    db = SessionMaker()
    try:
        rows = []
        # Paddy at Gangavathi APMC -> 2 varieties (Sona Masuri, IR-64)
        start_d = date(2026, 11, 15)
        for offset in range(20):
            d = start_d + timedelta(days=offset)
            rows.append(
                models.MarketPriceHistory(
                    commodity="Paddy (Fine)",
                    variety="Sona Masuri",
                    market_name="Gangavathi APMC",
                    district="Koppal",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=2400.0 + offset * 10.0,
                    min_price_inr=2250.0 + offset * 10.0,
                    max_price_inr=2550.0 + offset * 10.0,
                    source="agmarknet_live",
                    recorded_at=utc_now(),
                )
            )
        rows.append(
            models.MarketPriceHistory(
                commodity="Paddy (Fine)",
                variety="IR-64",
                market_name="Gangavathi APMC",
                district="Koppal",
                state="Karnataka",
                arrival_date=date(2026, 12, 4),
                year=2026,
                month=12,
                modal_price_inr=2150.0,
                min_price_inr=2000.0,
                max_price_inr=2250.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        # Paddy at Sindhanur APMC -> ONLY 1 valid variety (Sona Masuri) + junk 'api' -> auto_skip_to_variety = 'Sona Masuri'
        rows.append(
            models.MarketPriceHistory(
                commodity="Paddy (Fine)",
                variety="Sona Masuri",
                market_name="Sindhanur APMC",
                district="Raichur",
                state="Karnataka",
                arrival_date=date(2026, 12, 4),
                year=2026,
                month=12,
                modal_price_inr=2510.0,
                min_price_inr=2380.0,
                max_price_inr=2650.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        rows.append(
            models.MarketPriceHistory(
                commodity="Paddy (Fine)",
                variety="api",
                market_name="Sindhanur APMC",
                district="Raichur",
                state="Karnataka",
                arrival_date=date(2026, 12, 4),
                year=2026,
                month=12,
                modal_price_inr=2490.0,
                min_price_inr=2300.0,
                max_price_inr=2600.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        # Black Pepper at Madikeri APMC -> untagged general only -> auto_skip_to_variety = 'General'
        rows.append(
            models.MarketPriceHistory(
                commodity="Black Pepper",
                variety="",
                market_name="Madikeri APMC",
                district="Kodagu",
                state="Karnataka",
                arrival_date=date(2026, 12, 4),
                year=2026,
                month=12,
                modal_price_inr=64200.0,
                min_price_inr=61000.0,
                max_price_inr=66800.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    # Verify clean display_name in /api/markets/commodities/list
    list_resp = client.get("/api/markets/commodities/list", params={"language": "en-IN"})
    assert list_resp.status_code == 200
    by_name = {c["name"]: c for c in list_resp.json()}
    assert by_name["Paddy (Fine)"]["display_name"] == "Paddy"
    assert by_name["Areca Nut"]["display_name"] == "Areca Nut"

    # Level 1: GET /api/markets/paddy/mandis
    l1_resp = client.get("/api/markets/paddy/mandis")
    assert l1_resp.status_code == 200
    l1 = l1_resp.json()
    assert l1["commodity"] == "Paddy (Fine)"
    assert l1["display_name"] == "Paddy"
    assert l1["mandis_count"] == 2
    assert {m["market_name"] for m in l1["mandis"]} == {"Gangavathi APMC", "Sindhanur APMC"}

    # Level 2 (2 varieties -> no auto-skip)
    l2_multi = client.get("/api/markets/paddy/mandis/gangavathi-apmc/varieties")
    assert l2_multi.status_code == 200
    m_multi = l2_multi.json()
    assert m_multi["market_name"] == "Gangavathi APMC"
    assert m_multi["auto_skip_to_variety"] is None
    assert [v["variety"] for v in m_multi["varieties"]] == ["Sona Masuri", "IR-64"]

    # Level 2 (1 valid variety + junk 'api' -> auto-skips to 'Sona Masuri')
    l2_single = client.get("/api/markets/paddy/mandis/sindhanur-apmc/varieties")
    assert l2_single.status_code == 200
    m_single = l2_single.json()
    assert m_single["auto_skip_to_variety"] == "Sona Masuri"
    assert [v["variety"] for v in m_single["varieties"]] == ["Sona Masuri"]

    # Level 2 (untagged-only Black Pepper -> auto-skips to 'General')
    l2_pepper = client.get("/api/markets/black-pepper/mandis/madikeri-apmc/varieties")
    assert l2_pepper.status_code == 200
    assert l2_pepper.json()["auto_skip_to_variety"] == "General"

    # Level 3: GET /api/markets/paddy/mandis/gangavathi-apmc/varieties/sona-masuri
    l3_resp = client.get("/api/markets/paddy/mandis/gangavathi-apmc/varieties/sona-masuri", params={"language": "en-IN"})
    assert l3_resp.status_code == 200
    l3 = l3_resp.json()
    assert l3["has_data"] is True
    assert l3["display_name"] == "Paddy"
    assert l3["market_name"] == "Gangavathi APMC"
    assert l3["variety"] == "Sona Masuri"
    assert len(l3["series_1y"]) == 20
    assert len(l3["history_30d"]) == 20
    assert l3["advice_suggestion"]["recommendation"] in {"sell", "hold", "stagger_sell"}


def test_relative_median_outlier_guard_across_low_and_high_value_crops(markets_test_env):
    """Relative median guard catches >3.5x spikes and <0.2x drops on low-value grains (Paddy ~2400) as well as high-value crops."""
    from datetime import timedelta

    client, SessionMaker = markets_test_env
    db = SessionMaker()
    try:
        rows = []
        start_d = date(2026, 11, 1)
        for offset in range(12):
            d = start_d + timedelta(days=offset)
            rows.append(
                models.MarketPriceHistory(
                    commodity="Paddy (Fine)",
                    variety="Sona Masuri",
                    market_name="Koppal APMC",
                    district="Koppal",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=2400.0 + offset * 20.0,
                    min_price_inr=2250.0,
                    max_price_inr=25500.0 if offset == 5 else 2600.0,  # 10x clerical typo on max_price (still < 120k!)
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )
        # Extreme > 3.5x spike on modal_price (12,000 vs 2,500 median) -> must be dropped
        rows.append(
            models.MarketPriceHistory(
                commodity="Paddy (Fine)",
                variety="Sona Masuri",
                market_name="Koppal APMC",
                district="Koppal",
                state="Karnataka",
                arrival_date=date(2026, 11, 20),
                year=2026,
                month=11,
                modal_price_inr=12000.0,
                min_price_inr=11000.0,
                max_price_inr=13000.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            )
        )
        # Extreme < 0.2x drop on modal_price (250 vs 2,500 median) -> must be dropped
        rows.append(
            models.MarketPriceHistory(
                commodity="Paddy (Fine)",
                variety="Sona Masuri",
                market_name="Koppal APMC",
                district="Koppal",
                state="Karnataka",
                arrival_date=date(2026, 11, 21),
                year=2026,
                month=11,
                modal_price_inr=250.0,
                min_price_inr=200.0,
                max_price_inr=300.0,
                source="agmarknet_official_csv",
                recorded_at=utc_now(),
            )
        )
        db.add_all(rows)
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/markets/paddy/mandis/koppal-apmc/varieties/sona-masuri")
    assert resp.status_code == 200
    d = resp.json()
    assert d["has_data"] is True
    assert len(d["series_1y"]) == 12
    dates = {pt["date"] for pt in d["series_1y"]}
    assert "2026-11-20" not in dates
    assert "2026-11-21" not in dates
    for pt in d["series_1y"]:
        assert 1000.0 <= pt["max_price_inr"] <= 3500.0


def test_paddy_outlier_bounds_and_mandi_varieties_endpoint(markets_test_env, monkeypatch):
    """Paddy prices outside ₹1,200–₹4,800/q are rejected and real normalized Paddy varieties appear in drill-down."""
    from datetime import timedelta

    client, SessionMaker = markets_test_env
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-paddy-key")

    # 1. Live ingest rejects out-of-bounds Paddy records (200, 5800, 6800, 8750, 24000)
    bad_ingest = client.post(
        "/api/markets/ingest-agmarknet",
        json={
            "state": "Karnataka",
            "records": [
                {"state": "Karnataka", "district": "Bengaluru", "market": "Bengaluru APMC", "commodity": "Paddy(Common)", "variety": "Paddy", "arrival_date": "07/12/2026", "min_price": "8500", "max_price": "9000", "modal_price": "8750"},
                {"state": "Karnataka", "district": "Bidar", "market": "Bidar APMC", "commodity": "Paddy(Common)", "variety": "Sona", "arrival_date": "07/12/2026", "min_price": "6500", "max_price": "7000", "modal_price": "6800"},
                {"state": "Karnataka", "district": "Raichur", "market": "Sindhanur APMC", "commodity": "Paddy(Common)", "variety": "Sona", "arrival_date": "07/12/2026", "min_price": "5600", "max_price": "6000", "modal_price": "5800"},
                {"state": "Karnataka", "district": "Davanagere", "market": "Harihara APMC", "commodity": "Paddy(Common)", "variety": "Paddy RNR new", "arrival_date": "07/12/2026", "min_price": "2400", "max_price": "24000", "modal_price": "24000"},
                {"state": "Karnataka", "district": "Koppal", "market": "Gangavathi APMC", "commodity": "Paddy(Common)", "variety": "Paddy Medium", "arrival_date": "07/12/2026", "min_price": "150", "max_price": "250", "modal_price": "200"},
            ],
        },
        headers={"X-Sync-Key": "test-paddy-key"},
    )
    assert bad_ingest.status_code == 200
    assert bad_ingest.json()["synced_count"] == 0

    # 2. Seed pre-existing out-of-bounds DB rows + valid multi-variety Paddy rows for Gangavathi APMC
    db = SessionMaker()
    try:
        for idx, (mkt, dist, bad_p) in enumerate([
            ("Bengaluru APMC", "Bengaluru", 8750.0),
            ("Bidar APMC", "Bidar", 6800.0),
            ("Sindhanur APMC", "Raichur", 5800.0),
            ("Harihara APMC", "Davanagere", 24000.0),
            ("Karkala APMC", "Udupi", 200.0),
        ]):
            db.add(
                models.MarketPriceHistory(
                    commodity="Paddy (Fine)",
                    variety="Common Paddy",
                    market_name=mkt,
                    district=dist,
                    state="Karnataka",
                    arrival_date=date(2026, 12, 5 + (idx % 2)),
                    year=2026,
                    month=12,
                    modal_price_inr=bad_p,
                    min_price_inr=bad_p,
                    max_price_inr=bad_p,
                    source="agmarknet_official_csv",
                    recorded_at=utc_now(),
                )
            )

        sample_varieties = [
            ("Paddy Medium", 2450.0),
            ("Paddy RNR new", 2680.0),
            ("Sona", 2790.0),
            ("Sanna Bhatta", 2950.0),
            ("Paddy", 2320.0),
            ("Sona Mahsuri", 2810.0),
            ("I.R. 64", 2290.0),
        ]
        for day_off in range(5):
            d = date(2026, 12, 1) + timedelta(days=day_off)
            for raw_var, base_p in sample_varieties:
                db.add(
                    models.MarketPriceHistory(
                        commodity="Paddy (Fine)",
                        variety=raw_var,
                        market_name="Gangavathi APMC",
                        district="Koppal",
                        state="Karnataka",
                        arrival_date=d,
                        year=d.year,
                        month=d.month,
                        modal_price_inr=base_p + day_off * 10.0,
                        min_price_inr=base_p - 150.0,
                        max_price_inr=base_p + 200.0,
                        source="agmarknet_official_csv",
                        recorded_at=utc_now(),
                    )
                )
        db.commit()
    finally:
        db.close()

    # Cross-Mandi Comparison excludes Bengaluru(8750), Bidar(6800), Sindhanur(5800), Harihara(24000), Karkala(200)
    l1_resp = client.get("/api/markets/paddy/mandis")
    assert l1_resp.status_code == 200
    l1 = l1_resp.json()
    assert [m["market_name"] for m in l1["mandis"]] == ["Gangavathi APMC"]
    assert 1200.0 <= l1["mandis"][0]["modal_price"] <= 4800.0

    # Level 2 returns all normalized real Paddy varieties with min/modal/max prices
    l2_resp = client.get("/api/markets/paddy/mandis/gangavathi-apmc/varieties")
    assert l2_resp.status_code == 200
    l2 = l2_resp.json()
    returned_vars = {v["variety"]: v for v in l2["varieties"]}
    for expected_v in ("Paddy Medium", "RNR Paddy", "Sona", "Sanna Bhatta", "Common Paddy", "Sona Masuri", "IR-64"):
        assert expected_v in returned_vars
        assert 1200.0 <= returned_vars[expected_v]["min_price"] <= returned_vars[expected_v]["modal_price"] <= returned_vars[expected_v]["max_price"] <= 4800.0

    # Level 3 drill-down works on normalized variety slug (e.g. rnr-paddy, common-paddy)
    l3_resp = client.get("/api/markets/paddy/mandis/gangavathi-apmc/varieties/rnr-paddy")
    assert l3_resp.status_code == 200
    l3 = l3_resp.json()
    assert l3["has_data"] is True
    assert l3["variety"] == "RNR Paddy"
    assert len(l3["series_1y"]) == 5
    assert len(l3["history_30d"]) == 5


def test_configurable_data_gov_base_url_env_override(markets_test_env, monkeypatch):
    """DATA_GOV_BASE_URL defaults to api.data.gov.in and can be overridden via env var."""
    client, _SessionMaker = markets_test_env
    assert agmarknet.DATA_GOV_BASE_URL == "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"

    custom_url = "https://agmarknet-proxy.example.workers.dev/resource/custom"
    captured_urls = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "records": [
                    {
                        "state": "Karnataka",
                        "district": "Shivamogga",
                        "market": "Shivamogga APMC",
                        "commodity": "Arecanut(Betelnut/Supari)",
                        "arrival_date": agmarknet.get_ist_today().strftime("%d/%m/%Y"),
                        "min_price": "49000",
                        "max_price": "53000",
                        "modal_price": "51500",
                    }
                ]
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            captured_urls.append(url)
            return FakeResp()

    monkeypatch.setenv("DATA_GOV_BASE_URL", custom_url)
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-custom-url-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    resp = client.post("/api/markets/sync-live")
    assert resp.status_code == 200
    assert resp.json()["live"] is True
    assert captured_urls == [custom_url]


def test_neon_first_get_markets_paths_never_stall_on_live_fetches(markets_test_env, monkeypatch):
    """GET /api/markets/* read paths serve directly from Neon PostgreSQL without synchronous live network fetches."""
    from datetime import timedelta

    client, SessionMaker = markets_test_env
    http_calls = []

    class FailIfCalledClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            http_calls.append(("GET", url))
            raise AssertionError(f"Unexpected synchronous GET during page load: {url}")

        def post(self, url, data=None):
            http_calls.append(("POST", url))
            raise AssertionError(f"Unexpected synchronous POST during page load: {url}")

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-neon-first-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FailIfCalledClient)

    # 1. Even on empty DB, user GET page loads do not stall on synchronous data.gov.in / e-NAM fetches
    assert client.get("/api/markets/Areca", params={"language": "en-IN"}).status_code == 200
    assert client.get("/api/markets/history", params={"commodity": "Areca Nut"}).status_code == 200
    assert http_calls == []

    # 2. Seed Neon rows within last 7 days -> all GET /api/markets/* read paths serve directly from DB
    db = SessionMaker()
    try:
        recent_d = agmarknet.get_ist_today() - timedelta(days=2)
        agmarknet.upsert_market_price_record(
            db=db,
            commodity="Areca Nut",
            variety="Rashi",
            modal_price_inr=52200.0,
            min_price_inr=49500.0,
            max_price_inr=54100.0,
            market_name="Shivamogga APMC",
            district="Shivamogga",
            state="Karnataka",
            arrival_date=recent_d,
            source="agmarknet_live",
        )
        assert agmarknet.has_recent_neon_rows(db, state="Karnataka", days=7) is True
        # sync_if_stale also skips network fetch when Neon has rows within 7 days
        sync_skip = agmarknet.sync_if_stale(db, state="Karnataka")
        assert sync_skip["skipped"] is True
        assert sync_skip["reason"] == "fresh_neon_cache"
    finally:
        db.close()

    for path, params in [
        ("/api/markets/Areca", {"language": "en-IN"}),
        ("/api/markets/history", {"commodity": "Areca Nut"}),
        ("/api/markets/areca-nut/mandis", {}),
        ("/api/markets/mandi-varieties", {"commodity": "Areca Nut", "market_name": "Shivamogga APMC"}),
        ("/api/markets/mandi-variety-analytics", {"commodity": "Areca Nut", "market_name": "Shivamogga APMC", "variety": "Rashi"}),
    ]:
        r = client.get(path, params=params)
        assert r.status_code == 200, f"{path} failed: {r.text}"
    assert http_calls == []


def test_30_min_circuit_breaker_on_connection_refused_stops_retries_and_log_spam(markets_test_env, monkeypatch, caplog):
    """Connection-refused from api.data.gov.in opens a 30-min circuit breaker, blocking repeat retries & log spam."""
    import logging

    _client, SessionMaker = markets_test_env
    http_calls = []
    fake_now = {"t": 1000.0}
    should_fail = {"flag": True}

    monkeypatch.setattr(agmarknet.time, "monotonic", lambda: fake_now["t"])
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-cb-key")

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "records": [
                    {
                        "state": "Karnataka",
                        "district": "Shivamogga",
                        "market": "Shivamogga APMC",
                        "commodity": "Arecanut(Betelnut/Supari)",
                        "arrival_date": agmarknet.get_ist_today().strftime("%d/%m/%Y"),
                        "min_price": "50000",
                        "max_price": "54000",
                        "modal_price": "52000",
                    }
                ]
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            http_calls.append(("GET", url))
            if should_fail["flag"]:
                raise agmarknet.httpx.ConnectError("[Errno 111] Connection refused")
            return FakeResp()

        def post(self, url, data=None):
            http_calls.append(("POST", url))
            raise agmarknet.httpx.ConnectError("[Errno 111] e-NAM Connection refused")

    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    db = SessionMaker()
    try:
        with caplog.at_level(logging.WARNING, logger="agmarknet"):
            # 1st attempt: hits data.gov.in + e-NAM fallback, trips 30-minute circuit breaker
            res1 = agmarknet.sync_if_stale(db, state="Karnataka")
            assert res1["live"] is False
            assert res1["status"] == "upstream_blocked"
            assert res1["circuit_breaker_open"] is True
            assert agmarknet.is_data_gov_circuit_open() is True
            assert len(http_calls) == 2

            warn_count_after_first = sum(1 for r in caplog.records if "CircuitBreaker" in r.message or "network error" in r.message)
            assert warn_count_after_first >= 1

            # Subsequent attempts within 30 minutes do NOT call data.gov.in/e-NAM or spam logs
            fake_now["t"] += 600.0  # +10 min
            res2 = agmarknet.sync_if_stale(db, state="Karnataka")
            res3 = agmarknet.fetch_and_sync_agmarknet_prices(db, state="Karnataka")
            assert res2["skipped"] is True
            assert res2["status"] == "upstream_blocked"
            assert res3["live"] is False
            assert res3["status"] == "upstream_blocked"
            assert res3["circuit_breaker_open"] is True
            assert len(http_calls) == 2  # Still 2: zero retries during cooldown
            warn_count_after_repeat = sum(1 for r in caplog.records if "CircuitBreaker" in r.message or "network error" in r.message)
            assert warn_count_after_repeat == warn_count_after_first

            # After 30 minutes elapse, circuit breaker closes and allows retry
            fake_now["t"] += 1201.0  # total +30m 1s
            assert agmarknet.is_data_gov_circuit_open() is False
            should_fail["flag"] = False
            res4 = agmarknet.fetch_and_sync_agmarknet_prices(db, state="Karnataka")
            assert res4["live"] is True
            assert res4["status"] == "synced"
            assert res4["synced_count"] == 1
            assert agmarknet.is_data_gov_circuit_open() is False
    finally:
        db.close()


