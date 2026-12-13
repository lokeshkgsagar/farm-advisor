"""
WhatsApp Government Scheme & Subsidy Alert Dispatcher Router.
- Uses DB-backed daily deduplication (DailyAlertDispatchLog + WhatsAppUserSession.last_scheme_alert_date)
  keyed by Asia/Kolkata (IST) date so repeated cron triggers or restarts never send duplicate alerts.
- Localizes government scheme, subsidy, and deadline alert messages strictly into the farmer's selected language script.
- Synthesizes edge-tts voice notes via prepare_text_for_tts() and sends audio alongside text within 24h CSW.
- Exposes secured POST /api/alerts/dispatch-daily (X-Cron-Secret) returning a compact <2KB summary payload.
"""
import asyncio
import base64
import hmac
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import config
import database
from database import get_db
import language_config
import market_i18n
import models
import scheme_service
import whatsapp_bot
from routers import schemes as schemes_router
from routers import voice
from services import agmarknet

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

logger = logging.getLogger("alerts")
logger.disabled = False
logger.propagate = True
router = APIRouter(prefix="/api/alerts", tags=["alerts"])

GRAPH_API_VERSION = "v26.0"
# Kept for backwards compatibility with existing test monkeypatches; no longer relied upon for deduplication.
_LAST_DAILY_CHECK_DATE: Optional[str] = None


class DispatchAlertsRequest(BaseModel):
    target_date: Optional[str] = None  # YYYY-MM-DD, defaults to today in IST
    farmer_id: Optional[str] = None
    dry_run: bool = False
    force_resend: bool = False


def get_current_ist_date(now_override: Optional[datetime] = None) -> date:
    """Return the current calendar date in Asia/Kolkata (IST)."""
    if now_override is not None:
        dt = now_override if now_override.tzinfo is not None else now_override.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_TZ).date()
    return datetime.now(IST_TZ).date()


def _to_naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize aware/naive datetime to naive UTC for safe comparison."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _qualifying_scheme_reason_code(scheme: models.Notification, ref_date: date) -> Optional[Tuple[str, int]]:
    """
    Return (reason_code, days_left) if scheme opens today or closes within 5 days, else None.
    reason_code is one of: 'opening_today', 'closing_today', 'closing_soon'.
    """
    today_str = ref_date.isoformat()
    start_str = (scheme.application_start_date or "").strip()[:10]
    end_str = (scheme.application_end_date or "").strip()[:10]

    if start_str and start_str == today_str:
        return "opening_today", 0

    if end_str:
        try:
            end_dt = date.fromisoformat(end_str)
            days_left = (end_dt - ref_date).days
            if 0 <= days_left <= 5:
                if days_left == 0:
                    return "closing_today", 0
                return "closing_soon", days_left
        except ValueError:
            pass

    return None


def _qualifying_scheme_reason(scheme: models.Notification, ref_date: date) -> Optional[str]:
    """Return human-readable reason string if scheme opens today or closes within 5 days, else None."""
    res = _qualifying_scheme_reason_code(scheme, ref_date)
    if not res:
        return None
    code, days_left = res
    if code == "opening_today":
        return "Opening Today"
    if code == "closing_today":
        return "Closing Today"
    return f"Closing in {days_left} day(s)"


def _is_within_24h_window(
    farmer: Optional[models.UserLocation],
    wa_state: Optional[models.WhatsAppUserState],
    wa_session: Optional[models.WhatsAppUserSession],
    now: datetime,
    recent_inbound_at: Optional[datetime] = None,
) -> bool:
    """Return True if the farmer had any active WhatsApp interaction within the last 24 hours."""
    now_utc = _to_naive_utc(now) or database.utc_now()
    timestamps = [
        _to_naive_utc(ts)
        for ts in (
            farmer.updated_at if farmer else None,
            wa_state.updated_at if wa_state else None,
            wa_session.updated_at if wa_session else None,
            recent_inbound_at,
        )
        if ts is not None
    ]
    if not timestamps:
        return False
    last_seen = max(timestamps)
    return (now_utc - last_seen) <= timedelta(hours=24)


# ─────────────────────── LOCALIZATION TABLES & HELPERS ───────────────────────

_LOCALIZED_SCHEME_TITLES: Dict[str, Dict[str, str]] = {
    "central-pmfby": {
        "kn": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆ ಬೆಳೆ ವಿಮೆ",
        "hi": "प्रधानमंत्री फसल बीमा योजना",
        "te": "ప్రధాన మంత్రి ఫసల్ బీమా యోజన",
        "ta": "பிரதமர் பயிர் காப்பீட்டுத் திட்டம்",
        "mr": "प्रधानमंत्री पीक विमा योजना",
    },
    "ka-parihara": {
        "kn": "ಕರ್ನಾಟಕ ಪರಿಹಾರ ಬರ ಮತ್ತು ಪ್ರವಾಹ ಬೆಳೆ ನಷ್ಟ ಪರಿಹಾರ",
        "hi": "कर्नाटक परिहार सूखा एवं बाढ़ फसल राहत सहायता",
        "te": "కర్ణాటక పరిహార కరువు మరియు వరద పంట నష్ట పరిహారం",
        "ta": "கர்நாடக பரிகார வறட்சி மற்றும் வெள்ள நிவாரணம்",
        "mr": "कर्नाटक परिहार दुष्काळ व पूर पीक नुकसान मदत",
    },
    "central-pm-kisan": {
        "kn": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಕಿಸಾನ್ ಸಮ್ಮಾನ್ ನಿಧಿ ಯೋಜನೆ",
        "hi": "प्रधानमंत्री किसान सम्मान निधि योजना",
        "te": "ప్రధాన మంత్రి కిసాన్ సమ్మాన్ నిధి",
        "ta": "பிரதமர் கிசான் சம்மான் நிதி திட்டம்",
        "mr": "प्रधानमंत्री किसान सन्मान निधी योजना",
    },
    "ka-pm-kusum": {
        "kn": "ಕರ್ನಾಟಕ ಕುಸುಮ್ ಸೋಲಾರ್ ಕೃಷಿ ಪಂಪ್ ಸಹಾಯಧನ",
        "hi": "कर्नाटक कुसुम सौर कृषि पंप सब्सिडी",
        "te": "కర్ణాటక కుసుమ్ సౌర వ్యవసాయ పంపు సబ్సిడీ",
        "ta": "கர்நாடக குசும் சூரிய சக்தி பம்பு மானியம்",
        "mr": "कर्नाटक कुसुम सौर कृषी पंप अनुदान",
    },
    "ka-raitha-siri": {
        "kn": "ಕರ್ನಾಟಕ ರೈತ ಸಿರಿ ಸಿರಿಧಾನ್ಯ ಪ್ರೋತ್ಸಾಹಧನ",
        "hi": "कर्नाटक रैयत सिरी मोटा अनाज प्रोत्साहन योजना",
        "te": "కర్ణాటక రైత సిరి చిరుధాన్యాల ప్రోత్సాహకం",
        "ta": "கர்நாடக ரைத சிரி சிறுதானிய ஊக்கத்தொகை",
        "mr": "कर्नाटक रयत सिरी भरडधान्य प्रोत्साहन योजना",
    },
    "ka-ganga-kalyana": {
        "kn": "ಕರ್ನಾಟಕ ಗಂಗಾ ಕಲ್ಯಾಣ ಕೊಳವೆಬಾವಿ ಯೋಜನೆ",
        "hi": "कर्नाटक गंगा कल्याण बोरवेल सिंचाई योजना",
        "te": "కర్ణాటక గంగా కళ్యాణ్ బోరుబావి పథకం",
        "ta": "கர்நாடக கங்கா கல்யாண் ஆழ்துளைக் கிணறு திட்டம்",
        "mr": "कर्नाटक गंगा कल्याण बोअरवेल सिंचन योजना",
    },
    "central-icar-fellowship": {
        "kn": "ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರ ಯುವ ಕೃಷಿ ತರಬೇತಿ ಮತ್ತು ಶಿಷ್ಯವೇತನ",
        "hi": "कृषि विज्ञान केंद्र युवा कृषि प्रशिक्षण एवं छात्रवृत्ति",
        "te": "కృషి విజ్ఞాన కేంద్రం యువ వ్యవసాయ శిక్షణ మరియు ఉపకార వేతనం",
        "ta": "வேளாண் அறிவியல் மைய இளைஞர் வேளாண் பயிற்சி மற்றும் உதவித்தொகை",
        "mr": "कृषी विज्ञान केंद्र युवा कृषी प्रशिक्षण व शिष्यवृत्ती",
    },
    "central-pashu-aadhaar-renewal": {
        "kn": "ಪಶು ಆಧಾರ್ ಕಿವಿ ಓಲೆ ಮತ್ತು ಜಾನುವಾರು ವಿಮೆ ನವೀಕರಣ",
        "hi": "पशु आधार टैग एवं मवेशी बीमा नवीनीकरण",
        "te": "పశు ఆధార్ ట్యాగ్ మరియు పశువుల బీమా పునరుద్ధరణ",
        "ta": "பசு ஆதார் காது வில்லை மற்றும் கால்நடை காப்பீடு புதுப்பிப்பு",
        "mr": "पशु आधार टॅग आणि पशुधन विमा नूतनीकरण",
    },
    "ka-pmksy": {
        "kn": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಕೃಷಿ ಸಿಂಚಾಯಿ ಯೋಜನೆ ಹನಿ ನೀರಾವರಿ ಸಹಾಯಧನ",
        "hi": "प्रधानमंत्री कृषि सिंचाई योजना सूक्ष्म सिंचाई सब्सिडी",
        "te": "ప్రధాన మంత్రి కృషి సించాయి యోజన బిందు సేద్యం సబ్సిడీ",
        "ta": "பிரதமர் நுண்ணீர் பாசன மானியத் திட்டம்",
        "mr": "प्रधानमंत्री कृषी सिंचन योजना ठिबक सिंचन अनुदान",
    },
    "ka-krishi-bhagya": {
        "kn": "ಕರ್ನಾಟಕ ಕೃಷಿ ಭಾಗ್ಯ ಕೃಷಿ ಹೊಂಡ ಮತ್ತು ಪಂಪ್ ಸಹಾಯಧನ",
        "hi": "कर्नाटक कृषि भाग्य खेत तालाब एवं पंप सब्सिडी",
        "te": "కర్ణాటక కృషి భాగ్య పంట కుంట మరియు పంపు సబ్సిడీ",
        "ta": "கர்நாடக கிருஷி பாக்யா பண்ணைக் குட்டை மானியம்",
        "mr": "कर्नाटक कृषी भाग्य शेततळे व पंप अनुदान",
    },
    "central-smam": {
        "kn": "ಕೃಷಿ ಯಾಂತ್ರೀಕರಣ ಮತ್ತು ಕೃಷಿ ಯಂತ್ರಧಾರೆ ಸಬ್ಸಿಡಿ ಯೋಜನೆ",
        "hi": "कृषि मशीनीकरण एवं कृषि उपकरण सब्सिडी योजना",
        "te": "వ్యవసాయ యాంత్రీకరణ యంత్రాల సబ్సిడీ పథకం",
        "ta": "வேளாண் இயந்திரமயமாக்கல் மானியத் திட்டம்",
        "mr": "कृषी यांत्रिकीकरण व कृषी अवजारे अनुदान योजना",
    },
    "central-nlm-cattle-insurance": {
        "kn": "ರಾಷ್ಟ್ರೀಯ ಜಾನುವಾರು ಮಿಷನ್ ಹಸು ಮತ್ತು ಎಮ್ಮೆ ವಿಮಾ ಯೋಜನೆ",
        "hi": "राष्ट्रीय पशुधन मिशन गाय एवं भैंस बीमा योजना",
        "te": "జాతీయ పశుసంవర్ధక మిషన్ పశువుల బీమా పథకం",
        "ta": "தேசிய கால்நடை இயக்க கால்நடை காப்பீட்டுத் திட்டம்",
        "mr": "राष्ट्रीय पशुधन अभियान पशुधन विमा योजना",
    },
    "ka-kmf-cattle-yashaswini": {
        "kn": "ಕೆಎಂಎಫ್ ನಂದಿನಿ ಜಾನುವಾರು ವಿಮೆ ಮತ್ತು ಯಶಸ್ವಿನಿ ಯೋಜನೆ",
        "hi": "केएमएफ नंदिनी मवेशी बीमा एवं यशस्विनी योजना",
        "te": "కేఎంఎఫ్ నందిని పశువుల బీమా మరియు యశస్విని పథకం",
        "ta": "கேஎம்எப் நந்தினி கால்நடை காப்பீடு மற்றும் யசஸ்வினி திட்டம்",
        "mr": "केएमएफ नंदिनी पशुधन विमा व यशस्विनी योजना",
    },
}

_DOC_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    "aadhaar card": {
        "kn": "ಆಧಾರ್ ಕಾರ್ಡ್",
        "hi": "आधार कार्ड",
        "te": "ఆధార్ కార్డు",
        "ta": "ஆதார் அட்டை",
        "mr": "आधार कार्ड",
    },
    "bhoomi rtc / pahani": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ ಪಹಣಿ",
        "hi": "भूमि आरटीसी खतौनी",
        "te": "భూమి ఆర్‌టీసీ పహాణీ",
        "ta": "பூமி நிலப் பட்டா",
        "mr": "भूमी सातबारा उतारा",
    },
    "bhoomi rtc / pahani or lease agreement": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ ಪಹಣಿ ಅಥವಾ ಗುತ್ತಿಗೆ ಒಪ್ಪಂದ",
        "hi": "भूमि आरटीसी या पट्टा अनुबंध",
        "te": "భూమి ఆర్‌టీసీ లేదా కౌలు ఒప్పందం",
        "ta": "நிலப் பட்டா அல்லது குத்தகை ஒப்பந்தம்",
        "mr": "सातबारा उतारा किंवा भाडेकरार",
    },
    "bhoomi rtc / lease agreement": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ ಅಥವಾ ಗುತ್ತಿಗೆ ಒಪ್ಪಂದ",
        "hi": "भूमि आरटीसी या पट्टा अनुबंध",
        "te": "భూమి ఆర్‌టీసీ లేదా కౌలు ఒప్పందం",
        "ta": "நிலப் பட்டா அல்லது குத்தகை ஒப்பந்தம்",
        "mr": "सातबारा उतारा किंवा भाडेकरार",
    },
    "bhoomi rtc / pahani (land ownership)": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ ಪಹಣಿ",
        "hi": "भूमि स्वामित्व दस्तावेज़",
        "te": "భూమి యాజమాన్య పత్రం",
        "ta": "நில உரிமை ஆவணம்",
        "mr": "सातबारा जमीन मालकी उतारा",
    },
    "digitally signed rtc": {
        "kn": "ಡಿಜಿಟಲ್ ಸಹಿ ಮಾಡಿದ ಪಹಣಿ",
        "hi": "डिजिटल हस्ताक्षरित भूमि रिकॉर्ड",
        "te": "డిజిటల్ సంతకం చేసిన పహాణీ",
        "ta": "டிஜிட்டல் கையொப்பமிட்ட பட்டா",
        "mr": "डिजिटल स्वाक्षरी केलेला सातबारा",
    },
    "fruits id": {
        "kn": "ಫ್ರೂಟ್ಸ್ ಗುರುತಿನ ಸಂಖ್ಯೆ",
        "hi": "किसान पंजीकरण आईडी",
        "te": "రైతు గుర్తింపు సంఖ్య",
        "ta": "விவசாயி அடையாள எண்",
        "mr": "शेतकरी ओळख क्रमांक",
    },
    "aadhaar-seeded bank passbook": {
        "kn": "ಆಧಾರ್ ಜೋಡಿಸಿದ ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್",
        "hi": "आधार लिंक बैंक पासबुक",
        "te": "ఆధార్ లింక్ బ్యాంకు పాస్‌బుక్",
        "ta": "ஆதார் இணைக்கப்பட்ட வங்கி கணக்குப் புத்தகம்",
        "mr": "आधार लिंक बँक पासबुक",
    },
    "bank passbook": {
        "kn": "ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್",
        "hi": "बैंक पासबुक",
        "te": "బ్యాంకు పాస్‌బుక్",
        "ta": "வங்கி கணக்குப் புத்தகம்",
        "mr": "बँक पासबुक",
    },
    "sowing certificate": {
        "kn": "ಬಿತ್ತನೆ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "बुवाई प्रमाणपत्र",
        "te": "విత్తన ధృవీకరణ పత్రం",
        "ta": "விதைப்பு சான்றிதழ்",
        "mr": "पेरणी प्रमाणपत्र",
    },
    "crop loss joint survey panchanama": {
        "kn": "ಬೆಳೆ ಹಾನಿ ಜಂಟಿ ಸಮೀಕ್ಷೆ ಪಂಚನಾಮೆ",
        "hi": "फसल नुकसान संयुक्त सर्वेक्षण पंचनामा",
        "te": "పంట నష్టం ఉమ్మడి సర్వే పంచనామా",
        "ta": "பயிர் சேத கூட்டு ஆய்வு அறிக்கை",
        "mr": "पीक नुकसान संयुक्त पाहणी पंचनामा",
    },
    "educational / kvk certificate": {
        "kn": "ಶೈಕ್ಷಣಿಕ ಅಥವಾ ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "शैक्षणिक या कृषि विज्ञान केंद्र प्रमाणपत्र",
        "te": "విద్యా లేదా కృషి విజ్ఞాన కేంద్ర ధృవీకరణ పత్రం",
        "ta": "கல்வி அல்லது வேளாண் அறிவியல் மைய சான்றிதழ்",
        "mr": "शैक्षणिक किंवा कृषी विज्ञान केंद्र प्रमाणपत्र",
    },
    "12-digit pashu aadhaar ear-tag id": {
        "kn": "12 ಅಂಕಿಗಳ ಪಶು ಆಧಾರ್ ಕಿವಿ ಓಲೆ ಸಂಖ್ಯೆ",
        "hi": "12 अंकों का पशु आधार टैग नंबर",
        "te": "12 అంకెల పశు ఆధార్ ట్యాగ్ సంఖ్య",
        "ta": "12 இலக்க பசு ஆதார் எண்",
        "mr": "12 अंकी पशु आधार टॅग क्रमांक",
    },
    "12-digit pashu aadhaar (bharat pashudhan tag)": {
        "kn": "12 ಅಂಕಿಗಳ ಪಶು ಆಧಾರ್ ಕಿವಿ ಓಲೆ",
        "hi": "12 अंकों का पशु आधार टैग",
        "te": "12 అంకెల పశు ఆధార్ ట్యాగ్",
        "ta": "12 இலக்க பசு ஆதார் வில்லை",
        "mr": "12 अंकी पशु आधार टॅग",
    },
    "previous cattle insurance policy": {
        "kn": "ಹಿಂದಿನ ಜಾನುವಾರು ವಿಮಾ ಪತ್ರ",
        "hi": "पिछली मवेशी बीमा पॉलिसी",
        "te": "మునుపటి పశువుల బీమా పత్రం",
        "ta": "முந்தைய கால்நடை காப்பீட்டு பத்திரம்",
        "mr": "मागील पशुधन विमा पॉलिसी",
    },
    "kmf / dcs farmer id": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಹಕಾರ ಸಂಘದ ಸದಸ್ಯತ್ವ ಸಂಖ್ಯೆ",
        "hi": "दुग्ध सहकारी समिति किसान आईडी",
        "te": "పాల సహకార సంఘం రైతు గుర్తింపు సంఖ్య",
        "ta": "பால் கூட்டுறவு சங்க உறுப்பினர் எண்",
        "mr": "दूध सहकारी संस्था शेतकरी ओळखपत्र",
    },
    "water source proof": {
        "kn": "ನೀರಿನ ಮೂಲದ ದೃಢೀಕರಣ ಪತ್ರ",
        "hi": "जल स्रोत प्रमाण पत्र",
        "te": "నీటి వనరు ధృవీకరణ పత్రం",
        "ta": "நீர் ஆதாரச் சான்றிதழ்",
        "mr": "पाण्याच्या स्रोताचा पुरावा",
    },
    "empaneled vendor quotation": {
        "kn": "ಅಧಿಕೃತ ಮಾರಾಟಗಾರರ ದರಪಟ್ಟಿ",
        "hi": "सूचीबद्ध विक्रेता कोटेशन",
        "te": "అధికృత విక్రేత ధర పట్టిక",
        "ta": "அங்கீகரிக்கப்பட்ட விற்பனையாளர் விலைப்பட்டியல்",
        "mr": "नोंदणीकृत विक्रेत्याचे कोटेशन",
    },
    "caste certificate (for 90% sc/st slab)": {
        "kn": "ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "जाति प्रमाण पत्र",
        "te": "కుల ధృవీకరణ పత్రం",
        "ta": "சாதிச் சான்றிதழ்",
        "mr": "जात प्रमाणपत्र",
    },
    "caste certificate (if sc/st)": {
        "kn": "ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "जाति प्रमाण पत्र",
        "te": "కుల ధృవీకరణ పత్రం",
        "ta": "சாதிச் சான்றிதழ்",
        "mr": "जात प्रमाणपत्र",
    },
    "sowing certificate (millet crop)": {
        "kn": "ಸಿರಿಧಾನ್ಯ ಬಿತ್ತನೆ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "मोटा अनाज बुवाई प्रमाण पत्र",
        "te": "చిరుధాన్యాల విత్తన ధృవీకరణ పత్రం",
        "ta": "சிறுதானிய விதைப்புச் சான்றிதழ்",
        "mr": "भरडधान्य पेरणी प्रमाणपत्र",
    },
    "small / marginal farmer certificate": {
        "kn": "ಸಣ್ಣ ಮತ್ತು ಅತಿ ಸಣ್ಣ ರೈತ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "लघु एवं सीमांत किसान प्रमाण पत्र",
        "te": "చిన్న మరియు సన్నకారు రైతు ధృవీకరణ పత్రం",
        "ta": "சிறு மற்றும் குறு விவசாயி சான்றிதழ்",
        "mr": "अल्प व अत्यल्प भूधारक शेतकरी प्रमाणपत्र",
    },
    "caste & income certificate": {
        "kn": "ಜಾತಿ ಮತ್ತು ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "जाति एवं आय प्रमाण पत्र",
        "te": "కుల మరియు ఆదాయ ధృవీకరణ పత్రం",
        "ta": "சாதி மற்றும் வருமானச் சான்றிதழ்",
        "mr": "जात व उत्पन्न प्रमाणपत्र",
    },
    "pm-kisan e-kyc receipt": {
        "kn": "ಪಿಎಂ ಕಿಸಾನ್ ಇಕೆವೈಸಿ ರಶೀದಿ",
        "hi": "पीएम किसान ई-केवाईसी रसीद",
        "te": "పీఎం కిసాన్ ఈ-కేవైసీ రసీదు",
        "ta": "பிஎம் கிசான் மின்-அடையாள ரசீது",
        "mr": "पीएम किसान ई-केवायसी पावती",
    },
    "veterinary health certificate": {
        "kn": "ಪಶು ವೈದ್ಯಕೀಯ ಆರೋಗ್ಯ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "पशु चिकित्सा स्वास्थ्य प्रमाण पत्र",
        "te": "పశు వైద్య ఆరోగ్య ధృవీకరణ పత్రం",
        "ta": "கால்நடை மருத்துவ ஆரோக்கியச் சான்றிதழ்",
        "mr": "पशुवैद्यकीय आरोग्य प्रमाणपत्र",
    },
    "dairy society member card (dcs id)": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಸದಸ್ಯತ್ವ ಕಾರ್ಡ್",
        "hi": "दुग्ध समिति सदस्य कार्ड",
        "te": "పాల సహకార సంఘం సభ్యత్వ కార్డు",
        "ta": "பால் கூட்டுறவு சங்க உறுப்பினர் அட்டை",
        "mr": "दूध सहकारी संस्था सभासद कार्ड",
    },
    "milk union passbook": {
        "kn": "ಹಾಲು ಒಕ್ಕೂಟದ ಪಾಸ್‌ಬುಕ್",
        "hi": "दुग्ध संघ पासबुक",
        "te": "పాల సమాఖ్య పాస్‌బుక్",
        "ta": "பால் கூட்டமைப்பு கணக்குப் புத்தகம்",
        "mr": "दूध संघ पासबुक",
    },
    "yashaswini enrollment form": {
        "kn": "ಯಶಸ್ವಿನಿ ನೋಂದಣಿ ಅರ್ಜಿ",
        "hi": "यशस्विनी नामांकन पत्र",
        "te": "యశస్విని నమోదు పత్రం",
        "ta": "யசஸ்வினி பதிவுப் படிவம்",
        "mr": "यशस्विनी नोंदणी अर्ज",
    },
    "vet vaccination / fmd certificate": {
        "kn": "ಜಾನುವಾರು ಲಸಿಕೆ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "पशु टीकाकरण प्रमाण पत्र",
        "te": "పశువుల టీకా ధృవీకరణ పత్రం",
        "ta": "கால்நடை தடுப்பூசிச் சான்றிதழ்",
        "mr": "पशुधन लसीकरण प्रमाणपत्र",
    },
    "rural residence proof": {
        "kn": "ಗ್ರಾಮೀಣ ವಾಸಸ್ಥಳ ದೃಢೀಕರಣ",
        "hi": "ग्रामीण निवास प्रमाण पत्र",
        "te": "గ్రామీణ నివాస ధృవీకరణ పత్రం",
        "ta": "கிராமப்புற இருப்பிடச் சான்றிதழ்",
        "mr": "ग्रामीण रहिवासी पुरावा",
    },
}

_SCHEME_ALERT_STRINGS: Dict[str, Dict[str, str]] = {
    "kn": {
        "header": "🔔 *ಸರ್ಕಾರಿ ಯೋಜನೆ ಎಚ್ಚರಿಕೆ*",
        "opening_today": "ಇಂದು ಅರ್ಜಿ ಪ್ರಾರಂಭ",
        "closing_today": "ಇಂದು ಅರ್ಜಿ ಸಲ್ಲಿಸಲು ಕೊನೆಯ ದಿನ",
        "closing_soon": "ಇನ್ನು {days} ದಿನಗಳಲ್ಲಿ ಕೊನೆಯ ದಿನ",
        "scheme_lbl": "ಯೋಜನೆ",
        "eligibility_lbl": "ಅರ್ಹತೆ",
        "benefit_lbl": "ಅಂದಾಜು ಲಾಭ",
        "deadline_lbl": "ಕೊನೆಯ ದಿನಾಂಕ",
        "pending_lbl": "ಬಾಕಿ ದಾಖಲೆಗಳು",
        "all_docs_ready": "ಎಲ್ಲಾ ಅಗತ್ಯ ದಾಖಲೆಗಳು ಸಿದ್ಧವಾಗಿವೆ",
        "steps_lbl": "ಅರ್ಜಿ ಸಲ್ಲಿಸುವ ವಿಧಾನ",
        "steps_default": "ಹತ್ತಿರದ ರೈತ ಸಂಪರ್ಕ ಕೇಂದ್ರ, ಗ್ರಾಮ ಒನ್ ಕೇಂದ್ರ ಅಥವಾ ಕೃಷಿ ಪೋರ್ಟಲ್ ಮೂಲಕ ಅಗತ್ಯ ದಾಖಲೆಗಳೊಂದಿಗೆ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ.",
        "elig_rtc": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ ಹೊಂದಿರುವ ಅರ್ಹ ರೈತರು",
        "elig_all": "ನೋಂದಾಯಿತ ಅರ್ಹ ರೈತರು ಮತ್ತು ಗುತ್ತಿಗೆ ಸಾಗುವಳಿದಾರರು",
        "benefit_portal": "ಅಧಿಕೃತ ಕೃಷಿ ಪೋರ್ಟಲ್ ವಿವರ ನೋಡಿ",
        "currency": "ರೂಪಾಯಿ",
        "hectare": "ಹೆಕ್ಟೇರ್",
        "per_year": "ವರ್ಷಕ್ಕೆ",
        "per_month": "ತಿಂಗಳಿಗೆ",
        "subsidy": "ಸಹಾಯಧನ",
        "up_to": "ಗರಿಷ್ಠ",
    },
    "hi": {
        "header": "🔔 *सरकारी योजना सूचना*",
        "opening_today": "आज आवेदन शुरू",
        "closing_today": "आवेदन का आज अंतिम दिन",
        "closing_soon": "{days} दिनों में अंतिम तिथि",
        "scheme_lbl": "योजना",
        "eligibility_lbl": "पात्रता",
        "benefit_lbl": "अनुमानित लाभ",
        "deadline_lbl": "अंतिम तिथि",
        "pending_lbl": "बाकी दस्तावेज़",
        "all_docs_ready": "सभी आवश्यक दस्तावेज़ तैयार हैं",
        "steps_lbl": "आवेदन करने की विधि",
        "steps_default": "नज़दीकी कृषि केंद्र, जन सेवा केंद्र या राज्य कृषि पोर्टल पर आवश्यक दस्तावेज़ों के साथ आवेदन करें।",
        "elig_rtc": "भूमि स्वामित्व वाले पात्र किसान",
        "elig_all": "सभी पंजीकृत पात्र किसान",
        "benefit_portal": "अधिकृत कृषि पोर्टल पर विवरण देखें",
        "currency": "रुपये",
        "hectare": "हेक्टेयर",
        "per_year": "प्रति वर्ष",
        "per_month": "प्रति माह",
        "subsidy": "सब्सिडी",
        "up_to": "अधिकतम",
    },
    "te": {
        "header": "🔔 *ప్రభుత్వ పథకం హెచ్చరిక*",
        "opening_today": "ఈరోజు దరఖాస్తు ప్రారంభం",
        "closing_today": "ఈరోజే చివరి తేదీ",
        "closing_soon": "మరో {days} రోజుల్లో చివరి తేదీ",
        "scheme_lbl": "పథకం",
        "eligibility_lbl": "అర్హత",
        "benefit_lbl": "అంచనా ప్రయోజనం",
        "deadline_lbl": "చివరి తేదీ",
        "pending_lbl": "మిగిలిన పత్రాలు",
        "all_docs_ready": "అన్ని పత్రాలు సిద్ధంగా ఉన్నాయి",
        "steps_lbl": "దరఖాస్తు విధానం",
        "steps_default": "సమీప రైతు సేవా కేంద్రం లేదా మీసేవా కేంద్రంలో అవసరమైన పత్రాలతో దరఖాస్తు చేయండి.",
        "elig_rtc": "భూమి పట్టా ఉన్న అర్హులైన రైతులు",
        "elig_all": "నమోదైన అర్హులైన రైతులు",
        "benefit_portal": "అధికారిక వ్యవసాయ పోర్టల్ లో చూడండి",
        "currency": "రూపాయలు",
        "hectare": "హెక్టారు",
        "per_year": "సంవత్సరానికి",
        "per_month": "నెలకు",
        "subsidy": "సబ్సిడీ",
        "up_to": "గరిష్టంగా",
    },
    "ta": {
        "header": "🔔 *அரசு திட்ட அறிவிப்பு*",
        "opening_today": "இன்று விண்ணப்பம் தொடக்கம்",
        "closing_today": "விண்ணப்பிக்க இன்றே கடைசி நாள்",
        "closing_soon": "இன்னும் {days} நாட்களில் கடைசி நாள்",
        "scheme_lbl": "திட்டம்",
        "eligibility_lbl": "தகுதி",
        "benefit_lbl": "எதிர்பார்க்கப்படும் பயன்",
        "deadline_lbl": "கடைசி தேதி",
        "pending_lbl": "நிலுவையில் உள்ள ஆவணங்கள்",
        "all_docs_ready": "தேவையான அனைத்து ஆவணங்களும் தயாராக உள்ளன",
        "steps_lbl": "விண்ணப்பிக்கும் முறை",
        "steps_default": "அருகிலுள்ள வேளாண் விரிவாக்க மையம் அல்லது பொது சேவை மையத்தில் ஆவணங்களுடன் விண்ணப்பிக்கவும்.",
        "elig_rtc": "நில உரிமை உள்ள தகுதியான விவசாயிகள்",
        "elig_all": "பதிவு செய்த தகுதியான விவசாயிகள்",
        "benefit_portal": "அரசு வேளாண் இணையதளத்தில் பார்க்கவும்",
        "currency": "ரூபாய்",
        "hectare": "ஹெக்டேர்",
        "per_year": "ஆண்டுக்கு",
        "per_month": "மாதத்திற்கு",
        "subsidy": "மானியம்",
        "up_to": "அதிகபட்சம்",
    },
    "mr": {
        "header": "🔔 *शासकीय योजना सूचना*",
        "opening_today": "आज अर्ज प्रक्रिया सुरू",
        "closing_today": "अर्ज करण्याची आज शेवटची तारीख",
        "closing_soon": "पुढील {days} दिवसांत अंतिम तारीख",
        "scheme_lbl": "योजना",
        "eligibility_lbl": "पात्रता",
        "benefit_lbl": "अंदाजे लाभ",
        "deadline_lbl": "शेवटची तारीख",
        "pending_lbl": "शिल्लक कागदपत्रे",
        "all_docs_ready": "सर्व आवश्यक कागदपत्रे तयार आहेत",
        "steps_lbl": "अर्ज करण्याची पद्धत",
        "steps_default": "जवळच्या कृषी सेवा केंद्रावर किंवा आपले सरकार सेवा केंद्रावर आवश्यक कागदपत्रांसह अर्ज करा.",
        "elig_rtc": "जमीन मालकी असलेले पात्र शेतकरी",
        "elig_all": "नोंदणीकृत पात्र शेतकरी",
        "benefit_portal": "अधिकृत कृषी पोर्टलवर तपशील पहा",
        "currency": "रुपये",
        "hectare": "हेक्टर",
        "per_year": "प्रति वर्ष",
        "per_month": "प्रति महिना",
        "subsidy": "अनुदान",
        "up_to": "कमाल",
    },
    "en": {
        "header": "🔔 *Scheme Alert*",
        "opening_today": "Opening Today",
        "closing_today": "Closing Today",
        "closing_soon": "Closing in {days} day(s)",
        "scheme_lbl": "Scheme",
        "eligibility_lbl": "Eligibility",
        "benefit_lbl": "Est. Benefit",
        "deadline_lbl": "Deadline",
        "pending_lbl": "Pending Docs",
        "all_docs_ready": "All documents ready!",
        "steps_lbl": "How to Apply",
        "steps_default": "Submit your application at the nearest Raitha Samparka Kendra / CSC or official agriculture portal with the listed documents.",
        "elig_rtc": "Eligible landowning RTC farmers",
        "elig_all": "All eligible registered farmers",
        "benefit_portal": "See official portal",
        "currency": "Rs.",
        "hectare": "ha",
        "per_year": "per year",
        "per_month": "per month",
        "subsidy": "subsidy",
        "up_to": "up to",
    },
}

_MONTH_NUM_TO_SHORT = {
    1: "jan", 2: "feb", 3: "mar", 4: "apr", 5: "may", 6: "jun",
    7: "jul", 8: "aug", 9: "sep", 10: "oct", 11: "nov", 12: "dec",
}


def _localize_iso_date(date_str: Optional[str], short_lang: str) -> str:
    """Format YYYY-MM-DD using target-script month name without hyphens."""
    raw = (date_str or "").strip()[:10]
    if not raw:
        return ""
    try:
        dt = date.fromisoformat(raw)
        if short_lang == "en":
            return dt.strftime("%d %b %Y")
        month_key = _MONTH_NUM_TO_SHORT.get(dt.month, "jan")
        month_label = market_i18n.MONTH_TRANSLATIONS.get(month_key, {}).get(short_lang)
        if month_label:
            return f"{dt.day} {month_label} {dt.year}"
        return f"{dt.day} {dt.month} {dt.year}"
    except ValueError:
        return raw


def _localize_benefit_text(raw_benefit: Optional[str], short_lang: str) -> str:
    """Convert English benefit strings like 'Est. ₹10,319 for 1.21 ha' into target-script wording."""
    if short_lang == "en":
        return raw_benefit or "See portal"
    strings = _SCHEME_ALERT_STRINGS.get(short_lang, _SCHEME_ALERT_STRINGS["kn"])
    raw = (raw_benefit or "").strip()
    if not raw:
        return strings["benefit_portal"]

    amt_matches = re.findall(r"₹\s*([\d,]+)", raw)
    pct_match = re.search(r"(\d+)\s*%", raw)
    ha_match = re.search(r"(\d+(?:\.\d+)?)\s*ha\b", raw, flags=re.IGNORECASE)

    if len(amt_matches) >= 2:
        range_conn = {"kn": "ರಿಂದ", "hi": "से", "mr": "से", "ta": "முதல்", "te": "నుండి"}.get(short_lang, "ರಿಂದ")
        return f"{amt_matches[0]} {range_conn} {amt_matches[1]} {strings['currency']}"
    if len(amt_matches) == 1:
        parts = [f"{amt_matches[0]} {strings['currency']}"]
        if ha_match:
            parts.append(f"({ha_match.group(1)} {strings['hectare']})")
        elif "/year" in raw.lower():
            parts.append(strings["per_year"])
        elif "/month" in raw.lower():
            parts.append(strings["per_month"])
        return " ".join(parts)
    if pct_match:
        return f"{pct_match.group(1)}% {strings['subsidy']}"
    return strings["benefit_portal"]


def _localize_document_name(doc_name: str, short_lang: str) -> str:
    if short_lang == "en":
        return doc_name
    key = (doc_name or "").strip().lower()
    mapped = _DOC_TRANSLATIONS.get(key, {}).get(short_lang)
    if mapped:
        return mapped
    cleaned = re.sub(r"[A-Za-z]+", "", doc_name or "").strip()
    return cleaned or _SCHEME_ALERT_STRINGS.get(short_lang, _SCHEME_ALERT_STRINGS["kn"])["pending_lbl"]


def _sanitize_pure_indic_alert_text(text: str, norm_lang: str) -> str:
    """Ensure non-English alert text contains zero ASCII English words or hyphenated number ranges."""
    short_lang = (norm_lang or "kn-IN").split("-")[0].lower()
    if short_lang == "en":
        return (text or "").strip()
    range_repl = voice._TTS_RANGE_CONNECTORS.get(short_lang, voice._TTS_RANGE_CONNECTORS["kn"])
    cleaned = re.sub(
        r"(?<![\d.\-–])(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)(?!\s*[-–]\s*\d)",
        range_repl,
        text or "",
    )
    cleaned = re.sub(r"[A-Za-z]+", "", cleaned)
    cleaned = re.sub(r"\(\s*\)|\[\s*\]", "", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return "\n".join(line.strip() for line in cleaned.splitlines()).strip()


def _build_localized_scheme_alert_fallback(
    scheme_dict: Dict[str, Any],
    reason_code: str,
    days_left: int,
    pending_docs: List[str],
    norm_lang: str,
) -> str:
    """Deterministic localized scheme alert builder with zero English words for non-English languages."""
    short_lang = (norm_lang or "kn-IN").split("-")[0].lower()
    strings = _SCHEME_ALERT_STRINGS.get(short_lang, _SCHEME_ALERT_STRINGS["kn"] if short_lang != "en" else _SCHEME_ALERT_STRINGS["en"])

    if reason_code == "opening_today":
        reason_text = strings["opening_today"]
    elif reason_code == "closing_today":
        reason_text = strings["closing_today"]
    else:
        reason_text = strings["closing_soon"].format(days=days_left)

    scheme_code = (scheme_dict.get("scheme_code") or "").strip().lower()
    if short_lang == "en":
        title = scheme_dict.get("title") or "Government Scheme"
    else:
        title = _LOCALIZED_SCHEME_TITLES.get(scheme_code, {}).get(short_lang) or ""
        if not title and short_lang == "kn" and scheme_dict.get("title_kannada"):
            title = _sanitize_pure_indic_alert_text(str(scheme_dict["title_kannada"]), norm_lang)
        if not title:
            title = _sanitize_pure_indic_alert_text(str(scheme_dict.get("title") or ""), norm_lang) or strings["scheme_lbl"]

    requires_rtc = bool(scheme_dict.get("requires_rtc_ownership"))
    eligibility_text = strings["elig_rtc"] if requires_rtc else strings["elig_all"]

    raw_benefit = scheme_dict.get("estimated_benefit_text") or scheme_dict.get("benefit_amount") or ""
    benefit_text = _localize_benefit_text(raw_benefit, short_lang)

    raw_deadline = scheme_dict.get("application_end_date") or scheme_dict.get("deadline_date") or ""
    deadline_text = _localize_iso_date(raw_deadline, short_lang) or raw_deadline

    if pending_docs:
        loc_docs = [_localize_document_name(d, short_lang) for d in pending_docs]
        pending_text = ", ".join(d for d in loc_docs if d) or strings["all_docs_ready"]
    else:
        pending_text = strings["all_docs_ready"]

    lines = [
        f"{strings['header']} ({reason_text})",
        f"• *{strings['scheme_lbl']}:* {title}",
        f"• *{strings['eligibility_lbl']}:* {eligibility_text}",
        f"• *{strings['benefit_lbl']}:* {benefit_text}",
        f"• *{strings['deadline_lbl']}:* {deadline_text}",
        f"• *{strings['pending_lbl']}:* {pending_text}",
        f"• *{strings['steps_lbl']}:* {strings['steps_default']}",
    ]
    body = "\n".join(lines)
    if short_lang != "en":
        return _sanitize_pure_indic_alert_text(body, norm_lang)
    return body


def _generate_scheme_alert_with_gemini_sync(
    scheme_dict: Dict[str, Any],
    reason_text: str,
    pending_docs: List[str],
    norm_lang: str,
    farmer_location: Optional[str] = None,
) -> Optional[str]:
    """Use Gemini to generate a complete pure-script WhatsApp scheme & subsidy alert in target language."""
    if not config.has_gemini():
        return None
    try:
        import google.genai as genai
        from google.genai import types as gtypes
    except Exception:
        return None

    cfg = language_config.get_language_config(norm_lang, default="kn-IN")
    lang_name = str(cfg.get("gemini_name") or "Kannada (ಕನ್ನಡ)")
    pure_rule = language_config.build_pure_script_prompt_rule(norm_lang)
    loc_line = f"Farmer Location: {farmer_location}\n" if farmer_location else ""

    prompt = (
        f"Write a concise, farmer-friendly WhatsApp government scheme and subsidy deadline alert in {lang_name}.\n"
        f"{loc_line}"
        f"Include ONLY government scheme, subsidy, and deadline details (never mention mandi/commodity prices or rates).\n"
        f"Include ALL five items clearly:\n"
        f"1. Scheme Name: {scheme_dict.get('title')}\n"
        f"2. Alert Timing: {reason_text}\n"
        f"3. Eligibility: {scheme_dict.get('summary')}\n"
        f"4. Benefit Amount: {scheme_dict.get('estimated_benefit_text') or scheme_dict.get('benefit_amount')}\n"
        f"5. Deadline & Pending Documents / Application Steps: Deadline {scheme_dict.get('application_end_date') or scheme_dict.get('deadline_date')}, "
        f"Pending Docs: {', '.join(pending_docs) if pending_docs else 'All ready'}, Authority: {scheme_dict.get('authority') or 'State Agriculture Dept'}.\n"
        f"Keep it under 120 words."
    )

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=15000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=[prompt],
                config=gtypes.GenerateContentConfig(
                    system_instruction=(
                        f"You are Farm Advisor's WhatsApp scheme alert writer. {pure_rule} "
                        f"Only write about government schemes and subsidies; do not mention crop/mandi prices. "
                        f"Do not output URLs or Latin letters."
                    ),
                    max_output_tokens=600,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            txt = (resp.text or "").strip()
            if txt:
                return _sanitize_pure_indic_alert_text(txt, norm_lang)
        except Exception as exc:
            logger.warning("[Alerts Gemini] Model %s failed: %s", model_name, exc)
            continue
    return None


async def _build_localized_scheme_alert_text(
    scheme_dict: Dict[str, Any],
    reason_code: str,
    days_left: int,
    reason_en: str,
    pending_docs: List[str],
    norm_lang: str,
    farmer_location: Optional[str] = None,
) -> str:
    """Build government scheme & subsidy alert text strictly in the farmer's selected language."""
    short_lang = (norm_lang or "kn-IN").split("-")[0].lower()
    if short_lang != "en" and config.has_gemini():
        gemini_text = await asyncio.to_thread(
            _generate_scheme_alert_with_gemini_sync,
            scheme_dict,
            reason_en,
            pending_docs,
            norm_lang,
            farmer_location,
        )
        if gemini_text:
            return gemini_text

    return _build_localized_scheme_alert_fallback(
        scheme_dict=scheme_dict,
        reason_code=reason_code,
        days_left=days_left,
        pending_docs=pending_docs,
        norm_lang=norm_lang,
    )


def _map_whatsapp_template_language(language_code: Optional[str]) -> str:
    """
    Map internal BCP-47 / locale codes to Meta WhatsApp template language codes.
    E.g. 'kn-IN' / 'kn_IN' -> 'kn', 'hi-IN' -> 'hi', 'en-IN' / 'en' -> 'en_US'.
    """
    raw = (language_code or "en_US").strip().replace("-", "_")
    if not raw:
        return "en_US"
    short = raw.split("_")[0].lower()
    if short in ("en", ""):
        return "en_GB" if raw.lower() == "en_gb" else "en_US"
    if short in ("kn", "hi", "te", "ta", "mr", "ml", "bn", "gu", "pa", "or", "as", "ur"):
        return short
    return raw


def _sanitize_meta_template_param(raw_val: Optional[str], max_len: int = 120, fallback: str = "N/A") -> str:
    """
    Sanitize a Meta WhatsApp template body parameter so it never triggers #132000 / #132018 rejections:
    - No newlines, carriage returns, or tabs
    - No 4+ consecutive spaces (collapse all whitespace runs to single space)
    - No URLs
    - Non-empty and bounded to max_len
    """
    txt = str(raw_val or "")
    txt = re.sub(r"https?://\S+", "", txt)
    txt = re.sub(r"[\r\n\t]+", " ", txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    if not txt:
        return fallback
    return txt[:max_len].strip() or fallback


def _is_farmer_profile_completed(
    farmer: Optional[models.UserLocation],
    wa_session: Optional[models.WhatsAppUserSession],
) -> bool:
    """
    Return True when the farmer has a completed RTC/landholding profile
    (either via WhatsApp onboarding COMPLETED/completed or via Web /api/profile/land[holding]).
    """
    sess_state = (wa_session.onboarding_state or "").strip().upper() if wa_session else ""
    loc_step = (farmer.whatsapp_onboarding_step or "").strip().lower() if farmer else ""

    if sess_state in ("AWAITING_LOCATION", "AWAITING_LANDHOLDING", "AWAITING_CROPS"):
        return False
    if loc_step.startswith("awaiting_"):
        return False
    if sess_state == "COMPLETED" or loc_step == "completed":
        return True
    if farmer is not None and not loc_step:
        # Web-created profile via /api/profile/land or /api/profile/landholding
        return True
    return False


def _build_whatsapp_alert_payload(
    recipient_phone: str,
    scheme_dict: Dict[str, Any],
    alert_reason: str,
    pending_docs: List[str],
    within_24h: bool,
    language_code: str = "en_US",
    localized_body_text: Optional[str] = None,
) -> Dict[str, Any]:
    title = scheme_dict.get("title") or "Government Scheme"
    deadline = scheme_dict.get("application_end_date") or scheme_dict.get("deadline_date") or "Soon"
    est_benefit = scheme_dict.get("estimated_benefit_text") or scheme_dict.get("benefit_amount") or "See portal"
    pending_text = ", ".join(pending_docs) if pending_docs else "All documents ready!"

    if within_24h:
        body_text = localized_body_text or (
            f"🔔 *Scheme Alert ({alert_reason})*\n"
            f"• *Scheme:* {title}\n"
            f"• *Est. Benefit:* {est_benefit}\n"
            f"• *Deadline:* {deadline}\n"
            f"• *Pending Docs:* {pending_text}"
        )
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_phone,
            "type": "text",
            "text": {"body": body_text},
        }

    # Outside 24-hour customer service window -> use Meta approved template payload
    wa_lang = _map_whatsapp_template_language(language_code)
    return {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "template",
        "template": {
            "name": "scheme_deadline_alert",
            "language": {"code": wa_lang},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": _sanitize_meta_template_param(title, 120, "Government Scheme")},
                        {"type": "text", "text": _sanitize_meta_template_param(alert_reason, 60, "Closing Soon")},
                        {"type": "text", "text": _sanitize_meta_template_param(deadline, 40, "Soon")},
                        {"type": "text", "text": _sanitize_meta_template_param(pending_text, 200, "Aadhaar Card")},
                    ],
                }
            ],
        },
    }


async def _send_graph_payload(payload: Dict[str, Any], dry_run: bool) -> Dict[str, Any]:
    if dry_run or not config.has_whatsapp():
        return {"status": "dry_run" if dry_run else "simulated", "sent": False}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    try:
        timeout = httpx.Timeout(connect=3.0, read=10.0, write=10.0, pool=12.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return {"status": "sent", "sent": True, "response": resp.json()}
    except httpx.HTTPStatusError as exc:
        err_body = exc.response.text if exc.response is not None else str(exc)
        logger.error(
            "[Alerts Dispatch] Meta Graph API HTTP %s for phone_suffix=%s: %s",
            exc.response.status_code if exc.response is not None else "unknown",
            str(payload.get("to") or "")[-4:],
            err_body,
        )
        return {"status": "error", "sent": False, "error": err_body}
    except Exception as exc:
        logger.warning(
            "[Alerts Dispatch] Meta Graph API error for phone_suffix=%s: %s",
            str(payload.get("to") or "")[-4:],
            exc,
        )
        return {"status": "error", "sent": False, "error": str(exc)}


async def _synthesize_and_send_alert_audio(
    recipient_phone: str,
    alert_text: str,
    language_code: str,
    within_24h: bool,
    dry_run: bool,
) -> Dict[str, Any]:
    """
    Sanitize alert_text with prepare_text_for_tts, synthesize edge-tts audio, convert to OGG/OPUS
    when ffmpeg is available (else keep MP3), upload to Meta /media, and send type='audio'.
    """
    if not within_24h:
        logger.info(
            "[Alerts Audio] Skipping session audio for %s (outside 24h customer service window).",
            recipient_phone,
        )
        return {"status": "skipped_outside_24h_window", "sent": False}

    tts_input = voice.prepare_text_for_tts(alert_text, language_code)
    if not tts_input:
        return {"status": "skipped_empty_tts", "sent": False}

    audio_b64: Optional[str] = None
    try:
        audio_b64 = await voice.synthesize_speech(tts_input, language_code=language_code)
    except Exception as exc:
        logger.warning("[Alerts Audio] edge-tts synthesis failed for %s: %s", recipient_phone, exc)
        return {"status": "tts_error", "sent": False, "tts_text": tts_input, "error": str(exc)}

    if not audio_b64:
        return {"status": "tts_empty", "sent": False, "tts_text": tts_input}

    try:
        raw_audio_bytes = base64.b64decode(audio_b64)
    except Exception as exc:
        return {"status": "decode_error", "sent": False, "tts_text": tts_input, "error": str(exc)}

    upload_bytes = await asyncio.to_thread(whatsapp_bot.convert_audio_to_ogg_opus, raw_audio_bytes)
    is_voice_ogg = upload_bytes.startswith(b"OggS")
    upload_mime = "audio/ogg" if is_voice_ogg else "audio/mpeg"

    audio_preview = {"id": "simulated_media_id", **({"voice": True} if is_voice_ogg else {})}
    if dry_run or not config.has_whatsapp():
        return {
            "status": "dry_run" if dry_run else "simulated",
            "sent": False,
            "tts_text": tts_input,
            "mime_type": upload_mime,
            "is_voice_ogg": is_voice_ogg,
            "audio_bytes_len": len(upload_bytes),
            "audio_payload": {
                "messaging_product": "whatsapp",
                "to": recipient_phone,
                "type": "audio",
                "audio": audio_preview,
            },
        }

    media_id = await whatsapp_bot.upload_whatsapp_media(upload_bytes, mime_type=upload_mime)
    if not media_id:
        logger.warning("[Alerts Audio] Media upload returned no media_id for %s", recipient_phone)
        return {
            "status": "media_upload_failed",
            "sent": False,
            "tts_text": tts_input,
            "mime_type": upload_mime,
        }

    send_res = await whatsapp_bot.send_whatsapp_audio(
        recipient_phone=recipient_phone,
        media_id=media_id,
        is_voice_ogg=is_voice_ogg,
    )
    return {
        "status": "sent" if "error" not in send_res else "error",
        "sent": "error" not in send_res,
        "tts_text": tts_input,
        "mime_type": upload_mime,
        "is_voice_ogg": is_voice_ogg,
        "media_id": media_id,
        "response": send_res,
    }


def _try_claim_daily_alert_slot(
    db: Session,
    phone_number: str,
    alert_type: str,
    alert_date_ist: date,
    scheme_code: Optional[str] = None,
    wa_session: Optional[models.WhatsAppUserSession] = None,
    force_resend: bool = False,
) -> bool:
    """
    Atomically claim today's IST dispatch slot before sending so concurrent/repeated triggers
    cannot send duplicates once an alert is claimed or delivered. Previous failed attempts
    (delivery_status == 'failed') remain eligible for retry, and force_resend=True bypasses
    deduplication for manual testing.
    """
    if not force_resend and alert_type == "scheme" and wa_session is not None and wa_session.last_scheme_alert_date == alert_date_ist:
        return False

    existing = (
        db.query(models.DailyAlertDispatchLog)
        .filter(
            models.DailyAlertDispatchLog.phone_number == phone_number,
            models.DailyAlertDispatchLog.alert_type == alert_type,
            models.DailyAlertDispatchLog.alert_date_ist == alert_date_ist,
        )
        .first()
    )
    if existing is not None:
        if force_resend or existing.delivery_status == "failed":
            existing.delivery_status = "claimed"
            if scheme_code is not None:
                existing.scheme_code = scheme_code
            db.commit()
            return True
        return False

    log_entry = models.DailyAlertDispatchLog(
        phone_number=phone_number,
        alert_type=alert_type,
        alert_date_ist=alert_date_ist,
        scheme_code=scheme_code,
        delivery_status="claimed",
    )
    db.add(log_entry)

    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def _mark_dispatch_succeeded(
    db: Session,
    phone_number: str,
    alert_type: str,
    alert_date_ist: date,
    status: str,
    wa_session: Optional[models.WhatsAppUserSession] = None,
) -> None:
    """Persist successful delivery status and mark WhatsAppUserSession deduplicated for IST date."""
    _update_dispatch_log_status(
        db=db,
        phone_number=phone_number,
        alert_type=alert_type,
        alert_date_ist=alert_date_ist,
        status=status,
    )
    if alert_type == "scheme" and wa_session is not None:
        orig_updated_at = wa_session.updated_at
        db.query(models.WhatsAppUserSession).filter(
            models.WhatsAppUserSession.phone_number == wa_session.phone_number
        ).update(
            {
                models.WhatsAppUserSession.last_scheme_alert_date: alert_date_ist,
                models.WhatsAppUserSession.updated_at: orig_updated_at,
            },
            synchronize_session=False,
        )
        db.commit()
        db.refresh(wa_session)


def _is_delivery_success(send_result: Dict[str, Any], dry_run: bool) -> bool:
    """Return True when live Meta API succeeded (sent=True) or simulated/dry-run succeeded."""
    send_status = str(send_result.get("status") or "").lower()
    if send_status == "error":
        return False
    if send_result.get("sent") is True:
        return True
    return (dry_run or not config.has_whatsapp()) and send_status in ("dry_run", "simulated")


def _update_dispatch_log_status(
    db: Session,
    phone_number: str,
    alert_type: str,
    alert_date_ist: date,
    status: str,
) -> None:
    row = (
        db.query(models.DailyAlertDispatchLog)
        .filter(
            models.DailyAlertDispatchLog.phone_number == phone_number,
            models.DailyAlertDispatchLog.alert_type == alert_type,
            models.DailyAlertDispatchLog.alert_date_ist == alert_date_ist,
        )
        .first()
    )
    if row is not None:
        row.delivery_status = status[:50]
        db.commit()


def _phone_key(phone: Optional[str]) -> str:
    """Normalize phone identifiers so '+9198...' and '9198...' link to the same WhatsApp session."""
    raw = (phone or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        return f"91{digits}"
    return digits or raw


def _collect_target_recipients(
    db: Session,
    farmer_id: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Collect deduplicated WhatsApp recipients across UserLocation and WhatsAppUserSession.
    Returns (recipient_records, skipped_without_phone_count).
    """
    q_farmers = db.query(models.UserLocation)
    if farmer_id:
        q_farmers = q_farmers.filter(
            (models.UserLocation.user_id == farmer_id) | (models.UserLocation.phone_number == farmer_id)
        )
    farmers = q_farmers.all()

    q_sessions = db.query(models.WhatsAppUserSession)
    if farmer_id:
        q_sessions = q_sessions.filter(models.WhatsAppUserSession.phone_number == farmer_id)
    sessions = q_sessions.all()

    sessions_by_key: Dict[str, models.WhatsAppUserSession] = {}
    for s in sessions:
        if s.phone_number and s.phone_number.strip():
            sessions_by_key[_phone_key(s.phone_number)] = s

    states_by_key: Dict[str, models.WhatsAppUserState] = {}
    for st in db.query(models.WhatsAppUserState).all():
        if st.phone_number and st.phone_number.strip():
            states_by_key[_phone_key(st.phone_number)] = st

    inbound_by_key: Dict[str, datetime] = {}
    for msg_row in db.query(models.ProcessedWhatsAppMessage).all():
        key = _phone_key(msg_row.sender_phone)
        ts = _to_naive_utc(msg_row.created_at)
        if key and ts is not None:
            prev = inbound_by_key.get(key)
            if prev is None or ts > prev:
                inbound_by_key[key] = ts

    recipients_by_key: Dict[str, Dict[str, Any]] = {}
    skipped_farmers = 0

    for farmer in farmers:
        raw_phone = (farmer.phone_number or "").strip()
        if not raw_phone and farmer.user_id and farmer.user_id.strip().isdigit():
            raw_phone = farmer.user_id.strip()
        if not raw_phone:
            skipped_farmers += 1
            continue
        key = _phone_key(raw_phone)
        sess = sessions_by_key.get(key)
        canonical_phone = sess.phone_number.strip() if (sess and sess.phone_number) else raw_phone
        recipients_by_key[key] = {
            "phone": canonical_phone,
            "farmer": farmer,
            "wa_session": sess,
            "wa_state": states_by_key.get(key),
            "recent_inbound_at": inbound_by_key.get(key),
        }

    for key, sess in sessions_by_key.items():
        if key not in recipients_by_key:
            recipients_by_key[key] = {
                "phone": sess.phone_number.strip(),
                "farmer": None,
                "wa_session": sess,
                "wa_state": states_by_key.get(key),
                "recent_inbound_at": inbound_by_key.get(key),
            }

    return list(recipients_by_key.values()), skipped_farmers


def _resolve_recipient_location(
    farmer: Optional[models.UserLocation],
    wa_session: Optional[models.WhatsAppUserSession],
) -> Tuple[str, Optional[str]]:
    """Resolve (state, district) from UserLocation and WhatsAppUserSession for scheme tailoring."""
    raw_state = farmer.state.strip() if (farmer and farmer.state and farmer.state.strip()) else None
    raw_district = (
        (farmer.district.strip() if (farmer and farmer.district and farmer.district.strip()) else None)
        or (wa_session.district.strip() if (wa_session and wa_session.district and wa_session.district.strip()) else None)
    )
    loc_hint = (
        (farmer.location_name.strip() if (farmer and farmer.location_name and farmer.location_name.strip()) else None)
        or raw_district
    )
    resolved_state = schemes_router.normalize_state(raw_state, loc_hint)
    return resolved_state, raw_district


def _resolve_recipient_language(
    farmer: Optional[models.UserLocation],
    wa_state: Optional[models.WhatsAppUserState],
    wa_session: Optional[models.WhatsAppUserSession],
) -> str:
    """Resolve recipient BCP-47 language code from WhatsAppUserSession -> UserLocation -> WhatsAppUserState -> 'kn-IN'."""
    raw_lang = (
        (wa_session.language_code if wa_session and wa_session.language_code else None)
        or (farmer.language_code if farmer and farmer.language_code else None)
        or (wa_state.preferred_language if wa_state and wa_state.preferred_language else None)
        or "kn"
    )
    norm = language_config.normalize_language_code(raw_lang, default="kn-IN")
    return "kn-IN" if norm == "auto" else norm


async def dispatch_whatsapp_alerts(
    db: Session,
    target_date: Optional[str] = None,
    farmer_id: Optional[str] = None,
    dry_run: bool = False,
    now_override: Optional[datetime] = None,
    include_details: bool = True,
    force_resend: bool = False,
) -> Dict[str, Any]:
    """
    Core scheme alert dispatcher:
    - Matches schemes opening today or closing within 5 days to eligible farmers.
    - Enforces DB-backed once-per-IST-day deduplication per farmer before sending.
    - Localizes alert text to the farmer's selected language and sends edge-tts voice note within 24h CSW.
    """
    if target_date:
        try:
            ref_date = date.fromisoformat(target_date.strip()[:10])
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid target_date '{target_date}'. Expected YYYY-MM-DD.")
    else:
        ref_date = get_current_ist_date(now_override)

    now = now_override or datetime.now(timezone.utc)

    all_schemes = db.query(models.Notification).order_by(models.Notification.id.asc()).all()
    qualifying_info: Dict[int, Tuple[str, int, str]] = {}
    for s in all_schemes:
        reason_pair = _qualifying_scheme_reason_code(s, ref_date)
        if reason_pair:
            code, days_left = reason_pair
            reason_en = "Opening Today" if code == "opening_today" else ("Closing Today" if code == "closing_today" else f"Closing in {days_left} day(s)")
            qualifying_info[s.id] = (code, days_left, reason_en)

    recipients, skipped_farmers = _collect_target_recipients(db, farmer_id=farmer_id)
    dispatched: List[Dict[str, Any]] = []
    dispatched_count = 0
    dedup_skipped = 0
    failed_count = 0

    for rec in recipients:
        phone = rec["phone"]
        farmer: Optional[models.UserLocation] = rec["farmer"]
        wa_session: Optional[models.WhatsAppUserSession] = rec["wa_session"]
        if not _is_farmer_profile_completed(farmer, wa_session):
            continue
        wa_state: Optional[models.WhatsAppUserState] = rec.get("wa_state") or (
            db.query(models.WhatsAppUserState)
            .filter(models.WhatsAppUserState.phone_number == phone)
            .first()
        )
        within_24h = _is_within_24h_window(
            farmer,
            wa_state,
            wa_session,
            now,
            recent_inbound_at=rec.get("recent_inbound_at"),
        )
        norm_lang = _resolve_recipient_language(farmer, wa_state, wa_session)
        resolved_state, resolved_district = _resolve_recipient_location(farmer, wa_session)
        farmer_location = f"{resolved_district}, {resolved_state}" if resolved_district else resolved_state

        elig_res = scheme_service.get_farmer_eligible_schemes(
            db=db,
            user_id=farmer.user_id if farmer else phone,
            phone_number=phone,
            state=resolved_state,
            today=ref_date,
        )

        # Pick the highest-priority qualifying scheme for today's single daily scheme alert
        top_scheme: Optional[Dict[str, Any]] = None
        for sch in elig_res.get("eligible_schemes", []):
            if sch["id"] in qualifying_info:
                top_scheme = sch
                break

        if top_scheme is None:
            continue

        sch_id = top_scheme["id"]
        reason_code, days_left, alert_reason = qualifying_info[sch_id]
        claimed = _try_claim_daily_alert_slot(
            db=db,
            phone_number=phone,
            alert_type="scheme",
            alert_date_ist=ref_date,
            scheme_code=top_scheme.get("scheme_code"),
            wa_session=wa_session,
            force_resend=force_resend,
        )
        if not claimed:
            dedup_skipped += 1
            logger.info(
                "[Scheme Alerts] Skipped duplicate alert_date=%s phone_suffix=%s scheme=%s",
                ref_date.isoformat(),
                phone[-4:],
                top_scheme.get("scheme_code"),
            )
            continue

        req_docs = top_scheme.get("required_documents") or []
        checked_docs = set(top_scheme.get("checked_documents") or [])
        pending_docs = [d for d in req_docs if d not in checked_docs]

        try:
            localized_body = await _build_localized_scheme_alert_text(
                scheme_dict=top_scheme,
                reason_code=reason_code,
                days_left=days_left,
                reason_en=alert_reason,
                pending_docs=pending_docs,
                norm_lang=norm_lang,
                farmer_location=farmer_location,
            )

            payload = _build_whatsapp_alert_payload(
                recipient_phone=phone,
                scheme_dict=top_scheme,
                alert_reason=alert_reason,
                pending_docs=pending_docs,
                within_24h=within_24h,
                language_code=norm_lang,
                localized_body_text=localized_body,
            )
            send_result = await _send_graph_payload(payload, dry_run=dry_run)
            audio_result = await _synthesize_and_send_alert_audio(
                recipient_phone=phone,
                alert_text=localized_body,
                language_code=norm_lang,
                within_24h=within_24h,
                dry_run=dry_run,
            )
        except Exception as exc:
            failed_count += 1
            _update_dispatch_log_status(
                db=db,
                phone_number=phone,
                alert_type="scheme",
                alert_date_ist=ref_date,
                status="failed",
            )
            logger.error(
                "[Scheme Alerts] Delivery exception alert_date=%s phone_suffix=%s scheme=%s error=%s",
                ref_date.isoformat(),
                phone[-4:],
                top_scheme.get("scheme_code"),
                exc,
                exc_info=True,
            )
            continue

        send_status = send_result.get("status", "dispatched")
        if not _is_delivery_success(send_result, dry_run=dry_run):
            failed_count += 1
            _update_dispatch_log_status(
                db=db,
                phone_number=phone,
                alert_type="scheme",
                alert_date_ist=ref_date,
                status="failed",
            )
            logger.error(
                "[Scheme Alerts] Graph API failed alert_date=%s phone_suffix=%s scheme=%s error=%s",
                ref_date.isoformat(),
                phone[-4:],
                top_scheme.get("scheme_code"),
                send_result.get("error"),
            )
            continue

        _mark_dispatch_succeeded(
            db=db,
            phone_number=phone,
            alert_type="scheme",
            alert_date_ist=ref_date,
            status=send_status,
            wa_session=wa_session,
        )
        dispatched_count += 1
        logger.info(
            "[Scheme Alerts] Delivered alert_date=%s phone_suffix=%s scheme=%s lang=%s mode=%s status=%s audio_status=%s",
            ref_date.isoformat(),
            phone[-4:],
            top_scheme.get("scheme_code"),
            norm_lang,
            "text" if within_24h else "template",
            send_status,
            audio_result.get("status"),
        )

        if include_details:
            dispatched.append({
                "farmer_id": farmer.user_id if farmer else phone,
                "phone_number": phone,
                "language_code": norm_lang,
                "scheme_id": sch_id,
                "scheme_code": top_scheme.get("scheme_code"),
                "scheme_title": top_scheme.get("title"),
                "alert_reason": alert_reason,
                "deadline": top_scheme.get("application_end_date"),
                "pending_documents": pending_docs,
                "within_24h_window": within_24h,
                "delivery_mode": "text" if within_24h else "template",
                "payload": payload,
                "send_result": send_result,
                "audio_result": audio_result,
            })

    summary = {
        "success": failed_count == 0,
        "target_date": ref_date.isoformat(),
        "qualifying_schemes_count": len(qualifying_info),
        "dispatched_count": dispatched_count,
        "deduplicated_skipped_count": dedup_skipped,
        "failed_count": failed_count,
        "skipped_farmers_without_phone": skipped_farmers,
    }
    if include_details:
        summary["alerts"] = dispatched
    return summary


def _build_compact_daily_summary(
    alert_date: str,
    dispatched: int,
    skipped_duplicates: int,
    failed: int,
    ok: Optional[bool] = None,
    message: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a fixed-size (< 2 KB) summary JSON payload safe for cron-job.org."""
    is_ok = (failed == 0) if ok is None else bool(ok)
    msg = (
        message
        or f"Daily scheme alerts processed for {alert_date} IST: {dispatched} dispatched, {skipped_duplicates} skipped_duplicates, {failed} failed."
    )[:240]
    return {
        "ok": is_ok,
        "alert_date": alert_date,
        "dispatched": int(dispatched),
        "skipped_duplicates": int(skipped_duplicates),
        "failed": int(failed),
        "message": msg,
    }


async def dispatch_daily_alerts(
    db: Session,
    target_date: Optional[str] = None,
    farmer_id: Optional[str] = None,
    dry_run: bool = False,
    now_override: Optional[datetime] = None,
    force_resend: bool = False,
) -> Dict[str, Any]:
    """Run Agmarknet daily price sync + government scheme & subsidy deadline WhatsApp alerts for today's IST date."""
    try:
        agmarknet_sync_res = agmarknet.fetch_and_sync_agmarknet_prices(db=db, state="Karnataka", limit=500)
    except Exception as exc:
        logger.warning("[Daily Dispatch] Agmarknet live sync failed gracefully: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
        agmarknet_sync_res = {"live": False, "synced_count": 0, "reason": str(exc), "commodities": []}

    scheme_res = await dispatch_whatsapp_alerts(
        db=db,
        target_date=target_date,
        farmer_id=farmer_id,
        dry_run=dry_run,
        now_override=now_override,
        include_details=False,
        force_resend=force_resend,
    )
    total_dispatched = int(scheme_res.get("dispatched_count", 0))
    total_skipped = int(scheme_res.get("deduplicated_skipped_count", 0))
    total_failed = int(scheme_res.get("failed_count", 0))
    alert_date = scheme_res["target_date"]
    compact = _build_compact_daily_summary(
        alert_date=alert_date,
        dispatched=total_dispatched,
        skipped_duplicates=total_skipped,
        failed=total_failed,
    )
    logger.info(
        "[Daily Dispatch] date_ist=%s dispatched=%d skipped_duplicates=%d failed=%d agmarknet_live=%s",
        alert_date,
        total_dispatched,
        total_skipped,
        total_failed,
        bool(agmarknet_sync_res.get("live")),
    )
    return {
        **compact,
        "status": "dispatched",
        "date_ist": alert_date,
        "agmarknet_sync": agmarknet_sync_res,
        "scheme_alerts": scheme_res,
    }


async def _run_daily_dispatch_background(
    target_date: str,
    farmer_id: Optional[str] = None,
    dry_run: bool = False,
) -> None:
    """Execute daily scheme & subsidy alert dispatch in a fresh DB session for BackgroundTasks."""
    db = database.SessionLocal()
    try:
        await dispatch_daily_alerts(
            db=db,
            target_date=target_date,
            farmer_id=farmer_id,
            dry_run=dry_run,
        )
    except Exception as exc:
        logger.error("[Daily Dispatch Background ERROR] date=%s | exc=%s", target_date, exc, exc_info=True)
    finally:
        db.close()


def _verify_cron_secret(
    x_cron_secret: Optional[str] = None,
    authorization: Optional[str] = None,
    cron_secret_query: Optional[str] = None,
) -> None:
    """Require CRON_SECRET via X-Cron-Secret header, Authorization: Bearer, or cron_secret query param."""
    env_secret = os.getenv("CRON_SECRET")
    cfg_secret = getattr(config, "CRON_SECRET", "")
    expected = ((env_secret if env_secret is not None and env_secret.strip() else cfg_secret) or "").strip()
    if not expected:
        logger.error("[Daily Dispatch] CRON_SECRET is not configured; rejecting unauthenticated dispatch request.")
        raise HTTPException(
            status_code=503,
            detail="CRON_SECRET is not configured on the server; daily cron dispatch is disabled.",
        )

    bearer_secret = ""
    if authorization and authorization.strip().lower().startswith("bearer "):
        bearer_secret = authorization.strip()[7:].strip()

    provided = next(
        (val.strip() for val in (x_cron_secret, bearer_secret, cron_secret_query) if val and val.strip()),
        "",
    )
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid or missing CRON_SECRET")


@router.post("/dispatch-daily")
async def trigger_dispatch_daily(
    payload: Optional[DispatchAlertsRequest] = None,
    compact: bool = Query(default=False, description="Return minimal <500B JSON payload for cron runners"),
    x_cron_secret: Optional[str] = Header(default=None, alias="X-Cron-Secret"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    cron_secret: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Secured 9:00 AM IST cron trigger for daily government scheme & subsidy WhatsApp alerts.
    Protected by CRON_SECRET via X-Cron-Secret header, Authorization: Bearer token, or cron_secret query param.
    Returns a compact (< 2 KB) fixed-size JSON summary payload safe for cron-job.org.
    """
    _verify_cron_secret(
        x_cron_secret=x_cron_secret,
        authorization=authorization,
        cron_secret_query=cron_secret,
    )
    req = payload or DispatchAlertsRequest()
    if req.target_date:
        try:
            date_ist = date.fromisoformat(req.target_date.strip()[:10]).isoformat()
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid target_date '{req.target_date}'. Expected YYYY-MM-DD.")
    else:
        date_ist = get_current_ist_date().isoformat()

    try:
        result = await dispatch_daily_alerts(
            db=db,
            target_date=date_ist,
            farmer_id=req.farmer_id,
            dry_run=req.dry_run,
            force_resend=req.force_resend,
        )
        if compact:
            return {
                "ok": bool(result["ok"]),
                "status": str(result.get("status") or "dispatched"),
                "sent": int(result["dispatched"]),
                "skipped": int(result["skipped_duplicates"]),
                "failed": int(result["failed"]),
            }
        return _build_compact_daily_summary(
            alert_date=result["alert_date"],
            dispatched=result["dispatched"],
            skipped_duplicates=result["skipped_duplicates"],
            failed=result["failed"],
            ok=result["ok"],
            message=result["message"],
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[Daily Dispatch Endpoint ERROR] date=%s | exc=%s", date_ist, exc, exc_info=True)
        if compact:
            return JSONResponse(
                status_code=500,
                content={
                    "ok": False,
                    "status": "error",
                    "sent": 0,
                    "skipped": 0,
                    "failed": 1,
                },
            )
        return JSONResponse(
            status_code=500,
            content=_build_compact_daily_summary(
                alert_date=date_ist,
                dispatched=0,
                skipped_duplicates=0,
                failed=1,
                ok=False,
                message="Daily alert dispatch encountered an internal error; see server logs.",
            ),
        )


@router.post("/dispatch-whatsapp")
async def trigger_dispatch_whatsapp(
    payload: Optional[DispatchAlertsRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Find schemes opening today or closing within 5 days and dispatch personalized
    WhatsApp alerts (with DB-backed daily IST deduplication) to eligible farmers.
    """
    req = payload or DispatchAlertsRequest()
    return await dispatch_whatsapp_alerts(
        db=db,
        target_date=req.target_date,
        farmer_id=req.farmer_id,
        dry_run=req.dry_run,
        force_resend=req.force_resend,
    )


async def run_daily_alert_check_if_due() -> Optional[Dict[str, Any]]:
    """DB-deduplicated daily check helper (no longer invoked from startup or /health)."""
    today_str = get_current_ist_date().isoformat()
    db = database.SessionLocal()
    try:
        return await dispatch_whatsapp_alerts(
            db=db,
            target_date=today_str,
            dry_run=not config.has_whatsapp(),
        )
    except Exception as exc:
        logger.warning("[Daily Alert Check] Skipped due to error: %s", exc)
        return None
    finally:
        db.close()
