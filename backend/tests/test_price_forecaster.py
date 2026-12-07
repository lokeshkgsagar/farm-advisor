"""Tests for the offline 6-year price forecasting trainer, live inference anchoring, and Hold vs. Sell advisory."""
import asyncio
from datetime import date
import json
import math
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
from scripts import train_price_forecaster as trainer  # noqa: E402
from services import agmarknet  # noqa: E402


def _seed_seasonal_history(db_session, commodity: str, state: str, market: str, district: str, base: float, peak_month: int, trough_month: int, months: int = 60):
    """Insert deterministic multi-year monthly observations with realistic seasonality and trend."""
    start_year = 2021
    for i in range(months):
        yr = start_year + (i // 12)
        mo = (i % 12) + 1
        # Smooth seasonal wave peaking at peak_month and dipping at trough_month
        phase = 2.0 * math.pi * ((mo - peak_month) / 12.0)
        seasonal_mult = 1.0 + 0.14 * math.cos(phase)
        if mo == trough_month:
            seasonal_mult -= 0.04
        trend = 1.0 + 0.004 * i
        modal = round(base * seasonal_mult * trend, 1)
        db_session.add(
            models.MarketPriceHistory(
                commodity=commodity,
                market_name=market,
                district=district,
                state=state,
                arrival_date=date(yr, mo, 15),
                year=yr,
                month=mo,
                modal_price_inr=modal,
                min_price_inr=round(modal * 0.93, 1),
                max_price_inr=round(modal * 1.07, 1),
                source="ceda_agmarknet_historical",
                recorded_at=utc_now(),
            )
        )


def test_offline_trainer_computes_seasonal_indices_ridge_weights_and_cv_metrics(tmp_path):
    """train_price_forecaster computes seasonal indices, TimeSeriesSplit MAPE/RMSE, and exports JSON."""
    db_file = tmp_path / "train_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    db = SessionLocal()
    try:
        # 60 months (2021-2025) for Areca Nut peaking in May, trough in Nov
        _seed_seasonal_history(
            db,
            commodity="Areca Nut (Chali)",
            state="Karnataka",
            market="Shivamogga APMC",
            district="Shivamogga",
            base=42000.0,
            peak_month=5,
            trough_month=11,
            months=60,
        )
        # 36 months for Tomato peaking in Jul, trough in Jan
        _seed_seasonal_history(
            db,
            commodity="Tomato",
            state="Karnataka",
            market="Kolar APMC",
            district="Kolar",
            base=2000.0,
            peak_month=7,
            trough_month=1,
            months=36,
        )
        # Only 8 months (< 12 threshold) for Black Pepper -> must be skipped
        _seed_seasonal_history(
            db,
            commodity="Black Pepper",
            state="Karnataka",
            market="Sirsi APMC",
            district="Uttara Kannada",
            base=58000.0,
            peak_month=4,
            trough_month=10,
            months=8,
        )
        db.commit()
    finally:
        db.close()
        engine.dispose()

    out_json = tmp_path / "trained_price_forecasts.json"
    artifact = trainer.run_training_pipeline(
        database_url=db_url,
        output_path=out_json,
        state="Karnataka",
        min_year=2021,
        max_year=2026,
    )

    assert out_json.exists()
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["commodities_trained"] == 2
    assert loaded["commodities_skipped"] == 1
    assert "Areca Nut (Chali)" in loaded["commodities"]
    assert "Tomato" in loaded["commodities"]
    assert "Black Pepper" not in loaded["commodities"]

    areca = loaded["commodities"]["Areca Nut (Chali)"]
    assert areca["months_count"] == 60
    assert len(areca["seasonal_indices"]) == 12
    idx_values = list(areca["seasonal_indices"].values())
    assert abs(sum(idx_values) / 12.0 - 1.0) < 0.02
    assert "May" in areca["peak_months"]
    assert "Nov" in areca["trough_months"]

    metrics_30d = areca["metrics"]["horizon_30d"]
    assert metrics_30d["n_splits"] >= 2
    assert 0.0 <= metrics_30d["mape_pct"] < 25.0
    assert metrics_30d["rmse_inr"] > 0.0
    assert metrics_30d["gbr_mape_pct"] is not None

    ridge_30d = areca["models"]["horizon_30d"]
    assert ridge_30d["model_type"] == "Ridge"
    assert ridge_30d["feature_names"] == list(trainer.FEATURE_NAMES)
    assert len(ridge_30d["weights"]) == 9
    assert len(ridge_30d["scaler_mean"]) == 9
    assert len(ridge_30d["scaler_scale"]) == 9
    assert artifact["commodities_trained"] == 2


def test_live_inference_anchors_forecasts_and_returns_hold_sell_advisory(tmp_path, monkeypatch):
    """GET /api/markets/{commodity} anchors 15d/30d/90d forecasts onto live data.gov.in price and gives Hold/Sell advice."""
    # Train on an isolated DB to produce a real JSON model artifact
    train_db_file = tmp_path / "hist.db"
    train_db_url = f"sqlite:///{train_db_file.as_posix()}"
    t_engine = create_engine(train_db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=t_engine)
    TrainSession = sessionmaker(autocommit=False, autoflush=False, bind=t_engine)
    t_db = TrainSession()
    try:
        _seed_seasonal_history(
            t_db,
            commodity="Areca Nut (Chali)",
            state="Karnataka",
            market="Shivamogga APMC",
            district="Shivamogga",
            base=45000.0,
            peak_month=4,
            trough_month=10,
            months=60,
        )
        t_db.commit()
    finally:
        t_db.close()
        t_engine.dispose()

    forecast_json = tmp_path / "trained_price_forecasts.json"
    trainer.run_training_pipeline(
        database_url=train_db_url,
        output_path=forecast_json,
        state="Karnataka",
    )

    # Set up isolated API test DB with live data.gov.in observations
    api_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ApiSession = sessionmaker(autocommit=False, autoflush=False, bind=api_engine)
    models.Base.metadata.create_all(bind=api_engine)

    seed_db = ApiSession()
    try:
        seed_db.add(
            models.Commodity(
                name="Areca Nut (Chali)",
                category="oilseeds_plantation",
                unit="quintal",
                current_price=50000.0,
                previous_price=49500.0,
                min_price=48000.0,
                max_price=52000.0,
                market="Shivamogga APMC",
                state="Karnataka",
            )
        )
        seed_db.add(
            models.Commodity(
                name="Paddy (Fine)",
                category="grains_pulses",
                unit="quintal",
                current_price=2400.0,
                previous_price=2350.0,
                min_price=2200.0,
                max_price=2600.0,
                market="Gangavathi APMC",
                state="Karnataka",
            )
        )
        seed_db.commit()
    finally:
        seed_db.close()

    def override_get_db():
        db = ApiSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(database, "engine", api_engine)
    monkeypatch.setattr(database, "SessionLocal", ApiSession)
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-forecast-key")
    monkeypatch.setattr(agmarknet, "FORECAST_ARTIFACT_PATH", forecast_json)
    agmarknet.load_trained_price_forecasts(path=forecast_json, force_reload=True)

    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            # Ingest live data.gov.in modal rate for Areca Nut and Paddy
            ingest_resp = client.post(
                "/api/markets/ingest-agmarknet",
                json={
                    "state": "Karnataka",
                    "records": [
                        {
                            "state": "Karnataka",
                            "district": "Shivamogga",
                            "market": "Shivamogga APMC",
                            "commodity": "Arecanut(Betelnut/Supari)",
                            "arrival_date": "07/12/2026",
                            "min_price": "48500",
                            "max_price": "53500",
                            "modal_price": "51200",
                        },
                        {
                            "state": "Karnataka",
                            "district": "Koppal",
                            "market": "Gangavathi APMC",
                            "commodity": "Paddy(Dhan)(Common)",
                            "arrival_date": "07/12/2026",
                            "min_price": "2300",
                            "max_price": "2600",
                            "modal_price": "2480",
                        },
                    ],
                },
                headers={"X-Sync-Key": "test-forecast-key"},
            )
            assert ingest_resp.status_code == 200

            resp = client.get("/api/markets/Areca", params={"language": "en-IN"})
            assert resp.status_code == 200
            data = resp.json()

            pf = data["price_forecast"]
            assert pf["available"] is True
            assert pf["anchor_modal_inr"] == 51200.0
            assert "Apr" in data["seasonal_peak_months"]
            assert 0.0 <= data["historical_percentile"] <= 100.0

            for key in ("forecast_15d", "forecast_30d", "forecast_90d"):
                f_obj = data[key]
                assert f_obj is not None
                assert f_obj["low_inr"] <= f_obj["predicted_modal_inr"] <= f_obj["high_inr"]
                assert f_obj["model_mape_pct"] > 0
                assert "expected_change_pct" in f_obj
                assert round(100.0 - f_obj["model_mape_pct"], 1) == f_obj["confidence_pct"]

            # Verify anchoring: expected_change_pct is applied directly onto live 51,200 modal price
            f30 = data["forecast_30d"]
            expected_pred_30 = round(51200.0 * (1.0 + f30["expected_change_pct"] / 100.0), 1)
            assert abs(f30["predicted_modal_inr"] - expected_pred_30) <= 0.2

            advisory = data["hold_sell_advisory"]
            assert advisory["action"] in {"hold", "sell", "stagger_sell"}
            assert advisory["action_label"]
            assert advisory["rationale"]
            assert len(advisory["reasons"]) >= 3
            assert advisory["best_selling_months"] == data["seasonal_peak_months"]

            assert len(pf["projection_series"]) == 3
            assert pf["projection_series"][0]["horizon_days"] == 0
            assert pf["projection_series"][0]["forecast_modal_inr"] == 51200.0

            # Localized Kannada request produces localized Hold vs. Sell advisory
            resp_kn = client.get("/api/markets/Areca", params={"language": "kn-IN"})
            assert resp_kn.status_code == 200
            assert resp_kn.json()["hold_sell_advisory"]["action_label"]

            # Commodity without a trained model returns honest unavailable status (no synthetic fallback)
            paddy_resp = client.get("/api/markets/Paddy", params={"language": "en-IN"})
            assert paddy_resp.status_code == 200
            p_data = paddy_resp.json()
            assert p_data["price_forecast"]["available"] is False
            assert p_data["forecast_15d"] is None
            assert p_data["forecast_30d"] is None
            assert p_data["forecast_90d"] is None
            assert p_data["hold_sell_advisory"] is None
    finally:
        app.dependency_overrides.clear()
        api_engine.dispose()
