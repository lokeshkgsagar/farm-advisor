/**
 * Shared Sprint 1 UI formatting, cropping season, and multilingual prompt helpers.
 */

export function formatOrdinal(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '—'
  const rounded = Math.round(num)
  const mod100 = Math.abs(rounded) % 100
  if (mod100 >= 11 && mod100 <= 13) {
    return `${rounded}th`
  }
  const mod10 = Math.abs(rounded) % 10
  if (mod10 === 1) return `${rounded}st`
  if (mod10 === 2) return `${rounded}nd`
  if (mod10 === 3) return `${rounded}rd`
  return `${rounded}th`
}

/**
 * Format an ISO timestamp or date string from Agmarknet sync into a readable date/time label.
 */
export function formatSyncTimestamp(value) {
  if (!value) return ''
  const raw = String(value).trim()
  if (!raw) return ''
  const parsed = new Date(raw)
  if (Number.isNaN(parsed.getTime())) {
    return raw.slice(0, 10)
  }
  const hasTime = raw.includes('T') || raw.includes(':')
  try {
    return new Intl.DateTimeFormat('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      ...(hasTime ? { hour: '2-digit', minute: '2-digit' } : {}),
    }).format(parsed)
  } catch {
    return raw.slice(0, 10)
  }
}

const SEASON_LABELS = {
  en: { kharif: 'Kharif Season', rabi: 'Rabi Season', zaid: 'Zaid Season' },
  kn: { kharif: 'ಮುಂಗಾರು (Kharif) ಹಂಗಾಮು', rabi: 'ಹಿಂಗಾರು (Rabi) ಹಂಗಾಮು', zaid: 'ಬೇಸಿಗೆ (Zaid) ಹಂಗಾಮು' },
  hi: { kharif: 'खरीफ सीजन', rabi: 'रबी सीजन', zaid: 'जायद सीजन' },
}

const LOCALE_MAP = {
  en: 'en-IN',
  kn: 'kn-IN',
  hi: 'hi-IN',
  te: 'te-IN',
  ta: 'ta-IN',
  mr: 'mr-IN',
  ml: 'ml-IN',
  bn: 'bn-IN',
  gu: 'gu-IN',
  pa: 'pa-IN',
}

/**
 * Format dynamic current month/year + active Indian cropping season:
 * - Kharif: Jun–Oct (month index 5–9)
 * - Rabi: Nov–Mar (month index 10–11, 0–2)
 * - Zaid: Apr–May (month index 3–4)
 */
export function getDynamicSeasonHeader(lang = 'en', now = new Date()) {
  const shortLang = String(lang || 'en').split('-')[0].toLowerCase()
  const locale = LOCALE_MAP[shortLang] || 'en-IN'

  let monthYear = ''
  try {
    monthYear = new Intl.DateTimeFormat(locale, {
      month: 'long',
      year: 'numeric',
    }).format(now)
  } catch {
    monthYear = new Intl.DateTimeFormat('en-IN', {
      month: 'long',
      year: 'numeric',
    }).format(now)
  }

  const monthIdx = now.getMonth() // 0 = Jan, 11 = Dec
  const year = now.getFullYear()
  const labels = SEASON_LABELS[shortLang] || SEASON_LABELS.en

  let seasonText = ''
  if (monthIdx >= 5 && monthIdx <= 9) {
    seasonText = `${labels.kharif} ${year}`
  } else if (monthIdx === 3 || monthIdx === 4) {
    seasonText = `${labels.zaid} ${year}`
  } else {
    const startYear = monthIdx >= 10 ? year : year - 1
    const endYearShort = String((startYear + 1) % 100).padStart(2, '0')
    seasonText = `${labels.rabi} ${startYear}–${endYearShort}`
  }

  return `${monthYear} · ${seasonText}`
}

/**
 * Build target-language prompts for "Ask Voice Advisor" quick-trigger buttons.
 * Ensures Kannada text is only emitted when Kannada ('kn') is selected.
 */
export function buildLocalizedVoicePrompt(type, params = {}, lang = 'en') {
  const shortLang = String(lang || 'en').split('-')[0].toLowerCase()

  if (type === 'breed') {
    const breed = params.breedName || 'dairy cattle'
    if (shortLang === 'kn') {
      return `${breed} ಹಸು/ಎಮ್ಮೆ ಸಾಕಣೆ ಬಗ್ಗೆ ಮತ್ತು ರೋಗ ತಡೆಗಟ್ಟುವಿಕೆ ತಿಳಿಸಿ`
    }
    if (shortLang === 'hi') {
      return `${breed} गाय/भैंस पालन और रोग बचाव के बारे में जानकारी दें`
    }
    return `Tell me about ${breed} dairy farming practices, daily care, and disease prevention.`
  }

  if (type === 'feed') {
    const animal = params.animalType || 'Cow'
    const stage = params.stage || 'Lactating'
    if (shortLang === 'kn') {
      return `${animal} ${stage} ಹಂತದ ಮೇವಿನ ವೇಳಾಪಟ್ಟಿ ಮತ್ತು ಖನಿಜ ಮಿಶ್ರಣ ಮಾಹಿತಿ ನೀಡಿ`
    }
    if (shortLang === 'hi') {
      return `${animal} की ${stage} अवस्था के लिए चारे की समय-सारणी और मिनरल मिक्सचर की जानकारी दें`
    }
    return `Give me the feeding schedule, fodder plan, and mineral mixture guidance for ${animal} in the ${stage} stage.`
  }

  if (type === 'sire') {
    const dam = params.damBreed || 'dairy cow'
    const sire = params.recommendedSire || 'recommended sire'
    if (shortLang === 'kn') {
      return `${dam} ಹಸುವಿಗೆ ${sire} ತಳಿಯ ವೀರ್ಯದ ಲಾಭಗಳು ಮತ್ತು ಎಚ್ಚರಿಕೆಗಳನ್ನು ತಿಳಿಸಿ`
    }
    if (shortLang === 'hi') {
      return `${dam} के लिए ${sire} सीमन के लाभ और सावधानियां बताएं`
    }
    return `Explain the milk yield benefits and breeding precautions of using ${sire} semen for ${dam}.`
  }

  if (type === 'crop_profit') {
    const crop = params.cropName || 'this crop'
    if (shortLang === 'kn') {
      return `${crop} ಬೆಳೆಯ ಕೃಷಿ ವೆಚ್ಚ, ನಿರೀಕ್ಷಿತ ಲಾಭ ಮತ್ತು ನೀರಾವರಿ ಪದ್ಧತಿ ತಿಳಿಸಿ`
    }
    if (shortLang === 'hi') {
      return `${crop} की खेती की लागत, अनुमानित मुनाफा और सिंचाई पद्धति बताएं`
    }
    return `Tell me the cultivation cost, expected profit, and best irrigation method for ${crop}.`
  }

  if (type === 'credit_pillar') {
    const title = params.title || 'agricultural credit scheme'
    if (shortLang === 'kn') {
      return `${title} ಬಗ್ಗೆ ಮತ್ತು ಅರ್ಜಿ ಸಲ್ಲಿಸುವ ವಿಧಾನವನ್ನು ನನ್ನ ಭಾಷೆಯಲ್ಲಿ ತಿಳಿಸಿ`
    }
    if (shortLang === 'hi') {
      return `${title} के बारे में और आवेदन करने की प्रक्रिया बताएं`
    }
    return `Explain ${title}, eligibility requirements, and how to apply step by step.`
  }

  if (type === 'disease') {
    const rawQuery = params.recommendedQuery || ''
    const condition = params.condition || 'cattle health issue'
    const hasKannada = /[\u0C80-\u0CFF]/.test(rawQuery)
    if (shortLang === 'kn') {
      return rawQuery || `${condition} ರೋಗದ ಲಕ್ಷಣಗಳು, ತಕ್ಷಣದ ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ ಮತ್ತು ಪಶು ವೈದ್ಯಕೀಯ ಸಲಹೆ ತಿಳಿಸಿ`
    }
    if (rawQuery && !hasKannada) {
      return rawQuery
    }
    if (shortLang === 'hi') {
      return `${condition} के लक्षण, तुरंत प्राथमिक उपचार और पशु चिकित्सा सलाह बताएं।`
    }
    return `Explain ${condition} symptoms in dairy cattle, immediate first aid, and preventive veterinary care.`
  }

  if (type === 'dairy_health') {
    const yieldDays = Number(params.yieldDays || 0)
    const snfDays = Number(params.snfDays || 0)
    const maxDays = Math.max(yieldDays, snfDays, 3)
    const latestSnf = params.latestSnf != null ? Number(params.latestSnf).toFixed(1) : null
    const missedRs = Number(params.missedRs || 0)
    if (shortLang === 'kn') {
      const snfTxt = latestSnf ? ` ಮತ್ತು SNF ${latestSnf}% ಇಳಿದಿದೆ` : ''
      const lossTxt = missedRs > 0 ? ` (₹${missedRs.toFixed(0)} ಕ್ಷೀರ ಧಾರೆ ಪ್ರೋತ್ಸಾಹಧನ ನಷ್ಟವಾಗಿದೆ)` : ''
      return `ನನ್ನ ಹಸುವಿನ ಹಾಲಿನ ಇಳುವರಿ ಸತತ ${maxDays} ದಿನಗಳಿಂದ ಇಳಿಯುತ್ತಿದೆ${snfTxt}${lossTxt}. ಕೆಚ್ಚಲು ಬಾವು (CMT) ಪರೀಕ್ಷೆ, ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ ಮತ್ತು ಖನಿಜ ಮಿಶ್ರಣ ಪೂರಕ ಚಿಕಿತ್ಸೆಯ ಬಗ್ಗೆ ತಿಳಿಸಿ.`
    }
    if (shortLang === 'hi') {
      const snfTxt = latestSnf ? ` और SNF ${latestSnf}% कम हुआ है` : ''
      return `मेरी गाय का दूध लगातार ${maxDays} दिनों से घट रहा है${snfTxt}। सबक्लिनिकल मैस्टाइटिस जांच, बाईपास प्रोटीन और मिनरल मिक्सचर से सुधार का उपाय बताएं।`
    }
    const snfTxt = latestSnf ? ` with latest SNF at ${latestSnf}%` : ''
    const lossTxt = missedRs > 0 ? ` and ₹${missedRs.toFixed(0)} missed Ksheera Dhare incentive` : ''
    return `My dairy cow has a ${maxDays}-day continuous milk drop${snfTxt}${lossTxt}. What immediate mastitis/CMT checks and bypass protein + mineral mixture nutrition plan should I start?`
  }

  return params.fallback || ''
}
