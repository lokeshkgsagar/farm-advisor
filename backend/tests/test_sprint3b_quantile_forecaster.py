"""Sprint 3B tests for quantile price forecasting (P10/P50/P90) and precomputed DB serving."""
import asyncio
from datetime import date, datetime, timedelta, timezone
import math
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
import models  # noqa: E402
from database import utc_now  # noqa: E402
from main import app  # noqa: E402
from scripts import train_price_forecaster as trainer  # noqa: E402


def _make_synthetic_daily_rows(
    num_days: int,
    base_price: float = 45000.0,
    start_date: date = date(2026, 6, 1),
    include_arrival_qty: bool = True,
):
    rows = []
    for i in range(num_days):
        dt = start_date + timedelta(days=i)
        seasonal = 1.0 + 0.08 * math.sin(2.0 * math.pi * i / 30.0)
        trend = 1.0 + 0.0015 * i
        noise = 0.02 * math.cos(i * 1.7)
        modal = round(base_price * seasonal * trend * (1.0 + noise), 2)
        entry = {
            "arrival_date": dt,
            "modal_price_inr": modal,
            "min_price_inr": round(modal * 0.94, 2),
            "max_price_inr": round(modal * 1.06, 2),
        }
        if include_arrival_qty:
            entry["arrival_quantity"] = round(100.0 + 25.0 * math.sin(i / 5.0), 1)
        rows.append(entry)
    return rows


def test_quantile_gbdt_and_ridge_fallback_monotonic_bands():
    """Series >= 60 obs use quantile_gbdt; series < 60 obs fall back to ridge_seasonal; all satisfy p10 <= p50 <= p90."""
    # >= 60 observations -> quantile_gbdt
    long_rows = _make_synthetic_daily_rows(num_days=95, base_price=48000.0)
    gbdt_preds = trainer.train_series_quantile_forecasts(
        commodity="Areca Nut",
        market="Shivamogga APMC",
        variety="Rashi",
        rows=long_rows,
        state="Karnataka",
    )
    assert len(gbdt_preds) == 3
    assert {r["horizon_days"] for r in gbdt_preds} == {15, 30, 90}
    for pred in gbdt_preds:
        assert pred["model_type"] == "quantile_gbdt"
        assert 0 < pred["p10"] <= pred["p50"] <= pred["p90"]
        assert pred["mape"] is not None and pred["mape"] >= 0.0
        assert pred["interval_coverage"] is not None
        assert 0.0 <= pred["interval_coverage"] <= 1.0
        assert pred["observations_count"] == 95
        assert pred["trained_at"] is not None

    # Verify daily feature generator shape and calendar/arrival features
    obs = trainer.extract_daily_observations(long_rows)
    feat = trainer.build_daily_quantile_features(obs, len(obs) - 1)
    assert len(feat) == len(trainer.DAILY_FEATURE_NAMES)
    assert feat[-1] > 0.0  # arrival_quantity populated

    # < 60 observations -> ridge_seasonal fallback
    short_rows = _make_synthetic_daily_rows(num_days=35, base_price=2400.0, include_arrival_qty=False)
    ridge_preds = trainer.train_series_quantile_forecasts(
        commodity="Paddy (Fine)",
        market="Gangavathi APMC",
        variety="Sona",
        rows=short_rows,
        state="Karnataka",
    )
    assert len(ridge_preds) == 3
    assert {r["horizon_days"] for r in ridge_preds} == {15, 30, 90}
    for pred in ridge_preds:
        assert pred["model_type"] == "ridge_seasonal"
        assert 0 < pred["p10"] <= pred["p50"] <= pred["p90"]
        assert pred["mape"] is not None and pred["mape"] >= 0.0
        assert pred["observations_count"] == 35


def test_markets_variety_detail_serves_precomputed_db_forecasts_without_training(monkeypatch):
    """Markets Variety Detail endpoint returns precomputed DB rows without invoking training during HTTP request."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    models.Base.metadata.create_all(bind=engine)

    trained_ts = datetime(2026, 12, 12, 6, 30, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        # Seed minimal real price history for Areca Nut / Shivamogga APMC / Rashi
        for i in range(5):
            dt = date(2026, 12, 1) + timedelta(days=i)
            modal = 50000.0 + i * 200.0
            db.add(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Rashi",
                    market_name="Shivamogga APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=dt,
                    year=dt.year,
                    month=dt.month,
                    modal_price_inr=modal,
                    min_price_inr=modal - 1000.0,
                    max_price_inr=modal + 1000.0,
                    source="agmarknet_live",
                    recorded_at=utc_now(),
                )
            )
        # Seed precomputed quantile forecast rows for 15d, 30d, 90d
        trainer.upsert_commodity_price_forecasts(
            db,
            [
                {
                    "commodity": "Areca Nut",
                    "state": "Karnataka",
                    "market": "Shivamogga APMC",
                    "variety": "Rashi",
                    "horizon_days": 15,
                    "p10": 49500.0,
                    "p50": 51200.0,
                    "p90": 52900.0,
                    "mape": 4.2,
                    "interval_coverage": 0.82,
                    "model_type": "quantile_gbdt",
                    "observations_count": 120,
                    "anchor_price": 50800.0,
                    "trained_at": trained_ts,
                },
                {
                    "commodity": "Areca Nut",
                    "state": "Karnataka",
                    "market": "Shivamogga APMC",
                    "variety": "Rashi",
                    "horizon_days": 30,
                    "p10": 48900.0,
                    "p50": 52000.0,
                    "p90": 55100.0,
                    "mape": 5.6,
                    "interval_coverage": 0.80,
                    "model_type": "quantile_gbdt",
                    "observations_count": 120,
                    "anchor_price": 50800.0,
                    "trained_at": trained_ts,
                },
                {
                    "commodity": "Areca Nut",
                    "state": "Karnataka",
                    "market": "Shivamogga APMC",
                    "variety": "Rashi",
                    "horizon_days": 90,
                    "p10": 47500.0,
                    "p50": 53800.0,
                    "p90": 59200.0,
                    "mape": 8.1,
                    "interval_coverage": 0.78,
                    "model_type": "quantile_gbdt",
                    "observations_count": 120,
                    "anchor_price": 50800.0,
                    "trained_at": trained_ts,
                },
            ],
        )
        db.commit()
    finally:
        db.close()

    # Fail loudly if any training function is invoked during the HTTP request
    def _forbid_training(*args, **kwargs):
        raise AssertionError("Model training must not run during Markets API requests")

    monkeypatch.setattr(trainer, "train_series_quantile_forecasts", _forbid_training)
    monkeypatch.setattr(trainer, "train_commodity_model", _forbid_training)
    monkeypatch.setattr(trainer, "run_training_pipeline", _forbid_training)

    def override_get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", SessionLocal)
    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            resp = client.get(
                "/api/markets/areca-nut/mandis/shivamogga-apmc/varieties/rashi",
                params={"state": "Karnataka", "language": "en-IN"},
            )
            assert resp.status_code == 200
            data = resp.json()

            # Top-level Sprint 3B fields + backward-compatible fields
            assert data["p10"] == 48900.0
            assert data["p50"] == 52000.0
            assert data["p90"] == 55100.0
            assert data["model_type"] == "quantile_gbdt"
            assert data["trained_at"] is not None
            assert data["interval_coverage"] == 0.80
            assert data["forecast_price"] == 52000.0
            assert data["mape"] == 5.6
            assert data["expected_band"] == {
                "low": 48900.0,
                "high": 55100.0,
                "p10": 48900.0,
                "p90": 55100.0,
            }

            pf = data["price_forecast"]
            assert pf["available"] is True
            assert pf["source"] == "db_precomputed"
            assert pf["model_type"] == "quantile_gbdt"
            assert pf["trained_at"] is not None
            for key in ("forecast_15d", "forecast_30d", "forecast_90d"):
                f_obj = pf[key]
                assert f_obj is not None
                assert f_obj["p10"] <= f_obj["p50"] <= f_obj["p90"]
                assert f_obj["model_type"] == "quantile_gbdt"
                assert f_obj["expected_band"]["low"] == f_obj["p10"]
                assert f_obj["expected_band"]["high"] == f_obj["p90"]
                assert f_obj["forecast_price"] == f_obj["p50"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
