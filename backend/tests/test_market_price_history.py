"""Tests for DB-backed MarketPriceHistory, Agmarknet batch sync, alias mapping, and /api/markets/sync-live."""
import asyncio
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
from database import utc_now  # noqa: E402
from main import app  # noqa: E402
from routers import alerts  # noqa: E402
from services import agmarknet  # noqa: E402


@pytest.fixture()
def markets_test_env(monkeypatch):
    """Isolated in-memory SQLite DB for testing MarketPriceHistory and Agmarknet sync."""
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


def test_market_history_returns_db_backed_non_repeating_series(markets_test_env):
    """GET /api/markets/history returns realistic non-repeating DB records from MarketPriceHistory."""
    client, SessionMaker = markets_test_env

    resp_areca = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
    assert resp_areca.status_code == 200
    data_areca = resp_areca.json()

    assert data_areca["commodity"] == "Areca Nut (Chali)"
    assert data_areca["data_source"] == agmarknet.HISTORICAL_SOURCE_LABEL
    assert data_areca["has_live_sync"] is False
    history = data_areca["history"]
    assert len(history) >= 70
    assert len(data_areca["monthly_pattern"]) == 12

    db = SessionMaker()
    try:
        db_count = (
            db.query(models.MarketPriceHistory)
            .filter(models.MarketPriceHistory.commodity == "Areca Nut (Chali)")
            .count()
        )
        assert db_count == len(history)
    finally:
        db.close()

    peak_2021 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2021)
    peak_2023 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2023)
    peak_2024 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2024)
    assert peak_2023 > peak_2021
    assert peak_2023 > peak_2024

    resp_ginger = client.get("/api/markets/history", params={"commodity": "Ginger (Fresh)"})
    assert resp_ginger.status_code == 200
    ginger_hist = resp_ginger.json()["history"]
    ginger_2022_may = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2022 and p["month"] == 5)
    ginger_2023_jul = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2023 and p["month"] == 7)
    ginger_2025_jul = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2025 and p["month"] == 7)
    assert ginger_2023_jul > ginger_2022_may * 2
    assert ginger_2023_jul > ginger_2025_jul * 1.8


def test_market_history_updates_on_batch_agmarknet_ingestion(markets_test_env, monkeypatch):
    """Batch sync (filters[state]=Karnataka, limit=500) maps aliases, stores source='agmarknet_live', and updates ticker/chart."""
    client, SessionMaker = markets_test_env
    now = utc_now()

    # Seed baseline history first
    initial_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
    assert initial_resp.status_code == 200
    assert initial_resp.json()["data_source"] == agmarknet.HISTORICAL_SOURCE_LABEL

    captured_params = []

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
                        "arrival_date": "07/12/2026",
                        "min_price": "49800",
                        "max_price": "54200",
                        "modal_price": "52400",
                    },
                    {
                        "state": "Karnataka",
                        "district": "Haveri",
                        "market": "Ranebennur APMC",
                        "commodity": "Maize",
                        "arrival_date": "07/12/2026",
                        "min_price": "2150",
                        "max_price": "2420",
                        "modal_price": "2310",
                    },
                    {
                        "state": "Karnataka",
                        "district": "Kodagu",
                        "market": "Madikeri APMC",
                        "commodity": "Pepper garbled",
                        "arrival_date": "07/12/2026",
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

    # Trigger POST /api/markets/sync-live
    sync_resp = client.post("/api/markets/sync-live")
    assert sync_resp.status_code == 200
    diag = sync_resp.json()
    assert diag["key_configured"] is True
    assert diag["live"] is True
    assert diag["records_fetched"] == 3
    assert diag["commodities_updated"] == 3
    assert diag["last_synced_at"] is not None
    assert diag["error"] is None
    assert "Areca Nut (Chali)" in diag["commodities"]
    assert "Corn / Maize" in diag["commodities"]
    assert "Black Pepper" in diag["commodities"]

    # Verify single batch call used filters[state]=Karnataka, limit=500, without brittle filters[commodity]
    assert len(captured_params) == 1
    assert captured_params[0]["filters[state]"] == "Karnataka"
    assert captured_params[0]["limit"] == 500
    assert "filters[commodity]" not in captured_params[0]

    # Verify DB row updated with source='agmarknet_live' & ticker updated
    db = SessionMaker()
    try:
        live_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut (Chali)",
                models.MarketPriceHistory.market_name == "Sirsi APMC",
                models.MarketPriceHistory.year == now.year,
                models.MarketPriceHistory.month == now.month,
            )
            .first()
        )
        assert live_row is not None
        assert live_row.source == "agmarknet_live"
        assert live_row.modal_price_inr == 52400.0

        ticker_areca = db.query(models.Commodity).filter(models.Commodity.name == "Areca Nut (Chali)").first()
        assert ticker_areca is not None
        assert ticker_areca.current_price == 52400.0
    finally:
        db.close()

    # Verify GET /api/markets/history reflects source='agmarknet_live' and badge='Live Agmarknet Synced'
    # Also verify cached fresh sync within 6h avoids redundant HTTP calls
    hist_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
    assert hist_resp.status_code == 200
    assert len(captured_params) == 1  # No extra network call within 6h TTL
    hist_data = hist_resp.json()
    assert hist_data["data_source"] == "Live Agmarknet Synced"
    assert hist_data["has_live_sync"] is True

    latest_pt = next(
        (pt for pt in hist_data["history"] if pt["year"] == now.year and pt["month"] == now.month),
        None,
    )
    assert latest_pt is not None
    assert latest_pt["modal_price_inr"] == 52400.0
    assert latest_pt["source"] == "agmarknet_live"

    # Also verify another Karnataka commodity shows Live Agmarknet Synced once Karnataka live sync succeeded
    tomato_resp = client.get("/api/markets/Tomato")
    assert tomato_resp.status_code == 200
    assert tomato_resp.json()["data_source"] == "Live Agmarknet Synced"
    assert tomato_resp.json()["has_live_sync"] is True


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
    now = utc_now()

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
                models.MarketPriceHistory.year == now.year,
                models.MarketPriceHistory.month == now.month,
                models.MarketPriceHistory.source == "agmarknet_live",
            )
            .first()
        )
        assert synced_row is not None
        assert synced_row.modal_price_inr == 2560.0
    finally:
        db.close()
