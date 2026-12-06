"""Tests for DB-backed MarketPriceHistory, Agmarknet live sync, and /api/markets/history."""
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

    # Verify rows actually exist in MarketPriceHistory table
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

    # Verify non-repeating trajectories (2023 Areca surge exceeds 2021 and 2024 peak)
    peak_2021 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2021)
    peak_2023 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2023)
    peak_2024 = max(pt["modal_price_inr"] for pt in history if pt["year"] == 2024)
    assert peak_2023 > peak_2021
    assert peak_2023 > peak_2024

    # Verify Ginger 2023 boom-bust is non-repeating (2023 > 2022 and 2023 > 2025)
    resp_ginger = client.get("/api/markets/history", params={"commodity": "Ginger (Fresh)"})
    assert resp_ginger.status_code == 200
    ginger_hist = resp_ginger.json()["history"]
    ginger_2022_may = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2022 and p["month"] == 5)
    ginger_2023_jul = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2023 and p["month"] == 7)
    ginger_2025_jul = next(p["modal_price_inr"] for p in ginger_hist if p["year"] == 2025 and p["month"] == 7)
    assert ginger_2023_jul > ginger_2022_may * 2
    assert ginger_2023_jul > ginger_2025_jul * 1.8


def test_market_history_updates_on_live_agmarknet_ingestion(markets_test_env, monkeypatch):
    """Ingesting live Agmarknet data updates MarketPriceHistory, GET /api/markets/history, and /api/markets/{name}."""
    client, SessionMaker = markets_test_env

    # Seed baseline history first
    initial_resp = client.get("/api/markets/history", params={"commodity": "Areca Nut (Chali)"})
    assert initial_resp.status_code == 200
    assert initial_resp.json()["data_source"] == agmarknet.HISTORICAL_SOURCE_LABEL

    # Mock live data.gov.in Agmarknet HTTP response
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
            assert params["filters[state]"] == "Karnataka"
            return FakeResponse()

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-data-gov-key")
    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    # Trigger live sync via GET /api/markets/history?sync_live=true
    live_resp = client.get(
        "/api/markets/history",
        params={"commodity": "Areca Nut (Chali)", "sync_live": "true"},
    )
    assert live_resp.status_code == 200
    live_data = live_resp.json()
    assert live_data["data_source"] == agmarknet.LIVE_SOURCE_LABEL
    assert live_data["has_live_sync"] is True

    dec_2026 = next(
        (pt for pt in live_data["history"] if pt["year"] == 2026 and pt["month"] == 12),
        None,
    )
    assert dec_2026 is not None
    assert dec_2026["modal_price_inr"] == 52400.0
    assert dec_2026["source"] == agmarknet.LIVE_SOURCE_LABEL

    # Also verify GET /api/markets/Areca reflects the synced DB record & badge
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    analytics_resp = client.get("/api/markets/Areca")
    assert analytics_resp.status_code == 200
    analytics_data = analytics_resp.json()
    assert analytics_data["data_source"] == agmarknet.LIVE_SOURCE_LABEL
    assert analytics_data["has_live_sync"] is True
    dec_point = next(
        (pt for pt in analytics_data["six_year_seasonal"] if pt["year"] == 2026 and pt["month"] == 12),
        None,
    )
    assert dec_point is not None
    assert dec_point["avg_price"] == 52400.0


def test_dispatch_daily_triggers_agmarknet_sync_hook(markets_test_env, monkeypatch):
    """dispatch_daily_alerts triggers live Agmarknet sync into MarketPriceHistory."""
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
        assert res["agmarknet_sync"]["synced_count"] == 1
        assert "Paddy (Fine)" in res["agmarknet_sync"]["commodities"]

        synced_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Paddy (Fine)",
                models.MarketPriceHistory.year == 2026,
                models.MarketPriceHistory.month == 12,
                models.MarketPriceHistory.source == agmarknet.LIVE_SOURCE_LABEL,
            )
            .first()
        )
        assert synced_row is not None
        assert synced_row.modal_price_inr == 2560.0
    finally:
        db.close()
