import React, { useState, useEffect, useMemo } from 'react'
import {
  X, Bell, CheckCircle2, Circle, Clock, ExternalLink, Phone,
  CheckSquare, ChevronDown, ChevronUp, Edit3, ShieldAlert, Sparkles, Lock,
  AlertTriangle, Droplets, TrendingDown, Stethoscope, ClipboardCheck, Volume2
} from 'lucide-react'
import { schemesApi, notificationApi } from '../api/client'
import { useLocation } from '../context/LocationContext'
import { useI18n } from '../context/I18nContext'
import { useAuth } from '../context/AuthContext'

const DRAWER_I18N = {
  en: {
    title: 'Scheme & Relief Alerts',
    subtitle: 'Schemes, Subsidies & Relief Notifications',
    markAllRead: 'Mark all read',
    all: 'All Alerts',
    dairyHealth: 'Dairy Health',
    fellowships: 'Fellowships',
    subsidies: 'Subsidies',
    insurance: 'Insurance',
    cowInsurance: 'Cow & Livestock Insurance',
    drought: 'Drought/Relief',
    closed: 'Closed',
    sendTestReminder: 'Send Test Renewal SMS',
    sendingReminder: 'Sending Alert...',
    cowAlertBannerTitle: 'Active Cow Insurance Subsidy & 12-Digit Pashu Aadhaar Renewal Alerts',
    cowAlertBannerDesc: '50%-85% NLM & KMF cattle insurance subsidy active for tagged dairy cattle.',
    loading: 'Loading official notifications…',
    empty: 'No active alerts for this category',
    benefit: 'EST. YOUR BENEFIT',
    opens: 'OPENS',
    deadline: 'DEADLINE',
    docsReady: 'Documents Ready',
    checklistTitle: 'Required Documents Checklist',
    clickCheck: 'Click to check off',
    ready: 'READY',
    pending: 'PENDING',
    applyPortal: 'Apply on Portal',
    helpline: 'Helpline',
    hideDetails: 'Hide Details',
    viewDetails: 'View Checklist & Guidelines',
    close: 'Close',
    daysLeft: 'days left',
    opensIn: 'Opens in',
    days: 'days',
    footerSuffix: 'Agriculture Official Notifications',
    profileMatch: 'Profile Match',
    edit: 'Edit',
    setupProfile: 'Set Up',
    profileUnset: 'Land Profile Not Set',
    fruitsTitle: 'Step 0: Generate Your FRUITS Farmer ID (FID)',
    fruitsBadge: 'PRIORITY • STEP 0',
    fruitsDesc: 'Required for Karnataka DBT subsidies (Parihara, Raitha Siri, Krishi Bhagya, PMKSY). Register once at your nearest Raitha Samparka Kendra or CSC.',
    fruitsDocsLabel: 'Documents needed for FRUITS FID:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'Open FRUITS Portal',
    otherSchemesTitle: 'Other Schemes (Outside Your Profile)',
    whyIneligible: 'Not matched',
    ownershipLabels: {
      sole_owner: 'Registered RTC Owner',
      joint_family: 'Joint Family RTC',
      lease_tenant: 'Lease / Tenant',
      landless: 'Landless',
    },
    categoryLabels: {
      landless: 'Landless',
      marginal: 'Marginal',
      small: 'Small',
      semi_medium: 'Semi-Medium',
      medium: 'Medium',
      large: 'Large',
    },
  },
  hi: {
    title: 'योजना और राहत अलर्ट',
    subtitle: 'योजनाएं, सब्सिडी और राहत सूचनाएं',
    markAllRead: 'सभी को पढ़ा हुआ चिह्नित करें',
    all: 'सभी अलर्ट',
    dairyHealth: 'डेयरी स्वास्थ्य',
    fellowships: 'फ़ेलोशिप',
    subsidies: 'सब्सिडी',
    insurance: 'फसल बीमा',
    cowInsurance: 'पशु एवं गोधन बीमा',
    drought: 'सूखा/राहत',
    loading: 'आधिकारिक सूचनाएं लोड हो रही हैं…',
    empty: 'इस श्रेणी के लिए कोई सक्रिय अलर्ट नहीं',
    benefit: 'अनुमानित लाभ',
    opens: 'प्रारंभ',
    deadline: 'अंतिम तिथि',
    docsReady: 'तैयार दस्तावेज़',
    checklistTitle: 'आवश्यक दस्तावेज़ सूची',
    clickCheck: 'चुनने के लिए क्लिक करें',
    ready: 'तैयार',
    pending: 'लंबित',
    applyPortal: 'पोर्टल पर आवेदन करें',
    helpline: 'हेल्पलाइन',
    hideDetails: 'विवरण छिपाएं',
    viewDetails: 'दस्तावेज़ सूची और विवरण देखें',
    close: 'बंद करें',
    daysLeft: 'दिन शेष',
    opensIn: 'शुरू होगा',
    days: 'दिन में',
    footerSuffix: 'कृषि आधिकारिक सूचनाएं',
    profileMatch: 'प्रोफ़ाइल मिलान',
    edit: 'बदलें',
    setupProfile: 'सेट करें',
    profileUnset: 'भूमि प्रोफ़ाइल सेट नहीं है',
    fruitsTitle: 'चरण 0: अपना FRUITS किसान ID (FID) बनवाएं',
    fruitsBadge: 'प्राथमिकता • चरण 0',
    fruitsDesc: 'कर्नाटक DBT सब्सिडी के लिए आवश्यक। अपने नजदीकी रैत संपर्क केंद्र या CSC पर एक बार पंजीकरण कराएं।',
    fruitsDocsLabel: 'FRUITS FID के लिए आवश्यक दस्तावेज़:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'FRUITS पोर्टल खोलें',
    otherSchemesTitle: 'अन्य योजनाएं (आपकी प्रोफ़ाइल से बाहर)',
    whyIneligible: 'पात्र नहीं',
    ownershipLabels: {
      sole_owner: 'पंजीकृत RTC मालिक',
      joint_family: 'संयुक्त परिवार RTC',
      lease_tenant: 'पट्टा / किरायेदार',
      landless: 'भूमिहीन',
    },
    categoryLabels: {
      landless: 'भूमिहीन',
      marginal: 'सीमांत',
      small: 'लघु',
      semi_medium: 'अर्ध-मध्यम',
      medium: 'मध्यम',
      large: 'बड़ा',
    },
  },
  kn: {
    title: 'ಯೋಜನೆ ಮತ್ತು ಪರಿಹಾರ ಅಧಿಸೂಚನೆಗಳು',
    subtitle: 'ಯೋಜನೆ, ಸಬ್ಸಿಡಿ ಮತ್ತು ಪರಿಹಾರ ಅಧಿಸೂಚನೆಗಳು',
    markAllRead: 'ಎಲ್ಲವನ್ನೂ ಓದಲಾಗಿದೆ ಎಂದು ಗುರುತಿಸಿ',
    all: 'ಎಲ್ಲಾ ಅಧಿಸೂಚನೆಗಳು',
    dairyHealth: 'ಹೈನು ಆರೋಗ್ಯ',
    fellowships: 'ಫೆಲೋಶಿಪ್‌ಗಳು',
    subsidies: 'ಸಬ್ಸಿಡಿಗಳು',
    insurance: 'ಬೆಳೆ ವಿಮೆ',
    cowInsurance: 'ಹಸು ಮತ್ತು ಜಾನುವಾರು ವಿಮೆ',
    drought: 'ಬರ/ಪರಿಹಾರ',
    loading: 'ಅಧಿಕೃತ ಅಧಿಸೂಚನೆಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ…',
    empty: 'ಈ ವರ್ಗಕ್ಕೆ ಯಾವುದೇ ಸಕ್ರಿಯ ಅಧಿಸೂಚನೆಗಳಿಲ್ಲ',
    benefit: 'ಅಂದಾಜು ಪ್ರಯೋಜನ',
    opens: 'ಪ್ರಾರಂಭ',
    deadline: 'ಕೊನೆಯ ದಿನಾಂಕ',
    docsReady: 'ದಾಖಲೆಗಳು ಸಿದ್ಧ',
    checklistTitle: 'ಅಗತ್ಯ ದಾಖಲೆಗಳ ಪರಿಶೀಲನಾ ಪಟ್ಟಿ',
    clickCheck: 'ಗುರುತಿಸಲು ಕ್ಲಿಕ್ ಮಾಡಿ',
    ready: 'ಸಿದ್ಧ',
    pending: 'ಬಾಕಿ',
    applyPortal: 'ಪೋರ್ಟಲ್‌ನಲ್ಲಿ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ',
    helpline: 'ಸಹಾಯವಾಣಿ',
    hideDetails: 'ವಿವರಗಳನ್ನು ಮರೆಮಾಡಿ',
    viewDetails: 'ದಾಖಲೆ ಪಟ್ಟಿ ಮತ್ತು ಮಾರ್ಗಸೂಚಿ ನೋಡಿ',
    close: 'ಮುಚ್ಚಿ',
    daysLeft: 'ದಿನಗಳು ಬಾಕಿ',
    opensIn: 'ಪ್ರಾರಂಭ',
    days: 'ದಿನಗಳಲ್ಲಿ',
    footerSuffix: 'ಕೃಷಿ ಅಧಿಕೃತ ಅಧಿಸೂಚನೆಗಳು',
    profileMatch: 'ಪ್ರೊಫೈಲ್ ಹೊಂದಾಣಿಕೆ',
    edit: 'ತಿದ್ದುಪಡಿ',
    setupProfile: 'ಸೇರಿಸಿ',
    profileUnset: 'ಭೂಮಿ ವಿವರ ಸೇರಿಸಿಲ್ಲ',
    fruitsTitle: 'ಹಂತ 0: ನಿಮ್ಮ FRUITS ರೈತ ID (FID) ರಚಿಸಿ',
    fruitsBadge: 'ಆದ್ಯತೆ • ಹಂತ 0',
    fruitsDesc: 'ಕರ್ನಾಟಕದ ಪರಿಹಾರ, ರೈತ ಸಿರಿ ಮತ್ತು PMKSY ಸಬ್ಸಿಡಿ ನೇರ ಜಮೆಗೆ (DBT) ಕಡ್ಡಾಯ. ರೈತ ಸಂಪರ್ಕ ಕೇಂದ್ರ ಅಥವಾ CSC ಯಲ್ಲಿ ನೋಂದಾಯಿಸಿ.',
    fruitsDocsLabel: 'FRUITS FID ಗಾಗಿ ಬೇಕಾದ ದಾಖಲೆಗಳು:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'FRUITS ಪೋರ್ಟಲ್ ತೆರೆಯಿರಿ',
    otherSchemesTitle: 'ಇತರೆ ಯೋಜನೆಗಳು (ನಿಮ್ಮ ಪ್ರೊಫೈಲ್‌ಗೆ ಹೊಂದಿಕೆಯಾಗದವು)',
    whyIneligible: 'ಅರ್ಹತೆ ಇಲ್ಲ',
    ownershipLabels: {
      sole_owner: 'ನೋಂದಾಯಿತ RTC ಮಾಲೀಕರು',
      joint_family: 'ಅವಿಭಕ್ತ ಕುಟುಂಬ RTC',
      lease_tenant: 'ಗುತ್ತಿಗೆ ರೈತ',
      landless: 'ಭೂರಹಿತ',
    },
    categoryLabels: {
      landless: 'ಭೂರಹಿತ',
      marginal: 'ಅತಿ ಸಣ್ಣ',
      small: 'ಸಣ್ಣ ರೈತ',
      semi_medium: 'ಮಧ್ಯಮ-ಸಣ್ಣ',
      medium: 'ಮಧ್ಯಮ',
      large: 'ದೊಡ್ಡ ರೈತ',
    },
  },
  te: {
    title: 'పథకాలు & సహాయక హెచ్చరికలు',
    subtitle: 'పథకాలు, సబ్సిడీలు & సహాయక సమాచారం',
    markAllRead: 'అన్నీ చదివినట్లు గుర్తించు',
    all: 'అన్ని హెచ్చరికలు',
    dairyHealth: 'డెయిరీ ఆరోగ్యం',
    fellowships: 'ఫెలోషిప్‌లు',
    subsidies: 'సబ్సిడీలు',
    insurance: 'పంట బీమా',
    cowInsurance: 'ఆవులు & పశువుల బీమా',
    drought: 'కరువు/సహాయం',
    loading: 'అధికారిక ప్రకటనలు లోడ్ అవుతున్నాయి…',
    empty: 'ఈ విభాగంలో చురుకైన హెచ్చరికలు లేవు',
    benefit: 'అంచనా ప్రయోజనం',
    opens: 'ప్రారంభం',
    deadline: 'చివరి తేదీ',
    docsReady: 'పత్రాలు సిద్ధం',
    checklistTitle: 'అవసరమైన పత్రాల జాబితా',
    clickCheck: 'టిక్ చేయడానికి క్లిక్ చేయండి',
    ready: 'సిద్ధం',
    pending: 'పెండింగ్',
    applyPortal: 'పోర్టల్‌లో దరఖాస్తు చేయండి',
    helpline: 'హెల్ప్‌లైన్',
    hideDetails: 'వివరాలు దాచు',
    viewDetails: 'పత్రాల జాబితా & మార్గదర్శకాలు చూడండి',
    close: 'మూసివేయండి',
    daysLeft: 'రోజులు మిగిలాయి',
    opensIn: 'ప్రారంభం',
    days: 'రోజుల్లో',
    footerSuffix: 'వ్యవసాయ అధికారిక ప్రకటనలు',
    profileMatch: 'ప్రొఫైల్ సరిపోలింది',
    edit: 'మార్చు',
    setupProfile: 'సెట్ చేయండి',
    profileUnset: 'భూమి ప్రొఫైల్ సెట్ కాలేదు',
    fruitsTitle: 'Step 0: Generate Your FRUITS Farmer ID (FID)',
    fruitsBadge: 'PRIORITY • STEP 0',
    fruitsDesc: 'Required for DBT subsidies. Register once at your nearest Raitha Samparka Kendra or CSC.',
    fruitsDocsLabel: 'Required documents:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'Open FRUITS Portal',
    otherSchemesTitle: 'Other Schemes (Outside Your Profile)',
    whyIneligible: 'Not matched',
    ownershipLabels: {
      sole_owner: 'Registered RTC Owner',
      joint_family: 'Joint Family RTC',
      lease_tenant: 'Lease / Tenant',
      landless: 'Landless',
    },
    categoryLabels: {
      landless: 'Landless',
      marginal: 'Marginal',
      small: 'Small',
      semi_medium: 'Semi-Medium',
      medium: 'Medium',
      large: 'Large',
    },
  },
  ta: {
    title: 'திட்டங்கள் & நிவாரண அறிவிப்புகள்',
    subtitle: 'திட்டங்கள், மானியங்கள் & நிவாரணத் தகவல்கள்',
    markAllRead: 'அனைத்தையும் படித்ததாகக் குறி',
    all: 'அனைத்தும்',
    dairyHealth: 'பால்வள ஆரோக்கியம்',
    fellowships: 'உதவித்தொகை',
    subsidies: 'மானியங்கள்',
    insurance: 'பயிர் காப்பீடு',
    cowInsurance: 'பசு & கால்நடை காப்பீடு',
    drought: 'வறட்சி/நிவாரணம்',
    loading: 'அதிகாரப்பூர்வ அறிவிப்புகள் ஏற்றப்படுகின்றன…',
    empty: 'இந்தப் பிரிவில் செயலில் உள்ள அறிவிப்புகள் இல்லை',
    benefit: 'மதிப்பிடப்பட்ட பயன்',
    opens: 'தொடக்கம்',
    deadline: 'கடைசி தேதி',
    docsReady: 'ஆவணங்கள் தயார்',
    checklistTitle: 'தேவையான ஆவணங்கள் பட்டியல்',
    clickCheck: 'குறிக்க கிளிக் செய்யவும்',
    ready: 'தயார்',
    pending: 'நிலுவையில்',
    applyPortal: 'போர்ட்டலில் விண்ணப்பிக்கவும்',
    helpline: 'உதவி எண்',
    hideDetails: 'விவரங்களை மறை',
    viewDetails: 'ஆவணப் பட்டியல் & வழிகாட்டுதல்கள்',
    close: 'மூடு',
    daysLeft: 'நாட்கள் உள்ளன',
    opensIn: 'தொடங்கும்',
    days: 'நாட்களில்',
    footerSuffix: 'வேளாண்மை அதிகாரப்பூர்வ அறிவிப்புகள்',
    profileMatch: 'சுயவிவரப் பொருத்தம்',
    edit: 'திருத்து',
    setupProfile: 'அமை',
    profileUnset: 'நில விவரம் அமைக்கப்படவில்லை',
    fruitsTitle: 'Step 0: Generate Your FRUITS Farmer ID (FID)',
    fruitsBadge: 'PRIORITY • STEP 0',
    fruitsDesc: 'Required for DBT subsidies. Register once at your nearest Raitha Samparka Kendra or CSC.',
    fruitsDocsLabel: 'Required documents:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'Open FRUITS Portal',
    otherSchemesTitle: 'Other Schemes (Outside Your Profile)',
    whyIneligible: 'Not matched',
    ownershipLabels: {
      sole_owner: 'Registered RTC Owner',
      joint_family: 'Joint Family RTC',
      lease_tenant: 'Lease / Tenant',
      landless: 'Landless',
    },
    categoryLabels: {
      landless: 'Landless',
      marginal: 'Marginal',
      small: 'Small',
      semi_medium: 'Semi-Medium',
      medium: 'Medium',
      large: 'Large',
    },
  },
  mr: {
    title: 'योजना व मदत सूचना',
    subtitle: 'योजना, अनुदान आणि मदत अधिसूचना',
    markAllRead: 'सर्व वाचलेले चिन्हांकित करा',
    all: 'सर्व सूचना',
    dairyHealth: 'दुग्ध आरोग्य',
    fellowships: 'फेलोशिप',
    subsidies: 'अनुदान',
    insurance: 'पीक विमा',
    cowInsurance: 'गाय व पशुधन विमा',
    drought: 'दुष्काळ/मदत',
    loading: 'अधिकृत सूचना लोड होत आहेत…',
    empty: 'या श्रेणीसाठी कोणतीही सक्रिय सूचना नाही',
    benefit: 'अंदाजे लाभ',
    opens: 'सुरू',
    deadline: 'अंतिम तारीख',
    docsReady: 'कागदपत्रे तयार',
    checklistTitle: 'आवश्यक कागदपत्रे यादी',
    clickCheck: 'निवडण्यासाठी क्लिक करा',
    ready: 'तयार',
    pending: 'प्रलंबित',
    applyPortal: 'पोर्टलवर अर्ज करा',
    helpline: 'हेल्पलाइन',
    hideDetails: 'तपशील लपवा',
    viewDetails: 'कागदपत्रे यादी व मार्गदर्शक तत्त्वे पहा',
    close: 'बंद करा',
    daysLeft: 'दिवस शिल्लक',
    opensIn: 'सुरू होईल',
    days: 'दिवसांत',
    footerSuffix: 'कृषी अधिकृत सूचना',
    profileMatch: 'प्रोफाइल जुळते',
    edit: 'बदला',
    setupProfile: 'सेट करा',
    profileUnset: 'जमीन प्रोफाइल सेट नाही',
    fruitsTitle: 'Step 0: Generate Your FRUITS Farmer ID (FID)',
    fruitsBadge: 'PRIORITY • STEP 0',
    fruitsDesc: 'Required for DBT subsidies. Register once at your nearest Raitha Samparka Kendra or CSC.',
    fruitsDocsLabel: 'Required documents:',
    fruitsDocs: ['Aadhaar', 'Bhoomi RTC Survey/Hissa No.', 'NPCI-seeded Bank Passbook'],
    fruitsPortal: 'Open FRUITS Portal',
    otherSchemesTitle: 'Other Schemes (Outside Your Profile)',
    whyIneligible: 'Not matched',
    ownershipLabels: {
      sole_owner: 'Registered RTC Owner',
      joint_family: 'Joint Family RTC',
      lease_tenant: 'Lease / Tenant',
      landless: 'Landless',
    },
    categoryLabels: {
      landless: 'Landless',
      marginal: 'Marginal',
      small: 'Small',
      semi_medium: 'Semi-Medium',
      medium: 'Medium',
      large: 'Large',
    },
  },
}

function formatLandDisplay(profile) {
  if (!profile) return '0 Ac'
  if (profile.total_acres != null && Number.isFinite(Number(profile.total_acres))) {
    const total = Number(profile.total_acres)
    if (total <= 0) return '0 Ac'
    return `${Number.isInteger(total) ? total : Number(total.toFixed(2))} Ac`
  }
  const acres = Number(profile.land_acres || 0)
  const guntas = Number(profile.land_guntas || 0)
  if (acres <= 0 && guntas <= 0) return '0 Ac'
  if (guntas > 0) return `${acres} Ac ${guntas} Gn`
  return `${acres} Ac`
}

export default function NotificationDrawer({
  isOpen,
  onClose,
  onUnreadCountChange,
  initialCategory = null,
  farmerId = '',
  farmerProfile,
  profileVersion = 0,
  onEditProfile,
}) {
  const { location } = useLocation()
  const { lang, language } = useI18n()
  const { user, showDemoControls } = useAuth()
  const effectiveFarmerId = farmerId || user?.linked_entity_id || (user?.id != null ? String(user.id) : '') || ''

  const state = location?.state || 'Karnataka'
  const activeLang = lang || language || 'en'
  const shortLang = activeLang.split('-')[0].toLowerCase()
  const labels = useMemo(() => DRAWER_I18N[shortLang] || DRAWER_I18N.en, [shortLang])
  const langParam = activeLang.includes('-') ? activeLang : `${activeLang}-IN`

  const [activeCategory, setActiveCategory] = useState(initialCategory || 'all')
  const [schemes, setSchemes] = useState([])
  const [dairySnfAlert, setDairySnfAlert] = useState(null)
  const [snfDetailsExpanded, setSnfDetailsExpanded] = useState(false)
  const [snfReadVersion, setSnfReadVersion] = useState(0)
  const [loadedProfile, setLoadedProfile] = useState(null)
  const [readIds, setReadIds] = useState({})
  const [loading, setLoading] = useState(false)
  const [expandedId, setExpandedId] = useState(null)
  const [showIneligible, setShowIneligible] = useState(false)
  const [togglingKey, setTogglingKey] = useState(null)
  const [reminderPhone, setReminderPhone] = useState('')
  const [reminderEarTag, setReminderEarTag] = useState('')
  const [sendingReminderCode, setSendingReminderCode] = useState(null)
  const [reminderResult, setReminderResult] = useState(null)

  useEffect(() => {
    if (isOpen && initialCategory) {
      setActiveCategory(initialCategory)
    }
  }, [isOpen, initialCategory])

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    notificationApi.getAll()
      .then(res => {
        if (cancelled) return
        setDairySnfAlert(res?.data?.dairy_snf_alert || null)
      })
      .catch(() => {
        if (!cancelled) setDairySnfAlert(null)
      })
    return () => { cancelled = true }
  }, [isOpen, effectiveFarmerId, profileVersion])

  const handleSendCowInsuranceReminder = async (schemeCode = 'central-pashu-aadhaar-renewal', e = null) => {
    if (e) e.stopPropagation()
    setSendingReminderCode(schemeCode)
    setReminderResult(null)
    try {
      const res = await schemesApi.sendCowInsuranceReminder({
        farmer_id: effectiveFarmerId,
        scheme_code: schemeCode,
        ...(reminderPhone.trim() ? { phone_number: reminderPhone.trim() } : {}),
        ...(reminderEarTag.trim() ? { ear_tag_id: reminderEarTag.trim() } : {}),
      })
      setReminderResult({
        ok: true,
        sms: res.data?.sms_receipt,
        title: res.data?.scheme_title,
      })
    } catch (err) {
      setReminderResult({
        ok: false,
        error: 'Failed to dispatch cow insurance reminder SMS.',
      })
    } finally {
      setSendingReminderCode(null)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    if (isOpen) {
      setLoading(true)
    }

    schemesApi.getEligibleSchemes(
      {
        user_id: effectiveFarmerId,
        state,
        category: activeCategory === 'closed' || activeCategory === 'dairy_health' ? 'all' : activeCategory,
        language: langParam,
      },
      controller.signal
    )
      .then(res => {
        const list = res.data.schemes || []
        setSchemes(list)
        if (res.data.profile) {
          setLoadedProfile({
            exists: Boolean(res.data.profile_found),
            ...res.data.profile,
          })
        }
        setLoading(false)
      })
      .catch(() => {
        setLoading(false)
      })

    return () => controller.abort()
  }, [isOpen, activeCategory, state, activeLang, effectiveFarmerId, profileVersion])

  const effectiveProfile = farmerProfile?.exists ? farmerProfile : (loadedProfile || farmerProfile)

  const snfStreakKey = useMemo(() => {
    if (!dairySnfAlert?.active) return null
    const days = Number(dairySnfAlert.consecutive_low_snf_days ?? 0)
    const pours = Number(dairySnfAlert.consecutive_low_snf_pours ?? 0)
    const avg = dairySnfAlert.streak_avg_snf ?? 'na'
    return `snf_alert_read_${days}_${pours}_${avg}`
  }, [dairySnfAlert])

  const isSnfAlertRead = useMemo(() => {
    if (!snfStreakKey) return true
    try {
      return localStorage.getItem(snfStreakKey) === '1'
    } catch {
      return false
    }
  }, [snfStreakKey, snfReadVersion])

  const isSnfAlertUnread = Boolean(dairySnfAlert?.active && !isSnfAlertRead)

  const handleMarkSnfRead = () => {
    if (!snfStreakKey || isSnfAlertRead) return
    try {
      localStorage.setItem(snfStreakKey, '1')
    } catch {
      // ignore storage quota errors
    }
    setSnfReadVersion(v => v + 1)
  }

  const handleAskSnfVoice = (e) => {
    if (e) e.stopPropagation()
    if (!dairySnfAlert) return
    handleMarkSnfRead()
    const days = Number(dairySnfAlert.consecutive_low_snf_days || 0)
    const pours = Number(dairySnfAlert.consecutive_low_snf_pours || 0)
    const avgSnf = dairySnfAlert.streak_avg_snf != null ? `${dairySnfAlert.streak_avg_snf}%` : 'below 8.5%'
    const yieldText =
      dairySnfAlert.yield_drop_detected && dairySnfAlert.baseline_yield_litres != null && dairySnfAlert.latest_yield_litres != null
        ? ` Milk yield also dropped ${Number(dairySnfAlert.yield_drop_pct || 0).toFixed(1)}% from ${Number(dairySnfAlert.baseline_yield_litres).toFixed(1)} L to ${Number(dairySnfAlert.latest_yield_litres).toFixed(1)} L.`
        : ''
    const missedRs = Number(dairySnfAlert.missed_incentive ?? dairySnfAlert.missed_incentive_rs ?? 0)
    const missedText = missedRs > 0 ? ` Missed Ksheera Dhare incentive is Rs.${missedRs.toFixed(0)}.` : ''
    const supplementNames = (dairySnfAlert.nutrition_plan || [])
      .map(item => item?.nutrient)
      .filter(Boolean)
      .join(', ')
    const prompt =
      `My cow's milk SNF has been low (avg ${avgSnf}) for ${days > 0 ? `${days} continuous days` : `${pours} consecutive pours`}.` +
      `${yieldText}${missedText}` +
      `${supplementNames ? ` Recommend practical health checks and dosage for ${supplementNames}.` : ' What cattle health checks and supplements should I start to recover SNF and milk yield?'}`
    if (onClose) onClose()
    window.setTimeout(() => {
      window.dispatchEvent(new CustomEvent('farmAdvisor:voiceQuery', { detail: { prompt } }))
    }, 0)
  }

  const visibleSchemes = useMemo(() => {
    if (activeCategory === 'dairy_health') return []
    if (activeCategory === 'closed') {
      return schemes.filter(s => Boolean(s.is_expired) || s.status_badge === 'Closed')
    }
    return schemes.filter(s => !s.is_expired && s.status_badge !== 'Closed')
  }, [schemes, activeCategory])

  const eligibleSchemes = useMemo(
    () => visibleSchemes.filter(s => s.is_eligible),
    [visibleSchemes]
  )

  const ineligibleSchemes = useMemo(
    () => visibleSchemes.filter(s => !s.is_eligible),
    [visibleSchemes]
  )

  const allEligibleSchemes = useMemo(
    () => schemes.filter(s => !s.is_expired && s.status_badge !== 'Closed' && s.is_eligible),
    [schemes]
  )

  const unreadCount = useMemo(() => {
    const schemeUnreadPool = activeCategory === 'dairy_health' ? allEligibleSchemes : eligibleSchemes
    return schemeUnreadPool.filter(item => !readIds[item.id]).length + (isSnfAlertUnread ? 1 : 0)
  }, [activeCategory, allEligibleSchemes, eligibleSchemes, readIds, isSnfAlertUnread])

  useEffect(() => {
    if (isOpen && onUnreadCountChange) {
      onUnreadCountChange(unreadCount)
    }
  }, [isOpen, unreadCount, onUnreadCountChange])

  const handleMarkRead = (id) => {
    setReadIds(prev => {
      if (prev[id]) return prev
      return { ...prev, [id]: true }
    })
  }

  const handleMarkAllRead = () => {
    const next = { ...readIds }
    allEligibleSchemes.forEach(item => { next[item.id] = true })
    eligibleSchemes.forEach(item => { next[item.id] = true })
    setReadIds(next)
    handleMarkSnfRead()
    if (onUnreadCountChange) onUnreadCountChange(0)
  }

  const handleToggleDoc = async (schemeId, docName, e) => {
    e.stopPropagation()
    const lockKey = `${schemeId}::${docName}`
    if (togglingKey === lockKey) return
    setTogglingKey(lockKey)

    // Optimistic toggle
    setSchemes(prev =>
      prev.map(item => {
        if (item.id !== schemeId) return item
        const docs = item.required_documents || item.documents_required || []
        const currChecked = item.checked_documents || []
        const exists = currChecked.includes(docName)
        const nextChecked = exists
          ? currChecked.filter(d => d !== docName)
          : [...currChecked, docName]
        const nextReady = docs.filter(d => nextChecked.includes(d)).length
        return {
          ...item,
          checked_documents: nextChecked,
          ready_count: nextReady,
          total_count: docs.length,
        }
      })
    )

    try {
      const res = await schemesApi.toggleChecklist(schemeId, {
        document_name: docName,
        farmer_id: effectiveFarmerId,
      })
      const { checked_documents, ready_count, total_count } = res.data
      setSchemes(prev =>
        prev.map(item =>
          item.id === schemeId
            ? {
                ...item,
                checked_documents: checked_documents || [],
                ready_count,
                total_count,
              }
            : item
        )
      )
    } catch {
      // Revert by refetching on error
      try {
        const res = await schemesApi.getEligibleSchemes({
          user_id: effectiveFarmerId,
          state,
          category: activeCategory,
          language: langParam,
        })
        setSchemes(res.data.schemes || [])
      } catch {
        // ignore secondary failure
      }
    } finally {
      setTogglingKey(null)
    }
  }

  if (!isOpen) return null

  const ownershipCode = String(effectiveProfile?.ownership_type || effectiveProfile?.rtc_ownership_type || 'landless').toLowerCase()
  const ownershipText =
    labels.ownershipLabels?.[ownershipCode] ||
    (ownershipCode === 'joint_holder' ? (labels.ownershipLabels?.joint_family || 'Joint Holder') : null) ||
    (ownershipCode === 'tenant' ? (labels.ownershipLabels?.lease_tenant || 'Tenant') : null) ||
    (ownershipCode === 'sharecropper' ? 'Sharecropper' : null) ||
    ownershipCode
  const categoryCode = String(effectiveProfile?.farmer_category || 'landless')
  const categoryLookup = categoryCode.toLowerCase().replace(/\s+/g, '_')
  const categoryText =
    labels.categoryLabels?.[categoryLookup] ||
    labels.categoryLabels?.[categoryCode] ||
    categoryCode
  const landText = formatLandDisplay(effectiveProfile)
  const hasFruits = Boolean(effectiveProfile?.has_fruits_id || effectiveProfile?.fruits_fid)

  const renderSchemeCard = (item, isIneligibleCard = false) => {
    const isExpanded = expandedId === item.id
    const isRead = !!readIds[item.id]
    const docs = item.required_documents || item.documents_required || []
    const checkedList = item.checked_documents || []
    const completedDocs = item.ready_count ?? docs.filter(d => checkedList.includes(d)).length
    const totalDocs = item.total_count ?? docs.length
    const docPct = totalDocs > 0 ? Math.round((completedDocs / totalDocs) * 100) : 0
    const localizedTitle = shortLang === 'kn' ? (item.title_kannada || item.localized_title) : item.localized_title

    return (
      <div
        key={item.id}
        onClick={() => {
          setExpandedId(isExpanded ? null : item.id)
          if (!isRead && !isIneligibleCard) handleMarkRead(item.id)
        }}
        className={`rounded-2xl border transition-all cursor-pointer p-4 ${
          isIneligibleCard
            ? 'bg-gray-50/80 border-gray-200 opacity-90 hover:border-gray-300'
            : !isRead
            ? 'bg-emerald-50/50 border-emerald-300 ring-1 ring-emerald-200 shadow-xs'
            : 'bg-white border-gray-200 hover:border-gray-300 shadow-xs'
        }`}
      >
        {/* Top tags row */}
        <div className="flex items-center justify-between gap-2 mb-2 flex-wrap">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border uppercase ${
              item.category === 'drought' || item.category === 'relief'
                ? 'bg-rose-100 text-rose-800 border-rose-200'
                : item.category === 'subsidies'
                ? 'bg-amber-100 text-amber-800 border-amber-200'
                : item.category === 'cow_insurance'
                ? 'bg-orange-100 text-orange-900 border-orange-300'
                : item.category === 'insurance'
                ? 'bg-blue-100 text-blue-800 border-blue-200'
                : 'bg-purple-100 text-purple-800 border-purple-200'
            }`}>
              {item.category === 'cow_insurance' ? 'Cow & Livestock Insurance' : item.category}
            </span>

            {item.category === 'cow_insurance' && item.subsidy_percentage && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-900 border border-amber-300">
                {item.subsidy_percentage} Subsidy
              </span>
            )}

            {!isIneligibleCard && (
              <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300">
                <Sparkles className="w-2.5 h-2.5 text-emerald-700" />
                {labels.profileMatch}
              </span>
            )}

            {!isRead && !isIneligibleCard && (
              <span className="w-2 h-2 rounded-full bg-emerald-600" title="Unread" />
            )}
          </div>

          <div className="flex items-center gap-1.5">
            {item.status_badge && (
              <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                item.is_expired || item.status_badge === 'Closed'
                  ? 'bg-gray-100 text-gray-700 border-gray-300'
                  : item.status_badge === 'Closing Soon'
                  ? 'bg-rose-100 text-rose-800 border-rose-200'
                  : item.status_badge === 'Upcoming'
                  ? 'bg-indigo-100 text-indigo-800 border-indigo-200'
                  : 'bg-emerald-100 text-emerald-800 border-emerald-200'
              }`}>
                {item.is_expired ? 'Closed' : item.status_badge}
              </span>
            )}

            <div className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full border ${
              item.is_expired || item.status_badge === 'Closed'
                ? 'text-gray-600 bg-gray-100 border-gray-200'
                : 'text-rose-700 bg-rose-50 border-rose-200'
            }`}>
              <Clock className={`w-3 h-3 ${
                item.is_expired || item.status_badge === 'Closed' ? 'text-gray-500' : 'text-rose-600'
              }`} />
              <span>
                {item.is_expired || item.status_badge === 'Closed'
                  ? (labels.closed || 'Closed')
                  : item.status_badge === 'Upcoming' && item.days_to_start > 0
                  ? `${labels.opensIn} ${item.days_to_start} ${labels.days}`
                  : `${item.days_left} ${labels.daysLeft}`}
              </span>
            </div>
          </div>
        </div>

        {/* Title */}
        <h3 className="font-bold text-gray-900 text-sm leading-snug">
          {item.title}
        </h3>
        {localizedTitle && localizedTitle !== item.title && (
          <p className="text-xs font-semibold text-emerald-900 mt-0.5">
            {localizedTitle}
          </p>
        )}

        {/* Ineligibility reason callout */}
        {isIneligibleCard && item.ineligibility_reason && (
          <div className="mt-2 p-2 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-900 font-medium flex items-start gap-1.5">
            <Lock className="w-3.5 h-3.5 text-amber-700 shrink-0 mt-0.5" />
            <span>{item.ineligibility_reason}</span>
          </div>
        )}

        {/* Description */}
        <p className="text-xs text-gray-600 mt-2 line-clamp-2 leading-relaxed">
          {item.description || item.summary}
        </p>

        {/* Benefit & Dates */}
        <div className="mt-3 bg-gray-50 p-2.5 rounded-xl text-xs space-y-2">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-[10px] font-bold text-gray-400 uppercase block">{labels.benefit}</span>
              <p className="font-bold text-emerald-700">
                {item.estimated_benefit_text || item.benefit_amount || item.benefit}
              </p>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 pt-1.5 border-t border-gray-200/70">
            <div>
              <span className="text-[10px] font-bold text-gray-400 uppercase block">{labels.opens}</span>
              <p className="font-semibold text-gray-700">
                {item.application_start_date || '—'}
              </p>
            </div>
            <div className="text-right">
              <span className="text-[10px] font-bold text-gray-400 uppercase block">{labels.deadline}</span>
              <p className="font-semibold text-gray-700">
                {item.application_end_date || item.deadline}
              </p>
            </div>
          </div>
        </div>

        {/* Required Documents Progress Bar */}
        <div className="mt-3 pt-2.5 border-t border-gray-100">
          <div className="flex items-center justify-between text-[11px] mb-1">
            <span className="font-semibold text-gray-700 flex items-center gap-1">
              <CheckSquare className="w-3.5 h-3.5 text-emerald-600" />
              {labels.docsReady}: {completedDocs}/{totalDocs}
            </span>
            <span className="font-bold text-emerald-700">{docPct}%</span>
          </div>
          <div className="w-full bg-gray-200 h-1.5 rounded-full overflow-hidden">
            <div
              className="bg-emerald-600 h-full rounded-full transition-all duration-300"
              style={{ width: `${docPct}%` }}
            />
          </div>
        </div>

        {item.category === 'cow_insurance' && (
          <div className="mt-2.5 flex items-center justify-between gap-2 pt-2 border-t border-amber-100">
            <span className="text-[11px] font-semibold text-amber-900">
              Renewal Alert · {item.application_end_date || item.deadline}
            </span>
            {showDemoControls && (
              <button
                type="button"
                disabled={sendingReminderCode === (item.scheme_code || 'central-pashu-aadhaar-renewal')}
                onClick={(e) => handleSendCowInsuranceReminder(item.scheme_code || 'central-pashu-aadhaar-renewal', e)}
                className="px-2.5 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-bold disabled:opacity-50"
              >
                {sendingReminderCode === (item.scheme_code || 'central-pashu-aadhaar-renewal')
                  ? (labels.sendingReminder || 'Sending...')
                  : (labels.sendTestReminder || 'Send Test Renewal SMS')}
              </button>
            )}
          </div>
        )}

        {/* EXPANDABLE SECTION */}
        {isExpanded && (
          <div className="mt-4 pt-3 border-t border-gray-200 space-y-3.5" onClick={e => e.stopPropagation()}>
            {/* Checklist */}
            <div className="bg-white rounded-xl border border-gray-200 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <p className="text-xs font-bold text-gray-800">{labels.checklistTitle}:</p>
                <span className="text-[10px] text-gray-400">{labels.clickCheck}</span>
              </div>
              <div className="space-y-1.5">
                {docs.map(docName => {
                  const isChecked = checkedList.includes(docName)
                  return (
                    <div
                      key={docName}
                      onClick={(e) => handleToggleDoc(item.id, docName, e)}
                      className={`flex items-center justify-between p-2 rounded-lg border text-xs transition-colors cursor-pointer ${
                        isChecked
                          ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
                          : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-gray-100'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        {isChecked ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
                        ) : (
                          <Circle className="w-4 h-4 text-gray-300 flex-shrink-0" />
                        )}
                        <span className={`font-semibold ${isChecked ? 'line-through text-emerald-900' : 'text-gray-800'}`}>
                          {docName}
                        </span>
                      </div>
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${
                        isChecked ? 'bg-emerald-200 text-emerald-900' : 'bg-gray-200 text-gray-600'
                      }`}>
                        {isChecked ? labels.ready : labels.pending}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Official Authority & External Action Link */}
            <div className="flex items-center justify-between text-xs pt-1">
              <div className="text-gray-500 text-[11px] truncate max-w-[190px]">
                {item.authority}
              </div>
              {(item.apply_url || item.portal_url) && (
                <a
                  href={item.apply_url || item.portal_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-bold text-emerald-700 hover:text-emerald-800 hover:underline"
                >
                  {labels.applyPortal} <ExternalLink className="w-3.5 h-3.5" />
                </a>
              )}
            </div>

            {item.helpline && (
              <div className="flex items-center gap-1.5 text-xs text-gray-600 bg-gray-50 p-2 rounded-lg">
                <Phone className="w-3.5 h-3.5 text-emerald-700" />
                <span>{labels.helpline}: <strong>{item.helpline}</strong></span>
              </div>
            )}
          </div>
        )}

        {/* Expand toggle hint */}
        <div className="mt-2 text-center">
          <span className="text-[10px] font-semibold text-gray-400 flex items-center justify-center gap-0.5 hover:text-gray-600">
            {isExpanded ? (
              <>{labels.hideDetails} <ChevronUp className="w-3 h-3" /></>
            ) : (
              <>{labels.viewDetails} <ChevronDown className="w-3 h-3" /></>
            )}
          </span>
        </div>
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs transition-opacity">
      <div className="w-full sm:max-w-md bg-white h-full shadow-2xl flex flex-col justify-between overflow-hidden animate-in slide-in-from-right duration-200">
        {/* Header + Profile Summary Bar */}
        <div className="bg-gradient-to-r from-emerald-800 to-green-900 text-white shadow-sm">
          <div className="px-5 py-4 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="relative">
                <Bell className="w-5 h-5 text-emerald-200" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1.5 -right-2 bg-red-500 text-white text-[10px] font-bold px-1.5 py-0.2 rounded-full ring-2 ring-emerald-900 animate-pulse">
                    {unreadCount}
                  </span>
                )}
              </div>
              <div>
                <h2 className="text-sm sm:text-base font-bold leading-tight">{labels.title}</h2>
                <p className="text-[11px] text-emerald-200">{labels.subtitle}</p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              {unreadCount > 0 && (
                <button
                  onClick={handleMarkAllRead}
                  className="text-[11px] bg-white/10 hover:bg-white/20 text-emerald-100 px-2 py-1 rounded-lg transition-colors font-medium"
                >
                  {labels.markAllRead}
                </button>
              )}
              <button
                onClick={onClose}
                className="p-1 rounded-lg hover:bg-white/10 text-white/80 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
          </div>

          {/* Compact Profile Summary Bar */}
          <div className="px-5 py-2 bg-black/20 border-t border-white/10 flex items-center justify-between gap-2 text-[11px]">
            <div className="truncate text-emerald-100 font-medium">
              {effectiveProfile?.exists ? (
                <>
                  <span className="font-bold text-white">{ownershipText}</span>
                  {' • '}
                  <span>{landText} ({categoryText})</span>
                </>
              ) : (
                <span className="text-amber-200 font-semibold">{labels.profileUnset}</span>
              )}
            </div>
            {onEditProfile && (
              <button
                type="button"
                onClick={onEditProfile}
                className="inline-flex items-center gap-1 shrink-0 px-2 py-0.5 rounded-md bg-white/15 hover:bg-white/25 text-white font-bold transition-colors"
              >
                <Edit3 className="w-3 h-3" />
                <span>{effectiveProfile?.exists ? labels.edit : labels.setupProfile}</span>
              </button>
            )}
          </div>
        </div>

        {/* Category Filter Pills */}
        <div className="px-4 py-2.5 bg-gray-50 border-b border-gray-200 flex gap-1.5 overflow-x-auto no-scrollbar">
          {[
            { id: 'all', label: labels.all },
            { id: 'dairy_health', label: labels.dairyHealth || 'Dairy Health' },
            { id: 'cow_insurance', label: labels.cowInsurance || 'Cow & Livestock Insurance' },
            { id: 'fellowships', label: labels.fellowships },
            { id: 'subsidies', label: labels.subsidies },
            { id: 'insurance', label: labels.insurance },
            { id: 'drought', label: labels.drought },
            { id: 'closed', label: labels.closed || 'Closed' },
          ].map(tab => (
            <button
              key={tab.id}
              onClick={() => setActiveCategory(tab.id)}
              className={`flex-shrink-0 px-3 py-1.5 rounded-xl text-xs font-semibold transition-all border ${
                activeCategory === tab.id
                  ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                  : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-100'
              }`}
            >
              {tab.label}
              {tab.id === 'dairy_health' && isSnfAlertUnread && (
                <span className="ml-1.5 inline-block w-1.5 h-1.5 rounded-full bg-rose-500 align-middle" />
              )}
            </button>
          ))}
        </div>

        {/* Notifications Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
          {/* Pinned Cattle SNF & Yield Alert Card (All Alerts & Dairy Health) */}
          {(activeCategory === 'all' || activeCategory === 'dairy_health') && dairySnfAlert?.active && (() => {
            const isCritical = dairySnfAlert.severity === 'critical'
            const days = Number(dairySnfAlert.consecutive_low_snf_days || 0)
            const pours = Number(dairySnfAlert.consecutive_low_snf_pours || 0)
            const avgSnf = dairySnfAlert.streak_avg_snf
            const yieldDrop = Boolean(dairySnfAlert.yield_drop_detected)
            const yieldDropPct = Number(dairySnfAlert.yield_drop_pct || 0)
            const missedRs = Number(dairySnfAlert.missed_incentive ?? dairySnfAlert.missed_incentive_rs ?? 0)
            const healthChecks = Array.isArray(dairySnfAlert.health_checks) ? dairySnfAlert.health_checks : []
            const nutritionPlan = Array.isArray(dairySnfAlert.nutrition_plan) ? dairySnfAlert.nutrition_plan : []

            return (
              <div
                onClick={handleMarkSnfRead}
                className={`rounded-2xl border-2 p-3.5 shadow-xs space-y-2.5 cursor-pointer transition-colors ${
                  isCritical
                    ? 'bg-rose-50 border-rose-300 text-rose-950'
                    : 'bg-amber-50 border-amber-300 text-amber-950'
                }`}
              >
                {/* Header & Action Row */}
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span
                      className={`inline-flex items-center gap-1 text-[10px] font-extrabold px-2 py-0.5 rounded-full uppercase tracking-wider text-white ${
                        isCritical ? 'bg-rose-600' : 'bg-amber-600'
                      }`}
                    >
                      {isCritical ? (
                        <ShieldAlert className="w-3 h-3" />
                      ) : (
                        <AlertTriangle className="w-3 h-3" />
                      )}
                      {isCritical ? 'CRITICAL SNF ALERT' : 'SNF DROP ALERT'}
                    </span>
                    {isSnfAlertUnread && (
                      <span
                        className={`w-2 h-2 rounded-full ${isCritical ? 'bg-rose-600' : 'bg-amber-600'}`}
                        title="Unread"
                      />
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={handleAskSnfVoice}
                    className={`shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold text-white transition-colors ${
                      isCritical
                        ? 'bg-rose-700 hover:bg-rose-800'
                        : 'bg-amber-600 hover:bg-amber-700'
                    }`}
                  >
                    <Volume2 className="w-3 h-3" />
                    <span>Ask Voice</span>
                  </button>
                </div>

                {/* Headline */}
                <p className="text-xs sm:text-[13px] font-bold leading-snug break-words">
                  {dairySnfAlert.headline ||
                    'Milk SNF dropped below 8.5% — check cattle health and improve nutrition.'}
                </p>

                {/* Compact Stat Pills */}
                <div className="flex flex-wrap items-center gap-1.5">
                  {days > 0 && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/90 border border-black/10 text-gray-900">
                      <Droplets className="w-3 h-3 text-rose-600 shrink-0" />
                      <span>{days} Continuous Day{days === 1 ? '' : 's'}</span>
                    </span>
                  )}
                  {pours > 0 && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/90 border border-black/10 text-gray-900">
                      <span>{pours} Consecutive Pour{pours === 1 ? '' : 's'}</span>
                    </span>
                  )}
                  {avgSnf != null && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/90 border border-black/10 text-gray-900">
                      <span>Avg SNF: {Number(avgSnf).toFixed(1)}%</span>
                    </span>
                  )}
                  {yieldDrop && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-rose-100 border border-rose-300 text-rose-900">
                      <TrendingDown className="w-3 h-3 text-rose-700 shrink-0" />
                      <span>Yield -{yieldDropPct.toFixed(1)}%</span>
                    </span>
                  )}
                  {missedRs > 0 && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/90 border border-rose-200 text-rose-800">
                      <span>Missed: ₹{Number.isInteger(missedRs) ? missedRs.toLocaleString('en-IN') : missedRs.toFixed(2)}</span>
                    </span>
                  )}
                </div>

                {/* Collapsible Health Check & Supplement Plan */}
                {(healthChecks.length > 0 || nutritionPlan.length > 0) && (
                  <div className="pt-1 border-t border-black/10">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        handleMarkSnfRead()
                        setSnfDetailsExpanded(prev => !prev)
                      }}
                      className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl bg-white/80 hover:bg-white text-[11px] font-bold text-gray-900 border border-black/10 transition-colors"
                    >
                      <span>View Health Check &amp; Supplement Plan</span>
                      {snfDetailsExpanded ? (
                        <ChevronUp className="w-3.5 h-3.5 text-gray-600" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-gray-600" />
                      )}
                    </button>

                    <div
                      className={`grid transition-all duration-200 ease-in-out ${
                        snfDetailsExpanded ? 'grid-rows-[1fr] opacity-100 mt-2.5' : 'grid-rows-[0fr] opacity-0'
                      }`}
                    >
                      <div className="overflow-hidden space-y-2.5">
                        {healthChecks.length > 0 && (
                          <div className="bg-white/95 border border-black/10 rounded-xl p-2.5 space-y-1.5">
                            <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-gray-900">
                              <Stethoscope className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                              <span>Cattle Health Check</span>
                            </div>
                            <ul className="space-y-1.5">
                              {healthChecks.map((check, idx) => (
                                <li
                                  key={`snf-chk-${idx}`}
                                  className="flex items-start gap-1.5 text-[11px] text-gray-800 leading-snug"
                                >
                                  <ClipboardCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                                  <span>{typeof check === 'string' ? check : check?.title || check?.detail || ''}</span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {nutritionPlan.length > 0 && (
                          <div className="bg-white/95 border border-black/10 rounded-xl p-2.5 space-y-1.5">
                            <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-gray-900">
                              <Sparkles className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                              <span>Nutrients &amp; Supplements Plan</span>
                            </div>
                            <div className="space-y-1.5">
                              {nutritionPlan.map((item, idx) => (
                                <div
                                  key={`snf-nut-${idx}-${item?.nutrient || idx}`}
                                  className="rounded-lg bg-emerald-50/70 border border-emerald-200 px-2.5 py-1.5 text-[11px]"
                                >
                                  <div className="font-extrabold text-emerald-950">
                                    {idx + 1}. {item?.nutrient}
                                  </div>
                                  <div className="text-gray-800 mt-0.5 leading-snug">
                                    {item?.supplements}
                                  </div>
                                  {item?.dosage_hint && (
                                    <div className="inline-flex items-center mt-1 px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-[10px] font-bold text-emerald-800">
                                      {item.dosage_hint}
                                    </div>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )
          })()}

          {activeCategory === 'dairy_health' ? (
            !dairySnfAlert?.active && (
              <div className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-6 text-center space-y-2">
                <CheckCircle2 className="w-8 h-8 text-emerald-600 mx-auto" />
                <p className="text-sm font-bold text-emerald-950">No Active Dairy SNF Alerts</p>
                <p className="text-xs text-emerald-800">
                  Your recent milk pours meet the 8.5% SNF threshold for Ksheera Dhare incentive.
                </p>
              </div>
            )
          ) : (
            <>
              {/* Active Cow & Livestock Insurance Subsidy & Renewal Alert Banner */}
              {(activeCategory === 'cow_insurance' || schemes.some(s => s.category === 'cow_insurance')) && (
            <div className="rounded-2xl border-2 border-orange-300 bg-gradient-to-br from-orange-50 to-amber-50 p-3.5 shadow-xs space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-orange-200 text-orange-950 uppercase tracking-wide">
                  <Bell className="w-3 h-3 text-orange-800" />
                  LIVE LIVESTOCK ALERT
                </span>
                <span className="text-[10px] font-bold text-orange-900">
                  50%–85% Subsidy · 12-Digit Pashu Aadhaar
                </span>
              </div>
              <h3 className="text-xs sm:text-sm font-bold text-gray-900 leading-snug">
                {labels.cowAlertBannerTitle || 'Active Cow Insurance Subsidy & 12-Digit Pashu Aadhaar Renewal Alerts'}
              </h3>
              <p className="text-[11px] text-gray-700 leading-relaxed">
                {labels.cowAlertBannerDesc || '50%-85% NLM & KMF cattle insurance subsidy active for tagged dairy cattle.'}
              </p>
              {showDemoControls && (
                <>
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="tel"
                      placeholder="Phone (+91... optional)"
                      value={reminderPhone}
                      onChange={(e) => setReminderPhone(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg border border-orange-200 bg-white text-[11px]"
                    />
                    <input
                      type="text"
                      placeholder="12-digit Pashu Tag (optional)"
                      value={reminderEarTag}
                      onChange={(e) => setReminderEarTag(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg border border-orange-200 bg-white text-[11px]"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={sendingReminderCode !== null}
                    onClick={() => handleSendCowInsuranceReminder('central-pashu-aadhaar-renewal')}
                    className="w-full py-1.5 px-3 rounded-lg bg-orange-600 hover:bg-orange-700 text-white text-xs font-bold disabled:opacity-50"
                  >
                    {sendingReminderCode ? (labels.sendingReminder || 'Sending Alert...') : (labels.sendTestReminder || 'Send Test Renewal SMS')}
                  </button>
                  {reminderResult && (
                    <div
                      className={`text-[11px] p-2 rounded-lg border ${
                        reminderResult.ok
                          ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                          : 'bg-red-50 border-red-200 text-red-800'
                      }`}
                    >
                      {reminderResult.ok ? (
                        <>
                          <div className="font-bold">
                            SMS {reminderResult.sms?.status} to {reminderResult.sms?.recipient_phone} ({reminderResult.sms?.char_count}/160 chars)
                          </div>
                          <div className="font-mono text-[10px] mt-0.5 break-all">{reminderResult.sms?.message_text}</div>
                        </>
                      ) : (
                        reminderResult.error
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* Pinned Step 0 FRUITS FID Card if has_fruits_id is false */}
          {!hasFruits && (
            <div className="rounded-2xl border-2 border-amber-300 bg-gradient-to-br from-amber-50 to-emerald-50/60 p-4 shadow-xs space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-amber-200 text-amber-950 uppercase tracking-wide">
                  <ShieldAlert className="w-3 h-3 text-amber-800" />
                  {labels.fruitsBadge}
                </span>
                <a
                  href="https://fruits.karnataka.gov.in/"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 hover:underline"
                >
                  {labels.fruitsPortal} <ExternalLink className="w-3 h-3" />
                </a>
              </div>
              <h3 className="text-sm font-bold text-gray-900 leading-snug">
                {labels.fruitsTitle}
              </h3>
              <p className="text-xs text-gray-700 leading-relaxed">
                {labels.fruitsDesc}
              </p>
              <div className="bg-white/90 rounded-xl border border-amber-200/80 p-2.5 space-y-1">
                <p className="text-[10px] font-bold text-gray-500 uppercase">
                  {labels.fruitsDocsLabel}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {labels.fruitsDocs.map(doc => (
                    <span
                      key={doc}
                      className="text-[11px] font-semibold px-2 py-0.5 rounded-lg bg-emerald-50 text-emerald-900 border border-emerald-200"
                    >
                      • {doc}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}

          {loading ? (
            <div className="flex flex-col items-center justify-center h-48 text-gray-400 gap-2">
              <div className="w-6 h-6 border-3 border-emerald-600 border-t-transparent rounded-full animate-spin" />
              <p className="text-xs">{labels.loading}</p>
            </div>
          ) : visibleSchemes.length === 0 ? (
            <div className="text-center py-16 text-gray-400 space-y-2">
              <Bell className="w-8 h-8 text-gray-300 mx-auto" />
              <p className="text-sm font-semibold text-gray-600">{labels.empty}</p>
            </div>
          ) : (
            <>
              {/* Eligible Schemes */}
              {eligibleSchemes.map(item => renderSchemeCard(item, false))}

              {/* Collapsed Ineligible Schemes Section */}
              {ineligibleSchemes.length > 0 && (
                <div className="pt-2 border-t border-gray-200">
                  <button
                    type="button"
                    onClick={() => setShowIneligible(prev => !prev)}
                    className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl bg-gray-100 hover:bg-gray-200/80 text-xs font-bold text-gray-700 transition-colors"
                  >
                    <span className="flex items-center gap-1.5">
                      <Lock className="w-3.5 h-3.5 text-gray-500" />
                      {labels.otherSchemesTitle} ({ineligibleSchemes.length})
                    </span>
                    {showIneligible ? (
                      <ChevronUp className="w-4 h-4 text-gray-500" />
                    ) : (
                      <ChevronDown className="w-4 h-4 text-gray-500" />
                    )}
                  </button>

                  {showIneligible && (
                    <div className="mt-3 space-y-3">
                      {ineligibleSchemes.map(item => renderSchemeCard(item, true))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="p-3 bg-gray-50 border-t border-gray-200 flex items-center justify-between text-xs text-gray-500">
          <span>{state} {labels.footerSuffix}</span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 bg-gray-800 text-white rounded-xl text-xs font-semibold hover:bg-gray-700"
          >
            {labels.close}
          </button>
        </div>
      </div>
    </div>
  )
}
