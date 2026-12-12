"""
Sprint 4 configuration — loads .env and exposes API key helpers.
Every endpoint checks has_gemini() / has_sarvam() / has_data_gov() before
calling live APIs; falls back gracefully to SQLite/mock data when absent.
"""
from pathlib import Path
import os
import sys
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass                    # python-dotenv not installed; env vars still work via OS

def _parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


_DEFAULT_JWT_SECRET_FALLBACK = "krishimitra-farm-advisor-jwt-secret-key-2026-dev-fallback"
_INSECURE_JWT_SECRETS = {
    "",
    _DEFAULT_JWT_SECRET_FALLBACK,
    "change-me-to-a-long-random-secret-in-production",
    "changeme",
    "secret",
}

_DEFAULT_AMCS_KEY_FALLBACK = "amcs-local-bridge-key"
_INSECURE_AMCS_KEYS = {
    "",
    _DEFAULT_AMCS_KEY_FALLBACK,
    "change-me",
}

_LOCAL_DEV_ENV_NAMES = {"local", "dev", "development", "test", "testing"}
_PROD_ENV_NAMES = {"prod", "production"}

ENV: str = (os.getenv("ENV") or os.getenv("APP_ENV") or "development").strip().lower()
APP_ENV: str = ENV
DEBUG: bool = _parse_bool_env("DEBUG", default=(ENV in _LOCAL_DEV_ENV_NAMES))
_INITIAL_ENV: str = ENV
_INITIAL_DEBUG: bool = DEBUG

GEMINI_API_KEY: str  = os.getenv("GEMINI_API_KEY", "").strip()
SARVAM_API_KEY: str  = os.getenv("SARVAM_API_KEY", "").strip()
ENABLE_SARVAM_TTS: bool = _parse_bool_env("ENABLE_SARVAM_TTS", default=False)
SARVAM_TTS_COOLDOWN_SECONDS: int = int(os.getenv("SARVAM_TTS_COOLDOWN_SECONDS", "3600") or "3600")
DATA_GOV_API_KEY: str = os.getenv("DATA_GOV_API_KEY", "").strip()
CEDA_API_KEY: str = os.getenv("CEDA_API_KEY", "").strip()
WHATSAPP_VERIFY_TOKEN: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "krishimitra_verify").strip()
WHATSAPP_ACCESS_TOKEN: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_APP_SECRET: str = os.getenv("WHATSAPP_APP_SECRET", "").strip()
CRON_SECRET: str = os.getenv("CRON_SECRET", "").strip()
ADMIN_SECRET_KEY: str = os.getenv("ADMIN_SECRET_KEY", "").strip()

# Auth & RBAC configuration
_RAW_JWT_SECRET: str = os.getenv("JWT_SECRET", "").strip()
JWT_SECRET: str = _RAW_JWT_SECRET or _DEFAULT_JWT_SECRET_FALLBACK
JWT_ALGORITHM: str = "HS256"
JWT_EXPIRE_HOURS: int = int(os.getenv("JWT_EXPIRE_HOURS", "168") or "168")
_RAW_AMCS_API_KEY: str = os.getenv("AMCS_API_KEY", "").strip()
AMCS_API_KEY: str = _RAW_AMCS_API_KEY or _DEFAULT_AMCS_KEY_FALLBACK
_INITIAL_JWT_SECRET: str = JWT_SECRET
_INITIAL_AMCS_API_KEY: str = AMCS_API_KEY

# Admin Governance Account Configuration (env-configurable with safe dev defaults)
ADMIN_LOGIN_ID: str = os.getenv("ADMIN_LOGIN_ID", "ADMIN-KA-01").strip() or "ADMIN-KA-01"
ADMIN_PIN: str = os.getenv("ADMIN_PIN", "1234").strip() or "1234"
ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "admin@farmadvisor.in").strip() or "admin@farmadvisor.in"
ADMIN_PHONE: str = os.getenv("ADMIN_PHONE", "+919900000001").strip() or "+919900000001"

# OTP & PIN brute-force protection
OTP_RATE_LIMIT_MAX: int = int(os.getenv("OTP_RATE_LIMIT_MAX", "5") or "5")
OTP_RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("OTP_RATE_LIMIT_WINDOW_SECONDS", "900") or "900")
PIN_MAX_FAILED_ATTEMPTS: int = int(os.getenv("PIN_MAX_FAILED_ATTEMPTS", "5") or "5")
PIN_LOCKOUT_SECONDS: int = int(os.getenv("PIN_LOCKOUT_SECONDS", "900") or "900")
VERIFIED_PURCHASES_PRIVACY_THRESHOLD: int = int(os.getenv("VERIFIED_PURCHASES_PRIVACY_THRESHOLD", "5") or "5")
ENABLE_DEMO_CONTROLS: bool = os.getenv("ENABLE_DEMO_CONTROLS", "false").strip().lower() == "true"
_INITIAL_ENABLE_DEMO_CONTROLS: bool = ENABLE_DEMO_CONTROLS


def is_demo_controls_enabled() -> bool:
    """Return True only when ENABLE_DEMO_CONTROLS is explicitly enabled via config or env."""
    mod = sys.modules[__name__]
    cur_val = bool(getattr(mod, "ENABLE_DEMO_CONTROLS", False))
    if cur_val != _INITIAL_ENABLE_DEMO_CONTROLS:
        return cur_val
    raw = os.getenv("ENABLE_DEMO_CONTROLS")
    if raw is not None and raw.strip():
        return raw.strip().lower() == "true"
    return cur_val


def get_frontend_base_url() -> str:
    """Resolve the deployed frontend base URL from FRONTEND_BASE_URL (or FRONTEND_URL) without localhost fallback."""
    url = (
        os.getenv("FRONTEND_BASE_URL")
        or os.getenv("FRONTEND_URL")
        or "https://farm-advisor-2ni.pages.dev"
    )
    return url.strip().rstrip("/")


def _effective_env_name() -> str:
    mod = sys.modules[__name__]
    cur_env = (getattr(mod, "ENV", "") or "").strip().lower()
    cur_app_env = (getattr(mod, "APP_ENV", "") or "").strip().lower()
    if cur_env != _INITIAL_ENV:
        return cur_env
    if cur_app_env != _INITIAL_ENV:
        return cur_app_env
    raw = os.getenv("ENV")
    if raw is None or not raw.strip():
        raw = os.getenv("APP_ENV")
    if raw is not None and raw.strip():
        return raw.strip().lower()
    return cur_env or "development"


def _effective_debug() -> bool:
    mod = sys.modules[__name__]
    cur_debug = bool(getattr(mod, "DEBUG", False))
    if cur_debug != _INITIAL_DEBUG:
        return cur_debug
    raw_debug = os.getenv("DEBUG")
    if raw_debug is not None and raw_debug.strip():
        return raw_debug.strip().lower() in ("1", "true", "yes", "on")
    return cur_debug


def is_production_env() -> bool:
    return _effective_env_name() in _PROD_ENV_NAMES


def is_local_dev_env() -> bool:
    env_name = _effective_env_name()
    if env_name in _PROD_ENV_NAMES or env_name in ("staging", "stage", "uat"):
        return False
    raw_debug = os.getenv("DEBUG")
    if raw_debug is not None and raw_debug.strip() and not _effective_debug():
        return False
    mod = sys.modules[__name__]
    if getattr(mod, "DEBUG", _INITIAL_DEBUG) is False and _INITIAL_DEBUG is True:
        return False
    return env_name in _LOCAL_DEV_ENV_NAMES or _effective_debug()


def validate_security_config() -> None:
    """Fail fast in production mode if JWT_SECRET or AMCS_API_KEY is missing or uses an insecure default."""
    if not is_production_env():
        return

    mod = sys.modules[__name__]
    cur_jwt = (getattr(mod, "JWT_SECRET", "") or "").strip()
    if cur_jwt == _INITIAL_JWT_SECRET:
        env_jwt = (os.getenv("JWT_SECRET") or "").strip()
        jwt_val = env_jwt
    else:
        jwt_val = cur_jwt

    if not jwt_val or jwt_val in _INSECURE_JWT_SECRETS or len(jwt_val) < 16:
        raise RuntimeError(
            "JWT_SECRET must be explicitly configured with a strong, non-fallback value (>= 16 chars) in production mode."
        )

    cur_amcs = (getattr(mod, "AMCS_API_KEY", "") or "").strip()
    if cur_amcs == _INITIAL_AMCS_API_KEY:
        env_amcs = (os.getenv("AMCS_API_KEY") or "").strip()
        amcs_val = env_amcs
    else:
        amcs_val = cur_amcs

    if not amcs_val or amcs_val in _INSECURE_AMCS_KEYS or len(amcs_val) < 12:
        raise RuntimeError(
            "AMCS_API_KEY must be explicitly configured with a strong, non-fallback value (>= 12 chars) in production mode."
        )


validate_security_config()


def has_gemini() -> bool:
    return bool(GEMINI_API_KEY)


def has_sarvam() -> bool:
    return bool(SARVAM_API_KEY)


def has_sarvam_tts() -> bool:
    return bool(SARVAM_API_KEY and ENABLE_SARVAM_TTS)


def has_data_gov() -> bool:
    return bool(DATA_GOV_API_KEY)


def has_whatsapp() -> bool:
    return bool(WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID)


def api_status_pill() -> dict:
    """Return a summary dict the frontend can render as status pills."""
    return {
        "gemini": "live" if has_gemini() else "demo",
        "sarvam": "live" if has_sarvam() else "demo",
        "data_gov": "live" if has_data_gov() else "demo",
    }
