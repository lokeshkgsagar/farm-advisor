from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

try:
    import models
except ImportError:
    from backend import models  # type: ignore

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
RELAY_BASE = os.getenv(
    "KRAMA_RELAY_BASE",
    "https://agmarknet-relay.lokeshkagodu.workers.dev/krama",
)
DIRECT_BASE = "https://krama.karnataka.gov.in"
MAP_PATH = Path(__file__).resolve().parents[1] / "data" / "krama_commodity_map.json"

KRAMA_TO_DB_COMMODITY: dict[str, str] = {
    "Apple": "Apple",
    "Arecanut": "Areca Nut",
    "Banana": "Banana (Yelakki/Robusta)",
    "Banana Green": "Banana (Yelakki/Robusta)",
    "Pepper": "Black Pepper",
    "Brinjal": "Brinjal",
    "Cabbage": "Cabbage",
    "Cauliflower": "Cauliflower",
    "Bengalgram": "Chana (Bengal Gram)",
    "Copra": "Coconut (Copra)",
    "Maize": "Corn / Maize",
    "Cotton": "Cotton (Kapas)",
    "Ginger": "Ginger (Fresh)",
    "Green Ginger": "Ginger (Fresh)",
    "Grapes": "Grapes",
    "Dry Chillies": "Green/Dry Chilli",
    "Green Chilly": "Green/Dry Chilli",
    "Chilly Red": "Green/Dry Chilli",
    "Groundnut": "Groundnut",
    "Jowar": "Jowar",
    "Mango": "Mango (Alphonso/Totapuri)",
    "Ladies Finger": "Okra (Bhindi)",
    "Onion": "Onion",
    "Paddy": "Paddy (Fine)",
    "Papaya": "Papaya",
    "Pomagranate": "Pomegranate",
    "Pomegranate": "Pomegranate",
    "Potato": "Potato",
    "Ragi": "Ragi (Finger Millet)",
    "Soyabeen": "Soybean",
    "Soybean": "Soybean",
    "Mousambi": "Sweet Orange (Mosambi)",
    "Tomato": "Tomato",
    "Tur": "Tur (Arhar)",
    "Redgram": "Tur (Arhar)",
    "Turmeric": "Turmeric",
    "Wheat": "Wheat",
}

# Explicit spelling bridges where KRAMA variety text differs from existing Neon series
EXACT_VARIETY_ALIASES: dict[tuple[str, str], str] = {
    # Areca Nut
    ("Areca Nut", "bilegotu"): "B.Gotu",
    ("Areca Nut", "kempugotu"): "Kempgotu",
    ("Areca Nut", "red"): "RED",
    ("Areca Nut", "coca"): "COCA",
    ("Areca Nut", "pudi"): "PUDI",
    ("Areca Nut", "chippu"): "CHIPPU",
    ("Areca Nut", "factory"): "FACTORY",
    ("Areca Nut", "hannadike"): "HANNADIKE",
    ("Areca Nut", "churu"): "Churu",
    ("Areca Nut", "tattibettee"): "Tattibettee",
    # Paddy (Fine)
    ("Paddy (Fine)", "paddy"): "Common Paddy",
    ("Paddy (Fine)", "i.r. 64"): "IR-64",
    ("Paddy (Fine)", "ir 64"): "IR-64",
    ("Paddy (Fine)", "sona mahsuri"): "Sona Masuri",
    ("Paddy (Fine)", "sona masuri new"): "Sona Masuri (New)",
    ("Paddy (Fine)", "sona masuri old"): "SONA MASURI OLD",
    ("Paddy (Fine)", "paddy rnr new"): "RNR Paddy",
    ("Paddy (Fine)", "paddy rnr old"): "RNR Paddy (Old)",
    ("Paddy (Fine)", "paddy sona"): "PADDY SONA",
    ("Paddy (Fine)", "paddy fine variety"): "PADDY FINE VARIETY",
    ("Paddy (Fine)", "paddy medium variety"): "PADDY MEDIUM VARIETY",
    ("Paddy (Fine)", "paddy coarse variety"): "PADDY COARSE VARIETY",
}

MARKET_KEY_ALIASES: dict[str, str] = {
    "BANGALORE": "BENGALURU",
    "BELGAUM": "BELAGAVI",
    "BELLARY": "BALLARI",
    "BIJAPUR": "VIJAYAPURA",
    "CHIKMAGALUR": "CHIKKAMAGALURU",
    "CHICKMAGALUR": "CHIKKAMAGALURU",
    "DAVANAGERE": "DAVANGERE",
    "GULBARGA": "KALABURAGI",
    "HUBLI": "HUBBALLI",
    "MANGALORE": "MANGALURU",
    "MANGLORE": "MANGALURU",
    "MYSORE": "MYSURU",
    "SAGARA": "SAGAR",
    "SHIMOGA": "SHIVAMOGGA",
    "TUMKUR": "TUMAKURU",
    "YELLAPURA": "YELLAPUR",
}

# Fallback taluk/town -> Karnataka district map for markets not yet in Neon
KARNATAKA_TALUK_DISTRICTS: dict[str, str] = {
    "AFZALPUR": "Kalaburagi", "ALAND": "Kalaburagi", "ALUR": "Hassan",
    "ANKOLA": "Uttara Kannada", "ANNIGERI": "Dharwad", "ARAKALGUD": "Hassan",
    "ARASIKERE": "Hassan", "ATHANI": "Belagavi", "AURAD": "Bidar",
    "BADAMI": "Bagalkot", "BAGEPALLI": "Chikkaballapur", "BAILAHONGAL": "Belagavi",
    "BAILHONGAL": "Belagavi", "BANGARPET": "Kolar", "BANTWALA": "Dakshina Kannada",
    "BASAVAKALYANA": "Bidar", "BASAVANA BAGEWADI": "Vijayapura", "BELTHANGADI": "Dakshina Kannada",
    "BELUR": "Hassan", "BHADRAVATHI": "Shivamogga", "BHALKI": "Bidar",
    "BHATKAL": "Uttara Kannada", "BILAGI": "Bagalkot", "BYADGI": "Haveri",
    "CHALLAKERE": "Chitradurga", "CHANNAGIRI": "Davanagere", "CHANNAPATNA": "Ramanagara",
    "CHANNARAYAPATNA": "Hassan", "CHIKKANAYAKANAHALLI": "Tumakuru", "CHIKKODI": "Belagavi",
    "CHINCHOLI": "Kalaburagi", "CHINTAMANI": "Chikkaballapur", "CHITTAPUR": "Kalaburagi",
    "DEVADURGA": "Raichur", "DEVANAHALLI": "Bengaluru Rural", "DODDABALLAPURA": "Bengaluru Rural",
    "GAJENDRAGAD": "Gadag", "GANGAVATHI": "Koppal", "GAURIBIDANUR": "Chikkaballapur",
    "GOKAK": "Belagavi", "GONIKOPPAL": "Kodagu", "GUBBI": "Tumakuru",
    "GUNDLUPET": "Chamarajanagar", "HAGARIBOMMANAHALLI": "Vijayanagara", "HALIYAL": "Uttara Kannada",
    "HANGAL": "Haveri", "HARAPANAHALLI": "Vijayanagara", "HARIHAR": "Davanagere",
    "HIREKERUR": "Haveri", "HIRIYUR": "Chitradurga", "HOLALKERE": "Chitradurga",
    "HOLENARASIPURA": "Hassan", "HONNALI": "Davanagere", "HONNAVAR": "Uttara Kannada",
    "HOSADURGA": "Chitradurga", "HOSANAGARA": "Shivamogga", "HOSKOTE": "Bengaluru Rural",
    "HOSPET": "Vijayanagara", "HOSAPETE": "Vijayanagara", "HUBBALLI": "Dharwad",
    "HULIYAR": "Tumakuru", "HOSAKOTE": "Bengaluru Rural", "BANGARAPETE": "Kolar", "DODDABALLAPUR": "Bengaluru Rural", "GOWRIBIDANUR": "Chikkaballapur", "KOTTUR": "Vijayanagara", "HUMNABAD": "Bidar", "HUNGUND": "Bagalkot", "HUNSUR": "Mysuru",
    "ILKAL": "Bagalkot", "INDI": "Vijayapura", "JAGALUR": "Davanagere",
    "JAMKHANDI": "Bagalkot", "JEWARGI": "Kalaburagi", "KADUR": "Chikkamagaluru",
    "KALGHATGI": "Dharwad", "KANAKAPURA": "Ramanagara", "KARATAGI": "Koppal",
    "KARKALA": "Udupi", "KARWAR": "Uttara Kannada", "KOLLEGAL": "Chamarajanagar",
    "KOPPA": "Chikkamagaluru", "KORATAGERE": "Tumakuru", "KOTTURU": "Vijayanagara",
    "KR NAGAR": "Mysuru", "KR PETE": "Mandya", "KUDLIGI": "Vijayanagara",
    "KUMTA": "Uttara Kannada", "KUNDAPURA": "Udupi", "KUNDGOL": "Dharwad",
    "KUNIGAL": "Tumakuru", "KUSHALNAGAR": "Kodagu", "KUSHTAGI": "Koppal",
    "LAXMESHWAR": "Gadag", "LINGASUGUR": "Raichur", "MADDUR": "Mandya",
    "MADHUGIRI": "Tumakuru", "MADIKERI": "Kodagu", "MAGADI": "Ramanagara",
    "MAHALINGPUR": "Bagalkot", "MALAVALLI": "Mandya", "MALUR": "Kolar",
    "MANVI": "Raichur", "MOLAKALMURU": "Chitradurga", "MUDDEBIHAL": "Vijayapura",
    "MUDHOL": "Bagalkot", "MUDIGERE": "Chikkamagaluru", "MULBAGAL": "Kolar",
    "MUNDARGI": "Gadag", "MUNDGOD": "Uttara Kannada", "NAGAMANGALA": "Mandya",
    "NANJANGUD": "Mysuru", "NARGUND": "Gadag", "NAVALGUND": "Dharwad",
    "NELAMANGALA": "Bengaluru Rural", "NIPANI": "Belagavi", "PANDAVAPURA": "Mandya",
    "PAVAGADA": "Tumakuru", "PERIYAPATNA": "Mysuru", "PUTTUR": "Dakshina Kannada",
    "RAMDURG": "Belagavi", "RANEBENNUR": "Haveri", "RON": "Gadag",
    "SAGAR": "Shivamogga", "SAKLESHPUR": "Hassan", "SANDUR": "Ballari",
    "SAUNDATTI": "Belagavi", "SAVANUR": "Haveri", "SEDAM": "Kalaburagi",
    "SHAHAPUR": "Yadgir", "SHIGGAON": "Haveri", "SHIKARIPURA": "Shivamogga",
    "SHORAPUR": "Yadgir", "SIDDAPURA": "Uttara Kannada", "SIDLAGHATTA": "Chikkaballapur",
    "SINDAGI": "Vijayapura", "SINDHANUR": "Raichur", "SIRA": "Tumakuru",
    "SIRSI": "Uttara Kannada", "SIRUGUPPA": "Ballari", "SOMWARPET": "Kodagu",
    "SORABA": "Shivamogga", "SRINGERI": "Chikkamagaluru", "SRINIVASPUR": "Kolar",
    "SRIRANGAPATNA": "Mandya", "SULLIA": "Dakshina Kannada", "T NARASIPURA": "Mysuru",
    "TALIKOTE": "Vijayapura", "TARIKERE": "Chikkamagaluru", "THIRTHAHALLI": "Shivamogga",
    "TIPTUR": "Tumakuru", "TURUVEKERE": "Tumakuru", "VIRAJPET": "Kodagu",
    "YELBURGA": "Koppal", "YELLAPUR": "Uttara Kannada",
}


def _market_key(raw_name: str) -> str:
    cleaned = re.sub(r"\bAPMC\b", "", raw_name, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^A-Za-z0-9\s]", " ", cleaned)
    cleaned = " ".join(cleaned.upper().split())
    return MARKET_KEY_ALIASES.get(cleaned, cleaned)


def _load_db_market_lookup(db: Session) -> dict[str, tuple[str, str]]:
    """Build normalized_key -> (canonical market_name, district) from Neon."""
    lookup: dict[str, tuple[str, str]] = {}
    rows = db.execute(
        text(
            "SELECT market_name, district, COUNT(*) AS cnt "
            "FROM market_price_history WHERE state = 'Karnataka' "
            "GROUP BY market_name, district ORDER BY cnt DESC"
        )
    ).fetchall()

    for mkt_name, dist, _cnt in rows:
        if not mkt_name:
            continue
        key = _market_key(mkt_name)
        if key not in lookup:
            lookup[key] = (mkt_name, dist or mkt_name.replace(" APMC", "").strip())
    return lookup


def _load_db_variety_lookup(db: Session) -> dict[tuple[str, str], str]:
    """Build (commodity, variety_lower) -> most-frequent canonical DB variety."""
    lookup: dict[tuple[str, str], str] = {}
    rows = db.execute(
        text(
            "SELECT commodity, variety, COUNT(*) AS cnt "
            "FROM market_price_history WHERE state = 'Karnataka' AND variety <> '' "
            "GROUP BY commodity, variety ORDER BY cnt DESC"
        )
    ).fetchall()

    for comm, var, _cnt in rows:
        key = (comm, var.strip().lower())
        if key not in lookup:
            lookup[key] = var.strip()
    return lookup


def _resolve_variety(
    db_commodity: str,
    raw_variety: str,
    variety_lookup: dict[tuple[str, str], str],
) -> str:
    cleaned = " ".join(raw_variety.strip().split())
    v_low = cleaned.lower()
    if (db_commodity, v_low) in EXACT_VARIETY_ALIASES:
        return EXACT_VARIETY_ALIASES[(db_commodity, v_low)]
    if (db_commodity, v_low) in variety_lookup:
        return variety_lookup[(db_commodity, v_low)]
    return cleaned


def _resolve_market(
    raw_market: str, lookup: dict[str, tuple[str, str]]
) -> tuple[str, str]:
    key = _market_key(raw_market)
    if key in lookup:
        return lookup[key]
    title = " ".join(raw_market.strip().split()).title()
    canonical = title if "apmc" in title.lower() else f"{title} APMC"
    district = KARNATAKA_TALUK_DISTRICTS.get(key, title)
    return canonical, district


def _parse_float(val: str) -> float | None:
    cleaned = val.replace(",", "").strip()
    if not cleaned or cleaned in {"-", "--", "NA", "N/A"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_date(val: str) -> date | None:
    val = val.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def parse_krama_html(
    html: str,
    db_commodity: str,
    canonical_variety: str,
    market_lookup: dict[str, tuple[str, str]],
    cutoff_date: date | None = None,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[dict[str, Any]] = []

    for table in soup.find_all("table"):
        trs = table.find_all("tr")
        header_idx = None
        col_map: dict[str, int] = {}

        for idx, tr in enumerate(trs[:6]):
            cells = [c.get_text(" ", strip=True).lower() for c in tr.find_all(["th", "td"])]
            if any("market" in c for c in cells) and any("modal" in c for c in cells):
                header_idx = idx
                for c_i, text_val in enumerate(cells):
                    if "market" in text_val and "date" not in text_val and "market" not in col_map:
                        col_map["market"] = c_i
                    elif "date" in text_val and "date" not in col_map:
                        col_map["date"] = c_i
                    elif "min" in text_val and "min" not in col_map:
                        col_map["min"] = c_i
                    elif "max" in text_val and "max" not in col_map:
                        col_map["max"] = c_i
                    elif "modal" in text_val and "modal" not in col_map:
                        col_map["modal"] = c_i
                break

        if header_idx is None or not {"market", "date", "min", "max", "modal"}.issubset(col_map):
            continue

        min_required_cols = max(col_map.values()) + 1
        for tr in trs[header_idx + 1 :]:
            cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cols) < min_required_cols:
                continue

            raw_market = cols[col_map["market"]]
            if not raw_market or raw_market.lower().startswith(("total", "average", "avg")):
                continue

            arr_date = _parse_date(cols[col_map["date"]])
            min_p = _parse_float(cols[col_map["min"]])
            max_p = _parse_float(cols[col_map["max"]])
            modal_p = _parse_float(cols[col_map["modal"]])

            if not (arr_date and min_p and max_p and modal_p):
                continue
            if cutoff_date and arr_date < cutoff_date:
                continue
            if min_p <= 0 or max_p < min_p or not (min_p <= modal_p <= max_p):
                continue

            market_name, district = _resolve_market(raw_market, market_lookup)
            rows.append(
                {
                    "commodity": db_commodity,
                    "variety": canonical_variety,
                    "market_name": market_name,
                    "district": district,
                    "state": "Karnataka",
                    "arrival_date": arr_date,
                    "year": arr_date.year,
                    "month": arr_date.month,
                    "modal_price_inr": modal_p,
                    "min_price_inr": min_p,
                    "max_price_inr": max_p,
                    "source": "krama_daily",
                    "recorded_at": datetime.now(timezone.utc).replace(tzinfo=None),
                }
            )
        if rows:
            break

    return rows


async def _fetch_with_retry(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str],
    headers: dict[str, str],
    retries: int = 2,
) -> str:
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code in {502, 503, 504, 522, 524} and attempt < retries:
                await asyncio.sleep(2.0)
                continue
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(2.0)
    raise RuntimeError(f"KRAMA fetch failed after {retries} attempts: {last_exc}")


def _bulk_upsert(db: Session, rows: list[dict[str, Any]], batch_size: int = 200) -> int:
    if not rows:
        return 0
    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
    table = models.MarketPriceHistory.__table__

    total = 0
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        stmt = insert_fn(table).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["commodity", "state", "market_name", "arrival_date", "variety"],
            set_={
                "district": stmt.excluded.district,
                "year": stmt.excluded.year,
                "month": stmt.excluded.month,
                "modal_price_inr": stmt.excluded.modal_price_inr,
                "min_price_inr": stmt.excluded.min_price_inr,
                "max_price_inr": stmt.excluded.max_price_inr,
                "source": stmt.excluded.source,
                "recorded_at": stmt.excluded.recorded_at,
            },
            where=table.c.source != "agmarknet_official_csv",
        )
        db.execute(stmt)
        total += len(batch)
    db.commit()
    return total


async def _commit_batch(
    rows: list[dict[str, Any]],
    db: Session | None,
    session_factory: Any,
) -> int:
    if not rows:
        return 0
    if db is not None:
        return _bulk_upsert(db, rows)
    for attempt in range(2):
        write_db = session_factory()
        try:
            return _bulk_upsert(write_db, rows)
        except Exception:
            write_db.rollback()
            if attempt == 1:
                raise
            await asyncio.sleep(2.0)
        finally:
            write_db.close()
    return 0


async def sync_krama_daily(
    db: Session | None = None,
    target_date: date | None = None,
    session_factory: Any = None,
    delay_sec: float = 0.25,
    concurrency: int = 4,
    max_varieties: int | None = None,
    commodity_filter: str | None = None,
    max_age_days: int = 14,
    use_relay: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not MAP_PATH.exists():
        raise FileNotFoundError(f"Missing variety map at {MAP_PATH}")

    all_items = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    tracked = [
        {**item, "db_commodity": KRAMA_TO_DB_COMMODITY[item["krama_commodity"]]}
        for item in all_items
        if item["krama_commodity"] in KRAMA_TO_DB_COMMODITY
    ]
    if commodity_filter:
        cf = commodity_filter.strip().lower()
        tracked = [t for t in tracked if cf in t["db_commodity"].lower()]
    if max_varieties:
        tracked = tracked[:max_varieties]

    run_date = target_date or datetime.now(IST).date()
    date_str = run_date.strftime("%d/%m/%Y")
    cutoff_date = run_date - timedelta(days=max_age_days)

    relay_secret = os.getenv("RELAY_SECRET", "")
    if use_relay and relay_secret:
        endpoint = f"{RELAY_BASE}/MainPage/DailyMrktPriceRep2.aspx"
        headers = {"X-Relay-Secret": relay_secret}
    else:
        endpoint = f"{DIRECT_BASE}/MainPage/DailyMrktPriceRep2.aspx"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
            "Referer": f"{DIRECT_BASE}/Home",
        }

    if db is not None:
        market_lookup = _load_db_market_lookup(db)
        variety_lookup = _load_db_variety_lookup(db)
    elif session_factory is not None:
        lookup_db = session_factory()
        try:
            market_lookup = _load_db_market_lookup(lookup_db)
            variety_lookup = _load_db_variety_lookup(lookup_db)
        finally:
            lookup_db.close()
    else:
        raise ValueError("Provide either db or session_factory")

    sem = asyncio.Semaphore(max(1, concurrency))
    limits = httpx.Limits(max_connections=concurrency + 4, max_keepalive_connections=concurrency)
    total_parsed = 0
    total_upserted = 0
    failed_varieties = 0
    sample_rows: list[dict[str, Any]] = []
    started = datetime.now(timezone.utc)

    async def fetch_one(client: httpx.AsyncClient, item: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
        canonical_var = _resolve_variety(
            item["db_commodity"], item["krama_variety"], variety_lookup
        )
        params = {
            "Rep": "Var",
            "CommCode": item["comm_code"],
            "VarCode": item["var_code"],
            "Date": date_str,
            "CommName": item["krama_commodity"],
            "VarName": item["krama_variety"],
        }
        async with sem:
            try:
                html = await _fetch_with_retry(client, endpoint, params, headers, retries=2)
                parsed = parse_krama_html(
                    html,
                    db_commodity=item["db_commodity"],
                    canonical_variety=canonical_var,
                    market_lookup=market_lookup,
                    cutoff_date=cutoff_date,
                )
                return parsed, False
            except Exception as exc:
                logger.warning(
                    "KRAMA failed for %s (%s): %s",
                    item["krama_commodity"],
                    item["krama_variety"],
                    exc,
                )
                return [], True
            finally:
                if delay_sec > 0:
                    await asyncio.sleep(delay_sec)

    chunk_size = 25
    print(
        f"[krama-sync] Starting {len(tracked)} varieties for {run_date} "
        f"(concurrency={concurrency}, via={'mumbai_relay' if (use_relay and relay_secret) else 'direct'})",
        flush=True,
    )

    async with httpx.AsyncClient(timeout=18.0, follow_redirects=True, limits=limits) as client:
        for start in range(0, len(tracked), chunk_size):
            chunk = tracked[start : start + chunk_size]
            results = await asyncio.gather(*(fetch_one(client, item) for item in chunk))

            deduped: dict[tuple, dict[str, Any]] = {}
            chunk_failed = 0
            for parsed_rows, is_failed in results:
                if is_failed:
                    chunk_failed += 1
                for row in parsed_rows:
                    key = (
                        row["commodity"],
                        row["state"],
                        row["market_name"],
                        row["arrival_date"],
                        row["variety"],
                    )
                    deduped[key] = row

            clean_chunk = list(deduped.values())
            failed_varieties += chunk_failed
            total_parsed += len(clean_chunk)

            if len(sample_rows) < 8:
                sample_rows.extend(clean_chunk[: 8 - len(sample_rows)])

            chunk_upserted = 0
            if not dry_run and clean_chunk:
                chunk_upserted = await _commit_batch(clean_chunk, db, session_factory)
                total_upserted += chunk_upserted

            done = min(start + len(chunk), len(tracked))
            elapsed = int((datetime.now(timezone.utc) - started).total_seconds())
            print(
                f"[krama-sync] {done}/{len(tracked)} varieties | "
                f"batch_rows={len(clean_chunk)} | upserted_total={total_upserted} | "
                f"failed_total={failed_varieties} | elapsed={elapsed}s",
                flush=True,
            )

    return {
        "ok": total_parsed > 0,
        "source": "krama_daily",
        "via": "mumbai_relay" if (use_relay and relay_secret) else "direct",
        "date": run_date.isoformat(),
        "varieties_checked": len(tracked),
        "rows_parsed": total_parsed,
        "upserted": total_upserted,
        "failed_varieties": failed_varieties,
        "dry_run": dry_run,
        "sample": [
            {
                "commodity": r["commodity"],
                "variety": r["variety"],
                "market_name": r["market_name"],
                "district": r["district"],
                "date": r["arrival_date"].isoformat(),
                "modal": r["modal_price_inr"],
            }
            for r in sample_rows
        ],
    }
