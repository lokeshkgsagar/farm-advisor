"""
Meta WhatsApp Cloud API Webhook Connector & Local Simulator.
Handles:
- Webhook Verification (GET /api/whatsapp/webhook)
- Incoming Message Handler (POST /api/whatsapp/webhook)
  * Location messages (type == "location"): saves lat/lon, reverse-geocodes district/taluk via Nominatim, confirms in user's language
  * Text messages: enforces location capture for location-dependent queries, calls live Gemini with weather + APMC context
  * Audio / Voice notes: downloads audio, transcribes via Sarvam saaras:v4 (mode=codemix + agri keyterms), calls live Gemini in detected language, replies with OGG/Opus voice note + localized summary
  * Image attachments: downloads photo, runs live Gemini Vision (prompt before image, auto-classifies leaf/disease vs bottle/label vs blurry), replies in user's language
- Local Simulation (POST /api/whatsapp/simulate)
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import config
import database
import language_config
import location_service
import models
import scheme_service
from routers import scan, voice
from services import demand_intelligence

logger = logging.getLogger("whatsapp_bot")
router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])

GRAPH_API_VERSION = "v26.0"
WHATSAPP_API_VERSION = GRAPH_API_VERSION

LOCATION_DEPENDENT_KEYWORDS = [
    # English
    "weather", "rain", "forecast", "temperature", "humidity", "wind", "climate",
    "disease", "blight", "pest", "spot", "rot", "wilt", "fungus", "insect", "worm", "borer",
    "leaf", "yellowing", "mandi", "apmc", "price", "rate", "market", "quintal", "sell",
    "soil", "ph", "loam", "clay", "irrigation", "spray", "sow", "harvest",
    # Kannada
    "ಮಳೆ", "ಹವಾಮಾನ", "ತಾಪಮಾನ", "ಬಿಸಿಲು", "ರೋಗ", "ಕೀಟ", "ಚುಕ್ಕೆ", "ಎಲೆ", "ಕೊಳೆ",
    "ದರ", "ಬೆಲೆ", "ಮಂಡಿ", "ಮಾರುಕಟ್ಟೆ", "ಮಣ್ಣು", "ನೀರು", "ಸಿಂಪರಣೆ", "ಕೊಯ್ಲು",
    # Hindi / Marathi
    "मौसम", "बारिश", "तापमान", "रोग", "कीट", "ब्लाइट", "पत्ती", "पत्ते", "फफूंद",
    "भाव", "दाम", "मंडी", "बाजार", "मिट्टी", "सिंचाई", "खाद", "पाऊस", "हवामान",
    "माती", "फवारणी", "कापणी", "पीक",
    # Telugu
    "వర్షం", "వాతావరణం", "ఉష్ణోగ్రత", "తెగులు", "పురుగు", "ఆకు", "ధర", "మార్కెట్",
    "మండి", "నేల", "మట్టి", "నీరు",
    # Tamil
    "மழை", "வானிலை", "நோய்", "பூச்சி", "இலை", "விலை", "சந்தை", "மண்", "நீர்",
]

LOCATION_ASK_MESSAGES = {
    "kn-IN": (
        "📍 ನಿಮ್ಮ ಪ್ರದೇಶದ ನಿಖರವಾದ ಹವಾಮಾನ, ಬೆಳೆ ರೋಗ ಮತ್ತು APMC ಮಂಡಿ ದರಗಳ ಮಾಹಿತಿಗಾಗಿ ದಯವಿಟ್ಟು ಮೊದಲು ನಿಮ್ಮ *ಲೈವ್ WhatsApp ಲೊಕೇಶನ್ ಪಿನ್* (📎 → Location → Send your current location) ಹಂಚಿಕೊಳ್ಳಿ ಅಥವಾ ನಿಮ್ಮ *ಗ್ರಾಮ / ತಾಲ್ಲೂಕು / ಜಿಲ್ಲೆಯ ಹೆಸರನ್ನು* ಟೈಪ್ ಮಾಡಿ ಕಳುಹಿಸಿ."
    ),
    "hi-IN": (
        "📍 आपके क्षेत्र के सटीक मौसम, फसल रोग और APMC मंडी भाव की जानकारी देने के लिए कृपया पहले अपना *लाइव WhatsApp लोकेशन पिन* (📎 → Location → Send your current location) भेजें या अपने *गाँव / तहसील / जिले का नाम* लिखकर भेजें।"
    ),
    "te-IN": (
        "📍 మీ ప్రాంతానికి సంబంధించిన ఖచ్చితమైన వాతావరణం, పంట తెగులు మరియు APMC మండి ధరల కోసం దయచేసి ముందుగా మీ *లైవ్ WhatsApp లొకేషన్ పిన్* (📎 → Location → Send your current location) షేర్ చేయండి లేదా మీ *గ్రామం / మండలం / జిల్లా పేరు* పంపండి."
    ),
    "ta-IN": (
        "📍 உங்கள் பகுதியின் துல்லியமான வானிலை, பயிர் நோய் மற்றும் APMC சந்தை விலை விவரங்களுக்கு தயவுசெய்து முதலில் உங்கள் *நேரலை WhatsApp இருப்பிடத்தை* (📎 → Location → Send your current location) பகிரவும் அல்லது உங்கள் *கிராமம் / தாலுகா / மாவட்டத்தின் பெயரை* அனுப்பவும்."
    ),
    "mr-IN": (
        "📍 तुमच्या भागातील अचूक हवामान, पीक रोग आणि APMC बाजार भावासाठी कृपया आधी तुमचे *लाइव्ह WhatsApp लोकेशन पिन* (📎 → Location → Send your current location) शेअर करा किंवा तुमच्या *गाव / तालुका / जिल्ह्याचे नाव* पाठवा."
    ),
    "ml-IN": (
        "📍 നിങ്ങളുടെ പ്രദേശത്തെ കൃത്യമായ കാലാവസ്ഥ, വിള രോഗങ്ങൾ, APMC മാർക്കറ്റ് വിലകൾ എന്നിവയ്ക്കായി ദയവായി ആദ്യം നിങ്ങളുടെ *ലൈവ് WhatsApp ലൊക്കേഷൻ പിൻ* (📎 → Location → Send your current location) പങ്കിടുക അല്ലെങ്കിൽ *ഗ്രാമം / താലൂക്ക് / ജില്ലയുടെ പേര്* അയയ്ക്കുക."
    ),
    "bn-IN": (
        "📍 আপনার এলাকার সঠিক আবহাওয়া, ফসলের রোগ এবং APMC মান্ডি দর জানতে অনুগ্রহ করে প্রথমে আপনার *লাইভ WhatsApp লোকেশন পিন* (📎 → Location → Send your current location) শেয়ার করুন অথবা আপনার *গ্রাম / ব্লক / জেলার নাম* লিখে পাঠান।"
    ),
    "gu-IN": (
        "📍 તમારા વિસ્તારના સચોટ હવામાન, પાકના રોગો અને APMC મંડીના ભાવ જાણવા માટે કૃપા કરીને પહેલા તમારો *લાઇવ WhatsApp લોકેશન પિન* (📎 → Location → Send your current location) શેર કરો અથવા તમારા *ગામ / તાલુકા / જિલ્લાનું નામ* લખીને મોકલો."
    ),
    "pa-IN": (
        "📍 ਆਪਣੇ ਇਲਾਕੇ ਦੇ ਸਹੀ ਮੌਸਮ, ਫ਼ਸਲਾਂ ਦੀਆਂ ਬਿਮਾਰੀਆਂ ਅਤੇ APMC ਮੰਡੀ ਭਾਅ ਜਾਣਨ ਲਈ ਕਿਰਪਾ ਕਰਕੇ ਪਹਿਲਾਂ ਆਪਣਾ *ਲਾਈਵ WhatsApp ਲੋਕੇਸ਼ਨ ਪਿੰਨ* (📎 → Location → Send your current location) ਸਾਂਝਾ ਕਰੋ ਜਾਂ ਆਪਣੇ *ਪਿੰਡ / ਤਹਿਸੀਲ / ਜ਼ਿਲ੍ਹੇ ਦਾ ਨਾਮ* ਲਿਖ ਕੇ ਭੇਜੋ।"
    ),
    "en-IN": (
        "📍 To give you accurate local weather, crop disease, soil, and nearby APMC mandi advice, please share your *live WhatsApp Location pin* (📎 → Location → Send your current location) or reply with your *village / taluk / district name* first."
    ),
}

LOCATION_SAVED_MESSAGES = {
    "kn-IN": "✅ ನಿಮ್ಮ ಲೊಕೇಶನ್ ಉಳಿಸಲಾಗಿದೆ: *{loc}* ({lat:.4f}, {lon:.4f}). ಇನ್ನು ಮುಂದೆ ನಿಮ್ಮ ಪ್ರದೇಶಕ್ಕೆ ತಕ್ಕಂತೆ ಹವಾಮಾನ, ಬೆಳೆ ರೋಗ ಮತ್ತು ಮಂಡಿ ಸಲಹೆಗಳನ್ನು ನೀಡಲಾಗುವುದು.",
    "hi-IN": "✅ आपकी लोकेशन सेव हो गई है: *{loc}* ({lat:.4f}, {lon:.4f})। अब आपको आपके क्षेत्र के अनुसार मौसम, फसल रोग और मंडी सलाह मिलेगी।",
    "te-IN": "✅ మీ లొకేషన్ సేవ్ చేయబడింది: *{loc}* ({lat:.4f}, {lon:.4f}). ఇకపై మీ ప్రాంతానికి తగిన వాతావరణం, పంట మరియు మండి సలహాలు అందుతాయి.",
    "ta-IN": "✅ உங்கள் இருப்பிடம் சேமிக்கப்பட்டது: *{loc}* ({lat:.4f}, {lon:.4f}). இனி உங்கள் பகுதிக்கேற்ற வானிலை, பயிர் மற்றும் சந்தை ஆலோசனைகள் வழங்கப்படும்.",
    "mr-IN": "✅ तुमचे लोकेशन सेव्ह केले आहे: *{loc}* ({lat:.4f}, {lon:.4f}). आता तुमच्या भागाप्रमाणे हवामान, पीक रोग आणि बाजार सल्ला दिला जाईल.",
    "ml-IN": "✅ നിങ്ങളുടെ ലൊക്കേഷൻ സേവ് ചെയ്തിട്ടുണ്ട്: *{loc}* ({lat:.4f}, {lon:.4f}). ഇനി നിങ്ങളുടെ പ്രദേശത്തിന് അനുയോജ്യമായ കാലാവസ്ഥ, വിള രോഗങ്ങൾ, മാർക്കറ്റ് ഉപദേശങ്ങൾ എന്നിവ ലഭിക്കും.",
    "bn-IN": "✅ আপনার লোকেশন সেভ করা হয়েছে: *{loc}* ({lat:.4f}, {lon:.4f})। এখন থেকে আপনার এলাকার আবহাওয়া, ফসলের রোগ ও মান্ডির পরামর্শ দেওয়া হবে।",
    "gu-IN": "✅ તમારું લોકેશન સેવ થઈ ગયું છે: *{loc}* ({lat:.4f}, {lon:.4f}). હવેથી તમારા વિસ્તાર મુજબ હવામાન, પાક રોગ અને મંડીની સલાહ મળશે.",
    "pa-IN": "✅ ਤੁਹਾਡੀ ਲੋਕੇਸ਼ਨ ਸੇਵ ਹੋ ਗਈ ਹੈ: *{loc}* ({lat:.4f}, {lon:.4f})। ਹੁਣ ਤੁਹਾਨੂੰ ਤੁਹਾਡੇ ਇਲਾਕੇ ਮੁਤਾਬਕ ਮੌਸਮ, ਫ਼ਸਲਾਂ ਅਤੇ ਮੰਡੀ ਦੀ ਸਲਾਹ ਮਿਲੇਗੀ।",
    "en-IN": "✅ Your location has been saved: *{loc}* ({lat:.4f}, {lon:.4f}). All future weather, crop disease, soil, and mandi advisories will be tailored to your area.",
}

VOICE_SUMMARY_HEADERS = {
    "kn-IN": ("🎙️ *ಕೃಷಿ ಮಿತ್ರ ಧ್ವನಿ ಸಲಹೆ*", "ಪ್ರಶ್ನೆ", "ಸಲಹೆ"),
    "hi-IN": ("🎙️ *कृषि मित्र वॉइस सलाह*", "प्रश्न", "सलाह"),
    "te-IN": ("🎙️ *కృషి మిత్ర వాయిస్ సలహా*", "ప్రశ్న", "సలహా"),
    "ta-IN": ("🎙️ *கிருஷி மித்ரா குரல் ஆலோசனை*", "கேள்வி", "ஆலோசனை"),
    "mr-IN": ("🎙️ *कृषी मित्र व्हॉइस सल्ला*", "प्रश्न", "सल्ला"),
    "ml-IN": ("🎙️ *കൃഷി മിത്ര വോയ്‌സ് ഉപദേശം*", "ചോദ്യം", "ഉപദേശം"),
    "bn-IN": ("🎙️ *কৃষি মিত্র ভয়েস পরামর্শ*", "প্রশ্ন", "পরামর্শ"),
    "gu-IN": ("🎙️ *કૃષિ મિત્ર વૉઇસ સલાહ*", "પ્રશ્ન", "સલાહ"),
    "pa-IN": ("🎙️ *ਕ੍ਰਿਸ਼ੀ ਮਿੱਤਰ ਵੌਇਸ ਸਲਾਹ*", "ਸਵਾਲ", "ਸਲਾਹ"),
    "en-IN": ("🎙️ *KrishiMitra Voice Advisory*", "Query", "Advisory"),
}

ERROR_MESSAGES = {
    "kn-IN": "⚠️ ಕ್ಷಮಿಸಿ, ಲೈವ್ AI ಸೇವೆಯಲ್ಲಿ ತಾತ್ಕಾಲಿಕ ದೋಷ ಉಂಟಾಗಿದೆ. ದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
    "hi-IN": "⚠️ क्षमा करें, लाइव AI सेवा में अस्थायी त्रुटि हुई है। कृपया थोड़ी देर बाद फिर प्रयास करें।",
    "te-IN": "⚠️ క్షమించండి, లైవ్ AI సేవలో తాత్కాలిక లోపం ఏర్పడింది. దయచేసి కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
    "ta-IN": "⚠️ மன்னிக்கவும், நேரலை AI சேவையில் தற்காலிக பிழை ஏற்பட்டுள்ளது. சிறிது நேரம் கழித்து மீண்டும் முயற்சிக்கவும்.",
    "mr-IN": "⚠️ क्षमस्व, लाइव्ह AI सेवेमध्ये तात्पुरती तांत्रिक अडचण आली आहे. कृपया थोड्या वेळाने पुन्हा प्रयत्न करा.",
    "ml-IN": "⚠️ ക്ഷമിക്കണം, ലൈവ് AI സേവനത്തിൽ താൽക്കാലിക പിശക് ഉണ്ടായി. ദയവായി അല്പസമയത്തിന് ശേഷം വീണ്ടും ശ്രമിക്കുക.",
    "bn-IN": "⚠️ দুঃখিত, লাইভ AI পরিষেবায় সাময়িক ত্রুটি হয়েছে। অনুগ্রহ করে কিছুক্ষণ পরে আবার চেষ্টা করুন।",
    "gu-IN": "⚠️ માફ કરશો, લાઇવ AI સેવામાં અસ્થાયી ખામી આવી છે. કૃપા કરીને થોડી વાર પછી ફરી પ્રયાસ કરો.",
    "pa-IN": "⚠️ ਮਾਫ਼ ਕਰਨਾ, ਲਾਈਵ AI ਸੇਵਾ ਵਿੱਚ ਅਸਥਾਈ ਤਕਨੀਕੀ ਖਰਾਬੀ ਆਈ ਹੈ। ਕਿਰਪਾ ਕਰਕੇ ਥੋੜ੍ਹੀ ਦੇਰ ਬਾਅਦ ਦੁਬਾਰਾ ਕੋਸ਼ਿਸ਼ ਕਰੋ।",
    "en-IN": "⚠️ Sorry, the live AI advisory service encountered an error. Please try again in a moment.",
}

RESEND_MEDIA_MESSAGES = {
    "kn-IN": "📷/🎤 ಕ್ಷಮಿಸಿ, ನಿಮ್ಮ ಫೋಟೋ ಅಥವಾ ಧ್ವನಿ ಸಂದೇಶವನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಸ್ಪಷ್ಟವಾಗಿ ಮತ್ತೆ ಕಳುಹಿಸಿ.",
    "hi-IN": "📷/🎤 क्षमा करें, आपका फोटो या वॉइस संदेश प्राप्त नहीं हो सका। कृपया फिर से स्पष्ट भेजें।",
    "te-IN": "📷/🎤 క్షమించండి, మీ ఫోటో లేదా వాయిస్ సందేశం అందలేదు. దయచేసి మళ్లీ స్పష్టంగా పంపండి.",
    "ta-IN": "📷/🎤 மன்னிக்கவும், உங்கள் புகைப்படம் அல்லது குரல் செய்தியைப் பெற முடியவில்லை. தயவுசெய்து மீண்டும் அனுப்பவும்.",
    "mr-IN": "📷/🎤 क्षमस्व, तुमचा फोटो किंवा व्हॉइस संदेश मिळू शकला नाही. कृपया पुन्हा स्पष्ट पाठवा.",
    "ml-IN": "📷/🎤 ക്ഷമിക്കണം, നിങ്ങളുടെ ഫോട്ടോയോ വോയ്‌സ് സന്ദേശമോ വായിക്കാൻ കഴിഞ്ഞില്ല. ദയവായി വ്യക്തമായി വീണ്ടും അയയ്ക്കുക.",
    "bn-IN": "📷/🎤 দুঃখিত, আপনার ছবি বা ভয়েস মেসেজটি স্পষ্টভাবে পড়া যায়নি। অনুগ্রহ করে আবার স্পষ্টভাবে পাঠান।",
    "gu-IN": "📷/🎤 માફ કરશો, તમારો ફોટો અથવા વૉઇસ મેસેજ સ્પષ્ટ રીતે વાંચી શકાયો નથી. કૃપા કરીને ફરીથી સ્પષ્ટ મોકલો.",
    "pa-IN": "📷/🎤 ਮਾਫ਼ ਕਰਨਾ, ਤੁਹਾਡੀ ਫੋਟੋ ਜਾਂ ਵੌਇਸ ਸੁਨੇਹਾ ਸਪਸ਼ਟ ਨਹੀਂ ਪੜ੍ਹਿਆ ਜਾ ਸਕਿਆ। ਕਿਰਪਾ ਕਰਕੇ ਦੁਬਾਰਾ ਸਪਸ਼ਟ ਭੇਜੋ।",
    "en-IN": "📷/🎤 Sorry, we could not download or read your media file. Please resend a clear photo or voice note.",
}


class WhatsAppSimulateRequest(BaseModel):
    type: str = Field(default="text", description="Message type: text, audio, image, or location")
    text: Optional[str] = Field(default=None, description="User query text")
    query: Optional[str] = Field(default=None, description="Alias for text")
    from_number: Optional[str] = Field(default="919876543210", alias="from", description="Sender WhatsApp phone number")
    caption: Optional[str] = Field(default=None, description="Image caption or specific question")
    audio_base64: Optional[str] = Field(default=None, description="Base64 encoded audio bytes")
    image_base64: Optional[str] = Field(default=None, description="Base64 encoded image bytes")
    latitude: Optional[float] = Field(default=None, description="Latitude for simulated location message")
    longitude: Optional[float] = Field(default=None, description="Longitude for simulated location message")
    location_name: Optional[str] = Field(default=None, description="Optional location label")
    button_id: Optional[str] = Field(default=None, description="Optional interactive button reply ID")
    interactive: Optional[Dict[str, Any]] = Field(default=None, description="Optional raw interactive payload")
    simulated_transcript: Optional[str] = Field(default=None, description="Optional transcript for UI simulator voice-note presets")
    entry: Optional[List[Dict[str, Any]]] = Field(default=None, description="Standard Meta Graph API webhook entry payload")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


def is_location_dependent_query(text: str) -> bool:
    """Return True if the query depends on local weather, crop disease, mandi rate, or soil."""
    if not text:
        return False
    low = text.lower()
    return any(kw in low for kw in LOCATION_DEPENDENT_KEYWORDS)


async def _try_resolve_place_from_text(text: str) -> Optional[Dict[str, Any]]:
    """
    Attempt to interpret a user message as a village/taluk/district location reply
    when the user has no saved location yet.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    # Strip common conversational prefixes
    prefixes = [
        r"^(my\s+(village|town|city|taluk|district|location|place)\s*(is|:)?\s*)",
        r"^(i\s+(am\s+from|live\s+in|stay\s+in)\s+)",
        r"^(location\s*:\s*)",
        r"^(from\s+)",
        r"^(ನನ್ನ\s*(ಊರು|ಜಿಲ್ಲೆ|ತಾಲ್ಲೂಕು)\s*)",
        r"^(मेरा\s*(गांव|जिला|शहर)\s*)",
    ]
    candidate = cleaned
    for pat in prefixes:
        candidate = re.sub(pat, "", candidate, flags=re.IGNORECASE).strip()

    # Do not treat multi-word farm questions as place names
    if "?" in candidate or len(candidate.split()) > 5:
        return None
    if any(kw in candidate.lower() for kw in LOCATION_DEPENDENT_KEYWORDS):
        return None

    return await location_service.geocode_place_nominatim(candidate)


def format_scan_result_for_whatsapp(scan_data: Dict[str, Any], language: str = "en-IN") -> str:
    """
    Format live Gemini Vision output into clean WhatsApp text in the farmer's native language.
    Never injects hardcoded/fake dosages.
    """
    result = scan_data.get("result", {})

    # 1. Blurry / unreadable check
    if result.get("is_blurry_or_unreadable") or scan_data.get("mode") == "blurry":
        retake_msg = result.get("retake_photo_message") or result.get("formatted_whatsapp_reply")
        if retake_msg:
            return retake_msg

    mode = scan_data.get("mode", "crop")

    # 1b. Bhoomi RTC (Pahani) Auto-Fill confirmation
    if mode == "rtc" or result.get("is_bhoomi_rtc"):
        prof = result.get("profile_updated") or {}
        acres = prof.get("land_acres", result.get("rtc_acres", 0.0))
        guntas = prof.get("land_guntas", result.get("rtc_guntas", 0.0))
        hectares = prof.get("land_hectares", 0.0)
        cat = (prof.get("farmer_category") or "").replace("_", " ").title()
        rtc_lines = [
            "📜 *Bhoomi RTC (Pahani) Verified & Profile Updated!*",
            f"• *Land Extent:* {acres:g} Acres {guntas:g} Guntas ({hectares:.2f} ha)",
        ]
        if cat:
            rtc_lines.append(f"• *Farmer Category:* {cat}")
        if result.get("rtc_survey_number"):
            rtc_lines.append(f"• *Survey / Hissa No.:* {result['rtc_survey_number']}")
        if result.get("rtc_owner_name"):
            rtc_lines.append(f"• *Pattadar / Owner:* {result['rtc_owner_name']}")
        if result.get("rtc_checklist_marked"):
            rtc_lines.append("• *Checklist Updated:* ✅ Digitally Signed RTC marked ready across schemes")
        rtc_lines.append("\nReply *schemes* anytime to see your eligible subsidies & pending documents.")
        return "\n".join(rtc_lines)

    # 2. Prefer Gemini's native-language formatted_whatsapp_reply when rich & present
    formatted = (result.get("formatted_whatsapp_reply") or "").strip()
    if formatted:
        return formatted

    # 3. Fallback structural formatting purely from Gemini's JSON output
    lines = []
    if result.get("direct_answer_to_question"):
        lines.append(f"💬 {result['direct_answer_to_question']}\n")

    if mode == "disease":
        lines.append("🌿 *KrishiMitra Crop Diagnosis*")
        if result.get("detected_crop"):
            lines.append(f"• *Crop:* {result['detected_crop']}")
        if result.get("disease_name"):
            lines.append(f"• *Disease/Pest:* {result['disease_name']}")
        if result.get("severity"):
            lines.append(f"• *Severity:* {result['severity']}")
        if result.get("symptoms"):
            lines.append(f"\n🔍 *Symptoms:* {result['symptoms']}")
        if result.get("cause"):
            lines.append(f"\n🌦️ *Cause (Weather-Linked):* {result['cause']}")
        if result.get("organic_treatments"):
            lines.append("\n🌱 *Organic Treatment:*")
            for o in result["organic_treatments"]:
                lines.append(f"  - {o}")
        if result.get("chemical_treatments"):
            lines.append("\n🧪 *Chemical Treatment & Dosage:*")
            for c in result["chemical_treatments"]:
                lines.append(f"  - {c}")
        if result.get("spray_frequency"):
            lines.append(f"\n⏱️ *Spray Frequency:* {result['spray_frequency']}")

    elif mode == "agrochemical":
        lines.append("🧪 *KrishiMitra Agrochemical Guide*")
        if result.get("product_name"):
            lines.append(f"• *Product:* {result['product_name']}")
        if result.get("active_ingredient"):
            lines.append(f"• *Active Ingredient / NPK:* {result['active_ingredient']}")
        if result.get("purpose"):
            lines.append(f"\n🎯 *Uses:* {result['purpose']}")
        dosage = result.get("dosage")
        if isinstance(dosage, dict) and any(dosage.values()):
            lines.append("\n💧 *Dosage & Using Method:*")
            if dosage.get("per_litre"):
                lines.append(f"  - Per Litre: {dosage['per_litre']}")
            if dosage.get("per_knapsack_15L"):
                lines.append(f"  - Per 15L Knapsack: {dosage['per_knapsack_15L']}")
            if dosage.get("per_barrel_200L"):
                lines.append(f"  - Per 200L Barrel: {dosage['per_barrel_200L']}")
            if dosage.get("per_acre"):
                lines.append(f"  - Per Acre: {dosage['per_acre']}")
        if result.get("using_method") or result.get("application_method"):
            lines.append(f"• *Method:* {result.get('using_method') or result.get('application_method')}")
        if result.get("safety_cautions"):
            lines.append("\n⚠️ *Safety Cautions:*")
            for s in result["safety_cautions"]:
                lines.append(f"  - {s}")

    elif mode == "soil":
        lines.append("⛰️ *KrishiMitra Soil Analysis*")
        if result.get("soil_type"):
            lines.append(f"• *Soil Type:* {result['soil_type']}")
        if result.get("ranked_suitable_crops"):
            lines.append("\n🌾 *Suitable Crops:*")
            for c in result["ranked_suitable_crops"][:5]:
                if isinstance(c, dict):
                    lines.append(f"  - *{c.get('crop', '')}:* {c.get('reason', '')}")
        if result.get("amendments_recommended"):
            lines.append("\n🧪 *Amendments:*")
            for a in result["amendments_recommended"][:4]:
                lines.append(f"  - {a}")

    else:
        lines.append(f"🌱 *KrishiMitra Crop Guide: {result.get('detected_crop', '')}*")
        for step in (result.get("cultivation_steps") or [])[:5]:
            lines.append(f"  - {step}")

    return "\n".join(lines).strip() or ERROR_MESSAGES.get(language, ERROR_MESSAGES["en-IN"])


def convert_audio_to_ogg_opus(input_audio_bytes: bytes) -> bytes:
    """
    Convert audio bytes (WAV/MP3/WebM) to mono audio/ogg (Opus codec, 24k bitrate, <= 512 KB)
    so WhatsApp renders the native inline voice-note player bubble.
    """
    if not input_audio_bytes:
        return b""

    if input_audio_bytes.startswith(b"OggS") and len(input_audio_bytes) <= 512 * 1024:
        return input_audio_bytes

    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        logger.warning("[Audio Converter] ffmpeg not found in PATH; falling back to raw audio bytes")
        return input_audio_bytes

    input_file = None
    output_file = None
    t0 = time.perf_counter()
    try:
        suffix = ".wav"
        if input_audio_bytes.startswith(b"\xff\xfb") or input_audio_bytes.startswith(b"ID3"):
            suffix = ".mp3"
        elif input_audio_bytes.startswith(b"\x1aE\xdf\xa3"):
            suffix = ".webm"

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as in_f:
            in_f.write(input_audio_bytes)
            input_file = in_f.name

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as out_f:
            output_file = out_f.name

        cmd = [
            ffmpeg_path, "-y", "-i", input_file,
            "-c:a", "libopus", "-ac", "1", "-b:a", "24k",
            output_file,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=6)
        elapsed = time.perf_counter() - t0
        if res.returncode == 0 and os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            with open(output_file, "rb") as f:
                converted_bytes = f.read()
            logger.info("[Audio Converter] ffmpeg converted %d -> %d bytes in %.2fs", len(input_audio_bytes), len(converted_bytes), elapsed)
            return converted_bytes
        logger.warning("[Audio Converter] ffmpeg conversion failed (code %s in %.2fs)", res.returncode, elapsed)
    except Exception as e:
        logger.error("[Audio Converter] Exception during ffmpeg conversion: %s", e)
    finally:
        for fpath in [input_file, output_file]:
            if fpath and os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception:
                    pass

    return input_audio_bytes


async def mark_whatsapp_message_read(message_id: str) -> Optional[Dict[str, Any]]:
    """Send read receipt to Meta WhatsApp Cloud API."""
    if not config.has_whatsapp():
        return {"status": "simulated", "message_id": message_id, "read": True}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"messaging_product": "whatsapp", "status": "read", "message_id": message_id}
    try:
        timeout = httpx.Timeout(connect=2.5, read=5.0, write=5.0, pool=6.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        logger.warning("[WhatsApp] Failed sending read receipt for %s: %s", message_id, exc)
        return None


async def upload_whatsapp_media(audio_bytes: bytes, mime_type: str = "audio/mpeg") -> Optional[str]:
    """Upload media binary to Meta WhatsApp Cloud API."""
    byte_len = len(audio_bytes) if audio_bytes else 0
    if not config.has_whatsapp() or not audio_bytes:
        logger.warning(
            "[WhatsApp Media Upload] Skipped upload (has_whatsapp=%s, byte_len=%d, mime_type=%s)",
            config.has_whatsapp(), byte_len, mime_type,
        )
        print(
            f"[WhatsApp Media Upload SKIP] has_whatsapp={config.has_whatsapp()} | byte_len={byte_len} | mime_type={mime_type}",
            flush=True,
        )
        return None
    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/media"
    headers = {"Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}"}
    filename = "reply.mp3" if mime_type == "audio/mpeg" else "voice_reply.ogg"
    files = {"file": (filename, audio_bytes, mime_type)}
    data = {"messaging_product": "whatsapp", "type": mime_type}
    timeout = httpx.Timeout(connect=3.0, read=12.0, write=12.0, pool=15.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, files=files, data=data)
            resp_text = resp.text[:300]
            logger.info("[WhatsApp Media Upload] HTTP %s | byte_len=%d | body=%s", resp.status_code, byte_len, resp_text)
            print(
                f"[WhatsApp Media Upload] HTTP {resp.status_code} | byte_len={byte_len} | mime_type={mime_type} | body={resp_text}",
                flush=True,
            )
            resp.raise_for_status()
            resp_json = resp.json()
            media_id = resp_json.get("id")
            if not media_id:
                logger.warning("[WhatsApp Media Upload] Missing media_id in response (byte_len=%d): %s", byte_len, resp_text)
                print(
                    f"[WhatsApp Media Upload ERROR] Missing media_id | byte_len={byte_len} | status={resp.status_code} | body={resp_text}",
                    flush=True,
                )
            return media_id if media_id else None
    except Exception as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", "N/A")
        resp_body = getattr(getattr(exc, "response", None), "text", "N/A")
        logger.error(
            "[WhatsApp Media Upload ERROR] byte_len=%d | mime_type=%s | status=%s | body=%s | exc=%s",
            byte_len, mime_type, status_code, resp_body, exc, exc_info=True,
        )
        print(
            f"[WhatsApp Media Upload ERROR] byte_len={byte_len} | mime_type={mime_type} | status={status_code} | body={resp_body} | exc={type(exc).__name__}: {exc}",
            flush=True,
        )
        return None


async def send_whatsapp_audio(
    recipient_phone: str,
    media_id: str,
    is_voice_ogg: bool = False,
) -> Dict[str, Any]:
    """Send audio message to recipient via Meta WhatsApp Cloud API."""
    if not config.has_whatsapp():
        return {"status": "simulated", "recipient": recipient_phone, "audio_media_id": media_id}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    audio_obj: Dict[str, Any] = {"id": media_id}
    if is_voice_ogg:
        audio_obj["voice"] = True
    payload = {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "audio",
        "audio": audio_obj,
    }
    try:
        timeout = httpx.Timeout(connect=2.5, read=7.0, write=7.0, pool=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp_text = resp.text[:300]
            logger.info("[WhatsApp Audio Send] HTTP %s | media_id=%s | body=%s", resp.status_code, media_id, resp_text)
            print(
                f"[WhatsApp Audio Send] HTTP {resp.status_code} | media_id={media_id} | to={recipient_phone} | body={resp_text}",
                flush=True,
            )
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", "N/A")
        resp_body = getattr(getattr(exc, "response", None), "text", "N/A")
        logger.error(
            "[WhatsApp Audio Send ERROR] recipient=%s | media_id=%s | status=%s | body=%s | exc=%s",
            recipient_phone, media_id, status_code, resp_body, exc, exc_info=True,
        )
        print(
            f"[WhatsApp Audio Send ERROR] recipient={recipient_phone} | media_id={media_id} | status={status_code} | body={resp_body} | exc={type(exc).__name__}: {exc}",
            flush=True,
        )
        return {"sent": False, "media_id": media_id, "status": status_code, "error": str(exc)}


async def send_whatsapp_text(recipient_phone: str, text: str) -> Dict[str, Any]:
    """Send text message to recipient via Meta WhatsApp Cloud API."""
    if not config.has_whatsapp():
        return {"status": "simulated", "recipient": recipient_phone, "message": text}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": recipient_phone,
        "type": "text",
        "text": {"body": text},
    }
    try:
        timeout = httpx.Timeout(connect=2.5, read=7.0, write=7.0, pool=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        logger.warning("[WhatsApp] Failed sending text message to %s: %s", recipient_phone, exc)
        return {"sent": False, "error": str(exc)}


MIME_TO_EXT = {
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/amr": ".amr",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
}

GREETING_TRIGGERS = {
    "hi", "hello", "namaskara", "namaste", "reset", "update profile",
    "start", "hey", "ನಮಸ್ಕಾರ", "नमस्ते",
}
PROFILE_ONBOARDING_TRIGGERS = {
    "profile", "land", "schemes", "scheme", "rtc", "register",
    "my profile", "my schemes", "ಯೋಜನೆ", "ಪ್ರೊಫೈಲ್", "ಪಹಣಿ",
}
RTC_3STEP_TRIGGERS = {
    "profile", "rtc", "schemes", "register",
    "my profile", "ಯೋಜನೆ", "ಪ್ರೊಫೈಲ್", "ಪಹಣಿ",
}
RTC_3STEP_RESTART_TRIGGERS = {
    "profile", "rtc", "register", "update profile", "my profile",
    "ಪ್ರೊಫೈಲ್", "ಪಹಣಿ",
}

STATE_TO_LANGUAGE = dict(language_config.STATE_DEFAULT_LANGUAGE)

STAGE1_LOCATION_PROMPTS = {
    "en-IN": (
        "🙏 Namaskara! Welcome to KrishiMitra Farm Advisor.\n"
        "Please send a *voice note*, type, or share your *GPS location pin* telling me your "
        "*current village, district, or state* (e.g., 'Shivamogga, Karnataka' or 'Pune, Maharashtra')."
    ),
    "kn-IN": (
        "🙏 ನಮಸ್ಕಾರ! ಕೃಷಿ ಮಿತ್ರ ಫಾರ್ಮ್ ಅಡ್ವೈಸರ್‌ಗೆ ಸ್ವಾಗತ.\n"
        "ದಯವಿಟ್ಟು ನಿಮ್ಮ *ಪ್ರಸ್ತುತ ಗ್ರಾಮ, ಜಿಲ್ಲೆ ಅಥವಾ ರಾಜ್ಯದ ಹೆಸರನ್ನು* *ಧ್ವನಿ ಸಂದೇಶ (Voice Note)*, "
        "ಪಠ್ಯ ಅಥವಾ *GPS ಲೊಕೇಶನ್ ಪಿನ್* ಮೂಲಕ ತಿಳಿಸಿ (ಉದಾ: 'Shivamogga, Karnataka')."
    ),
    "hi-IN": (
        "🙏 नमस्ते! कृषि मित्र फार्म एडवाइजर में आपका स्वागत है।\n"
        "कृपया *वॉइस नोट*, टेक्स्ट या *GPS लोकेशन पिन* द्वारा अपना *वर्तमान गाँव, जिला या राज्य* बताएं "
        "(जैसे 'Pune, Maharashtra' या 'Lucknow, Uttar Pradesh')।"
    ),
}

NATIVE_ONBOARDING_PROMPTS = {
    "kn-IN": (
        "📍 ನಿಮ್ಮ ಸ್ಥಳ *{district}, {state}* ಎಂದು ಗುರುತಿಸಲಾಗಿದೆ. "
        "ನೀವು *ಕನ್ನಡ* ಭಾಷೆಯಲ್ಲಿ ಮುಂದುವರಿಯಲು ಬಯಸುವಿರಾ? ಅಥವಾ ಧ್ವನಿ ಸಂದೇಶದ ಮೂಲಕ ಬೇರೆ ಭಾಷೆಯ ಹೆಸರನ್ನು ತಿಳಿಸಿ."
    ),
    "mr-IN": (
        "📍 तुमचे ठिकाण *{district}, {state}* म्हणून ओळखले गेले आहे. "
        "तुम्हाला *मराठी* भाषेत पुढे जायचे आहे का? किंवा व्हॉइस मेसेजद्वारे दुसऱ्या भाषेचे नाव सांगा."
    ),
    "te-IN": (
        "📍 మీ స్థానం *{district}, {state}* గా గుర్తించబడింది. "
        "మీరు *తెలుగు* భాషలో కొనసాగాలనుకుంటున్నారా? లేదా వాయిస్ మెసేజ్ ద్వారా మరో భాష పేరు చెప్పండి."
    ),
    "ta-IN": (
        "📍 உங்கள் இடம் *{district}, {state}* என கண்டறியப்பட்டது. "
        "நீங்கள் *தமிழ்* மொழியில் தொடர விரும்புகிறீர்களா? அல்லது குரல் செய்தி மூலம் வேறு மொழியின் பெயரைச் சொல்லுங்கள்."
    ),
    "hi-IN": (
        "📍 आपका स्थान *{district}, {state}* के रूप में पहचाना गया है। "
        "क्या आप *हिन्दी* में जारी रखना चाहते हैं? या वॉइस नोट में किसी अन्य भाषा का नाम बताएं।"
    ),
    "ml-IN": (
        "📍 നിങ്ങളുടെ സ്ഥലം *{district}, {state}* ആയി കണ്ടെത്തിയിട്ടുണ്ട്. "
        "നിങ്ങൾക്ക് *മലയാളം* ഭാഷയിൽ തുടരണോ? അല്ലെങ്കിൽ വോയ്‌സ് നോട്ടിൽ മറ്റൊരു ഭാഷയുടെ പേര് പറയുക."
    ),
    "bn-IN": (
        "📍 আপনার স্থান *{district}, {state}* হিসেবে চিহ্নিত হয়েছে। "
        "আপনি কি *বাংলা* ভাষায় এগিয়ে যেতে চান? অথবা ভয়েস নোটে অন্য কোনো ভাষার নাম বলুন।"
    ),
    "gu-IN": (
        "📍 તમારું સ્થળ *{district}, {state}* તરીકે ઓળખાયું છે. "
        "શું તમે *ગુજરાતી* ભાષામાં આગળ વધવા માંગો છો? અથવા વૉઇસ નોટમાં બીજી ભાષાનું નામ જણાવો."
    ),
    "pa-IN": (
        "📍 ਤੁਹਾਡਾ ਸਥਾਨ *{district}, {state}* ਵਜੋਂ ਪਛਾਣਿਆ ਗਿਆ ਹੈ। "
        "ਕੀ ਤੁਸੀਂ *ਪੰਜਾਬੀ* ਭਾਸ਼ਾ ਵਿੱਚ ਜਾਰੀ ਰੱਖਣਾ ਚਾਹੁੰਦੇ ਹੋ? ਜਾਂ ਵੌਇਸ ਨੋਟ ਵਿੱਚ ਕਿਸੇ ਹੋਰ ਭਾਸ਼ਾ ਦਾ ਨਾਮ ਦੱਸੋ।"
    ),
    "en-IN": (
        "📍 Your location has been detected as *{district}, {state}*. "
        "Would you like to continue in *English*, or send another language name in a voice note?"
    ),
}

LANGUAGE_CONFIRMED_THANKS = {
    "kn-IN": "✅ ಧನ್ಯವಾದಗಳು! ನಿಮ್ಮ ಭಾಷೆ *ಕನ್ನಡ* ಎಂದು ಉಳಿಸಲಾಗಿದೆ.",
    "mr-IN": "✅ धन्यवाद! तुमची भाषा *मराठी* म्हणून सेव्ह केली आहे.",
    "te-IN": "✅ ధన్యవాదాలు! మీ భాష *తెలుగు* గా సేవ్ చేయబడింది.",
    "ta-IN": "✅ நன்றி! உங்கள் மொழி *தமிழ்* என சேமிக்கப்பட்டது.",
    "hi-IN": "✅ धन्यवाद! आपकी भाषा *हिन्दी* के रूप में सेव हो गई है।",
    "ml-IN": "✅ നന്ദി! നിങ്ങളുടെ ഭാഷ *മലയാളം* ആയി സേവ് ചെയ്തിട്ടുണ്ട്.",
    "bn-IN": "✅ ধন্যবাদ! আপনার ভাষা *বাংলা* হিসেবে সংরক্ষণ করা হয়েছে।",
    "gu-IN": "✅ આભાર! તમારી ભાષા *ગુજરાતી* તરીકે સાચવવામાં આવી છે.",
    "pa-IN": "✅ ਧੰਨਵਾਦ! ਤੁਹਾਡੀ ਭਾਸ਼ਾ *ਪੰਜਾਬੀ* ਵਜੋਂ ਸੁਰੱਖਿਅਤ ਕੀਤੀ ਗਈ ਹੈ।",
    "en-IN": "✅ Thank you! Your language has been set to *English*.",
}

LANGUAGE_CONFIRMED_MESSAGES = {
    "kn-IN": "✅ ನಿಮ್ಮ ಭಾಷೆ (ಕನ್ನಡ) ಮತ್ತು ಸ್ಥಳವನ್ನು ಉಳಿಸಲಾಗಿದೆ. ಈಗ ನೀವು ಧ್ವನಿ ಸಂದೇಶ ಅಥವಾ ಬೆಳೆ/ಕೀಟನಾಶಕ ಫೋಟೋ ಕಳುಹಿಸಿ ಪ್ರಶ್ನೆ ಕೇಳಬಹುದು.",
    "mr-IN": "✅ तुमची भाषा (मराठी) आणि ठिकाण सेव्ह केले आहे. आता तुम्ही व्हॉइस मेसेज किंवा पिकाचा/औषधाचा फोटो पाठवून प्रश्न विचारू शकता.",
    "te-IN": "✅ మీ భాష (తెలుగు) మరియు స్థానం సేవ్ చేయబడ్డాయి. ఇప్పుడు మీరు వాయిస్ మెసేజ్ లేదా పంట/పురుగుమందు ఫోటో పంపి ప్రశ్న అడగవచ్చు.",
    "ta-IN": "✅ உங்கள் மொழி (தமிழ்) மற்றும் இடம் சேமிக்கப்பட்டது. இப்போது நீங்கள் குரல் செய்தி அல்லது பயிர்/மருந்து புகைப்படம் அனுப்பி கேள்வி கேட்கலாம்.",
    "hi-IN": "✅ आपकी भाषा (हिंदी) और स्थान सेव हो गया है। अब आप कोई भी वॉइस सवाल या फसल/कीटनाशक की फोटो भेज सकते हैं।",
    "ml-IN": "✅ നിങ്ങളുടെ ഭാഷയും (മലയാളം) സ്ഥലവും സേവ് ചെയ്തിട്ടുണ്ട്. ഇപ്പോൾ നിങ്ങൾക്ക് ശബ്ദ സന്ദേശമോ വിളയുടെ/കീടനാശിനിയുടെ ഫോട്ടോയോ അയച്ച് ചോദ്യങ്ങൾ ചോദിക്കാം.",
    "bn-IN": "✅ আপনার ভাষা (বাংলা) এবং অবস্থান সংরক্ষণ করা হয়েছে। এখন আপনি ভয়েস বা ফসলের ছবি পাঠিয়ে প্রশ্ন করতে পারেন।",
    "gu-IN": "✅ તમારી ભાષા (ગુજરાતી) અને સ્થાન સાચવવામાં આવ્યું છે. હવે તમે વૉઇસ અથવા પાકનો ફોટો મોકલીને પ્રશ્ન પૂછી શકો છો.",
    "pa-IN": "✅ ਤੁਹਾਡੀ ਭਾਸ਼ਾ (ਪੰਜਾਬੀ) ਅਤੇ ਸਥਾਨ ਸੁਰੱਖਿਅਤ ਹੋ ਗਿਆ ਹੈ। ਹੁਣ ਤੁਸੀਂ ਵੌਇਸ ਜਾਂ ਫ਼ਸਲ ਦੀ ਫੋਟੋ ਭੇਜ ਕੇ ਸਵਾਲ ਪੁੱਛ ਸਕਦੇ ਹੋ।",
    "en-IN": "✅ Your language (English) and location are set! You can now send any voice question or crop/pesticide photo.",
}

RTC_OWNERSHIP_PROMPTS = {
    "kn-IN": (
        "🌾 *ಭೂಮಿ ದಾಖಲೆ / RTC (ಪಹಣಿ) ವಿವರ (ಹಂತ 1/3)*\n\n"
        "ನಿಮ್ಮ ಹೆಸರಿನಲ್ಲಿ Bhoomi RTC / ಜಮೀನು ದಾಖಲೆ ಇದೆಯೇ? ಕೆಳಗಿನ ಬಟನ್ ಆಯ್ಕೆಮಾಡಿ:"
    ),
    "hi-IN": (
        "🌾 *भूमि रिकॉर्ड / RTC खतौनी विवरण (चरण 1/3)*\n\n"
        "क्या आपके नाम पर जमीन का RTC / खतौनी रिकॉर्ड है? नीचे एक विकल्प चुनें:"
    ),
    "te-IN": (
        "🌾 *భూమి రికార్డులు / RTC వివరాలు (దశ 1/3)*\n\n"
        "మీ పేరు మీద భూమి పట్టా / RTC రికార్డు ఉందా? దిగువ బటన్‌ను ఎంచుకోండి:"
    ),
    "ta-IN": (
        "🌾 *நில ஆவணம் / RTC விவரம் (படி 1/3)*\n\n"
        "உங்கள் பெயரில் நில பட்டா / RTC ஆவணம் உள்ளதா? கீழே உள்ள பொத்தானைத் தேர்ந்தெடுக்கவும்:"
    ),
    "mr-IN": (
        "🌾 *जमीन नोंद / RTC (७/१२) तपशील (टप्पा १/३)*\n\n"
        "तुमच्या नावावर जमीन RTC / ७/१२ उतारा आहे का? खालील बटण निवडा:"
    ),
    "ml-IN": (
        "🌾 *ഭൂമി രേഖകൾ / RTC വിവരം (ഘട്ടം 1/3)*\n\n"
        "നിങ്ങളുടെ പേരിൽ ഭൂമി രേഖ / RTC ഉണ്ടോ? താഴെയുള്ള ബട്ടൺ തിരഞ്ഞെടുക്കുക:"
    ),
    "bn-IN": (
        "🌾 *জমির রেকর্ড / RTC তথ্য (ধাপ ১/৩)*\n\n"
        "আপনার নামে কি জমির রেকর্ড / RTC আছে? নিচের একটি বোতাম নির্বাচন করুন:"
    ),
    "gu-IN": (
        "🌾 *જમીન રેકોર્ડ / RTC વિગત (તબક્કો ૧/૩)*\n\n"
        "શું તમારા નામે જમીનનો રેકોર્ડ / ૭/૧૨ RTC છે? નીચેનો વિકલ્પ પસંદ કરો:"
    ),
    "pa-IN": (
        "🌾 *ਜ਼ਮੀਨੀ ਰਿਕਾਰਡ / RTC ਵੇਰਵਾ (ਪੜਾਅ 1/3)*\n\n"
        "ਕੀ ਤੁਹਾਡੇ ਨਾਮ 'ਤੇ ਜ਼ਮੀਨ ਦੀ ਜਮ੍ਹਾਂਬੰਦੀ / RTC ਹੈ? ਹੇਠਾਂ ਦਿੱਤਾ ਬਟਨ ਚੁਣੋ:"
    ),
    "en-IN": (
        "🌾 *RTC / Land Records Profile (Step 1/3)*\n\n"
        "Let's check which government schemes match your landholding.\n"
        "Do you have a Bhoomi RTC (Pahani) / Land Record in your name?"
    ),
}

LAND_EXTENT_PROMPTS = {
    "kn-IN": (
        "📏 *ಹಂತ 2/3: ಸಾಗುವಳಿ ಜಮೀನಿನ ವಿಸ್ತೀರ್ಣ*\n\n"
        "ನಿಮ್ಮ ಕೃಷಿ ಭೂಮಿ ಎಷ್ಟು *ಎಕರೆ ಮತ್ತು ಗುಂಟೆ* ಇದೆ?\n"
        "• *ಧ್ವನಿ ಸಂದೇಶ (Voice Note)* ಕಳುಹಿಸಿ (ಉದಾ: '3 ಎಕರೆ 10 ಗುಂಟೆ')\n"
        "• ಅಥವಾ ಟೈಪ್ ಮಾಡಿ (ಉದಾ: `3 acres 10 guntas`)\n"
        "• ಅಥವಾ ನಿಮ್ಮ *Bhoomi RTC (ಪಹಣಿ) ಫೋಟೋ* ಕಳುಹಿಸಿ."
    ),
    "hi-IN": (
        "📏 *चरण 2/3: कृषि भूमि का क्षेत्रफल*\n\n"
        "आपके पास कितने *एकड़ और गुंठा* खेती की जमीन है?\n"
        "• *वॉइस नोट* भेजें, टेक्स्ट टाइप करें (`3 acres 10 guntas`), या अपनी *Bhoomi RTC / खतौनी की फोटो* भेजें।"
    ),
    "te-IN": (
        "📏 *దశ 2/3: సాగు భూమి విస్తీర్ణం*\n\n"
        "మీ వద్ద ఎన్ని *ఎకరాలు మరియు గుంటలు* భూమి ఉంది?\n"
        "• *వాయిస్ నోట్* పంపండి, టైప్ చేయండి (`3 acres 10 guntas`), లేదా *Bhoomi RTC ఫోటో* పంపండి."
    ),
    "ta-IN": (
        "📏 *படி 2/3: சாகுபடி நில அளவு*\n\n"
        "உங்களிடம் எத்தனை *ஏக்கர் மற்றும் குண்டா* நிலம் உள்ளது?\n"
        "• *குரல் செய்தி* அனுப்பவும், தட்டச்சு செய்யவும் (`3 acres 10 guntas`), அல்லது *Bhoomi RTC புகைப்படம்* அனுப்பவும்."
    ),
    "mr-IN": (
        "📏 *टप्पा २/३: लागवडीयोग्य जमिनीचे क्षेत्रफळ*\n\n"
        "तुमच्याकडे किती *एकर आणि गुंठे* जमीन आहे?\n"
        "• *व्हॉइस नोट* पाठवा, टाइप करा (`3 acres 10 guntas`), किंवा *Bhoomi RTC फोटो* पाठवा."
    ),
    "ml-IN": (
        "📏 *ഘട്ടം 2/3: കൃഷിഭൂമിയുടെ വിസ്തീർണ്ണം*\n\n"
        "നിങ്ങൾക്ക് എത്ര *ഏക്കറും ഗുണ്ടയും* ഭൂമിയുണ്ട്?\n"
        "• *വോയ്‌സ് നോട്ട്* അയയ്ക്കുക, ടൈപ്പ് ചെയ്യുക (`3 acres 10 guntas`), അല്ലെങ്കിൽ *Bhoomi RTC ഫോട്ടോ* അയയ്ക്കുക."
    ),
    "bn-IN": (
        "📏 *ধাপ ২/৩: চাষযোগ্য জমির পরিমাণ*\n\n"
        "আপনার কত *একর ও গুন্ঠা* জমি আছে?\n"
        "• *ভয়েস নোট* পাঠান, টাইপ করুন (`3 acres 10 guntas`), অথবা *Bhoomi RTC ছবি* পাঠান।"
    ),
    "gu-IN": (
        "📏 *તબક્કો ૨/૩: ખેતીલાયક જમીનનું ક્ષેત્રફળ*\n\n"
        "તમારી પાસે કેટલા *એકર અને ગુંઠા* જમીન છે?\n"
        "• *વૉઇસ નોટ* મોકલો, ટાઇપ કરો (`3 acres 10 guntas`), અથવા *Bhoomi RTC ફોટો* મોકલો."
    ),
    "pa-IN": (
        "📏 *ਪੜਾਅ 2/3: ਖੇਤੀਬਾੜੀ ਜ਼ਮੀਨ ਦਾ ਰਕਬਾ*\n\n"
        "ਤੁਹਾਡੇ ਕੋਲ ਕਿੰਨੇ *ਏਕੜ ਅਤੇ ਗੁੰਠੇ* ਜ਼ਮੀਨ ਹੈ?\n"
        "• *ਵੌਇਸ ਨੋਟ* ਭੇਜੋ, ਟਾਈਪ ਕਰੋ (`3 acres 10 guntas`), ਜਾਂ *Bhoomi RTC ਫੋਟੋ* ਭੇਜੋ।"
    ),
    "en-IN": (
        "📏 *Step 2/3: Cultivable Land Extent*\n\n"
        "How much cultivable land do you have in *Acres & Guntas*?\n"
        "Reply with a *voice note*, *text* (e.g., `3 acres 10 guntas`), or send a *photo of your Bhoomi RTC (Pahani)*."
    ),
}

FRUITS_ID_PROMPTS = {
    "kn-IN": (
        "📏 *ದಾಖಲಾದ ಜಮೀನು:* {acres:g} ಎಕರೆ {guntas:g} ಗುಂಟೆ ({hectares:.2f} ha • {cat_label})\n\n"
        "*ಹಂತ 3/3:* ನಿಮ್ಮ ಬಳಿ *FRUITS Farmer ID (FID)* ಇದೆಯೇ?"
    ),
    "hi-IN": (
        "📏 *दर्ज भूमि:* {acres:g} एकड़ {guntas:g} गुंठा ({hectares:.2f} ha • {cat_label})\n\n"
        "*चरण 3/3:* क्या आपके पास *FRUITS Farmer ID (FID)* है?"
    ),
    "te-IN": (
        "📏 *నమోదైన భూమి:* {acres:g} ఎకరాలు {guntas:g} గుంటలు ({hectares:.2f} ha • {cat_label})\n\n"
        "*దశ 3/3:* మీ వద్ద *FRUITS Farmer ID (FID)* ఉందా?"
    ),
    "ta-IN": (
        "📏 *பதிவு செய்யப்பட்ட நிலம்:* {acres:g} ஏக்கர் {guntas:g} குண்டா ({hectares:.2f} ha • {cat_label})\n\n"
        "*படி 3/3:* உங்களிடம் *FRUITS Farmer ID (FID)* உள்ளதா?"
    ),
    "mr-IN": (
        "📏 *नोंदवलेली जमीन:* {acres:g} एकर {guntas:g} गुंठे ({hectares:.2f} ha • {cat_label})\n\n"
        "*टप्पा ३/३:* तुमच्याकडे *FRUITS Farmer ID (FID)* आहे का?"
    ),
    "ml-IN": (
        "📏 *രേഖപ്പെടുത്തിയ ഭൂമി:* {acres:g} ഏക്കർ {guntas:g} ഗുണ്ട ({hectares:.2f} ha • {cat_label})\n\n"
        "*ഘട്ടം 3/3:* നിങ്ങൾക്ക് *FRUITS Farmer ID (FID)* ഉണ്ടോ?"
    ),
    "bn-IN": (
        "📏 *নথিভুক্ত জমি:* {acres:g} একর {guntas:g} গুন্ঠা ({hectares:.2f} ha • {cat_label})\n\n"
        "*ধাপ ৩/৩:* আপনার কি *FRUITS Farmer ID (FID)* আছে?"
    ),
    "gu-IN": (
        "📏 *નોંધાયેલી જમીન:* {acres:g} એકર {guntas:g} ગુંઠા ({hectares:.2f} ha • {cat_label})\n\n"
        "*તબક્કો ૩/૩:* શું તમારી પાસે *FRUITS Farmer ID (FID)* છે?"
    ),
    "pa-IN": (
        "📏 *ਦਰਜ ਜ਼ਮੀਨ:* {acres:g} ਏਕੜ {guntas:g} ਗੁੰਠੇ ({hectares:.2f} ha • {cat_label})\n\n"
        "*ਪੜਾਅ 3/3:* ਕੀ ਤੁਹਾਡੇ ਕੋਲ *FRUITS Farmer ID (FID)* ਹੈ?"
    ),
    "en-IN": (
        "📏 *Land Recorded:* {acres:g} Acres {guntas:g} Guntas ({hectares:.2f} ha • {cat_label})\n\n"
        "*Step 3/3:* Do you have a *FRUITS Farmer ID (FID)*?"
    ),
}

ASK_OTHER_LANGUAGE_MESSAGE = (
    "🗣️ Please send a *voice note* (or type) saying your preferred language name: "
    "Kannada, Hindi, Telugu, Tamil, Marathi, Malayalam, Bengali, Gujarati, Punjabi, or English."
)


async def download_whatsapp_media(media_id: str) -> Tuple[bytes, str, str]:
    """
    Download media binary using Meta WhatsApp Graph API:
    1. GET https://graph.facebook.com/{WHATSAPP_API_VERSION}/{media_id} with Authorization: Bearer
       to retrieve fresh "url" and "mime_type".
    2. Download from "url" using httpx.AsyncClient(follow_redirects=True) with BOTH
       Authorization: Bearer and User-Agent: Mozilla/5.0 headers.
    3. Normalize mime_type = raw_mime.split(";")[0].strip(). Ensure len(media_bytes) > 100.
    Logs exact failure stage, HTTP status, and response details.
    """
    if not config.WHATSAPP_ACCESS_TOKEN:
        print(f"[WhatsApp Media Download FAIL] No WHATSAPP_ACCESS_TOKEN configured for media_id={media_id}", flush=True)
        return b"", "", ""

    meta_headers = {"Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}"}
    download_headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    timeout = httpx.Timeout(connect=5.0, read=25.0, write=10.0, pool=15.0)

    # Stage 1: Metadata Lookup
    download_url = None
    raw_mime = "application/octet-stream"
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            meta_url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{media_id}"
            meta_resp = await client.get(meta_url, headers=meta_headers)
            print(
                f"[WhatsApp Media Stage 1: Metadata] media_id={media_id} | HTTP {meta_resp.status_code} | body={meta_resp.text[:300]}",
                flush=True,
            )
            logger.info("[WhatsApp Media] Metadata HTTP %s for %s: %s", meta_resp.status_code, media_id, meta_resp.text[:200])
            meta_resp.raise_for_status()
            meta_json = meta_resp.json()
            download_url = meta_json.get("url")
            raw_mime = meta_json.get("mime_type", "application/octet-stream")
            if not download_url:
                raise ValueError(f"No download URL returned in metadata for media ID {media_id}")
    except Exception as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", "N/A")
        resp_body = getattr(getattr(exc, "response", None), "text", "N/A")
        logger.error(
            "[WhatsApp Media Download ERROR - Metadata Stage] media_id=%s, status=%s, body=%s, exc=%s",
            media_id, status_code, resp_body, exc, exc_info=True,
        )
        print(
            f"[WhatsApp Media Download ERROR - Metadata Stage] media_id={media_id} | status={status_code} | body={resp_body} | exc={type(exc).__name__}: {exc}",
            flush=True,
        )
        return b"", "", ""

    # Normalize mime_type
    mime_type = raw_mime.split(";")[0].strip().lower()
    ext = MIME_TO_EXT.get(mime_type, "")

    # Stage 2: Binary Media Download
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            media_resp = await client.get(download_url, headers=download_headers)
            byte_len = len(media_resp.content) if media_resp.content else 0
            print(
                f"[WhatsApp Media Stage 2: Binary] media_id={media_id} | HTTP {media_resp.status_code} | mime_type={mime_type} | byte_length={byte_len}",
                flush=True,
            )
            logger.info(
                "[WhatsApp Media] Binary HTTP %s, %d bytes, mime=%s (%s)",
                media_resp.status_code, byte_len, mime_type, ext or "no-ext",
            )
            media_resp.raise_for_status()
            content = media_resp.content

            if len(content) <= 100:
                err_msg = f"Downloaded media bytes too small ({len(content)} bytes <= 100) for media_id={media_id}"
                logger.error("[WhatsApp Media Download ERROR] %s", err_msg)
                print(f"[WhatsApp Media Download ERROR] {err_msg} | content_sample={content[:100]!r}", flush=True)
                return b"", "", ""

            return content, mime_type, ext
    except Exception as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", "N/A")
        resp_body = getattr(getattr(exc, "response", None), "text", "N/A")
        logger.error(
            "[WhatsApp Media Download ERROR - Binary Stage] media_id=%s, mime_type=%s, status=%s, body=%s, exc=%s",
            media_id, mime_type, status_code, resp_body, exc, exc_info=True,
        )
        print(
            f"[WhatsApp Media Download ERROR - Binary Stage] media_id={media_id} | mime_type={mime_type} | status={status_code} | body={resp_body} | exc={type(exc).__name__}: {exc}",
            flush=True,
        )
        return b"", "", ""


async def _deliver_text(from_number: str, text: str, dry_run: bool) -> Dict[str, Any]:
    if dry_run:
        return {"status": "dry_run", "sent": False, "recipient": from_number, "message": text}
    return await send_whatsapp_text(recipient_phone=from_number, text=text)


def _clean_tts_text(text: str) -> str:
    """Strip Markdown symbols and emojis while keeping headings intact as spoken sentences."""
    return voice._strip_markdown_and_emojis(text)


async def send_whatsapp_interactive(recipient_phone: str, interactive_payload: Dict[str, Any], dry_run: bool = False) -> Dict[str, Any]:
    """Send a WhatsApp Interactive message (location_request_message or button)."""
    if dry_run or not config.has_whatsapp():
        return {"status": "simulated", "recipient": recipient_phone, "interactive": interactive_payload}

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": recipient_phone,
        "type": "interactive",
        "interactive": interactive_payload,
    }
    try:
        timeout = httpx.Timeout(connect=3.0, read=10.0, write=10.0, pool=12.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        logger.warning("[WhatsApp] Failed sending interactive message to %s: %s", recipient_phone, exc)
        return {"sent": False, "error": str(exc)}


async def send_whatsapp_location_request(recipient_phone: str, dry_run: bool = False) -> Dict[str, Any]:
    """Send Step 1 WhatsApp Interactive Location Request button."""
    interactive = {
        "type": "location_request_message",
        "body": {
            "text": "📍 Tap 'Send Location' below so I can check your local weather, mandi rates, and language."
        },
        "action": {"name": "send_location"},
    }
    return await send_whatsapp_interactive(recipient_phone, interactive, dry_run=dry_run)


def _get_short_lang_name(language_code: str) -> str:
    cfg = language_config.get_language_config(language_code, default="en-IN")
    return str(cfg.get("english_name") or "English")


async def send_whatsapp_language_buttons(
    recipient_phone: str, language_code: str, district: str, state: str, dry_run: bool = False
) -> Dict[str, Any]:
    """Send 2 Interactive Reply Buttons for language confirmation (titles <= 20 chars)."""
    body_template = NATIVE_ONBOARDING_PROMPTS.get(language_code, NATIVE_ONBOARDING_PROMPTS["en-IN"])
    body_text = body_template.format(district=district or "your area", state=state or "India")
    short_lang = _get_short_lang_name(language_code)
    yes_title = f"Yes, {short_lang}"[:20]
    interactive = build_whatsapp_reply_buttons(
        body_text,
        [
            ("lang_confirm_native", yes_title),
            ("lang_other_voice", "Other (Voice Note)"),
        ],
    )
    res = await send_whatsapp_interactive(recipient_phone, interactive, dry_run=dry_run)
    if isinstance(res, dict) and "interactive" not in res:
        res["interactive"] = interactive
    return res


# ───────────── RTC LANDHOLDING & SCHEME ONBOARDING HELPERS ───────────────────

RTC_OWNERSHIP_BUTTONS: List[Tuple[str, str]] = [
    ("rtc_sole", "Sole RTC Owner"),
    ("rtc_joint", "Joint Family RTC"),
    ("rtc_lease", "Lease / No RTC"),
]

FRUITS_ID_BUTTONS: List[Tuple[str, str]] = [
    ("fruits_yes", "Yes, Have FID"),
    ("fruits_no", "No / Need Help"),
]


def build_whatsapp_reply_buttons(
    body_text: str, buttons: List[Tuple[str, str]]
) -> Dict[str, Any]:
    """Build Meta Cloud API interactive button payload (<= 3 buttons, title <= 20 chars)."""
    if len(buttons) > 3:
        raise ValueError("Meta WhatsApp Cloud API allows at most 3 reply buttons.")
    formatted_buttons = []
    for btn_id, title in buttons:
        clean_title = (title or "").strip()[:20]
        formatted_buttons.append({
            "type": "reply",
            "reply": {"id": btn_id, "title": clean_title},
        })
    return {
        "type": "button",
        "body": {"text": body_text},
        "action": {"buttons": formatted_buttons},
    }


async def send_whatsapp_rtc_ownership_buttons(
    recipient_phone: str, language_code: str = "en-IN", dry_run: bool = False
) -> Dict[str, Any]:
    """Step 1 of RTC onboarding: Send RTC ownership interactive buttons (<= 20 chars each)."""
    body_text = RTC_OWNERSHIP_PROMPTS.get(language_code, RTC_OWNERSHIP_PROMPTS["en-IN"])
    interactive = build_whatsapp_reply_buttons(body_text, RTC_OWNERSHIP_BUTTONS)
    res = await send_whatsapp_interactive(recipient_phone, interactive, dry_run=dry_run)
    if isinstance(res, dict) and "interactive" not in res:
        res["interactive"] = interactive
    return res


async def send_whatsapp_fruits_id_buttons(
    recipient_phone: str,
    acres: float,
    guntas: float,
    hectares: float,
    farmer_category: str,
    language_code: str = "en-IN",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Step 3 of RTC onboarding: Send FRUITS ID status interactive buttons (<= 20 chars each)."""
    cat_label = (farmer_category or "landless").replace("_", " ").title()
    template = FRUITS_ID_PROMPTS.get(language_code, FRUITS_ID_PROMPTS["en-IN"])
    body_text = template.format(
        acres=acres,
        guntas=guntas,
        hectares=hectares,
        cat_label=cat_label,
    )
    interactive = build_whatsapp_reply_buttons(body_text, FRUITS_ID_BUTTONS)
    res = await send_whatsapp_interactive(recipient_phone, interactive, dry_run=dry_run)
    if isinstance(res, dict) and "interactive" not in res:
        res["interactive"] = interactive
    return res


class LandAreaParseSchema(BaseModel):
    acres: float = 0.0
    guntas: float = 0.0


def _regex_parse_land_area(text: str) -> Dict[str, float]:
    """Deterministic fallback parser for Acres & Guntas from text/transcript."""
    cleaned = (text or "").lower().strip()
    if any(kw in cleaned for kw in ("landless", "no land", "zero land", "nothing", "ಭೂರಹಿತ", "जमीन नहीं")):
        return {"acres": 0.0, "guntas": 0.0}

    acres = 0.0
    guntas = 0.0

    ac_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:acres?|ac\b|ಎಕರೆ|एकड़|एकर|ఎకరాలు|ஏக்கர்|ഏക്കർ|একর|એકર|ਏਕੜ)", cleaned)
    gn_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:guntas?|gunthas?|gn\b|ಗುಂಟೆ|गुंठा|गुंठे|గుంటలు|குண்டா|ഗുണ്ട|গুন্ঠা|ગુંઠા|ਗੁੰਠੇ)", cleaned)

    if ac_match:
        acres = float(ac_match.group(1))
    if gn_match:
        guntas = float(gn_match.group(1))

    # Handle bare number like "2.5" or "0" when no unit word was matched
    if not ac_match and not gn_match:
        nums = re.findall(r"\d+(?:\.\d+)?", cleaned)
        if len(nums) == 1:
            acres = float(nums[0])
        elif len(nums) >= 2:
            acres = float(nums[0])
            guntas = float(nums[1])

    return {"acres": max(0.0, acres), "guntas": max(0.0, guntas)}


def _has_land_input_signal(text: str, parsed_area: Dict[str, float]) -> bool:
    """Return True if input explicitly specifies landless/zero or numeric acres/guntas."""
    if parsed_area.get("acres", 0.0) > 0.0 or parsed_area.get("guntas", 0.0) > 0.0:
        return True
    cleaned = (text or "").lower().strip()
    if re.search(r"\b0(?:\.0+)?\b", cleaned):
        return True
    return any(
        kw in cleaned
        for kw in ("landless", "no land", "zero", "nil", "none", "nothing", "ಭೂರಹಿತ", "जमीन नहीं")
    )


async def parse_land_area_with_gemini(text: str) -> Dict[str, float]:
    """
    Parse cultivable land in Acres & Guntas into {"acres": float, "guntas": float}
    using Gemini structured JSON output, with regex fallback when offline.
    """
    if not config.has_gemini():
        return _regex_parse_land_area(text)

    try:
        client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=12000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        prompt = (
            "Extract the agricultural land area mentioned by this farmer into acres and guntas "
            "(40 guntas = 1 acre; if landless or no land, return acres=0.0, guntas=0.0). "
            f'Farmer message: "{text}"'
        )
        resp = await asyncio.to_thread(
            client.models.generate_content,
            model="gemini-3.5-flash-lite",
            contents=[prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=LandAreaParseSchema,
                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
            ),
        )
        parsed = json.loads((resp.text or "{}").strip())
        return {
            "acres": max(0.0, float(parsed.get("acres", 0.0) or 0.0)),
            "guntas": max(0.0, float(parsed.get("guntas", 0.0) or 0.0)),
        }
    except Exception as exc:
        logger.warning("[Land Area Parse] Gemini structured parse failed (%s); using regex fallback", exc)
        return _regex_parse_land_area(text)


def _format_onboarding_schemes_summary(
    profile: Dict[str, Any],
    eligible_result: Dict[str, Any],
) -> str:
    """Format profile confirmation + top 3 eligible schemes with benefit, dates & checklist."""
    acres = float(profile.get("land_acres") or 0.0)
    guntas = float(profile.get("land_guntas") or 0.0)
    ha = float(profile.get("land_hectares") or 0.0)
    cat = (profile.get("farmer_category") or "landless").replace("_", " ").title()
    ownership = (profile.get("rtc_ownership_type") or "landless").replace("_", " ").title()
    has_fid = bool(profile.get("has_fruits_id"))
    loc_label = profile.get("location_name") or ", ".join(
        p for p in (profile.get("district"), profile.get("state")) if p
    ) or "India"

    lines = [
        "✅ *Your Farm & RTC Profile Saved!*",
        f"• *Location:* {loc_label}",
        f"• *Ownership:* {ownership}",
        f"• *Land:* {acres:g} Acres {guntas:g} Guntas ({ha:.2f} ha • {cat})",
        f"• *FRUITS ID:* {'Yes' if has_fid else 'Not Yet'}",
    ]
    if not has_fid:
        lines.append(
            "\n⚠️ *Step 0 Priority:* Generate your FRUITS ID (FID) at your nearest Raitha Samparka Kendra "
            "with Aadhaar, Bhoomi RTC, and NPCI-seeded Bank Passbook."
        )

    top_schemes = (eligible_result.get("eligible_schemes") or [])[:3]
    if not top_schemes:
        lines.append("\nNo matching schemes found for your current profile.")
        return "\n".join(lines)

    lines.append(f"\n🎯 *Top {len(top_schemes)} Eligible Schemes For You:*")
    for idx, sch in enumerate(top_schemes, start=1):
        est = sch.get("estimated_benefit_text") or sch.get("benefit_amount") or "See portal"
        start_dt = sch.get("application_start_date") or "Open"
        end_dt = sch.get("application_end_date") or sch.get("deadline_date") or "TBD"
        badge = sch.get("status_badge") or "Open Now"
        req_docs = sch.get("required_documents") or []
        checked = set(sch.get("checked_documents") or [])
        doc_lines = " | ".join(
            f"{'✅' if d in checked else '⬜'} {d}" for d in req_docs[:5]
        )
        lines.append(
            f"\n*{idx}. {sch['title']}* ({badge})\n"
            f"   💰 *Est. Benefit:* {est}\n"
            f"   📅 *Window:* {start_dt} to {end_dt}\n"
            f"   📋 *Docs:* {doc_lines}"
        )

    lines.append(
        "\n💬 You can now send any farming question, voice note, or crop/fertilizer photo!"
    )
    return "\n".join(lines)


def _format_onboarding_schemes_voice_summary(
    profile: Dict[str, Any],
    eligible_result: Dict[str, Any],
    language_code: str = "en-IN",
) -> str:
    """Format a concise spoken voice summary of top 3 eligible schemes in farmer's confirmed language."""
    top_schemes = (eligible_result.get("eligible_schemes") or [])[:3]
    intros = {
        "kn-IN": "ನಿಮ್ಮ ಜಮೀನು ಮತ್ತು ಪ್ರೊಫೈಲ್ ಉಳಿಸಲಾಗಿದೆ. ನಿಮಗೆ ಅರ್ಹವಾಗಿರುವ ಪ್ರಮುಖ ಯೋಜನೆಗಳು:",
        "hi-IN": "आपकी भूमि और प्रोफ़ाइल सेव हो गई है। आपके लिए शीर्ष पात्र योजनाएं हैं:",
        "te-IN": "మీ భూమి మరియు ప్రొఫైల్ సేవ్ చేయబడ్డాయి. మీకు అర్హమైన ముఖ్య పథకాలు:",
        "ta-IN": "உங்கள் நிலம் மற்றும் சுயவிவரம் சேமிக்கப்பட்டது. உங்களுக்கு தகுதியான முக்கிய திட்டங்கள்:",
        "mr-IN": "तुमची जमीन आणि प्रोफाइल सेव्ह केले आहे. तुमच्यासाठी प्रमुख पात्र योजना:",
        "ml-IN": "നിങ്ങളുടെ ഭൂമി വിവരങ്ങൾ സേവ് ചെയ്തിട്ടുണ്ട്. നിങ്ങൾക്ക് അർഹമായ പ്രധാന പദ്ധതികൾ:",
        "bn-IN": "আপনার জমি ও প্রোফাইল সংরক্ষণ করা হয়েছে। আপনার জন্য সেরা যোগ্য প্রকল্পগুলি হলো:",
        "gu-IN": "તમારી જમીન અને પ્રોફાઇલ સાચવવામાં આવી છે. તમારા માટે મુખ્ય પાત્ર યોજનાઓ:",
        "pa-IN": "ਤੁਹਾਡੀ ਜ਼ਮੀਨ ਅਤੇ ਪ੍ਰੋਫਾਈਲ ਸੁਰੱਖਿਅਤ ਹੋ ਗਈ ਹੈ। ਤੁਹਾਡੇ ਲਈ ਮੁੱਖ ਯੋਗ ਸਕੀਮਾਂ:",
        "en-IN": "Your farm profile is saved. Your top eligible government schemes are:",
    }
    intro = intros.get(language_code, intros["en-IN"])
    if not top_schemes:
        return intro + " None matched right now. You can now ask any farming question."

    parts = [intro]
    for idx, sch in enumerate(top_schemes, start=1):
        est = sch.get("estimated_benefit_text") or sch.get("benefit_amount") or ""
        start_dt = sch.get("application_start_date") or ""
        end_dt = sch.get("application_end_date") or sch.get("deadline_date") or ""
        docs = ", ".join((sch.get("required_documents") or [])[:3])
        parts.append(
            f"{idx}. {sch['title']}. Benefit: {est}. Dates: {start_dt} to {end_dt}. Documents: {docs}."
        )
    return " ".join(parts)


def _get_db_farmer_row(from_number: str):
    db = database.SessionLocal()
    try:
        return scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
    finally:
        db.close()


SCAN_CONTEXT_TTL = timedelta(hours=2)


def _is_session_scan_active(
    updated_at: Optional[datetime],
    now: Optional[datetime] = None,
) -> bool:
    """Return True when updated_at is within the last 2 hours (supports naive SQLite datetimes)."""
    if updated_at is None:
        return False
    current_utc = now or datetime.now(timezone.utc)
    ts = updated_at if updated_at.tzinfo is not None else updated_at.replace(tzinfo=timezone.utc)
    return (current_utc - ts) <= SCAN_CONTEXT_TTL


def _ensure_whatsapp_user_session(
    phone_number: str,
    language_code: Optional[str] = None,
    district: Optional[str] = None,
) -> models.WhatsAppUserSession:
    """Load or create the persistent WhatsAppUserSession record for phone_number."""
    norm_phone = str(phone_number)[:32]
    norm_lang = (language_code or "kn").strip()[:16] or "kn"
    norm_district = district.strip()[:100] if isinstance(district, str) and district.strip() else None

    db = database.SessionLocal()
    try:
        row = (
            db.query(models.WhatsAppUserSession)
            .filter(models.WhatsAppUserSession.phone_number == norm_phone)
            .first()
        )
        if not row:
            row = models.WhatsAppUserSession(
                phone_number=norm_phone,
                language_code=norm_lang,
                district=norm_district,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        else:
            if row.last_scan_summary and not _is_session_scan_active(row.updated_at):
                row.last_scan_summary = None
                row.last_scan_mode = None
            if norm_district and not row.district:
                row.district = norm_district
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
        db.expunge(row)
        return row
    finally:
        db.close()


def _update_whatsapp_user_session(
    phone_number: str,
    *,
    language_code: Optional[str] = None,
    district: Optional[str] = None,
    village: Optional[str] = None,
    onboarding_state: Optional[str] = None,
    total_acres: Optional[float] = None,
    ownership_type: Optional[str] = None,
    primary_crops: Optional[List[str]] = None,
    last_scan_mode: Optional[str] = None,
    last_scan_summary: Optional[str] = None,
) -> None:
    """Persist language, district, onboarding state, RTC fields, or scan summary updates on WhatsAppUserSession."""
    norm_phone = str(phone_number)[:32]
    db = database.SessionLocal()
    try:
        row = (
            db.query(models.WhatsAppUserSession)
            .filter(models.WhatsAppUserSession.phone_number == norm_phone)
            .first()
        )
        if not row:
            row = models.WhatsAppUserSession(
                phone_number=norm_phone,
                language_code=(language_code or "kn").strip()[:16] or "kn",
                district=district.strip()[:100] if isinstance(district, str) and district.strip() else None,
                onboarding_state=onboarding_state or "IDLE",
            )
            db.add(row)

        if last_scan_summary is None and row.last_scan_summary and not _is_session_scan_active(row.updated_at):
            # Clear expired scan before any other field update bumps updated_at.
            row.last_scan_summary = None
            row.last_scan_mode = None

        if language_code and language_code.strip():
            row.language_code = language_code.strip()[:16]
        if isinstance(district, str) and district.strip():
            row.district = district.strip()[:100]
        if village is not None:
            row.village = village.strip()[:150] if isinstance(village, str) and village.strip() else None
        if onboarding_state is not None:
            row.onboarding_state = onboarding_state[:32]
        if total_acres is not None:
            row.total_acres = float(total_acres)
        if ownership_type is not None:
            row.ownership_type = ownership_type[:50]
        if primary_crops is not None:
            from sqlalchemy.orm.attributes import flag_modified
            row.primary_crops = list(primary_crops)
            flag_modified(row, "primary_crops")
        if last_scan_summary is not None:
            row.last_scan_mode = (last_scan_mode or "crop")[:32]
            row.last_scan_summary = last_scan_summary
            row.updated_at = datetime.now(timezone.utc)

        db.commit()
    finally:
        db.close()


def _get_active_scan_context(
    phone_number: str,
    now: Optional[datetime] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Return (last_scan_summary, district) if last_scan_summary is within the 2-hour TTL."""
    norm_phone = str(phone_number)[:32]
    db = database.SessionLocal()
    try:
        row = (
            db.query(models.WhatsAppUserSession)
            .filter(models.WhatsAppUserSession.phone_number == norm_phone)
            .first()
        )
        if not row:
            return None, None
        if row.last_scan_summary and _is_session_scan_active(row.updated_at, now=now):
            return row.last_scan_summary, row.district
        if row.last_scan_summary:
            row.last_scan_summary = None
            row.last_scan_mode = None
            db.commit()
        return None, row.district
    finally:
        db.close()


def _build_structured_scan_summary(scan_data: Dict[str, Any]) -> Optional[str]:
    """Build a structured text summary of a completed scan for follow-up Q&A context."""
    result = scan_data.get("result") or {}
    mode = (scan_data.get("mode") or result.get("category") or "crop").strip().lower()
    if result.get("is_blurry_or_unreadable") or mode == "blurry":
        return None

    parts: List[str] = [f"Scan Mode: {mode}"]

    crop_name = result.get("detected_crop") or result.get("soil_type")
    if crop_name:
        label = "Soil Type" if mode == "soil" else "Crop"
        parts.append(f"{label}: {crop_name}")

    issue_or_product = (
        result.get("disease_name")
        or result.get("product_name")
        or result.get("title")
    )
    if issue_or_product:
        label = "Product" if mode == "agrochemical" else ("Issue/Disease" if mode == "disease" else "Identified")
        parts.append(f"{label}: {issue_or_product}")

    if result.get("active_ingredient"):
        parts.append(f"Active Ingredient: {result['active_ingredient']}")
    if result.get("summary"):
        parts.append(f"Summary: {result['summary']}")

    dosage = result.get("dosage")
    dosage_bits: List[str] = []
    if isinstance(dosage, dict):
        if dosage.get("per_acre"):
            dosage_bits.append(f"Per Acre: {dosage['per_acre']}")
        if dosage.get("per_barrel_200L"):
            dosage_bits.append(f"Per 200L Barrel: {dosage['per_barrel_200L']}")
        if dosage.get("per_knapsack_15L"):
            dosage_bits.append(f"Per 15L Knapsack: {dosage['per_knapsack_15L']}")
        if dosage.get("per_litre"):
            dosage_bits.append(f"Per Litre: {dosage['per_litre']}")
    if result.get("dosage_and_method"):
        dosage_bits.append(f"Method: {result['dosage_and_method']}")
    if result.get("using_method") or result.get("application_method"):
        dosage_bits.append(f"Application: {result.get('using_method') or result.get('application_method')}")
    if dosage_bits:
        parts.append("Dosage & Mixing: " + " | ".join(dosage_bits))

    safety_items: List[str] = []
    if isinstance(result.get("safety_cautions"), list):
        safety_items.extend(str(s) for s in result["safety_cautions"] if s)
    if isinstance(result.get("side_effects"), list):
        safety_items.extend(str(s) for s in result["side_effects"] if s)
    if result.get("weather_note"):
        safety_items.append(str(result["weather_note"]))
    if safety_items:
        parts.append("Safety Notes: " + "; ".join(safety_items[:6]))

    return "\n".join(parts)


def _resolve_completed_text_language(
    user_text: str,
    confirmed_lang: Optional[str],
    default_lang: str = "kn-IN",
) -> str:
    """Detect a switch to a regional script; otherwise retain confirmed or detected language."""
    detected = voice.detect_language_from_text(user_text, default="")
    if detected and detected != "en-IN":
        return detected
    return confirmed_lang or detected or default_lang


def _get_farmer_confirmed_lang(farmer_row: Any, saved_loc: Optional[Dict[str, Any]], user_state: Dict[str, Any]) -> str:
    return (
        (farmer_row.language_code if farmer_row else None)
        or (saved_loc.get("language_code") if saved_loc else None)
        or user_state.get("preferred_language")
        or "en-IN"
    )


async def _start_rtc_onboarding(
    from_number: str,
    dry_run: bool,
    language_code: Optional[str] = None,
) -> Dict[str, Any]:
    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        eff_lang = language_code or (existing.language_code if existing else None) or "en-IN"
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            language_code=eff_lang,
            whatsapp_onboarding_step="awaiting_rtc_ownership",
        )
    finally:
        db.close()

    send_res = await send_whatsapp_rtc_ownership_buttons(
        from_number, language_code=eff_lang, dry_run=dry_run
    )
    body_text = send_res.get("interactive", {}).get("body", {}).get("text", "")
    return {
        "onboarding": "step_1_rtc_ownership",
        "whatsapp_onboarding_step": "awaiting_rtc_ownership",
        "language": eff_lang,
        "interactive": send_res.get("interactive"),
        "reply_text": body_text,
        "send_status": send_res,
    }


def _map_rtc_ownership_input(raw_val: str) -> Optional[str]:
    val = (raw_val or "").strip().lower()
    mapping = {
        "rtc_sole": "sole_owner",
        "sole": "sole_owner",
        "sole rtc owner": "sole_owner",
        "sole_owner": "sole_owner",
        "rtc_joint": "joint_family",
        "joint": "joint_family",
        "joint family rtc": "joint_family",
        "joint_family": "joint_family",
        "rtc_lease": "lease_tenant",
        "lease": "lease_tenant",
        "lease / no rtc": "lease_tenant",
        "no rtc": "lease_tenant",
        "lease_tenant": "lease_tenant",
        "landless": "landless",
    }
    if val in mapping:
        return mapping[val]
    if "sole" in val:
        return "sole_owner"
    if "joint" in val:
        return "joint_family"
    if "lease" in val or "tenant" in val or "no rtc" in val or "landless" in val:
        return "lease_tenant"
    return None


async def _handle_rtc_ownership_step(
    from_number: str,
    raw_input: str,
    dry_run: bool,
) -> Dict[str, Any]:
    farmer_row = _get_db_farmer_row(from_number)
    confirmed_lang = (farmer_row.language_code if farmer_row else None) or "en-IN"
    ownership = _map_rtc_ownership_input(raw_input)
    if not ownership:
        send_res = await send_whatsapp_rtc_ownership_buttons(
            from_number, language_code=confirmed_lang, dry_run=dry_run
        )
        body_text = send_res.get("interactive", {}).get("body", {}).get("text", "")
        return {
            "onboarding": "step_1_rtc_ownership_retry",
            "whatsapp_onboarding_step": "awaiting_rtc_ownership",
            "language": confirmed_lang,
            "interactive": send_res.get("interactive"),
            "reply_text": body_text,
            "send_status": send_res,
        }

    if ownership in ("lease_tenant", "landless"):
        db = database.SessionLocal()
        try:
            existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
            profile = scheme_service.upsert_farmer_land_profile(
                db=db,
                user_id=from_number,
                phone_number=from_number,
                rtc_ownership_type=ownership,
                land_acres=0.0,
                land_guntas=0.0,
                has_fruits_id=existing.has_fruits_id if existing else False,
                social_category=existing.social_category if existing else "general",
                whatsapp_onboarding_step="awaiting_fruits_id",
            )
        finally:
            db.close()

        send_res = await send_whatsapp_fruits_id_buttons(
            recipient_phone=from_number,
            acres=0.0,
            guntas=0.0,
            hectares=0.0,
            farmer_category=profile["farmer_category"],
            language_code=confirmed_lang,
            dry_run=dry_run,
        )
        body_text = send_res.get("interactive", {}).get("body", {}).get("text", "")
        audio_b64 = await _send_voice_note_text(
            from_number, body_text, confirmed_lang, dry_run=dry_run
        )
        res: Dict[str, Any] = {
            "onboarding": "step_3_fruits_id_prompt",
            "whatsapp_onboarding_step": "awaiting_fruits_id",
            "language": confirmed_lang,
            "profile": profile,
            "interactive": send_res.get("interactive"),
            "reply_text": body_text,
            "send_status": send_res,
        }
        if audio_b64:
            res["reply_audio_base64"] = audio_b64
            res["voice"] = True
        return res

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=ownership,
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            whatsapp_onboarding_step="awaiting_land_extent",
        )
    finally:
        db.close()

    prompt_text = LAND_EXTENT_PROMPTS.get(confirmed_lang, LAND_EXTENT_PROMPTS["en-IN"])
    audio_b64 = await _send_voice_note_text(
        from_number, prompt_text, confirmed_lang, dry_run=dry_run
    )
    send_status = await _deliver_text(from_number, prompt_text, dry_run)
    res = {
        "onboarding": "step_2_land_extent_prompt",
        "whatsapp_onboarding_step": "awaiting_land_extent",
        "language": confirmed_lang,
        "profile": profile,
        "reply_text": prompt_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_land_extent_step(
    from_number: str,
    land_text: str,
    dry_run: bool,
) -> Dict[str, Any]:
    farmer_row = _get_db_farmer_row(from_number)
    confirmed_lang = (farmer_row.language_code if farmer_row else None) or "en-IN"
    parsed_area = await parse_land_area_with_gemini(land_text)
    if not _has_land_input_signal(land_text, parsed_area):
        retry_text = LAND_EXTENT_PROMPTS.get(confirmed_lang, LAND_EXTENT_PROMPTS["en-IN"])
        audio_b64 = await _send_voice_note_text(
            from_number, retry_text, confirmed_lang, dry_run=dry_run
        )
        send_status = await _deliver_text(from_number, retry_text, dry_run)
        retry_res: Dict[str, Any] = {
            "onboarding": "step_2_land_extent_retry",
            "whatsapp_onboarding_step": "awaiting_land_extent",
            "language": confirmed_lang,
            "reply_text": retry_text,
            "send_status": send_status,
        }
        if audio_b64:
            retry_res["reply_audio_base64"] = audio_b64
            retry_res["voice"] = True
        return retry_res

    acres = float(parsed_area.get("acres", 0.0) or 0.0)
    guntas = float(parsed_area.get("guntas", 0.0) or 0.0)

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        curr_ownership = existing.rtc_ownership_type if existing else "sole_owner"
        if acres == 0.0 and guntas == 0.0 and curr_ownership in ("lease_tenant", "landless"):
            curr_ownership = "landless"
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=curr_ownership,
            land_acres=acres,
            land_guntas=guntas,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            whatsapp_onboarding_step="awaiting_fruits_id",
        )
    finally:
        db.close()

    send_res = await send_whatsapp_fruits_id_buttons(
        recipient_phone=from_number,
        acres=profile["land_acres"],
        guntas=profile["land_guntas"],
        hectares=profile["land_hectares"],
        farmer_category=profile["farmer_category"],
        language_code=confirmed_lang,
        dry_run=dry_run,
    )
    body_text = send_res.get("interactive", {}).get("body", {}).get("text", "")
    audio_b64 = await _send_voice_note_text(
        from_number, body_text, confirmed_lang, dry_run=dry_run
    )
    res: Dict[str, Any] = {
        "onboarding": "step_3_fruits_id_prompt",
        "whatsapp_onboarding_step": "awaiting_fruits_id",
        "language": confirmed_lang,
        "parsed_land": parsed_area,
        "profile": profile,
        "interactive": send_res.get("interactive"),
        "reply_text": body_text,
        "send_status": send_res,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


def _map_fruits_id_input(raw_val: str) -> Optional[bool]:
    val = (raw_val or "").strip().lower()
    if val in ("fruits_yes", "yes", "y", "have fid", "yes, have fid", "ಹೌದು", "हाँ", "అవును", "ஆம்", "होय", "അതെ"):
        return True
    if val in ("fruits_no", "no", "n", "need help", "no / need help", "ಇಲ್ಲ", "नहीं", "లేదు", "இல்லை", "नाही", "ഇല്ല"):
        return False
    if "yes" in val or "have" in val:
        return True
    if "no" in val or "help" in val:
        return False
    return None


async def _handle_fruits_id_step(
    from_number: str,
    raw_input: str,
    dry_run: bool,
) -> Dict[str, Any]:
    farmer_row = _get_db_farmer_row(from_number)
    confirmed_lang = (farmer_row.language_code if farmer_row else None) or "en-IN"
    has_fid = _map_fruits_id_input(raw_input)
    if has_fid is None:
        acres = float(farmer_row.land_acres or 0.0) if farmer_row else 0.0
        guntas = float(farmer_row.land_guntas or 0.0) if farmer_row else 0.0
        ha = float(farmer_row.land_hectares or 0.0) if farmer_row else 0.0
        cat = (farmer_row.farmer_category if farmer_row else "landless") or "landless"
        send_res = await send_whatsapp_fruits_id_buttons(
            recipient_phone=from_number,
            acres=acres,
            guntas=guntas,
            hectares=ha,
            farmer_category=cat,
            language_code=confirmed_lang,
            dry_run=dry_run,
        )
        body_text = send_res.get("interactive", {}).get("body", {}).get("text", "")
        return {
            "onboarding": "step_3_fruits_id_retry",
            "whatsapp_onboarding_step": "awaiting_fruits_id",
            "language": confirmed_lang,
            "interactive": send_res.get("interactive"),
            "reply_text": body_text,
            "send_status": send_res,
        }

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "sole_owner",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=has_fid,
            social_category=existing.social_category if existing else "general",
            whatsapp_onboarding_step="completed",
        )
        eligible_result = scheme_service.get_farmer_eligible_schemes(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            state=existing.state if (existing and existing.state) else None,
        )
    finally:
        db.close()

    _update_whatsapp_user_session(
        from_number,
        onboarding_state="COMPLETED",
        total_acres=float(profile.get("total_acres") or 0.0),
        ownership_type=profile.get("ownership_type") or profile.get("rtc_ownership_type"),
    )

    reply_text = _format_onboarding_schemes_summary(profile, eligible_result)
    voice_summary = _format_onboarding_schemes_voice_summary(
        profile, eligible_result, language_code=confirmed_lang
    )
    audio_b64 = await _send_voice_note_text(
        from_number, voice_summary, confirmed_lang, dry_run=dry_run
    )
    send_status = await _deliver_text(from_number, reply_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "completed",
        "whatsapp_onboarding_step": "completed",
        "language": confirmed_lang,
        "profile": profile,
        "eligible_schemes": (eligible_result.get("eligible_schemes") or [])[:3],
        "reply_text": reply_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


# ─────── VOICE-FIRST LOCATION & NATIVE LANGUAGE ONBOARDING HELPERS ──────────

class LocationExtractSchema(BaseModel):
    state: str = ""
    district: str = ""


def _resolve_lat_lon_from_place(district: str, state: str) -> Tuple[Optional[float], Optional[float]]:
    for cand in (district, state):
        low = (cand or "").strip().lower()
        if not low:
            continue
        for key, (k_lat, k_lon, _, _) in location_service.KARNATAKA_DISTRICT_COORDS.items():
            if key in low or low in key:
                return k_lat, k_lon
    return None, None


def _fallback_extract_location(text: str) -> Dict[str, str]:
    """Deterministic fallback extracting (state, district) from text."""
    from routers import schemes as schemes_router
    from routers import weather as weather_router

    cleaned = (text or "").strip()
    if not cleaned:
        return {"state": "", "district": ""}

    # Strip common conversational prefixes
    prefixes = [
        r"^(my\s+(village|town|city|taluk|district|location|place)\s*(is|:)?\s*)",
        r"^(i\s+(am\s+from|live\s+in|stay\s+in)\s+)",
        r"^(location\s*:\s*)",
        r"^(from\s+)",
    ]
    candidate = cleaned
    for pat in prefixes:
        candidate = re.sub(pat, "", candidate, flags=re.IGNORECASE).strip()

    low = candidate.lower()
    if "?" in candidate or any(kw in low for kw in LOCATION_DEPENDENT_KEYWORDS) or low in PROFILE_ONBOARDING_TRIGGERS:
        return {"state": "", "district": ""}

    found_state = ""
    found_district = ""

    for loc in getattr(weather_router, "PAN_INDIA_LOCATIONS", []):
        name = (loc.get("name") or "").lower()
        dist = (loc.get("district") or "").lower()
        if (dist and dist in low) or (name and name.split("(")[0].strip() in low):
            found_district = loc.get("district") or loc.get("name") or ""
            found_state = loc.get("state") or "Karnataka"
            return {"state": found_state, "district": found_district}

    for key, (_, _, dist, st) in location_service.KARNATAKA_DISTRICT_COORDS.items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            return {"state": st, "district": dist}

    for kw, st in getattr(schemes_router, "LOCATION_TO_STATE", {}).items():
        if re.search(rf"\b{re.escape(kw)}\b", low):
            found_district = kw.title()
            found_state = st
            return {"state": found_state, "district": found_district}

    for st_key in language_config.STATE_DEFAULT_LANGUAGE.keys():
        if re.search(rf"\b{re.escape(st_key)}\b", low):
            found_state = st_key.title()
            break

    # If user typed "District, State" or "Village, District, State", split on comma
    if "," in candidate and not found_district:
        parts = [p.strip() for p in candidate.split(",") if p.strip()]
        if len(parts) >= 2:
            last_low = parts[-1].lower()
            if not found_state:
                for st_key in language_config.STATE_DEFAULT_LANGUAGE.keys():
                    if st_key in last_low:
                        found_state = st_key.title()
                        break
            if found_state:
                found_district = parts[-2] if len(parts) >= 2 else parts[0]

    if not found_district and found_state:
        found_district = found_state

    return {"state": found_state, "district": found_district}


async def extract_location_with_gemini(text: str) -> Dict[str, str]:
    """
    Extract Indian state and district from spoken/typed location text using
    Gemini structured JSON output, with deterministic fallback when offline.
    """
    cleaned = (text or "").strip()
    low = cleaned.lower()
    if not cleaned or "?" in cleaned or low in PROFILE_ONBOARDING_TRIGGERS or any(kw in low for kw in LOCATION_DEPENDENT_KEYWORDS):
        return {"state": "", "district": ""}

    if not config.has_gemini():
        return _fallback_extract_location(cleaned)

    try:
        client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=12000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        prompt = (
            "Extract the Indian state and district (or village/city/taluk) from this farmer's location message. "
            "Normalize state names to canonical Indian state/UT names (e.g., Karnataka, Maharashtra, Tamil Nadu, Telangana, Andhra Pradesh, Uttar Pradesh, West Bengal, Gujarat, Punjab, Kerala). "
            "If the message does NOT mention a place/location, return empty strings for both state and district. "
            f'Farmer message: "{cleaned}"'
        )
        resp = await asyncio.to_thread(
            client.models.generate_content,
            model="gemini-3.5-flash-lite",
            contents=[prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=LocationExtractSchema,
                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
            ),
        )
        parsed = json.loads((resp.text or "{}").strip())
        state = (parsed.get("state") or "").strip()
        district = (parsed.get("district") or "").strip()
        if state or district:
            if not state:
                fb = _fallback_extract_location(district)
                state = fb.get("state", "")
            return {"state": state, "district": district}
    except Exception as exc:
        logger.warning("[Location Extract] Gemini structured parse failed (%s); using fallback", exc)

    return _fallback_extract_location(cleaned)


async def _start_location_onboarding(
    from_number: str,
    dry_run: bool,
    trigger_text: str = "",
) -> Dict[str, Any]:
    """Stage 1 (hi -> awaiting_location): greet via Sarvam TTS voice note + short text asking for village, district, or state."""
    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            whatsapp_onboarding_step="awaiting_location",
        )
    finally:
        db.close()

    greet_lang = "en-IN"
    if trigger_text and any("\u0c80" <= ch <= "\u0cff" for ch in trigger_text):
        greet_lang = "kn-IN"
    elif trigger_text and any("\u0900" <= ch <= "\u097f" for ch in trigger_text):
        greet_lang = "hi-IN"

    prompt_text = STAGE1_LOCATION_PROMPTS.get(greet_lang, STAGE1_LOCATION_PROMPTS["en-IN"])
    audio_b64 = await _send_voice_note_text(from_number, prompt_text, greet_lang, dry_run=dry_run)
    send_status = await _deliver_text(from_number, prompt_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "step_0_location",
        "whatsapp_onboarding_step": "awaiting_location",
        "language": greet_lang,
        "reply_text": prompt_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_location_step(
    from_number: str,
    location_text: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    loc_label: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Stage 2 (awaiting_location -> awaiting_language_confirm):
    Accept voice note (Sarvam saaras:v4), text, or WhatsApp location object ->
    extract state & district -> save to SQLite -> resolve state's native language ->
    send Message A (voice note in native language) and Message B (2 confirmation buttons).
    """
    state = ""
    district = ""

    if lat is not None and lon is not None:
        district, state = await _reverse_geocode_nominatim(float(lat), float(lon))
        if (state in ("", "India") or district in ("", "Your Area")) and loc_label:
            fb = await extract_location_with_gemini(loc_label)
            if fb.get("state"):
                state = fb["state"]
            if fb.get("district"):
                district = fb["district"]
    else:
        extracted = await extract_location_with_gemini(location_text or "")
        state = (extracted.get("state") or "").strip()
        district = (extracted.get("district") or "").strip()

    if not state and not district:
        retry_text = (
            "Sorry, I could not catch your village, district, or state. "
            "Please send a voice note, type, or share your GPS location pin "
            "(e.g., 'Shivamogga, Karnataka' or 'Pune, Maharashtra')."
        )
        audio_b64 = await _send_voice_note_text(from_number, retry_text, "en-IN", dry_run=dry_run)
        send_status = await _deliver_text(from_number, retry_text, dry_run)
        res: Dict[str, Any] = {
            "onboarding": "step_0_location_retry",
            "whatsapp_onboarding_step": "awaiting_location",
            "reply_text": retry_text,
            "send_status": send_status,
        }
        if audio_b64:
            res["reply_audio_base64"] = audio_b64
            res["voice"] = True
        return res

    if not state:
        state = "Karnataka"
    if not district:
        district = state
    display_name = f"{district}, {state}" if district.lower() != state.lower() else state
    suggested_lang = language_config.get_state_language(state, default="en-IN")

    if lat is None or lon is None:
        lat, lon = _resolve_lat_lon_from_place(district, state)

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            state=state,
            district=district,
            location_name=display_name,
            latitude=float(lat) if lat is not None else None,
            longitude=float(lon) if lon is not None else None,
            language_code=suggested_lang,
            awaiting_language_choice=True,
            whatsapp_onboarding_step="awaiting_language_confirm",
        )
    finally:
        db.close()

    location_service.update_whatsapp_state(
        phone_number=from_number,
        preferred_language=suggested_lang,
        clear_pending=True,
    )
    _update_whatsapp_user_session(from_number, language_code=suggested_lang, district=district)

    # Message A: Voice note synthesized in that native language
    voice_prompt = NATIVE_ONBOARDING_PROMPTS.get(suggested_lang, NATIVE_ONBOARDING_PROMPTS["en-IN"]).format(
        district=district, state=state
    )
    audio_b64 = await _send_voice_note_text(from_number, voice_prompt, suggested_lang, dry_run=dry_run)
    # Message B: Interactive 2-Button message (titles <= 20 chars)
    btn_res = await send_whatsapp_language_buttons(
        from_number, suggested_lang, district, state, dry_run=dry_run
    )

    res = {
        "onboarding": "step_0_language_confirm",
        "whatsapp_onboarding_step": "awaiting_language_confirm",
        "state": state,
        "district": district,
        "suggested_lang": suggested_lang,
        "language": suggested_lang,
        "profile": profile,
        "interactive": btn_res.get("interactive"),
        "reply_text": voice_prompt,
        "send_status": btn_res,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_confirm_native_language(
    from_number: str,
    suggested_lang: str,
    dry_run: bool,
) -> Dict[str, Any]:
    """Stage 3: Save confirmed language, send thank-you voice note in confirmed language, and advance to awaiting_rtc_ownership."""
    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            language_code=suggested_lang,
            awaiting_language_choice=False,
            whatsapp_onboarding_step="awaiting_rtc_ownership",
        )
    finally:
        db.close()

    location_service.update_whatsapp_state(
        phone_number=from_number,
        preferred_language=suggested_lang,
    )
    _update_whatsapp_user_session(from_number, language_code=suggested_lang)

    confirm_msg = LANGUAGE_CONFIRMED_THANKS.get(suggested_lang, LANGUAGE_CONFIRMED_THANKS["en-IN"])
    audio_b64 = await _send_voice_note_text(from_number, confirm_msg, suggested_lang, dry_run=dry_run)
    await _deliver_text(from_number, confirm_msg, dry_run)

    rtc_res = await _start_rtc_onboarding(from_number, dry_run=dry_run, language_code=suggested_lang)
    result: Dict[str, Any] = {
        "button_id": "lang_confirm_native",
        "language": suggested_lang,
        "confirmation_text": confirm_msg,
        **rtc_res,
    }
    if audio_b64:
        result["reply_audio_base64"] = audio_b64
        result["voice"] = True
    return result


async def _handle_request_custom_language(
    from_number: str,
    current_lang: str,
    dry_run: bool,
) -> Dict[str, Any]:
    """Stage 3b: Set whatsapp_onboarding_step = awaiting_custom_language and send voice + text prompt."""
    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            awaiting_language_choice=True,
            whatsapp_onboarding_step="awaiting_custom_language",
        )
    finally:
        db.close()

    audio_b64 = await _send_voice_note_text(
        from_number, ASK_OTHER_LANGUAGE_MESSAGE, current_lang or "en-IN", dry_run=dry_run
    )
    send_status = await _deliver_text(from_number, ASK_OTHER_LANGUAGE_MESSAGE, dry_run)
    res: Dict[str, Any] = {
        "button_id": "lang_other_voice",
        "onboarding": "step_0_custom_language",
        "whatsapp_onboarding_step": "awaiting_custom_language",
        "awaiting_language_choice": True,
        "language": current_lang or "en-IN",
        "reply_text": ASK_OTHER_LANGUAGE_MESSAGE,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


def _resolve_spoken_or_typed_language(user_input: str) -> Optional[str]:
    return language_config.resolve_language_name(user_input) or _parse_requested_language(user_input)


async def _handle_custom_language_step(
    from_number: str,
    user_input: str,
    current_lang: str = "en-IN",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Resolve spoken/typed language name, save farmer.language, send thank-you voice note, advance to RTC step."""
    chosen_lang = _resolve_spoken_or_typed_language(user_input)
    if not chosen_lang:
        audio_b64 = await _send_voice_note_text(
            from_number, ASK_OTHER_LANGUAGE_MESSAGE, current_lang or "en-IN", dry_run=dry_run
        )
        send_status = await _deliver_text(from_number, ASK_OTHER_LANGUAGE_MESSAGE, dry_run)
        retry_res: Dict[str, Any] = {
            "onboarding": "step_0_custom_language_retry",
            "whatsapp_onboarding_step": "awaiting_custom_language",
            "awaiting_language_choice": True,
            "language": current_lang or "en-IN",
            "reply_text": ASK_OTHER_LANGUAGE_MESSAGE,
            "send_status": send_status,
        }
        if audio_b64:
            retry_res["reply_audio_base64"] = audio_b64
            retry_res["voice"] = True
        return retry_res

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "landless",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            language_code=chosen_lang,
            awaiting_language_choice=False,
            whatsapp_onboarding_step="awaiting_rtc_ownership",
        )
    finally:
        db.close()

    location_service.update_whatsapp_state(
        phone_number=from_number,
        preferred_language=chosen_lang,
    )
    _update_whatsapp_user_session(from_number, language_code=chosen_lang)

    confirm_msg = LANGUAGE_CONFIRMED_THANKS.get(chosen_lang, LANGUAGE_CONFIRMED_THANKS["en-IN"])
    audio_b64 = await _send_voice_note_text(from_number, confirm_msg, chosen_lang, dry_run=dry_run)
    await _deliver_text(from_number, confirm_msg, dry_run)

    rtc_res = await _start_rtc_onboarding(from_number, dry_run=dry_run, language_code=chosen_lang)
    res: Dict[str, Any] = {
        "transcript": user_input,
        "language": chosen_lang,
        "awaiting_language_choice": False,
        "confirmation_text": confirm_msg,
        **rtc_res,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


def _is_valid_mp3(mp3_bytes: bytes) -> bool:
    """Validate that MP3 bytes are non-empty (>500B) and start with a valid MP3 frame sync or ID3 header."""
    if not mp3_bytes or len(mp3_bytes) <= 500:
        return False
    return mp3_bytes.startswith((b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"ID3"))


async def _send_voice_note_text(
    recipient_phone: str, text: str, language_code: str, dry_run: bool = False
) -> Optional[str]:
    """Synthesize plain text via Sarvam AI TTS (when configured) or edge-tts and send as WhatsApp audio."""
    target_lang = language_code or "kn-IN"
    clean_text = _clean_tts_text(text)
    if len(clean_text) > 450:
        clean_text = voice._truncate_speech_text(clean_text, max_len=450)
    if not clean_text:
        print(f"[WhatsApp TTS SKIP] Empty text after stripping markdown (lang={target_lang})", flush=True)
        return None

    audio_bytes = b""
    audio_b64: Optional[str] = None
    try:
        if voice.is_sarvam_tts_enabled():
            try:
                audio_b64 = await voice._sarvam_tts(clean_text, language_code=target_lang)
            except Exception as sarvam_tts_exc:
                if voice._is_sarvam_quota_error(sarvam_tts_exc):
                    voice.activate_sarvam_tts_cooldown(str(sarvam_tts_exc))
                else:
                    logger.warning("[WhatsApp TTS] Sarvam TTS failed (%s); falling back to edge-tts", sarvam_tts_exc)
                audio_b64 = None

        if not audio_b64:
            audio_b64 = await voice.synthesize_speech(clean_text, language_code=target_lang)

        if not audio_b64:
            logger.warning("[WhatsApp TTS] TTS returned empty audio (lang=%s, chars=%d)", target_lang, len(clean_text))
            return None

        audio_bytes = base64.b64decode(audio_b64)
        byte_len = len(audio_bytes)
        if not (_is_valid_mp3(audio_bytes) or audio_bytes.startswith(b"RIFF") or audio_bytes.startswith(b"OggS")):
            logger.warning("[WhatsApp TTS] Invalid audio bytes (byte_len=%d, lang=%s); skipping audio send", byte_len, target_lang)
            return None
        print(f"[WhatsApp TTS] Synthesized audio | lang={target_lang} | chars={len(clean_text)} | byte_len={byte_len}", flush=True)
    except Exception as tts_exc:
        logger.error("[WhatsApp TTS ERROR] TTS synthesis failed (lang=%s): %s", target_lang, tts_exc, exc_info=True)
        return None

    if not dry_run and config.has_whatsapp():
        upload_bytes = audio_bytes
        upload_mime = "audio/mpeg"
        if audio_bytes.startswith(b"RIFF"):
            upload_bytes = await asyncio.to_thread(convert_audio_to_ogg_opus, audio_bytes)
            upload_mime = "audio/ogg" if upload_bytes.startswith(b"OggS") else "audio/wav"
        elif audio_bytes.startswith(b"OggS"):
            upload_mime = "audio/ogg"

        byte_len = len(upload_bytes)
        up_id: Optional[str] = None
        try:
            up_id = await upload_whatsapp_media(upload_bytes, mime_type=upload_mime)
            if not up_id:
                return audio_b64
        except Exception as up_exc:
            logger.error("[WhatsApp TTS Media Upload ERROR] byte_len=%d | exc=%s", byte_len, up_exc, exc_info=True)
            return audio_b64

        try:
            await send_whatsapp_audio(recipient_phone, up_id)
        except Exception as send_exc:
            logger.error("[WhatsApp TTS Audio Send ERROR] media_id=%s | exc=%s", up_id, send_exc, exc_info=True)

    return audio_b64


async def _reverse_geocode_nominatim(lat: float, lon: float) -> Tuple[str, str]:
    """Reverse-geocode lat/lon via OpenStreetMap Nominatim to extract (district, state)."""
    url = f"https://nominatim.openstreetmap.org/reverse?lat={lat}&lon={lon}&format=json&zoom=10"
    headers = {"User-Agent": "FarmAdvisorBot/1.0"}
    try:
        timeout = httpx.Timeout(connect=3.0, read=8.0, write=5.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            addr = resp.json().get("address", {})
            district = (
                addr.get("state_district")
                or addr.get("county")
                or addr.get("city")
                or addr.get("town")
                or addr.get("village")
                or "Your Area"
            )
            state = addr.get("state") or "India"
            return district, state
    except Exception as exc:
        logger.warning("[Nominatim] Reverse geocode failed: %s", exc)
        return "Your Area", "India"


def _map_state_to_language(state: str) -> str:
    """Map Indian state name to its native Sarvam/WhatsApp language code."""
    return language_config.get_state_language(state, default="en-IN")


LANGUAGE_MATCH_RULES: List[Tuple[str, Tuple[str, ...], Tuple[str, ...]]] = [
    (
        "hi-IN",
        ("hi", "hi-in"),
        (
            "hindi", "hindhi", "hindustani",
            "हिंदी", "हिन्दी", "हिनदी",
            "ಹಿಂದಿ", "హిందీ", "హింది", "ஹிந்தி", "இந்தி", "ഹിന്ദി",
        ),
    ),
    (
        "te-IN",
        ("te", "te-in"),
        (
            "telugu", "telgu", "thelegu", "telegu", "telagu",
            "తెలుగు", "तेलुगु", "तेलुगू", "ತೆಲುಗು", "தெலுங்கு", "തെലുങ്ക്", "തെലുഗു",
        ),
    ),
    (
        "ta-IN",
        ("ta", "ta-in"),
        (
            "tamil", "tamizh", "thamil", "thamizh",
            "தமிழ்", "तमिल", "तमिळ", "ತಮಿಳು", "తమిళం", "తమిళ్", "തമിഴ്",
        ),
    ),
    (
        "mr-IN",
        ("mr", "mr-in"),
        (
            "marathi", "marati", "maraathi", "marathee",
            "मराठी", "ಮರಾಠಿ", "మరాఠీ", "మరాఠి", "மராத்தி", "മറാത്തി", "മറാഠി",
        ),
    ),
    (
        "ml-IN",
        ("ml", "ml-in"),
        (
            "malayalam", "malyalam", "malayala", "malayaalam", "malayali",
            "മലയാളം", "मलयालम", "मलयाळम", "ಮಲಯಾಳಂ", "ಮಲೆಯಾಳಂ", "మలయాళం", "మళయాళం", "மலையாளம்",
        ),
    ),
    (
        "kn-IN",
        ("kn", "kn-in"),
        (
            "kannada", "kanada", "kannad", "kannda",
            "ಕನ್ನಡ", "कन्नड़", "कन्नड", "కన్నడ", "కన్నడం", "கன்னடம்", "കന്നഡ",
        ),
    ),
    (
        "bn-IN",
        ("bn", "bn-in"),
        (
            "bengali", "bangla", "bangali",
            "বাংলা", "बंगाली", "बांग्ला", "ಬಂಗಾಳಿ", "బెంగాలీ", "வங்காளம்", "ബംഗാളി",
        ),
    ),
    (
        "gu-IN",
        ("gu", "gu-in"),
        (
            "gujarati", "gujrati",
            "ગુજરાતી", "गुजराती", "ಗುಜರಾತಿ", "గుజరాతీ", "குஜராத்தி", "ഗുജറാത്തി",
        ),
    ),
    (
        "pa-IN",
        ("pa", "pa-in"),
        (
            "punjabi", "panjabi",
            "ਪੰਜਾਬੀ", "पंजाबी", "ಪಂಜಾಬಿ", "పంజాబీ", "பஞ்சாபி", "പഞ്ചാബി",
        ),
    ),
    (
        "en-IN",
        ("en", "eng", "en-in"),
        (
            "english", "inglish", "angrezi", "angreji",
            "ಇಂಗ್ಲಿಷ್", "ಇಂಗ್ಲೀಷ್", "अंग्रेजी", "अंग्रेज़ी", "इंग्लिश", "इंग्रजी",
            "ఇంగ్లీష్", "ఇంగ్లిష్", "ஆங்கிலம்", "இங்கிலீஷ்", "ഇംഗ്ലീഷ്",
        ),
    ),
]


def _normalize_language_input(text: str) -> Tuple[str, List[str]]:
    """Lowercase text and strip punctuation/symbols while preserving Indic combining marks."""
    raw = (text or "").strip().lower()
    cleaned_chars = [
        " " if unicodedata.category(ch).startswith(("P", "S")) else ch
        for ch in raw
    ]
    cleaned = " ".join("".join(cleaned_chars).split())
    return cleaned, cleaned.split()


def _parse_requested_language(text: str) -> Optional[str]:
    """Identify a user's requested language from English names, native scripts, or phonetic variants."""
    cleaned, tokens = _normalize_language_input(text)
    if not cleaned:
        return None
    token_set = set(tokens)

    for lang_code, _, terms in LANGUAGE_MATCH_RULES:
        if any(term in cleaned for term in terms):
            return lang_code

    for lang_code, exact_tokens, _ in LANGUAGE_MATCH_RULES:
        if any(tok in token_set for tok in exact_tokens):
            return lang_code

    return None


async def _sarvam_stt_saaras(audio_bytes: bytes, language_code: str = "unknown", ext: str = ".ogg") -> Tuple[str, str]:
    """Transcribe audio using Sarvam AI STT (saaras:v4)."""
    if not config.has_sarvam():
        raise RuntimeError("SARVAM_API_KEY not configured")
    url = "https://api.sarvam.ai/speech-to-text"
    headers = {"api-subscription-key": config.SARVAM_API_KEY}
    filename = f"voice{ext or '.ogg'}"
    files = {"file": (filename, audio_bytes, "audio/ogg")}
    data = {
        "model": "saaras:v4",
        "mode": "transcribe",
        "language_code": language_code or "unknown",
    }
    timeout = httpx.Timeout(connect=3.0, read=14.0, write=10.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, files=files, data=data)
        resp.raise_for_status()
        res = resp.json()
        transcript = (res.get("transcript") or "").strip()
        detected_lang = res.get("language_code") or (language_code if language_code != "unknown" else "kn-IN")
        return transcript, detected_lang


async def _sarvam_stt_saarika(audio_bytes: bytes, language_code: str = "unknown", ext: str = ".ogg") -> Tuple[str, str]:
    """Transcribe audio using Sarvam STT (saarika:v2.5) with the user's saved language_code."""
    if not config.has_sarvam():
        raise RuntimeError("SARVAM_API_KEY not configured")
    url = "https://api.sarvam.ai/speech-to-text"
    headers = {"api-subscription-key": config.SARVAM_API_KEY}
    filename = f"voice{ext or '.ogg'}"
    files = {"file": (filename, audio_bytes, "audio/ogg")}
    data = {
        "model": "saarika:v2.5",
        "language_code": language_code or "unknown",
    }
    timeout = httpx.Timeout(connect=3.0, read=14.0, write=10.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, files=files, data=data)
        resp.raise_for_status()
        res = resp.json()
        transcript = (res.get("transcript") or "").strip()
        detected_lang = res.get("language_code") or (language_code if language_code != "unknown" else "kn-IN")
        return transcript, detected_lang


async def _gemini_audio_fallback(
    audio_bytes: bytes,
    mime_type: str,
    language_code: str,
    expected_hint: Optional[str] = None,
) -> Tuple[str, str]:
    """Pass audio bytes directly to Gemini via types.Part.from_bytes."""
    if not config.has_gemini():
        err_msg = "GEMINI_API_KEY is missing; cannot analyze audio."
        logger.error("[Gemini Audio] %s", err_msg)
        raise RuntimeError(err_msg)

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=types.HttpOptions(
            timeout=20000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    clean_mime = (mime_type or "audio/ogg").split(";")[0].strip().lower()
    expected = expected_hint or language_code or "Indian language/Kannada/Hindi/English"
    prompt = (
        f"Listen to this farmer's voice message carefully. "
        f"Transcribe this farmer's voice query accurately in its original language "
        f"(expected language: {expected}). "
        "Return ONLY the transcribed text, nothing else. If unintelligible, return an empty string."
    )
    contents = [
        prompt,
        types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
    ]
    candidate_models = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"]
    last_error: Optional[Exception] = None

    for model_name in candidate_models:
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction="You are an expert Indic agricultural speech-to-text transcriber.",
                    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            transcript = (response.text or "").strip()
            if transcript:
                return transcript, language_code or "kn-IN"
        except Exception as exc:
            last_error = exc
            logger.error("[Gemini Audio ERROR] Model %s failed: %s", model_name, exc)
            continue

    raise RuntimeError(f"All Gemini Audio models failed ({candidate_models}): {last_error}")


async def _download_or_validate_audio(
    msg: Dict[str, Any],
    raw_audio_bytes: Optional[bytes],
    dry_run: bool,
    simulated_transcript: Optional[str] = None,
) -> Tuple[bytes, str, str, Optional[str]]:
    """Extract raw audio bytes from incoming message or simulated transcript."""
    if dry_run and simulated_transcript and not raw_audio_bytes:
        return b"", "audio/ogg", ".ogg", simulated_transcript.strip()

    audio_obj = msg.get("audio", {})
    media_id = audio_obj.get("id") if isinstance(audio_obj, dict) else None
    audio_bytes = raw_audio_bytes
    audio_mime = "audio/ogg"
    audio_ext = ".ogg"

    if not audio_bytes and not dry_run and media_id:
        try:
            audio_bytes, audio_mime, audio_ext = await download_whatsapp_media(media_id)
        except Exception as dl_exc:
            logger.error("[WhatsApp Audio Download FAILURE] media_id=%s | exc=%s", media_id, dl_exc, exc_info=True)
            audio_bytes = b""

    return audio_bytes or b"", audio_mime, audio_ext, None


async def _transcribe_whatsapp_audio(
    audio_bytes: bytes,
    audio_mime: str,
    audio_ext: str,
    lang_code: str,
    expected_hint: Optional[str] = None,
) -> Tuple[str, str]:
    """Transcribe WhatsApp audio via Sarvam saaras:v4 (or Gemini audio fallback)."""
    transcript = ""
    detected_lang = lang_code if lang_code != "unknown" else "kn-IN"
    last_exc: Optional[Exception] = None

    if config.has_sarvam():
        try:
            transcript, detected_lang = await _sarvam_stt_saaras(
                audio_bytes,
                language_code=lang_code or "unknown",
                ext=audio_ext or ".ogg",
            )
            if transcript:
                return transcript, detected_lang
        except Exception as exc:
            last_exc = exc
            logger.warning("[WhatsApp STT] Sarvam saaras:v4 failed (%s); trying fallback", exc)

    if config.has_gemini():
        try:
            transcript, detected_lang = await _gemini_audio_fallback(
                audio_bytes,
                audio_mime or "audio/ogg",
                detected_lang,
                expected_hint=expected_hint,
            )
            if transcript:
                return transcript, detected_lang
        except Exception as exc:
            last_exc = exc
            logger.warning("[WhatsApp STT] Gemini audio fallback failed (%s)", exc)

    if last_exc:
        raise last_exc
    raise ValueError("Transcription returned empty text")


async def _handle_rtc_image_in_land_extent_step(
    from_number: str,
    image_bytes: bytes,
    caption: str,
    confirmed_lang: str,
    dry_run: bool,
) -> Dict[str, Any]:
    """Handle a Bhoomi RTC / Pahani photo submitted during awaiting_land_extent."""
    if not image_bytes or len(image_bytes) <= 100:
        reply_text = RESEND_MEDIA_MESSAGES.get(confirmed_lang, RESEND_MEDIA_MESSAGES["en-IN"])
        send_status = await _deliver_text(from_number, reply_text, dry_run)
        return {
            "onboarding": "step_2_rtc_image_error",
            "whatsapp_onboarding_step": "awaiting_land_extent",
            "language": confirmed_lang,
            "status": "error",
            "reply_text": reply_text,
            "send_status": send_status,
        }

    scan_data = await asyncio.to_thread(
        scan.process_scan_bytes,
        image_bytes=image_bytes,
        mode="auto",
        filename="whatsapp_rtc.jpg",
        question=caption or "Extract Bhoomi RTC Pahani acres, guntas, and ownership",
        language=confirmed_lang,
        user_id=from_number,
    )
    scan_res = scan_data.get("result") or {}
    is_rtc = (scan_data.get("mode") == "rtc" or bool(scan_res.get("is_bhoomi_rtc"))) and not scan_res.get("is_blurry_or_unreadable")

    if not is_rtc:
        retry_text = LAND_EXTENT_PROMPTS.get(confirmed_lang, LAND_EXTENT_PROMPTS["en-IN"])
        audio_b64 = await _send_voice_note_text(from_number, retry_text, confirmed_lang, dry_run=dry_run)
        send_status = await _deliver_text(from_number, retry_text, dry_run)
        res: Dict[str, Any] = {
            "onboarding": "step_2_land_extent_retry",
            "whatsapp_onboarding_step": "awaiting_land_extent",
            "mode": scan_data.get("mode"),
            "scan_result": scan_res,
            "language": confirmed_lang,
            "reply_text": retry_text,
            "send_status": send_status,
        }
        if audio_b64:
            res["reply_audio_base64"] = audio_b64
            res["voice"] = True
        return res

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else (scan_res.get("rtc_ownership_type") or "sole_owner"),
            land_acres=float(existing.land_acres if existing else (scan_res.get("rtc_acres") or 0.0)),
            land_guntas=float(existing.land_guntas if existing else (scan_res.get("rtc_guntas") or 0.0)),
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            whatsapp_onboarding_step="awaiting_fruits_id",
        )
    finally:
        db.close()

    send_res = await send_whatsapp_fruits_id_buttons(
        recipient_phone=from_number,
        acres=profile["land_acres"],
        guntas=profile["land_guntas"],
        hectares=profile["land_hectares"],
        farmer_category=profile["farmer_category"],
        language_code=confirmed_lang,
        dry_run=dry_run,
    )
    rtc_summary = format_scan_result_for_whatsapp(scan_data, language=confirmed_lang)
    fruits_body = send_res.get("interactive", {}).get("body", {}).get("text", "")
    combined_reply = f"{rtc_summary}\n\n{fruits_body}".strip()
    audio_b64 = await _send_voice_note_text(from_number, fruits_body, confirmed_lang, dry_run=dry_run)
    res = {
        "onboarding": "step_3_fruits_id_prompt",
        "whatsapp_onboarding_step": "awaiting_fruits_id",
        "mode": "rtc",
        "scan_result": scan_res,
        "profile": profile,
        "language": confirmed_lang,
        "interactive": send_res.get("interactive"),
        "reply_text": combined_reply,
        "send_status": send_res,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


KANNADA_DISTRICT_MAP: Dict[str, str] = {
    "ಹಾಸನ": "Hassan",
    "ಶಿವಮೊಗ್ಗ": "Shivamogga",
    "ಮೈಸೂರು": "Mysuru",
    "ಬೆಳಗಾವಿ": "Belagavi",
    "ಕಲಬುರಗಿ": "Kalaburagi",
    "ಬಳ್ಳಾರಿ": "Ballari",
    "ತುಮಕೂರು": "Tumakuru",
    "ಚಿಕ್ಕಮಗಳೂರು": "Chikkamagaluru",
    "ಮಂಡ್ಯ": "Mandya",
    "ದಾವಣಗೆರೆ": "Davanagere",
    "ಧಾರವಾಡ": "Dharwad",
    "ಹುಬ್ಬಳ್ಳಿ": "Dharwad",
    "ಬೆಂಗಳೂರು": "Bengaluru Urban",
    "ಕೊಡಗು": "Kodagu",
    "ಉಡುಪಿ": "Udupi",
    "ಕೋಲಾರ": "Kolar",
    "ಸಾಗರ": "Shivamogga",
}

RTC_3STEP_PROMPTS = {
    "kn-IN": {
        "ask_location": (
            "🌾 *ರೈತರ RTC / ಯೋಜನೆ ಪ್ರೊಫೈಲ್ ನೋಂದಣಿ (ಹಂತ 1/3)*\n\n"
            "ದಯವಿಟ್ಟು ನಿಮ್ಮ *ಜಿಲ್ಲೆ ಮತ್ತು ಗ್ರಾಮ/ತಾಲ್ಲೂಕಿನ ಹೆಸರನ್ನು* ತಿಳಿಸಿ "
            "(ಉದಾ: `Hassan, Belur` ಅಥವಾ `ಹಾಸನ, ಬೇಲೂರು`)."
        ),
        "ask_landholding": (
            "📍 ಸ್ಥಳ ಉಳಿಸಲಾಗಿದೆ: *{loc}*\n\n"
            "📏 *ಹಂತ 2/3: ಜಮೀನಿನ ವಿಸ್ತೀರ್ಣ ಮತ್ತು ಮಾಲೀಕತ್ವ*\n"
            "ನಿಮ್ಮ ಬಳಿ ಎಷ್ಟು *ಎಕರೆ* ಜಮೀನು ಇದೆ ಮತ್ತು ಮಾಲೀಕತ್ವದ ವಿಧ ಯಾವುದು (*ಸ್ವಂತ / ಜಂಟಿ / ಗೇಣಿ*)?\n"
            "ಉದಾ: `2.5 acres sole` ಅಥವಾ `3 ಎಕರೆ ಜಂಟಿ` ಅಥವಾ `1.5 acres tenant`."
        ),
        "retry_landholding": (
            "📏 ದಯವಿಟ್ಟು ನಿಮ್ಮ ಜಮೀನಿನ *ಎಕರೆ* ಮತ್ತು *ಮಾಲೀಕತ್ವದ ವಿಧ* (ಸ್ವಂತ / ಜಂಟಿ / ಗೇಣಿ) ತಿಳಿಸಿ.\n"
            "ಉದಾ: `2.5 acres sole` ಅಥವಾ `3 ಎಕರೆ ಸ್ವಂತ`."
        ),
        "ask_crops": (
            "✅ ಜಮೀನು ದಾಖಲಾಗಿದೆ: *{acres:g} ಎಕರೆ* ({ownership})\n\n"
            "🌱 *ಹಂತ 3/3: ಮುಖ್ಯ ಬೆಳೆಗಳು*\n"
            "ನೀವು ಬೆಳೆಯುವ *ಮುಖ್ಯ ಬೆಳೆಗಳನ್ನು* ತಿಳಿಸಿ (ಉದಾ: `ಅಡಿಕೆ, ಭತ್ತ` ಅಥವಾ `Areca Nut, Paddy`)."
        ),
        "retry_crops": (
            "🌱 ದಯವಿಟ್ಟು ನೀವು ಬೆಳೆಯುವ *ಮುಖ್ಯ ಬೆಳೆಗಳ ಹೆಸರನ್ನು* ಟೈಪ್ ಮಾಡಿ "
            "(ಉದಾ: `ಅಡಿಕೆ, ಭತ್ತ` ಅಥವಾ `Areca Nut, Paddy`)."
        ),
        "completed": (
            "🎉 *ನಿಮ್ಮ RTC ಪ್ರೊಫೈಲ್ ಪೂರ್ಣಗೊಂಡಿದೆ!*\n"
            "• *ಸ್ಥಳ:* {loc}\n"
            "• *ಜಮೀನು:* {acres:g} ಎಕರೆ ({category})\n"
            "• *ಮಾಲೀಕತ್ವ:* {ownership}\n"
            "• *ಬೆಳೆಗಳು:* {crops}\n"
            "• *ಅರ್ಹ ಯೋಜನೆಗಳು:* {elig_count}\n\n"
            "{top_schemes_text}"
        ),
    },
    "en-IN": {
        "ask_location": (
            "🌾 *Farmer RTC & Scheme Profile Setup (Step 1/3)*\n\n"
            "Please reply with your *District and Village/Taluk* "
            "(e.g., `Hassan, Belur` or share a WhatsApp Location pin)."
        ),
        "ask_landholding": (
            "📍 Location saved: *{loc}*\n\n"
            "📏 *Step 2/3: Land Acreage & Ownership Type*\n"
            "Please share your *total acres* and *ownership type* (*Sole / Joint / Tenant*).\n"
            "Example: `2.5 acres sole`, `4 acres joint`, or `1.5 acres tenant`."
        ),
        "retry_landholding": (
            "📏 Could not read your acreage. Please reply with *acres* and *ownership* (Sole / Joint / Tenant).\n"
            "Example: `2.5 acres sole` or `3 acres joint`."
        ),
        "ask_crops": (
            "✅ Land saved: *{acres:g} acres* ({ownership})\n\n"
            "🌱 *Step 3/3: Primary Crops*\n"
            "What are your *primary crops*? (e.g., `Areca Nut, Paddy` or `Maize, Tomato`)."
        ),
        "retry_crops": (
            "🌱 Please reply with at least one *primary crop* (e.g., `Areca Nut, Paddy`)."
        ),
        "completed": (
            "🎉 *Your RTC Profile is Complete!*\n"
            "• *Location:* {loc}\n"
            "• *Landholding:* {acres:g} acres ({category})\n"
            "• *Ownership:* {ownership}\n"
            "• *Primary Crops:* {crops}\n"
            "• *Eligible Schemes Matched:* {elig_count}\n\n"
            "{top_schemes_text}"
        ),
    },
}


def _resolve_3step_lang(text: Optional[str], session_lang: Optional[str], farmer_lang: Optional[str]) -> str:
    txt = (text or "").strip()
    if txt and any("\u0c80" <= ch <= "\u0cff" for ch in txt):
        return "kn-IN"
    low = txt.lower()
    if low in ("profile", "rtc", "schemes", "register", "my profile", "update profile"):
        if farmer_lang and farmer_lang.startswith("kn"):
            return "kn-IN"
        return "en-IN"
    cand = farmer_lang or session_lang or "en-IN"
    norm = language_config.normalize_language_code(cand, default="en-IN")
    return "kn-IN" if norm.startswith("kn") else "en-IN"


def _parse_3step_district_village(raw_text: str) -> Tuple[Optional[str], Optional[str]]:
    cleaned = re.sub(
        r"^(my\s+(village|district|location|place)\s*(is|:)?\s*|from\s+|i\s+am\s+from\s+)",
        "",
        (raw_text or "").strip(),
        flags=re.IGNORECASE,
    ).strip()
    if not cleaned:
        return None, None

    parts = [p.strip() for p in re.split(r"[,/|\-]+", cleaned) if p.strip()]
    parts = [p for p in parts if p.lower() not in ("karnataka", "india", "district", "taluk", "village")]
    if not parts:
        return None, None

    def _match_direct_dist(tok: str) -> Optional[str]:
        t = tok.strip()
        if t in KANNADA_DISTRICT_MAP:
            return KANNADA_DISTRICT_MAP[t]
        low = t.lower()
        if low in demand_intelligence.DISTRICT_ALIASES:
            return demand_intelligence.DISTRICT_ALIASES[low]
        return None

    def _match_taluk(tok: str) -> Optional[Tuple[str, str]]:
        low = tok.strip().lower()
        return demand_intelligence.TALUK_TO_DISTRICT.get(low)

    district: Optional[str] = None
    village: Optional[str] = None

    if len(parts) == 1:
        direct = _match_direct_dist(parts[0])
        taluk_pair = _match_taluk(parts[0])
        if direct:
            district = direct
        elif taluk_pair:
            village, district = taluk_pair
        else:
            norm = demand_intelligence.normalize_district_name(parts[0])
            district = norm or parts[0].title()
    else:
        d_first = _match_direct_dist(parts[0])
        d_last = _match_direct_dist(parts[-1])
        if d_last and not d_first:
            district = d_last
            village = parts[0]
        elif d_first and not d_last:
            district = d_first
            village = parts[-1]
        elif d_last:
            district = d_last
            village = parts[0]
        else:
            t_first = _match_taluk(parts[0])
            t_last = _match_taluk(parts[-1])
            if t_first:
                village, district = t_first
            elif t_last:
                village, district = t_last
            else:
                district = parts[0].title()
                village = parts[-1]

    return district, village


def _parse_3step_landholding(raw_text: str) -> Tuple[Optional[float], Optional[str]]:
    txt = (raw_text or "").strip()
    if not txt:
        return None, None
    low = txt.lower()

    # Ownership detection
    ownership: Optional[str] = None
    if any(k in low for k in ("joint_holder", "joint_family", "joint", "ಜಂಟಿ")):
        ownership = "joint_holder"
    elif any(k in low for k in ("sharecropper", "share", "ಪಾಲು")):
        ownership = "sharecropper"
    elif any(k in low for k in ("tenant", "lease_tenant", "lease", "rent", "ಗೇಣಿ", "ಗುತ್ತಿಗೆ")):
        ownership = "tenant"
    elif any(k in low for k in ("sole_owner", "sole", "owner", "own", "ಸ್ವಂತ", "ಏಕ")):
        ownership = "sole_owner"

    # Acreage detection (acres + guntas or plain float)
    kn_ac = re.search(r"(\d+(?:\.\d+)?)\s*(?:ಎಕರೆ|acre|acres|ac)\b", low)
    kn_gu = re.search(r"(\d+(?:\.\d+)?)\s*(?:ಗುಂಟೆ|gunta|guntas|guntha)\b", low)
    acres: Optional[float] = None
    if kn_ac or kn_gu:
        ac_val = float(kn_ac.group(1)) if kn_ac else 0.0
        gu_val = float(kn_gu.group(1)) if kn_gu else 0.0
        acres = round(ac_val + gu_val / 40.0, 4)
    else:
        parsed_area = _regex_parse_land_area(txt)
        if parsed_area.get("acres", 0.0) > 0 or parsed_area.get("guntas", 0.0) > 0:
            acres = round(float(parsed_area["acres"]) + float(parsed_area["guntas"]) / 40.0, 4)
        else:
            num_m = re.search(r"(\d+(?:\.\d+)?)", low)
            if num_m:
                acres = round(float(num_m.group(1)), 4)

    if acres is None:
        return None, ownership
    return max(0.0, acres), (ownership or "sole_owner")


def _parse_3step_crops(raw_text: str) -> List[str]:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []
    tokens = [
        p.strip()
        for p in re.split(r"[,;\n]+|\band\b|\bಮತ್ತು\b", cleaned, flags=re.IGNORECASE)
        if p and p.strip()
    ]
    crops: List[str] = []
    seen = set()
    for tok in tokens:
        canon = demand_intelligence.canonicalize_crop_name(tok)
        label = canon or re.sub(r"\s+", " ", tok).strip(" .").title()
        if label and len(label) >= 2 and label.lower() not in seen:
            seen.add(label.lower())
            crops.append(label)
    return crops


async def _start_rtc_3step_onboarding(
    from_number: str,
    dry_run: bool,
    trigger_text: str = "",
    preferred_lang: Optional[str] = None,
) -> Dict[str, Any]:
    lang = preferred_lang or _resolve_3step_lang(trigger_text, None, None)
    short_lang = lang.split("-")[0].lower()

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "sole_owner",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            language_code=lang,
            whatsapp_onboarding_step="awaiting_location",
        )
    finally:
        db.close()

    _update_whatsapp_user_session(
        from_number,
        language_code=short_lang,
        onboarding_state="AWAITING_LOCATION",
    )
    prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["ask_location"]
    audio_b64 = await _send_voice_note_text(from_number, prompt_text, lang, dry_run=dry_run)
    send_status = await _deliver_text(from_number, prompt_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "rtc_3step_location",
        "onboarding_state": "AWAITING_LOCATION",
        "whatsapp_onboarding_step": "awaiting_location",
        "language": lang,
        "reply_text": prompt_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_rtc_3step_location(
    from_number: str,
    location_text: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    loc_label: Optional[str] = None,
    dry_run: bool = False,
    session_lang: Optional[str] = None,
) -> Dict[str, Any]:
    lang = _resolve_3step_lang(location_text or loc_label, session_lang, None)
    short_lang = lang.split("-")[0].lower()

    district: Optional[str] = None
    village: Optional[str] = None
    if lat is not None and lon is not None:
        district, _st = await _reverse_geocode_nominatim(float(lat), float(lon))
        if loc_label:
            d2, v2 = _parse_3step_district_village(loc_label)
            district = d2 or district
            village = v2
    else:
        district, village = _parse_3step_district_village(location_text or "")

    if not district:
        prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["ask_location"]
        send_status = await _deliver_text(from_number, prompt_text, dry_run)
        return {
            "onboarding": "rtc_3step_location_retry",
            "onboarding_state": "AWAITING_LOCATION",
            "whatsapp_onboarding_step": "awaiting_location",
            "language": lang,
            "reply_text": prompt_text,
            "send_status": send_status,
        }

    loc_display = f"{village}, {district}" if village and village.lower() != district.lower() else district
    if lat is None or lon is None:
        lat, lon = _resolve_lat_lon_from_place(district, "Karnataka")

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "sole_owner",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            state="Karnataka",
            district=district,
            village=village,
            location_name=f"{loc_display}, Karnataka",
            latitude=lat,
            longitude=lon,
            language_code=lang,
            whatsapp_onboarding_step="awaiting_landholding",
        )
    finally:
        db.close()

    _update_whatsapp_user_session(
        from_number,
        language_code=short_lang,
        district=district,
        village=village,
        onboarding_state="AWAITING_LANDHOLDING",
    )

    prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["ask_landholding"].format(loc=loc_display)
    audio_b64 = await _send_voice_note_text(from_number, prompt_text, lang, dry_run=dry_run)
    send_status = await _deliver_text(from_number, prompt_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "rtc_3step_landholding",
        "onboarding_state": "AWAITING_LANDHOLDING",
        "whatsapp_onboarding_step": "awaiting_landholding",
        "district": district,
        "village": village,
        "language": lang,
        "reply_text": prompt_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_rtc_3step_landholding(
    from_number: str,
    raw_input: str,
    dry_run: bool = False,
    session_lang: Optional[str] = None,
) -> Dict[str, Any]:
    lang = _resolve_3step_lang(raw_input, session_lang, None)
    short_lang = lang.split("-")[0].lower()

    acres, ownership = _parse_3step_landholding(raw_input)
    if acres is None or ownership is None:
        prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["retry_landholding"]
        send_status = await _deliver_text(from_number, prompt_text, dry_run)
        return {
            "onboarding": "rtc_3step_landholding_retry",
            "onboarding_state": "AWAITING_LANDHOLDING",
            "whatsapp_onboarding_step": "awaiting_landholding",
            "language": lang,
            "reply_text": prompt_text,
            "send_status": send_status,
        }

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=ownership,
            land_acres=acres,
            land_guntas=0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            language_code=lang,
            whatsapp_onboarding_step="awaiting_crops",
        )
    finally:
        db.close()

    _update_whatsapp_user_session(
        from_number,
        language_code=short_lang,
        onboarding_state="AWAITING_CROPS",
        total_acres=acres,
        ownership_type=ownership,
    )

    own_display = ownership.replace("_", " ").title()
    prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["ask_crops"].format(
        acres=acres,
        ownership=own_display,
    )
    audio_b64 = await _send_voice_note_text(from_number, prompt_text, lang, dry_run=dry_run)
    send_status = await _deliver_text(from_number, prompt_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "rtc_3step_crops",
        "onboarding_state": "AWAITING_CROPS",
        "whatsapp_onboarding_step": "awaiting_crops",
        "total_acres": acres,
        "ownership_type": ownership,
        "profile": profile,
        "language": lang,
        "reply_text": prompt_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _handle_rtc_3step_crops(
    from_number: str,
    raw_input: str,
    dry_run: bool = False,
    session_lang: Optional[str] = None,
) -> Dict[str, Any]:
    lang = _resolve_3step_lang(raw_input, session_lang, None)
    short_lang = lang.split("-")[0].lower()

    crops = _parse_3step_crops(raw_input)
    if not crops:
        prompt_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["retry_crops"]
        send_status = await _deliver_text(from_number, prompt_text, dry_run)
        return {
            "onboarding": "rtc_3step_crops_retry",
            "onboarding_state": "AWAITING_CROPS",
            "whatsapp_onboarding_step": "awaiting_crops",
            "language": lang,
            "reply_text": prompt_text,
            "send_status": send_status,
        }

    db = database.SessionLocal()
    try:
        existing = scheme_service.find_farmer_profile(db, user_id=from_number, phone_number=from_number)
        profile = scheme_service.upsert_farmer_land_profile(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            rtc_ownership_type=existing.rtc_ownership_type if existing else "sole_owner",
            land_acres=existing.land_acres if existing else 0.0,
            land_guntas=existing.land_guntas if existing else 0.0,
            has_fruits_id=existing.has_fruits_id if existing else False,
            social_category=existing.social_category if existing else "general",
            primary_crops=crops,
            language_code=lang,
            whatsapp_onboarding_step="completed",
        )
        eligible_result = scheme_service.get_farmer_eligible_schemes(
            db=db,
            user_id=from_number,
            phone_number=from_number,
            state=existing.state if (existing and existing.state) else "Karnataka",
        )
    finally:
        db.close()

    _update_whatsapp_user_session(
        from_number,
        language_code=short_lang,
        onboarding_state="COMPLETED",
        primary_crops=crops,
    )

    elig_schemes = eligible_result.get("eligible_schemes") or []
    top_lines = []
    for idx, sch in enumerate(elig_schemes[:3], start=1):
        title = (sch.get("title_kannada") if short_lang == "kn" and sch.get("title_kannada") else sch.get("title")) or ""
        benefit = sch.get("estimated_benefit_text") or sch.get("benefit_amount") or ""
        top_lines.append(f"{idx}. *{title}* ({benefit})")
    top_schemes_text = "\n".join(top_lines) if top_lines else ""

    loc_str = ", ".join(p for p in (profile.get("village"), profile.get("district")) if p) or "Karnataka"
    own_str = (profile.get("ownership_type") or profile.get("rtc_ownership_type") or "sole_owner").replace("_", " ").title()
    cat_str = profile.get("landholding_farmer_category") or profile.get("farmer_category") or "Marginal"
    reply_text = RTC_3STEP_PROMPTS.get(lang, RTC_3STEP_PROMPTS["en-IN"])["completed"].format(
        loc=loc_str,
        acres=float(profile.get("total_acres") or 0.0),
        category=cat_str,
        ownership=own_str,
        crops=", ".join(crops),
        elig_count=len(elig_schemes),
        top_schemes_text=top_schemes_text,
    ).strip()

    audio_b64 = await _send_voice_note_text(from_number, reply_text, lang, dry_run=dry_run)
    send_status = await _deliver_text(from_number, reply_text, dry_run)
    res: Dict[str, Any] = {
        "onboarding": "completed",
        "onboarding_state": "COMPLETED",
        "whatsapp_onboarding_step": "completed",
        "primary_crops": crops,
        "profile": profile,
        "eligible_schemes": elig_schemes[:3],
        "language": lang,
        "reply_text": reply_text,
        "send_status": send_status,
    }
    if audio_b64:
        res["reply_audio_base64"] = audio_b64
        res["voice"] = True
    return res


async def _dispatch_signal_bg(
    background_tasks: Optional[BackgroundTasks],
    fn,
    **kwargs,
) -> None:
    """Schedule demand signal persistence via BackgroundTasks or worker thread if already in background."""
    if background_tasks is not None:
        background_tasks.add_task(fn, **kwargs)
    else:
        await asyncio.to_thread(fn, **kwargs)


async def process_whatsapp_incoming_message(
    msg: Dict[str, Any],
    from_number: str = "919876543210",
    raw_audio_bytes: Optional[bytes] = None,
    raw_image_bytes: Optional[bytes] = None,
    dry_run: bool = False,
    simulated_transcript: Optional[str] = None,
    background_tasks: Optional[BackgroundTasks] = None,
) -> Dict[str, Any]:
    """
    Process an incoming parsed WhatsApp message with strict sequential onboarding:
    hi -> awaiting_location -> awaiting_language_confirm (or awaiting_custom_language)
       -> awaiting_rtc_ownership -> awaiting_land_extent -> awaiting_fruits_id -> completed.
    Only after `completed` do messages route to normal KrishiMitra multimodal AI advisory.
    """
    msg_type = msg.get("type", "text")
    message_id = msg.get("id")
    metadata: Dict[str, Any] = {"type": msg_type, "from": from_number}
    if message_id:
        metadata["message_id"] = message_id

    if not dry_run and message_id and config.has_whatsapp() and not msg.get("_read_marked"):
        try:
            await mark_whatsapp_message_read(message_id)
            metadata["read_receipt_sent"] = True
        except Exception as e:
            logger.warning("[WhatsApp] Could not send read receipt for %s: %s", message_id, e)
    elif msg.get("_read_marked"):
        metadata["read_receipt_sent"] = True

    user_state = location_service.get_whatsapp_state(from_number)
    saved_loc = location_service.get_saved_user_location(from_number)
    farmer_row = _get_db_farmer_row(from_number)
    onboarding_step = farmer_row.whatsapp_onboarding_step if farmer_row else None
    confirmed_lang = _get_farmer_confirmed_lang(farmer_row, saved_loc, user_state)
    known_district = (
        (saved_loc.get("district") if saved_loc else None)
        or (farmer_row.district if farmer_row else None)
    )
    session_row = _ensure_whatsapp_user_session(
        from_number,
        language_code=confirmed_lang or "kn",
        district=known_district,
    )
    if not (farmer_row and farmer_row.language_code) and session_row.language_code:
        confirmed_lang = language_config.normalize_language_code(session_row.language_code, default="kn-IN")

    # Extract text body early for global greeting / reset checks
    user_text = ""
    low_text = ""
    if msg_type == "text":
        if isinstance(msg.get("text"), dict):
            user_text = msg["text"].get("body", "")
        elif isinstance(msg.get("text"), str):
            user_text = msg["text"]
        user_text = user_text.strip()
        low_text = user_text.lower()

    # ── STAGE 1 TRIGGER: Greeting / Reset or 3-Step RTC Onboarding ────────────
    if msg_type == "text" and low_text in GREETING_TRIGGERS:
        _update_whatsapp_user_session(from_number, onboarding_state="IDLE")
        res = await _start_location_onboarding(from_number, dry_run=dry_run, trigger_text=user_text)
        metadata["transcript"] = user_text
        metadata.update(res)
        return metadata

    sess_state = (session_row.onboarding_state or "IDLE").upper()
    is_completed_profile = (sess_state == "COMPLETED") or (onboarding_step == "completed")

    if msg_type == "text" and low_text in RTC_3STEP_TRIGGERS:
        if not is_completed_profile or low_text in RTC_3STEP_RESTART_TRIGGERS:
            pref_lang = _resolve_3step_lang(
                user_text,
                session_row.language_code,
                farmer_row.language_code if farmer_row else None,
            )
            res = await _start_rtc_3step_onboarding(
                from_number,
                dry_run=dry_run,
                trigger_text=user_text,
                preferred_lang=pref_lang,
            )
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

    # ── 3-STEP RTC ONBOARDING STATE MACHINE (AWAITING_LOCATION/LANDHOLDING/CROPS)
    if sess_state == "AWAITING_LOCATION":
        if msg_type == "location":
            loc_obj = msg.get("location", {})
            lat = loc_obj.get("latitude")
            lon = loc_obj.get("longitude")
            loc_label = loc_obj.get("name") or loc_obj.get("address")
            res = await _handle_rtc_3step_location(
                from_number,
                lat=float(lat) if lat is not None else None,
                lon=float(lon) if lon is not None else None,
                loc_label=loc_label,
                dry_run=dry_run,
                session_lang=session_row.language_code,
            )
            metadata.update(res)
            return metadata
        loc_input = user_text
        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            loc_input = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    loc_input, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code="unknown",
                    )
                except Exception:
                    loc_input = ""
        res = await _handle_rtc_3step_location(
            from_number,
            location_text=loc_input,
            dry_run=dry_run,
            session_lang=session_row.language_code,
        )
        if loc_input:
            metadata["transcript"] = loc_input
        metadata.update(res)
        return metadata

    if sess_state == "AWAITING_LANDHOLDING":
        land_input = user_text
        if msg_type == "interactive":
            land_input = msg.get("interactive", {}).get("button_reply", {}).get("id") or ""
        elif msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            land_input = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    land_input, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code=confirmed_lang,
                    )
                except Exception:
                    land_input = ""
        res = await _handle_rtc_3step_landholding(
            from_number,
            raw_input=land_input,
            dry_run=dry_run,
            session_lang=session_row.language_code,
        )
        if land_input:
            metadata["transcript"] = land_input
        metadata.update(res)
        return metadata

    if sess_state == "AWAITING_CROPS":
        crops_input = user_text
        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            crops_input = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    crops_input, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code=confirmed_lang,
                    )
                except Exception:
                    crops_input = ""
        res = await _handle_rtc_3step_crops(
            from_number,
            raw_input=crops_input,
            dry_run=dry_run,
            session_lang=session_row.language_code,
        )
        if crops_input:
            metadata["transcript"] = crops_input
        metadata.update(res)
        return metadata

    if onboarding_step in (None, ""):
        res = await _start_location_onboarding(from_number, dry_run=dry_run, trigger_text=user_text)
        if user_text:
            metadata["transcript"] = user_text
        metadata.update(res)
        return metadata

    # ── STAGE 2: awaiting_location -> awaiting_language_confirm ───────────────
    if onboarding_step == "awaiting_location":
        if msg_type == "location":
            loc_obj = msg.get("location", {})
            lat = loc_obj.get("latitude")
            lon = loc_obj.get("longitude")
            loc_label = loc_obj.get("name") or loc_obj.get("address")
            if lat is None or lon is None:
                res = await _start_location_onboarding(from_number, dry_run=dry_run)
            else:
                res = await _handle_location_step(
                    from_number, lat=float(lat), lon=float(lon), loc_label=loc_label, dry_run=dry_run
                )
            metadata.update(res)
            return metadata

        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            if sim_txt is not None:
                transcript = sim_txt
            elif not audio_bytes or len(audio_bytes) <= 100:
                reply_text = RESEND_MEDIA_MESSAGES.get("en-IN")
                send_status = await _deliver_text(from_number, reply_text, dry_run)
                metadata.update({
                    "status": "error",
                    "whatsapp_onboarding_step": "awaiting_location",
                    "reply_text": reply_text,
                    "send_status": send_status,
                })
                return metadata
            else:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code="unknown",
                        expected_hint="Indian village, district, or state name",
                    )
                except Exception as exc:
                    res = await _start_location_onboarding(from_number, dry_run=dry_run)
                    metadata.update({"status": "error", "error": str(exc), **res})
                    return metadata

            res = await _handle_location_step(from_number, location_text=transcript, dry_run=dry_run)
            metadata["transcript"] = transcript
            metadata.update(res)
            return metadata

        if msg_type == "text":
            res = await _handle_location_step(from_number, location_text=user_text, dry_run=dry_run)
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

        res = await _start_location_onboarding(from_number, dry_run=dry_run)
        metadata.update(res)
        return metadata

    # ── STAGE 3a: awaiting_language_confirm -> awaiting_custom_language / rtc ─
    if onboarding_step == "awaiting_language_confirm":
        suggested_lang = (
            (farmer_row.language_code if farmer_row else None)
            or language_config.get_state_language(farmer_row.state if farmer_row else None, default="en-IN")
        )
        district = (farmer_row.district if farmer_row else None) or "your area"
        state = (farmer_row.state if farmer_row else None) or "India"

        if msg_type == "interactive":
            button_id = msg.get("interactive", {}).get("button_reply", {}).get("id")
            metadata["button_id"] = button_id
            if button_id == "lang_confirm_native":
                res = await _handle_confirm_native_language(from_number, suggested_lang, dry_run=dry_run)
                metadata.update(res)
                return metadata
            if button_id == "lang_other_voice":
                res = await _handle_request_custom_language(from_number, suggested_lang, dry_run=dry_run)
                metadata.update(res)
                return metadata

        if msg_type == "text":
            metadata["transcript"] = user_text
            if low_text in ("yes", "y", "ok", "confirm", "ಹೌದು", "हाँ", "అవును", "ஆம்", "होय", "അതെ", "হ্যাঁ", "હા", "ਹਾਂ"):
                res = await _handle_confirm_native_language(from_number, suggested_lang, dry_run=dry_run)
                metadata.update(res)
                return metadata
            if _resolve_spoken_or_typed_language(user_text):
                res = await _handle_custom_language_step(
                    from_number, user_text, current_lang=suggested_lang, dry_run=dry_run
                )
                metadata.update(res)
                return metadata

        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            transcript = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code="unknown",
                        expected_hint="Yes or an Indian language name",
                    )
                except Exception:
                    transcript = ""
            if transcript:
                metadata["transcript"] = transcript
                t_low = transcript.strip().lower()
                if t_low in ("yes", "y", "ok", "confirm", "ಹೌದು", "हाँ", "అవును", "ஆம்", "होय", "അതെ"):
                    res = await _handle_confirm_native_language(from_number, suggested_lang, dry_run=dry_run)
                    metadata.update(res)
                    return metadata
                if _resolve_spoken_or_typed_language(transcript):
                    res = await _handle_custom_language_step(
                        from_number, transcript, current_lang=suggested_lang, dry_run=dry_run
                    )
                    metadata.update(res)
                    return metadata

        btn_res = await send_whatsapp_language_buttons(
            from_number, suggested_lang, district, state, dry_run=dry_run
        )
        body_text = btn_res.get("interactive", {}).get("body", {}).get("text", "")
        metadata.update({
            "onboarding": "step_0_language_confirm_retry",
            "whatsapp_onboarding_step": "awaiting_language_confirm",
            "language": suggested_lang,
            "interactive": btn_res.get("interactive"),
            "reply_text": body_text,
            "send_status": btn_res,
        })
        return metadata

    # ── STAGE 3b: awaiting_custom_language -> awaiting_rtc_ownership ──────────
    if onboarding_step == "awaiting_custom_language":
        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            if sim_txt is not None:
                transcript = sim_txt
            elif not audio_bytes or len(audio_bytes) <= 100:
                reply_text = RESEND_MEDIA_MESSAGES.get(confirmed_lang, RESEND_MEDIA_MESSAGES["en-IN"])
                send_status = await _deliver_text(from_number, reply_text, dry_run)
                metadata.update({
                    "status": "error",
                    "whatsapp_onboarding_step": "awaiting_custom_language",
                    "reply_text": reply_text,
                    "send_status": send_status,
                })
                return metadata
            else:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code="unknown",
                        expected_hint="Indian language name (Kannada, Hindi, Telugu, Tamil, Marathi, Malayalam, Bengali, Gujarati, Punjabi, English)",
                    )
                except Exception as exc:
                    res = await _handle_request_custom_language(from_number, confirmed_lang, dry_run=dry_run)
                    metadata.update({"status": "error", "error": str(exc), **res})
                    return metadata

            res = await _handle_custom_language_step(
                from_number, transcript, current_lang=confirmed_lang, dry_run=dry_run
            )
            metadata["transcript"] = transcript
            metadata.update(res)
            return metadata

        if msg_type == "text":
            res = await _handle_custom_language_step(
                from_number, user_text, current_lang=confirmed_lang, dry_run=dry_run
            )
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

        res = await _handle_request_custom_language(from_number, confirmed_lang, dry_run=dry_run)
        metadata.update(res)
        return metadata

    # ── STAGE 4a: awaiting_rtc_ownership -> awaiting_land_extent / fruits_id ──
    if onboarding_step == "awaiting_rtc_ownership":
        if msg_type == "interactive":
            button_id = msg.get("interactive", {}).get("button_reply", {}).get("id") or ""
            metadata["button_id"] = button_id
            res = await _handle_rtc_ownership_step(from_number, button_id, dry_run=dry_run)
            metadata.update(res)
            return metadata

        if msg_type == "text":
            res = await _handle_rtc_ownership_step(from_number, user_text, dry_run=dry_run)
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            transcript = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code=confirmed_lang
                    )
                except Exception:
                    transcript = ""
            res = await _handle_rtc_ownership_step(from_number, transcript, dry_run=dry_run)
            metadata["transcript"] = transcript
            metadata.update(res)
            return metadata

        res = await _handle_rtc_ownership_step(from_number, "", dry_run=dry_run)
        metadata.update(res)
        return metadata

    # ── STAGE 4b: awaiting_land_extent -> awaiting_fruits_id ──────────────────
    if onboarding_step == "awaiting_land_extent":
        if msg_type == "text":
            res = await _handle_land_extent_step(from_number, user_text, dry_run=dry_run)
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            if sim_txt is not None:
                transcript = sim_txt
            elif not audio_bytes or len(audio_bytes) <= 100:
                reply_text = RESEND_MEDIA_MESSAGES.get(confirmed_lang, RESEND_MEDIA_MESSAGES["en-IN"])
                send_status = await _deliver_text(from_number, reply_text, dry_run)
                metadata.update({
                    "status": "error",
                    "whatsapp_onboarding_step": "awaiting_land_extent",
                    "reply_text": reply_text,
                    "send_status": send_status,
                })
                return metadata
            else:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code=confirmed_lang,
                        expected_hint="Land extent in acres and guntas",
                    )
                except Exception as exc:
                    retry_text = LAND_EXTENT_PROMPTS.get(confirmed_lang, LAND_EXTENT_PROMPTS["en-IN"])
                    send_status = await _deliver_text(from_number, retry_text, dry_run)
                    metadata.update({
                        "status": "error",
                        "error": str(exc),
                        "whatsapp_onboarding_step": "awaiting_land_extent",
                        "reply_text": retry_text,
                        "send_status": send_status,
                    })
                    return metadata

            res = await _handle_land_extent_step(from_number, transcript, dry_run=dry_run)
            metadata["transcript"] = transcript
            metadata.update(res)
            return metadata

        if msg_type == "image":
            img_obj = msg.get("image", {})
            caption = img_obj.get("caption", "") if isinstance(img_obj, dict) else msg.get("caption", "")
            media_id = img_obj.get("id") if isinstance(img_obj, dict) else None
            image_bytes = raw_image_bytes
            if not image_bytes and not dry_run and media_id:
                try:
                    image_bytes, _, _ = await download_whatsapp_media(media_id)
                except Exception:
                    image_bytes = b""
            res = await _handle_rtc_image_in_land_extent_step(
                from_number=from_number,
                image_bytes=image_bytes or b"",
                caption=caption,
                confirmed_lang=confirmed_lang,
                dry_run=dry_run,
            )
            metadata.update(res)
            return metadata

        prompt_text = LAND_EXTENT_PROMPTS.get(confirmed_lang, LAND_EXTENT_PROMPTS["en-IN"])
        audio_b64 = await _send_voice_note_text(from_number, prompt_text, confirmed_lang, dry_run=dry_run)
        send_status = await _deliver_text(from_number, prompt_text, dry_run)
        metadata.update({
            "onboarding": "step_2_land_extent_prompt",
            "whatsapp_onboarding_step": "awaiting_land_extent",
            "language": confirmed_lang,
            "reply_text": prompt_text,
            "send_status": send_status,
        })
        if audio_b64:
            metadata["reply_audio_base64"] = audio_b64
            metadata["voice"] = True
        return metadata

    # ── STAGE 4c: awaiting_fruits_id -> completed ─────────────────────────────
    if onboarding_step == "awaiting_fruits_id":
        if msg_type == "interactive":
            button_id = msg.get("interactive", {}).get("button_reply", {}).get("id") or ""
            metadata["button_id"] = button_id
            res = await _handle_fruits_id_step(from_number, button_id, dry_run=dry_run)
            metadata.update(res)
            return metadata

        if msg_type == "text":
            res = await _handle_fruits_id_step(from_number, user_text, dry_run=dry_run)
            metadata["transcript"] = user_text
            metadata.update(res)
            return metadata

        if msg_type == "audio":
            audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
                msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
            )
            transcript = sim_txt or ""
            if sim_txt is None and audio_bytes and len(audio_bytes) > 100:
                try:
                    transcript, _ = await _transcribe_whatsapp_audio(
                        audio_bytes, audio_mime, audio_ext, lang_code=confirmed_lang
                    )
                except Exception:
                    transcript = ""
            res = await _handle_fruits_id_step(from_number, transcript, dry_run=dry_run)
            metadata["transcript"] = transcript
            metadata.update(res)
            return metadata

        res = await _handle_fruits_id_step(from_number, "", dry_run=dry_run)
        metadata.update(res)
        return metadata

    # ── COMPLETED: NORMAL KRISHIMITRA MULTIMODAL AI ADVISORY ──────────────────
    metadata["whatsapp_onboarding_step"] = "completed"

    # 1. Location pin update when completed
    if msg_type == "location":
        loc_obj = msg.get("location", {})
        lat = loc_obj.get("latitude")
        lon = loc_obj.get("longitude")
        if lat is None or lon is None:
            reply_text = LOCATION_ASK_MESSAGES.get(confirmed_lang, LOCATION_ASK_MESSAGES["en-IN"])
            send_status = await _deliver_text(from_number, reply_text, dry_run)
            metadata["reply_text"] = reply_text
            metadata["send_status"] = send_status
            return metadata

        district, state = await _reverse_geocode_nominatim(float(lat), float(lon))
        display_name = f"{district}, {state}"
        saved = location_service.save_user_location(
            user_id=from_number,
            phone_number=from_number,
            latitude=float(lat),
            longitude=float(lon),
            district=district,
            state=state,
            location_name=display_name,
            language_code=confirmed_lang,
            awaiting_language_choice=False,
        )
        _update_whatsapp_user_session(from_number, language_code=confirmed_lang, district=district)
        template = LOCATION_SAVED_MESSAGES.get(confirmed_lang, LOCATION_SAVED_MESSAGES["en-IN"])
        reply_text = template.format(loc=saved["location_name"], lat=float(lat), lon=float(lon))
        audio_b64 = await _send_voice_note_text(from_number, reply_text, confirmed_lang, dry_run=dry_run)
        send_status = await _deliver_text(from_number, reply_text, dry_run)
        metadata.update({
            "location": saved,
            "language": confirmed_lang,
            "reply_text": reply_text,
            "send_status": send_status,
        })
        if audio_b64:
            metadata["reply_audio_base64"] = audio_b64
            metadata["voice"] = True
        return metadata

    # 2. Text query when completed
    if msg_type == "text":
        if low_text in ("schemes", "my schemes", "eligible schemes", "ಯೋಜನೆ"):
            db = database.SessionLocal()
            try:
                elig = scheme_service.get_farmer_eligible_schemes(
                    db=db,
                    user_id=from_number,
                    phone_number=from_number,
                    state=farmer_row.state if (farmer_row and farmer_row.state) else None,
                )
            finally:
                db.close()
            prof = elig.get("profile") or {}
            reply_text = _format_onboarding_schemes_summary(prof, elig)
            voice_summary = _format_onboarding_schemes_voice_summary(prof, elig, language_code=confirmed_lang)
            audio_b64 = await _send_voice_note_text(from_number, voice_summary, confirmed_lang, dry_run=dry_run)
            send_status = await _deliver_text(from_number, reply_text, dry_run)
            metadata.update({
                "transcript": user_text,
                "language": confirmed_lang,
                "eligible_schemes": (elig.get("eligible_schemes") or [])[:3],
                "reply_text": reply_text,
                "send_status": send_status,
            })
            if audio_b64:
                metadata["reply_audio_base64"] = audio_b64
                metadata["voice"] = True
            return metadata

        active_scan_summary, session_district = _get_active_scan_context(from_number)
        detected_lang = _resolve_completed_text_language(
            user_text,
            confirmed_lang,
            default_lang=user_state.get("preferred_language") or "kn-IN",
        )
        location_service.update_whatsapp_state(
            phone_number=from_number, preferred_language=detected_lang
        )
        if detected_lang != session_row.language_code:
            _update_whatsapp_user_session(from_number, language_code=detected_lang)
        loc_label = (
            (saved_loc.get("location_name") if saved_loc else None)
            or (farmer_row.location_name if farmer_row else None)
            or (farmer_row.district if farmer_row else None)
            or session_district
        )
        try:
            advisor_res = await voice.process_voice_or_text(
                query_text=user_text,
                audio_bytes=None,
                language=detected_lang,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
                skip_tts=True,
                scan_context=active_scan_summary,
                session_district=(session_district or known_district) if active_scan_summary else None,
            )
            reply_text = advisor_res["response"]
            metadata["language"] = advisor_res.get("language", detected_lang)
            metadata["status"] = "live"
            await _dispatch_signal_bg(
                background_tasks,
                demand_intelligence.record_query_signal_bg,
                signal_source="whatsapp_query",
                query_text=user_text,
                response_text=reply_text,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
                district=known_district or session_district,
                scan_context=active_scan_summary,
            )
        except Exception as exc:
            logger.error("[WhatsApp Text] Live Gemini processing failed: %s", exc, exc_info=True)
            print(f"[WhatsApp Text ERROR] {type(exc).__name__}: {exc}", flush=True)
            reply_text = ERROR_MESSAGES.get(detected_lang, ERROR_MESSAGES["en-IN"])
            metadata["language"] = detected_lang
            metadata["status"] = "error"
            metadata["error"] = str(exc)

        send_status = await _deliver_text(from_number, reply_text, dry_run)
        metadata["transcript"] = user_text
        metadata["reply_text"] = reply_text
        metadata["send_status"] = send_status
        return metadata

    # 3. Audio / Voice Note when completed
    if msg_type == "audio":
        active_scan_summary, session_district = _get_active_scan_context(from_number)
        audio_bytes, audio_mime, audio_ext, sim_txt = await _download_or_validate_audio(
            msg, raw_audio_bytes, dry_run=dry_run, simulated_transcript=simulated_transcript
        )
        lang_code = confirmed_lang or "kn-IN"

        if sim_txt is not None:
            transcript = sim_txt
            lang_code = _resolve_completed_text_language(transcript, confirmed_lang, default_lang=lang_code)
        else:
            if not audio_bytes or len(audio_bytes) <= 100:
                reply_text = RESEND_MEDIA_MESSAGES.get(lang_code, RESEND_MEDIA_MESSAGES["en-IN"])
                send_status = await _deliver_text(from_number, reply_text, dry_run)
                metadata.update({
                    "status": "error",
                    "error": "Media download failed or byte length <= 100",
                    "reply_text": reply_text,
                    "send_status": send_status,
                })
                return metadata

            try:
                transcript, detected_stt_lang = await _transcribe_whatsapp_audio(
                    audio_bytes, audio_mime, audio_ext, lang_code=lang_code
                )
                script_lang = voice.detect_language_from_text(transcript, default="")
                if script_lang and script_lang != "en-IN":
                    lang_code = script_lang
                elif detected_stt_lang and (detected_stt_lang != "en-IN" or not confirmed_lang):
                    lang_code = detected_stt_lang
            except Exception as gem_exc:
                fallback_msgs = {
                    "kn-IN": "ಧ್ವನಿ ಸಂದೇಶ ಸ್ವೀಕರಿಸಲಾಗಿದೆ. ನಿಮ್ಮ ಧ್ವನಿ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಕೃಷಿ ಪ್ರಶ್ನೆಯನ್ನು ಪಠ್ಯ ಸಂದೇಶದ ಮೂಲಕ ಟೈಪ್ ಮಾಡಿ ಕಳುಹಿಸಿ ಅಥವಾ ಸ್ಪಷ್ಟ ಧ್ವನಿಯಲ್ಲಿ ಮತ್ತೆ ಕಳುಹಿಸಿ.",
                    "hi-IN": "वॉइस संदेश प्राप्त हुआ। आपकी आवाज स्पष्ट नहीं सुनाई दी। कृपया अपना कृषि सवाल टेक्स्ट में लिखकर भेजें या फिर से स्पष्ट बोलें।",
                    "te-IN": "వాయిస్ సందేశం అందింది. మీ ప్రశ్న స్పష్టంగా లేదు. దయచేసి మీ ప్రశ్నను టైప్ చేసి పంపండి లేదా మళ్లీ స్పష్టంగా మాట్లాడండి.",
                    "ta-IN": "குரல் செய்தி பெறப்பட்டது. உங்கள் கேள்வி தெளிவாக இல்லை. தயவுசெய்து உங்கள் கேள்வியை தட்டச்சு செய்து அனுப்பவும் அல்லது மீண்டும் தெளிவாக பேசவும்.",
                    "mr-IN": "व्हॉइस मेसेज मिळाला. तुमचा आवाज स्पष्ट ऐकू आला नाही. कृपया तुमचा शेतीविषयक प्रश्न मेसेजमध्ये टाईप करून पाठवा किंवा पुन्हा स्पष्ट बोला.",
                    "ml-IN": "വോയ്‌സ് സന്ദേശം ലഭിച്ചു, എന്നാൽ വ്യക്തമായി മനസ്സിലായില്ല. ദയവായി നിങ്ങളുടെ ചോദ്യം ടെക്സ്റ്റ് ആയി ടൈപ്പ് ചെയ്ത് അയയ്ക്കുക അല്ലെങ്കിൽ വ്യക്തമായി വീണ്ടും സംസാരിക്കുക.",
                    "en-IN": "Voice note received, but could not transcribe clearly. Please type your agricultural query as a text message or resend a clear voice note.",
                }
                reply_text = fallback_msgs.get(lang_code, fallback_msgs["en-IN"])
                send_status = await _deliver_text(from_number, reply_text, dry_run)
                metadata.update({
                    "status": "error",
                    "error": str(gem_exc),
                    "reply_text": reply_text,
                    "send_status": send_status,
                })
                return metadata

        if lang_code != session_row.language_code:
            location_service.update_whatsapp_state(phone_number=from_number, preferred_language=lang_code)
            _update_whatsapp_user_session(from_number, language_code=lang_code)

        metadata["transcript"] = transcript
        metadata["language"] = lang_code
        loc_label = (
            (saved_loc.get("location_name") if saved_loc else None)
            or (farmer_row.location_name if farmer_row else None)
            or (farmer_row.district if farmer_row else None)
            or session_district
        )

        try:
            advisor_res = await voice.process_voice_or_text(
                query_text=transcript,
                audio_bytes=None,
                language=lang_code,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
                skip_tts=True,
                scan_context=active_scan_summary,
                session_district=(session_district or known_district) if active_scan_summary else None,
            )
            reply_text = advisor_res["response"]
            lang_code = advisor_res.get("language", lang_code)
            metadata["status"] = "live"
            await _dispatch_signal_bg(
                background_tasks,
                demand_intelligence.record_query_signal_bg,
                signal_source="whatsapp_query",
                query_text=transcript,
                response_text=reply_text,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
                district=known_district or session_district,
                scan_context=active_scan_summary,
            )
        except Exception as exc:
            logger.error("[WhatsApp Audio] Live Gemini failed: %s", exc, exc_info=True)
            reply_text = ERROR_MESSAGES.get(lang_code, ERROR_MESSAGES["en-IN"])
            metadata["status"] = "error"
            metadata["error"] = str(exc)

        reply_audio_b64 = await _send_voice_note_text(from_number, reply_text, lang_code, dry_run=dry_run)
        if reply_audio_b64:
            metadata["reply_audio_base64"] = reply_audio_b64
            metadata["voice"] = True

        hdr, q_lbl, a_lbl = VOICE_SUMMARY_HEADERS.get(lang_code, VOICE_SUMMARY_HEADERS["en-IN"])
        summary_text = "\n".join([
            hdr,
            f"• *{q_lbl}:* {transcript}",
            f"• *{a_lbl}:* {reply_text}",
        ])
        send_status = await _deliver_text(from_number, summary_text, dry_run)
        metadata["reply_text"] = reply_text
        metadata["summary_text"] = summary_text
        metadata["send_status"] = send_status
        return metadata

    # 4. Image attachment when completed
    if msg_type == "image":
        img_obj = msg.get("image", {})
        caption = img_obj.get("caption", "") if isinstance(img_obj, dict) else msg.get("caption", "")
        media_id = img_obj.get("id") if isinstance(img_obj, dict) else None

        image_bytes = raw_image_bytes
        image_mime = "image/jpeg"
        if not image_bytes and not dry_run and media_id:
            try:
                image_bytes, image_mime, _ = await download_whatsapp_media(media_id)
            except Exception as dl_exc:
                logger.error("[WhatsApp Image Download FAILURE] media_id=%s | exc=%s", media_id, dl_exc, exc_info=True)
                image_bytes = b""

        detected_lang = (
            _resolve_completed_text_language(caption, confirmed_lang, default_lang="kn-IN")
            if caption and caption.strip()
            else (confirmed_lang or "kn-IN")
        )
        location_service.update_whatsapp_state(phone_number=from_number, preferred_language=detected_lang)

        if not image_bytes or len(image_bytes) <= 100:
            reply_text = RESEND_MEDIA_MESSAGES.get(detected_lang, RESEND_MEDIA_MESSAGES["en-IN"])
            send_status = await _deliver_text(from_number, reply_text, dry_run)
            metadata.update({
                "status": "error",
                "error": "Media download failed or byte length <= 100",
                "media_id": media_id,
                "mime_type": image_mime,
                "reply_text": reply_text,
                "send_status": send_status,
            })
            return metadata

        loc_label = (
            (saved_loc.get("location_name") if saved_loc else None)
            or (farmer_row.location_name if farmer_row else None)
            or (farmer_row.district if farmer_row else None)
        )
        try:
            scan_data = await asyncio.to_thread(
                scan.process_scan_bytes,
                image_bytes=image_bytes,
                mode="auto",
                filename="whatsapp_photo.jpg",
                question=caption,
                language=detected_lang,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
            )
            reply_text = format_scan_result_for_whatsapp(scan_data, language=detected_lang)
            metadata["mode"] = scan_data.get("mode")
            metadata["caption"] = caption
            metadata["language"] = detected_lang
            metadata["scan_result"] = scan_data.get("result")
            metadata["status"] = "live"

            await _dispatch_signal_bg(
                background_tasks,
                demand_intelligence.record_scan_signal_bg,
                scan_payload=scan_data,
                requested_mode="auto",
                question=caption,
                lat=saved_loc["latitude"] if saved_loc else None,
                lon=saved_loc["longitude"] if saved_loc else None,
                location_name=loc_label,
                user_id=from_number,
                district=known_district,
            )

            structured_summary = _build_structured_scan_summary(scan_data)
            if structured_summary:
                _update_whatsapp_user_session(
                    from_number,
                    language_code=detected_lang,
                    district=known_district,
                    last_scan_mode=scan_data.get("mode") or "crop",
                    last_scan_summary=structured_summary,
                )
        except Exception as exc:
            logger.error("[WhatsApp Image Gemini Analysis FAILURE] media_id=%s | exc=%s", media_id, exc, exc_info=True)
            reply_text = ERROR_MESSAGES.get(detected_lang, ERROR_MESSAGES["en-IN"])
            metadata["language"] = detected_lang
            metadata["status"] = "error"
            metadata["error"] = str(exc)

        try:
            reply_audio_b64 = await _send_voice_note_text(
                from_number, reply_text, detected_lang, dry_run=dry_run
            )
            if reply_audio_b64:
                metadata["reply_audio_base64"] = reply_audio_b64
                metadata["voice"] = True
        except Exception as tts_exc:
            logger.error("[WhatsApp Image Voice Reply ERROR] media_id=%s | exc=%s", media_id, tts_exc, exc_info=True)

        send_status = await _deliver_text(from_number, reply_text, dry_run)
        metadata["reply_text"] = reply_text
        metadata["send_status"] = send_status
        return metadata

    # 5. Unsupported message type when completed
    reply_text = (
        "Namaskara! Please send a text query, voice note, crop/bottle photo, "
        "or share your WhatsApp Location pin for live farm advisory."
    )
    send_status = await _deliver_text(from_number, reply_text, dry_run)
    metadata["reply_text"] = reply_text
    metadata["send_status"] = send_status
    return metadata


# ───────────────────────── ROUTE ENDPOINTS ───────────────────────────────────

@router.get("/webhook")
async def verify_webhook(request: Request):
    """Meta Webhook Verification."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    expected_token = config.WHATSAPP_VERIFY_TOKEN or "krishimitra_verify"

    if mode == "subscribe" and token == expected_token:
        try:
            challenge_int = int(challenge) if challenge else 0
            return Response(content=str(challenge_int), media_type="text/plain", status_code=status.HTTP_200_OK)
        except Exception:
            return Response(content=str(challenge or ""), media_type="text/plain", status_code=status.HTTP_200_OK)

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification token mismatch")


def _get_whatsapp_app_secret() -> str:
    """Resolve WHATSAPP_APP_SECRET dynamically from environment or config."""
    env_val = os.getenv("WHATSAPP_APP_SECRET")
    if env_val is not None:
        return env_val.strip()
    return (getattr(config, "WHATSAPP_APP_SECRET", "") or "").strip()


def _verify_whatsapp_signature(
    raw_body: bytes,
    signature_header: Optional[str],
    app_secret: str,
) -> bool:
    """Verify Meta X-Hub-Signature-256 header against raw request body using HMAC-SHA256."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


async def _process_whatsapp_message_background(
    msg: Dict[str, Any],
    from_number: str,
) -> None:
    """Execute media download, Gemini inference, edge-tts, and reply delivery with a fresh DB session."""
    db = database.SessionLocal()
    try:
        await process_whatsapp_incoming_message(msg=msg, from_number=from_number)
    except Exception as exc:
        logger.error(
            "[WhatsApp Background ERROR] message_id=%s from=%s | exc=%s",
            msg.get("id"),
            from_number,
            exc,
            exc_info=True,
        )
    finally:
        db.close()


@router.post("/webhook")
async def incoming_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(database.get_db),
):
    """Meta WhatsApp Cloud API incoming webhook handler."""
    raw_body = await request.body()
    app_secret = _get_whatsapp_app_secret()
    if app_secret:
        signature = request.headers.get("X-Hub-Signature-256")
        if not _verify_whatsapp_signature(raw_body, signature, app_secret):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid X-Hub-Signature-256",
            )

    try:
        payload = json.loads(raw_body)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    entries = payload.get("entry", [])
    if not entries:
        return {"status": "ignored", "reason": "No entry found"}

    for entry in entries:
        changes = entry.get("changes", [])
        for change in changes:
            value = change.get("value", {})
            messages = value.get("messages", [])
            for msg in messages:
                msg_id = msg.get("id")
                from_num = str(msg.get("from", "919876543210"))
                if msg_id:
                    dedup_record = models.ProcessedWhatsAppMessage(
                        message_id=str(msg_id)[:128],
                        sender_phone=from_num[:32],
                    )
                    db.add(dedup_record)
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        logger.info(
                            "[WhatsApp Webhook] Duplicate message_id=%s skipped",
                            msg_id,
                        )
                        continue

                background_tasks.add_task(
                    _process_whatsapp_message_background,
                    msg=msg,
                    from_number=from_num,
                )

    return {"status": "received"}


@router.post("/simulate")
async def simulate_whatsapp_webhook(
    payload: WhatsAppSimulateRequest,
    background_tasks: BackgroundTasks,
):
    """
    Local simulation endpoint for testing WhatsApp text, voice, image, and location workflows.
    """
    body = payload.model_dump(by_alias=True, exclude_unset=False)

    if body.get("entry"):
        entries = body.get("entry", [])
        processed = []
        for entry in entries:
            for change in entry.get("changes", []):
                val = change.get("value", {})
                for msg in val.get("messages", []):
                    from_num = msg.get("from", "919876543210")
                    res = await process_whatsapp_incoming_message(
                        msg=msg,
                        from_number=from_num,
                        dry_run=True,
                        background_tasks=background_tasks,
                    )
                    processed.append(res)
        return {"status": "success", "processed": processed}

    msg_type = payload.type or "text"
    from_number = payload.from_number or "919876543210"

    raw_audio = None
    if payload.audio_base64:
        try:
            raw_audio = base64.b64decode(payload.audio_base64)
        except Exception:
            raw_audio = None

    raw_image = None
    if payload.image_base64:
        try:
            raw_image = base64.b64decode(payload.image_base64)
        except Exception:
            raw_image = None

    synthetic_msg: Dict[str, Any] = {"type": msg_type, "id": "sim_msg_001"}
    if msg_type == "text":
        synthetic_msg["text"] = {"body": payload.text or payload.query or ""}
    elif msg_type == "audio":
        synthetic_msg["audio"] = {"id": "sim_audio_media_id"}
    elif msg_type == "image":
        synthetic_msg["image"] = {
            "id": "sim_image_media_id",
            "caption": payload.caption or "",
        }
    elif msg_type == "location":
        synthetic_msg["location"] = {
            "latitude": payload.latitude,
            "longitude": payload.longitude,
            "name": payload.location_name,
        }
    elif msg_type == "interactive":
        synthetic_msg["interactive"] = payload.interactive or {
            "type": "button_reply",
            "button_reply": {"id": payload.button_id or ""},
        }

    res = await process_whatsapp_incoming_message(
        msg=synthetic_msg,
        from_number=from_number,
        raw_audio_bytes=raw_audio,
        raw_image_bytes=raw_image,
        dry_run=True,
        simulated_transcript=payload.simulated_transcript,
        background_tasks=background_tasks,
    )
    return {"status": "success", "result": res}
