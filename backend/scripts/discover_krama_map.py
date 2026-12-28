import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import httpx
from bs4 import BeautifulSoup

URL_PATTERN = re.compile(r"window\.open\(['\"]([^'\"]+)['\"]")

def clean_english(text: str) -> str:
    part = text.split("/")[0].replace("(*)", "").strip()
    return " ".join(part.split())

def discover():
    url = "https://krama.karnataka.gov.in/Home"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
        "Accept": "text/html,application/xhtml+xml",
    }
    with httpx.Client(timeout=25.0, follow_redirects=True) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    seen = set()
    mappings = []

    for a in soup.find_all("a", onclick=True):
        m = URL_PATTERN.search(a.get("onclick", ""))
        if not m:
            continue
        rel_url = m.group(1)
        if "DailyMrktPriceRep2" not in rel_url:
            continue

        qs = parse_qs(urlparse(rel_url).query)
        rep = qs.get("Rep", [""])[0]
        if rep != "Var":
            continue

        comm_code = qs.get("CommCode", [None])[0]
        var_code = qs.get("VarCode", [None])[0]
        comm_raw = qs.get("CommName", [""])[0]
        var_raw = qs.get("VarName", [a.get_text(" ", strip=True)])[0]

        if not (comm_code and var_code):
            continue
        key = (comm_code, var_code)
        if key in seen:
            continue
        seen.add(key)

        mappings.append({
            "comm_code": comm_code,
            "var_code": var_code,
            "comm_name_raw": comm_raw,
            "var_name_raw": var_raw,
            "krama_commodity": clean_english(comm_raw),
            "krama_variety": clean_english(var_raw),
        })

    out_path = Path("backend/data/krama_commodity_map.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(mappings, indent=2, ensure_ascii=False), encoding="utf-8")
    comms = sorted({m["krama_commodity"] for m in mappings})
    print(f"Saved {len(mappings)} varieties across {len(comms)} commodities -> {out_path}")
    print("KRAMA Commodities:", comms)

if __name__ == "__main__":
    discover()
