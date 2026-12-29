"""
Farm Advisor – FastAPI Backend
Entry point: uvicorn main:app --reload --port 8000
Sprint 4: Real Gemini Vision, Sarvam Speech, Agmarknet Live, dotenv config
"""
from contextlib import asynccontextmanager
import config  # loads .env via python-dotenv at import time
from fastapi import BackgroundTasks, FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
import json
import threading

from database import engine, SessionLocal
from services import agmarknet, demand_intelligence
from routers import (
    admin,
    analytics,
    auth,
    business_portal,
    commodities,
    voice,
    scan,
    weather,
    markets,
    news,
    dairy,
    notifications,
    finance,
    help_directory,
    insights,
    ledger,
    livestock_pets,
    schemes,
    profile,
    alerts,
    success_rates,
)
import whatsapp_bot
from seed_data import seed

# Seed on startup (schema evolution is managed exclusively via Alembic migrations)
seed()


def _run_startup_agmarknet_sync() -> None:
    db = SessionLocal()
    try:
        agmarknet.sync_if_stale(db=db, state="Karnataka")
    except Exception:
        pass
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.validate_security_config()
    # Daily WhatsApp alerts are dispatched solely via POST /api/alerts/dispatch-daily (9:00 AM IST cron).
    # Never trigger WhatsApp alerts on startup or /health pings.
    dairy.run_month_end_dairy_settlement_if_due()
    enable_startup_sync = os.getenv("ENABLE_STARTUP_AGMARKNET_SYNC", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if enable_startup_sync and config.has_data_gov() and not os.getenv("PYTEST_CURRENT_TEST"):
        threading.Thread(target=_run_startup_agmarknet_sync, daemon=True).start()
    yield


app = FastAPI(
    title="Farm Advisor API",
    description="Multilingual AI-powered farm advisory platform for Karnataka farmers",
    version="5.3.0",
    docs_url="/docs",
    redoc_url="/api/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# CORS configuration from ALLOWED_ORIGINS env var (comma-separated + localhost:5173 fallback)
_raw_origins = os.getenv("ALLOWED_ORIGINS", "").strip()
if _raw_origins:
    _allowed_origins = [
        origin.strip().rstrip("/")
        for origin in _raw_origins.split(",")
        if origin.strip()
    ]
    for default_origin in ("http://localhost:5173", "https://farm-advisor-2ni.pages.dev"):
        if "*" not in _allowed_origins and default_origin not in _allowed_origins:
            _allowed_origins.append(default_origin)
else:
    _allowed_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "https://farm-advisor-2ni.pages.dev",
    ]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_origin_regex=r"https://.*\.pages\.dev",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static file serving for uploaded images
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Authentication, Admin Governance & RBAC Routers
app.include_router(auth.router)
app.include_router(admin.router)

# Sprint 1 Routers
app.include_router(commodities.router)
app.include_router(voice.router)
app.include_router(scan.router)

# Sprint 2 Routers
app.include_router(weather.router)
app.include_router(markets.router)
app.include_router(news.router)
app.include_router(dairy.router)

# Sprint 3 Routers
app.include_router(notifications.router)
app.include_router(finance.router)

# Sprint 5 Routers (Help Directory & Livestock/Pet Marketplace)
app.include_router(help_directory.router)
app.include_router(help_directory.vet_directory_router)
app.include_router(livestock_pets.router)
app.include_router(schemes.router)
app.include_router(profile.router)
app.include_router(alerts.router)
app.include_router(success_rates.router)
app.include_router(business_portal.router)
app.include_router(insights.router)
app.include_router(analytics.router)
app.include_router(ledger.router)


# WhatsApp Cloud API Webhook & Local Simulation
app.include_router(whatsapp_bot.router)


def _parse_float(val):
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


@app.post("/api/voice-query")
async def api_voice_query(request: Request, background_tasks: BackgroundTasks):
    """
    Unified live voice query endpoint supporting JSON, Form, and audio input
    with optional lat, lon, location_name, and user_id context.
    """
    content_type = request.headers.get("content-type", "")
    query_text = None
    audio_bytes = None
    lang = "auto"
    parsed_keyterms = None
    lat = None
    lon = None
    location_name = None
    user_id = None

    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        query_text = body.get("text") or body.get("query") or ""
        lang = body.get("language", "kn-IN")
        parsed_keyterms = body.get("keyterms")
        lat = _parse_float(body.get("lat"))
        lon = _parse_float(body.get("lon"))
        location_name = body.get("location_name")
        user_id = body.get("user_id")
    elif "multipart/form-data" in content_type:
        form = await request.form()
        audio = form.get("audio")
        query_text = form.get("text") or form.get("query")
        lang = form.get("language", "auto")
        keyterms_val = form.get("keyterms")
        if keyterms_val:
            try:
                parsed_keyterms = json.loads(keyterms_val)
            except Exception:
                parsed_keyterms = [k.strip() for k in str(keyterms_val).split(",") if k.strip()]
        if audio and hasattr(audio, "read"):
            audio_bytes = await audio.read()
        lat = _parse_float(form.get("lat"))
        lon = _parse_float(form.get("lon"))
        location_name = form.get("location_name")
        user_id = form.get("user_id")
    else:
        params = dict(request.query_params)
        query_text = params.get("text") or params.get("query") or ""
        lang = params.get("language", "kn-IN")
        lat = _parse_float(params.get("lat"))
        lon = _parse_float(params.get("lon"))
        location_name = params.get("location_name")
        user_id = params.get("user_id")

    try:
        res = await voice.process_voice_or_text(
            query_text=query_text,
            audio_bytes=audio_bytes,
            language=lang,
            keyterms=parsed_keyterms,
            lat=lat,
            lon=lon,
            location_name=location_name,
            user_id=user_id,
        )
        if res.get("status") == "live":
            background_tasks.add_task(
                demand_intelligence.record_query_signal_bg,
                signal_source="voice_search" if audio_bytes is not None else "text_search",
                query_text=res.get("transcript") or query_text,
                response_text=res.get("response"),
                lat=lat,
                lon=lon,
                location_name=(res.get("location") or {}).get("location_name") or location_name,
                user_id=user_id,
            )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/health")
def root_health_check():
    """Lightweight health check endpoint that avoids database queries."""
    return {"status": "ok"}


@app.get("/api/config")
def get_app_config():
    """Expose runtime feature flags and public bootstrap configuration."""
    demo_enabled = config.is_demo_controls_enabled()
    return {
        "enable_demo_controls": demo_enabled,
        "ENABLE_DEMO_CONTROLS": demo_enabled,
        "env": config._effective_env_name(),
    }


@app.get("/api/health")
def health_check():
    db_type = "postgresql" if engine.dialect.name == "postgresql" else "sqlite"
    return {
        "status": "healthy",
        "database": db_type,
        "app": "Farm Advisor",
        "sprint": 5,
        "version": "5.3.0",
        "enable_demo_controls": config.is_demo_controls_enabled(),
        "modules": [
            "auth",
            "commodities",
            "voice",
            "scan",
            "weather",
            "markets",
            "news",
            "dairy",
            "notifications",
            "finance",
            "finance_wealth",
            "help_directory",
            "livestock_pets",
            "schemes",
            "profile",
            "alerts",
            "insights",
            "success_rates",
            "whatsapp_bot",
        ],
    }


@app.get("/api")
def api_root():
    return {
        "message": "Farm Advisor API – Sprint 1 & 2 Active",
        "endpoints": {
            "commodities": "/api/commodities",
            "ticker": "/api/commodities/ticker",
            "weather": "/api/weather/forecast",
            "weather_locations": "/api/weather/locations",
            "market_analytics": "/api/markets/{commodity}",
            "news": "/api/news",
            "news_categories": "/api/news/categories",
            "dairy_rates": "/api/dairy/procurement-rates",
            "dairy_breeds": "/api/dairy/breeds",
            "dairy_feed": "/api/dairy/feed-plans",
            "dairy_breeding": "/api/dairy/breeding-guide",
            "dairy_disease": "/api/dairy/disease-advisor",
            "dairy_doctors": "/api/dairy/doctors",
            "dairy_cattle": "/api/dairy/cattle",
            "finance_ledger": "/api/finance/ledger",
            "finance_wealth_allocate": "/api/finance/wealth/allocate",
            "finance_wealth_pan_loans": "/api/finance/wealth/pan-loans",
            "finance_wealth_loans": "/api/finance/wealth/loans",
            "finance_wealth_invest_plan": "/api/finance/wealth/invest-plan",
            "finance_wealth_calculate_returns": "/api/finance/wealth/calculate-returns",
            "help_contacts": "/api/help/contacts",
            "livestock_pets": "/api/livestock-pets",
            "voice": "/api/voice/query",
            "scan": "/api/scan",
            "docs": "/api/docs",
        },
    }
