from datetime import date
from pathlib import Path
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if BACKEND_DIR.name != "backend":
    BACKEND_DIR = BACKEND_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models
from database import Base
from services.krama_sync_service import (
    _bulk_upsert,
    _resolve_variety,
    parse_krama_html,
)

SAMPLE_HTML = """
<html><body>
  <table>
    <tr><td colspan="6">Karnataka Daily Market Prices</td></tr>
    <tr>
      <th>Market</th><th>Market Date</th><th>Arrivals</th>
      <th>Minimum Price</th><th>Maximum Price</th><th>Modal Price</th>
    </tr>
    <tr>
      <td>HULIYAR</td><td>28/12/2026</td><td>15</td>
      <td>22000</td><td>26000</td><td>24500</td>
    </tr>
    <tr>
      <td>SAGARA</td><td>28/12/2026</td><td>40</td>
      <td>40000</td><td>43000</td><td>41800</td>
    </tr>
    <tr>
      <td>OLD MARKET</td><td>01/11/2026</td><td>5</td>
      <td>10000</td><td>12000</td><td>11000</td>
    </tr>
    <tr>
      <td>BAD ROW</td><td>28/12/2026</td><td>5</td>
      <td>30000</td><td>20000</td><td>25000</td>
    </tr>
    <tr>
      <td>Total</td><td>28/12/2026</td><td>60</td>
      <td>0</td><td>0</td><td>0</td>
    </tr>
  </table>
</body></html>
"""


def test_parse_krama_html_resolves_markets_and_filters_stale_or_invalid():
    market_lookup = {"SAGAR": ("Sagar APMC", "Shivamogga")}
    rows = parse_krama_html(
        SAMPLE_HTML,
        db_commodity="Areca Nut",
        canonical_variety="Rashi",
        market_lookup=market_lookup,
        cutoff_date=date(2026, 12, 14),
    )
    assert len(rows) == 2
    by_market = {r["market_name"]: r for r in rows}

    assert by_market["Huliyar APMC"]["district"] == "Tumakuru"
    assert by_market["Huliyar APMC"]["modal_price_inr"] == 24500.0
    assert by_market["Sagar APMC"]["district"] == "Shivamogga"
    assert by_market["Sagar APMC"]["source"] == "krama_daily"


def test_resolve_variety_bridges_krama_names_to_db_series():
    db_lookup = {("Areca Nut", "rashi"): "Rashi"}
    assert _resolve_variety("Areca Nut", "Bilegotu", db_lookup) == "B.Gotu"
    assert _resolve_variety("Areca Nut", "Kempugotu", db_lookup) == "Kempgotu"
    assert _resolve_variety("Areca Nut", "rashi", db_lookup) == "Rashi"
    assert _resolve_variety("Paddy (Fine)", "I.R. 64", db_lookup) == "IR-64"
    assert _resolve_variety("Paddy (Fine)", "Sona Mahsuri", db_lookup) == "Sona Masuri"


def test_bulk_upsert_is_idempotent_and_preserves_official_csv():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    try:
        # Seed one official CSV row that must not be overwritten
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Rashi",
                market_name="Sagar APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 28),
                year=2026,
                month=12,
                modal_price_inr=41883.0,
                min_price_inr=40000.0,
                max_price_inr=43000.0,
                source="agmarknet_official_csv",
            )
        )
        db.commit()

        rows = parse_krama_html(
            SAMPLE_HTML,
            db_commodity="Areca Nut",
            canonical_variety="Rashi",
            market_lookup={"SAGAR": ("Sagar APMC", "Shivamogga")},
            cutoff_date=date(2026, 12, 14),
        )

        # Upsert twice to verify idempotency (zero duplicate rows)
        _bulk_upsert(db, rows)
        _bulk_upsert(db, rows)

        all_rows = db.query(models.MarketPriceHistory).all()
        assert len(all_rows) == 2

        sagar = next(r for r in all_rows if r.market_name == "Sagar APMC")
        assert sagar.source == "agmarknet_official_csv"
        assert sagar.modal_price_inr == 41883.0
    finally:
        db.close()


def test_agmarknet_recognizes_krama_daily_as_real_and_live():
    from services import agmarknet

    assert agmarknet.is_real_source("krama_daily") is True
    assert agmarknet.is_live_source("krama_daily") is True
    assert "krama_daily" in agmarknet.REAL_SOURCES
    assert agmarknet.KRAMA_SOURCE_LABEL == "Live KRAMA Karnataka APMC"


def test_krama_daily_rows_return_live_krama_data_source_label():
    from services import agmarknet

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Rashi",
                market_name="Sagar APMC",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2026, 12, 28),
                year=2026,
                month=12,
                modal_price_inr=42000.0,
                min_price_inr=40500.0,
                max_price_inr=43500.0,
                source="krama_daily",
            )
        )
        db.commit()

        series = agmarknet.get_market_price_history_series(
            db=db,
            commodity_name="Areca Nut",
            state="Karnataka",
            sync_live=False,
        )
        assert series["has_real_data"] is True
        assert series["has_live_sync"] is True
        assert series["data_source"] == "Live KRAMA Karnataka APMC"
        assert series["history"][-1]["source"] == "krama_daily"
        assert series["latest_mandis"][0]["source"] == "krama_daily"
    finally:
        db.close()
