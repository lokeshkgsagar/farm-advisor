"""Focused tests for Claude KMV outputs importer (--dry-run and --purge preservation)."""
from datetime import date, datetime, timedelta
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from scripts import import_claude_kmv_outputs as importer  # noqa: E402
from services import agmarknet  # noqa: E402

HISTORY_HEADER = "commodity,district,market,variety,price_date,min_price,max_price,modal_price,arrivals,unit\n"
FORECAST_HEADER = (
    "commodity,district,market,variety,horizon_days,latest_rate_date,latest_modal_price,"
    "p10,p50,p90,forecast_price,mape,interval_coverage,price_percentile,peak_months,"
    "off_peak_months,model_type,trained_at\n"
)


def _create_sample_csvs(claude_dir: Path, bad_quantile: bool = False):
    claude_dir.mkdir(parents=True, exist_ok=True)
    hist_csv = claude_dir / importer.HISTORY_CSV_NAME
    fc_csv = claude_dir / importer.FORECASTS_CSV_NAME

    hist_csv.write_text(
        HISTORY_HEADER
        + "Areca Nut,Shivamogga,Sagar,RASHI,2026-12-10,48000.0,52000.0,50000.0,120.0,Quintal\n"
        + "Areca Nut,Shivamogga,Sagar,RASHI,2026-12-11,49000.0,53000.0,51500.0,140.0,Quintal\n"
        + "Areca Nut,Dakshina Kannada,Bantwala,BETTE,2026-12-11,,39000.0,38000.0,55.0,Quintal\n"
        + "Paddy,Koppal,Gangavathi,PADDY RNR NEW,2026-12-11,2300.0,2600.0,2450.0,300.0,Quintal\n"
        + "Paddy,Koppal,Gangavathi,PADDY RNR NEW,2026-12-12,2350.0,2650.0,2500.0,320.0,Quintal\n",
        encoding="utf-8",
    )

    p10_val = "55000.0" if bad_quantile else "48500.0"
    fc_csv.write_text(
        FORECAST_HEADER
        + f"Areca Nut,Shivamogga,Sagar,RASHI,15,2026-12-11,51500.0,{p10_val},52100.0,55400.0,52100.0,3.2,0.84,78.0,Nov;Dec;Oct,Jun;Jul;Aug,quantile_gbdt,2026-12-13T10:29:38Z\n"
        + "Areca Nut,Shivamogga,Sagar,RASHI,30,2026-12-11,51500.0,47900.0,52800.0,56900.0,52800.0,4.1,0.83,78.0,Nov;Dec;Oct,Jun;Jul;Aug,quantile_gbdt,2026-12-13T10:29:38Z\n"
        + "Areca Nut,Shivamogga,Sagar,RASHI,90,2026-12-11,51500.0,46200.0,53500.0,59800.0,53500.0,6.5,0.79,78.0,Nov;Dec;Oct,Jun;Jul;Aug,quantile_gbdt,2026-12-13T10:29:38Z\n"
        + "Paddy,Koppal,Gangavathi,PADDY RNR NEW,15,2026-12-12,2500.0,2350.0,2540.0,2710.0,2540.0,4.5,0.81,62.0,Dec;Jan;Feb,Aug;Sep;Oct,quantile_gbdt,2026-12-13T10:29:38Z\n"
        + "Paddy,Koppal,Gangavathi,PADDY RNR NEW,30,2026-12-12,2500.0,2310.0,2590.0,2820.0,2590.0,5.2,0.80,62.0,Dec;Jan;Feb,Aug;Sep;Oct,quantile_gbdt,2026-12-13T10:29:38Z\n"
        + "Paddy,Koppal,Gangavathi,PADDY RNR NEW,90,2026-12-12,2500.0,2240.0,2650.0,2960.0,2650.0,7.8,0.75,62.0,Dec;Jan;Feb,Aug;Sep;Oct,quantile_gbdt,2026-12-13T10:29:38Z\n",
        encoding="utf-8",
    )
    return hist_csv, fc_csv


def _seed_existing_db(db_url: str) -> None:
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    stale_ts = datetime(2025, 1, 15, 8, 0, 0)
    tomato_ts = datetime(2026, 12, 10, 9, 0, 0)

    db = SessionLocal()
    try:
        # Stale Areca Nut & Paddy rows across all price + forecast tables
        db.add_all([
            models.MarketPriceHistory(
                commodity="Areca Nut (Chali)",
                variety="Rashi",
                market_name="Old APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2024, 5, 1),
                year=2024,
                month=5,
                modal_price_inr=39000.0,
                min_price_inr=37000.0,
                max_price_inr=41000.0,
                source="agmarknet_official_csv",
                recorded_at=stale_ts,
            ),
            models.MarketPriceHistory(
                commodity="Paddy",
                variety="Common Paddy",
                market_name="Old Paddy APMC",
                district="Koppal",
                state="Karnataka",
                arrival_date=date(2024, 5, 1),
                year=2024,
                month=5,
                modal_price_inr=2100.0,
                min_price_inr=1900.0,
                max_price_inr=2200.0,
                source="agmarknet_live",
                recorded_at=stale_ts,
            ),
            models.TwoWeekHistory(
                state="Karnataka",
                commodity_name="Areca Nut",
                day_offset=0,
                date_str="2024-05-01",
                min_price=37000.0,
                max_price=41000.0,
                modal_price=39000.0,
            ),
            models.TwoWeekHistory(
                state="Karnataka",
                commodity_name="Paddy (Fine)",
                day_offset=0,
                date_str="2024-05-01",
                min_price=1900.0,
                max_price=2200.0,
                modal_price=2100.0,
            ),
            models.SeasonalHistoricalPrice(
                state="Karnataka",
                commodity_name="Areca Nut (Chali)",
                year=2024,
                month=5,
                month_name="May",
                avg_price=39000.0,
                is_peak=False,
                is_drop=False,
                season_note="stale",
            ),
            models.SeasonalHistoricalPrice(
                state="Karnataka",
                commodity_name="Paddy",
                year=2024,
                month=5,
                month_name="May",
                avg_price=2100.0,
                is_peak=False,
                is_drop=False,
                season_note="stale",
            ),
            models.MandiPrice(
                commodity_name="Areca Nut",
                market_name="Old APMC",
                district="Shivamogga",
                state="Karnataka",
                min_price=37000.0,
                max_price=41000.0,
                modal_price=39000.0,
                recorded_date="2024-05-01",
            ),
            models.MandiPrice(
                commodity_name="Paddy(Common)",
                market_name="Old Paddy APMC",
                district="Koppal",
                state="Karnataka",
                min_price=1900.0,
                max_price=2200.0,
                modal_price=2100.0,
                recorded_date="2024-05-01",
            ),
            models.MandiPriceCache(
                state="Karnataka",
                commodity="Areca Nut",
                min_price=37000.0,
                max_price=41000.0,
                modal_price=39000.0,
                cached_at=stale_ts,
            ),
            models.MandiPriceCache(
                state="Karnataka",
                commodity="Paddy (Fine)",
                min_price=1900.0,
                max_price=2200.0,
                modal_price=2100.0,
                cached_at=stale_ts,
            ),
            models.Commodity(
                name="Areca Nut",
                category="oilseeds_plantation",
                unit="quintal",
                current_price=39000.0,
                previous_price=38500.0,
                min_price=37000.0,
                max_price=41000.0,
                market="Old APMC",
                state="Karnataka",
                updated_at=stale_ts,
            ),
            models.Commodity(
                name="Paddy (Fine)",
                category="grains_pulses",
                unit="quintal",
                current_price=2100.0,
                previous_price=2050.0,
                min_price=1900.0,
                max_price=2200.0,
                market="Old Paddy APMC",
                state="Karnataka",
                updated_at=stale_ts,
            ),
            models.CommodityPriceForecast(
                commodity="Areca Nut",
                state="Karnataka",
                market="Old APMC",
                variety="Rashi",
                horizon_days=30,
                p10=35000.0,
                p50=38000.0,
                p90=41000.0,
                model_type="ridge_seasonal",
                trained_at=stale_ts,
                updated_at=stale_ts,
            ),
            models.CommodityPriceForecast(
                commodity="Paddy",
                state="Karnataka",
                market="Old Paddy APMC",
                variety="Common Paddy",
                horizon_days=30,
                p10=1900.0,
                p50=2100.0,
                p90=2300.0,
                model_type="ridge_seasonal",
                trained_at=stale_ts,
                updated_at=stale_ts,
            ),
        ])

        # Third commodity: Tomato (MUST NOT BE TOUCHED by --purge or import)
        db.add_all([
            models.MarketPriceHistory(
                commodity="Tomato",
                variety="Hybrid",
                market_name="Kolar APMC",
                district="Kolar",
                state="Karnataka",
                arrival_date=date(2026, 12, 10),
                year=2026,
                month=12,
                modal_price_inr=1850.0,
                min_price_inr=1500.0,
                max_price_inr=2200.0,
                source="agmarknet_live",
                recorded_at=tomato_ts,
            ),
            models.TwoWeekHistory(
                state="Karnataka",
                commodity_name="Tomato",
                day_offset=0,
                date_str="2026-12-10",
                min_price=1500.0,
                max_price=2200.0,
                modal_price=1850.0,
            ),
            models.SeasonalHistoricalPrice(
                state="Karnataka",
                commodity_name="Tomato",
                year=2026,
                month=12,
                month_name="Dec",
                avg_price=1850.0,
                is_peak=False,
                is_drop=False,
                season_note="Tomato Dec",
            ),
            models.MandiPrice(
                commodity_name="Tomato",
                market_name="Kolar APMC",
                district="Kolar",
                state="Karnataka",
                min_price=1500.0,
                max_price=2200.0,
                modal_price=1850.0,
                recorded_date="2026-12-10",
            ),
            models.MandiPriceCache(
                state="Karnataka",
                commodity="Tomato",
                min_price=1500.0,
                max_price=2200.0,
                modal_price=1850.0,
                cached_at=tomato_ts,
            ),
            models.Commodity(
                name="Tomato",
                category="vegetables",
                unit="quintal",
                current_price=1850.0,
                previous_price=1750.0,
                min_price=1500.0,
                max_price=2200.0,
                market="Kolar APMC",
                state="Karnataka",
                updated_at=tomato_ts,
            ),
            models.CommodityPriceForecast(
                commodity="Tomato",
                state="Karnataka",
                market="Kolar APMC",
                variety="Hybrid",
                horizon_days=30,
                p10=1600.0,
                p50=1900.0,
                p90=2300.0,
                model_type="quantile_gbdt",
                trained_at=tomato_ts,
                updated_at=tomato_ts,
            ),
        ])
        db.commit()
    finally:
        db.close()
        engine.dispose()


def test_dry_run_validates_without_writing_or_purging(tmp_path):
    """--dry-run validates CSV columns, date ranges, counts, and p10 <= p50 <= p90 without mutating DB or cache."""
    claude_dir = tmp_path / "claude_outputs"
    _create_sample_csvs(claude_dir, bad_quantile=False)

    db_file = tmp_path / "dryrun.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    _seed_existing_db(db_url)

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    areca_cache = cache_dir / "areca_nut_model.pkl"
    areca_cache.write_text("stale", encoding="utf-8")

    result = importer.run_import(
        claude_dir=claude_dir,
        database_url=db_url,
        dry_run=True,
        purge=True,
        cache_dirs=[cache_dir],
    )
    assert result["dry_run"] is True
    assert result["history_inserted"] == 0
    assert result["forecasts_upserted"] == 0
    assert result["history_validation"]["raw_rows"] == 5
    assert result["forecast_validation"]["raw_rows"] == 6
    assert result["forecast_validation"]["quantile_violations"] == 0
    assert areca_cache.exists()

    # DB still retains the pre-seeded stale rows untouched
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        assert db.query(models.MarketPriceHistory).filter_by(market_name="Old APMC").count() == 1
        assert db.query(models.MarketPriceHistory).filter_by(commodity="Tomato").count() == 1
    finally:
        db.close()
        engine.dispose()

    # Invalid p10 > p50 must fail validation loudly
    bad_dir = tmp_path / "bad_claude"
    _create_sample_csvs(bad_dir, bad_quantile=True)
    with pytest.raises(ValueError, match="Quantile monotonicity violation"):
        importer.run_import(claude_dir=bad_dir, database_url=db_url, dry_run=True)


def test_purge_replaces_only_areca_and_paddy_preserving_tomato(tmp_path, capsys):
    """--purge deletes and replaces only Areca Nut & Paddy across all tables/caches while preserving Tomato."""
    claude_dir = tmp_path / "claude_outputs"
    _create_sample_csvs(claude_dir, bad_quantile=False)

    db_file = tmp_path / "import_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    _seed_existing_db(db_url)

    cache_dir = tmp_path / "model_cache"
    cache_dir.mkdir()
    areca_cache = cache_dir / "areca_nut_ridge.pkl"
    paddy_cache = cache_dir / "paddy_gbdt.joblib"
    tomato_cache = cache_dir / "tomato_model.pkl"
    for p in (areca_cache, paddy_cache, tomato_cache):
        p.write_text("cached", encoding="utf-8")

    result = importer.run_import(
        claude_dir=claude_dir,
        database_url=db_url,
        batch_size=2,
        dry_run=False,
        purge=True,
        cache_dirs=[cache_dir],
    )
    stdout = capsys.readouterr().out
    assert "Final Verification Summary" in stdout
    assert "last_synced_at" in stdout
    assert result["history_inserted"] == 5
    assert result["forecasts_upserted"] == 6

    # Stale crop caches removed, Tomato cache preserved
    assert not areca_cache.exists()
    assert not paddy_cache.exists()
    assert tomato_cache.exists()

    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        # 1. Old stale Areca/Paddy rows are gone; new Dec 2026 rows are present
        assert db.query(models.MarketPriceHistory).filter_by(market_name="Old APMC").count() == 0
        assert db.query(models.MarketPriceHistory).filter_by(market_name="Old Paddy APMC").count() == 0
        assert db.query(models.MarketPriceHistory).filter_by(commodity="Areca Nut (Chali)").count() == 0
        assert db.query(models.MarketPriceHistory).filter_by(commodity="Paddy").count() == 0

        areca_hist = db.query(models.MarketPriceHistory).filter_by(commodity="Areca Nut").all()
        paddy_hist = db.query(models.MarketPriceHistory).filter_by(commodity="Paddy (Fine)").all()
        assert len(areca_hist) == 3
        assert len(paddy_hist) == 2
        assert max(r.arrival_date for r in areca_hist) == date(2026, 12, 11)
        assert max(r.arrival_date for r in paddy_hist) == date(2026, 12, 12)

        # Normalized variety & blank min_price fallback check
        bantwala_bette = (
            db.query(models.MarketPriceHistory)
            .filter_by(commodity="Areca Nut", market_name="Bantwala")
            .one()
        )
        assert bantwala_bette.variety == "Handbette"
        assert bantwala_bette.min_price_inr == 38000.0
        assert bantwala_bette.max_price_inr == 39000.0

        # 2. Summary & ticker tables refreshed for Dec 2026
        assert db.query(models.TwoWeekHistory).filter_by(commodity_name="Areca Nut").count() == 2
        assert db.query(models.TwoWeekHistory).filter_by(commodity_name="Paddy (Fine)").count() == 2
        assert (
            db.query(models.TwoWeekHistory)
            .filter_by(commodity_name="Paddy (Fine)", day_offset=0)
            .one()
            .date_str
            == "2026-12-12"
        )
        assert db.query(models.SeasonalHistoricalPrice).filter_by(commodity_name="Areca Nut").count() == 1
        assert db.query(models.SeasonalHistoricalPrice).filter_by(commodity_name="Paddy (Fine)").count() == 1
        assert db.query(models.MandiPrice).filter_by(commodity_name="Areca Nut").count() == 2
        assert db.query(models.MandiPrice).filter_by(commodity_name="Paddy (Fine)").count() == 1
        assert db.query(models.MandiPriceCache).filter_by(commodity="Areca Nut").one().modal_price > 0
        assert db.query(models.MandiPriceCache).filter_by(commodity="Paddy (Fine)").one().modal_price == 2500.0

        paddy_ticker = db.query(models.Commodity).filter_by(name="Paddy (Fine)").one()
        assert paddy_ticker.current_price == 2500.0
        assert paddy_ticker.previous_price == 2450.0
        assert paddy_ticker.market == "Gangavathi"

        # 3. Precomputed forecasts replaced and immediately servable by agmarknet helpers
        assert db.query(models.CommodityPriceForecast).filter_by(market="Old APMC").count() == 0
        assert db.query(models.CommodityPriceForecast).filter_by(commodity="Paddy").count() == 0
        assert db.query(models.CommodityPriceForecast).filter_by(commodity="Areca Nut").count() == 3
        assert db.query(models.CommodityPriceForecast).filter_by(commodity="Paddy (Fine)").count() == 3

        paddy_analytics = agmarknet.get_mandi_variety_analytics(
            db=db,
            commodity_name="Paddy",
            market_name="Gangavathi",
            variety="RNR Paddy",
            state="Karnataka",
            today_ist=date(2026, 12, 13),
        )
        assert paddy_analytics["has_data"] is True
        assert paddy_analytics["latest_date"] == "2026-12-12"
        assert paddy_analytics["price_forecast"]["source"] == "db_precomputed"
        assert paddy_analytics["p50"] == 2590.0

        # 4. Tomato is 100% preserved across every table
        t_hist = db.query(models.MarketPriceHistory).filter_by(commodity="Tomato").one()
        assert t_hist.modal_price_inr == 1850.0
        assert t_hist.arrival_date == date(2026, 12, 10)
        assert db.query(models.TwoWeekHistory).filter_by(commodity_name="Tomato").one().modal_price == 1850.0
        assert db.query(models.SeasonalHistoricalPrice).filter_by(commodity_name="Tomato").one().avg_price == 1850.0
        assert db.query(models.MandiPrice).filter_by(commodity_name="Tomato").one().modal_price == 1850.0
        assert db.query(models.MandiPriceCache).filter_by(commodity="Tomato").one().modal_price == 1850.0
        t_comm = db.query(models.Commodity).filter_by(name="Tomato").one()
        assert t_comm.current_price == 1850.0
        assert t_comm.market == "Kolar APMC"
        t_fc = db.query(models.CommodityPriceForecast).filter_by(commodity="Tomato").one()
        assert t_fc.p50 == 1900.0
        assert t_fc.market == "Kolar APMC"
    finally:
        db.close()
        engine.dispose()
