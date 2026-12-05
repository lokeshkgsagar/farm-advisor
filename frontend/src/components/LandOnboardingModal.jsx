import React, { useState, useEffect, useMemo } from 'react'
import { X, Sprout, ShieldCheck, Check, Landmark, AlertCircle } from 'lucide-react'
import { profileApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocation } from '../context/LocationContext'
import { useAuth } from '../context/AuthContext'

const MODAL_I18N = {
  en: {
    title: 'Farmer RTC & Landholding Profile',
    subtitle: 'Personalize government schemes, subsidies & relief eligibility for your land.',
    ownershipLabel: 'Land Ownership / RTC Status',
    soleOwner: 'Registered RTC Owner',
    soleOwnerDesc: 'Individual patta / Bhoomi RTC in your name',
    jointFamily: 'Joint Family RTC',
    jointFamilyDesc: 'Shared family khata / ancestral RTC',
    leaseTenant: 'Lease / Tenant Farmer',
    leaseTenantDesc: 'Cultivating leased or sharecropped land',
    landless: 'Landless / Agri Laborer',
    landAreaLabel: 'Cultivated Land Area',
    acres: 'Acres',
    guntas: 'Guntas (40 = 1 Ac)',
    computedHectares: 'Computed Area',
    farmerCategory: 'Category',
    fruitsLabel: 'Do you have a FRUITS Farmer ID (FID)?',
    fruitsHint: 'Required for direct DBT in Karnataka schemes (Parihara, Raitha Siri, PMKSY)',
    yes: 'Yes',
    no: 'No',
    socialLabel: 'Social Category',
    general: 'General',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'Save & Match My Schemes',
    saving: 'Saving profile…',
    laterBtn: 'Skip for now',
    errorSave: 'Could not save land profile. Please check backend connection.',
    categories: {
      landless: 'Landless',
      marginal: 'Marginal (< 1 ha)',
      small: 'Small (1–2 ha)',
      semi_medium: 'Semi-Medium (2–4 ha)',
      medium: 'Medium (4–10 ha)',
      large: 'Large (> 10 ha)',
    },
  },
  kn: {
    title: 'ರೈತರ RTC ಮತ್ತು ಭೂಹಿಡುವಳಿ ವಿವರ',
    subtitle: 'ನಿಮ್ಮ ಜಮೀನಿಗೆ ತಕ್ಕಂತೆ ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು, ಸಬ್ಸಿಡಿ ಮತ್ತು ಪರಿಹಾರ ಅರ್ಹತೆಯನ್ನು ಪಡೆಯಿರಿ.',
    ownershipLabel: 'ಜಮೀನು ಮಾಲೀಕತ್ವ / RTC ಸ್ಥಿತಿ',
    soleOwner: 'ನೋಂದಾಯಿತ RTC ಮಾಲೀಕರು',
    soleOwnerDesc: 'ನಿಮ್ಮ ಹೆಸರಿನಲ್ಲಿ ವೈಯಕ್ತಿಕ ಭೂಮಿ ಪಹಣಿ / RTC',
    jointFamily: 'ಅವಿಭಕ್ತ ಕುಟುಂಬ RTC',
    jointFamilyDesc: 'ಕುಟುಂಬದ ಜಂಟಿ ಖಾತೆ / ಪಿತ್ರಾರ್ಜಿತ RTC',
    leaseTenant: 'ಗುತ್ತಿಗೆ / ಗೇಣಿ ರೈತರು',
    leaseTenantDesc: 'ಬಾಡಿಗೆ ಅಥವಾ ಪಾಲುಗಾರಿಕೆ ಜಮೀನಿನಲ್ಲಿ ಬೇಸಾಯ',
    landless: 'ಭೂರಹಿತ ರೈತ / ಕೃಷಿ ಕಾರ್ಮಿಕ',
    landAreaLabel: 'ಸಾಗುವಳಿ ಭೂಮಿ ವಿಸ್ತೀರ್ಣ',
    acres: 'ಎಕರೆ (Acres)',
    guntas: 'ಗುಂಟೆ (40 ಗುಂಟೆ = 1 ಎಕರೆ)',
    computedHectares: 'ಲೆಕ್ಕಾಚಾರದ ವಿಸ್ತೀರ್ಣ',
    farmerCategory: 'ವರ್ಗ',
    fruitsLabel: 'ನಿಮ್ಮ ಬಳಿ FRUITS ರೈತ ID (FID) ಇದೆಯೇ?',
    fruitsHint: 'ಕರ್ನಾಟಕದ ಪರಿಹಾರ, ರೈತ ಸಿರಿ, PMKSY ನೇರ ಹಣ ವರ್ಗಾವಣೆಗೆ (DBT) ಅಗತ್ಯವಿದೆ',
    yes: 'ಹೌದು',
    no: 'ಇಲ್ಲ',
    socialLabel: 'ಸಾಮಾಜಿಕ ವರ್ಗ',
    general: 'ಸಾಮಾನ್ಯ (General)',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'ಉಳಿಸಿ ಮತ್ತು ಯೋಜನೆಗಳನ್ನು ನೋಡಿ',
    saving: 'ಉಳಿಸಲಾಗುತ್ತಿದೆ…',
    laterBtn: 'ನಂತರ ಸೇರಿಸಿ',
    errorSave: 'ವಿವರಗಳನ್ನು ಉಳಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    categories: {
      landless: 'ಭೂರಹಿತ (Landless)',
      marginal: 'ಅತಿ ಸಣ್ಣ (< 1 ha)',
      small: 'ಸಣ್ಣ ರೈತ (1–2 ha)',
      semi_medium: 'ಮಧ್ಯಮ-ಸಣ್ಣ (2–4 ha)',
      medium: 'ಮಧ್ಯಮ (4–10 ha)',
      large: 'ದೊಡ್ಡ ರೈತ (> 10 ha)',
    },
  },
  hi: {
    title: 'किसान RTC और भूमि जोत प्रोफ़ाइल',
    subtitle: 'अपनी भूमि के अनुसार सरकारी योजनाओं, सब्सिडी और राहत की पात्रता जानें।',
    ownershipLabel: 'भूमि स्वामित्व / RTC स्थिति',
    soleOwner: 'पंजीकृत RTC मालिक',
    soleOwnerDesc: 'आपके नाम पर व्यक्तिगत भूमि अभिलेख',
    jointFamily: 'संयुक्त परिवार RTC',
    jointFamilyDesc: 'साझा पारिवारिक खाता / पैतृक भूमि',
    leaseTenant: 'पट्टा / बटाईदार किसान',
    leaseTenantDesc: 'किराए या बटाई पर खेती करने वाले किसान',
    landless: 'भूमिहीन किसान',
    landAreaLabel: 'कृषि भूमि का क्षेत्रफल',
    acres: 'एकड़ (Acres)',
    guntas: 'गुंठा (40 = 1 एकड़)',
    computedHectares: 'गणना क्षेत्रफल',
    farmerCategory: 'श्रेणी',
    fruitsLabel: 'क्या आपके पास FRUITS किसान ID (FID) है?',
    fruitsHint: 'कर्नाटक योजनाओं (परिहार, रैत सिरी, PMKSY) में सीधे DBT के लिए आवश्यक',
    yes: 'हाँ',
    no: 'नहीं',
    socialLabel: 'सामाजिक श्रेणी',
    general: 'सामान्य (General)',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'सहेजें और पात्र योजनाएं देखें',
    saving: 'सहेजा जा रहा है…',
    laterBtn: 'अभी छोड़ें',
    errorSave: 'प्रोफ़ाइल सहेजी नहीं जा सकी। कृपया पुनः प्रयास करें।',
    categories: {
      landless: 'भूमिहीन',
      marginal: 'सीमांत (< 1 ha)',
      small: 'लघु (1–2 ha)',
      semi_medium: 'अर्ध-मध्यम (2–4 ha)',
      medium: 'मध्यम (4–10 ha)',
      large: 'बड़ा (> 10 ha)',
    },
  },
  te: {
    title: 'రైతు RTC & భూమి వివరాల ప్రొఫైల్',
    subtitle: 'మీ భూమి ఆధారంగా ప్రభుత్వ పథకాలు, సబ్సిడీలు & సహాయ అర్హతను చూడండి.',
    ownershipLabel: 'భూ యాజమాన్య / RTC స్థితి',
    soleOwner: 'నమోదిత RTC యజమాని',
    soleOwnerDesc: 'మీ పేరు మీద ఉన్న వ్యక్తిగత భూమి రికార్డు',
    jointFamily: 'ఉమ్మడి కుటుంబ RTC',
    jointFamilyDesc: 'కుటుంబ ఉమ్మడి ఖాతా భూమి',
    leaseTenant: 'కౌలు / అద్దె రైతు',
    leaseTenantDesc: 'కౌలుకు తీసుకుని సాగు చేసే రైతు',
    landless: 'భూమిలేని రైతు',
    landAreaLabel: 'సాగు భూమి విస్తీర్ణం',
    acres: 'ఎకరాలు',
    guntas: 'గుంటలు (40 = 1 ఎకరం)',
    computedHectares: 'లెక్కించిన విస్తీర్ణం',
    farmerCategory: 'వర్గం',
    fruitsLabel: 'మీ వద్ద FRUITS రైతు ID (FID) ఉందా?',
    fruitsHint: 'ప్రభుత్వ DBT ప్రయోజనాలకు అవసరం',
    yes: 'అవును',
    no: 'లేదు',
    socialLabel: 'సామాజిక వర్గం',
    general: 'General',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'సేవ్ చేసి పథకాలు చూడండి',
    saving: 'సేవ్ అవుతోంది…',
    laterBtn: 'తర్వాత',
    errorSave: 'ప్రొఫైల్ సేవ్ చేయడంలో లోపం జరిగింది.',
    categories: {
      landless: 'భూమిలేని',
      marginal: 'అతిచిన్న (< 1 ha)',
      small: 'చిన్న (1–2 ha)',
      semi_medium: 'మధ్యస్థ-చిన్న (2–4 ha)',
      medium: 'మధ్యస్థ (4–10 ha)',
      large: 'పెద్ద (> 10 ha)',
    },
  },
  ta: {
    title: 'விவசாயி RTC & நில உடைமை சுயவிவரம்',
    subtitle: 'உங்கள் நிலத்திற்கு ஏற்ப அரசு திட்டங்கள் மற்றும் மானிய தகுதியை அறியுங்கள்.',
    ownershipLabel: 'நில உரிமை / RTC நிலை',
    soleOwner: 'பதிவுசெய்யப்பட்ட RTC உரிமையாளர்',
    soleOwnerDesc: 'உங்கள் பெயரில் உள்ள தனிப்பட்ட நில ஆவணம்',
    jointFamily: 'கூட்டுக் குடும்ப RTC',
    jointFamilyDesc: 'பகிரப்பட்ட குடும்ப பட்டா / நிலம்',
    leaseTenant: 'குத்தகை / வார விவசாயி',
    leaseTenantDesc: 'குத்தகை நிலத்தில் சாகுபடி செய்பவர்',
    landless: 'நிலமற்ற விவசாயி',
    landAreaLabel: 'சாகுபடி நில அளவு',
    acres: 'ஏக்கர்',
    guntas: 'குண்டா (40 = 1 ஏக்கர்)',
    computedHectares: 'கணக்கிடப்பட்ட பரப்பு',
    farmerCategory: 'பிரிவு',
    fruitsLabel: 'உங்களிடம் FRUITS விவசாயி ID (FID) உள்ளதா?',
    fruitsHint: 'நேரடி வங்கி மானியத்திற்கு (DBT) அவசியம்',
    yes: 'ஆம்',
    no: 'இல்லை',
    socialLabel: 'சமூகப் பிரிவு',
    general: 'General',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'சேமித்து திட்டங்களைப் பார்க்கவும்',
    saving: 'சேமிக்கிறது…',
    laterBtn: 'பிறகு',
    errorSave: 'சுயவிவரத்தை சேமிக்க முடியவில்லை.',
    categories: {
      landless: 'நிலமற்றவர்',
      marginal: 'குறு (< 1 ha)',
      small: 'சிறு (1–2 ha)',
      semi_medium: 'நடுத்தர-சிறு (2–4 ha)',
      medium: 'நடுத்தர (4–10 ha)',
      large: 'பெரிய (> 10 ha)',
    },
  },
  mr: {
    title: 'शेतकरी RTC व जमीन धारणा प्रोफाइल',
    subtitle: 'तुमच्या जमिनीनुसार सरकारी योजना, अनुदान आणि मदत पात्रता तपासा.',
    ownershipLabel: 'जमीन मालकी / RTC स्थिती',
    soleOwner: 'नोंदणीकृत RTC मालक',
    soleOwnerDesc: 'तुमच्या नावावर असलेला वैयक्तिक सातबारा / RTC',
    jointFamily: 'एकत्र कुटुंब RTC',
    jointFamilyDesc: 'सामायिक कौटुंबिक खाते',
    leaseTenant: 'खंडाने / भाडेपट्टी शेतकरी',
    leaseTenantDesc: 'कराराने किंवा वाट्याने शेती करणारे',
    landless: 'भूमिहीन शेतकरी',
    landAreaLabel: 'लागवडीखालील क्षेत्र',
    acres: 'एकर',
    guntas: 'गुंठे (40 = 1 एकर)',
    computedHectares: 'गणना क्षेत्र',
    farmerCategory: 'प्रकार',
    fruitsLabel: 'तुमच्याकडे FRUITS शेतकरी ID (FID) आहे का?',
    fruitsHint: 'थेट DBT लाभासाठी आवश्यक',
    yes: 'होय',
    no: 'नाही',
    socialLabel: 'सामाजिक प्रवर्ग',
    general: 'General',
    sc: 'SC',
    st: 'ST',
    saveBtn: 'जतन करा आणि योजना पहा',
    saving: 'जतन होत आहे…',
    laterBtn: 'नंतर',
    errorSave: 'प्रोफाइल जतन करता आले नाही.',
    categories: {
      landless: 'भूमिहीन',
      marginal: 'अत्यल्प (< 1 ha)',
      small: 'अल्पभूधारक (1–2 ha)',
      semi_medium: 'निम-मध्यम (2–4 ha)',
      medium: 'मध्यम (4–10 ha)',
      large: 'मोठे (> 10 ha)',
    },
  },
}

const ACRE_TO_HECTARE = 0.404686

export function computeHectaresLocal(acres, guntas) {
  const a = Math.max(0, Number(acres) || 0)
  const g = Math.max(0, Number(guntas) || 0)
  return (a + g / 40.0) * ACRE_TO_HECTARE
}

export function classifyFarmerCategoryLocal(ha) {
  if (ha <= 0) return 'landless'
  if (ha < 1.0) return 'marginal'
  if (ha <= 2.0) return 'small'
  if (ha <= 4.0) return 'semi_medium'
  if (ha <= 10.0) return 'medium'
  return 'large'
}

export default function LandOnboardingModal({
  isOpen,
  initialProfile,
  farmerId = '',
  onClose,
  onSaved,
}) {
  const { lang, language } = useI18n()
  const { location } = useLocation()
  const { user } = useAuth()
  const effectiveFarmerId = farmerId || user?.linked_entity_id || (user?.id != null ? String(user.id) : '') || ''
  const shortLang = (lang || language || 'en').split('-')[0].toLowerCase()
  const labels = useMemo(() => MODAL_I18N[shortLang] || MODAL_I18N.en, [shortLang])

  const [ownershipType, setOwnershipType] = useState('sole_owner')
  const [landAcres, setLandAcres] = useState('2')
  const [landGuntas, setLandGuntas] = useState('0')
  const [hasFruitsId, setHasFruitsId] = useState(false)
  const [socialCategory, setSocialCategory] = useState('general')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isOpen) return
    setError('')
    if (initialProfile && initialProfile.exists) {
      setOwnershipType(initialProfile.rtc_ownership_type || 'sole_owner')
      setLandAcres(String(initialProfile.land_acres ?? 0))
      setLandGuntas(String(initialProfile.land_guntas ?? 0))
      setHasFruitsId(Boolean(initialProfile.has_fruits_id))
      setSocialCategory((initialProfile.social_category || 'general').toLowerCase())
    } else {
      setOwnershipType('sole_owner')
      setLandAcres('2')
      setLandGuntas('0')
      setHasFruitsId(false)
      setSocialCategory('general')
    }
  }, [isOpen, initialProfile])

  const computedHa = useMemo(() => {
    if (ownershipType === 'landless') return 0
    return computeHectaresLocal(landAcres, landGuntas)
  }, [ownershipType, landAcres, landGuntas])

  const computedCatKey = useMemo(
    () => classifyFarmerCategoryLocal(computedHa),
    [computedHa]
  )

  if (!isOpen) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const payload = {
        user_id: effectiveFarmerId,
        rtc_ownership_type: ownershipType,
        land_acres: ownershipType === 'landless' ? 0 : Math.max(0, parseFloat(landAcres) || 0),
        land_guntas: ownershipType === 'landless' ? 0 : Math.max(0, parseFloat(landGuntas) || 0),
        has_fruits_id: hasFruitsId,
        social_category: socialCategory,
        state: location?.state || 'Karnataka',
        district: location?.district || undefined,
        location_name: location?.location_name || location?.name || undefined,
      }
      const res = await profileApi.upsertLandProfile(payload)
      const savedProfile = { exists: true, ...(res.data.profile || res.data) }
      if (onSaved) onSaved(savedProfile)
    } catch (err) {
      setError(err?.response?.data?.detail || labels.errorSave)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-emerald-200 overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-5 py-4 bg-gradient-to-r from-emerald-800 to-green-900 text-white flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <div className="p-2 rounded-xl bg-white/15 text-emerald-100 mt-0.5">
              <Sprout className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold leading-snug">{labels.title}</h2>
              <p className="text-xs text-emerald-100/90 mt-0.5 leading-relaxed">
                {labels.subtitle}
              </p>
            </div>
          </div>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg hover:bg-white/15 text-white/80 hover:text-white transition-colors"
              aria-label="Close"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-5 space-y-4 max-h-[82vh] overflow-y-auto">
          {error && (
            <div className="flex items-center gap-2 p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          {/* 1. Ownership selector */}
          <div className="space-y-2">
            <label className="block text-xs font-bold text-gray-800 uppercase tracking-wide">
              {labels.ownershipLabel}
            </label>
            <div className="grid grid-cols-1 gap-2">
              {[
                { id: 'sole_owner', title: labels.soleOwner, desc: labels.soleOwnerDesc },
                { id: 'joint_family', title: labels.jointFamily, desc: labels.jointFamilyDesc },
                { id: 'lease_tenant', title: labels.leaseTenant, desc: labels.leaseTenantDesc },
              ].map((opt) => {
                const selected = ownershipType === opt.id
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setOwnershipType(opt.id)}
                    className={`w-full text-left p-3 rounded-xl border transition-all flex items-center justify-between gap-2 ${
                      selected
                        ? 'bg-emerald-50 border-emerald-500 ring-1 ring-emerald-400 shadow-xs'
                        : 'bg-white border-gray-200 hover:border-emerald-300 hover:bg-gray-50'
                    }`}
                  >
                    <div>
                      <div className={`text-xs font-bold ${selected ? 'text-emerald-950' : 'text-gray-800'}`}>
                        {opt.title}
                      </div>
                      <div className="text-[11px] text-gray-500 mt-0.5">{opt.desc}</div>
                    </div>
                    <div
                      className={`w-5 h-5 rounded-full border flex items-center justify-center shrink-0 ${
                        selected
                          ? 'bg-emerald-600 border-emerald-700 text-white'
                          : 'border-gray-300 bg-white'
                      }`}
                    >
                      {selected && <Check className="w-3 h-3" />}
                    </div>
                  </button>
                )
              })}
            </div>
            <button
              type="button"
              onClick={() => setOwnershipType('landless')}
              className={`w-full py-1.5 px-3 rounded-lg text-[11px] font-semibold border transition-all ${
                ownershipType === 'landless'
                  ? 'bg-amber-50 border-amber-400 text-amber-900'
                  : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-gray-100'
              }`}
            >
              {labels.landless}
            </button>
          </div>

          {/* 2. Land Area (Acres & Guntas) + Live Hectare Badge */}
          <div className="space-y-2">
            <label className="block text-xs font-bold text-gray-800 uppercase tracking-wide">
              {labels.landAreaLabel}
            </label>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <span className="block text-[11px] font-semibold text-gray-600 mb-1">
                  {labels.acres}
                </span>
                <input
                  type="number"
                  min="0"
                  step="any"
                  disabled={ownershipType === 'landless'}
                  value={ownershipType === 'landless' ? '0' : landAcres}
                  onChange={(e) => setLandAcres(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-gray-300 text-sm font-semibold text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500 disabled:bg-gray-100 disabled:text-gray-400"
                />
              </div>
              <div>
                <span className="block text-[11px] font-semibold text-gray-600 mb-1">
                  {labels.guntas}
                </span>
                <input
                  type="number"
                  min="0"
                  max="39.99"
                  step="any"
                  disabled={ownershipType === 'landless'}
                  value={ownershipType === 'landless' ? '0' : landGuntas}
                  onChange={(e) => setLandGuntas(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-gray-300 text-sm font-semibold text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500 disabled:bg-gray-100 disabled:text-gray-400"
                />
              </div>
            </div>

            {/* Live Computed Badge */}
            <div className="flex items-center justify-between px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-xs">
              <div className="flex items-center gap-1.5 text-emerald-900 font-semibold">
                <Landmark className="w-4 h-4 text-emerald-700" />
                <span>
                  {labels.computedHectares}:{' '}
                  <strong className="text-emerald-800">{computedHa.toFixed(2)} ha</strong>
                </span>
              </div>
              <span className="px-2 py-0.5 rounded-full bg-emerald-700 text-white text-[10px] font-bold">
                {labels.categories[computedCatKey] || computedCatKey}
              </span>
            </div>
          </div>

          {/* 3. FRUITS Farmer ID Toggle */}
          <div className="space-y-1.5">
            <label className="block text-xs font-bold text-gray-800">
              {labels.fruitsLabel}
            </label>
            <p className="text-[11px] text-gray-500 leading-snug">{labels.fruitsHint}</p>
            <div className="grid grid-cols-2 gap-2 pt-1">
              {[
                { val: true, label: labels.yes },
                { val: false, label: labels.no },
              ].map((opt) => {
                const active = hasFruitsId === opt.val
                return (
                  <button
                    key={String(opt.val)}
                    type="button"
                    onClick={() => setHasFruitsId(opt.val)}
                    className={`py-2 px-3 rounded-xl text-xs font-bold border transition-all flex items-center justify-center gap-1.5 ${
                      active
                        ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                        : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
                    }`}
                  >
                    <ShieldCheck className={`w-3.5 h-3.5 ${active ? 'text-emerald-200' : 'text-gray-400'}`} />
                    {opt.label}
                  </button>
                )
              })}
            </div>
          </div>

          {/* 4. Social Category */}
          <div className="space-y-1.5">
            <label className="block text-xs font-bold text-gray-800 uppercase tracking-wide">
              {labels.socialLabel}
            </label>
            <div className="grid grid-cols-3 gap-2">
              {[
                { id: 'general', label: labels.general },
                { id: 'sc', label: labels.sc },
                { id: 'st', label: labels.st },
              ].map((opt) => {
                const active = socialCategory === opt.id
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setSocialCategory(opt.id)}
                    className={`py-2 px-2 rounded-xl text-xs font-bold border transition-all ${
                      active
                        ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                        : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
                    }`}
                  >
                    {opt.label}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Actions */}
          <div className="pt-2 flex flex-col sm:flex-row gap-2">
            <button
              type="submit"
              disabled={saving}
              className="flex-1 py-2.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:bg-emerald-400 text-white text-xs font-bold shadow-sm transition-colors"
            >
              {saving ? labels.saving : labels.saveBtn}
            </button>
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="py-2.5 px-4 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs font-semibold transition-colors"
              >
                {labels.laterBtn}
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  )
}
