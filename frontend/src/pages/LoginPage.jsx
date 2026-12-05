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
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  ChevronDown,
  CheckCircle2,
  AlertCircle,
  Loader2,
  ShieldCheck,
  Eye,
  EyeOff,
  Award,
  Sparkles,
  RefreshCw,
  Globe,
  Check,
} from 'lucide-react'
import { useI18n, LANGUAGES } from '../context/I18nContext'
import { useAuth, normalizeBackendRole } from '../context/AuthContext'

const GATEWAY_COPY = {
  en: {
    brandTitle: 'Farm Advisor',
    brandSubtitle: 'Unified Rural Commerce & Dairy Advisory',
    chooseRoleHeading: 'Choose Your Portal',
    chooseRoleSub: 'Tap your workspace to sign in or register.',
    changePortal: 'Change Portal',
    openPortal: 'Enter',
    modePin: '4-Digit PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'Register',
    quickDemoLabel: 'Quick Demo Access',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'Test this portal immediately with pre-seeded credentials.',
    quickFillBtn: 'Pre-fill',
    quickEnterBtn: '1-Tap Enter',
    phoneLabelFarmer: 'Member ID or Mobile Number',
    phoneLabelDefault: 'Registered Mobile Number',
    phonePlaceholderFarmer: 'DCS-101 or +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-Digit Security PIN',
    pinPlaceholder: 'Enter 4-digit PIN',
    otpCodeLabel: '6-Digit SMS OTP',
    otpPlaceholder: 'Enter 6-digit OTP',
    sendOtpBtn: 'Send SMS OTP',
    resendIn: 'Resend in',
    resendNow: 'Resend OTP',
    fullNameLabel: 'Full Name / Business Name',
    villageLabel: 'Village / Town / District',
    societyCodeLabel: 'Dairy Society Code (MPCS / DCS)',
    societyCodePlaceholder: 'e.g. DCS-KA-101',
    shopLicenseLabel: 'Shop / Fertilizer License ID',
    shopLicensePlaceholder: 'e.g. LIC-KAR-88421',
    serviceSpecialtyLabel: 'Service Specialty',
    cattleCountLabel: 'Milking Cattle / Buffaloes',
    signInPinBtn: 'Sign In with PIN',
    verifyOtpBtn: 'Verify OTP & Sign In',
    registerBtn: 'Create Account & Enter',
    publicVerifyLink: 'Verify Milk Certificate',
    adminPortalLink: 'Admin Portal',
    idFormatHint: 'ID Format',
    roles: {
      farmer: {
        title: 'Farmer View',
        badge: 'Producer & Dairy',
        subtitle: 'Mandi rates, AI advisory & milk passbook',
        contextHint: 'Links your DCS Member ID to your daily milk pour passbook & Ksheera Dhare DBT.',
      },
      amcs_operator: {
        title: 'Milk Collection Center',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT pour sync, audits & yield certificates',
        contextHint: 'Requires Society Code verification for AMCS pour locking and certificate issuance.',
      },
      agri_shop: {
        title: 'Agri-Shop Owner',
        badge: 'Input Kendra',
        subtitle: 'Daily sales ledger, stock & trust score',
        contextHint: 'Track fertilizers, seeds, pumps & dealer license compliance in one register.',
      },
      service_provider: {
        title: 'Service Provider',
        badge: 'Field Tech',
        subtitle: 'Job ledger, net profit & farmer rating',
        contextHint: 'Showcase verified completion rate to farmers across nearby taluks.',
      },
    },
  },
  kn: {
    brandTitle: 'ರೈತ ಸಹಾಯಕ',
    brandSubtitle: 'ಕೃಷಿ, ಹೈನುಗಾರಿಕೆ ಮತ್ತು ವ್ಯಾಪಾರ ವೇದಿಕೆ',
    chooseRoleHeading: 'ನಿಮ್ಮ ಪೋರ್ಟಲ್ ಆಯ್ಕೆಮಾಡಿ',
    chooseRoleSub: 'ಲಾಗಿನ್ ಅಥವಾ ನೋಂದಣಿಗಾಗಿ ನಿಮ್ಮ ಪಾತ್ರವನ್ನು ಟ್ಯಾಪ್ ಮಾಡಿ.',
    changePortal: 'ಪೋರ್ಟಲ್ ಬದಲಿಸಿ',
    openPortal: 'ತೆರೆಯಿರಿ',
    modePin: '4-ಅಂಕಿಯ PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'ನೋಂದಣಿ',
    quickDemoLabel: 'ತ್ವರಿತ ಡೆಮೊ ಪ್ರವೇಶ',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'ಪೂರ್ವ-ನೋಂದಾಯಿತ ಖಾತೆಯೊಂದಿಗೆ ತಕ್ಷಣ ಪರೀಕ್ಷಿಸಿ.',
    quickFillBtn: 'ತುಂಬಿರಿ',
    quickEnterBtn: '1-ಟ್ಯಾಪ್ ಪ್ರವೇಶ',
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
    societyCodeLabel: 'ಹಾಲು ಸಂಘದ ಕೋಡ್ (DCS)',
    societyCodePlaceholder: 'ಉದಾ. DCS-KA-101',
    shopLicenseLabel: 'ಅಂಗಡಿ / ಪರವಾನಗಿ ಐಡಿ',
    shopLicensePlaceholder: 'ಉದಾ. LIC-KAR-88421',
    serviceSpecialtyLabel: 'ಸೇವಾ ವಿಶೇಷತೆ',
    cattleCountLabel: 'ಹಸು / ಎಮ್ಮೆಗಳ ಸಂಖ್ಯೆ',
    signInPinBtn: 'ಪಿನ್ ಮೂಲಕ ಲಾಗಿನ್ ಆಗಿ',
    verifyOtpBtn: 'OTP ಪರಿಶೀಲಿಸಿ & ಲಾಗಿನ್ ಆಗಿ',
    registerBtn: 'ಖಾತೆ ತೆರೆಯಿರಿ & ಪ್ರವೇಶಿಸಿ',
    publicVerifyLink: 'ಹಾಲಿನ ಪ್ರಮಾಣಪತ್ರ ಪರಿಶೀಲಿಸಿ',
    adminPortalLink: 'ನಿರ್ವಾಹಕ ಪೋರ್ಟಲ್',
    idFormatHint: 'ಐಡಿ ಮಾದರಿ',
    roles: {
      farmer: {
        title: 'ರೈತ ವೀಕ್ಷಣೆ',
        badge: 'ರೈತ ಮತ್ತು ಡೈರಿ',
        subtitle: 'ಮಂಡಿ ದರ, AI ಸಲಹೆ & ಹಾಲಿನ ಪಾಸ್‌ಬುಕ್',
        contextHint: 'ನಿಮ್ಮ DCS ಸದಸ್ಯ ಐಡಿಯನ್ನು ದೈನಂದಿನ ಹಾಲಿನ ಪಾಸ್‌ಬುಕ್‌ಗೆ ಜೋಡಿಸುತ್ತದೆ.',
      },
      amcs_operator: {
        title: 'ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT ಹಾಲು ಸಿಂಕ್ & SHA-256 ಪ್ರಮಾಣಪತ್ರ',
        contextHint: 'AMCS ದೃಢೀಕರಣ ಮತ್ತು ಪ್ರಮಾಣಪತ್ರ ವಿತರಣೆಗೆ ಸಂಘದ ಕೋಡ್ ಅಗತ್ಯವಿದೆ.',
      },
      agri_shop: {
        title: 'ಕೃಷಿ-ಅಂಗಡಿ ಮಾಲೀಕ',
        badge: 'ಕೃಷಿ ಕೇಂದ್ರ',
        subtitle: 'ದೈನಂದಿನ ಮಾರಾಟ, ಸ್ಟಾಕ್ & ವಿಶ್ವಾಸ ದರ',
        contextHint: 'ಗೊಬ್ಬರ, ಬೀಜ, ಪಂಪ್ ಮಾರಾಟ ಮತ್ತು ಪರವಾನಗಿ ವಿವರಗಳನ್ನು ನಿರ್ವಹಿಸಿ.',
      },
      service_provider: {
        title: 'ಸೇವಾ ಪೂರೈಕೆದಾರ',
        badge: 'ಕ್ಷೇತ್ರ ತಂತ್ರಜ್ಞ',
        subtitle: 'ಸೇವಾ ಲೆಕ್ಕ, ಲಾಭ & ರೈತ ರೇಟಿಂಗ್',
        contextHint: 'ಹತ್ತಿರದ ತಾಲ್ಲೂಕುಗಳ ರೈತರಿಗೆ ನಿಮ್ಮ ಪರಿಶೀಲಿತ ಸೇವಾ ದರವನ್ನು ತೋರಿಸಿ.',
      },
    },
  },
  hi: {
    brandTitle: 'किसान सलाहकार',
    brandSubtitle: 'एकीकृत कृषि व्यापार व डेयरी मंच',
    chooseRoleHeading: 'अपना पोर्टल चुनें',
    chooseRoleSub: 'लॉगिन या पंजीकरण के लिए अपना पोर्टल चुनें।',
    changePortal: 'पोर्टल बदलें',
    openPortal: 'खोलें',
    modePin: '4-अंकीय PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'पंजीकरण',
    quickDemoLabel: 'त्वरित डेमो एक्सेस',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'पूर्व-पंजीकृत डेमो खाते से तुरंत परीक्षण करें।',
    quickFillBtn: 'भरें',
    quickEnterBtn: '1-टैप प्रवेश',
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
    cattleCountLabel: 'दुधारू पशुओं की संख्या',
    signInPinBtn: 'PIN से लॉगिन करें',
    verifyOtpBtn: 'OTP सत्यापित कर लॉगिन करें',
    registerBtn: 'खाता बनाएं और प्रवेश करें',
    publicVerifyLink: 'दुग्ध प्रमाणपत्र जांचें',
    adminPortalLink: 'एडमिन पोर्टल',
    idFormatHint: 'आईडी प्रारूप',
    roles: {
      farmer: {
        title: 'किसान पोर्टल',
        badge: 'किसान व डेयरी',
        subtitle: 'मंडी भाव, AI सलाह व दूध पासबुक',
        contextHint: 'आपकी DCS सदस्य आईडी को दैनिक दूध पासबुक से स्वतः जोड़ता है।',
      },
      amcs_operator: {
        title: 'दुग्ध संग्रहण केंद्र',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT सिंक, ऑडिट व उत्पादन प्रमाणपत्र',
        contextHint: 'AMCS लॉक और प्रमाणपत्र जारी करने के लिए सोसायटी कोड आवश्यक है।',
      },
      agri_shop: {
        title: 'कृषि दुकान मालिक',
        badge: 'कृषि केंद्र',
        subtitle: 'दैनिक बिक्री, स्टॉक व विश्वास स्कोर',
        contextHint: 'खाद, बीज, पंप बिक्री और लाइसेंस विवरण एक ही रजिस्टर में संभालें।',
      },
      service_provider: {
        title: 'सेवा प्रदाता',
        badge: 'फील्ड तकनीक',
        subtitle: 'जॉब बहीखाता, मुनाफा व किसान रेटिंग',
        contextHint: 'आसपास के किसानों को अपनी सत्यापित कार्य गुणवत्ता दिखाएं।',
      },
    },
  },
  te: {
    brandTitle: 'రైతు సలహాదారు',
    brandSubtitle: 'గ్రామీణ వాణిజ్యం & పాడి వేదిక',
    chooseRoleHeading: 'మీ పోర్టల్ ఎంచుకోండి',
    chooseRoleSub: 'లాగిన్ లేదా నమోదు కోసం పోర్టల్‌పై నొక్కండి.',
    changePortal: 'పోర్టల్ మార్చండి',
    openPortal: 'తెరవండి',
    modePin: '4-అంకెల PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'నమోదు',
    quickDemoLabel: 'త్వరిత డెమో యాక్సెస్',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'నమోదిత డెమో ఖాతాతో వెంటనే పరీక్షించండి.',
    quickFillBtn: 'పూరించండి',
    quickEnterBtn: '1-ట్యాప్ ప్రవేశం',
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
    cattleCountLabel: 'పాల పశువుల సంఖ్య',
    signInPinBtn: 'PIN తో సైన్ ఇన్ చేయండి',
    verifyOtpBtn: 'OTP నిర్ధారించి సైన్ ఇన్ చేయండి',
    registerBtn: 'ఖాతా సృష్టించి వెళ్ళండి',
    publicVerifyLink: 'పాల సర్టిఫికేట్ తనిఖీ',
    adminPortalLink: 'అడ్మిన్ పోర్టల్',
    idFormatHint: 'ID ఫార్మాట్',
    roles: {
      farmer: {
        title: 'రైతు వీక్షణ',
        badge: 'రైతు & డెయిరీ',
        subtitle: 'మండీ ధరలు, AI సలహా & పాల పాస్‌బుక్',
        contextHint: 'మీ DCS సభ్యుని IDని మీ రోజువారీ పాల పాస్‌బుక్‌కు లింక్ చేస్తుంది.',
      },
      amcs_operator: {
        title: 'పాల సేకరణ కేంద్రం',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT సింక్, ఆడిట్ & పాల సర్టిఫికేట్లు',
        contextHint: 'AMCS సింక్ మరియు సర్టిఫికేట్ జారీకి సొసైటీ కోడ్ అవసరం.',
      },
      agri_shop: {
        title: 'అగ్రి-షాప్ యజమాని',
        badge: 'ఇన్‌పుట్ కేంద్రం',
        subtitle: 'రోజువారీ అమ్మకాలు, స్టాక్ & నమ్మకం స్కోర్',
        contextHint: 'ఎరువులు, విత్తనాలు, పంపుల విక్రయాలు మరియు లైసెన్స్ ట్రాక్ చేయండి.',
      },
      service_provider: {
        title: 'సేవా ప్రదాత',
        badge: 'ఫీల్డ్ టెక్',
        subtitle: 'పని ఖాతా, లాభం & రైతు రేటింగ్',
        contextHint: 'సమీప రైతులకు మీ ధృవీకరించబడిన సేవా నాణ్యతను చూపండి.',
      },
    },
  },
  ta: {
    brandTitle: 'விவசாய ஆலோசகர்',
    brandSubtitle: 'வேளாண் வணிகம் & பால் ஆலோசனை தளம்',
    chooseRoleHeading: 'உங்கள் போர்டலைத் தேர்ந்தெடுக்கவும்',
    chooseRoleSub: 'உள்நுழைய அல்லது பதிவு செய்ய போர்டலைத் தட்டவும்.',
    changePortal: 'போர்டல் மாற்று',
    openPortal: 'திற',
    modePin: '4-இலக்க PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'பதிவு',
    quickDemoLabel: 'விரைவு டெமோ அணுகல்',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'மாதிரி கணக்குடன் உடனடியாக சோதிக்கவும்.',
    quickFillBtn: 'நிரப்பு',
    quickEnterBtn: '1-தட்டல் நுழைவு',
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
    cattleCountLabel: 'கறவை மாடுகள் எண்ணிக்கை',
    signInPinBtn: 'PIN மூலம் உள்நுழையவும்',
    verifyOtpBtn: 'OTP சரிபார்த்து உள்நுழையவும்',
    registerBtn: 'கணக்கை உருவாக்கி நுழையவும்',
    publicVerifyLink: 'பால் சான்றிதழ் சரிபார்க்கவும்',
    adminPortalLink: 'நிர்வாக போர்டல்',
    idFormatHint: 'ID வடிவம்',
    roles: {
      farmer: {
        title: 'விவசாயி பார்வை',
        badge: 'விவசாயி & பால்',
        subtitle: 'மண்டி விலை, AI ஆலோசனை & பால் பாஸ்புக்',
        contextHint: 'உங்கள் DCS உறுப்பினர் ID-ஐ தினசரி பால் பாஸ்புக்குடன் இணைக்கிறது.',
      },
      amcs_operator: {
        title: 'பால் சேகரிப்பு மையம்',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT ஒத்திசைவு & SHA-256 சான்றிதழ்',
        contextHint: 'AMCS பதிவு மற்றும் சான்றிதழ் வழங்க சங்கக் குறியீடு தேவை.',
      },
      agri_shop: {
        title: 'வேளாண் கடை உரிமையாளர்',
        badge: 'வேளாண் மையம்',
        subtitle: 'தினசரி விற்பனை, இருப்பு & நம்பக மதிப்பீடு',
        contextHint: 'உரம், விதை, பம்ப் விற்பனை மற்றும் உரிம விவரங்களை நிர்வகிக்கவும்.',
      },
      service_provider: {
        title: 'சேவை வழங்குநர்',
        badge: 'கள தொழில்நுட்பம்',
        subtitle: 'பணி கணக்கு, லாபம் & விவசாயி மதிப்பீடு',
        contextHint: 'அருகிலுள்ள விவசாயிகளுக்கு உங்கள் நம்பகமான சேவையை காட்டுங்கள்.',
      },
    },
  },
  mr: {
    brandTitle: 'शेतकरी सल्लागार',
    brandSubtitle: 'कृषी व्यापार व दुग्ध सल्ला मंच',
    chooseRoleHeading: 'तुमचे पोर्टल निवडा',
    chooseRoleSub: 'लॉगिन किंवा नोंदणीसाठी पोर्टलवर टॅप करा.',
    changePortal: 'पोर्टल बदला',
    openPortal: 'उघडा',
    modePin: '4-अंकी PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'नोंदणी',
    quickDemoLabel: 'जलद डेमो प्रवेश',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'नोंदणीकृत डेमो खात्यासह त्वरित तपासा.',
    quickFillBtn: 'भरा',
    quickEnterBtn: '1-टॅप प्रवेश',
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
    cattleCountLabel: 'दुभत्या जनावरांची संख्या',
    signInPinBtn: 'PIN ने लॉगिन करा',
    verifyOtpBtn: 'OTP तपासून लॉगिन करा',
    registerBtn: 'खाते तयार करा आणि उघडा',
    publicVerifyLink: 'दुग्ध प्रमाणपत्र तपासा',
    adminPortalLink: 'अ‍ॅडमिन पोर्टल',
    idFormatHint: 'आयडी नमुना',
    roles: {
      farmer: {
        title: 'शेतकरी दृश्य',
        badge: 'शेतकरी व डेअरी',
        subtitle: 'बाजारभाव, AI सल्ला व दूध पासबुक',
        contextHint: 'तुमचा DCS सदस्य आयडी दैनंदिन दूध पासबुकशी आपोआप जोडतो.',
      },
      amcs_operator: {
        title: 'दूध संकलन केंद्र',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT सिंक, ऑडिट व SHA-256 प्रमाणपत्र',
        contextHint: 'AMCS सिंक आणि प्रमाणपत्रासाठी सोसायटी कोड पडताळणी आवश्यक आहे.',
      },
      agri_shop: {
        title: 'कृषी दुकान मालक',
        badge: 'कृषी केंद्र',
        subtitle: 'दैनिक विक्री, साठा व विश्वास दर',
        contextHint: 'खते, बियाणे, पंप विक्री आणि परवाना तपशील एकाच ठिकाणी ठेवा.',
      },
      service_provider: {
        title: 'सेवा पुरवठादार',
        badge: 'फील्ड तंत्रज्ञ',
        subtitle: 'कामाची नोंद, नफा व शेतकरी रेटिंग',
        contextHint: 'जवळच्या तालुक्यातील शेतकऱ्यांना तुमचा प्रमाणित सेवा दर दाखवा.',
      },
    },
  },
  ml: {
    brandTitle: 'ഫാം അഡ്വൈസർ',
    brandSubtitle: 'കാർഷിക വാണിജ്യ & ക്ഷീര ഉപദേശ വേദി',
    chooseRoleHeading: 'നിങ്ങളുടെ പോർട്ടൽ തിരഞ്ഞെടുക്കുക',
    chooseRoleSub: 'ലോഗിൻ അല്ലെങ്കിൽ രജിസ്ട്രേഷനായി ടാപ്പ് ചെയ്യുക.',
    changePortal: 'പോർട്ടൽ മാറ്റുക',
    openPortal: 'തുറക്കുക',
    modePin: '4-അക്ക PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'രജിസ്റ്റർ',
    quickDemoLabel: 'ക്വിക്ക് ഡെമോ ആക്സസ്',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'ഡെമോ അക്കൗണ്ട് ഉപയോഗിച്ച് ഉടൻ പരിശോധിക്കുക.',
    quickFillBtn: 'പൂരിപ്പിക്കുക',
    quickEnterBtn: '1-ടാപ്പ് പ്രവേശനം',
    phoneLabelFarmer: 'അംഗത്വ ID അല്ലെങ്കിൽ മൊബൈൽ നമ്പർ',
    phoneLabelDefault: 'രജിസ്റ്റർ ചെയ്ത മൊബൈൽ നമ്പർ',
    phonePlaceholderFarmer: 'DCS-101 അല്ലെങ്കിൽ +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-അക്ക സുരക്ഷാ PIN',
    pinPlaceholder: '4-അക്ക PIN നൽകുക',
    otpCodeLabel: '6-അക്ക SMS OTP',
    otpPlaceholder: '6-അക്ക OTP നൽകുക',
    sendOtpBtn: 'SMS OTP അയയ്ക്കുക',
    resendIn: 'വീണ്ടും അയയ്ക്കുക',
    resendNow: 'OTP വീണ്ടും അയയ്ക്കുക',
    fullNameLabel: 'പൂർണ്ണ പേര് / ബിസിനസ് പേര്',
    villageLabel: 'ഗ്രാമം / പട്ടണം / ജില്ല',
    societyCodeLabel: 'ക്ഷീര സംഘം കോഡ് (DCS)',
    societyCodePlaceholder: 'ഉദാ. DCS-KA-101',
    shopLicenseLabel: 'ഷോപ്പ് / ലൈസൻസ് ID',
    shopLicensePlaceholder: 'ഉദാ. LIC-KAR-88421',
    serviceSpecialtyLabel: 'സേവന വിഭാഗം',
    cattleCountLabel: 'കറവപ്പശുക്കളുടെ എണ്ണം',
    signInPinBtn: 'PIN ഉപയോഗിച്ച് പ്രവേശിക്കുക',
    verifyOtpBtn: 'OTP പരിശോധിച്ച് പ്രവേശിക്കുക',
    registerBtn: 'അക്കൗണ്ട് തുടങ്ങി പ്രവേശിക്കുക',
    publicVerifyLink: 'പാൽ സർട്ടിഫിക്കറ്റ് പരിശോധിക്കുക',
    adminPortalLink: 'അഡ്മിൻ പോർട്ടൽ',
    idFormatHint: 'ID മാതൃക',
    roles: {
      farmer: {
        title: 'കർഷക പോർട്ടൽ',
        badge: 'കർഷകൻ & ക്ഷീരം',
        subtitle: 'വിപണി നിരക്ക്, AI ഉപദേശം & പാൽ പാസ്‌ബുക്ക്',
        contextHint: 'നിങ്ങളുടെ DCS അംഗത്വ ID ദൈനംദിന പാൽ പാസ്‌ബുക്കുമായി ബന്ധിപ്പിക്കുന്നു.',
      },
      amcs_operator: {
        title: 'പാൽ സംഭരണ കേന്ദ്രം',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT സിങ്ക്, ഓഡിറ്റ് & സർട്ടിഫിക്കറ്റുകൾ',
        contextHint: 'AMCS ലോക്കിംഗിനും സർട്ടിഫിക്കറ്റിനും സൊസൈറ്റി കോഡ് ആവശ്യമാണ്.',
      },
      agri_shop: {
        title: 'അഗ്രി-ഷോപ്പ് ഉടമ',
        badge: 'ഇൻപുട്ട് കേന്ദ്രം',
        subtitle: 'പ്രതിദിന വിൽപ്പന, സ്റ്റോക്ക് & വിശ്വാസ സ്കോർ',
        contextHint: 'വളം, വിത്ത്, പമ്പ് വിൽപ്പനയും ലൈസൻസും ഒരിടത്ത് നിയന്ത്രിക്കുക.',
      },
      service_provider: {
        title: 'സേവന ദാതാവ്',
        badge: 'ഫീൽഡ് ടെക്',
        subtitle: 'ജോലി കണക്ക്, ലാഭം & കർഷക റേറ്റിംഗ്',
        contextHint: 'സമീപത്തെ കർഷകർക്ക് നിങ്ങളുടെ സേവന നിലവാരം കാണിക്കുക.',
      },
    },
  },
  bn: {
    brandTitle: 'ফার্ম অ্যাডভাইজার',
    brandSubtitle: 'সমন্বিত কৃষি বাণিজ্য ও দুগ্ধ প্ল্যাটফর্ম',
    chooseRoleHeading: 'আপনার পোর্টাল নির্বাচন করুন',
    chooseRoleSub: 'সাইন ইন বা নিবন্ধনের জন্য আপনার পোর্টালে ট্যাপ করুন।',
    changePortal: 'পোর্টাল পরিবর্তন',
    openPortal: 'প্রবেশ',
    modePin: '৪-অঙ্কের PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'নিবন্ধন',
    quickDemoLabel: 'দ্রুত ডেমো অ্যাক্সেস',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'প্রাক-নিবন্ধিত অ্যাকাউন্ট দিয়ে দ্রুত পরীক্ষা করুন।',
    quickFillBtn: 'পূরণ করুন',
    quickEnterBtn: '১-ট্যাপ প্রবেশ',
    phoneLabelFarmer: 'সদস্য আইডি বা মোবাইল নম্বর',
    phoneLabelDefault: 'নিবন্ধিত মোবাইল নম্বর',
    phonePlaceholderFarmer: 'DCS-101 বা +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '৪-অঙ্কের নিরাপত্তা PIN',
    pinPlaceholder: '৪-অঙ্কের PIN লিখুন',
    otpCodeLabel: '৬-অঙ্কের SMS OTP',
    otpPlaceholder: '৬-অঙ্কের OTP লিখুন',
    sendOtpBtn: 'SMS OTP পাঠান',
    resendIn: 'পুনরায় পাঠান',
    resendNow: 'OTP পুনরায় পাঠান',
    fullNameLabel: 'পুরো নাম / ব্যবসার নাম',
    villageLabel: 'গ্রাম / শহর / জেলা',
    societyCodeLabel: 'দুগ্ধ সমিতি কোড (DCS)',
    societyCodePlaceholder: 'যেমন DCS-KA-101',
    shopLicenseLabel: 'দোকান / লাইসেন্স ID',
    shopLicensePlaceholder: 'যেমন LIC-KAR-88421',
    serviceSpecialtyLabel: 'সেবার ধরন',
    cattleCountLabel: 'দুগ্ধবতী গরুর সংখ্যা',
    signInPinBtn: 'PIN দিয়ে সাইন ইন করুন',
    verifyOtpBtn: 'OTP যাচাই করে সাইন ইন করুন',
    registerBtn: 'অ্যাকাউন্ট তৈরি করে প্রবেশ করুন',
    publicVerifyLink: 'দুধের সার্টিফিকেট যাচাই',
    adminPortalLink: 'অ্যাডমিন পোর্টাল',
    idFormatHint: 'আইডি ফরম্যাট',
    roles: {
      farmer: {
        title: 'কৃষক ভিউ',
        badge: 'কৃষক ও দুগ্ধ',
        subtitle: 'মান্ডি দর, AI পরামর্শ ও দুধের পাসবুক',
        contextHint: 'আপনার DCS সদস্য আইডি দৈনিক দুধের পাসবুকের সাথে যুক্ত করে।',
      },
      amcs_operator: {
        title: 'দুগ্ধ সংগ্রহ কেন্দ্র',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT সিঙ্ক, অডিট ও সার্টিফিকেট',
        contextHint: 'AMCS লকিং ও সার্টিফিকেটের জন্য সোসাইটি কোড প্রয়োজন।',
      },
      agri_shop: {
        title: 'কৃষি-দোকান মালিক',
        badge: 'কৃষি কেন্দ্র',
        subtitle: 'দৈনিক বিক্রয়, স্টক ও বিশ্বাস স্কোর',
        contextHint: 'সার, বীজ, পাম্প বিক্রয় এবং লাইসেন্স একসাথে পরিচালনা করুন।',
      },
      service_provider: {
        title: 'সেবা প্রদানকারী',
        badge: 'ফিল্ড টেক',
        subtitle: 'কাজের হিসাব, লাভ ও কৃষক রেটিং',
        contextHint: 'কাছাকাছি কৃষকদের কাছে আপনার যাচাইকৃত সেবার মান তুলে ধরুন।',
      },
    },
  },
  gu: {
    brandTitle: 'ફાર્મ એડવાઇઝર',
    brandSubtitle: 'એકીકૃત કૃષિ વ્યાપાર અને ડેરી મંચ',
    chooseRoleHeading: 'તમારું પોર્ટલ પસંદ કરો',
    chooseRoleSub: 'સાઇન ઇન અથવા નોંધણી માટે તમારા પોર્ટલ પર ટેપ કરો.',
    changePortal: 'પોર્ટલ બદલો',
    openPortal: 'ખોલો',
    modePin: '4-અંકનો PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'નોંધણી',
    quickDemoLabel: 'ઝડપી ડેમો એક્સેસ',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'પહેલેથી નોંધાયેલા ડેમો એકાઉન્ટથી તરત પરીક્ષણ કરો.',
    quickFillBtn: 'ભરો',
    quickEnterBtn: '1-ટેપ પ્રવેશ',
    phoneLabelFarmer: 'સભ્ય ID અથવા મોબાઇલ નંબર',
    phoneLabelDefault: 'નોંધાયેલ મોબાઇલ નંબર',
    phonePlaceholderFarmer: 'DCS-101 અથવા +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-અંકનો સુરક્ષા PIN',
    pinPlaceholder: '4-અંકનો PIN દાખલ કરો',
    otpCodeLabel: '6-અંકનો SMS OTP',
    otpPlaceholder: '6-અંકનો OTP દાખલ કરો',
    sendOtpBtn: 'SMS OTP મોકલો',
    resendIn: 'ફરી મોકલો',
    resendNow: 'OTP ફરી મોકલો',
    fullNameLabel: 'પૂરું નામ / વ્યવસાયનું નામ',
    villageLabel: 'ગામ / શહેર / જિલ્લો',
    societyCodeLabel: 'ડેરી મંડળી કોડ (DCS)',
    societyCodePlaceholder: 'દા.ત. DCS-KA-101',
    shopLicenseLabel: 'દુકાન / લાઇસન્સ ID',
    shopLicensePlaceholder: 'દા.ત. LIC-KAR-88421',
    serviceSpecialtyLabel: 'સેવા વિશેષતા',
    cattleCountLabel: 'દુધાળા પશુઓની સંખ્યા',
    signInPinBtn: 'PIN થી સાઇન ઇન કરો',
    verifyOtpBtn: 'OTP ચકાસી સાઇન ઇન કરો',
    registerBtn: 'ખાતું બનાવી પ્રવેશ કરો',
    publicVerifyLink: 'દૂધ પ્રમાણપત્ર ચકાસો',
    adminPortalLink: 'એડમિન પોર્ટલ',
    idFormatHint: 'ID ફોર્મેટ',
    roles: {
      farmer: {
        title: 'ખેડૂત વ્યૂ',
        badge: 'ખેડૂત અને ડેરી',
        subtitle: 'મંડી ભાવ, AI સલાહ અને દૂધ પાસબુક',
        contextHint: 'તમારું DCS સભ્ય ID દૈનિક દૂધ પાસબુક સાથે જોડે છે.',
      },
      amcs_operator: {
        title: 'દૂધ સંગ્રહ કેન્દ્ર',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT સિંક, ઓડિટ અને પ્રમાણપત્ર',
        contextHint: 'AMCS લોકિંગ અને પ્રમાણપત્ર માટે મંડળી કોડ જરૂરી છે.',
      },
      agri_shop: {
        title: 'એગ્રી-શોપ માલિક',
        badge: 'કૃષિ કેન્દ્ર',
        subtitle: 'દૈનિક વેચાણ, સ્ટોક અને વિશ્વાસ સ્કોર',
        contextHint: 'ખાતર, બિયારણ, પંપ વેચાણ અને લાઇસન્સ એક સાથે સંભાળો.',
      },
      service_provider: {
        title: 'સેવા પ્રદાતા',
        badge: 'ફીલ્ડ ટેક',
        subtitle: 'કામનો હિસાબ, નફો અને ખેડૂત રેટિંગ',
        contextHint: 'નજીકના ખેડૂતોને તમારી ચકાસાયેલ સેવા ગુણવત્તા બતાવો.',
      },
    },
  },
  pa: {
    brandTitle: 'ਫਾਰਮ ਐਡਵਾਈਜ਼ਰ',
    brandSubtitle: 'ਖੇਤੀਬਾੜੀ ਵਪਾਰ ਅਤੇ ਡੇਅਰੀ ਸਲਾਹ ਮੰਚ',
    chooseRoleHeading: 'ਆਪਣਾ ਪੋਰਟਲ ਚੁਣੋ',
    chooseRoleSub: 'ਸਾਈਨ ਇਨ ਜਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਈ ਆਪਣਾ ਪੋਰਟਲ ਟੈਪ ਕਰੋ।',
    changePortal: 'ਪੋਰਟਲ ਬਦਲੋ',
    openPortal: 'ਖੋਲ੍ਹੋ',
    modePin: '4-ਅੰਕੀ PIN',
    modeOtp: 'SMS OTP',
    modeRegister: 'ਰਜਿਸਟਰ',
    quickDemoLabel: 'ਤੇਜ਼ ਡੈਮੋ ਪਹੁੰਚ',
    quickDemoBadge: 'PIN: 1234',
    quickDemoHint: 'ਪਹਿਲਾਂ ਤੋਂ ਦਰਜ ਡੈਮੋ ਖਾਤੇ ਨਾਲ ਤੁਰੰਤ ਜਾਂਚ ਕਰੋ।',
    quickFillBtn: 'ਭਰੋ',
    quickEnterBtn: '1-ਟੈਪ ਦਾਖਲਾ',
    phoneLabelFarmer: 'ਮੈਂਬਰ ID ਜਾਂ ਮੋਬਾਈਲ ਨੰਬਰ',
    phoneLabelDefault: 'ਰਜਿਸਟਰਡ ਮੋਬਾਈਲ ਨੰਬਰ',
    phonePlaceholderFarmer: 'DCS-101 ਜਾਂ +919845011223',
    phonePlaceholderDefault: '+919845099887',
    pinLabel: '4-ਅੰਕੀ ਸੁਰੱਖਿਆ PIN',
    pinPlaceholder: '4-ਅੰਕੀ PIN ਦਰਜ ਕਰੋ',
    otpCodeLabel: '6-ਅੰਕੀ SMS OTP',
    otpPlaceholder: '6-ਅੰਕੀ OTP ਦਰਜ ਕਰੋ',
    sendOtpBtn: 'SMS OTP ਭੇਜੋ',
    resendIn: 'ਦੁਬਾਰਾ ਭੇਜੋ',
    resendNow: 'OTP ਦੁਬਾਰਾ ਭੇਜੋ',
    fullNameLabel: 'ਪੂਰਾ ਨਾਮ / ਕਾਰੋਬਾਰ ਦਾ ਨਾਮ',
    villageLabel: 'ਪਿੰਡ / ਸ਼ਹਿਰ / ਜ਼ਿਲ੍ਹਾ',
    societyCodeLabel: 'ਡੇਅਰੀ ਸੁਸਾਇਟੀ ਕੋਡ (DCS)',
    societyCodePlaceholder: 'ਜਿਵੇਂ DCS-KA-101',
    shopLicenseLabel: 'ਦੁਕਾਨ / ਲਾਇਸੈਂਸ ID',
    shopLicensePlaceholder: 'ਜਿਵੇਂ LIC-KAR-88421',
    serviceSpecialtyLabel: 'ਸੇਵਾ ਮੁਹਾਰਤ',
    cattleCountLabel: 'ਦੁਧਾਰੂ ਪਸ਼ੂਆਂ ਦੀ ਗਿਣਤੀ',
    signInPinBtn: 'PIN ਨਾਲ ਸਾਈਨ ਇਨ ਕਰੋ',
    verifyOtpBtn: 'OTP ਤਸਦੀਕ ਕਰਕੇ ਸਾਈਨ ਇਨ ਕਰੋ',
    registerBtn: 'ਖਾਤਾ ਬਣਾਓ ਅਤੇ ਦਾਖਲ ਹੋਵੋ',
    publicVerifyLink: 'ਦੁੱਧ ਸਰਟੀਫਿਕੇਟ ਜਾਂਚੋ',
    adminPortalLink: 'ਐਡਮਿਨ ਪੋਰਟਲ',
    idFormatHint: 'ID ਫਾਰਮੈਟ',
    roles: {
      farmer: {
        title: 'ਕਿਸਾਨ ਵਿਊ',
        badge: 'ਕਿਸਾਨ ਅਤੇ ਡੇਅਰੀ',
        subtitle: 'ਮੰਡੀ ਭਾਅ, AI ਸਲਾਹ ਅਤੇ ਦੁੱਧ ਪਾਸਬੁੱਕ',
        contextHint: 'ਤੁਹਾਡੀ DCS ਮੈਂਬਰ ID ਨੂੰ ਰੋਜ਼ਾਨਾ ਦੁੱਧ ਪਾਸਬੁੱਕ ਨਾਲ ਜੋੜਦਾ ਹੈ।',
      },
      amcs_operator: {
        title: 'ਦੁੱਧ ਸੰਗ੍ਰਹਿ ਕੇਂਦਰ',
        badge: 'MPCS / AMCS',
        subtitle: 'IoT ਸਿੰਕ, ਆਡਿਟ ਅਤੇ ਸਰਟੀਫਿਕੇਟ',
        contextHint: 'AMCS ਲਾਕਿੰਗ ਅਤੇ ਸਰਟੀਫਿਕੇਟ ਲਈ ਸੁਸਾਇਟੀ ਕੋਡ ਲੋੜੀਂਦਾ ਹੈ।',
      },
      agri_shop: {
        title: 'ਐਗਰੀ-ਸ਼ਾਪ ਮਾਲਕ',
        badge: 'ਖੇਤੀ ਕੇਂਦਰ',
        subtitle: 'ਰੋਜ਼ਾਨਾ ਵਿਕਰੀ, ਸਟਾਕ ਅਤੇ ਭਰੋਸਾ ਸਕੋਰ',
        contextHint: 'ਖਾਦ, ਬੀਜ, ਪੰਪ ਵਿਕਰੀ ਅਤੇ ਲਾਇਸੈਂਸ ਇੱਕ ਥਾਂ ਸੰਭਾਲੋ।',
      },
      service_provider: {
        title: 'ਸੇਵਾ ਪ੍ਰਦਾਤਾ',
        badge: 'ਫੀਲਡ ਟੈਕ',
        subtitle: 'ਕੰਮ ਦਾ ਖਾਤਾ, ਮੁਨਾਫ਼ਾ ਅਤੇ ਕਿਸਾਨ ਰੇਟਿੰਗ',
        contextHint: 'ਨੇੜਲੇ ਕਿਸਾਨਾਂ ਨੂੰ ਆਪਣੀ ਪ੍ਰਮਾਣਿਤ ਸੇਵਾ ਗੁਣਵੱਤਾ ਦਿਖਾਓ।',
      },
    },
  },
}

const ROLE_CARDS = [
  {
    id: 'farmer',
    portalSlug: 'farmer',
    icon: Tractor,
    entitySample: 'DCS-101',
    tileStyle: 'border-emerald-200/80 bg-white hover:border-emerald-400 hover:bg-emerald-50/40',
    iconBg: 'bg-emerald-100 text-emerald-700',
    iconBgActive: 'bg-emerald-600 text-white shadow-sm',
    badgeClass: 'bg-emerald-50 text-emerald-700 border border-emerald-200/80',
    idBadgeClass: 'bg-emerald-600/10 text-emerald-800 border border-emerald-200',
    btnClass: 'bg-emerald-600 hover:bg-emerald-700 text-white',
    pillActive: 'bg-emerald-600 text-white shadow-xs',
    accentText: 'text-emerald-700',
    ringFocus: 'focus:ring-emerald-500',
  },
  {
    id: 'amcs_operator',
    portalSlug: 'collection_center',
    icon: Milk,
    entitySample: 'DCS-KA-101',
    tileStyle: 'border-blue-200/80 bg-white hover:border-blue-400 hover:bg-blue-50/40',
    iconBg: 'bg-blue-100 text-blue-700',
    iconBgActive: 'bg-blue-600 text-white shadow-sm',
    badgeClass: 'bg-blue-50 text-blue-700 border border-blue-200/80',
    idBadgeClass: 'bg-blue-600/10 text-blue-800 border border-blue-200',
    btnClass: 'bg-blue-600 hover:bg-blue-700 text-white',
    pillActive: 'bg-blue-600 text-white shadow-xs',
    accentText: 'text-blue-700',
    ringFocus: 'focus:ring-blue-500',
  },
  {
    id: 'agri_shop',
    portalSlug: 'shop_owner',
    icon: Store,
    entitySample: 'SHOP-KA-01',
    tileStyle: 'border-indigo-200/80 bg-white hover:border-indigo-400 hover:bg-indigo-50/40',
    iconBg: 'bg-indigo-100 text-indigo-700',
    iconBgActive: 'bg-indigo-600 text-white shadow-sm',
    badgeClass: 'bg-indigo-50 text-indigo-700 border border-indigo-200/80',
    idBadgeClass: 'bg-indigo-600/10 text-indigo-800 border border-indigo-200',
    btnClass: 'bg-indigo-600 hover:bg-indigo-700 text-white',
    pillActive: 'bg-indigo-600 text-white shadow-xs',
    accentText: 'text-indigo-700',
    ringFocus: 'focus:ring-indigo-500',
  },
  {
    id: 'service_provider',
    portalSlug: 'service_provider',
    icon: Wrench,
    entitySample: 'SRV-KA-01',
    tileStyle: 'border-amber-200/80 bg-white hover:border-amber-400 hover:bg-amber-50/40',
    iconBg: 'bg-amber-100 text-amber-700',
    iconBgActive: 'bg-amber-600 text-white shadow-sm',
    badgeClass: 'bg-amber-50 text-amber-700 border border-amber-200/80',
    idBadgeClass: 'bg-amber-600/10 text-amber-800 border border-amber-200',
    btnClass: 'bg-amber-600 hover:bg-amber-700 text-white',
    pillActive: 'bg-amber-600 text-white shadow-xs',
    accentText: 'text-amber-700',
    ringFocus: 'focus:ring-amber-500',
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

function resolveInitialRole(initialRole) {
  if (initialRole) {
    const normalized = normalizeBackendRole(initialRole)
    if (normalized && normalized !== 'admin') return normalized
  }
  if (typeof window !== 'undefined') {
    const paramRole = new URLSearchParams(window.location.search).get('role')
    const normalized = normalizeBackendRole(paramRole)
    if (normalized && normalized !== 'admin') return normalized
  }
  return null
}

function CompactLanguageSelector({ lang, setLang, currentLanguage }) {
  const [open, setOpen] = useState(false)

  return (
    <div className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Select language"
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-gray-50 hover:bg-emerald-50 border border-gray-200 hover:border-emerald-300 text-xs font-bold text-gray-800 transition-colors whitespace-nowrap"
      >
        <Globe className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        <span>{currentLanguage?.name || 'English'}</span>
        <ChevronDown className={`w-3.5 h-3.5 text-gray-500 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute right-0 mt-1.5 w-48 max-h-72 overflow-y-auto bg-white rounded-2xl shadow-xl border border-gray-200 py-1.5 z-50">
            <div className="px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-gray-400">
              10 Languages
            </div>
            {LANGUAGES.map((l) => {
              const active = lang === l.code
              return (
                <button
                  key={l.code}
                  type="button"
                  onClick={() => {
                    setLang(l.code)
                    setOpen(false)
                  }}
                  className={`w-full flex items-center justify-between px-3 py-2 text-xs text-left transition-colors ${
                    active ? 'bg-emerald-50 text-emerald-800 font-bold' : 'text-gray-700 hover:bg-gray-50'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span>{l.flag}</span>
                    <span className="truncate">{l.name}</span>
                  </div>
                  {active ? (
                    <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                  ) : (
                    <span className="text-[10px] text-gray-400 shrink-0">{l.label}</span>
                  )}
                </button>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}

export default function LoginPage({
  initialRole = null,
  onOpenCertificateVerifier,
  onOpenAdminLogin,
}) {
  const { lang, setLang, currentLanguage } = useI18n()
  const { login, register, requestOtp, sessionNotice, clearSessionNotice } = useAuth()

  const copy = useMemo(() => GATEWAY_COPY[lang] || GATEWAY_COPY.en, [lang])

  const [selectedRole, setSelectedRole] = useState(() => resolveInitialRole(initialRole))
  const [authMode, setAuthMode] = useState('pin') // 'pin' | 'otp' | 'register'
  const [phoneInput, setPhoneInput] = useState('')
  const [pinInput, setPinInput] = useState('')
  const [showPin, setShowPin] = useState(false)
  const [demoExpanded, setDemoExpanded] = useState(false)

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
      if (normalized && normalized !== 'admin') {
        setSelectedRole(normalized)
      }
    }
  }, [initialRole])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const handlePopState = () => {
      const paramRole = new URLSearchParams(window.location.search).get('role')
      const normalized = normalizeBackendRole(paramRole)
      setSelectedRole(normalized && normalized !== 'admin' ? normalized : null)
      setErrorMsg('')
      setStatusMsg('')
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  useEffect(() => {
    if (otpCooldown <= 0) return
    const timer = setInterval(() => {
      setOtpCooldown((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => clearInterval(timer)
  }, [otpCooldown])

  const activeCardMeta = ROLE_CARDS.find((c) => c.id === selectedRole) || ROLE_CARDS[0]
  const activeRoleCopy = (selectedRole && copy.roles[selectedRole]) || copy.roles.farmer
  const ActiveIcon = activeCardMeta.icon
  const activePreset = QUICK_ACCOUNTS.find((q) => q.role === selectedRole) || QUICK_ACCOUNTS[0]

  const resetFormFeedback = () => {
    setErrorMsg('')
    setStatusMsg('')
    setOtpSentInfo(null)
    setOtpCode('')
  }

  const handleOpenPortal = (nextRole) => {
    const card = ROLE_CARDS.find((c) => c.id === nextRole)
    setSelectedRole(nextRole)
    setAuthMode('pin')
    setDemoExpanded(false)
    resetFormFeedback()
    setPhoneInput('')
    setPinInput('')
    setSocietyCode('')
    setShopLicense('')
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href)
      if (url.pathname === '/admin-login') {
        url.pathname = '/login'
      }
      url.searchParams.set('role', card?.portalSlug || nextRole)
      window.history.pushState({}, '', url.toString())
    }
  }

  const handleBackToPortals = () => {
    setSelectedRole(null)
    setDemoExpanded(false)
    resetFormFeedback()
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href)
      url.searchParams.delete('role')
      window.history.pushState({}, '', url.toString())
    }
  }

  const handleQuickFill = (preset) => {
    setAuthMode('pin')
    setPhoneInput(preset.phone)
    setPinInput(preset.pin)
    setSocietyCode(preset.societyCode || '')
    setShopLicense(preset.shopLicense || '')
    if (preset.serviceCategory) {
      setServiceCategory(preset.serviceCategory)
    }
    setStatusMsg(`${preset.name} (${preset.entityId}) ready.`)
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
      setStatusMsg(`OTP sent to ${res.masked_phone} via ${res.delivery_channel}.`)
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

  // =========================================================================
  // STEP 1: COMPACT SINGLE-SCREEN PORTAL SELECTION (100dvh, 2x2 GRID)
  // =========================================================================
  if (!selectedRole) {
    return (
      <div className="min-h-[100dvh] bg-gradient-to-br from-emerald-50 via-slate-50 to-sky-50 flex flex-col justify-between">
        {/* Compact Top Bar */}
        <header className="bg-white/90 backdrop-blur-md border-b border-gray-200/80 px-3.5 sm:px-6 py-2.5 sticky top-0 z-30">
          <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-emerald-600 flex items-center justify-center shadow-xs shrink-0">
                <Sprout className="w-4 h-4 sm:w-5 sm:h-5 text-white" />
              </div>
              <div className="min-w-0">
                <h1 className="text-sm sm:text-base font-extrabold text-gray-900 leading-tight truncate">
                  {copy.brandTitle}
                </h1>
                <p className="text-[10px] sm:text-[11px] text-emerald-700 font-medium leading-tight truncate">
                  {copy.brandSubtitle}
                </p>
              </div>
            </div>

            <CompactLanguageSelector
              lang={lang}
              setLang={setLang}
              currentLanguage={currentLanguage}
            />
          </div>
        </header>

        {/* Center 2x2 Portal Selection Grid */}
        <main className="flex-1 flex flex-col justify-center max-w-3xl w-full mx-auto px-3.5 sm:px-6 py-3 sm:py-6">
          {sessionNotice && (
            <div className="mb-3 bg-amber-50 border border-amber-300 text-amber-900 rounded-xl px-3 py-2 flex items-center justify-between gap-2 text-xs font-medium shadow-2xs">
              <div className="flex items-center gap-2 min-w-0">
                <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
                <span className="truncate">{sessionNotice}</span>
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

          <div className="mb-3 sm:mb-5 text-center sm:text-left">
            <h2 className="text-lg sm:text-2xl font-extrabold text-gray-900 tracking-tight">
              {copy.chooseRoleHeading}
            </h2>
            <p className="text-xs sm:text-sm text-gray-600 mt-0.5">
              {copy.chooseRoleSub}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:gap-4">
            {ROLE_CARDS.map((card) => {
              const Icon = card.icon
              const roleCopy = copy.roles[card.id]
              return (
                <button
                  key={card.id}
                  type="button"
                  onClick={() => handleOpenPortal(card.id)}
                  className={`group text-left rounded-2xl border p-3.5 sm:p-5 shadow-sm hover:shadow-md hover:-translate-y-0.5 active:scale-[0.98] transition-all duration-150 cursor-pointer flex flex-col justify-between gap-3 ${card.tileStyle}`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <div className={`w-10 h-10 sm:w-11 sm:h-11 rounded-xl flex items-center justify-center shrink-0 transition-transform group-hover:scale-105 ${card.iconBg}`}>
                      <Icon className="w-5 h-5 sm:w-6 sm:h-6" />
                    </div>
                    <span className={`text-[9px] sm:text-[10px] font-mono font-bold px-2 py-0.5 rounded-full whitespace-nowrap ${card.idBadgeClass}`}>
                      {card.entitySample}
                    </span>
                  </div>

                  <div className="space-y-0.5 min-w-0">
                    <h3 className="text-[13px] sm:text-base font-extrabold text-gray-900 leading-snug">
                      {roleCopy.title}
                    </h3>
                    <p className="text-[11px] sm:text-xs text-gray-500 line-clamp-1">
                      {roleCopy.subtitle}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-gray-100 flex items-center justify-between gap-1">
                    <span className={`text-[10px] sm:text-[11px] font-bold px-2 py-0.5 rounded-md truncate ${card.badgeClass}`}>
                      {roleCopy.badge}
                    </span>
                    <span className={`inline-flex items-center gap-0.5 text-[11px] font-bold shrink-0 ${card.accentText}`}>
                      <span className="hidden sm:inline">{copy.openPortal}</span>
                      <ChevronRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                    </span>
                  </div>
                </button>
              )
            })}
          </div>
        </main>

        {/* Compact Bottom Action Strip */}
        <footer className="bg-white/85 backdrop-blur-sm border-t border-gray-200/80 px-3.5 sm:px-6 py-2.5">
          <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
            {onOpenCertificateVerifier ? (
              <button
                type="button"
                onClick={() => onOpenCertificateVerifier('')}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-800 hover:text-emerald-950 hover:underline transition-colors"
              >
                <Award className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>{copy.publicVerifyLink}</span>
              </button>
            ) : (
              <span />
            )}

            {onOpenAdminLogin && (
              <button
                type="button"
                onClick={() => onOpenAdminLogin()}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold shadow-2xs transition-colors shrink-0"
              >
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span>{copy.adminPortalLink}</span>
              </button>
            )}
          </div>
        </footer>
      </div>
    )
  }

  // =========================================================================
  // STEP 2: DEDICATED FULL-SCREEN PORTAL CREDENTIAL VIEW
  // =========================================================================
  return (
    <div className="min-h-[100dvh] bg-gradient-to-br from-emerald-50 via-slate-50 to-sky-50 flex flex-col">
      {/* Focused Step 2 Top Bar */}
      <header className="bg-white/90 backdrop-blur-md border-b border-gray-200 px-3.5 sm:px-6 py-2.5 sticky top-0 z-30">
        <div className="max-w-xl mx-auto flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleBackToPortals}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-gray-100 hover:bg-gray-200 text-xs font-bold text-gray-800 transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5 shrink-0" />
            <span>{copy.changePortal}</span>
          </button>

          <CompactLanguageSelector
            lang={lang}
            setLang={setLang}
            currentLanguage={currentLanguage}
          />
        </div>
      </header>

      <main className="flex-1 flex flex-col justify-center max-w-md w-full mx-auto px-3.5 sm:px-4 py-5 space-y-4">
        {sessionNotice && (
          <div className="bg-amber-50 border border-amber-300 text-amber-900 rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs font-medium shadow-2xs">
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

        <div className="bg-white rounded-2xl border border-gray-200 shadow-lg overflow-hidden">
          {/* Selected Portal Header Banner */}
          <div className="px-5 py-4 border-b border-gray-100 bg-gradient-to-r from-slate-50 to-white flex items-start gap-3">
            <div className={`w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 ${activeCardMeta.iconBgActive}`}>
              <ActiveIcon className="w-6 h-6" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <h2 className="text-base font-extrabold text-gray-900">
                  {activeRoleCopy.title}
                </h2>
                <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${activeCardMeta.badgeClass}`}>
                  {activeRoleCopy.badge}
                </span>
              </div>
              <div className="mt-1 flex items-center gap-1.5 text-[11px] font-semibold text-gray-500">
                <span>{copy.idFormatHint}:</span>
                <span className="font-mono font-bold text-gray-800 bg-gray-100 px-1.5 py-0.5 rounded">
                  {activeCardMeta.entitySample}
                </span>
              </div>
              <p className="text-[11px] text-gray-600 mt-1.5 leading-relaxed">
                {activeRoleCopy.contextHint}
              </p>
            </div>
          </div>

          {/* 3 Auth Mode Tabs — Stacked Icon + Non-Truncating Labels */}
          <div className="px-4 pt-4">
            <div className="grid grid-cols-3 gap-1.5 bg-gray-100 p-1 rounded-xl border border-gray-200">
              <button
                type="button"
                onClick={() => { setAuthMode('pin'); resetFormFeedback() }}
                className={`flex flex-col items-center justify-center gap-1 py-2 px-1.5 rounded-lg text-[11px] sm:text-xs font-bold leading-tight text-center whitespace-nowrap transition-all ${
                  authMode === 'pin'
                    ? activeCardMeta.pillActive
                    : 'text-gray-600 hover:text-gray-900'
                }`}
              >
                <KeyRound className="w-4 h-4 shrink-0" />
                <span>{copy.modePin}</span>
              </button>
              <button
                type="button"
                onClick={() => { setAuthMode('otp'); resetFormFeedback() }}
                className={`flex flex-col items-center justify-center gap-1 py-2 px-1.5 rounded-lg text-[11px] sm:text-xs font-bold leading-tight text-center whitespace-nowrap transition-all ${
                  authMode === 'otp'
                    ? activeCardMeta.pillActive
                    : 'text-gray-600 hover:text-gray-900'
                }`}
              >
                <MessageSquareCode className="w-4 h-4 shrink-0" />
                <span>{copy.modeOtp}</span>
              </button>
              <button
                type="button"
                onClick={() => { setAuthMode('register'); resetFormFeedback() }}
                className={`flex flex-col items-center justify-center gap-1 py-2 px-1.5 rounded-lg text-[11px] sm:text-xs font-bold leading-tight text-center whitespace-nowrap transition-all ${
                  authMode === 'register'
                    ? activeCardMeta.pillActive
                    : 'text-gray-600 hover:text-gray-900'
                }`}
              >
                <UserPlus className="w-4 h-4 shrink-0" />
                <span>{copy.modeRegister}</span>
              </button>
            </div>
          </div>

          {/* Credential Form */}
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
                      className={`w-full pl-9 pr-3 py-2 text-xs bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 ${activeCardMeta.ringFocus} focus:bg-white`}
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
                      className={`w-full pl-9 pr-3 py-2 text-xs bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 ${activeCardMeta.ringFocus} focus:bg-white`}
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
                <Phone className="w-4 h-4 text-gray-400 absolute left-3 top-3" />
                <input
                  type="text"
                  value={phoneInput}
                  onChange={(e) => setPhoneInput(e.target.value)}
                  placeholder={
                    selectedRole === 'farmer' && authMode !== 'register'
                      ? copy.phonePlaceholderFarmer
                      : copy.phonePlaceholderDefault
                  }
                  className={`w-full pl-9 pr-3 py-2.5 text-sm bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 ${activeCardMeta.ringFocus} focus:bg-white font-medium`}
                  required
                />
              </div>
            </div>

            {/* Role-Specific Morphing Field */}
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

            {/* 4-Digit PIN Input */}
            {(authMode === 'pin' || authMode === 'register') && (
              <div>
                <label className="block text-xs font-bold text-gray-700 mb-1">
                  {copy.pinLabel}
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-gray-400 absolute left-3 top-3" />
                  <input
                    type={showPin ? 'text' : 'password'}
                    inputMode="numeric"
                    maxLength={4}
                    value={pinInput}
                    onChange={(e) => setPinInput(e.target.value.replace(/\D/g, '').slice(0, 4))}
                    placeholder={copy.pinPlaceholder}
                    className={`w-full pl-9 pr-10 py-2.5 text-sm tracking-[0.35em] font-mono bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 ${activeCardMeta.ringFocus} focus:bg-white`}
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPin((v) => !v)}
                    className="absolute right-3 top-3 text-gray-400 hover:text-gray-700"
                    aria-label="Toggle PIN visibility"
                  >
                    {showPin ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            )}

            {/* SMS OTP Controls */}
            {authMode === 'otp' && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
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
                    className={`w-full px-3.5 py-2.5 text-sm tracking-[0.35em] font-mono bg-gray-50 border border-gray-300 rounded-xl focus:outline-none focus:ring-2 ${activeCardMeta.ringFocus} focus:bg-white`}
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

          {/* Compact Collapsible Quick Demo Access Pill/Drawer (Filtered to Active Role) */}
          <div className="px-5 pb-4 pt-1 border-t border-gray-100 bg-slate-50/70">
            <button
              type="button"
              onClick={() => setDemoExpanded((v) => !v)}
              aria-expanded={demoExpanded}
              className="w-full flex items-center justify-between gap-2 py-2 px-3 rounded-xl bg-white border border-gray-200 hover:border-gray-300 text-xs font-semibold text-gray-700 transition-colors"
            >
              <span className="flex items-center gap-1.5 min-w-0">
                <Sparkles className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span className="truncate">{copy.quickDemoLabel}</span>
                <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                  {copy.quickDemoBadge}
                </span>
              </span>
              <ChevronDown className={`w-4 h-4 text-gray-400 shrink-0 transition-transform ${demoExpanded ? 'rotate-180' : ''}`} />
            </button>

            {demoExpanded && activePreset && (
              <div className="mt-2.5 rounded-xl border border-gray-200 bg-white p-3 space-y-2.5">
                <p className="text-[11px] text-gray-500">{copy.quickDemoHint}</p>
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-gray-900 truncate">{activePreset.name}</p>
                    <p className="text-[10px] text-gray-500 font-mono truncate">
                      {activePreset.entityId} · {activePreset.phone}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleQuickFill(activePreset)}
                      className="px-2.5 py-1.5 rounded-lg border border-gray-200 bg-gray-50 hover:bg-gray-100 text-[11px] font-bold text-gray-700"
                    >
                      {copy.quickFillBtn}
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleQuickLaunch(activePreset)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-bold ${activeCardMeta.btnClass}`}
                    >
                      <span>{copy.quickEnterBtn}</span>
                      <ArrowRight className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
