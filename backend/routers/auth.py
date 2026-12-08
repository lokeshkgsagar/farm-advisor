"""
Role-Based Authentication, OTP Dispatch, Registration & JWT RBAC Router.
Supports 4 commercial roles + dedicated admin governance role:
  - farmer
  - amcs_operator
  - agri_shop
  - service_provider
  - admin
"""
import base64
from datetime import datetime, timedelta
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import config
from database import get_db, hash_pin_salted, utc_now
import models

logger = logging.getLogger("auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

PUBLIC_ROLES = ("farmer", "amcs_operator", "agri_shop", "service_provider")
VALID_ROLES = (*PUBLIC_ROLES, "admin")

ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "farmer": [
        "view:advisory",
        "view:markets",
        "view:weather",
        "view:news",
        "view:dairy_passbook",
        "view:finances",
        "view:schemes",
        "view:help_contacts",
        "view:livestock_pets",
    ],
    "amcs_operator": [
        "view:amcs_portal",
        "write:amcs_sync",
        "write:dairy_members",
        "write:milk_yield_certificates",
        "view:security_alerts",
        "view:sms_logs",
    ],
    "agri_shop": [
        "view:agri_shop_portal",
        "write:business_ledger",
        "view:success_rates",
    ],
    "service_provider": [
        "view:service_provider_portal",
        "write:business_ledger",
        "view:success_rates",
    ],
    "admin": [
        "view:admin_portal",
        "view:advisory",
        "view:markets",
        "view:weather",
        "view:news",
        "view:dairy_passbook",
        "view:finances",
        "view:schemes",
        "view:help_contacts",
        "view:livestock_pets",
        "view:amcs_portal",
        "view:agri_shop_portal",
        "view:service_provider_portal",
        "view:security_alerts",
        "view:sms_logs",
        "view:audit_logs",
    ],
}

_bearer_scheme = HTTPBearer(auto_error=False)

# Thread-safe in-memory rate limiter / attempt lockout stores
_RATE_LIMIT_LOCK = threading.Lock()
_OTP_REQUEST_TIMESTAMPS: Dict[Tuple[str, str], List[float]] = {}
_LOGIN_FAILURE_TIMESTAMPS: Dict[Tuple[str, str], List[float]] = {}
_LOGIN_LOCKED_UNTIL: Dict[Tuple[str, str], float] = {}


def reset_rate_limits() -> None:
    """Clear OTP rate-limit and login lockout state (primarily for tests)."""
    with _RATE_LIMIT_LOCK:
        _OTP_REQUEST_TIMESTAMPS.clear()
        _LOGIN_FAILURE_TIMESTAMPS.clear()
        _LOGIN_LOCKED_UNTIL.clear()


def _check_and_record_otp_rate_limit(role: str, phone_number: str) -> None:
    max_reqs = max(1, int(getattr(config, "OTP_RATE_LIMIT_MAX", 5)))
    window_sec = max(1, int(getattr(config, "OTP_RATE_LIMIT_WINDOW_SECONDS", 900)))
    key = (role, phone_number)
    now = time.monotonic()
    cutoff = now - window_sec
    with _RATE_LIMIT_LOCK:
        recent = [ts for ts in _OTP_REQUEST_TIMESTAMPS.get(key, []) if ts > cutoff]
        if len(recent) >= max_reqs:
            retry_after = max(1, int(recent[0] + window_sec - now))
            _OTP_REQUEST_TIMESTAMPS[key] = recent
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many OTP requests. Please wait {retry_after} seconds before requesting another OTP.",
                headers={"Retry-After": str(retry_after)},
            )
        recent.append(now)
        _OTP_REQUEST_TIMESTAMPS[key] = recent


def _ensure_not_locked_out(role: str, identifier: str) -> None:
    key = (role, identifier)
    now = time.monotonic()
    with _RATE_LIMIT_LOCK:
        locked_until = _LOGIN_LOCKED_UNTIL.get(key)
        if locked_until is not None:
            if now < locked_until:
                retry_after = max(1, int(locked_until - now))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many failed login attempts. Account locked for {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
            _LOGIN_LOCKED_UNTIL.pop(key, None)
            _LOGIN_FAILURE_TIMESTAMPS.pop(key, None)


def _record_login_failure(role: str, identifier: str) -> None:
    max_attempts = max(1, int(getattr(config, "PIN_MAX_FAILED_ATTEMPTS", 5)))
    lockout_sec = max(1, int(getattr(config, "PIN_LOCKOUT_SECONDS", 900)))
    key = (role, identifier)
    now = time.monotonic()
    cutoff = now - lockout_sec
    with _RATE_LIMIT_LOCK:
        recent = [ts for ts in _LOGIN_FAILURE_TIMESTAMPS.get(key, []) if ts > cutoff]
        recent.append(now)
        _LOGIN_FAILURE_TIMESTAMPS[key] = recent
        if len(recent) >= max_attempts:
            _LOGIN_LOCKED_UNTIL[key] = now + lockout_sec
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many failed login attempts. Account locked for {lockout_sec} seconds.",
                headers={"Retry-After": str(lockout_sec)},
            )


def _clear_login_failures(role: str, identifier: str) -> None:
    key = (role, identifier)
    with _RATE_LIMIT_LOCK:
        _LOGIN_FAILURE_TIMESTAMPS.pop(key, None)
        _LOGIN_LOCKED_UNTIL.pop(key, None)


# ============================================================================
# PHONE, PIN HASHING & HS256 JWT HELPERS
# ============================================================================

def normalize_phone_number(phone: Optional[str]) -> str:
    """Normalize Indian mobile numbers into +91XXXXXXXXXX format."""
    raw = (phone or "").strip()
    if not raw:
        return ""
    compact = re.sub(r"[\s\-()]+", "", raw)
    digits = compact.lstrip("+")
    if len(digits) == 10 and digits.isdigit():
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91") and digits.isdigit():
        return f"+{digits}"
    if compact.startswith("+"):
        return compact
    return compact


def mask_phone_number(phone: str) -> str:
    """Mask phone number for API display (e.g. +91******1223)."""
    cleaned = (phone or "").strip()
    if len(cleaned) <= 4:
        return "****"
    prefix = cleaned[:3] if cleaned.startswith("+") else cleaned[:2]
    suffix = cleaned[-4:]
    stars = "*" * max(4, len(cleaned) - len(prefix) - len(suffix))
    return f"{prefix}{stars}{suffix}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Verify a 4-digit PIN against salted SHA-256 hash (`salt$digest`)."""
    if not pin or not stored_hash or "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    actual = hash_pin_salted(pin, salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected_digest)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(user: models.User, expires_hours: Optional[int] = None) -> str:
    """Create a standard RFC 7519 HS256 JWT signed with JWT_SECRET."""
    now = int(time.time())
    ttl_hours = expires_hours if expires_hours is not None else config.JWT_EXPIRE_HOURS
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user.id),
        "user_id": user.id,
        "role": user.role,
        "full_name": user.full_name,
        "phone_number": user.phone_number,
        "linked_entity_id": user.linked_entity_id,
        "iat": now,
        "exp": now + int(ttl_hours * 3600),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 JWT signature and expiration; return decoded payload."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token encoding",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if header.get("alg") != "HS256" or not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signature",
            headers={"WWW-Authenticate": "Bearer"},
        )

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() > float(exp):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def _is_monthly_pass_active(user: models.User) -> bool:
    if getattr(user, "subscription_plan", "free") != "monthly_pass":
        return False
    exp = getattr(user, "subscription_expires_at", None)
    if exp is None:
        return False
    now_naive = utc_now().replace(tzinfo=None)
    exp_naive = exp.replace(tzinfo=None) if getattr(exp, "tzinfo", None) is not None else exp
    return exp_naive > now_naive


def serialize_user(user: models.User) -> Dict[str, Any]:
    is_monthly_pass = _is_monthly_pass_active(user)
    return {
        "id": user.id,
        "role": user.role,
        "full_name": user.full_name,
        "phone_number": user.phone_number,
        "masked_phone": mask_phone_number(user.phone_number),
        "village_or_city": user.village_or_city,
        "linked_entity_id": user.linked_entity_id,
        "business_or_license_info": user.business_or_license_info,
        "is_verified": bool(user.is_verified),
        "subscription_plan": getattr(user, "subscription_plan", "free") or "free",
        "subscription_expires_at": (
            user.subscription_expires_at.isoformat()
            if getattr(user, "subscription_expires_at", None)
            else None
        ),
        "is_monthly_pass": is_monthly_pass,
        "permissions": ROLE_PERMISSIONS.get(user.role, []),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


# ============================================================================
# FASTAPI RBAC DEPENDENCIES
# ============================================================================

def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Validate Bearer JWT and return the authenticated user profile dict."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("user_id") or payload.get("sub")
    role = payload.get("role")
    try:
        uid_int = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user claim in token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(models.User).filter(models.User.id == uid_int).first()
    if not user or (role and user.role != role):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return serialize_user(user)


def get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[Dict[str, Any]]:
    """Return the authenticated user profile if a valid Bearer JWT is supplied, else None."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
    except HTTPException:
        return None
    user_id = payload.get("user_id") or payload.get("sub")
    role = payload.get("role")
    try:
        uid_int = int(user_id)
    except (TypeError, ValueError):
        return None
    user = db.query(models.User).filter(models.User.id == uid_int).first()
    if not user or (role and user.role != role):
        return None
    return serialize_user(user)


def require_role(*allowed_roles: str) -> Callable[..., Dict[str, Any]]:
    """Return a FastAPI dependency restricting access to the specified roles."""
    allowed = set(allowed_roles)

    def _checker(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if current_user.get("role") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied for role '{current_user.get('role')}'. "
                    f"Required role: {', '.join(sorted(allowed))}."
                ),
            )
        return current_user

    return _checker


def require_amcs_operator_or_api_key(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    x_amcs_api_key: Optional[str] = Header(None, alias="X-AMCS-API-Key"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Allow authenticated `amcs_operator` JWT tokens, OR an internal/local AMCS bridge
    sending a valid `X-AMCS-API-Key` header.
    """
    if x_amcs_api_key is not None:
        provided = x_amcs_api_key.strip()
        if provided and hmac.compare_digest(provided, config.AMCS_API_KEY):
            return {
                "id": 0,
                "role": "amcs_operator",
                "full_name": "AMCS Local Bridge",
                "linked_entity_id": "DCS-KA-101",
                "auth_type": "api_key",
                "permissions": ROLE_PERMISSIONS["amcs_operator"],
            }
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-AMCS-API-Key header",
        )

    current_user = get_current_user(credentials=credentials, db=db)
    if current_user.get("role") != "amcs_operator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only authenticated Milk Collection Center (amcs_operator) accounts can perform this action.",
        )
    return current_user


# ============================================================================
# REQUEST SCHEMAS
# ============================================================================

def _validate_role(value: str, *, allow_admin: bool = True) -> str:
    cleaned = (value or "").strip().lower()
    allowed = VALID_ROLES if allow_admin else PUBLIC_ROLES
    if cleaned not in allowed:
        raise ValueError(f"role must be one of: {', '.join(allowed)}")
    return cleaned


class RequestOtpPayload(BaseModel):
    role: str
    phone_number: str

    @field_validator("role")
    @classmethod
    def check_role(cls, v: str) -> str:
        return _validate_role(v, allow_admin=False)

    @field_validator("phone_number")
    @classmethod
    def check_phone(cls, v: str) -> str:
        norm = normalize_phone_number(v)
        if len(re.sub(r"\D", "", norm)) < 8:
            raise ValueError("Please enter a valid mobile number")
        return norm


class LoginPayload(BaseModel):
    role: str
    phone_number: Optional[str] = Field(None, description="Mobile number, linked entity ID (e.g. DCS-101), or Admin ID/Email")
    identifier: Optional[str] = Field(None, description="Alias for phone_number (Admin ID, phone, or email)")
    pin: Optional[str] = None
    otp_code: Optional[str] = None
    society_code: Optional[str] = None

    @field_validator("role")
    @classmethod
    def check_role(cls, v: str) -> str:
        return _validate_role(v, allow_admin=True)


class RegisterPayload(BaseModel):
    role: str
    full_name: str = Field(..., min_length=2, max_length=150)
    phone_number: str
    pin: str = Field(..., min_length=4, max_length=4)
    village_or_city: str = Field(..., min_length=2, max_length=150)
    society_code: Optional[str] = None
    shop_license: Optional[str] = None
    service_category: Optional[str] = None
    business_or_license_info: Optional[str] = None
    cattle_count: Optional[int] = 1
    bank_name: Optional[str] = None
    bank_account_number: Optional[str] = None

    @field_validator("role")
    @classmethod
    def check_role(cls, v: str) -> str:
        return _validate_role(v, allow_admin=False)

    @field_validator("pin")
    @classmethod
    def check_pin(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not re.fullmatch(r"\d{4}", cleaned):
            raise ValueError("PIN must be exactly 4 digits")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def check_phone(cls, v: str) -> str:
        norm = normalize_phone_number(v)
        if len(re.sub(r"\D", "", norm)) < 8:
            raise ValueError("Please enter a valid mobile number")
        return norm


# ============================================================================
# ENTITY ID GENERATORS
# ============================================================================

def _generate_next_farmer_entity_id(db: Session) -> str:
    existing_rows = db.query(models.DairyMember.farmer_id).all()
    existing_users = (
        db.query(models.User.linked_entity_id)
        .filter(models.User.role == "farmer")
        .all()
    )
    existing_upper = {
        (row[0] or "").strip().upper()
        for row in (*existing_rows, *existing_users)
        if row[0] and row[0].strip()
    }
    numeric_suffixes: List[int] = []
    for fid in existing_upper:
        m = re.match(r"^DCS-(\d+)$", fid)
        if m:
            numeric_suffixes.append(int(m.group(1)))
    next_num = max(numeric_suffixes, default=100) + 1
    while f"DCS-{next_num}" in existing_upper:
        next_num += 1
    return f"DCS-{next_num}"


def _generate_next_prefixed_id(db: Session, role: str, prefix: str, start_num: int = 1, width: int = 2) -> str:
    rows = (
        db.query(models.User.linked_entity_id)
        .filter(models.User.role == role)
        .all()
    )
    existing_upper = {
        (row[0] or "").strip().upper()
        for row in rows
        if row[0] and row[0].strip()
    }
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    nums: List[int] = []
    for item in existing_upper:
        m = pattern.match(item)
        if m:
            nums.append(int(m.group(1)))
    next_num = max(nums, default=start_num - 1) + 1
    while f"{prefix}{next_num:0{width}d}" in existing_upper:
        next_num += 1
    return f"{prefix}{next_num:0{width}d}"


# ============================================================================
# AUTH ENDPOINTS
# ============================================================================

@router.post("/request-otp")
def request_otp(payload: RequestOtpPayload, db: Session = Depends(get_db)):
    """
    Generate a 6-digit OTP in `auth_otps` and dispatch via existing SMS service if available.
    If local SMS gateway is offline or unconfigured, log clearly and allow server-verified
    OTP fallback without crashing.
    """
    _check_and_record_otp_rate_limit(payload.role, payload.phone_number)

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = utc_now() + timedelta(minutes=5)

    otp_row = models.AuthOtp(
        phone_number=payload.phone_number,
        role=payload.role,
        otp_code=otp_code,
        expires_at=expires_at,
        verified=False,
    )
    db.add(otp_row)
    db.commit()
    db.refresh(otp_row)

    role_labels = {
        "farmer": "Farmer",
        "amcs_operator": "Milk Center",
        "agri_shop": "Agri-Shop",
        "service_provider": "Service Pro",
    }
    sms_text = (
        f"Farm Advisor OTP ({role_labels.get(payload.role, payload.role)}): "
        f"{otp_code}. Valid 5 mins. Do not share."
    )

    delivery_channel = "local_outbox"
    sms_status = "local_outbox"
    try:
        from routers.dairy import send_daily_milk_sms
        sms_res = send_daily_milk_sms(
            phone_number=payload.phone_number,
            message_text=sms_text,
            db=db,
        )
        delivery_channel = sms_res.get("provider") or "local_outbox"
        sms_status = sms_res.get("status") or "local_outbox"
    except Exception as exc:
        logger.warning("[Auth OTP] SMS dispatch fallback for %s (%s): %s", mask_phone_number(payload.phone_number), payload.role, exc)
        delivery_channel = "server_otp_fallback"
        sms_status = "sms_gateway_offline_fallback"

    is_local_dev = config.is_local_dev_env()
    is_offline_or_local_channel = delivery_channel in ("local_outbox", "server_otp_fallback") or str(sms_status).startswith("failed")
    if is_local_dev and is_offline_or_local_channel:
        logger.info(
            "[Auth OTP Local Preview] role=%s phone=%s otp=%s channel=%s status=%s",
            payload.role,
            mask_phone_number(payload.phone_number),
            otp_code,
            delivery_channel,
            sms_status,
        )

    response: Dict[str, Any] = {
        "status": "otp_sent",
        "masked_phone": mask_phone_number(payload.phone_number),
        "delivery_channel": delivery_channel,
        "sms_status": sms_status,
        "expires_in_seconds": 300,
    }
    # Provide preview OTP ONLY in local/dev environments when running in offline/local fallback mode
    if is_local_dev and is_offline_or_local_channel:
        response["local_preview_otp"] = otp_code
    return response


@router.post("/login")
def login_user(payload: LoginPayload, db: Session = Depends(get_db)):
    """
    Authenticate via (role, phone_number/entity_id, pin) OR (role, phone_number/entity_id, otp_code).
    For `amcs_operator`, validates `society_code` when supplied.
    For `admin`, matches Admin ID, email, or phone number and verifies the configured Security PIN/Password.
    """
    raw_identifier = (payload.phone_number or payload.identifier or "").strip()
    if not raw_identifier:
        raise HTTPException(status_code=422, detail="Phone number, Member/Entity ID, or Admin ID is required")

    norm_phone = normalize_phone_number(raw_identifier)
    upper_id = raw_identifier.upper()
    lower_id = raw_identifier.lower()

    filters = [
        models.User.phone_number == norm_phone,
        models.User.phone_number == raw_identifier,
        func.upper(models.User.linked_entity_id) == upper_id,
    ]
    if payload.role == "admin":
        filters.append(func.lower(models.User.business_or_license_info) == lower_id)

    user = (
        db.query(models.User)
        .filter(
            models.User.role == payload.role,
            or_(*filters),
        )
        .first()
    )
    if not user:
        if payload.role == "admin":
            _ensure_not_locked_out("admin", upper_id)
            _record_login_failure("admin", upper_id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Admin credentials. Please check your Admin ID/email/phone and Security PIN.",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No {payload.role.replace('_', ' ')} account found for '{raw_identifier}'. Please register first.",
        )

    lock_identifier = user.phone_number or upper_id
    _ensure_not_locked_out(payload.role, lock_identifier)

    # Optional society code check for AMCS operators
    if payload.role == "amcs_operator" and payload.society_code and payload.society_code.strip():
        expected_soc = (user.linked_entity_id or "").strip().upper()
        if expected_soc and payload.society_code.strip().upper() != expected_soc:
            _record_login_failure(payload.role, lock_identifier)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Society Code mismatch for operator {user.full_name}.",
            )

    pin_val = (payload.pin or "").strip()
    otp_val = (payload.otp_code or "").strip()

    if payload.role == "admin" and not pin_val:
        raise HTTPException(
            status_code=422,
            detail="Security PIN / Password is required for Admin authentication.",
        )

    if not pin_val and not otp_val:
        raise HTTPException(
            status_code=422,
            detail="Provide either a 4-digit PIN or a 6-digit OTP code to sign in.",
        )

    if pin_val:
        if not verify_pin(pin_val, user.pin_hash):
            _record_login_failure(payload.role, lock_identifier)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Security PIN. Please try again." if payload.role == "admin" else "Invalid 4-digit PIN. Please try again.",
            )
    else:
        otp_row = (
            db.query(models.AuthOtp)
            .filter(
                models.AuthOtp.role == payload.role,
                models.AuthOtp.phone_number == user.phone_number,
                models.AuthOtp.otp_code == otp_val,
                models.AuthOtp.verified == False,
            )
            .order_by(models.AuthOtp.id.desc())
            .first()
        )
        if not otp_row:
            _record_login_failure(payload.role, lock_identifier)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid OTP code. Please request a fresh OTP.",
            )
        if otp_row.expires_at and otp_row.expires_at < utc_now():
            _record_login_failure(payload.role, lock_identifier)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OTP code has expired. Please request a new OTP.",
            )
        otp_row.verified = True
        db.commit()

    _clear_login_failures(payload.role, lock_identifier)
    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
        "user": serialize_user(user),
    }


@router.post("/register", status_code=201)
def register_user(payload: RegisterPayload, db: Session = Depends(get_db)):
    """
    Register a new user in any of the 4 roles, auto-linking or generating `linked_entity_id`
    and creating a `dairy_members` record automatically for new farmers.
    """
    existing = (
        db.query(models.User)
        .filter(
            models.User.role == payload.role,
            models.User.phone_number == payload.phone_number,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this mobile number already exists for this role. Please sign in instead.",
        )

    full_name = payload.full_name.strip()
    village = payload.village_or_city.strip()
    linked_entity_id: Optional[str] = None
    biz_info: Optional[str] = (payload.business_or_license_info or "").strip() or None

    if payload.role == "farmer":
        # Reuse existing dairy member if phone matches, else auto-create DCS-NNN record
        existing_member = (
            db.query(models.DairyMember)
            .filter(models.DairyMember.phone_number == payload.phone_number)
            .first()
        )
        if existing_member:
            linked_entity_id = existing_member.farmer_id
            if not existing_member.village:
                existing_member.village = village
        else:
            linked_entity_id = _generate_next_farmer_entity_id(db)
            acct_digits = "".join(ch for ch in (payload.bank_account_number or "") if ch.isdigit())
            last3 = acct_digits[-3:] if len(acct_digits) >= 3 else None
            new_member = models.DairyMember(
                farmer_id=linked_entity_id,
                user_id=f"user_{payload.phone_number}",
                name=full_name,
                phone_number=payload.phone_number,
                village=village,
                cattle_count=max(1, int(payload.cattle_count or 1)),
                bank_name=(payload.bank_name or "").strip() or None,
                bank_account_last3=last3,
            )
            db.add(new_member)
        if payload.society_code and payload.society_code.strip():
            biz_info = f"Society: {payload.society_code.strip().upper()}"

    elif payload.role == "amcs_operator":
        soc = (payload.society_code or "").strip().upper()
        linked_entity_id = soc or _generate_next_prefixed_id(db, "amcs_operator", "DCS-KA-", start_num=101, width=3)
        biz_info = biz_info or "AMCS Secretary & Quality Officer"

    elif payload.role == "agri_shop":
        linked_entity_id = _generate_next_prefixed_id(db, "agri_shop", "SHOP-KA-", start_num=1, width=2)
        biz_info = (payload.shop_license or "").strip() or biz_info or f"LIC-{linked_entity_id}"

    elif payload.role == "service_provider":
        linked_entity_id = _generate_next_prefixed_id(db, "service_provider", "SRV-KA-", start_num=1, width=2)
        biz_info = (payload.service_category or "").strip() or biz_info or "Field Service Specialist"

    user = models.User(
        role=payload.role,
        full_name=full_name,
        phone_number=payload.phone_number,
        pin_hash=hash_pin_salted(payload.pin),
        village_or_city=village,
        linked_entity_id=linked_entity_id,
        business_or_license_info=biz_info,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
        "user": serialize_user(user),
    }


@router.get("/me")
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Validate Bearer token and return authenticated user profile & permissions."""
    return {
        "authenticated": True,
        "user": current_user,
        "permissions": ROLE_PERMISSIONS.get(current_user["role"], []),
    }
