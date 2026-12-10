"""Unit tests for the 13-district Karnataka Areca Nut batch flat CSV importer."""
from datetime import date
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from database import utc_now  # noqa: E402
from scripts import import_agmarknet_arecanut_csvs as importer  # noqa: E402
from services import agmarknet  # noqa: E402


CSV_HEADER = "Arrival_Date,Commodity,Commodity_Code,District,Grade,Market,Max_Price,Min_Price,Modal_Price,State,Variety\n"


def test_district_and_variety_normalization_rules():
    """Legacy Karnataka district spellings and all 12 Areca Nut varieties normalize cleanly."""
    assert importer.normalize_district("Mysore") == "Mysuru"
    assert importer.normalize_district("Tumkur") == "Tumakuru"
    assert importer.normalize_district("Shimoga") == "Shivamogga"
    assert importer.normalize_district("Chikmagalur") == "Chikkamagaluru"
    assert importer.normalize_district("North Kanara") == "Uttara Kannada"
    assert importer.normalize_district("Chamrajnagar") == "Chamarajanagar"
    assert importer.normalize_district("Uttara Kannada") == "Uttara Kannada"

    variety_cases = [
        ("Rashi", "Rashi"),
        ("EDI", "Rashi Idi"),
        ("Chali", "Chali"),
        ("Bette", "Handbette"),
        ("Kempugotu", "Kempgotu"),
        ("Bilegotu", "B.Gotu"),
        ("Sippegotu", "Sippegotu"),
        ("Cqca", "Koka"),
        ("Gorabalu", "Gorabalu"),
        ("Saraku", "Saraku"),
        ("New Variety", "New Variety"),
        ("Old Variety", "Old Variety"),
        ("Other", None),
    ]
    for raw_var, expected in variety_cases:
        assert agmarknet.normalize_variety("Areca Nut", raw_var) == expected
    # Invalid/junk tokens such as 'api' must be rejected
    assert agmarknet.normalize_variety("Areca Nut", "api") is None
    assert agmarknet.normalize_variety("Areca Nut", "API") is None


def test_load_and_deduplicate_csvs_filters_bad_prices_and_merges_district_files(tmp_path):
    """Multi-file loader parses DD/MM/YYYY, skips null/NR/<=0 prices, normalizes districts, and deduplicates."""
    csv1 = tmp_path / "shimoga.csv"
    csv1.write_text(
        CSV_HEADER
        + "09/07/2024,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Bhadravathi,52099,35199,48571,Karnataka,Rashi\n"
        + "09/07/2024,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Bhadravathi,34000,25000,32000,Karnataka,Chali\n"
        + "10/07/2024,Arecanut(Betelnut/Supari),140,Mysore,FAQ,Hunsur,12000,10000,NR,Karnataka,Sippegotu\n"
        + "11/07/2024,Arecanut(Betelnut/Supari),140,Tumkur,FAQ,Gubbi,0,0,0,Karnataka,Bette\n"
        + "12/07/2024,Arecanut(Betelnut/Supari),140,Chikmagalur,FAQ,Koppa,NR,NR,41500,Karnataka,Kempugotu\n"
        + "13/07/2024,Arecanut(Betelnut/Supari),140,North Kanara,FAQ,Sirsi,39000,28000,34000,Karnataka,Bilegotu\n",
        encoding="utf-8",
    )

    # Second overlapping file with duplicate (commodity, variety, market_name, arrival_date) + new varieties
    csv2 = tmp_path / "shivamogga_dup.csv"
    csv2.write_text(
        CSV_HEADER
        + "09/07/2024,Arecanut(Betelnut/Supari),140,Shivamogga,FAQ,Bhadravathi,52099,35199,48571,Karnataka,Rashi\n"
        + "14/07/2024,Arecanut(Betelnut/Supari),140,Dakshina Kannada,Local,Bantwala APMC,27000,17000,26200,Karnataka,Cqca\n"
        + "15/07/2024,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,51000,45000,48000,Karnataka,EDI\n"
        + "16/07/2024,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,36000,29000,33000,Karnataka,Gorabalu\n"
        + "17/07/2024,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,75000,65000,70000,Karnataka,Saraku\n"
        + "18/07/2024,Arecanut(Betelnut/Supari),140,Udupi,FAQ,Karkala,38500,25000,30000,Karnataka,New Variety\n"
        + "19/07/2024,Arecanut(Betelnut/Supari),140,Udupi,FAQ,Karkala,47000,42000,45000,Karnataka,Old Variety\n"
        + "20/07/2024,Arecanut(Betelnut/Supari),140,Mysore,FAQ,Hunsur,15000,11000,,Karnataka,Other\n",
        encoding="utf-8",
    )

    records, stats = importer.load_and_deduplicate_csvs(tmp_path)
    assert stats["files_processed"] == 2
    assert stats["total_rows_read"] == 14
    assert stats["invalid_skipped"] == 3  # NR modal, 0 modal, empty modal
    assert stats["duplicates_skipped"] == 1  # Bhadravathi Rashi 09/07/2024
    assert stats["unique_rows"] == 10
    assert stats["distinct_markets"] == 6
    assert stats["date_range"] == {"min_date": "2024-07-09", "max_date": "2024-07-19"}
    assert set(stats["districts"]) == {
        "Shivamogga",
        "Chikkamagaluru",
        "Uttara Kannada",
        "Dakshina Kannada",
        "Udupi",
    }

    by_key = {(r["variety"], r["market_name"], r["arrival_date"]): r for r in records}
    # Same market + same date + DIFFERENT varieties are preserved separately
    assert ("Rashi", "Bhadravathi", date(2024, 7, 9)) in by_key
    assert ("Chali", "Bhadravathi", date(2024, 7, 9)) in by_key

    # NR min/max fell back cleanly to modal_price
    kemp_row = by_key[("Kempgotu", "Koppa", date(2024, 7, 12))]
    assert kemp_row["district"] == "Chikkamagaluru"
    assert kemp_row["min_price_inr"] == 41500.0
    assert kemp_row["max_price_inr"] == 41500.0

    assert by_key[("B.Gotu", "Sirsi", date(2024, 7, 13))]["district"] == "Uttara Kannada"
    assert by_key[("Koka", "Bantwala APMC", date(2024, 7, 14))]["modal_price_inr"] == 26200.0
    assert by_key[("Rashi Idi", "Sagar", date(2024, 7, 15))]["modal_price_inr"] == 48000.0


def test_batch_upsert_persists_multi_variety_rows_and_preserves_live_rows(tmp_path, capsys):
    """End-to-end importer upserts batched transactions into DB, preserves agmarknet_live, and prints summary."""
    csv_file = tmp_path / "areca_batch.csv"
    csv_file.write_text(
        CSV_HEADER
        + "01/05/2025,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,51000,45000,49000,Karnataka,Rashi\n"
        + "01/05/2025,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,39000,32000,36000,Karnataka,Chali\n"
        + "01/05/2025,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Sagar,15000,11000,13000,Karnataka,Sippegotu\n"
        + "02/05/2025,Arecanut(Betelnut/Supari),140,Tumkur,FAQ,Gubbi,35000,30000,32500,Karnataka,Bilegotu\n"
        + "03/05/2025,Arecanut(Betelnut/Supari),140,Mysore,FAQ,Hunsur,31000,26000,28500,Karnataka,Cqca\n"
        + "03/05/2025,Arecanut(Betelnut/Supari),140,Mysuru,FAQ,Hunsur,31000,26000,28500,Karnataka,Cqca\n"
        + "04/05/2025,Arecanut(Betelnut/Supari),140,Shimoga,FAQ,Bhadravathi,53000,47000,50000,Karnataka,Rashi\n",
        encoding="utf-8",
    )

    db_file = tmp_path / "areca_import.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    # Seed an existing agmarknet_live row for (Sagar, 2025-05-01, Rashi) -> must NOT be overwritten
    db = SessionLocal()
    try:
        db.add(
            models.MarketPriceHistory(
                commodity="Areca Nut",
                variety="Rashi",
                market_name="Sagar",
                district="Shivamogga",
                state="Karnataka",
                arrival_date=date(2025, 5, 1),
                year=2025,
                month=5,
                modal_price_inr=52500.0,
                min_price_inr=49500.0,
                max_price_inr=54500.0,
                source="agmarknet_live",
                recorded_at=utc_now(),
            )
        )
        db.commit()
    finally:
        db.close()
        engine.dispose()

    exit_code = importer.main([
        "--path",
        str(tmp_path),
        "--database-url",
        db_url,
        "--batch-size",
        "2",
    ])
    assert exit_code == 0

    stdout = capsys.readouterr().out
    assert "Total rows imported: 6" in stdout
    assert "Duplicates skipped : 1" in stdout
    assert "Distinct markets   : 4" in stdout
    assert "2025-05-01 -> 2025-05-04" in stdout
    assert "Rashi" in stdout
    assert "Koka" in stdout

    verify_engine = create_engine(db_url, connect_args={"check_same_thread": False})
    VerifySession = sessionmaker(autocommit=False, autoflush=False, bind=verify_engine)
    vdb = VerifySession()
    try:
        rows = vdb.query(models.MarketPriceHistory).all()
        assert len(rows) == 6

        sagar_rashi = (
            vdb.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.market_name == "Sagar",
                models.MarketPriceHistory.variety == "Rashi",
                models.MarketPriceHistory.arrival_date == date(2025, 5, 1),
            )
            .first()
        )
        assert sagar_rashi is not None
        assert sagar_rashi.source == "agmarknet_live"
        assert sagar_rashi.modal_price_inr == 52500.0

        sagar_chali = (
            vdb.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.market_name == "Sagar",
                models.MarketPriceHistory.variety == "Chali",
                models.MarketPriceHistory.arrival_date == date(2025, 5, 1),
            )
            .first()
        )
        assert sagar_chali is not None
        assert sagar_chali.source == "agmarknet_official_csv"
        assert sagar_chali.modal_price_inr == 36000.0

        hunsur_koka = (
            vdb.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.market_name == "Hunsur",
                models.MarketPriceHistory.variety == "Koka",
            )
            .first()
        )
        assert hunsur_koka is not None
        assert hunsur_koka.district == "Mysuru"
    finally:
        vdb.close()
        verify_engine.dispose()


def test_karnataka_district_aliases_and_paddy_merge_dedup(tmp_path):
    """
    All 14 Karnataka district aliases normalize cleanly, and overlapping CSV rows across
    Shimoga+Shivamogga, Mysore+Mysuru, and Mangalore(Dakshin Kannad)+Dakshina Kannada
    merge into one canonical district per region without duplicate date rows.
    """
    expected_aliases = {
        "bangalore": "Bengaluru",
        "belgaum": "Belagavi",
        "bellary": "Ballari",
        "bijapur": "Vijayapura",
        "chamrajnagar": "Chamarajanagar",
        "chikmagalur": "Chikkamagaluru",
        "kalburgi": "Kalaburagi",
        "karwar(uttar kannad)": "Uttara Kannada",
        "madikeri(kodagu)": "Kodagu",
        "mangalore(dakshin kannad)": "Dakshina Kannada",
        "mysore": "Mysuru",
        "shimoga": "Shivamogga",
        "tumkur": "Tumakuru",
        "yadgiri": "Yadgir",
    }
    for raw, canon in expected_aliases.items():
        assert agmarknet.KARNATAKA_DISTRICT_ALIASES[raw] == canon
        assert agmarknet.normalize_district(f"  {raw.upper()}  ") == canon

    assert agmarknet.normalize_district("  Karwar (Uttar Kannad) ") == "Uttara Kannada"
    assert agmarknet.resolve_canonical_commodity("Paddy(Common)") == "Paddy (Fine)"
    assert agmarknet.resolve_canonical_commodity("Paddy(Dhan)(Common)") == "Paddy (Fine)"
    assert agmarknet.clean_crop_display_name("Paddy (Fine)") == "Paddy"

    # Legacy district CSV
    legacy_csv = tmp_path / "paddy_legacy.csv"
    legacy_csv.write_text(
        CSV_HEADER
        + "10/03/2026,Paddy(Common),2,Shimoga,FAQ,Shivamogga APMC,2500,2100,2300,Karnataka,Sona\n"
        + "11/03/2026,Paddy(Common),2,Shimoga,FAQ,Shivamogga APMC,2520,2150,2350,Karnataka,Sona\n"
        + "10/03/2026,Paddy(Common),2,Mysore,FAQ,Mysuru APMC,2480,2050,2280,Karnataka,Paddy Medium\n"
        + "10/03/2026,Paddy(Common),2,Mangalore(Dakshin Kannad),FAQ,Mangalore APMC,2600,2200,2400,Karnataka,Jaya\n",
        encoding="utf-8",
    )

    # Updated district CSV with overlapping dates + newer distinct dates
    modern_csv = tmp_path / "paddy_modern.csv"
    modern_csv.write_text(
        CSV_HEADER
        + "10/03/2026,Paddy(Dhan)(Common),2,Shivamogga,FAQ,Shivamogga APMC,2510,2120,2340,Karnataka,Sona\n"
        + "12/03/2026,Paddy(Common),2,Shivamogga,FAQ,Shivamogga APMC,2550,2200,2410,Karnataka,Sona\n"
        + "10/03/2026,Paddy(Common),2,Mysuru,FAQ,Mysuru APMC,2480,2050,2280,Karnataka,Paddy Medium\n"
        + "11/03/2026,Paddy(Common),2,Mysuru,FAQ,Mysuru APMC,2500,2100,2320,Karnataka,Paddy Medium\n"
        + "10/03/2026,Paddy(Common),2,Dakshina Kannada,FAQ,Mangalore APMC,2620,2210,2450,Karnataka,Jaya\n"
        + "11/03/2026,Paddy(Common),2,Dakshina Kannada,FAQ,Mangalore APMC,2650,2250,2480,Karnataka,Jaya\n",
        encoding="utf-8",
    )

    records, stats = importer.load_and_deduplicate_csvs(tmp_path)
    assert stats["files_processed"] == 2
    assert stats["total_rows_read"] == 10
    assert stats["duplicates_skipped"] == 3  # 1 overlap per merged district pair
    assert stats["unique_rows"] == 7
    assert stats["districts"] == ["Dakshina Kannada", "Mysuru", "Shivamogga"]

    # Ensure zero duplicate (district, market_name, commodity, variety, arrival_date) keys
    dedup_keys = [
        (r["district"], r["market_name"], r["commodity"], r["variety"], r["arrival_date"])
        for r in records
    ]
    assert len(dedup_keys) == len(set(dedup_keys))

    by_key = {(r["district"], r["market_name"], r["variety"], r["arrival_date"]): r for r in records}
    # Latest non-null modal_price kept on merged duplicate date
    assert by_key[("Shivamogga", "Shivamogga APMC", "Sona", date(2026, 3, 10))]["modal_price_inr"] == 2340.0
    assert by_key[("Dakshina Kannada", "Mangalore APMC", "Jaya", date(2026, 3, 10))]["modal_price_inr"] == 2450.0
    assert by_key[("Mysuru", "Mysuru APMC", "Paddy Medium", date(2026, 3, 10))]["modal_price_inr"] == 2280.0

    # Persist into isolated SQLite DB and verify Commodity -> Mandi -> Variety drill-down for Paddy
    db_file = tmp_path / "paddy_merge.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    try:
        summary = importer.import_csv_directory(path=tmp_path, database_url=db_url)
        assert summary["total_rows_imported"] == 7

        VerifySession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = VerifySession()
        try:
            l1 = agmarknet.get_commodity_mandis_summary(db, commodity_name="Paddy", state="Karnataka")
            assert l1["commodity"] == "Paddy (Fine)"
            assert l1["display_name"] == "Paddy"
            assert {m["district"] for m in l1["mandis"]} == {"Dakshina Kannada", "Mysuru", "Shivamogga"}

            l2 = agmarknet.get_mandi_varieties(db, commodity_name="Paddy", market_name="Shivamogga APMC", state="Karnataka")
            assert l2["district"] == "Shivamogga"
            assert l2["auto_skip_to_variety"] == "Sona"

            l3 = agmarknet.get_mandi_variety_analytics(
                db,
                commodity_name="Paddy",
                market_name="Shivamogga APMC",
                variety="Sona",
                state="Karnataka",
            )
            assert l3["has_data"] is True
            assert l3["district"] == "Shivamogga"
            # 3 continuous dates (10, 11, 12 Mar) from merged Shimoga + Shivamogga
            assert len(l3["series_1y"]) == 3
            assert len(l3["history_30d"]) == 3
        finally:
            db.close()
    finally:
        engine.dispose()


def test_paddy_price_bounds_and_variety_normalization(tmp_path):
    """Paddy CSV import rejects <1200 or >4800 prices, purges invalid DB rows, and normalizes all Paddy varieties."""
    variety_cases = [
        ("Paddy", "Common Paddy"),
        ("Common", "Common Paddy"),
        ("Other", "Common Paddy"),
        ("Paddy Medium", "Paddy Medium"),
        ("Paddy RNR new", "RNR Paddy"),
        ("Sona", "Sona"),
        ("Sona Mahsuri", "Sona Masuri"),
        ("Paddy fine", "Paddy Fine"),
        ("Paddy Dappa", "Paddy Dappa"),
        ("Sanna Bhatta", "Sanna Bhatta"),
        ("Hassan Dappa", "Hassan Dappa"),
        ("Kaveri Sona", "Kaveri Sona"),
        ("I.R. 64", "IR-64"),
        ("Jaya", "Jaya"),
        ("Paddy Coarse", "Paddy Coarse"),
        ("Putta - Bhatta ( White rice)", "Putta Bhatta"),
    ]
    for raw_var, expected_var in variety_cases:
        assert agmarknet.normalize_variety("Paddy (Fine)", raw_var) == expected_var
    assert agmarknet.normalize_variety("Paddy (Fine)", "api") is None

    csv_file = tmp_path / "paddy_bounds.csv"
    csv_file.write_text(
        CSV_HEADER
        # Out-of-bounds Paddy rows -> must be rejected
        + "01/12/2026,Paddy(Common),2,Bengaluru,FAQ,Bengaluru APMC,9000,8500,8750,Karnataka,Paddy\n"
        + "01/12/2026,Paddy(Common),2,Bidar,FAQ,Bidar APMC,7000,6500,6800,Karnataka,Sona\n"
        + "01/12/2026,Paddy(Common),2,Raichur,FAQ,Sindhanur APMC,6000,5600,5800,Karnataka,Sona\n"
        + "01/12/2026,Paddy(Common),2,Davangere,FAQ,Harihara APMC,24000,2400,24000,Karnataka,Paddy RNR new\n"
        + "01/12/2026,Paddy(Common),2,Koppal,FAQ,Gangavathi APMC,250,150,200,Karnataka,Paddy Medium\n"
        + "01/12/2026,Paddy(Common),2,Yadgiri,FAQ,Shorapur APMC,2650,1100,2215,Karnataka,Sona\n"
        + "01/12/2026,Paddy(Common),2,Mandya,FAQ,Maddur APMC,26000,2300,2370,Karnataka,Paddy\n"
        # Valid Paddy rows -> must be kept and normalized
        + "02/12/2026,Paddy(Common),2,Raichur,FAQ,Sindhanur APMC,2950,2400,2750,Karnataka,Sona\n"
        + "02/12/2026,Paddy(Common),2,Raichur,FAQ,Sindhanur APMC,2600,2200,2450,Karnataka,Paddy RNR new\n"
        + "02/12/2026,Paddy(Common),2,Raichur,FAQ,Sindhanur APMC,2500,2100,2320,Karnataka,Other\n"
        + "02/12/2026,Paddy(Common),2,Raichur,FAQ,Sindhanur APMC,3100,2500,2850,Karnataka,Putta - Bhatta ( White rice)\n",
        encoding="utf-8",
    )

    records, stats = importer.load_and_deduplicate_csvs(tmp_path)
    assert stats["total_rows_read"] == 11
    assert stats["invalid_skipped"] == 7
    assert stats["unique_rows"] == 4
    assert {r["variety"] for r in records} == {"Sona", "RNR Paddy", "Common Paddy", "Putta Bhatta"}
    for r in records:
        assert 1200.0 <= r["min_price_inr"] <= r["modal_price_inr"] <= r["max_price_inr"] <= 4800.0

    # Verify purge_invalid_paddy_price_rows removes existing out-of-bounds DB rows
    db_file = tmp_path / "paddy_purge.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        for idx, (mkt, dist, bad_modal) in enumerate([
            ("Bengaluru APMC", "Bengaluru", 8750.0),
            ("Bidar APMC", "Bidar", 6800.0),
            ("Sindhanur APMC", "Raichur", 5800.0),
            ("Harihara APMC", "Davanagere", 24000.0),
            ("Gangavathi APMC", "Koppal", 200.0),
        ]):
            db.add(
                models.MarketPriceHistory(
                    commodity="Paddy (Fine)",
                    variety="Sona",
                    market_name=mkt,
                    district=dist,
                    state="Karnataka",
                    arrival_date=date(2026, 11, 10 + idx),
                    year=2026,
                    month=11,
                    modal_price_inr=bad_modal,
                    min_price_inr=bad_modal,
                    max_price_inr=bad_modal,
                    source="agmarknet_live",
                    recorded_at=utc_now(),
                )
            )
        db.commit()
        purged = agmarknet.purge_invalid_paddy_price_rows(db)
        assert purged == 5
        assert db.query(models.MarketPriceHistory).count() == 0
    finally:
        db.close()
        engine.dispose()
