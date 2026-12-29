"""
Live Agricultural News Ingestion Service for Farm Advisor.

Pulls genuine, original Indian & state-level agricultural news asynchronously
using `httpx` and stdlib `xml.etree.ElementTree` (Render 512 MB RAM safe):
  1. The Hindu Agriculture RSS
  2. The Hindu BusinessLine Agri-Business RSS
  3. PIB India Press Releases RSS (strictly agriculture-filtered)
  4. Topic-targeted Google News India RSS queries scoped to (state + India)

Includes:
  - Strict agricultural relevance filtering (rejects politics/sports/celebrity noise)
  - Deduplication by canonical URL, normalized title, and token overlap
  - Deterministic classification into the 9 existing topic IDs (1..9)
  - Thumbnail extraction priority:
      1) RSS media:content / media:thumbnail / enclosure / inline <img>
      2) Bounded concurrent <head> fetch (<=3s timeout, <=64 KB) for og:image/twitter:image
      3) Guaranteed local topic fallback image `/news-thumbs/topic-{id}.jpg`
  - Bounded TTL in-memory cache (maxsize=16, 45 min TTL) keyed by (state, lang)
  - Optional batched Gemini localization for non-English languages with strict timeout
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse, urlunparse
import xml.etree.ElementTree as ET
import zlib

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

import config
from database import utc_now
import language_config
import models
from news_templates import (
    LANG_DISPLAY_NAMES,
    format_read_time,
    get_localized_categories,
    normalize_news_lang,
    resolve_location_and_state,
)

try:
    from google import genai
    from google.genai import types as gtypes

    HAS_GENAI_SDK = True
except ImportError:
    genai = None
    gtypes = None
    HAS_GENAI_SDK = False

logger = logging.getLogger("agri_news_service")

# ---------------------------------------------------------------------------
# Feed URLs & Constants
# ---------------------------------------------------------------------------

THE_HINDU_AGRI_RSS = "https://www.thehindu.com/sci-tech/agriculture/?service=rss"
BUSINESSLINE_AGRI_RSS = "https://www.thehindubusinessline.com/economy/agri-business/feeder/default.rss"
PIB_PRESS_RELEASE_RSS = "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"

THE_HINDU_STATE_RSS: Dict[str, str] = {
    "Karnataka": "https://www.thehindu.com/news/national/karnataka/?service=rss",
    "Tamil Nadu": "https://www.thehindu.com/news/national/tamil-nadu/?service=rss",
    "Kerala": "https://www.thehindu.com/news/national/kerala/?service=rss",
    "Andhra Pradesh": "https://www.thehindu.com/news/national/andhra-pradesh/?service=rss",
    "Telangana": "https://www.thehindu.com/news/national/telangana/?service=rss",
}

CENTRAL_STATE_LABEL = "All India"
DEFAULT_CORE_STATES: Tuple[str, ...] = (
    "Karnataka",
    "Maharashtra",
    "Tamil Nadu",
    "Andhra Pradesh",
    "Telangana",
    "Kerala",
)

GOOGLE_NEWS_BASE = "https://news.google.com/rss/search"

NEWS_CACHE_TTL_SECONDS = 45 * 60  # 45 minutes
NEWS_CACHE_MAX_SIZE = 32
MAX_ARTICLES_PER_TOPIC = 4
MAX_OG_FETCH_PER_CYCLE = 24
OG_FETCH_TIMEOUT_SECONDS = 3.0
OG_FETCH_MAX_BYTES = 65536  # 64 KB
FEED_TIMEOUT_SECONDS = 8.0
TRANSLATION_TIMEOUT_SECONDS = 18.0
TRANSLATION_CANDIDATE_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash-lite"]

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; FarmAdvisorBot/1.0; +https://farm-advisor-2ni.pages.dev) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
}

DOMAIN_SOURCE_MAP: Dict[str, str] = {
    "thehindu.com": "The Hindu",
    "thehindubusinessline.com": "BusinessLine",
    "pib.gov.in": "PIB India",
    "deccanherald.com": "Deccan Herald",
    "krishijagran.com": "Krishi Jagran",
    "indianexpress.com": "The Indian Express",
    "timesofindia.indiatimes.com": "The Times of India",
    "economictimes.indiatimes.com": "The Economic Times",
    "hindustantimes.com": "Hindustan Times",
    "livemint.com": "Mint",
    "business-standard.com": "Business Standard",
    "downtoearth.org.in": "Down To Earth",
    "agritech.tnau.ac.in": "TNAU Agritech",
    "newindianexpress.com": "The New Indian Express",
    "thebetterindia.com": "The Better India",
    "financialexpress.com": "Financial Express",
    "ndtv.com": "NDTV",
    "news18.com": "News18",
    "indiatoday.in": "India Today",
    "theprint.in": "ThePrint",
    "scroll.in": "Scroll.in",
    "tribuneindia.com": "The Tribune",
    "deccanchronicle.com": "Deccan Chronicle",
    "telanganatoday.com": "Telangana Today",
    "lokmat.com": "Lokmat",
    "sakal.com": "Sakal",
    "agrostar.in": "AgroStar",
    "tractorjunction.com": "Tractor Junction",
    "ruralvoice.in": "Rural Voice",
    "icar.org.in": "ICAR",
    "imd.gov.in": "IMD India",
}

# XML Namespaces
NS = {
    "media": "http://search.yahoo.com/mrss/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "atom": "http://www.w3.org/2005/Atom",
}


def get_topic_fallback_image(category_id: int) -> str:
    """Guaranteed local topic-matched thumbnail path bundled in frontend/public/news-thumbs/."""
    cid = max(1, min(9, int(category_id or 1)))
    return f"/news-thumbs/topic-{cid}.jpg"


# ---------------------------------------------------------------------------
# Strict Agricultural Relevance Filter & 9-Topic Classification Keywords
# ---------------------------------------------------------------------------

AGRI_CORE_KEYWORDS = (
    "agriculture", "agricultural", "agri", "agritech", "agribusiness", "agri-business",
    "farmer", "farmers", "farming", "farm", "farms", "farmland", "rythu", "raitha", "kisan", "khedut",
    "crop", "crops", "kharif", "rabi", "zaid", "harvest", "harvesting", "sowing", "acreage", "yield",
    "mandi", "apmc", "msp", "minimum support price", "procurement", "e-nam", "enam",
    "paddy", "rice", "wheat", "maize", "corn", "soybean", "soya", "cotton", "sugarcane",
    "arecanut", "areca nut", "copra", "coconut", "turmeric", "pepper", "cardamom", "coffee", "tea",
    "onion", "tomato", "potato", "garlic", "chilli", "ginger", "banana", "mango", "grape", "apple",
    "pulses", "tur", "arhar", "chana", "gram", "moong", "urad", "lentil", "oilseed", "mustard",
    "groundnut", "sunflower", "millet", "ragi", "jowar", "bajra", "shree anna", "makhana", "jute",
    "rubber", "cashew", "cocoa", "spices", "jeera", "cumin",
    "pm-kisan", "pm kisan", "pmfby", "fasal bima", "pm-kusum", "pm kusum", "kcc", "kisan credit",
    "samrakshane", "krishi", "icar", "kvk", "nabard", "sfac", "apeda", "fpo", "nafed",
    "irrigation", "drip", "sprinkler", "canal", "borewell", "pumpset", "pump set", "water pump",
    "solar pump", "surya raitha", "agrivoltaic", "watershed", "agri feeder", "solar feeder",
    "farm power", "agricultural power", "power subsidy",
    "tractor", "harvester", "tiller", "rotavator", "thresher", "sprayer", "mechanization",
    "mechanisation", "smam", "custom hiring", "agri drone", "drone didi", "kisan drone",
    "fertilizer", "fertiliser", "urea", "nano urea", "dap", "mop", "npk", "potash",
    "pesticide", "fungicide", "herbicide", "insecticide", "biofertilizer", "bio-fertilizer",
    "organic farming", "natural farming", "vermicompost", "soil health", "seed", "seeds", "hybrid seed",
    "horticulture", "floriculture", "sericulture", "apiculture", "beekeeping", "aquaculture",
    "fisheries", "poultry", "dairy", "milk", "cattle", "livestock", "fodder", "buffalo", "cow",
    "nandini", "amul", "aavin", "milma", "verka", "ksheera",
    "monsoon", "rainfall", "imd", "unseasonal rain", "hailstorm", "drought", "cyclone", "heatwave",
    "weather advisory", "agromet", "cold wave", "frost",
    "crop insurance", "bima", "land record", "rtc", "pahani", "dbt", "subsidy", "cold storage",
    "warehousing", "grain", "foodgrain", "food processing",
)

# High-precision non-agri noise terms (rejected unless strongly overridden? No, hard reject for pure entertainment/sports/crypto)
NOISE_HARD_PATTERNS = re.compile(
    r"\b("
    r"cricket|ipl|bcci|virat kohli|rohit sharma|dhoni|test match|odi|t20|world cup|fifa|football|soccer|"
    r"badminton|tennis|wimbledon|olympics|kabaddi|formula 1|f1 race|nba|"
    r"bollywood|tollywood|kollywood|sandalwood|hollywood|box office|trailer|teaser|web series|"
    r"netflix|amazon prime|hotstar|ott release|actor|actress|celebrity|big boss|bigg boss|oscar|filmfare|"
    r"bitcoin|ethereum|cryptocurrency|crypto market|memecoin|dogecoin|nft|"
    r"iphone|samsung galaxy|oneplus|pixel phone|smartphone launch|laptop review|gaming console|"
    r"horoscope|zodiac|astrology|vastu|"
    r"murder case|serial killer|sex scandal|rape case|robbery|heist|car crash|plane crash|"
    r"nifty bank|sensex hits|ipo allotment|dividend yield|stock split|share price target|stocks to watch|under-the-radar stocks|multibagger|"
    r"assembly election|lok sabha|election rally|roadshow|campaign trail|poll manifesto|exit poll"
    r")\b",
    re.IGNORECASE,
)

# Political protest/march/rally patterns rejected even if "tractor" or "farmer" appears,
# unless the headline clearly announces an agricultural scheme, subsidy, or MSP rate.
POLITICAL_PROTEST_TITLE_RE = re.compile(
    r"\b("
    r"mla|mp|rally|tractor march|protest|dharna|agitation|election|bandh|"
    r"hunger strike|gherao|rasta roko|morcha|march"
    r")\b",
    re.IGNORECASE,
)

SCHEME_SUBSIDY_MSP_TITLE_ANCHORS = (
    "scheme", "subsidy", "msp", "minimum support price", "pm-kisan", "pm kisan",
    "pmfby", "pm-kusum", "pm kusum", "yojana", "cabinet approves", "budget",
    "installment", "instalment", "dbt", "loan waiver", "crop insurance",
    "grant", "incentive", "compensation", "relief package",
)

# Explicit market/price anchors required before an article can route to Topic 1
TOPIC_1_MARKET_PRICE_ANCHORS = (
    "mandi", "apmc", "msp", "minimum support price", "price", "prices",
    "rate", "rates", "commodity", "commodities", "market trend", "arrival",
    "arrivals", "auction", "export", "exports", "import", "imports",
    "procurement", "e-nam", "enam", "wholesale", "quintal", "inflation",
    "surge", "slump", "costlier", "cheaper", "tariff", "duty",
)
# Extra strict agriculture requirement for PIB India press releases (which cover every ministry)
PIB_AGRI_STRONG_TERMS = (
    "agriculture", "agricultural", "farmer", "farmers", "farming", "msp", "minimum support price",
    "pm-kisan", "pm kisan", "pmfby", "fasal bima", "pm-kusum", "pm kusum", "kusum",
    "irrigation", "dairy", "animal husbandry", "fisheries", "horticulture", "crop", "crops",
    "kharif", "rabi", "fertilizer", "fertiliser", "urea", "seeds", "icar", "kisan", "krishi",
    "soil health", "millets", "shree anna", "fpo", "nabard", "foodgrain", "food grains",
    "pesticide", "poultry", "livestock", "cattle", "milk", "sericulture", "natural farming",
    "organic farming", "micro irrigation", "cold storage", "grain storage", "e-nam", "mandi",
    "apmc", "procurement", "monsoon", "drought", "agri-tech", "agritech", "drone didi",
)

# 9 Topic keyword weights (exact existing topic IDs 1..9)
TOPIC_KEYWORDS: Dict[int, Dict[str, int]] = {
    1: {  # Commodity Rates & Market Trends
        "mandi": 5, "apmc": 5, "msp": 5, "minimum support price": 6,
        "price": 3, "prices": 3, "rate": 2, "rates": 2, "commodity": 5, "commodities": 5,
        "market trend": 6, "arrival": 4, "arrivals": 4, "auction": 4, "export": 3, "import": 3,
        "procurement": 4, "e-nam": 5, "enam": 5, "inflation": 2, "wholesale": 3, "quintal": 5,
        "onion": 1, "tomato": 1, "potato": 1, "arecanut": 2, "areca nut": 2, "soybean": 1,
        "cotton": 1, "wheat": 1, "paddy": 1, "rice": 1, "turmeric": 1, "chilli": 1, "pepper": 1,
        "copra": 2, "jeera": 2, "pulse": 1, "pulses": 1, "oilseed": 1, "sugar": 1, "coffee": 1,
        "tea price": 4, "rubber price": 4, "milk price": 4, "surge": 2, "fall": 2, "record high": 4,
    },
    2: {  # Govt Subsidized Agricultural Tools
        "subsidized": 5, "subsidised": 5, "subsidy": 3, "farm machinery": 6, "mechanization": 6,
        "mechanisation": 6, "smam": 7, "krishi yantradhare": 7, "yantra": 5, "custom hiring": 6,
        "chc": 4, "drone didi": 7, "kisan drone": 7, "agri drone": 6, "agricultural drone": 6,
        "equipment subsidy": 6, "tractor subsidy": 7, "implement": 4, "implements": 4,
        "combine harvester": 5, "happy seeder": 6, "super seeder": 6, "rotavator": 5,
        "seed drill": 5, "transplanter": 5, "power weeder": 5, "farm tool": 5, "farm tools": 5,
        "agricultural tool": 6, "agricultural machinery": 6, "mahadbt": 5,
    },
    3: {  # Upcoming Weather & Monsoon Alerts
        "weather": 5, "monsoon": 6, "rain": 4, "rainfall": 6, "imd": 6, "forecast": 5,
        "alert": 4, "warning": 4, "cyclone": 6, "depression": 4, "hailstorm": 6,
        "unseasonal": 6, "drought": 5, "heatwave": 6, "heat wave": 6, "cold wave": 5,
        "frost": 5, "el nino": 6, "la nina": 6, "humidity": 3, "temperature": 3,
        "agromet": 6, "showers": 4, "ksndmc": 6, "thunderstorm": 5, "flood": 4,
        "yellow alert": 6, "orange alert": 6, "red alert": 6, "dry spell": 5,
    },
    4: {  # Price Drops in Agri Tools & Vehicles
        "price drop": 7, "price cut": 7, "discount": 6, "discounts": 6, "offer": 5, "offers": 5,
        "affordable": 4, "cheaper": 5, "gst cut": 6, "gst reduction": 6, "festive": 4,
        "tractor sales": 5, "tractor launch": 6, "new tractor": 6, "electric tractor": 6,
        "mini tractor": 6, "power tiller": 5, "knapsack sprayer": 6, "battery sprayer": 6,
        "harvester price": 6, "tractor price": 6, "agri vehicle": 6, "utility vehicle": 5,
        "equipment price": 5, "machinery price": 5, "emi": 4, "cashback": 5,
    },
    5: {  # Government Support Schemes for Farmers
        "pm-kisan": 8, "pm kisan": 8, "installment": 5, "instalment": 5, "dbt": 5,
        "direct benefit": 6, "kisan credit card": 7, "kcc": 6, "rythu bharosa": 7, "rythu bandhu": 7,
        "annadata": 6, "raitha siri": 7, "namo shetkari": 7, "krishak bandhu": 7, "cm-kisan": 7,
        "ksheera dhare": 7, "loan waiver": 7, "welfare scheme": 6, "farmer scheme": 6,
        "support scheme": 6, "financial assistance": 5, "cabinet approves": 5, "package": 4,
        "agriculture budget": 6, "farm budget": 6, "krishi bhagya": 6, "e-kyc": 5,
        "incentive": 3, "bonus": 4, "subsidy scheme": 4, "scheme": 3, "yojana": 4,
    },
    6: {  # Crop Insurance Schemes
        "pmfby": 9, "crop insurance": 9, "fasal bima": 9, "samrakshane": 8, "rythu bima": 8,
        "bangla shasya bima": 8, "insurance": 6, "insurer": 5, "premium": 5, "claim": 5,
        "claims": 5, "compensation": 5, "crop loss": 6, "indemnity": 6, "weather based": 6,
        "rwbcis": 8, "re-insurance": 5, "settlement": 4, "insured": 5, "coverage": 4,
        "enroll": 4, "enrol": 4, "enrolment": 4, "loss assessment": 6, "crop damage": 5,
    },
    7: {  # Budget-Friendly Pumpsets
        "pumpset": 8, "pump set": 8, "water pump": 7, "submersible": 7, "borewell": 6,
        "irrigation pump": 7, "monoblock": 7, "centrifugal pump": 7, "motor pump": 6,
        "5-star": 6, "energy efficient pump": 7, "drip irrigation": 6, "micro irrigation": 6,
        "sprinkler": 5, "irrigation": 3, "pump": 5, "pumps": 5, "water saving": 5,
        "tube well": 5, "tubewell": 5, "fertigation": 5, "canal": 3, "lifting water": 5,
    },
    8: {  # Quality Reviews of Agri Products
        "certified seed": 7, "certified seeds": 7, "seed quality": 7, "hybrid seed": 6,
        "seeds": 4, "seed": 3, "fertilizer": 5, "fertiliser": 5, "nano urea": 7, "nano dap": 7,
        "urea": 4, "biofertilizer": 6, "bio-fertilizer": 6, "organic input": 6, "pesticide": 5,
        "fungicide": 5, "herbicide": 5, "bio-pesticide": 6, "biopesticide": 6, "soil health": 6,
        "green fodder": 6, "fodder": 5, "cattle feed": 5, "icar": 5, "kvk": 5, "quality": 4,
        "fake seed": 7, "spurious": 7, "adulteration": 6, "lab test": 6, "field trial": 6,
        "variety": 4, "varieties": 4, "climate resilient": 6, "high yield": 5, "natural farming": 4,
    },
    9: {  # Solar Energy Utilization & Govt Subsidy Schemes
        "pm-kusum": 9, "pm kusum": 9, "kusum": 8, "solar pump": 9, "solar pumps": 9,
        "solar irrigation": 8, "surya raitha": 9, "saur krishi": 9, "agrivoltaic": 8,
        "agrivoltaics": 8, "solar panel": 7, "solar energy": 7, "solar power": 7,
        "solarization": 7, "solarisation": 7, "solar": 6, "kredl": 7, "mnre": 6,
        "rooftop solar": 5, "solar feeder": 7, "daytime power": 6, "renewable": 4,
        "solar dryer": 7, "solar cold storage": 7, "power tariff": 5, "electricity tariff": 5,
        "free power": 5, "agri feeder": 6,
    },
}

# ---------------------------------------------------------------------------
# 28-State Indian Geography / Utility Classifier & Central vs State Scope
# ---------------------------------------------------------------------------

# Tiered keywords per state:
#   strong (title +8, desc +4): canonical state names & unambiguous aliases
#   medium (title +6, desc +3): capitals, major districts/regions, state DISCOMs, schemes, co-ops
#   weak   (title +3, desc +1): shared regional rivers/schemes used as tie-breakers
STATE_CLASSIFIER_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "Andhra Pradesh": {
        "strong": ("andhra pradesh", "andhra"),
        "medium": (
            "amaravati", "vijayawada", "visakhapatnam", "vizag", "guntur", "kurnool",
            "tirupati", "nellore", "ongole", "kadapa", "kakinada", "rajahmundry",
            "anantapur", "eluru", "srikakulam", "vizianagaram", "chittoor", "prakasam",
            "rayalaseema", "polavaram", "apspdcl", "apepdcl", "apcpdcl", "aperc",
            "annadata sukhibhava", "ysr rythu bharosa", "rythu bharosa kendram", "angrau",
        ),
        "weak": ("rythu bharosa",),
    },
    "Arunachal Pradesh": {
        "strong": ("arunachal pradesh", "arunachal"),
        "medium": ("itanagar", "tawang", "pasighat", "ziro", "bomdila", "tezu"),
        "weak": (),
    },
    "Assam": {
        "strong": ("assam",),
        "medium": (
            "dispur", "guwahati", "dibrugarh", "jorhat", "silchar", "tezpur",
            "nagaon", "tinsukia", "barak valley", "apdcl", "aau jorhat",
        ),
        "weak": (),
    },
    "Bihar": {
        "strong": ("bihar",),
        "medium": (
            "patna", "gaya", "muzaffarpur", "bhagalpur", "purnia", "darbhanga",
            "begusarai", "samastipur", "mithila", "nbpdcl", "sbpdcl", "sudha dairy",
        ),
        "weak": (),
    },
    "Chhattisgarh": {
        "strong": ("chhattisgarh",),
        "medium": (
            "raipur", "bilaspur", "bhilai", "korba", "rajnandgaon", "jagdalpur",
            "bastar", "surguja", "cspdcl", "godhan nyay", "krishak unnati",
        ),
        "weak": (),
    },
    "Goa": {
        "strong": ("goa",),
        "medium": ("panaji", "margao", "vasco da gama", "mapusa", "ponda", "goa dairy"),
        "weak": (),
    },
    "Gujarat": {
        "strong": ("gujarat",),
        "medium": (
            "gandhinagar", "ahmedabad", "surat", "vadodara", "rajkot", "anand",
            "mehsana", "bhavnagar", "jamnagar", "banaskantha", "kutch", "junagadh",
            "unjha", "gondal", "saurashtra", "guvnl", "pgvcl", "ugvcl", "dgvcl",
            "mgvcl", "i-khedut", "khedut", "mukhyamantri kisan sahay", "sardar sarovar",
        ),
        "weak": (),
    },
    "Haryana": {
        "strong": ("haryana",),
        "medium": (
            "gurugram", "gurgaon", "faridabad", "karnal", "hisar", "rohtak",
            "panipat", "ambala", "sonipat", "sirsa", "kurukshetra", "jind",
            "bhiwani", "yamunanagar", "panchkula", "uhbvn", "dhbvn", "ccshau",
            "bhavantar bharpayee", "mera pani meri virasat", "meri fasal mera byora",
        ),
        "weak": (),
    },
    "Himachal Pradesh": {
        "strong": ("himachal pradesh", "himachal"),
        "medium": (
            "shimla", "dharamshala", "solan", "kullu", "kangra", "hamirpur",
            "kinnaur", "spiti", "hpsebl", "himfed", "mandi district",
        ),
        "weak": (),
    },
    "Jharkhand": {
        "strong": ("jharkhand",),
        "medium": (
            "ranchi", "jamshedpur", "dhanbad", "bokaro", "hazaribagh", "deoghar",
            "dumka", "giridih", "palamu", "jbvnl", "birsa agricultural",
        ),
        "weak": (),
    },
    "Karnataka": {
        "strong": ("karnataka",),
        "medium": (
            "bengaluru", "bangalore", "mysuru", "mysore", "shivamogga", "shimoga",
            "davanagere", "davangere", "belagavi", "belgaum", "dharwad", "hubballi",
            "hubli", "kalaburagi", "gulbarga", "mangaluru", "mangalore", "tumakuru",
            "tumkur", "mandya", "chikkamagaluru", "chikmagalur", "ballari", "bellary",
            "raichur", "kolar", "udupi", "bidar", "chitradurga", "haveri", "gadag",
            "bagalkot", "vijayapura", "hassan", "sirsi", "kodagu", "madikeri",
            "koppal", "yadgir", "chamarajanagar", "ramanagara", "chikkaballapur",
            "malnad", "kalyana karnataka", "bescom", "hescom", "gescom", "mescom",
            "cesc mysuru", "kredl", "ksndmc", "krs", "krishnaraja sagar", "kabini",
            "almatti", "tungabhadra", "raitha siri", "krishi bhagya", "surya raitha",
            "samrakshane", "nandini", "krishi yantradhare", "uas bengaluru", "uas dharwad",
        ),
        "weak": (),
    },
    "Kerala": {
        "strong": ("kerala",),
        "medium": (
            "thiruvananthapuram", "trivandrum", "kochi", "cochin", "ernakulam",
            "kozhikode", "calicut", "thrissur", "palakkad", "wayanad", "kollam",
            "kannur", "kottayam", "idukki", "alappuzha", "alleppey", "malappuram",
            "pathanamthitta", "kasaragod", "kuttanad", "kseb", "milma", "kau thrissur",
            "subhiksha keralam",
        ),
        "weak": (),
    },
    "Madhya Pradesh": {
        "strong": ("madhya pradesh",),
        "medium": (
            "bhopal", "indore", "jabalpur", "gwalior", "ujjain", "dewas",
            "sehore", "ratlam", "rewa", "satna", "morena", "vidisha",
            "narmadapuram", "hoshangabad", "mpmkvvcl", "mppkvvcl",
            "mukhyamantri kisan kalyan",
        ),
        "weak": (),
    },
    "Maharashtra": {
        "strong": ("maharashtra",),
        "medium": (
            "mumbai", "pune", "nashik", "nagpur", "thane", "kolhapur", "solapur",
            "ahmednagar", "ahilyanagar", "satara", "sangli", "aurangabad",
            "chhatrapati sambhajinagar", "jalgaon", "amravati", "latur", "akola",
            "yavatmal", "nanded", "baramati", "wardha", "buldhana", "washim",
            "beed", "dharashiv", "parbhani", "hingoli", "chandrapur", "gadchiroli",
            "ratnagiri", "sindhudurg", "vidarbha", "marathwada", "konkan",
            "lasalgaon", "msedcl", "mahavitaran", "mahadiscom", "mahadbt",
            "namo shetkari", "saur krishi vahini", "magel tyala", "mpkv rahuri",
        ),
        "weak": (),
    },
    "Manipur": {
        "strong": ("manipur",),
        "medium": ("imphal", "thoubal", "bishnupur", "churachandpur", "ukhrul", "senapati", "mspdcl"),
        "weak": (),
    },
    "Meghalaya": {
        "strong": ("meghalaya",),
        "medium": ("shillong", "tura", "jowai", "nongpoh", "garo hills", "khasi hills", "meecl"),
        "weak": (),
    },
    "Mizoram": {
        "strong": ("mizoram",),
        "medium": ("aizawl", "lunglei", "champhai", "serchhip", "kolasib"),
        "weak": (),
    },
    "Nagaland": {
        "strong": ("nagaland",),
        "medium": ("kohima", "dimapur", "mokokchung", "tuensang", "wokha"),
        "weak": (),
    },
    "Odisha": {
        "strong": ("odisha", "orissa"),
        "medium": (
            "bhubaneswar", "cuttack", "sambalpur", "puri", "rourkela", "berhampur",
            "balasore", "bhadrak", "baripada", "koraput", "kalahandi", "bolangir",
            "bargarh", "hirakud", "ouat", "kalia", "omfed", "tpcodl", "tpnodl",
            "tpsodl", "tpwodl",
        ),
        "weak": (),
    },
    "Punjab": {
        "strong": ("punjab",),
        "medium": (
            "amritsar", "ludhiana", "jalandhar", "patiala", "bathinda", "mohali",
            "moga", "ferozepur", "khanna", "sangrur", "hoshiarpur", "gurdaspur",
            "pathankot", "barnala", "mansa", "muktsar", "fazilka", "kapurthala",
            "doaba", "majha", "pspcl", "pau ludhiana", "verka", "markfed",
        ),
        "weak": (),
    },
    "Rajasthan": {
        "strong": ("rajasthan",),
        "medium": (
            "jaipur", "jodhpur", "udaipur", "kota", "bikaner", "ajmer", "alwar",
            "bhilwara", "sri ganganagar", "sikar", "nagaur", "barmer", "jaisalmer",
            "bharatpur", "hanumangarh", "jhunjhunu", "chittorgarh", "mewar",
            "marwar", "shekhawati", "jvvnl", "avvnl", "jdvvnl", "saras dairy", "rajfed",
        ),
        "weak": (),
    },
    "Sikkim": {
        "strong": ("sikkim",),
        "medium": ("gangtok", "namchi", "gyalshing", "mangan", "pakyong"),
        "weak": (),
    },
    "Tamil Nadu": {
        "strong": ("tamil nadu", "tamilnadu"),
        "medium": (
            "chennai", "coimbatore", "madurai", "salem", "tiruchirappalli", "trichy",
            "thanjavur", "erode", "tirunelveli", "vellore", "pollachi", "tiruppur",
            "kangayam", "thoothukudi", "dindigul", "cuddalore", "krishnagiri",
            "namakkal", "kanyakumari", "karur", "villupuram", "nagapattinam",
            "thiruvarur", "virudhunagar", "sivaganga", "ramanathapuram", "dharmapuri",
            "nilgiris", "tangedco", "tnpdcl", "tnerc", "tnau", "aavin", "mettur",
            "cauvery delta", "uzhavar sandhai", "kuruvai", "samba paddy",
        ),
        "weak": ("cauvery",),
    },
    "Telangana": {
        "strong": ("telangana",),
        "medium": (
            "hyderabad", "secunderabad", "warangal", "karimnagar", "nizamabad",
            "khammam", "nalgonda", "suryapet", "mahabubnagar", "adilabad",
            "siddipet", "medak", "mancherial", "sangareddy", "jagtial",
            "rangareddy", "kamareddy", "bhadradri", "kaleshwaram", "tsdiscom",
            "tsspdcl", "tsnpdcl", "tgspdcl", "tgnpdcl", "rythu bandhu",
            "rythu bima", "pjtsau", "tserc",
        ),
        "weak": ("rythu bharosa",),
    },
    "Tripura": {
        "strong": ("tripura",),
        "medium": ("agartala", "dharmanagar", "kailashahar", "ambassa", "tsecl"),
        "weak": (),
    },
    "Uttar Pradesh": {
        "strong": ("uttar pradesh",),
        "medium": (
            "lucknow", "kanpur", "varanasi", "agra", "meerut", "prayagraj",
            "allahabad", "gorakhpur", "bareilly", "aligarh", "noida", "ghaziabad",
            "jhansi", "moradabad", "saharanpur", "muzaffarnagar", "ayodhya",
            "mathura", "azamgarh", "lakhimpur kheri", "uppcl", "pvvnl", "mvvnl",
            "dvvnl", "puvvnl", "parag dairy",
        ),
        "weak": (),
    },
    "Uttarakhand": {
        "strong": ("uttarakhand", "uttaranchal"),
        "medium": (
            "dehradun", "haridwar", "haldwani", "nainital", "rishikesh", "roorkee",
            "udham singh nagar", "pantnagar", "almora", "pithoragarh", "garhwal",
            "kumaon", "upcl", "gbpuat",
        ),
        "weak": (),
    },
    "West Bengal": {
        "strong": ("west bengal",),
        "medium": (
            "kolkata", "calcutta", "howrah", "hooghly", "siliguri", "bardhaman",
            "burdwan", "durgapur", "asansol", "nadia", "murshidabad", "malda",
            "medinipur", "midnapore", "bankura", "purulia", "birbhum", "cooch behar",
            "jalpaiguri", "darjeeling", "sundarbans", "wbsedcl", "krishak bandhu",
            "bangla shasya bima",
        ),
        "weak": (),
    },
}

STATE_URL_HINTS: Tuple[Tuple[str, str], ...] = (
    ("/news/national/karnataka", "Karnataka"),
    ("/news/national/tamil-nadu", "Tamil Nadu"),
    ("/news/national/kerala", "Kerala"),
    ("/news/national/andhra-pradesh", "Andhra Pradesh"),
    ("/news/national/telangana", "Telangana"),
    ("/states/karnataka", "Karnataka"),
    ("/states/maharashtra", "Maharashtra"),
    ("/states/tamil-nadu", "Tamil Nadu"),
    ("/states/andhra-pradesh", "Andhra Pradesh"),
    ("/states/telangana", "Telangana"),
    ("/states/kerala", "Kerala"),
    ("telanganatoday.com", "Telangana"),
    ("lokmat.com", "Maharashtra"),
    ("sakal.com", "Maharashtra"),
)

CENTRAL_NATIONAL_KEYWORDS: Tuple[str, ...] = (
    "pm-kisan", "pm kisan", "pmfby", "fasal bima", "pm-kusum", "pm kusum",
    "union cabinet", "ccea", "ministry of agriculture", "agriculture ministry",
    "union minister", "central government", "central govt", "centre approves",
    "centre hikes", "centre cuts", "niti aayog", "cacp", "minimum support price",
    "msp", "export ban", "export duty", "import duty", "customs duty",
    "all-india", "all india", "pan-india", "pan india", "nationwide",
    "across india", "countrywide", "cwc reservoir", "all-india reservoir",
    "fertilizer subsidy", "nutrient based subsidy", "urea subsidy",
    "nafed", "fci", "apeda", "icar", "nabard", "union budget", "kisan credit card",
)

STOPWORDS = {
    "a", "an", "the", "in", "on", "at", "for", "of", "to", "and", "or", "by", "with", "from",
    "as", "is", "are", "was", "were", "be", "been", "has", "have", "had", "will", "would",
    "can", "could", "may", "might", "that", "this", "these", "those", "it", "its", "over",
    "under", "into", "after", "before", "amid", "says", "said", "govt", "government", "india",
    "indian", "new", "more", "up", "out", "about", "how", "why", "what", "who", "when", "where",
    "news", "today", "report", "reports", "update", "updates", "live",
}


def build_central_google_news_queries() -> List[Tuple[int, str]]:
    """Build 9 topic-targeted Google News India RSS query strings strictly for Central / All India news."""
    raw_queries: List[Tuple[int, str]] = [
        (1, 'India (mandi OR APMC OR MSP OR "minimum support price" OR "crop price" OR "agri export") agriculture'),
        (2, 'India ("farm machinery" OR "tractor subsidy" OR SMAM OR "drone didi" OR "Kisan Drone") farmers'),
        (3, 'India (IMD OR monsoon OR rainfall OR "weather advisory" OR reservoir OR drought) (farmers OR crop OR agriculture)'),
        (4, 'India (tractor OR harvester OR sprayer OR "agri equipment") (price OR discount OR launch OR GST OR offer)'),
        (5, 'India ("PM-KISAN" OR "Union Cabinet" OR "Kisan Credit Card" OR "agriculture budget" OR "farmer scheme") farmers'),
        (6, 'India (PMFBY OR "crop insurance" OR "Fasal Bima") farmers'),
        (7, 'India ("micro irrigation" OR "drip irrigation" OR "irrigation pump" OR "pumpset") farmers'),
        (8, 'India ("fertilizer subsidy" OR "nano urea" OR pesticide OR "certified seeds" OR ICAR OR "soil health") agriculture'),
        (9, 'India ("PM-KUSUM" OR "solar pump" OR "solar irrigation" OR agrivoltaic OR MNRE) farmers'),
    ]
    out: List[Tuple[int, str]] = []
    for topic_id, q in raw_queries:
        url = f"{GOOGLE_NEWS_BASE}?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        out.append((topic_id, url))
    return out


def build_state_google_news_queries(state: str) -> List[Tuple[int, str]]:
    """Build 9 topic-targeted Google News India RSS queries tailored specifically to `state`."""
    st = (state or "Karnataka").strip()
    raw_queries: List[Tuple[int, str]] = [
        (1, f'"{st}" (mandi OR APMC OR "crop price" OR procurement OR paddy OR cotton OR onion OR soybean) agriculture'),
        (2, f'"{st}" ("farm machinery" OR "tractor subsidy" OR "custom hiring" OR "agri drone") farmers'),
        (3, f'"{st}" (IMD OR monsoon OR rainfall OR hailstorm OR drought OR "weather alert") (farmers OR crop OR agriculture)'),
        (4, f'"{st}" (tractor OR harvester OR "power tiller" OR sprayer) (price OR discount OR subsidy OR loan)'),
        (5, f'"{st}" ("farmer scheme" OR "farm subsidy" OR "loan waiver" OR "agriculture budget" OR kisan OR rythu OR raitha OR shetkari) farmers'),
        (6, f'"{st}" ("crop insurance" OR PMFBY OR "Fasal Bima" OR "crop loss" OR compensation) farmers'),
        (7, f'"{st}" ("power tariff" OR "electricity tariff" OR "free power" OR "solar feeder" OR "irrigation pump" OR borewell OR "drip irrigation") farmers'),
        (8, f'"{st}" (seeds OR fertilizer OR urea OR pesticide OR horticulture OR dairy OR crops) (farmers OR agriculture)'),
        (9, f'"{st}" ("PM-KUSUM" OR "solar pump" OR "agricultural power" OR DISCOM OR "daytime power") farmers'),
    ]
    out: List[Tuple[int, str]] = []
    for topic_id, q in raw_queries:
        url = f"{GOOGLE_NEWS_BASE}?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        out.append((topic_id, url))
    return out


def build_google_news_queries(state: str) -> List[Tuple[int, str]]:
    """Build 9 topic-targeted Google News India RSS query strings for `state` or Central (`All India`)."""
    st = (state or "").strip()
    if not st or st.lower() in ("all india", "india", "central", "all"):
        return build_central_google_news_queries()
    return build_state_google_news_queries(st)


# ---------------------------------------------------------------------------
# Bounded In-Memory TTL Cache (Render 512 MB RAM safe)
# ---------------------------------------------------------------------------

class BoundedTTLCache:
    """Thread/async-safe bounded LRU+TTL cache with tiny memory footprint."""

    def __init__(self, maxsize: int = NEWS_CACHE_MAX_SIZE, ttl_seconds: int = NEWS_CACHE_TTL_SECONDS):
        self.maxsize = maxsize
        self.ttl_seconds = ttl_seconds
        self._store: OrderedDict[Tuple[str, ...], Tuple[float, Dict[str, Any]]] = OrderedDict()

    def get(self, key: Tuple[str, ...]) -> Optional[Dict[str, Any]]:
        entry = self._store.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return payload

    def set(self, key: Tuple[str, ...], value: Dict[str, Any]) -> None:
        expires_at = time.monotonic() + self.ttl_seconds
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = (expires_at, value)
        while len(self._store) > self.maxsize:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


_MEMORY_CACHE = BoundedTTLCache(maxsize=NEWS_CACHE_MAX_SIZE, ttl_seconds=NEWS_CACHE_TTL_SECONDS)


def clear_memory_cache() -> None:
    """Clear the bounded in-memory live news cache (useful for tests/manual refresh)."""
    _MEMORY_CACHE.clear()


# ---------------------------------------------------------------------------
# URL, Text, Date, and Image Helpers
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_IMG_SRC_RE = re.compile(r'<img\b[^>]*?\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'([a-zA-Z0-9:_-]+)\s*=\s*["\']([^"\']*)["\']')
_GOOGLE_NEWS_SUFFIX_RE = re.compile(r"\s+[-|]\s+([A-Za-z0-9 .&'()]+)$")

BAD_IMAGE_SUBSTRINGS = (
    "data:image",
    "1x1",
    "pixel",
    "spacer",
    "blank.gif",
    "favicon",
    ".svg",
    "news.google.com",
    "lh3.googleusercontent.com/J6_coFbogxhRI9iM864NL_liGXvsQp2AupsKei7z0cNNfDvGUmWUy20nuUhkREQyrpY4bEeIBuc",
    "gstatic.com/images",
    "logo-default",
    "default-share",
    "placeholder",
    "avatar",
    "sprite",
    "doubleclick.net",
    "googlesyndication",
)


def is_valid_image_url(url: Optional[str]) -> bool:
    """Return True if URL looks like a real external thumbnail image (http/https)."""
    if not url or not isinstance(url, str):
        return False
    cleaned = html.unescape(url.strip())
    if len(cleaned) < 12 or len(cleaned) > 1500:
        return False
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    low = cleaned.lower()
    if any(bad in low for bad in BAD_IMAGE_SUBSTRINGS):
        return False
    # Avoid tiny query-parameterized tracking icons
    if re.search(r"[?&](w|width|h|height)=(1|2|8|16|24|32|48)(&|$)", low):
        return False
    # Reject obvious brand logos in path
    path_low = parsed.path.lower()
    if re.search(r"/(logo|icon|badge|brand)[s_-]?(\.|/|$)", path_low):
        return False
    return True


def canonicalize_url(url: Optional[str]) -> str:
    """Strip common tracking query parameters and normalize a URL for deduplication."""
    if not url:
        return ""
    cleaned = url.strip()
    try:
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https"):
            return ""
        drop_prefixes = ("utm_", "fbclid", "gclid", "mc_", "ocid", "ref", "src")
        kept_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith(drop_prefixes)
        ]
        path = parsed.path.rstrip("/") or "/"
        netloc = parsed.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return urlunparse((parsed.scheme.lower(), netloc, path, "", urlencode(kept_params), ""))
    except Exception:
        return cleaned


def clean_html_text(raw: Optional[str]) -> str:
    """Decode HTML entities, strip tags, and collapse whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = _WS_RE.sub(" ", text).strip()
    return text


def infer_source_name(url: Optional[str], feed_source: Optional[str] = None, raw_source: Optional[str] = None) -> str:
    """Resolve original publisher name cleanly."""
    if raw_source and raw_source.strip():
        s = clean_html_text(raw_source.strip())
        if s and s.lower() not in ("google news", "rss", "unknown"):
            return s[:60]

    if url:
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        for domain, label in DOMAIN_SOURCE_MAP.items():
            if host == domain or host.endswith("." + domain):
                return label
        if host and "news.google.com" not in host:
            # Turn e.g. "agri.example.co.in" -> "Example"
            parts = host.split(".")
            core = parts[-3] if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "gov", "ac", "net") else parts[0]
            if core and core not in ("www", "m", "amp", "news"):
                return core.replace("-", " ").title()[:40]

    if feed_source and feed_source.strip():
        return feed_source.strip()[:60]
    return "Agri News India"


def parse_pub_date(raw_date: Optional[str]) -> Tuple[str, str, float]:
    """Parse RFC 2822 or ISO 8601 date string into (iso_utc, display_date, epoch_ts)."""
    now = datetime.now(timezone.utc)
    if not raw_date or not raw_date.strip():
        return now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%d %b %Y"), now.timestamp()

    s = raw_date.strip()
    dt: Optional[datetime] = None
    try:
        dt = parsedate_to_datetime(s)
    except Exception:
        pass

    if dt is None:
        iso_try = s.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso_try)
        except Exception:
            pass

    if dt is None:
        return now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%d %b %Y"), now.timestamp()

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    # Guard against wild future dates from misconfigured RSS feeds
    if dt > now:
        dt = now

    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.strftime("%d %b %Y"), dt.timestamp()


def extract_image_from_html_fragment(raw_html: Optional[str], base_url: str = "") -> Optional[str]:
    """Extract first valid image URL from <img src> inside an HTML fragment."""
    if not raw_html:
        return None
    for match in _IMG_SRC_RE.finditer(raw_html):
        src = html.unescape(match.group(1).strip())
        if base_url and src.startswith("/"):
            src = urljoin(base_url, src)
        if is_valid_image_url(src):
            return src
    return None


def extract_og_image_from_html(html_text: str, base_url: str = "") -> Optional[str]:
    """Extract `og:image` or `twitter:image` meta tag from the first 64 KB of an HTML page."""
    if not html_text:
        return None
    candidates: Dict[str, str] = {}
    for m in _META_TAG_RE.finditer(html_text):
        tag = m.group(0)
        attrs = {k.lower(): v for k, v in _ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").strip().lower()
        val = (attrs.get("content") or "").strip()
        if key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src") and val:
            resolved = urljoin(base_url, html.unescape(val)) if base_url else html.unescape(val)
            if is_valid_image_url(resolved) and key not in candidates:
                candidates[key] = resolved

    for pref in ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src"):
        if pref in candidates:
            return candidates[pref]
    return None


def strip_publisher_suffix(title: str, source_name: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """Strip Google News 'Headline - Publisher' suffix, returning (clean_title, extracted_source)."""
    cleaned = clean_html_text(title)
    if not cleaned:
        return "", source_name
    match = _GOOGLE_NEWS_SUFFIX_RE.search(cleaned)
    if match:
        suffix = match.group(1).strip()
        head = cleaned[: match.start()].strip()
        if len(head) >= 18 and len(suffix) <= 45:
            extracted = source_name or suffix
            return head, extracted
    return cleaned, source_name


def normalize_title_for_dedup(title: str) -> str:
    """Lowercase, strip punctuation, remove publisher tail, collapse spaces."""
    base, _ = strip_publisher_suffix(title)
    low = base.lower()
    low = re.sub(r"[^a-z0-9\s]", " ", low)
    return _WS_RE.sub(" ", low).strip()


def _title_tokens(title: str) -> set[str]:
    norm = normalize_title_for_dedup(title)
    return {tok for tok in norm.split() if len(tok) > 2 and tok not in STOPWORDS}


def is_duplicate_article(
    candidate: Dict[str, Any],
    seen_urls: set[str],
    seen_titles: set[str],
    seen_token_sets: List[set[str]],
) -> bool:
    """Check URL, normalized title, and Jaccard token overlap (>=0.72) against accepted items."""
    canon_url = canonicalize_url(candidate.get("source_url"))
    if canon_url and "news.google.com/rss/articles/" not in canon_url and canon_url in seen_urls:
        return True

    norm_title = normalize_title_for_dedup(candidate.get("title", ""))
    if not norm_title or len(norm_title) < 10:
        return True
    if norm_title in seen_titles:
        return True

    tokens = _title_tokens(candidate.get("title", ""))
    if len(tokens) >= 4:
        for prev in seen_token_sets:
            if not prev:
                continue
            inter = len(tokens & prev)
            union = len(tokens | prev)
            if union > 0 and (inter / union) >= 0.72:
                return True

    if canon_url:
        seen_urls.add(canon_url)
    seen_titles.add(norm_title)
    if tokens:
        seen_token_sets.append(tokens)
    return False


def make_stable_article_id(url: str, title: str) -> int:
    """Deterministic positive integer ID so GET /api/news/{article_id} stays int-compatible."""
    key = (canonicalize_url(url) or normalize_title_for_dedup(title)).encode("utf-8", errors="ignore")
    return 1000 + (zlib.crc32(key) % 900_000_000)


# ---------------------------------------------------------------------------
# Relevance Filtering & 9-Topic Classification
# ---------------------------------------------------------------------------

def _contains_term(text_low: str, term: str) -> bool:
    """Boundary-aware substring check for short acronyms/words."""
    if len(term) <= 4 or " " not in term:
        return bool(re.search(rf"\b{re.escape(term)}\b", text_low))
    return term in text_low


def is_agriculturally_relevant(
    title: str,
    description: str,
    feed_kind: str = "general",
) -> bool:
    """
    Strict agricultural relevance filter.
    Rejects politics/sports/celebrity/entertainment/crypto/crime noise.
    For PIB India, requires explicit agriculture/farmer/scheme terms.
    """
    combined = f"{title} {description}".strip()
    if not combined or len(title.strip()) < 12:
        return False

    combined_low = combined.lower()
    title_low = title.lower()

    # Reject political protest/rally/march headlines even if "tractor" or "farmer" appears,
    # unless the headline itself clearly announces an agricultural scheme, subsidy, or MSP rate.
    if POLITICAL_PROTEST_TITLE_RE.search(title):
        has_scheme_announcement = any(
            _contains_term(title_low, anchor) for anchor in SCHEME_SUBSIDY_MSP_TITLE_ANCHORS
        )
        if not has_scheme_announcement:
            return False

    # Hard reject clear non-agri noise unless the title itself is unmistakably about farming/MSP/schemes
    if NOISE_HARD_PATTERNS.search(combined):
        title_agri_override = any(
            _contains_term(title_low, kw)
            for kw in ("farmer", "farmers", "agriculture", "msp", "pm-kisan", "pmfby", "pm-kusum", "mandi", "crop insurance", "kharif", "rabi")
        )
        # Even with override, reject pure entertainment/sports/crypto in the title
        if NOISE_HARD_PATTERNS.search(title) or not title_agri_override:
            return False

    if feed_kind == "pib":
        return any(_contains_term(combined_low, term) for term in PIB_AGRI_STRONG_TERMS)

    agri_hits = sum(1 for kw in AGRI_CORE_KEYWORDS if _contains_term(combined_low, kw))
    if feed_kind == "agri_rss":
        # The Hindu Agri & BusinessLine Agri are dedicated agri feeds, but still require >=1 agri term
        return agri_hits >= 1

    # Google News / general feeds require >=1 core agri term (preferring title or >=2 total)
    if agri_hits >= 2:
        return True
    return any(_contains_term(title_low, kw) for kw in AGRI_CORE_KEYWORDS)


def normalize_scope(scope: Optional[str]) -> str:
    """Normalize scope query parameter into 'all', 'state', or 'central'."""
    if not scope:
        return "all"
    cleaned = scope.strip().lower()
    if cleaned in ("state", "regional", "local"):
        return "state"
    if cleaned in ("central", "national", "all india", "india"):
        return "central"
    return "all"


def classify_article_scope_and_state(
    title: str,
    description: str = "",
    *,
    source: str = "",
    source_url: str = "",
    feed_kind: str = "general",
    target_state: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Classify an article cleanly into:
      - ("central", "All India") for national agricultural news not tied to a single state
      - ("state", "<DetectedState>") for state-specific schemes, tariffs, weather, or mandi news
    Prevents cross-state leakage even when fetched from national or mis-scoped feeds.
    """
    title_low = (title or "").lower()
    desc_low = (description or "").lower()
    combined_low = f"{title_low} {desc_low}"
    url_low = (source_url or "").lower()

    scores: Dict[str, int] = {}
    for st, rules in STATE_CLASSIFIER_RULES.items():
        sc = 0
        for kw in rules.get("strong", ()):
            if _contains_term(title_low, kw):
                sc += 8
            elif _contains_term(desc_low, kw):
                sc += 4
        for kw in rules.get("medium", ()):
            if _contains_term(title_low, kw):
                sc += 6
            elif _contains_term(desc_low, kw):
                sc += 3
        for kw in rules.get("weak", ()):
            if _contains_term(title_low, kw):
                sc += 3
            elif _contains_term(desc_low, kw):
                sc += 1
        if sc > 0:
            scores[st] = sc

    for hint_substr, hint_state in STATE_URL_HINTS:
        if hint_substr in url_low:
            scores[hint_state] = scores.get(hint_state, 0) + 5

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top_state, top_score = ranked[0] if ranked else ("", 0)
    second_score = ranked[1][1] if len(ranked) > 1 else 0

    has_national = any(_contains_term(combined_low, kw) for kw in CENTRAL_NATIONAL_KEYWORDS)
    is_pib = (
        feed_kind == "pib"
        or "pib.gov.in" in url_low
        or (source or "").strip().lower() == "pib india"
    )
    if is_pib and top_score < 8:
        return "central", CENTRAL_STATE_LABEL

    if top_score <= 0:
        return "central", CENTRAL_STATE_LABEL

    # Multi-state national stories (e.g. "MSP hike benefits Punjab, Haryana, UP") stay Central
    if second_score >= 6 and (top_score - second_score) <= 2 and has_national:
        return "central", CENTRAL_STATE_LABEL

    tied_states = [st for st, sc in ranked if sc == top_score]
    if len(tied_states) > 1:
        if target_state and target_state in tied_states:
            return "state", target_state
        if has_national:
            return "central", CENTRAL_STATE_LABEL
        return "state", tied_states[0]

    # Single-state match: strong/medium keyword (>=4) or weak regional keyword without national signal
    if top_score >= 4 or not has_national:
        return "state", top_state

    return "central", CENTRAL_STATE_LABEL


def classify_topic(
    title: str,
    description: str,
    topic_hint: Optional[int] = None,
) -> int:
    """
    Classify an agricultural article into exact existing topic IDs 1..9.
    Title keyword hits carry 3x weight; description hits carry 1x weight.
    A topic_hint (from targeted Google News query) gives a small tie-breaker (+2).
    Topic 1 strictly requires at least one market/price/mandi/MSP/arrival/export anchor.
    """
    title_low = (title or "").lower()
    desc_low = (description or "").lower()
    combined_low = f"{title_low} {desc_low}"
    has_market_anchor = any(_contains_term(combined_low, kw) for kw in TOPIC_1_MARKET_PRICE_ANCHORS)

    best_cid = topic_hint if (topic_hint and 1 <= topic_hint <= 9 and (topic_hint != 1 or has_market_anchor)) else 5
    best_score = -1.0

    for cid in range(1, 10):
        if cid == 1 and not has_market_anchor:
            continue
        score = 0.0
        for kw, weight in TOPIC_KEYWORDS[cid].items():
            if _contains_term(title_low, kw):
                score += weight * 3.0
            elif _contains_term(desc_low, kw):
                score += weight * 1.0
        if topic_hint == cid:
            score += 2.0
        if score > best_score:
            best_score = score
            best_cid = cid

    return best_cid


def build_summary_and_takeaways(
    title: str,
    raw_description: str,
    source: str,
    published_date: str,
    category_name: str,
) -> Tuple[str, str, List[str], int]:
    """
    Derive clean summary, modal content, 2-3 concise factual key_takeaways,
    and read_time_minutes strictly from the real article title/description.
    """
    cleaned_desc = clean_html_text(raw_description)
    # Remove duplicated headline prefix that Google News often inserts into <description>
    base_title, _ = strip_publisher_suffix(title)
    if cleaned_desc.lower().startswith(base_title.lower()):
        cleaned_desc = cleaned_desc[len(base_title):].lstrip(" -:–—|")
    # Remove trailing source label appended by Google News snippets
    if source and cleaned_desc.lower().endswith(source.lower()):
        cleaned_desc = cleaned_desc[: -len(source)].rstrip(" -:–—|")

    # Reject useless stub descriptions identical to title
    if len(cleaned_desc) < 30 or cleaned_desc.lower() == base_title.lower():
        cleaned_desc = f"Reported by {source} on {published_date} under {category_name}. Open the original article for full details."

    content = cleaned_desc[:900].strip()

    # Summary: first 1-2 sentences up to ~280 chars
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned_desc) if len(s.strip()) >= 20]
    if sentences:
        summary = sentences[0]
        if len(summary) < 120 and len(sentences) > 1:
            candidate = f"{summary} {sentences[1]}"
            if len(candidate) <= 300:
                summary = candidate
        if len(summary) > 290:
            summary = summary[:287].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    else:
        summary = content[:287].rsplit(" ", 1)[0] + "..." if len(content) > 290 else content

    # Key takeaways: 2-3 concise factual bullets derived from the real article text
    takeaways: List[str] = []
    seen_tk: set[str] = set()
    for sent in sentences:
        short = sent if len(sent) <= 165 else sent[:162].rsplit(" ", 1)[0].rstrip(",;:") + "..."
        low = short.lower()
        if low not in seen_tk and len(short) >= 22:
            # Skip generic stub we created above
            if short.startswith(f"Reported by {source} on "):
                continue
            seen_tk.add(low)
            takeaways.append(short)
        if len(takeaways) >= 3:
            break

    # If the RSS snippet had fewer than 2 distinct sentences, split on semicolons / add factual metadata bullets
    if len(takeaways) < 2 and ";" in cleaned_desc:
        for clause in cleaned_desc.split(";"):
            c = clause.strip()
            if len(c) >= 24 and c.lower() not in seen_tk and not c.startswith(f"Reported by {source}"):
                seen_tk.add(c.lower())
                takeaways.append(c[:162].rstrip(",;:"))
            if len(takeaways) >= 3:
                break

    if not takeaways:
        takeaways.append(base_title[:165])
    if len(takeaways) < 2:
        takeaways.append(f"Source: {source} ({published_date})")
    if len(takeaways) < 3:
        takeaways.append(f"Topic: {category_name} — open original article for complete details")

    # Estimate read time (real news reports typically take 2-4 min on publisher site)
    word_count = len((base_title + " " + content).split())
    read_minutes = max(2, min(5, round(word_count / 60) + 1))

    return summary, content, takeaways[:3], read_minutes


# ---------------------------------------------------------------------------
# RSS / Atom XML Parser (stdlib xml.etree.ElementTree)
# ---------------------------------------------------------------------------

def parse_rss_xml(
    xml_bytes: bytes,
    feed_source: str,
    feed_kind: str = "general",
    topic_hint: Optional[int] = None,
    target_state: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Parse RSS 2.0 or Atom XML bytes into raw normalized article candidates.
    Extracts thumbnails from <media:content>, <media:thumbnail>, <enclosure>,
    and inline <img> tags inside <description> / <content:encoded>.
    """
    if not xml_bytes or not xml_bytes.strip():
        return []

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        logger.warning("[AgriNews] XML parse error for %s: %s", feed_source, exc)
        return []

    items = root.findall(".//item")
    is_atom = False
    if not items:
        items = root.findall(".//atom:entry", NS) or root.findall(".//{http://www.w3.org/2005/Atom}entry")
        is_atom = bool(items)

    results: List[Dict[str, Any]] = []
    for elem in items:
        if is_atom:
            raw_title = elem.findtext("atom:title", default="", namespaces=NS) or elem.findtext("{http://www.w3.org/2005/Atom}title", default="")
            link_el = elem.find("atom:link", NS) or elem.find("{http://www.w3.org/2005/Atom}link")
            link = (link_el.attrib.get("href") if link_el is not None else "") or ""
            raw_desc = (
                elem.findtext("atom:content", default="", namespaces=NS)
                or elem.findtext("atom:summary", default="", namespaces=NS)
                or elem.findtext("{http://www.w3.org/2005/Atom}summary", default="")
            )
            raw_content = raw_desc
            raw_date = (
                elem.findtext("atom:published", default="", namespaces=NS)
                or elem.findtext("atom:updated", default="", namespaces=NS)
                or ""
            )
            raw_source_el = elem.find("atom:source/atom:title", NS)
            raw_source = raw_source_el.text if raw_source_el is not None else None
        else:
            raw_title = elem.findtext("title", default="")
            link = (elem.findtext("link", default="") or "").strip()
            raw_desc = elem.findtext("description", default="") or ""
            raw_content = elem.findtext("content:encoded", default="", namespaces=NS) or ""
            raw_date = (
                elem.findtext("pubDate", default="")
                or elem.findtext("dc:date", default="", namespaces=NS)
                or ""
            )
            source_el = elem.find("source")
            raw_source = source_el.text if source_el is not None else None

        if not raw_title or not link or not link.startswith(("http://", "https://")):
            continue

        title, extracted_src = strip_publisher_suffix(raw_title, raw_source)
        if not title:
            continue

        # Thumbnail priority 1: media:content, media:thumbnail, enclosure, inline <img>
        image_url: Optional[str] = None
        for tag in ("media:content", "media:thumbnail"):
            for m_el in elem.findall(tag, NS):
                cand = m_el.attrib.get("url")
                if not cand:
                    continue
                m_type = (m_el.attrib.get("type") or "").lower()
                medium = (m_el.attrib.get("medium") or "").lower()
                if m_type and not m_type.startswith("image/"):
                    continue
                if medium and medium not in ("image", ""):
                    continue
                if is_valid_image_url(cand):
                    image_url = cand.strip()
                    break
            if image_url:
                break

        if not image_url:
            for enc in elem.findall("enclosure"):
                enc_type = (enc.attrib.get("type") or "").lower()
                cand = enc.attrib.get("url") or ""
                if (enc_type.startswith("image/") or re.search(r"\.(jpe?g|png|webp)(\?|$)", cand, re.I)) and is_valid_image_url(cand):
                    image_url = cand.strip()
                    break

        if not image_url:
            image_url = (
                extract_image_from_html_fragment(raw_content, base_url=link)
                or extract_image_from_html_fragment(raw_desc, base_url=link)
            )

        best_desc = raw_content if len(clean_html_text(raw_content)) > len(clean_html_text(raw_desc)) else raw_desc
        desc_text = clean_html_text(best_desc)

        if not is_agriculturally_relevant(title, desc_text, feed_kind=feed_kind):
            continue

        source_name = infer_source_name(link, feed_source=feed_source, raw_source=extracted_src)
        published_at, published_date, pub_ts = parse_pub_date(raw_date)
        category_id = classify_topic(title, desc_text, topic_hint=topic_hint)
        scope, detected_state = classify_article_scope_and_state(
            title,
            desc_text,
            source=source_name,
            source_url=link.strip(),
            feed_kind=feed_kind,
            target_state=target_state,
        )

        results.append({
            "title": title,
            "raw_description": best_desc,
            "description": desc_text,
            "source": source_name,
            "source_url": link.strip(),
            "published_at": published_at,
            "published_date": published_date,
            "pub_ts": pub_ts,
            "image_url": image_url,
            "category_id": category_id,
            "feed_kind": feed_kind,
            "scope": scope,
            "state": detected_state,
        })

    return results


# ---------------------------------------------------------------------------
# Async Feed Fetching & Bounded og:image Enrichment
# ---------------------------------------------------------------------------

async def _fetch_single_feed(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    url: str,
    feed_source: str,
    feed_kind: str,
    topic_hint: Optional[int] = None,
    target_state: Optional[str] = None,
) -> List[Dict[str, Any]]:
    async with sem:
        try:
            resp = await client.get(url, timeout=FEED_TIMEOUT_SECONDS)
            if resp.status_code != 200 or not resp.content:
                logger.info("[AgriNews] Feed %s returned HTTP %s", feed_source, resp.status_code)
                return []
            return parse_rss_xml(
                resp.content,
                feed_source=feed_source,
                feed_kind=feed_kind,
                topic_hint=topic_hint,
                target_state=target_state,
            )
        except Exception as exc:
            logger.info("[AgriNews] Feed %s failed: %s", feed_source, exc)
            return []


async def _fetch_og_image(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    url: str,
) -> Optional[str]:
    """Stream at most 64 KB of a direct publisher page (<=3s timeout) to extract og:image/twitter:image."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    low = url.lower()
    if "news.google.com/rss/articles/" in low:
        return None

    async with sem:
        try:
            async with client.stream(
                "GET",
                url,
                timeout=OG_FETCH_TIMEOUT_SECONDS,
                headers={
                    "User-Agent": HTTP_HEADERS["User-Agent"],
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                },
            ) as resp:
                if resp.status_code >= 400:
                    return None
                ctype = (resp.headers.get("content-type") or "").lower()
                if ctype and "html" not in ctype:
                    return None
                buf = bytearray()
                async for chunk in resp.aiter_bytes(chunk_size=8192):
                    buf.extend(chunk)
                    if len(buf) >= OG_FETCH_MAX_BYTES:
                        break
                    if b"</head>" in buf.lower():
                        break
                html_head = bytes(buf[:OG_FETCH_MAX_BYTES]).decode("utf-8", errors="ignore")
                return extract_og_image_from_html(html_head, base_url=str(resp.url))
        except Exception:
            return None


async def enrich_missing_thumbnails(
    articles: List[Dict[str, Any]],
    client: Optional[httpx.AsyncClient] = None,
    max_fetches: int = MAX_OG_FETCH_PER_CYCLE,
) -> None:
    """
    Populate `image_url` via bounded concurrent <head> og:image fetches for direct
    publisher URLs missing an RSS thumbnail. Guarantees fallback path afterwards.
    """
    targets = [
        a for a in articles
        if not is_valid_image_url(a.get("image_url"))
        and a.get("source_url")
        and "news.google.com/rss/articles/" not in (a.get("source_url") or "").lower()
    ][:max_fetches]

    if targets:
        sem = asyncio.Semaphore(6)
        owns_client = client is None
        http_client = client or httpx.AsyncClient(follow_redirects=True, headers=HTTP_HEADERS)
        try:
            tasks = [_fetch_og_image(http_client, sem, a["source_url"]) for a in targets]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for art, img in zip(targets, results):
                if isinstance(img, str) and is_valid_image_url(img):
                    art["image_url"] = img
        finally:
            if owns_client:
                await http_client.aclose()

    for art in articles:
        cid = int(art.get("category_id") or 1)
        fallback = get_topic_fallback_image(cid)
        art["fallback_image_url"] = fallback
        if not is_valid_image_url(art.get("image_url")):
            art["image_url"] = fallback


# ---------------------------------------------------------------------------
# Multilingual Localization (Batched Gemini Translation with Strict Timeout)
# ---------------------------------------------------------------------------

class _TranslatedItem(BaseModel):
    id: int
    title: str
    summary: str
    content: str
    key_takeaways: List[str] = Field(..., min_length=1, max_length=3)
    voice_query_prompt: str


class _TranslationBatch(BaseModel):
    items: List[_TranslatedItem]


async def _localize_articles_via_gemini(
    articles: List[Dict[str, Any]],
    lang: str,
) -> List[Dict[str, Any]]:
    """
    Translate live English headlines/summaries/takeaways into the requested Indic language
    via a single bounded Gemini call. Never hangs or drops articles: on error/timeout,
    keeps original live article text with localized category names & metadata.
    """
    norm_lang = normalize_news_lang(lang)
    if norm_lang == "en" or not articles or not HAS_GENAI_SDK or not config.has_gemini():
        return articles

    target_lang_name = LANG_DISPLAY_NAMES.get(norm_lang, norm_lang)
    pure_script_rule = language_config.build_pure_script_prompt_rule(norm_lang)

    payload = [
        {
            "id": a["id"],
            "title": a["title"],
            "summary": a["summary"],
            "content": a["content"][:500],
            "key_takeaways": a["key_takeaways"][:3],
            "voice_query_prompt": a["voice_query_prompt"],
        }
        for a in articles[:24]
    ]

    prompt = (
        f"Translate and localize these real Indian agricultural news items into **{target_lang_name}** (`{norm_lang}`).\n"
        f"Preserve all numbers, crop names, scheme names, prices, and factual meaning accurately.\n"
        f"Do NOT invent facts. Keep `id` exact for every item.\n"
        f"{pure_script_rule}\n\n"
        f"INPUT JSON:\n{json.dumps(payload, ensure_ascii=False)}"
    )

    try:
        client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=gtypes.HttpOptions(
                timeout=int(TRANSLATION_TIMEOUT_SECONDS * 1000),
                retry_options=gtypes.HttpRetryOptions(attempts=1),
            ),
        )
    except Exception as exc:
        logger.warning("[AgriNews i18n] Failed to init Gemini client: %s", exc)
        return articles

    for model_name in TRANSLATION_CANDIDATE_MODELS:
        try:
            resp = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=[prompt],
                    config=gtypes.GenerateContentConfig(
                        system_instruction=(
                            f"You accurately translate Indian agricultural news strictly into {target_lang_name}. "
                            f"Output valid JSON matching the schema with identical item IDs."
                        ),
                        response_mime_type="application/json",
                        response_schema=_TranslationBatch,
                        max_output_tokens=6000,
                    ),
                ),
                timeout=TRANSLATION_TIMEOUT_SECONDS,
            )
            raw_text = (resp.text or "").strip()
            if not raw_text:
                continue
            parsed = json.loads(raw_text)
            translated_items = parsed.get("items") if isinstance(parsed, dict) else None
            if not isinstance(translated_items, list) or not translated_items:
                continue
            by_id = {int(it["id"]): it for it in translated_items if isinstance(it, dict) and "id" in it}
            localized_out: List[Dict[str, Any]] = []
            for a in articles:
                item = dict(a)
                tr = by_id.get(int(a["id"]))
                if tr:
                    item["title"] = str(tr.get("title") or a["title"]).strip()
                    item["summary"] = str(tr.get("summary") or a["summary"]).strip()
                    item["content"] = str(tr.get("content") or a["content"]).strip()
                    tks = [str(t).strip() for t in (tr.get("key_takeaways") or []) if str(t).strip()]
                    if tks:
                        item["key_takeaways"] = tks[:3]
                    item["voice_query_prompt"] = str(tr.get("voice_query_prompt") or a["voice_query_prompt"]).strip()
                localized_out.append(item)
            return localized_out
        except Exception as exc:
            logger.warning("[AgriNews i18n] Model %s failed for lang=%s: %s", model_name, norm_lang, exc)
            continue

    return articles


# ---------------------------------------------------------------------------
# Public Aggregation Pipeline
# ---------------------------------------------------------------------------

def finalize_article_record(
    raw: Dict[str, Any],
    lang: str,
    cats_by_id: Dict[int, Dict[str, Any]],
) -> Dict[str, Any]:
    """Convert an internal parsed article dict into the full API contract shape."""
    cid = max(1, min(9, int(raw.get("category_id") or 1)))
    cat = cats_by_id[cid]
    title = raw["title"]
    source = raw["source"]
    source_url = raw["source_url"]
    published_at = raw["published_at"]
    published_date = raw["published_date"]

    summary, content, key_takeaways, minutes = build_summary_and_takeaways(
        title=title,
        raw_description=raw.get("raw_description") or raw.get("description") or "",
        source=source,
        published_date=published_date,
        category_name=cat["name"],
    )

    fallback_img = get_topic_fallback_image(cid)
    image_url = raw.get("image_url") if is_valid_image_url(raw.get("image_url")) else fallback_img
    article_id = make_stable_article_id(source_url, title)

    art_state = str(raw.get("state") or "").strip()
    art_scope = str(raw.get("scope") or "").strip().lower()
    if not art_state or art_scope not in ("central", "state"):
        art_scope, art_state = classify_article_scope_and_state(
            title,
            raw.get("description") or "",
            source=source,
            source_url=source_url,
            feed_kind=str(raw.get("feed_kind") or "general"),
        )

    return {
        "id": article_id,
        "topic": cid,
        "category_id": cid,
        "category_name": cat["name"],
        "badge_color": cat["badge_color"],
        "icon": cat["icon"],
        "title": title,
        "title_kannada": None,
        "summary": summary,
        "summary_kannada": None,
        "content": content,
        "source": source,
        "source_url": source_url,
        "action_url": source_url,
        "published_at": published_at,
        "published_date": published_date,
        "read_time_minutes": minutes,
        "read_time": format_read_time(minutes, lang),
        "image_url": image_url,
        "fallback_image_url": fallback_img,
        "key_takeaways": key_takeaways,
        "voice_query_prompt": f"Tell me more about: {title}",
        "is_live": True,
        "state": art_state,
        "scope": art_scope,
    }


def apply_fallback_images_to_articles(
    articles: List[Dict[str, Any]],
    lang: Optional[str] = None,
    default_state: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Ensure every article dict (live or template fallback) has valid image_url, fallback_image_url, topic, is_live, state, and scope."""
    norm = normalize_news_lang(lang) if lang else None
    cats_by_id = {c["id"]: c for c in get_localized_categories(norm or "en")}
    fallback_state = (default_state or "").strip() or CENTRAL_STATE_LABEL
    out: List[Dict[str, Any]] = []
    for a in articles:
        item = dict(a)
        cid = max(1, min(9, int(item.get("category_id") or item.get("topic") or 1)))
        item["category_id"] = cid
        item["topic"] = cid
        fallback_img = get_topic_fallback_image(cid)
        item["fallback_image_url"] = fallback_img
        if not is_valid_image_url(item.get("image_url")) and not str(item.get("image_url") or "").startswith("/news-thumbs/"):
            item["image_url"] = fallback_img
        if "is_live" not in item:
            item["is_live"] = bool(item.get("source_url"))
        if not item.get("source_url") and item.get("action_url"):
            item["source_url"] = item["action_url"]
        if not item.get("published_at"):
            item["published_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        raw_state = str(item.get("state") or "").strip()
        raw_scope = str(item.get("scope") or "").strip().lower()
        if not raw_state:
            if raw_scope == "central":
                raw_state = CENTRAL_STATE_LABEL
            elif not item.get("is_live"):
                raw_state = fallback_state
            else:
                _, raw_state = classify_article_scope_and_state(
                    str(item.get("title") or ""),
                    str(item.get("summary") or item.get("content") or ""),
                    source=str(item.get("source") or ""),
                    source_url=str(item.get("source_url") or ""),
                    target_state=None if fallback_state == CENTRAL_STATE_LABEL else fallback_state,
                )
        item["state"] = raw_state
        item["scope"] = "central" if raw_state == CENTRAL_STATE_LABEL else "state"

        if norm:
            cat = cats_by_id[cid]
            item["category_name"] = cat["name"]
            item["badge_color"] = cat["badge_color"]
            item["icon"] = cat["icon"]
            minutes = int(item.get("read_time_minutes") or 3)
            item["read_time_minutes"] = minutes
            item["read_time"] = format_read_time(minutes, norm)
        out.append(item)
    return out


async def fetch_live_agri_news(
    state: str = "Karnataka",
    lang: str = "en",
    location: Optional[str] = None,
    use_cache: bool = True,
    translate_non_english: bool = True,
    feed_mode: str = "combined",
) -> Dict[str, Any]:
    """
    Aggregate real, genuine agricultural news from configured live RSS feeds
    for `(state, lang)` under `feed_mode` (`"central"`, `"state"`, or `"combined"`).
    """
    norm_mode = (feed_mode or "combined").strip().lower()
    if norm_mode not in ("central", "state", "combined"):
        norm_mode = "combined"
    norm_state = CENTRAL_STATE_LABEL if norm_mode == "central" else (state or "Karnataka").strip()
    norm_lang = normalize_news_lang(lang)
    cache_key = (norm_state.lower(), norm_mode, norm_lang)

    if use_cache:
        cached = _MEMORY_CACHE.get(cache_key)
        if cached:
            return {**cached, "cached": True}

    en_key = (norm_state.lower(), norm_mode, "en")
    en_cached = _MEMORY_CACHE.get(en_key) if use_cache else None

    if en_cached and en_cached.get("articles"):
        base_articles = en_cached["articles"]
        en_stats = dict(en_cached.get("stats") or {})
    else:
        feed_specs: List[Tuple[str, str, str, Optional[int], Optional[str]]] = []
        if norm_mode in ("central", "combined"):
            feed_specs.extend([
                (THE_HINDU_AGRI_RSS, "The Hindu", "agri_rss", None, None),
                (BUSINESSLINE_AGRI_RSS, "BusinessLine", "agri_rss", None, None),
                (PIB_PRESS_RELEASE_RSS, "PIB India", "pib", None, None),
            ])
            for topic_id, g_url in build_central_google_news_queries():
                feed_specs.append((g_url, "Google News India", "google_news", topic_id, None))

        if norm_mode in ("state", "combined") and norm_state != CENTRAL_STATE_LABEL:
            for topic_id, g_url in build_state_google_news_queries(norm_state):
                feed_specs.append((g_url, "Google News India", "google_news", topic_id, norm_state))
            hindu_state_url = THE_HINDU_STATE_RSS.get(norm_state)
            if hindu_state_url:
                feed_specs.append((hindu_state_url, "The Hindu", "general", None, norm_state))

        sem = asyncio.Semaphore(6)
        raw_candidates: List[Dict[str, Any]] = []
        async with httpx.AsyncClient(follow_redirects=True, headers=HTTP_HEADERS) as client:
            tasks = [
                _fetch_single_feed(client, sem, url, src, kind, hint, target_state=t_state)
                for (url, src, kind, hint, t_state) in feed_specs
            ]
            feed_results = await asyncio.gather(*tasks, return_exceptions=True)
            for res in feed_results:
                if isinstance(res, list):
                    raw_candidates.extend(res)

            # Enforce strict scope & prevent cross-state leakage
            filtered_candidates: List[Dict[str, Any]] = []
            for cand in raw_candidates:
                c_scope = cand.get("scope")
                c_state = cand.get("state")
                if norm_mode == "state":
                    if c_scope == "state" and c_state == norm_state:
                        filtered_candidates.append(cand)
                elif norm_mode == "combined" and norm_state != CENTRAL_STATE_LABEL:
                    if c_scope == "central" or (c_scope == "state" and c_state == norm_state):
                        filtered_candidates.append(cand)
                else:
                    filtered_candidates.append(cand)

            # Prefer newer articles, and prefer direct publisher feeds (with richer descriptions/images)
            kind_priority = {"agri_rss": 0, "pib": 1, "general": 1, "google_news": 2}
            filtered_candidates.sort(
                key=lambda x: (-float(x.get("pub_ts") or 0), kind_priority.get(x.get("feed_kind", "google_news"), 2))
            )

            # Deduplicate
            seen_urls: set[str] = set()
            seen_titles: set[str] = set()
            seen_tokens: List[set[str]] = []
            deduped: List[Dict[str, Any]] = []
            for cand in filtered_candidates:
                if not is_duplicate_article(cand, seen_urls, seen_titles, seen_tokens):
                    deduped.append(cand)

            # Select up to MAX_ARTICLES_PER_TOPIC balanced across topics 1..9 (and across scopes in combined mode)
            selected: List[Dict[str, Any]] = []
            if norm_mode == "combined" and norm_state != CENTRAL_STATE_LABEL:
                by_scope_topic: Dict[Tuple[str, int], List[Dict[str, Any]]] = {
                    (sc, cid): [] for sc in ("state", "central") for cid in range(1, 10)
                }
                for cand in deduped:
                    sc = "state" if cand.get("scope") == "state" else "central"
                    cid = int(cand["category_id"])
                    if len(by_scope_topic[(sc, cid)]) < MAX_ARTICLES_PER_TOPIC:
                        by_scope_topic[(sc, cid)].append(cand)
                for cid in range(1, 10):
                    for sc in ("state", "central"):
                        bucket = by_scope_topic[(sc, cid)]
                        bucket.sort(
                            key=lambda x: (
                                0 if is_valid_image_url(x.get("image_url")) else 1,
                                kind_priority.get(x.get("feed_kind", "google_news"), 2),
                                -float(x.get("pub_ts") or 0),
                            )
                        )
                        selected.extend(bucket)
            else:
                by_topic: Dict[int, List[Dict[str, Any]]] = {cid: [] for cid in range(1, 10)}
                for cand in deduped:
                    cid = int(cand["category_id"])
                    if len(by_topic[cid]) < MAX_ARTICLES_PER_TOPIC:
                        by_topic[cid].append(cand)

                for cid in range(1, 10):
                    by_topic[cid].sort(
                        key=lambda x: (
                            0 if is_valid_image_url(x.get("image_url")) else 1,
                            kind_priority.get(x.get("feed_kind", "google_news"), 2),
                            -float(x.get("pub_ts") or 0),
                        )
                    )
                    selected.extend(by_topic[cid])

            # Enrich missing thumbnails via bounded <head> og:image fetch
            await enrich_missing_thumbnails(selected, client=client, max_fetches=MAX_OG_FETCH_PER_CYCLE)

        en_cats = {c["id"]: c for c in get_localized_categories("en")}
        base_articles = [finalize_article_record(item, "en", en_cats) for item in selected]

        real_img_count = sum(
            1 for a in base_articles
            if isinstance(a.get("image_url"), str) and a["image_url"].startswith(("http://", "https://"))
        )
        en_stats = {
            "raw_candidates": len(raw_candidates),
            "filtered_candidates": len(filtered_candidates),
            "deduped": len(deduped),
            "selected": len(base_articles),
            "with_publisher_image": real_img_count,
            "publisher_image_pct": round((real_img_count / len(base_articles)) * 100, 1) if base_articles else 0.0,
        }

        en_bundle = {
            "articles": base_articles,
            "cached": False,
            "generation_source": "live_rss",
            "topics_covered": sorted({a["category_id"] for a in base_articles}),
            "stats": en_stats,
        }
        if base_articles:
            _MEMORY_CACHE.set(en_key, en_bundle)

        if norm_lang == "en":
            return en_bundle

    # Localize category names & read_time and translate content if requested
    localized_articles = apply_fallback_images_to_articles(base_articles, lang=norm_lang, default_state=norm_state)
    if norm_lang != "en" and translate_non_english and localized_articles:
        localized_articles = await _localize_articles_via_gemini(localized_articles, norm_lang)

    bundle = {
        "articles": localized_articles,
        "cached": False,
        "generation_source": "live_rss",
        "topics_covered": sorted({a["category_id"] for a in localized_articles}),
        "stats": en_stats,
    }
    if localized_articles:
        _MEMORY_CACHE.set(cache_key, bundle)
    return bundle


# ---------------------------------------------------------------------------
# Database Persistence (Neon / SQLite `agri_news_articles`)
# ---------------------------------------------------------------------------

def compute_url_hash(source_url: str) -> str:
    """Compute deterministic SHA-256 hex digest of canonicalized `source_url`."""
    canon = canonicalize_url(source_url) or (source_url or "").strip()
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _parse_iso_to_utc_naive(raw_iso: Optional[str]) -> datetime:
    """Parse ISO-8601 timestamp string into timezone-naive UTC datetime for SQLAlchemy DateTime columns."""
    if not raw_iso or not isinstance(raw_iso, str):
        return utc_now()
    try:
        dt = datetime.fromisoformat(raw_iso.strip().replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return utc_now()


def count_fresh_state_articles(
    db: Session,
    state: str,
    max_age_hours: int = 12,
) -> int:
    """Count persisted rows for `state` fetched or published within `max_age_hours`."""
    norm_state = (state or "").strip()
    if not norm_state or norm_state == CENTRAL_STATE_LABEL:
        return 0
    cutoff = utc_now() - timedelta(hours=max(1, int(max_age_hours)))
    try:
        return int(
            db.query(models.AgriNewsArticle)
            .filter(
                models.AgriNewsArticle.state == norm_state,
                or_(
                    models.AgriNewsArticle.fetched_at >= cutoff,
                    models.AgriNewsArticle.published_at >= cutoff,
                ),
            )
            .count()
        )
    except Exception as exc:
        logger.warning("[AgriNews DB] Fresh count failed for state=%s: %s", norm_state, exc)
        return 0


def load_agri_news_from_db(
    db: Session,
    state: str = "Karnataka",
    lang: str = "en",
    scope: str = "all",
    limit: int = 120,
) -> List[Dict[str, Any]]:
    """
    Read persisted live articles from `agri_news_articles` strictly scoped by
    `state IN (resolved_state, "All India")` (or only `resolved_state` when `scope="state"`,
    only `"All India"` when `scope="central"`), ordered by `published_at DESC`.
    """
    norm_state = (state or "Karnataka").strip()
    norm_lang = normalize_news_lang(lang)
    norm_scope = normalize_scope(scope)

    if norm_scope == "central":
        target_states = [CENTRAL_STATE_LABEL]
    elif norm_scope == "state":
        target_states = [norm_state]
    else:
        target_states = (
            [CENTRAL_STATE_LABEL]
            if norm_state == CENTRAL_STATE_LABEL
            else [norm_state, CENTRAL_STATE_LABEL]
        )

    try:
        rows = (
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.state.in_(target_states))
            .order_by(models.AgriNewsArticle.published_at.desc())
            .limit(limit)
            .all()
        )
    except Exception as exc:
        logger.warning("[AgriNews DB] Read failed for state=%s scope=%s: %s", norm_state, norm_scope, exc)
        return []

    if not rows:
        return []

    cats_by_id = {c["id"]: c for c in get_localized_categories(norm_lang)}
    articles: List[Dict[str, Any]] = []
    for row in rows:
        cid = max(1, min(9, int(row.topic or 1)))
        cat = cats_by_id[cid]
        try:
            takeaways = json.loads(row.key_takeaways_json) if row.key_takeaways_json else []
            if not isinstance(takeaways, list):
                takeaways = []
        except Exception:
            takeaways = []

        pub_dt = row.published_at or utc_now()
        if pub_dt.tzinfo is not None:
            pub_dt = pub_dt.astimezone(timezone.utc).replace(tzinfo=None)
        pub_iso = pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        pub_display = pub_dt.strftime("%d %b %Y")
        word_count = len(f"{row.title or ''} {row.summary or ''}".split())
        minutes = max(2, min(5, round(word_count / 60) + 1))
        fallback_img = get_topic_fallback_image(cid)
        img_url = row.image_url if (is_valid_image_url(row.image_url) or str(row.image_url or "").startswith("/news-thumbs/")) else fallback_img
        row_state = (row.state or "").strip() or CENTRAL_STATE_LABEL
        row_scope = "central" if row_state == CENTRAL_STATE_LABEL else "state"

        articles.append({
            "id": int(row.id),
            "topic": cid,
            "category_id": cid,
            "category_name": cat["name"],
            "badge_color": cat["badge_color"],
            "icon": cat["icon"],
            "title": row.title,
            "title_kannada": None,
            "summary": row.summary,
            "summary_kannada": None,
            "content": row.summary,
            "source": row.source,
            "source_url": row.source_url,
            "action_url": row.source_url,
            "published_at": pub_iso,
            "published_date": pub_display,
            "read_time_minutes": minutes,
            "read_time": format_read_time(minutes, norm_lang),
            "image_url": img_url,
            "fallback_image_url": fallback_img,
            "key_takeaways": takeaways[:3],
            "voice_query_prompt": f"Tell me more about: {row.title}",
            "is_live": True,
            "state": row_state,
            "scope": row_scope,
        })

    return articles


async def localize_db_articles(
    articles: List[Dict[str, Any]],
    state: str,
    lang: str,
    scope: str = "all",
) -> List[Dict[str, Any]]:
    """Localize DB-loaded English articles for non-English `lang`, caching result in `_MEMORY_CACHE`."""
    norm_lang = normalize_news_lang(lang)
    if norm_lang == "en" or not articles:
        return articles

    norm_scope = normalize_scope(scope)
    cache_key = ((state or "Karnataka").strip().lower(), norm_scope, norm_lang)
    cached = _MEMORY_CACHE.get(cache_key)
    if cached and cached.get("articles"):
        return cached["articles"]

    localized = await _localize_articles_via_gemini(articles, norm_lang)
    _MEMORY_CACHE.set(
        cache_key,
        {
            "articles": localized,
            "cached": False,
            "generation_source": "db_localized",
            "topics_covered": sorted({int(a.get("topic") or a.get("category_id") or 1) for a in localized}),
            "stats": {},
        },
    )
    return localized


def _clear_memory_cache_for_states(states: Optional[set[str]] = None) -> None:
    """Clear in-memory cache entries for affected states (or all entries if central changed)."""
    if not states or CENTRAL_STATE_LABEL.lower() in {s.lower() for s in states}:
        _MEMORY_CACHE.clear()
        return
    lowered = {s.lower() for s in states}
    for k in list(_MEMORY_CACHE._store.keys()):
        if k and k[0] in lowered:
            _MEMORY_CACHE._store.pop(k, None)


def _upsert_articles_to_db(
    db: Session,
    live_articles: List[Dict[str, Any]],
    *,
    default_state: str,
    enforce_state_only: Optional[str] = None,
    dry_run: bool = False,
    retention_days: int = 30,
    prune_expired: bool = True,
    skip_hashes: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """
    Idempotently upsert classified articles into `agri_news_articles` by `url_hash`,
    optionally pruning rows older than `retention_days`.
    """
    now = utc_now()
    cutoff = now - timedelta(days=max(1, int(retention_days)))

    inserted = 0
    updated = 0
    pruned = 0
    fetched_count = 0
    topic_counts: Dict[int, int] = {cid: 0 for cid in range(1, 10)}
    seen_hashes: Dict[str, models.AgriNewsArticle] = {}
    upserted_hashes: set[str] = set()
    touched_states: set[str] = set()

    # Classify and filter candidates before DB query
    prepared: List[Tuple[str, Dict[str, Any], str, str]] = []
    for art in live_articles:
        src_url = str(art.get("source_url") or "").strip()
        if not src_url:
            continue
        u_hash = compute_url_hash(src_url)
        if skip_hashes and u_hash in skip_hashes:
            continue
        if u_hash in upserted_hashes:
            continue

        title = str(art.get("title") or "")[:500].strip()
        summary = str(art.get("summary") or title).strip()
        source_name = str(art.get("source") or "Agri News India")[:150].strip()
        art_scope = str(art.get("scope") or "").strip().lower()
        art_state = str(art.get("state") or "").strip()
        if not art_state or art_scope not in ("central", "state"):
            art_scope, art_state = classify_article_scope_and_state(
                title,
                summary,
                source=source_name,
                source_url=src_url,
                target_state=enforce_state_only,
            )
        else:
            # Re-normalize scope from state name to keep invariant strict
            art_scope = "central" if art_state == CENTRAL_STATE_LABEL else "state"

        if enforce_state_only:
            if art_scope != "state" or art_state != enforce_state_only:
                continue

        upserted_hashes.add(u_hash)
        prepared.append((u_hash, art, art_state, art_scope))

    fetched_count = len(prepared)
    if prepared:
        candidate_hashes = [item[0] for item in prepared]
        existing_rows = (
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.url_hash.in_(candidate_hashes))
            .all()
        )
        seen_hashes = {row.url_hash: row for row in existing_rows}

    for u_hash, art, art_state, _art_scope in prepared:
        src_url = str(art.get("source_url") or "").strip()
        pub_dt = _parse_iso_to_utc_naive(art.get("published_at"))
        if prune_expired and pub_dt < cutoff:
            continue
        cid = max(1, min(9, int(art.get("topic") or art.get("category_id") or 1)))
        topic_counts[cid] += 1
        title = str(art.get("title") or "")[:500].strip()
        summary = str(art.get("summary") or title).strip()
        takeaways_json = json.dumps(list(art.get("key_takeaways") or []), ensure_ascii=False)
        source_name = str(art.get("source") or "Agri News India")[:150].strip()
        image_url = str(art.get("image_url") or get_topic_fallback_image(cid)).strip()
        touched_states.add(art_state)

        existing = seen_hashes.get(u_hash)
        if existing is not None:
            existing.source_url = src_url
            existing.title = title
            existing.summary = summary
            existing.key_takeaways_json = takeaways_json
            existing.topic = cid
            existing.state = art_state
            existing.source = source_name
            existing.image_url = image_url
            existing.published_at = pub_dt
            existing.fetched_at = now
            updated += 1
        else:
            row = models.AgriNewsArticle(
                url_hash=u_hash,
                source_url=src_url,
                title=title,
                summary=summary,
                key_takeaways_json=takeaways_json,
                topic=cid,
                state=art_state,
                source=source_name,
                image_url=image_url,
                published_at=pub_dt,
                fetched_at=now,
            )
            if not dry_run:
                db.add(row)
            seen_hashes[u_hash] = row
            inserted += 1

    if dry_run:
        if prune_expired:
            pruned = (
                db.query(models.AgriNewsArticle)
                .filter(models.AgriNewsArticle.published_at < cutoff)
                .count()
            )
        db.rollback()
    else:
        db.commit()
        if prune_expired:
            pruned = (
                db.query(models.AgriNewsArticle)
                .filter(models.AgriNewsArticle.published_at < cutoff)
                .delete(synchronize_session=False)
            )
            db.commit()
        _clear_memory_cache_for_states(touched_states or {default_state})

    return {
        "ok": True,
        "state": default_state,
        "fetched": fetched_count,
        "inserted": inserted,
        "updated": updated,
        "pruned": int(pruned or 0),
        "topic_counts": topic_counts,
        "dry_run": dry_run,
        "upserted_hashes": upserted_hashes,
    }


async def sync_central_agri_news_to_db(
    db: Session,
    *,
    dry_run: bool = False,
    retention_days: int = 30,
) -> Dict[str, Any]:
    """
    Fetch national agricultural sources (The Hindu Agri-Business, Sci-Tech Agri,
    BusinessLine, PIB India, Central Google News queries), classify each article,
    and store Central rows under `state="All India"` (and any state-specific
    articles under their detected state).
    """
    bundle = await fetch_live_agri_news(
        state=CENTRAL_STATE_LABEL,
        lang="en",
        use_cache=False,
        translate_non_english=False,
        feed_mode="central",
    )
    live_articles = bundle.get("articles") or []
    res = _upsert_articles_to_db(
        db,
        live_articles,
        default_state=CENTRAL_STATE_LABEL,
        enforce_state_only=None,
        dry_run=dry_run,
        retention_days=retention_days,
        prune_expired=True,
    )
    return res


async def sync_state_agri_news_to_db(
    db: Session,
    state: str,
    *,
    dry_run: bool = False,
    retention_days: int = 30,
    prune_expired: bool = True,
    skip_hashes: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """
    Fetch state-specific agricultural news for `<state>` (tailored Google News RSS +
    The Hindu state feed when available) and upsert strictly under `state=<state>`.
    """
    resolved_state, _ = resolve_location_and_state(location=None, state=state)
    bundle = await fetch_live_agri_news(
        state=resolved_state,
        lang="en",
        use_cache=False,
        translate_non_english=False,
        feed_mode="state",
    )
    live_articles = bundle.get("articles") or []
    res = _upsert_articles_to_db(
        db,
        live_articles,
        default_state=resolved_state,
        enforce_state_only=resolved_state,
        dry_run=dry_run,
        retention_days=retention_days,
        prune_expired=prune_expired,
        skip_hashes=skip_hashes,
    )
    return res


async def sync_agri_news_to_db(
    db: Session,
    state: Optional[str] = None,
    *,
    dry_run: bool = False,
    retention_days: int = 30,
) -> Dict[str, Any]:
    """
    Sync Central ("All India") agricultural news plus either the specified `state`
    or `DEFAULT_CORE_STATES` when `state` is omitted.
    """
    central_raw = await sync_central_agri_news_to_db(
        db=db,
        dry_run=dry_run,
        retention_days=retention_days,
    )
    central_hashes = set(central_raw.pop("upserted_hashes", set()))

    raw_state = (state or "").strip()
    if not raw_state:
        target_states = list(DEFAULT_CORE_STATES)
        summary_state = f"{CENTRAL_STATE_LABEL} + Core States"
    elif raw_state.lower() in ("all india", "india", "central", "all"):
        target_states = []
        summary_state = CENTRAL_STATE_LABEL
    else:
        resolved_state, _ = resolve_location_and_state(location=None, state=raw_state)
        target_states = [resolved_state]
        summary_state = resolved_state

    total_fetched = int(central_raw["fetched"])
    total_inserted = int(central_raw["inserted"])
    total_updated = int(central_raw["updated"])
    total_pruned = int(central_raw["pruned"])
    total_topics: Dict[int, int] = dict(central_raw["topic_counts"])
    state_summaries: Dict[str, Dict[str, Any]] = {}
    seen_hashes = set(central_hashes)

    for st in target_states:
        st_raw = await sync_state_agri_news_to_db(
            db=db,
            state=st,
            dry_run=dry_run,
            retention_days=retention_days,
            prune_expired=False,
            skip_hashes=seen_hashes,
        )
        seen_hashes.update(st_raw.pop("upserted_hashes", set()))
        total_fetched += int(st_raw["fetched"])
        total_inserted += int(st_raw["inserted"])
        total_updated += int(st_raw["updated"])
        total_pruned += int(st_raw["pruned"])
        for cid, cnt in (st_raw.get("topic_counts") or {}).items():
            total_topics[cid] = total_topics.get(cid, 0) + int(cnt)
        state_summaries[st] = st_raw

    return {
        "ok": True,
        "state": summary_state,
        "fetched": total_fetched,
        "inserted": total_inserted,
        "updated": total_updated,
        "pruned": total_pruned,
        "topic_counts": total_topics,
        "dry_run": dry_run,
        "central": central_raw,
        "states": state_summaries,
    }
