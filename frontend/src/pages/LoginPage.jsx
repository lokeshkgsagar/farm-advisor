import React, { useState, useEffect, useMemo } from 'react'
import {
  Tractor,
  Milk,
  Store,
  Wrench,
  Sprout,
  KeyRound,
  MessageSquareCode,
  UserPlus,
  Phone,
  Lock,
  Building2,
  FileBadge2,
  MapPin,
  User,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  ShieldCheck,
  Eye,
  EyeOff,
  Award,
  Sparkles,
  RefreshCw,
} from 'lucide-react'
import { useI18n } from '../context/I18nContext'
import { useAuth, normalizeBackendRole } from '../context/AuthContext'

const GATEWAY_LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'kn', name: 'ಕನ್ನಡ' },
  { code: 'te', name: 'తెలుగు' },
  { code: 'ta', name: 'தமிழ்' },
  { code: 'hi', name: 'हिन्दी' },
  { code: 'mr', name: 'मराठी' },
]

const GATEWAY_COPY = {
  en: {
    brandTitle: 'Farm Advisor Gateway',
    brandSubtitle: 'Unified Rural Commerce, Dairy Trust & Advisory Platform',
    chooseRoleHeading: 'Select Your Portal Role',
    chooseRoleSub: 'Each portal tailors tools, ledgers, and permissions to your daily workflow.',
    modePin: '4-Digit PIN Login',
    modeOtp: 'SMS OTP Login',
    modeRegister: 'New Account Registration',
    quickAccessTitle: 'Quick One-Tap Role Access',
    quickAccessBadge: 'Authorized Field / Operator Testing',
    quickAccessHint: 'Tap any role below to pre-fill registered credentials (PIN: 1234) and test all 4 portals rapidly.',
    phoneLabelFarmer: 'Member ID or Mobile Number',
    phoneLabelDefault: 'Registered Mobile Number',
    phonePlaceholderFarmer: 'DCS-101 or +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-Digit Security PIN',
    pinPlaceholder: 'Enter 4-digit PIN',
    otpCodeLabel: '6-Digit SMS OTP',
    otpPlaceholder: 'Enter 6-digit OTP',
    sendOtpBtn: 'Send SMS OTP',
    resendIn: 'Resend OTP in',
    resendNow: 'Resend OTP',
    fullNameLabel: 'Full Name / Business Name',
    villageLabel: 'Village / Town / District',
    societyCodeLabel: 'Dairy Society Code (MPCS / DCS)',
    societyCodePlaceholder: 'e.g. DCS-KA-101',
    shopLicenseLabel: 'Shop / Fertilizer License ID',
    shopLicensePlaceholder: 'e.g. LIC-KAR-88421',
    serviceSpecialtyLabel: 'Service Specialty',
    serviceSpecialtyPlaceholder: 'e.g. Borewell & Motor Specialist',
    cattleCountLabel: 'Milking Cattle / Buffaloes',
    signInPinBtn: 'Sign In with PIN',
    verifyOtpBtn: 'Verify OTP & Sign In',
    registerBtn: 'Create Account & Enter Portal',
    publicVerifyLink: 'Verify a Dairy Milk Yield Certificate (Public Buyer Check)',
    roles: {
      farmer: {
        title: 'Farmer View',
        badge: 'Producer & Dairy Member',
        summary: 'Live mandi rates, AI crop/pest advisory, weather, schemes & personal milk passbook.',
        contextHint: 'Auto-links your DCS Member ID to your daily milk pour passbook & Ksheera Dhare DBT.',
      },
      amcs_operator: {
        title: 'Milk Collection Center Portal',
        badge: 'MPCS / AMCS Secretary',
        summary: 'IoT AMCS pour sync, member registry, tamper alerts & SHA-256 cattle yield certificates.',
        contextHint: 'Requires Society Code verification for AMCS pour locking and certificate issuance.',
      },
      agri_shop: {
        title: 'Agri-Shop Owner Portal',
        badge: 'Input Dealer & Kendra',
        summary: 'Daily sales & stock balance sheet, pending farmer credit & verified product trust scores.',
        contextHint: 'Track fertilizers, seeds, pumps & dealer license compliance in one register.',
      },
      service_provider: {
        title: 'Service Provider Portal',
        badge: 'Borewell, Pump & Tech',
        summary: 'Field job ledger, parts vs. service net profit & live farmer-verified success rating.',
        contextHint: 'Showcase verified completion rate to farmers across nearby taluks.',
      },
    },
  },
  kn: {
    brandTitle: 'ರೈತ ಸಹಾಯಕ ಪ್ರವೇಶ ದ್ವಾರ',
    brandSubtitle: 'ಸಮಗ್ರ ಕೃಷಿ, ಹೈನುಗಾರಿಕೆ ವಿಶ್ವಾಸ ಮತ್ತು ವ್ಯಾಪಾರ ವೇದಿಕೆ',
    chooseRoleHeading: 'ನಿಮ್ಮ ಪೋರ್ಟಲ್ ಪಾತ್ರವನ್ನು ಆಯ್ಕೆಮಾಡಿ',
    chooseRoleSub: 'ಪ್ರತಿ ಪೋರ್ಟಲ್ ನಿಮ್ಮ ದೈನಂದಿನ ಕೆಲಸಕ್ಕೆ ತಕ್ಕಂತೆ ಸೇವೆಗಳು ಮತ್ತು ಅನುಮತಿಗಳನ್ನು ನೀಡುತ್ತದೆ.',
    modePin: '4-ಅಂಕಿಯ ಪಿನ್ ಲಾಗಿನ್',
    modeOtp: 'SMS OTP ಲಾಗಿನ್',
    modeRegister: 'ಹೊಸ ಖಾತೆ ನೋಂದಣಿ',
    quickAccessTitle: 'ತ್ವರಿತ ಪಾತ್ರ ಪರೀಕ್ಷಾ ಪ್ರವೇಶ',
    quickAccessBadge: 'ಅಧಿಕೃತ ಕ್ಷೇತ್ರ / ಆಪರೇಟರ್ ಪರೀಕ್ಷೆ',
    quickAccessHint: '4 ಪೋರ್ಟಲ್‌ಗಳನ್ನು ವೇಗವಾಗಿ ಪರೀಕ್ಷಿಸಲು ಕೆಳಗಿನ ಯಾವುದೇ ಪಾತ್ರವನ್ನು ಟ್ಯಾಪ್ ಮಾಡಿ (PIN: 1234).',
    phoneLabelFarmer: 'ಸದಸ್ಯರ ಐಡಿ ಅಥವಾ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ',
    phoneLabelDefault: 'ನೋಂದಾಯಿತ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ',
    phonePlaceholderFarmer: 'DCS-101 ಅಥವಾ +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-ಅಂಕಿಯ ಸುರಕ್ಷತಾ ಪಿನ್',
    pinPlaceholder: '4-ಅಂಕಿಯ ಪಿನ್ ನಮೂದಿಸಿ',
    otpCodeLabel: '6-ಅಂಕಿಯ SMS OTP',
    otpPlaceholder: '6-ಅಂಕಿಯ OTP ನಮೂದಿಸಿ',
    sendOtpBtn: 'SMS OTP ಕಳುಹಿಸಿ',
    resendIn: 'ಮರುಕಳುಹಿಸಿ',
    resendNow: 'OTP ಮರುಕಳುಹಿಸಿ',
    fullNameLabel: 'ಪೂರ್ಣ ಹೆಸರು / ವ್ಯಾಪಾರದ ಹೆಸರು',
    villageLabel: 'ಗ್ರಾಮ / ಪಟ್ಟಣ / ಜಿಲ್ಲೆ',
    societyCodeLabel: 'ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಕೋಡ್ (DCS)',
    societyCodePlaceholder: 'ಉದಾ. DCS-KA-101',
    shopLicenseLabel: 'ಅಂಗಡಿ / ಪರವಾನಗಿ ಐಡಿ',
    shopLicensePlaceholder: 'ಉದಾ. LIC-KAR-88421',
    serviceSpecialtyLabel: 'ಸೇವಾ ವಿಶೇಷತೆ',
    serviceSpecialtyPlaceholder: 'ಉದಾ. ಬೋರ್‌ವೆಲ್ ಮತ್ತು ಪಂಪ್ ತಜ್ಞ',
    cattleCountLabel: 'ಹಸು / ಎಮ್ಮೆಗಳ ಸಂಖ್ಯೆ',
    signInPinBtn: 'ಪಿನ್ ಮೂಲಕ ಲಾಗಿನ್ ಆಗಿ',
    verifyOtpBtn: 'OTP ಪರಿಶೀಲಿಸಿ & ಲಾಗಿನ್ ಆಗಿ',
    registerBtn: 'ಖಾತೆ ತೆರೆಯಿರಿ & ಪೋರ್ಟಲ್ ಪ್ರವೇಶಿಸಿ',
    publicVerifyLink: 'ಹಾಲಿನ ಇಳುವರಿ ಪ್ರಮಾಣಪತ್ರ ಪರಿಶೀಲಿಸಿ (ಸಾರ್ವಜನಿಕ ಪರಿಶೀಲನೆ)',
    roles: {
      farmer: {
        title: 'ರೈತ ವೀಕ್ಷಣೆ',
        badge: 'ರೈತ ಮತ್ತು ಡೈರಿ ಸದಸ್ಯ',
        summary: 'ಮಂಡಿ ದರಗಳು, AI ಬೆಳೆ ಸಲಹೆ, ಹವಾಮಾನ, ಯೋಜನೆಗಳು ಮತ್ತು ವೈಯಕ್ತಿಕ ಹಾಲಿನ ಪಾಸ್‌ಬುಕ್.',
        contextHint: 'ನಿಮ್ಮ DCS ಸದಸ್ಯ ಐಡಿಯನ್ನು ದೈನಂದಿನ ಹಾಲಿನ ಪಾಸ್‌ಬುಕ್‌ಗೆ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಜೋಡಿಸುತ್ತದೆ.',
      },
      amcs_operator: {
        title: 'ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ ಪೋರ್ಟಲ್',
        badge: 'MPCS / AMCS ಕಾರ್ಯದರ್ಶಿ',
        summary: 'IoT AMCS ಸಿಂಕ್, ಸದಸ್ಯರ ಪಟ್ಟಿ, ಭದ್ರತಾ ಎಚ್ಚರಿಕೆಗಳು ಮತ್ತು SHA-256 ಇಳುವರಿ ಪ್ರಮಾಣಪತ್ರ.',
        contextHint: 'AMCS ಹಾಲು ದೃಢೀಕರಣ ಮತ್ತು ಪ್ರಮಾಣಪತ್ರ ವಿತರಣೆಗೆ ಸಂಘದ ಕೋಡ್ ಅಗತ್ಯವಿದೆ.',
      },
      agri_shop: {
        title: 'ಕೃಷಿ-ಅಂಗಡಿ ಮಾಲೀಕರ ಪೋರ್ಟಲ್',
        badge: 'ಕೃಷಿ ಪರಿಕರ ಮಾರಾಟಗಾರ',
        summary: 'ದೈನಂದಿನ ಮಾರಾಟ ಮತ್ತು ಸ್ಟಾಕ್ ಲೆಕ್ಕ, ರೈತರ ಬಾಕಿ ಮತ್ತು ಗ್ರಾಹಕ ವಿಶ್ವಾಸ ದರ.',
        contextHint: 'ಗೊಬ್ಬರ, ಬೀಜ, ಪಂಪ್ ಮಾರಾಟ ಮತ್ತು ಪರವಾನಗಿ ವಿವರಗಳನ್ನು ನಿರ್ವಹಿಸಿ.',
      },
      service_provider: {
        title: 'ಸೇವಾ ಪೂರೈಕೆದಾರ ಪೋರ್ಟಲ್',
        badge: 'ಬೋರ್‌ವೆಲ್, ಪಂಪ್ & ಮೆಕ್ಯಾನಿಕ್',
        summary: 'ಕ್ಷೇತ್ರ ಸೇವಾ ಲೆಕ್ಕ, ಖರ್ಚು-ಲಾಭ ಮತ್ತು ರೈತ-ಪರಿಶೀಲಿತ ಯಶಸ್ಸಿನ ದರ.',
        contextHint: 'ಹತ್ತಿರದ ತಾಲ್ಲೂಕುಗಳ ರೈತರಿಗೆ ನಿಮ್ಮ ಪರಿಶೀಲಿತ ಸೇವಾ ವಿಶ್ವಾಸಾರ್ಹತೆಯನ್ನು ತೋರಿಸಿ.',
      },
    },
  },
  te: {
    brandTitle: 'రైతు సలహాదారు ప్రవేశ ద్వారం',
    brandSubtitle: 'సమగ్ర గ్రామీణ వాణిజ్యం, పాడి విశ్వాసం & సలహా వేదిక',
    chooseRoleHeading: 'మీ పోర్టల్ పాత్రను ఎంచుకోండి',
    chooseRoleSub: 'ప్రతి పోర్టల్ మీ రోజువారీ పనికి అనుగుణంగా సాధనాలు మరియు అనుమతులను అందిస్తుంది.',
    modePin: '4-అంకెల PIN లాగిన్',
    modeOtp: 'SMS OTP లాగిన్',
    modeRegister: 'కొత్త ఖాతా నమోదు',
    quickAccessTitle: 'త్వరిత వన్-ట్యాప్ పాత్ర పరీక్ష',
    quickAccessBadge: 'ఫీల్డ్ / ఆపరేటర్ పరీక్ష కోసం',
    quickAccessHint: '4 పోర్టల్‌లను త్వరగా పరీక్షించడానికి ఏదైనా పాత్రను ట్యాప్ చేయండి (PIN: 1234).',
    phoneLabelFarmer: 'సభ్యుని ID లేదా మొబైల్ నంబర్',
    phoneLabelDefault: 'నమోదిత మొబైల్ నంబర్',
    phonePlaceholderFarmer: 'DCS-101 లేదా +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-అంకెల భద్రతా PIN',
    pinPlaceholder: '4-అంకెల PIN నమోదు చేయండి',
    otpCodeLabel: '6-అంకెల SMS OTP',
    otpPlaceholder: '6-అంకెల OTP నమోదు చేయండి',
    sendOtpBtn: 'SMS OTP పంపండి',
    resendIn: 'మళ్ళీ పంపండి',
    resendNow: 'OTP మళ్ళీ పంపండి',
    fullNameLabel: 'పూర్తి పేరు / వ్యాపార పేరు',
    villageLabel: 'గ్రామం / పట్టణం / జిల్లా',
    societyCodeLabel: 'పాల సొసైటీ కోడ్ (DCS)',
    societyCodePlaceholder: 'ఉదా. DCS-KA-101',
    shopLicenseLabel: 'షాప్ / లైసెన్స్ ID',
    shopLicensePlaceholder: 'ఉదా. LIC-KAR-88421',
    serviceSpecialtyLabel: 'సేవా నైపుణ్యం',
    serviceSpecialtyPlaceholder: 'ఉదా. బోర్‌వెల్ & మోటార్ నిపుణుడు',
    cattleCountLabel: 'పాల పశువుల సంఖ్య',
    signInPinBtn: 'PIN తో సైన్ ఇన్ చేయండి',
    verifyOtpBtn: 'OTP నిర్ధారించి సైన్ ఇన్ చేయండి',
    registerBtn: 'ఖాతా సృష్టించి పోర్టల్‌లోకి వెళ్ళండి',
    publicVerifyLink: 'పాల దిగుబడి సర్టిఫికేట్ తనిఖీ చేయండి (పబ్లిక్ వెరిఫికేషన్)',
    roles: {
      farmer: {
        title: 'రైతు వీక్షణ',
        badge: 'రైతు & డెయిరీ సభ్యుడు',
        summary: 'మండీ ధరలు, AI పంట సలహా, వాతావరణం, పథకాలు & వ్యక్తిగత పాల పాస్‌బుక్.',
        contextHint: 'మీ DCS సభ్యుని IDని మీ రోజువారీ పాల పాస్‌బుక్‌కు ఆటోమేటిక్‌గా లింక్ చేస్తుంది.',
      },
      amcs_operator: {
        title: 'పాల సేకరణ కేంద్రం పోర్టల్',
        badge: 'MPCS / AMCS కార్యదర్శి',
        summary: 'IoT AMCS సింక్, సభ్యుల జాబితా, భద్రతా హెచ్చరికలు & SHA-256 పాల సర్టిఫికేట్లు.',
        contextHint: 'AMCS సింక్ మరియు సర్టిఫికేట్ జారీకి సొసైటీ కోడ్ ధృవీకరణ అవసరం.',
      },
      agri_shop: {
        title: 'అగ్రి-షాప్ యజమాని పోర్టల్',
        badge: 'ఎరువులు & విత్తనాల డీలర్',
        summary: 'రోజువారీ అమ్మకాలు & స్టాక్ లెక్క, రైతుల బాకీలు & ఉత్పత్తి విశ్వాస రేటింగ్.',
        contextHint: 'ఎరువులు, విత్తనాలు, పంపుల విక్రయాలు మరియు లైసెన్స్ వివరాలను ట్రాక్ చేయండి.',
      },
      service_provider: {
        title: 'సేవా ప్రదాత పోర్టల్',
        badge: 'బోర్‌వెల్, పంప్ & మెకానిక్',
        summary: 'ఫీల్డ్ జాబ్ ఖాతా, ఖర్చులు-లాభం & రైతు ధృవీకరించిన విజయ రేటు.',
        contextHint: 'సమీప మండలాల రైతులకు మీ ధృవీకరించబడిన సేవా నాణ్యతను చూపండి.',
      },
    },
  },
  ta: {
    brandTitle: 'விவசாய ஆலோசகர் நுழைவாயில்',
    brandSubtitle: 'ஒருங்கிணைந்த வேளாண் வணிகம், பால் நம்பிக்கை & ஆலோசனை தளம்',
    chooseRoleHeading: 'உங்கள் போர்டல் பங்கைத் தேர்ந்தெடுக்கவும்',
    chooseRoleSub: 'ஒவ்வொரு போர்டலும் உங்கள் தினசரி பணிக்கு ஏற்ப கருவிகள் மற்றும் அனுமதிகளை வழங்குகிறது.',
    modePin: '4-இலக்க PIN உள்நுழைவு',
    modeOtp: 'SMS OTP உள்நுழைவு',
    modeRegister: 'புதிய கணக்கு பதிவு',
    quickAccessTitle: 'விரைவு பங்கு சோதனை அணுகல்',
    quickAccessBadge: 'அங்கீகரிக்கப்பட்ட கள சோதனை',
    quickAccessHint: '4 போர்டல்களையும் விரைவாக சோதிக்க கீழே உள்ள பங்கைத் தட்டவும் (PIN: 1234).',
    phoneLabelFarmer: 'உறுப்பினர் ID அல்லது மொபைல் எண்',
    phoneLabelDefault: 'பதிவு செய்யப்பட்ட மொபைல் எண்',
    phonePlaceholderFarmer: 'DCS-101 அல்லது +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-இலக்க பாதுகாப்பு PIN',
    pinPlaceholder: '4-இலக்க PIN உள்ளிடவும்',
    otpCodeLabel: '6-இலக்க SMS OTP',
    otpPlaceholder: '6-இலக்க OTP உள்ளிடவும்',
    sendOtpBtn: 'SMS OTP அனுப்பு',
    resendIn: 'மீண்டும் அனுப்ப',
    resendNow: 'OTP மீண்டும் அனுப்பு',
    fullNameLabel: 'முழு பெயர் / வணிக பெயர்',
    villageLabel: 'கிராமம் / நகரம் / மாவட்டம்',
    societyCodeLabel: 'பால் கூட்டுறவு குறியீடு (DCS)',
    societyCodePlaceholder: 'எ.கா. DCS-KA-101',
    shopLicenseLabel: 'கடை / உரிமம் ID',
    shopLicensePlaceholder: 'எ.கா. LIC-KAR-88421',
    serviceSpecialtyLabel: 'சேவை சிறப்புத் துறை',
    serviceSpecialtyPlaceholder: 'எ.கா. போர்வெல் & மோட்டார் நிபுணர்',
    cattleCountLabel: 'கறவை மாடுகள் எண்ணிக்கை',
    signInPinBtn: 'PIN மூலம் உள்நுழையவும்',
    verifyOtpBtn: 'OTP சரிபார்த்து உள்நுழையவும்',
    registerBtn: 'கணக்கை உருவாக்கி போர்டலுக்குள் செல்லவும்',
    publicVerifyLink: 'பால் உற்பத்தி சான்றிதழை சரிபார்க்கவும் (பொது சோதனை)',
    roles: {
      farmer: {
        title: 'விவசாயி பார்வை',
        badge: 'விவசாயி & பால் உறுப்பினர்',
        summary: 'மண்டி விலைகள், AI பயிர் ஆலோசனை, வானிலை, திட்டங்கள் & பால் பாஸ்புக்.',
        contextHint: 'உங்கள் DCS உறுப்பினர் ID-ஐ தினசரி பால் பாஸ்புக்குடன் தானாக இணைக்கிறது.',
      },
      amcs_operator: {
        title: 'பால் சேகரிப்பு மையம் போர்டல்',
        badge: 'MPCS / AMCS செயலாளர்',
        summary: 'IoT AMCS ஒத்திசைவு, உறுப்பினர் பட்டியல், பாதுகாப்பு எச்சரிக்கை & SHA-256 சான்றிதழ்.',
        contextHint: 'AMCS பதிவு மற்றும் சான்றிதழ் வழங்க சங்கக் குறியீடு சரிபார்ப்பு தேவை.',
      },
      agri_shop: {
        title: 'வேளாண் கடை உரிமையாளர் போர்டல்',
        badge: 'இடுபொருள் விற்பனையாளர்',
        summary: 'தினசரி விற்பனை & இருப்பு கணக்கு, விவசாயி கடன் மற்றும் நம்பகத்தன்மை மதிப்பீடு.',
        contextHint: 'உரம், விதை, பம்ப் விற்பனை மற்றும் உரிம விவரங்களை நிர்வகிக்கவும்.',
      },
      service_provider: {
        title: 'சேவை வழங்குநர் போர்டல்',
        badge: 'போர்வெல், பம்ப் & தொழில்நுட்பம்',
        summary: 'களப் பணி கணக்கு, செலவு-லாபம் & விவசாயி சரிபார்த்த வெற்றி விகிதம்.',
        contextHint: 'அருகிலுள்ள தாலுகா விவசாயிகளுக்கு உங்கள் நம்பகமான சேவையை காட்டுங்கள்.',
      },
    },
  },
  hi: {
    brandTitle: 'किसान सलाहकार प्रवेश द्वार',
    brandSubtitle: 'एकीकृत कृषि व्यापार, डेयरी विश्वास एवं सलाह मंच',
    chooseRoleHeading: 'अपना पोर्टल रोल चुनें',
    chooseRoleSub: 'प्रत्येक पोर्टल आपके दैनिक कार्य के अनुसार टूल्स और अनुमतियाँ प्रदान करता है।',
    modePin: '4-अंकीय PIN लॉगिन',
    modeOtp: 'SMS OTP लॉगिन',
    modeRegister: 'नया खाता पंजीकरण',
    quickAccessTitle: 'त्वरित वन-टैप रोल एक्सेस',
    quickAccessBadge: 'फील्ड / ऑपरेटर परीक्षण',
    quickAccessHint: 'सभी 4 पोर्टल तुरंत जांचने के लिए किसी भी रोल पर टैप करें (PIN: 1234)।',
    phoneLabelFarmer: 'सदस्य आईडी या मोबाइल नंबर',
    phoneLabelDefault: 'पंजीकृत मोबाइल नंबर',
    phonePlaceholderFarmer: 'DCS-101 या +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-अंकीय सुरक्षा PIN',
    pinPlaceholder: '4-अंकीय PIN दर्ज करें',
    otpCodeLabel: '6-अंकीय SMS OTP',
    otpPlaceholder: '6-अंकीय OTP दर्ज करें',
    sendOtpBtn: 'SMS OTP भेजें',
    resendIn: 'पुनः भेजें',
    resendNow: 'OTP पुनः भेजें',
    fullNameLabel: 'पूरा नाम / व्यवसाय का नाम',
    villageLabel: 'गाँव / शहर / जिला',
    societyCodeLabel: 'डेयरी सोसायटी कोड (DCS)',
    societyCodePlaceholder: 'जैसे DCS-KA-101',
    shopLicenseLabel: 'दुकान / लाइसेंस ID',
    shopLicensePlaceholder: 'जैसे LIC-KAR-88421',
    serviceSpecialtyLabel: 'सेवा विशेषज्ञता',
    serviceSpecialtyPlaceholder: 'जैसे बोरवेल और मोटर विशेषज्ञ',
    cattleCountLabel: 'दुधारू पशुओं की संख्या',
    signInPinBtn: 'PIN से लॉगिन करें',
    verifyOtpBtn: 'OTP सत्यापित कर लॉगिन करें',
    registerBtn: 'खाता बनाएं और पोर्टल खोलें',
    publicVerifyLink: 'दुग्ध उत्पादन प्रमाणपत्र सत्यापित करें (सार्वजनिक जांच)',
    roles: {
      farmer: {
        title: 'किसान पोर्टल',
        badge: 'किसान एवं डेयरी सदस्य',
        summary: 'मंडी भाव, AI फसल सलाह, मौसम, सरकारी योजनाएं और व्यक्तिगत दुग्ध पासबुक।',
        contextHint: 'आपकी DCS सदस्य आईडी को दैनिक दूध पासबुक से स्वतः जोड़ता है।',
      },
      amcs_operator: {
        title: 'दुग्ध संग्रहण केंद्र पोर्टल',
        badge: 'MPCS / AMCS सचिव',
        summary: 'IoT AMCS सिंक, सदस्य निर्देशिका, सुरक्षा अलर्ट और SHA-256 उत्पादन प्रमाणपत्र।',
        contextHint: 'AMCS लॉक और प्रमाणपत्र जारी करने के लिए सोसायटी कोड सत्यापन आवश्यक है।',
      },
      agri_shop: {
        title: 'कृषि दुकान मालिक पोर्टल',
        badge: 'खाद-बीज एवं कृषि केंद्र',
        summary: 'दैनिक बिक्री व स्टॉक बहीखाता, किसान उधार और सत्यापित उत्पाद विश्वास स्कोर।',
        contextHint: 'खाद, बीज, पंप बिक्री और लाइसेंस विवरण एक ही रजिस्टर में संभालें।',
      },
      service_provider: {
        title: 'सेवा प्रदाता पोर्टल',
        badge: 'बोरवेल, पंप एवं मैकेनिक',
        summary: 'फील्ड जॉब बहीखाता, खर्च-मुनाफा और किसानों द्वारा सत्यापित सफलता दर।',
        contextHint: 'आसपास के किसानों को अपनी सत्यापित कार्य गुणवत्ता दिखाएं।',
      },
    },
  },
  mr: {
    brandTitle: 'शेतकरी सल्लागार प्रवेशद्वार',
    brandSubtitle: 'एकात्मिक कृषी व्यापार, दुग्ध विश्वास आणि सल्ला मंच',
    chooseRoleHeading: 'तुमची पोर्टल भूमिका निवडा',
    chooseRoleSub: 'प्रत्येक पोर्टल तुमच्या दैनंदिन कामासाठी योग्य साधने आणि परवानग्या देते.',
    modePin: '4-अंकी PIN लॉगिन',
    modeOtp: 'SMS OTP लॉगिन',
    modeRegister: 'नवीन खाते नोंदणी',
    quickAccessTitle: 'जलद वन-टॅप भूमिका प्रवेश',
    quickAccessBadge: 'फील्ड / ऑपरेटर चाचणी',
    quickAccessHint: 'सर्व 4 पोर्टल पटकन तपासण्यासाठी खालील कोणत्याही भूमिकेवर टॅप करा (PIN: 1234).',
    phoneLabelFarmer: 'सदस्य आयडी किंवा मोबाईल नंबर',
    phoneLabelDefault: 'नोंदणीकृत मोबाईल नंबर',
    phonePlaceholderFarmer: 'DCS-101 किंवा +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-अंकी सुरक्षा PIN',
    pinPlaceholder: '4-अंकी PIN टाका',
    otpCodeLabel: '6-अंकी SMS OTP',
    otpPlaceholder: '6-अंकी OTP टाका',
    sendOtpBtn: 'SMS OTP पाठवा',
    resendIn: 'पुन्हा पाठवा',
    resendNow: 'OTP पुन्हा पाठवा',
    fullNameLabel: 'पूर्ण नाव / व्यवसायाचे नाव',
    villageLabel: 'गाव / शहर / जिल्हा',
    societyCodeLabel: 'दुग्ध सोसायटी कोड (DCS)',
    societyCodePlaceholder: 'उदा. DCS-KA-101',
    shopLicenseLabel: 'दुकान / परवाना ID',
    shopLicensePlaceholder: 'उदा. LIC-KAR-88421',
    serviceSpecialtyLabel: 'सेवा विशेषज्ञता',
    serviceSpecialtyPlaceholder: 'उदा. बोअरवेल आणि पंप तज्ञ',
    cattleCountLabel: 'दुभत्या जनावरांची संख्या',
    signInPinBtn: 'PIN ने लॉगिन करा',
    verifyOtpBtn: 'OTP तपासून लॉगिन करा',
    registerBtn: 'खाते तयार करा आणि पोर्टल उघडा',
    publicVerifyLink: 'दुग्ध उत्पादन प्रमाणपत्र तपासा (सार्वजनिक पडताळणी)',
    roles: {
      farmer: {
        title: 'शेतकरी दृश्य',
        badge: 'शेतकरी आणि डेअरी सदस्य',
        summary: 'बाजारभाव, AI पीक सल्ला, हवामान, योजना आणि वैयक्तिक दूध पासबुक.',
        contextHint: 'तुमचा DCS सदस्य आयडी दैनंदिन दूध पासबुकशी आपोआप जोडतो.',
      },
      amcs_operator: {
        title: 'दूध संकलन केंद्र पोर्टल',
        badge: 'MPCS / AMCS सचिव',
        summary: 'IoT AMCS सिंक, सदस्य यादी, सुरक्षा सूचना आणि SHA-256 उत्पादन प्रमाणपत्र.',
        contextHint: 'AMCS सिंक आणि प्रमाणपत्रासाठी सोसायटी कोड पडताळणी आवश्यक आहे.',
      },
      agri_shop: {
        title: 'कृषी दुकान मालक पोर्टल',
        badge: 'खत-बियाणे विक्रेता',
        summary: 'दैनिक विक्री व साठा खातेवही, शेतकरी उधारी आणि उत्पादन विश्वास दर.',
        contextHint: 'खते, बियाणे, पंप विक्री आणि परवाना तपशील एकाच ठिकाणी ठेवा.',
      },
      service_provider: {
        title: 'सेवा पुरवठादार पोर्टल',
        badge: 'बोअरवेल, पंप आणि तंत्रज्ञ',
        summary: 'कामाची नोंदवही, खर्च-नफा आणि शेतकऱ्यांनी तपासलेला यशस्वी दर.',
        contextHint: 'जवळच्या तालुक्यातील शेतकऱ्यांना तुमचा प्रमाणित सेवा दर दाखवा.',
      },
    },
  },
}

const ROLE_CARDS = [
  {
    id: 'farmer',
    icon: Tractor,
    entitySample: 'DCS-101',
    accentBorder: 'border-emerald-500 ring-2 ring-emerald-500/20 bg-emerald-50/80',
    idleBorder: 'border-gray-200 bg-white hover:border-emerald-300 hover:bg-emerald-50/30',
    iconBgActive: 'bg-emerald-600 text-white shadow-sm',
    iconBgIdle: 'bg-emerald-50 text-emerald-700',
    badgeClass: 'bg-emerald-100 text-emerald-800',
    btnClass: 'bg-emerald-600 hover:bg-emerald-700 text-white',
    pillActive: 'bg-emerald-600 text-white border-emerald-700',
    accentText: 'text-emerald-700',
  },
  {
    id: 'amcs_operator',
    icon: Milk,
    entitySample: 'DCS-KA-101',
    accentBorder: 'border-blue-500 ring-2 ring-blue-500/20 bg-blue-50/80',
    idleBorder: 'border-gray-200 bg-white hover:border-blue-300 hover:bg-blue-50/30',
    iconBgActive: 'bg-blue-600 text-white shadow-sm',
    iconBgIdle: 'bg-blue-50 text-blue-700',
    badgeClass: 'bg-blue-100 text-blue-800',
    btnClass: 'bg-blue-600 hover:bg-blue-700 text-white',
    pillActive: 'bg-blue-600 text-white border-blue-700',
    accentText: 'text-blue-700',
  },
  {
    id: 'agri_shop',
    icon: Store,
    entitySample: 'SHOP-KA-01',
    accentBorder: 'border-indigo-500 ring-2 ring-indigo-500/20 bg-indigo-50/80',
    idleBorder: 'border-gray-200 bg-white hover:border-indigo-300 hover:bg-indigo-50/30',
    iconBgActive: 'bg-indigo-600 text-white shadow-sm',
    iconBgIdle: 'bg-indigo-50 text-indigo-700',
    badgeClass: 'bg-indigo-100 text-indigo-800',
    btnClass: 'bg-indigo-600 hover:bg-indigo-700 text-white',
    pillActive: 'bg-indigo-600 text-white border-indigo-700',
    accentText: 'text-indigo-700',
  },
  {
    id: 'service_provider',
    icon: Wrench,
    entitySample: 'SRV-KA-01',
    accentBorder: 'border-amber-500 ring-2 ring-amber-500/20 bg-amber-50/80',
    idleBorder: 'border-gray-200 bg-white hover:border-amber-300 hover:bg-amber-50/30',
    iconBgActive: 'bg-amber-600 text-white shadow-sm',
    iconBgIdle: 'bg-amber-50 text-amber-700',
    badgeClass: 'bg-amber-100 text-amber-800',
    btnClass: 'bg-amber-600 hover:bg-amber-700 text-white',
    pillActive: 'bg-amber-600 text-white border-amber-700',
    accentText: 'text-amber-700',
  },
]

const QUICK_ACCOUNTS = [
  {
    role: 'farmer',
    name: 'Ramesh Gowda',
    phone: '+919845011223',
    entityId: 'DCS-101',
    village: 'Honnali, Davanagere',
    pin: '1234',
  },
  {
    role: 'amcs_operator',
    name: 'Suresh Naik',
    phone: '+919845099887',
    entityId: 'DCS-KA-101',
    societyCode: 'DCS-KA-101',
    village: 'Honnali MPCS',
    pin: '1234',
  },
  {
    role: 'agri_shop',
    name: 'Annapurna Agro Kendra',
    phone: '+919845077665',
    entityId: 'SHOP-KA-01',
    shopLicense: 'LIC-KAR-88421',
    village: 'Hassan, Karnataka',
    pin: '1234',
  },
  {
    role: 'service_provider',
    name: 'Manjunath Borewells & Pumps',
    phone: '+919845055443',
    entityId: 'SRV-KA-01',
    serviceCategory: 'Borewell & Motor Specialist',
    village: 'Tumakuru, Karnataka',
    pin: '1234',
  },
]

const SERVICE_SPECIALTIES = [
  'Borewell & Motor Specialist',
  'Submersible Pump Repair & Rewinding',
  'Tractor & Harvester Mechanic',
  'Drip Irrigation Technician',
  'Agricultural Electrician',
  'Sprayer & Drone Operator',
]

export default function LoginPage({
  initialRole = null,
  onOpenCertificateVerifier,
}) {
  const { lang, setLang } = useI18n()
  const { login, register, requestOtp, sessionNotice, clearSessionNotice } = useAuth()

  const copy = useMemo(() => GATEWAY_COPY[lang] || GATEWAY_COPY.en, [lang])

  const [selectedRole, setSelectedRole] = useState(() => {
    if (initialRole) {
      const normalized = normalizeBackendRole(initialRole)
      if (normalized) return normalized
    }
    if (typeof window !== 'undefined') {
      const paramRole = new URLSearchParams(window.location.search).get('role')
      const normalized = normalizeBackendRole(paramRole)
      if (normalized) return normalized
    }
    return 'farmer'
  })

  const [authMode, setAuthMode] = useState('pin') // 'pin' | 'otp' | 'register'
  const [phoneInput, setPhoneInput] = useState('')
  const [pinInput, setPinInput] = useState('')
  const [showPin, setShowPin] = useState(false)

  // Role-morphing metadata fields
  const [societyCode, setSocietyCode] = useState('')
  const [shopLicense, setShopLicense] = useState('')
  const [serviceCategory, setServiceCategory] = useState(SERVICE_SPECIALTIES[0])

  // Registration-only fields
  const [fullName, setFullName] = useState('')
  const [villageOrCity, setVillageOrCity] = useState('')
  const [cattleCount, setCattleCount] = useState('2')

  // OTP state
  const [otpCode, setOtpCode] = useState('')
  const [otpSentInfo, setOtpSentInfo] = useState(null)
  const [otpCooldown, setOtpCooldown] = useState(0)
  const [sendingOtp, setSendingOtp] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [statusMsg, setStatusMsg] = useState('')

  useEffect(() => {
    if (initialRole) {
      const normalized = normalizeBackendRole(initialRole)
      if (normalized) setSelectedRole(normalized)
    }
  }, [initialRole])

  useEffect(() => {
    if (otpCooldown <= 0) return
    const timer = setInterval(() => {
      setOtpCooldown((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => clearInterval(timer)
  }, [otpCooldown])

  const activeCardMeta = ROLE_CARDS.find((c) => c.id === selectedRole) || ROLE_CARDS[0]
  const activeRoleCopy = copy.roles[selectedRole] || copy.roles.farmer
  const ActiveIcon = activeCardMeta.icon

  const handleSelectRole = (nextRole) => {
    setSelectedRole(nextRole)
    setErrorMsg('')
    setStatusMsg('')
    setOtpSentInfo(null)
    setOtpCode('')
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href)
      url.searchParams.set('role', nextRole)
      window.history.replaceState({}, '', url.toString())
    }
  }

  const handleQuickFill = (preset) => {
    handleSelectRole(preset.role)
    setAuthMode('pin')
    setPhoneInput(preset.phone)
    setPinInput(preset.pin)
    setSocietyCode(preset.societyCode || '')
    setShopLicense(preset.shopLicense || '')
    if (preset.serviceCategory) {
      setServiceCategory(preset.serviceCategory)
    }
    setStatusMsg(`Pre-filled ${preset.name} (${preset.entityId}). Click "${copy.signInPinBtn}" or tap Launch.`)
    setErrorMsg('')
  }

  const handleQuickLaunch = async (preset) => {
    handleQuickFill(preset)
    clearSessionNotice?.()
    setSubmitting(true)
    setErrorMsg('')
    try {
      await login({
        role: preset.role,
        phone_number: preset.phone,
        pin: preset.pin,
        ...(preset.role === 'amcs_operator' && preset.societyCode
          ? { society_code: preset.societyCode }
          : {}),
      })
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || 'Quick sign-in failed. Please verify backend status.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleSendOtp = async () => {
    if (!phoneInput.trim()) {
      setErrorMsg('Please enter your mobile number first.')
      return
    }
    setSendingOtp(true)
    setErrorMsg('')
    setStatusMsg('')
    try {
      const res = await requestOtp({
        role: selectedRole,
        phone_number: phoneInput.trim(),
      })
      setOtpSentInfo(res)
      setOtpCooldown(30)
      setStatusMsg(
        `OTP sent to ${res.masked_phone} via ${res.delivery_channel}.`
      )
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to dispatch OTP. Please check your mobile number.')
    } finally {
      setSendingOtp(false)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    clearSessionNotice?.()
    setErrorMsg('')
    setStatusMsg('')

    if (authMode === 'register') {
      if (!fullName.trim() || !phoneInput.trim() || !villageOrCity.trim()) {
        setErrorMsg('Please fill in Name, Mobile Number, and Village/City.')
        return
      }
      if (!/^\d{4}$/.test(pinInput.trim())) {
        setErrorMsg('Please choose a 4-digit numeric PIN.')
        return
      }
      setSubmitting(true)
      try {
        await register({
          role: selectedRole,
          full_name: fullName.trim(),
          phone_number: phoneInput.trim(),
          pin: pinInput.trim(),
          village_or_city: villageOrCity.trim(),
          ...(societyCode.trim() ? { society_code: societyCode.trim() } : {}),
          ...(shopLicense.trim() ? { shop_license: shopLicense.trim() } : {}),
          ...(selectedRole === 'service_provider' && serviceCategory.trim()
            ? { service_category: serviceCategory.trim() }
            : {}),
          ...(selectedRole === 'farmer' ? { cattle_count: Number(cattleCount || 1) } : {}),
        })
      } catch (err) {
        setErrorMsg(err?.response?.data?.detail || 'Registration failed. Please check your details.')
      } finally {
        setSubmitting(false)
      }
      return
    }

    if (!phoneInput.trim()) {
      setErrorMsg('Please enter your mobile number or ID.')
      return
    }

    if (authMode === 'pin') {
      if (!/^\d{4}$/.test(pinInput.trim())) {
        setErrorMsg('Please enter your 4-digit PIN.')
        return
      }
    } else if (!otpCode.trim() || otpCode.trim().length < 4) {
      setErrorMsg('Please enter the 6-digit OTP code sent to your mobile.')
      return
    }

    setSubmitting(true)
    try {
      await login({
        role: selectedRole,
        phone_number: phoneInput.trim(),
        ...(authMode === 'pin' ? { pin: pinInput.trim() } : { otp_code: otpCode.trim() }),
        ...(selectedRole === 'amcs_operator' && societyCode.trim()
          ? { society_code: societyCode.trim() }
          : {}),
      })
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || 'Sign in failed. Please check your credentials.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-slate-50 to-sky-50 flex flex-col">
      {/* Top Language Selector Bar */}
      <header className="bg-white/90 backdrop-blur-md border-b border-gray-200 px-4 py-2.5 sticky top-0 z-30">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-600 flex items-center justify-center shadow-xs">
              <Sprout className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="text-sm sm:text-base font-extrabold text-gray-900 leading-tight">
                {copy.brandTitle}
              </h1>
              <p className="text-[11px] text-emerald-700 font-medium leading-tight">
                {copy.brandSubtitle}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {GATEWAY_LANGUAGES.map((l) => {
              const active = lang === l.code
              return (
                <button
                  key={l.code}
                  type="button"
                  onClick={() => setLang(l.code)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition-all ${
                    active
                      ? 'bg-emerald-600 text-white border-emerald-700 shadow-xs'
                      : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-emerald-50 hover:border-emerald-200'
                  }`}
                >
                  {l.name}
                </button>
              )
            })}
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-6 sm:py-8 space-y-6">
        {sessionNotice && (
          <div className="bg-amber-50 border border-amber-300 text-amber-900 rounded-xl px-4 py-3 flex items-center justify-between gap-3 text-xs font-medium shadow-2xs">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
              <span>{sessionNotice}</span>
            </div>
            <button
              type="button"
              onClick={() => clearSessionNotice?.()}
              className="text-amber-700 hover:underline font-semibold shrink-0"
            >
              Dismiss
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left Column: 4 Interactive Role Cards + Quick Testing Strip */}
          <section className="lg:col-span-7 space-y-4">
            <div className="space-y-1">
              <h2 className="text-lg sm:text-xl font-extrabold text-gray-900">
                {copy.chooseRoleHeading}
              </h2>
              <p className="text-xs sm:text-sm text-gray-600">
                {copy.chooseRoleSub}
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              {ROLE_CARDS.map((card) => {
                const Icon = card.icon
                const isSelected = selectedRole === card.id
                const roleCopy = copy.roles[card.id]
                return (
                  <button
                    key={card.id}
                    type="button"
                    onClick={() => handleSelectRole(card.id)}
                    className={`text-left rounded-2xl border p-4 transition-all duration-200 cursor-pointer flex flex-col justify-between gap-3 ${
                      isSelected ? card.accentBorder : card.idleBorder
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div
                        className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 transition-colors ${
                          isSelected ? card.iconBgActive : card.iconBgIdle
                        }`}
                      >
                        <Icon className="w-6 h-6" />
                      </div>
                      <span className={`text-[10px] font-bold px-2.5 py-1 rounded-full ${card.badgeClass}`}>
                        {roleCopy.badge}
                      </span>
                    </div>

                    <div className="space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm sm:text-base font-bold text-gray-900">
                          {roleCopy.title}
                        </h3>
                        {isSelected && (
                          <CheckCircle2 className={`w-4 h-4 shrink-0 ${card.accentText}`} />
                        )}
                      </div>
                      <p className="text-xs text-gray-600 leading-relaxed">
                        {roleCopy.summary}
                      </p>
                    </div>

                    <div className="pt-2 border-t border-gray-200/70 flex items-center justify-between text-[11px] font-semibold text-gray-500">
                      <span>ID Format: {card.entitySample}</span>
                      <span className={isSelected ? card.accentText : 'text-gray-400'}>
                        {isSelected ? 'Selected' : 'Select →'}
                      </span>
                    </div>
                  </button>
                )
              })}
            </div>

            {/* Quick One-Tap Role Access Strip */}
            <div className="bg-white/95 border border-gray-200 rounded-2xl p-4 shadow-xs space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-emerald-600" />
                  <h3 className="text-xs sm:text-sm font-bold text-gray-800">
                    {copy.quickAccessTitle}
                  </h3>
                </div>
                <span className="text-[10px] font-bold uppercase tracking-wide px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                  {copy.quickAccessBadge}
                </span>
              </div>
              <p className="text-[11px] text-gray-500">
                {copy.quickAccessHint}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {QUICK_ACCOUNTS.map((preset) => {
                  const meta = ROLE_CARDS.find((r) => r.id === preset.role)
                  const Icon = meta?.icon || Tractor
                  const active = selectedRole === preset.role && phoneInput === preset.phone
                  return (
                    <div
                      key={preset.role}
                      className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2 transition-colors ${
                        active
                          ? 'bg-slate-50 border-emerald-400'
                          : 'bg-gray-50/70 border-gray-200 hover:bg-white'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => handleQuickFill(preset)}
                        className="flex items-center gap-2.5 text-left min-w-0 flex-1"
                        title="Pre-fill credentials"
                      >
                        <div className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${meta?.iconBgIdle}`}>
                          <Icon className="w-4 h-4" />
                        </div>
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-gray-800 truncate">{preset.name}</p>
                          <p className="text-[10px] text-gray-500 font-mono truncate">
                            {preset.entityId} · {preset.phone}
                          </p>
                        </div>
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleQuickLaunch(preset)}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold shrink-0 transition-colors ${meta?.btnClass}`}
                      >
                        Enter
                      </button>
                    </div>
                  )
                })}
              </div>
            </div>

            {onOpenCertificateVerifier && (
              <button
                type="button"
                onClick={() => onOpenCertificateVerifier('')}
                className="w-full flex items-center justify-between gap-2 px-4 py-3 rounded-xl bg-white border border-emerald-200 hover:bg-emerald-50/60 text-xs font-semibold text-emerald-900 shadow-2xs transition-colors"
              >
                <span className="flex items-center gap-2">
                  <Award className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>{copy.publicVerifyLink}</span>
                </span>
                <ArrowRight className="w-4 h-4 text-emerald-600 shrink-0" />
              </button>
            )}
          </section>

          {/* Right Column: Role-Morphing Login & Registration Card */}
          <section className="lg:col-span-5">
            <div className="bg-white rounded-2xl border border-gray-200 shadow-lg overflow-hidden transition-all duration-200">
              {/* Morphing Role Banner */}
              <div className="px-5 py-4 border-b border-gray-100 bg-gradient-to-r from-slate-50 to-white flex items-start gap-3">
                <div className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${activeCardMeta.iconBgActive}`}>
                  <ActiveIcon className="w-6 h-6" />
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-extrabold text-gray-900">
                      {activeRoleCopy.title}
                    </h3>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${activeCardMeta.badgeClass}`}>
                      {activeCardMeta.entitySample}
                    </span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-relaxed">
                    {activeRoleCopy.contextHint}
                  </p>
                </div>
              </div>

              {/* Auth Mode Switcher */}
              <div className="p-4 pb-0">
                <div className="grid grid-cols-3 gap-1 bg-gray-100 p-1 rounded-xl border border-gray-200">
                  <button
                    type="button"
                    onClick={() => { setAuthMode('pin'); setErrorMsg(''); setStatusMsg('') }}
                    className={`flex items-center justify-center gap-1 py-2 px-2 rounded-lg text-[11px] font-bold transition-all ${
                      authMode === 'pin'
                        ? activeCardMeta.pillActive
                        : 'text-gray-600 hover:text-gray-900'
                    }`}
                  >
                    <KeyRound className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{copy.modePin}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => { setAuthMode('otp'); setErrorMsg(''); setStatusMsg('') }}
                    className={`flex items-center justify-center gap-1 py-2 px-2 rounded-lg text-[11px] font-bold transition-all ${
                      authMode === 'otp'
                        ? activeCardMeta.pillActive
                        : 'text-gray-600 hover:text-gray-900'
                    }`}
                  >
                    <MessageSquareCode className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{copy.modeOtp}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => { setAuthMode('register'); setErrorMsg(''); setStatusMsg('') }}
                    className={`flex items-center justify-center gap-1 py-2 px-2 rounded-lg text-[11px] font-bold transition-all ${
                      authMode === 'register'
                        ? activeCardMeta.pillActive
                        : 'text-gray-600 hover:text-gray-900'
                    }`}
                  >
                    <UserPlus className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{copy.modeRegister}</span>
                  </button>
                </div>
              </div>

              {/* Morphing Form */}
              <form onSubmit={handleSubmit} className="p-5 space-y-4">
                {errorMsg && (
                  <div className="bg-red-50 border border-red-200 text-red-800 rounded-xl px-3.5 py-2.5 text-xs font-medium flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                    <span>{errorMsg}</span>
                  </div>
                )}

                {statusMsg && (
                  <div className="bg-emerald-50 border border-emerald-200 text-emerald-900 rounded-xl px-3.5 py-2.5 text-xs font-medium flex items-start gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                    <span>{statusMsg}</span>
                  </div>
                )}

                {/* Registration: Full Name & Village */}
                {authMode === 'register' && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-bold text-gray-700 mb-1">
                        {copy.fullNameLabel}
                      </label>
                      <div className="relative">
                        <User className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
                        <input
                          type="text"
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          placeholder={
                            selectedRole === 'agri_shop'
                              ? 'Annapurna Agro Kendra'
                              : selectedRole === 'service_provider'
                                ? 'Manjunath Borewells'
                                : 'Ramesh Gowda'
                          }
                          className="w-full pl-9 pr-3 py-2 text-xs bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:bg-white"
                          required
                        />
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 mb-1">
                        {copy.villageLabel}
                      </label>
                      <div className="relative">
                        <MapPin className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
                        <input
                          type="text"
                          value={villageOrCity}
                          onChange={(e) => setVillageOrCity(e.target.value)}
                          placeholder="Honnali, Davanagere"
                          className="w-full pl-9 pr-3 py-2 text-xs bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:bg-white"
                          required
                        />
                      </div>
                    </div>
                  </div>
                )}

                {/* Primary Mobile / Member ID Input */}
                <div>
                  <label className="block text-xs font-bold text-gray-700 mb-1">
                    {selectedRole === 'farmer' && authMode !== 'register'
                      ? copy.phoneLabelFarmer
                      : copy.phoneLabelDefault}
                  </label>
                  <div className="relative">
                    <Phone className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={phoneInput}
                      onChange={(e) => setPhoneInput(e.target.value)}
                      placeholder={
                        selectedRole === 'farmer' && authMode !== 'register'
                          ? copy.phonePlaceholderFarmer
                          : copy.phonePlaceholderDefault
                      }
                      className="w-full pl-9 pr-3 py-2.5 text-sm bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:bg-white font-medium"
                      required
                    />
                  </div>
                </div>

                {/* Role-Specific Morphing Metadata Field */}
                {selectedRole === 'amcs_operator' && (
                  <div>
                    <label className="block text-xs font-bold text-gray-700 mb-1">
                      {copy.societyCodeLabel}
                    </label>
                    <div className="relative">
                      <Building2 className="w-4 h-4 text-blue-500 absolute left-3 top-2.5" />
                      <input
                        type="text"
                        value={societyCode}
                        onChange={(e) => setSocietyCode(e.target.value.toUpperCase())}
                        placeholder={copy.societyCodePlaceholder}
                        className="w-full pl-9 pr-3 py-2 text-xs bg-blue-50/40 border border-blue-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white font-mono"
                      />
                    </div>
                  </div>
                )}

                {selectedRole === 'agri_shop' && (
                  <div>
                    <label className="block text-xs font-bold text-gray-700 mb-1">
                      {copy.shopLicenseLabel}
                    </label>
                    <div className="relative">
                      <FileBadge2 className="w-4 h-4 text-indigo-500 absolute left-3 top-2.5" />
                      <input
                        type="text"
                        value={shopLicense}
                        onChange={(e) => setShopLicense(e.target.value.toUpperCase())}
                        placeholder={copy.shopLicensePlaceholder}
                        className="w-full pl-9 pr-3 py-2 text-xs bg-indigo-50/40 border border-indigo-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white font-mono"
                      />
                    </div>
                  </div>
                )}

                {selectedRole === 'service_provider' && (
                  <div>
                    <label className="block text-xs font-bold text-gray-700 mb-1">
                      {copy.serviceSpecialtyLabel}
                    </label>
                    <select
                      value={serviceCategory}
                      onChange={(e) => setServiceCategory(e.target.value)}
                      className="w-full px-3 py-2 text-xs bg-amber-50/40 border border-amber-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-amber-500 focus:bg-white font-medium"
                    >
                      {SERVICE_SPECIALTIES.map((spec) => (
                        <option key={spec} value={spec}>
                          {spec}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {selectedRole === 'farmer' && authMode === 'register' && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-bold text-gray-700 mb-1">
                        {copy.societyCodeLabel} (Optional)
                      </label>
                      <input
                        type="text"
                        value={societyCode}
                        onChange={(e) => setSocietyCode(e.target.value.toUpperCase())}
                        placeholder={copy.societyCodePlaceholder}
                        className="w-full px-3 py-2 text-xs bg-emerald-50/40 border border-emerald-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-bold text-gray-700 mb-1">
                        {copy.cattleCountLabel}
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="100"
                        value={cattleCount}
                        onChange={(e) => setCattleCount(e.target.value)}
                        className="w-full px-3 py-2 text-xs bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500"
                      />
                    </div>
                  </div>
                )}

                {/* 4-Digit PIN Input (for PIN Login & Registration) */}
                {(authMode === 'pin' || authMode === 'register') && (
                  <div>
                    <label className="block text-xs font-bold text-gray-700 mb-1">
                      {copy.pinLabel}
                    </label>
                    <div className="relative">
                      <Lock className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
                      <input
                        type={showPin ? 'text' : 'password'}
                        inputMode="numeric"
                        maxLength={4}
                        value={pinInput}
                        onChange={(e) => setPinInput(e.target.value.replace(/\D/g, '').slice(0, 4))}
                        placeholder={copy.pinPlaceholder}
                        className="w-full pl-9 pr-10 py-2.5 text-sm tracking-[0.35em] font-mono bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:bg-white"
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPin((v) => !v)}
                        className="absolute right-3 top-2.5 text-gray-400 hover:text-gray-700"
                        aria-label="Toggle PIN visibility"
                      >
                        {showPin ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                )}

                {/* SMS OTP Controls (for OTP Login) */}
                {authMode === 'otp' && (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={sendingOtp || otpCooldown > 0}
                        onClick={handleSendOtp}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-bold transition-colors"
                      >
                        {sendingOtp ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <RefreshCw className="w-3.5 h-3.5" />
                        )}
                        <span>
                          {otpCooldown > 0
                            ? `${copy.resendIn} ${otpCooldown}s`
                            : otpSentInfo
                              ? copy.resendNow
                              : copy.sendOtpBtn}
                        </span>
                      </button>
                      {otpSentInfo?.local_preview_otp && (
                        <button
                          type="button"
                          onClick={() => setOtpCode(otpSentInfo.local_preview_otp)}
                          className="px-2.5 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-[11px] font-mono font-bold hover:bg-amber-100"
                          title="Tap to fill local outbox OTP"
                        >
                          Local Outbox OTP: {otpSentInfo.local_preview_otp}
                        </button>
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-bold text-gray-700 mb-1">
                        {copy.otpCodeLabel}
                      </label>
                      <input
                        type="text"
                        inputMode="numeric"
                        maxLength={6}
                        value={otpCode}
                        onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                        placeholder={copy.otpPlaceholder}
                        className="w-full px-3.5 py-2.5 text-sm tracking-[0.35em] font-mono bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:bg-white"
                      />
                    </div>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className={`w-full py-3 px-4 rounded-xl font-bold text-sm shadow-sm flex items-center justify-center gap-2 transition-all disabled:opacity-60 ${activeCardMeta.btnClass}`}
                >
                  {submitting ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <ShieldCheck className="w-4 h-4" />
                  )}
                  <span>
                    {authMode === 'register'
                      ? copy.registerBtn
                      : authMode === 'otp'
                        ? copy.verifyOtpBtn
                        : copy.signInPinBtn}
                  </span>
                </button>
              </form>
            </div>
          </section>
        </div>
      </main>
    </div>
  )
}
