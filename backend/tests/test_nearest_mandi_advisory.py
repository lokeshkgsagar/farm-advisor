"""Targeted tests for nearest-mandi same-variety comparison and Hold vs. Sell advisory consistency."""
import asyncio
from datetime import date, timedelta
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from database import utc_now  # noqa: E402
from services import agmarknet  # noqa: E402


@pytest.fixture()
def db_session():
    """Isolated in-memory SQLite DB session."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    models.Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _add_price(
    db,
    *,
    commodity: str = "Areca Nut",
    market_name: str,
    district: str,
    variety: str,
    arrival_date: date,
    modal_price: float,
    state: str = "Karnataka",
    source: str = "agmarknet_live",
):
    db.add(
        models.MarketPriceHistory(
            commodity=commodity,
            state=state,
            market_name=market_name,
            district=district,
            variety=variety,
            arrival_date=arrival_date,
            year=arrival_date.year,
            month=arrival_date.month,
            min_price_inr=round(modal_price * 0.95, 1),
            modal_price_inr=modal_price,
            max_price_inr=round(modal_price * 1.05, 1),
            source=source,
            recorded_at=utc_now(),
        )
    )


def test_nearest_mandi_selects_closest_same_variety_only(db_session):
    """Closest mandi with the EXACT same variety wins; closer mandis with other varieties are ignored."""
    today = date(2026, 12, 13)
    quote_date = date(2026, 12, 10)

    # Current mandi: Shivamogga APMC (Rashi) @ 42,089
    _add_price(
        db_session,
        market_name="Shivamogga APMC",
        district="Shivamogga",
        variety="Rashi",
        arrival_date=quote_date,
        modal_price=42089.0,
    )
    # Very close neighbor (Bhadravathi ~17 km), DIFFERENT variety (Chali) -> MUST BE IGNORED
    _add_price(
        db_session,
        market_name="Bhadravathi APMC",
        district="Shivamogga",
        variety="Chali",
        arrival_date=quote_date,
        modal_price=49000.0,
    )
    # Near neighbor (Sagar APMC ~64 km), SAME variety (Rashi) @ 45,200 -> MUST WIN
    _add_price(
        db_session,
        market_name="Sagar APMC",
        district="Shivamogga",
        variety="Rashi",
        arrival_date=quote_date,
        modal_price=45200.0,
    )
    # Farther neighbor (Sirsi APMC ~110 km), SAME variety (Rashi) @ 46,500
    _add_price(
        db_session,
        market_name="Sirsi APMC",
        district="Uttara Kannada",
        variety="Rashi",
        arrival_date=quote_date,
        modal_price=46500.0,
    )
    db_session.commit()

    payload = agmarknet.get_mandi_variety_analytics(
        db=db_session,
        commodity_name="Areca Nut",
        market_name="Shivamogga APMC",
        variety="Rashi",
        state="Karnataka",
        language="en-IN",
        today_ist=today,
    )

    comp = payload["nearest_mandi_comparison"]
    assert comp is not None
    assert comp["neighbor_market"] == "Sagar APMC"
    assert comp["neighbor_district"] == "Shivamogga"
    assert comp["variety"] == "Rashi"
    assert comp["distance_km"] is not None and 50 <= comp["distance_km"] <= 80
    assert comp["neighbor_modal_price"] == 45200.0
    assert comp["current_modal_price"] == 42089.0
    assert comp["neighbor_rate_date"] == quote_date.isoformat()
    assert comp["price_diff_rs"] == round(45200.0 - 42089.0, 2)
    assert comp["price_diff_pct"] == round(((45200.0 - 42089.0) / 42089.0) * 100.0, 1)
    assert "Sagar APMC" in comp["comparison_en"]
    assert "higher than" in comp["comparison_en"]
    assert "Sagar APMC" in comp["comparison_kn"]


def test_nearest_mandi_lower_price_and_none_when_no_same_variety(db_session):
    """Lower neighbor recommends selling locally; no same-variety neighbor returns None cleanly."""
    today = date(2026, 12, 13)
    quote_date = date(2026, 12, 10)

    _add_price(
        db_session,
        market_name="Shivamogga APMC",
        district="Shivamogga",
        variety="Kempgotu",
        arrival_date=quote_date,
        modal_price=35000.0,
    )
    _add_price(
        db_session,
        market_name="Sagar APMC",
        district="Shivamogga",
        variety="Kempgotu",
        arrival_date=quote_date,
        modal_price=32000.0,
    )
    _add_price(
        db_session,
        market_name="Shivamogga APMC",
        district="Shivamogga",
        variety="B.Gotu",
        arrival_date=quote_date,
        modal_price=28000.0,
    )
    db_session.commit()

    lower_res = agmarknet.get_nearest_mandi_comparison(
        db=db_session,
        commodity="Areca Nut",
        current_market="Shivamogga APMC",
        current_district="Shivamogga",
        variety="Kempgotu",
        current_modal_price=35000.0,
        today_ist=today,
    )
    assert lower_res is not None
    assert lower_res["price_diff_rs"] == -3000.0
    assert lower_res["price_diff_pct"] == -8.6
    assert "lower than" in lower_res["comparison_en"]
    assert "selling locally is better" in lower_res["comparison_en"]

    none_res = agmarknet.get_nearest_mandi_comparison(
        db=db_session,
        commodity="Areca Nut",
        current_market="Shivamogga APMC",
        current_district="Shivamogga",
        variety="B.Gotu",
        current_modal_price=28000.0,
        today_ist=today,
    )
    assert none_res is None


def test_hold_sell_advisory_matches_quantile_ml_p50_and_peak_months(db_session):
    """Hold vs. Sell Advisory rationale/reasons must match precomputed Quantile ML 30d p50 and local peak_months."""
    today = date(2026, 12, 13)
    # Seed 8 distinct months so local peak months are unambiguously computed: Sep, Aug, Oct highest
    monthly_prices = {
        1: 39000.0,
        2: 39500.0,
        3: 40000.0,
        4: 40200.0,
        8: 46500.0,
        9: 47200.0,
        10: 45800.0,
        12: 42089.0,
    }
    for month, price in monthly_prices.items():
        _add_price(
            db_session,
            market_name="Shivamogga APMC",
            district="Shivamogga",
            variety="Rashi",
            arrival_date=date(2026, month, 10),
            modal_price=price,
        )

    # Precomputed Quantile ML 30d forecast: p50 = 44,554 (+5.9% vs 42,089)
    for horizon, p10, p50, p90 in (
        (15, 42100.0, 43200.0, 44400.0),
        (30, 43000.0, 44554.0, 46100.0),
        (90, 44000.0, 46000.0, 48000.0),
    ):
        db_session.add(
            models.CommodityPriceForecast(
                commodity="Areca Nut",
                state="Karnataka",
                market="Shivamogga APMC",
                variety="Rashi",
                horizon_days=horizon,
                p10=p10,
                p50=p50,
                p90=p90,
                mape=4.2,
                interval_coverage=0.82,
                model_type="quantile_gbdt",
                observations_count=120,
                anchor_price=42089.0,
                trained_at=utc_now(),
            )
        )
    db_session.commit()

    payload = agmarknet.get_mandi_variety_analytics(
        db=db_session,
        commodity_name="Areca Nut",
        market_name="Shivamogga APMC",
        variety="Rashi",
        state="Karnataka",
        language="en-IN",
        today_ist=today,
    )

    pf = payload["price_forecast"]
    f30 = pf["forecast_30d"]
    adv = pf["hold_sell_advisory"]

    assert pf["source"] == "db_precomputed"
    assert f30["p50"] == 44554.0
    assert pf["seasonal_peak_months"][:3] == ["Sep", "Aug", "Oct"]

    # Hold vs. Sell Advisory MUST reflect the exact Quantile ML 30d p50, % change, and peak months
    expected_chg = f30["expected_change_pct"]
    assert adv["expected_30d_change_pct"] == round(expected_chg, 1)
    assert "44,554" in adv["rationale"]
    assert f"{expected_chg:+.1f}%" in adv["rationale"]
    assert "Sep, Aug, Oct" in adv["rationale"]
    assert adv["best_selling_months"] == ["Sep", "Aug", "Oct"]
    assert any("44,554" in r and f"{expected_chg:+.1f}%" in r for r in adv["reasons"])
    assert any("Sep, Aug, Oct" in r for r in adv["reasons"])

    # Top-level advice_suggestion summary also matches
    assert "44,554" in payload["advice_suggestion"]["summary"]
    assert f"{expected_chg:+.1f}%" in payload["advice_suggestion"]["summary"]
    assert "Sep, Aug, Oct" in payload["advice_suggestion"]["summary"]


def test_nearest_mandi_falls_back_to_older_quote_when_last_30d_empty(db_session):
    """When no neighbor has a quote in the last 30 days, fall back to the latest available quote."""
    today = date(2026, 12, 13)
    old_date = today - timedelta(days=90)

    _add_price(
        db_session,
        market_name="Sagar APMC",
        district="Shivamogga",
        variety="Rashi",
        arrival_date=old_date,
        modal_price=43000.0,
    )
    db_session.commit()

    res = agmarknet.get_nearest_mandi_comparison(
        db=db_session,
        commodity="Areca Nut",
        current_market="Shivamogga APMC",
        current_district="Shivamogga",
        variety="Rashi",
        current_modal_price=42000.0,
        today_ist=today,
    )
    assert res is not None
    assert res["neighbor_market"] == "Sagar APMC"
    assert res["neighbor_rate_date"] == old_date.isoformat()
    assert res["price_diff_rs"] == 1000.0
