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
                name="Areca Nut (Chali)",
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

    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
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
        ("Arecanut", "Areca Nut (Chali)"),
        ("Arecanut(Betelnut/Supari)", "Areca Nut (Chali)"),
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
    resp_empty = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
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
                commodity="Areca Nut (Chali)",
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
                commodity="Areca Nut (Chali)",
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
                commodity="Areca Nut (Chali)",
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
        resp_hist = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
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
    assert "Areca Nut (Chali)" in diag["commodities"]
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
                models.MarketPriceHistory.commodity == "Areca Nut (Chali)",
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

    hist_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)", "sync_live": False})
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
    assert "Areca Nut (Chali)" in res["commodities"]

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
        "Areca Nut (Chali)",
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
                models.MarketPriceHistory.commodity == "Areca Nut (Chali)",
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
            models.MarketPriceHistory.commodity == "Areca Nut (Chali)",
            models.MarketPriceHistory.market_name == "Channagiri APMC",
            models.MarketPriceHistory.arrival_date == date(2026, 12, 7),
        ).all()
        assert len(rows) == 1
        assert rows[0].min_price_inr == 46000.0
        assert rows[0].max_price_inr == 55000.0
        assert rows[0].modal_price_inr == 53000.0
    finally:
        db.close()
