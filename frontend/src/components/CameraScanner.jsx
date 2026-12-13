import React, { useState, useRef, useEffect } from 'react'
import {
  Camera, Upload, Sprout, Bug, FlaskConical, Layers,
  Loader2, X, CheckCircle, AlertTriangle,
  Mic, MicOff, MapPin, ShieldAlert, Droplets, Stethoscope, MessageSquare,
  Volume2, Square, Send, RotateCcw, WifiOff, History, ShieldCheck, ArrowRight
} from 'lucide-react'
import { scanApi, voiceApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import { useOnlineStatus } from './OfflineBanner'
import {
  isMobileOrTouchDevice,
  getAudioFileExtension,
  createAudioMediaRecorder,
  requestMicrophoneStream,
  formatMicError,
} from '../utils/audioCapture'
import { compressImage } from '../utils/compressImage'
import NearbyVerifiedShopsCard from './NearbyVerifiedShopsCard'

const LANG_BCP47 = {
  kn: 'kn-IN',
  hi: 'hi-IN',
  ta: 'ta-IN',
  te: 'te-IN',
  mr: 'mr-IN',
  ml: 'ml-IN',
  bn: 'bn-IN',
  gu: 'gu-IN',
  pa: 'pa-IN',
  en: 'en-IN',
}

const LISTEN_UI_LABELS = {
  kn: { listen: 'ಆಲಿಸಿ', stop: 'ನಿಲ್ಲಿಸಿ', loading: 'ಲೋಡ್…', followupTitle: 'ಈ ಸ್ಕ್ಯಾನ್ ಬಗ್ಗೆ ಪ್ರಶ್ನೆ ಕೇಳಿ', followupPlaceholder: 'ಈ ಬೆಳೆ ಅಥವಾ ಔಷಧಿಯ ಬಗ್ಗೆ ಹೆಚ್ಚಿನ ಪ್ರಶ್ನೆ ಕೇಳಿ…' },
  hi: { listen: 'सुनें', stop: 'रोकें', loading: 'लोड…', followupTitle: 'इस स्कैन के बारे में आगे के सवाल पूछें', followupPlaceholder: 'इस फसल, रोग या दवा के बारे में आगे का सवाल पूछें…' },
  te: { listen: 'వినండి', stop: 'ఆపండి', loading: 'లోడ్…', followupTitle: 'ఈ స్కాన్ గురించి తదుపరి ప్రశ్నలు అడగండి', followupPlaceholder: 'ఈ పంట లేదా మందు గురించి మరింత అడగండి…' },
  ta: { listen: 'கேளுங்கள்', stop: 'நிறுத்து', loading: 'ஏற்றுகிறது…', followupTitle: 'இந்த ஸ்கேன் பற்றி மேலும் கேளுங்கள்', followupPlaceholder: 'இந்த பயிர் அல்லது மருந்து பற்றி மேலும் கேளுங்கள்…' },
  mr: { listen: 'ऐका', stop: 'थांबवा', loading: 'लोड…', followupTitle: 'या स्कॅनबद्दल पुढील प्रश्न विचारा', followupPlaceholder: 'या पिकाबद्दल किंवा औषधाबद्दल पुढील प्रश्न विचारा…' },
  ml: { listen: 'കേൾക്കുക', stop: 'നിർത്തുക', loading: 'ലോഡ്…', followupTitle: 'ഈ സ്കാനിനെക്കുറിച്ച് തുടർ ചോദ്യങ്ങൾ ചോദിക്കുക', followupPlaceholder: 'കൂടുതൽ വിവരങ്ങൾക്കായി ചോദിക്കുക…' },
  bn: { listen: 'শুনুন', stop: 'থামুন', loading: 'লোড…', followupTitle: 'এই স্ক্যান সম্পর্কে পরবর্তী প্রশ্ন জিজ্ঞাসা করুন', followupPlaceholder: 'ফসল বা ডোজ সম্পর্কে প্রশ্ন লিখুন…' },
  gu: { listen: 'સાંભળો', stop: 'રોકો', loading: 'લોડ…', followupTitle: 'આ સ્કેન વિશે વધુ પ્રશ્નો પૂછો', followupPlaceholder: 'પાક અથવા દવાના પ્રમાણ વિશે પૂછો…' },
  pa: { listen: 'ਸੁਣੋ', stop: 'ਰੋਕੋ', loading: 'ਲੋਡ…', followupTitle: 'ਇਸ ਸਕੈਨ ਬਾਰੇ ਅਗਲੇ ਸਵਾਲ ਪੁੱਛੋ', followupPlaceholder: 'ਫ਼ਸਲ ਜਾਂ ਖੁਰਾਕ ਬਾਰੇ ਹੋਰ ਪੁੱਛੋ…' },
  en: { listen: 'Listen', stop: 'Stop', loading: 'Loading…', followupTitle: 'Ask Follow-Up Questions About This Scan', followupPlaceholder: 'Ask about organic options, 1-acre dosage, mixing, or spray timing…' },
}

const FOLLOWUP_CHIPS = {
  kn: [
    'ಸಾವಯವ ಪರ್ಯಾಯ ಯಾವುದು?',
    '1 ಎಕರೆಗೆ ನಿಖರ ಪ್ರಮಾಣ ಎಷ್ಟು?',
    'ಸಿಂಪಡಿಸಲು ಉತ್ತಮ ಸಮಯ ಯಾವಾಗ?',
    'ರಸಗೊಬ್ಬರದೊಂದಿಗೆ ಮಿಶ್ರಣ ಮಾಡಬಹುದೇ?',
  ],
  hi: [
    'जैविक विकल्प क्या है?',
    '1 एकड़ के लिए सही मात्रा कितनी है?',
    'छिड़काव करने का सबसे अच्छा समय?',
    'क्या इसे अन्य खाद या दवा के साथ मिला सकते हैं?',
  ],
  te: [
    'సేంద్రీయ ప్రత్యామ్నాయం ఏమిటి?',
    '1 ఎకరాకు ఖచ్చితమైన మోతాదు ఎంత?',
    'పిచికారీ చేయడానికి ఉత్తమ సమయం?',
    'కలపడం మరియు భద్రతా జాగ్రత్తలు ఏమిటి?',
  ],
  ta: [
    'இயற்கை மாற்று வழி என்ன?',
    '1 ஏக்கருக்கு சரியான அளவு எவ்வளவு?',
    'தெளிக்க சிறந்த நேரம் எது?',
    'பாதுகாப்பு மற்றும் கலவை முறைகள் என்ன?',
  ],
  mr: [
    'सेंद्रिय पर्याय कोणता?',
    '1 एकरसाठी अचूक प्रमाण किती?',
    'फवारणीची सर्वोत्तम वेळ कोणती?',
    'मिसळण्याचे नियम आणि काळजी काय घ्यावी?',
  ],
  en: [
    'Organic alternative?',
    'Exact dosage for 1 acre?',
    'Best time to spray?',
    'Mixing order & safety precautions?',
  ],
}

const SCANNER_SUBTITLES = {
  kn: 'ಸ್ಮಾರ್ಟ್ ಕ್ಯಾಮೆರಾ ಸ್ಕ್ಯಾನರ್',
  hi: 'स्मार्ट फसल व रोग स्कैनर',
  te: 'స్మార్ట్ పంట & వ్యాధి స్కానర్',
  ta: 'ஸ்மார்ட் பயிர் & நோய் ஸ்கேனர்',
  mr: 'स्मार्ट पीक व रोग स्कॅनर',
  ml: 'സ്മാർട്ട് വിള & രോഗ സ്കാനർ',
  bn: 'স্মার্ট ফসল ও রোগ স্ক্যানার',
  gu: 'સ્માર્ટ પાક અને રોગ સ્કેનર',
  pa: 'ਸਮਾਰਟ ਫਸਲ ਅਤੇ ਰੋਗ ਸਕੈਨਰ',
  en: 'AI Crop, Disease, Fertilizer & Soil Scanner',
}

const MODES = [
  {
    id: 1,
    name: 'Crop Info',
    icon: Sprout,
    color: 'green',
    description: 'Identify crop & cultivation guide',
    subtitles: {
      kn: 'ಬೆಳೆ ಮಾಹಿತಿ',
      hi: 'फसल जानकारी',
      te: 'పంట సమాచారం',
      ta: 'பயிர் தகவல்',
      mr: 'पीक माहिती',
      ml: 'വിള വിവരം',
      bn: 'ফসলের তথ্য',
      gu: 'પાક માહિતી',
      pa: 'ਫਸਲ ਜਾਣਕਾਰੀ',
      en: 'Identify crop & guide',
    },
  },
  {
    id: 2,
    name: 'Disease',
    icon: Bug,
    color: 'red',
    description: 'Diagnose disease & treatment',
    subtitles: {
      kn: 'ರೋಗ ಪತ್ತೆ',
      hi: 'रोग पहचान',
      te: 'వ్యాధి నిర్ధారణ',
      ta: 'நோய் கண்டறிதல்',
      mr: 'रोग निदान',
      ml: 'രോഗ നിർണയം',
      bn: 'রোগ নির্ণয়',
      gu: 'રોગ નિદાન',
      pa: 'ਰੋਗ ਪਛਾਣ',
      en: 'Diagnose disease & cure',
    },
  },
  {
    id: 3,
    name: 'Fertilizer',
    icon: FlaskConical,
    color: 'blue',
    description: 'Scan product label for dosage',
    subtitles: {
      kn: 'ರಸಗೊಬ್ಬರ / ಔಷಧಿ',
      hi: 'उर्वरक / कीटनाशक',
      te: 'ఎరువు / పురుగుమందు',
      ta: 'உரம் / பூச்சிக்கொல்லி',
      mr: 'खत / कीटकनाशक',
      ml: 'വളം / കീടനാശിനി',
      bn: 'সার / কীটনাশক',
      gu: 'ખાતર / જંતુનાશક',
      pa: 'ਖਾਦ / ਕੀਟਨਾਸ਼ਕ',
      en: 'Label & dosage scan',
    },
  },
  {
    id: 4,
    name: 'Soil',
    icon: Layers,
    color: 'amber',
    description: 'Soil type & suitable crops',
    subtitles: {
      kn: 'ಮಣ್ಣು ವಿಶ್ಲೇಷಣೆ',
      hi: 'मिट्टी विश्लेषण',
      te: 'నేల విశ్లేషణ',
      ta: 'மண் பரிசோதனை',
      mr: 'माती परीक्षण',
      ml: 'മണ്ണ് പരിശോധന',
      bn: 'মাটি বিশ্লেষণ',
      gu: 'માટી પરીક્ષણ',
      pa: 'ਮਿੱਟੀ ਜਾਂਚ',
      en: 'Soil & crop match',
    },
  },
]

const COLOR_MAP = {
  green: { bg: 'bg-green-50', border: 'border-green-200', text: 'text-green-700', badge: 'bg-green-100 text-green-800', btn: 'bg-green-600 hover:bg-green-700', active: 'ring-green-500 bg-green-600 text-white' },
  red:   { bg: 'bg-red-50',   border: 'border-red-200',   text: 'text-red-700',   badge: 'bg-red-100 text-red-800',     btn: 'bg-red-600 hover:bg-red-700',     active: 'ring-red-500 bg-red-600 text-white' },
  blue:  { bg: 'bg-blue-50',  border: 'border-blue-200',  text: 'text-blue-700',  badge: 'bg-blue-100 text-blue-800',   btn: 'bg-blue-600 hover:bg-blue-700',   active: 'ring-blue-500 bg-blue-600 text-white' },
  amber: { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-700', badge: 'bg-amber-100 text-amber-800', btn: 'bg-amber-600 hover:bg-amber-700', active: 'ring-amber-500 bg-amber-600 text-white' },
}

function formatRangeOrValue(val, unit = '') {
  if (val == null || val === '') return null
  if (typeof val === 'object') {
    if (val.min != null && val.max != null && (val.min !== 0 || val.max !== 0)) {
      return `${val.min}–${val.max}${unit ? ` ${unit}` : ''}`
    }
    if (val.row != null && val.plant != null && (val.row !== 0 || val.plant !== 0)) {
      return `${val.row} × ${val.plant}${unit ? ` ${unit}` : ''}`
    }
    if (val.total != null && val.total !== 0) {
      return `${val.total}${unit ? ` ${unit}` : ''}`
    }
    return null
  }
  if (val === 0) return null
  return `${val}${unit ? ` ${unit}` : ''}`
}

function ListenButton({
  speakKey,
  text,
  ttsLoadingKey,
  ttsPlayingKey,
  onSpeak,
  uiLabels,
  compact = false,
  className = '',
}) {
  if (!text || !text.trim()) return null
  const isLoading = ttsLoadingKey === speakKey
  const isPlaying = ttsPlayingKey === speakKey
  const idleLabel = uiLabels.listen

  return (
    <button
      type="button"
      onClick={() => onSpeak(text, speakKey)}
      title={isPlaying ? uiLabels.stop : idleLabel}
      className={`inline-flex items-center gap-1 rounded-full font-semibold transition-colors shrink-0 ${
        compact ? 'px-2 py-0.5 text-[10px]' : 'px-2.5 py-1 text-[11px] shadow-2xs'
      } ${
        isPlaying
          ? 'bg-red-600 text-white hover:bg-red-700'
          : isLoading
          ? 'bg-emerald-100 text-emerald-700 border border-emerald-200 cursor-wait'
          : 'bg-white text-emerald-700 border border-emerald-200 hover:bg-emerald-50'
      } ${className}`}
    >
      {isLoading ? (
        <Loader2 className={`${compact ? 'w-3 h-3' : 'w-3.5 h-3.5'} animate-spin`} />
      ) : isPlaying ? (
        <Square className={`${compact ? 'w-2.5 h-2.5' : 'w-3 h-3'} fill-current`} />
      ) : (
        <Volume2 className={compact ? 'w-3 h-3' : 'w-3.5 h-3.5'} />
      )}
      <span>
        {isLoading
          ? uiLabels.loading
          : isPlaying
          ? uiLabels.stop
          : compact
          ? uiLabels.listen
          : idleLabel}
      </span>
    </button>
  )
}

function isLowConfidenceOrUnclearScan(data, effectiveMode = null) {
  if (!data || typeof data !== 'object') return false
  if (data.is_blurry_or_unreadable || effectiveMode === 'blurry' || data.detected_mode === 'blurry') return true
  if (data.is_clear_image === false) return true
  if (typeof data.confidence_score === 'number' && data.confidence_score < 0.55) return true
  return false
}

function buildSectionSpeechTexts(data, labels = {}) {
  if (!data || typeof data !== 'object') {
    return { diagnosis: '', solution: '', dosage: '', safety: '', full: '' }
  }
  const joinNonEmpty = (arr) => arr.filter(Boolean).join('. ')
  const withLabel = (label, value) => {
    if (!value) return ''
    return label ? `${label}: ${value}` : String(value)
  }
  const dosage = data.dosage && typeof data.dosage === 'object' ? data.dosage : {}

  const diagnosis = joinNonEmpty([
    data.direct_answer_to_question,
    data.product_name || data.disease_name || data.detected_crop || data.soil_type || data.identified_subject || data.title,
    data.active_ingredient,
    data.symptoms || data.summary,
    data.cause,
    Array.isArray(data.deficiencies) && data.deficiencies.length ? data.deficiencies.join(', ') : '',
  ])

  const solution = joinNonEmpty([
    data.purpose,
    Array.isArray(data.uses) ? data.uses.join('. ') : '',
    Array.isArray(data.organic_treatments) ? data.organic_treatments.join('. ') : '',
    Array.isArray(data.chemical_treatments) ? data.chemical_treatments.join('. ') : '',
    data.recommended_fertilizers,
    Array.isArray(data.cultivation_steps) ? data.cultivation_steps.join('. ') : '',
    Array.isArray(data.amendments_recommended) ? data.amendments_recommended.join('. ') : '',
    !data.uses?.length && !data.organic_treatments?.length && !data.cultivation_steps?.length
      ? (Array.isArray(data.action_steps) && data.action_steps.length ? data.action_steps.join('. ') : (Array.isArray(data.uses_or_symptoms) ? data.uses_or_symptoms.join('. ') : ''))
      : '',
  ])

  const dosageText = joinNonEmpty([
    withLabel(labels.perLitre, dosage.per_litre),
    withLabel(labels.perKnapsack15L, dosage.per_knapsack_15L),
    withLabel(labels.perBarrel200L, dosage.per_barrel_200L || data.dosage_per_barrel),
    withLabel(labels.perAcre, dosage.per_acre || data.dosage_per_acre),
    withLabel(labels.usingMethod, data.using_method || data.dosage_and_method),
    withLabel(labels.application, data.application_method),
    withLabel(labels.sprayFrequency, data.spray_frequency),
    withLabel(labels.irrigation, data.irrigation_method),
    withLabel(labels.harvestTiming, data.harvest_timing),
  ])

  const safetyNotes = Array.isArray(data.safety_cautions) && data.safety_cautions.length
    ? data.safety_cautions
    : (Array.isArray(data.safety_and_weather_notes) ? data.safety_and_weather_notes : [])

  const safety = joinNonEmpty([
    safetyNotes.join('. '),
    Array.isArray(data.side_effects) ? data.side_effects.join('. ') : '',
    data.suitable_weather || data.weather_note,
    data.prevention,
    Array.isArray(data.not_recommended) ? data.not_recommended.join('. ') : '',
  ])

  const full = isLowConfidenceOrUnclearScan(data)
    ? (data.retake_reason || data.retake_photo_message || data.formatted_whatsapp_reply || '')
    : joinNonEmpty([diagnosis, solution, dosageText, safety])

  return { diagnosis, solution, dosage: dosageText, safety, full }
}

function renderInlineFormatting(text) {
  if (!text) return null
  const parts = String(text).split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-gray-900">
          {part.slice(2, -2)}
        </strong>
      )
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>
  })
}

function FormattedMessageText({ text }) {
  if (!text) return null
  const lines = String(text).replace(/\r\n/g, '\n').split('\n')
  const blocks = []
  let paragraphLines = []
  let listItems = []
  let listType = null // 'ul' | 'ol'

  const flushParagraph = () => {
    if (paragraphLines.length > 0) {
      blocks.push({ type: 'p', content: paragraphLines.join('\n') })
      paragraphLines = []
    }
  }

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ type: listType, items: listItems })
      listItems = []
      listType = null
    }
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()
    if (!trimmed) {
      flushParagraph()
      flushList()
      continue
    }

    const headingMatch = trimmed.match(/^#{1,4}\s+(.+)$/)
    if (headingMatch) {
      flushParagraph()
      flushList()
      blocks.push({ type: 'h', content: headingMatch[1] })
      continue
    }

    const bulletMatch = trimmed.match(/^[-*•]\s+(.+)$/)
    if (bulletMatch) {
      flushParagraph()
      if (listType && listType !== 'ul') flushList()
      listType = 'ul'
      listItems.push(bulletMatch[1])
      continue
    }

    const orderedMatch = trimmed.match(/^(\d+)[.)]\s+(.+)$/)
    if (orderedMatch) {
      flushParagraph()
      if (listType && listType !== 'ol') flushList()
      listType = 'ol'
      listItems.push({ num: orderedMatch[1], text: orderedMatch[2] })
      continue
    }

    flushList()
    paragraphLines.push(trimmed)
  }

  flushParagraph()
  flushList()

  return (
    <div className="w-full space-y-3 text-left">
      {blocks.map((block, idx) => {
        if (block.type === 'h') {
          return (
            <h5
              key={idx}
              className="text-[15px] sm:text-base font-bold text-gray-900 leading-snug pt-1"
            >
              {renderInlineFormatting(block.content)}
            </h5>
          )
        }
        if (block.type === 'ul') {
          return (
            <ul key={idx} className="w-full space-y-2.5 pl-1">
              {block.items.map((item, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2.5 text-[15px] sm:text-base text-gray-800 leading-relaxed"
                >
                  <span
                    className="mt-2.5 w-1.5 h-1.5 rounded-full bg-emerald-600 shrink-0"
                    aria-hidden="true"
                  />
                  <span className="flex-1 min-w-0 break-words">
                    {renderInlineFormatting(item)}
                  </span>
                </li>
              ))}
            </ul>
          )
        }
        if (block.type === 'ol') {
          return (
            <ol key={idx} className="w-full space-y-2.5 pl-1">
              {block.items.map((item, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2.5 text-[15px] sm:text-base text-gray-800 leading-relaxed"
                >
                  <span className="font-semibold text-emerald-700 shrink-0">
                    {item.num}.
                  </span>
                  <span className="flex-1 min-w-0 break-words">
                    {renderInlineFormatting(item.text)}
                  </span>
                </li>
              ))}
            </ol>
          )
        }
        return (
          <p
            key={idx}
            className="w-full text-[15px] sm:text-base text-gray-800 leading-relaxed whitespace-pre-line break-words"
          >
            {renderInlineFormatting(block.content)}
          </p>
        )
      })}
    </div>
  )
}

function SectionBlock({
  icon: Icon,
  title,
  accentClass,
  speakKey,
  speakTextValue,
  ttsLoadingKey,
  ttsPlayingKey,
  onSpeak,
  uiLabels,
  shortLang,
  children,
}) {
  return (
    <div className="w-full bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 space-y-3.5 shadow-sm text-left">
      <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-gray-100">
        <div className="flex items-center gap-2 min-w-0">
          <Icon className={`w-4 h-4 shrink-0 ${accentClass}`} />
          <h4 className="text-xs sm:text-[13px] font-bold uppercase tracking-wider text-gray-700 leading-snug">
            {title}
          </h4>
        </div>
        {onSpeak && speakTextValue && (
          <ListenButton
            speakKey={speakKey}
            text={speakTextValue}
            ttsLoadingKey={ttsLoadingKey}
            ttsPlayingKey={ttsPlayingKey}
            onSpeak={onSpeak}
            uiLabels={uiLabels}
            shortLang={shortLang}
            compact
          />
        )}
      </div>
      <div className="w-full space-y-3.5 text-left">{children}</div>
    </div>
  )
}

function Row({ label, value }) {
  if (!value) return null
  return (
    <div className="w-full flex flex-col gap-1 text-left">
      <p className="w-full text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
      <p className="w-full text-[15px] sm:text-base text-gray-800 leading-relaxed whitespace-pre-line break-words">
        {value}
      </p>
    </div>
  )
}

function BulletList({ label, items, badgeClass = 'bg-gray-50 border-gray-200 text-gray-800' }) {
  if (!Array.isArray(items) || items.length === 0) return null
  return (
    <div className="w-full space-y-1.5 text-left">
      {label && (
        <p className="w-full text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
      )}
      <div className={`w-full rounded-lg border p-3.5 text-left ${badgeClass}`}>
        <ul className="w-full space-y-1.5">
          {items.map((item, idx) => (
            <li
              key={idx}
              className="w-full flex items-start gap-2 text-[15px] sm:text-base leading-relaxed text-left"
            >
              <span className="shrink-0" aria-hidden="true">•</span>
              <span className="flex-1 min-w-0 break-words">{item}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

function StructuredScanReport({
  data,
  effectiveMode,
  onReset,
  sectionSpeech,
  ttsLoadingKey,
  ttsPlayingKey,
  onSpeak,
  uiLabels,
  shortLang,
  t,
}) {
  if (isLowConfidenceOrUnclearScan(data, effectiveMode)) {
    return (
      <div className="w-full bg-amber-50 border border-amber-300 rounded-2xl p-4 sm:p-5 space-y-3 text-left">
        <div className="flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1.5 min-w-0 flex-1">
            <h4 className="text-base font-bold text-amber-900">{t('scan_blurry_title', 'Photo Too Blurry or Unclear')}</h4>
            <p className="text-[15px] sm:text-base text-amber-800 leading-relaxed">
              {data.retake_reason || data.retake_photo_message || data.formatted_whatsapp_reply || t('scan_blurry_fallback', 'Please retake a closer, sharper, well-lit photo so the label or crop symptoms can be read accurately.')}
            </p>
          </div>
        </div>
        <button
          onClick={onReset}
          className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-sm font-semibold"
        >
          {t('scan_retake_btn', 'Retake / Upload Clear Photo')}
        </button>
      </div>
    )
  }

  const dosage = data.dosage && typeof data.dosage === 'object'
    ? data.dosage
    : (data.dosage_per_acre || data.dosage_per_barrel
        ? { per_acre: data.dosage_per_acre, per_barrel_200L: data.dosage_per_barrel }
        : null)
  const hasDosage = dosage && (dosage.per_litre || dosage.per_knapsack_15L || dosage.per_barrel_200L || dosage.per_acre)
  const heightText = formatRangeOrValue(data.crop_height_cm, t('scan_unit_cm', 'cm'))
  const spacingText = formatRangeOrValue(data.spacing_cm, t('scan_unit_cm', 'cm'))
  const waterText = formatRangeOrValue(data.water_requirement_mm, t('scan_unit_mm', 'mm'))
  const yieldText = formatRangeOrValue(data.expected_yield_tons_per_ha, t('scan_unit_tha', 't/ha'))

  const charLabels = {
    pH: t('scan_char_ph', 'pH'),
    texture: t('scan_char_texture', 'Texture'),
    organic_matter: t('scan_char_organic_matter', 'Organic Matter'),
    drainage: t('scan_char_drainage', 'Drainage'),
    water_retention: t('scan_char_water_retention', 'Water Retention'),
    colour: t('scan_char_colour', 'Colour'),
  }

  return (
    <div className="w-full space-y-4 text-left">
      {/* Direct Answer to Farmer's Question */}
      {data.direct_answer_to_question && (
        <div className="w-full bg-emerald-600 text-white rounded-2xl p-4 sm:p-5 space-y-2 shadow-sm text-left">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-emerald-100">
            <MessageSquare className="w-4 h-4 shrink-0" />
            {t('scan_direct_answer', 'Answer to Your Question')}
          </div>
          <p className="w-full text-[15px] sm:text-base leading-relaxed whitespace-pre-line break-words">
            {data.direct_answer_to_question}
          </p>
        </div>
      )}

      {/* 1. Diagnosis / Product Identified */}
      <SectionBlock
        icon={Stethoscope}
        title={t('scan_section_diagnosis', 'Diagnosis / Product Identified')}
        accentClass="text-emerald-600"
        speakKey="section-diagnosis"
        speakTextValue={sectionSpeech.diagnosis}
        ttsLoadingKey={ttsLoadingKey}
        ttsPlayingKey={ttsPlayingKey}
        onSpeak={onSpeak}
        uiLabels={uiLabels}
        shortLang={shortLang}
      >
        {data.product_name && <Row label={t('scan_product_name', 'Product Name')} value={data.product_name} />}
        {data.type && <Row label={t('scan_product_type', 'Product Type')} value={data.type} />}
        {data.manufacturer && <Row label={t('scan_manufacturer', 'Manufacturer')} value={data.manufacturer} />}
        {data.active_ingredient && <Row label={t('scan_active_npk', 'Active / NPK')} value={data.active_ingredient} />}

        {data.detected_crop && <Row label={t('scan_crop', 'Crop')} value={data.detected_crop} />}
        {data.disease_name && <Row label={t('scan_disease_pest', 'Disease / Pest')} value={data.disease_name} />}
        {data.severity && <Row label={t('scan_severity', 'Severity')} value={data.severity} />}
        {Array.isArray(data.affected_parts) && data.affected_parts.length > 0 && (
          <Row label={t('scan_affected_parts', 'Affected Parts')} value={data.affected_parts.join(', ')} />
        )}
        {data.symptoms && <Row label={t('scan_symptoms', 'Symptoms')} value={data.symptoms} />}
        {data.summary && data.summary !== data.symptoms && data.summary !== data.purpose && (
          <Row label={t('scan_overview', 'Overview')} value={data.summary} />
        )}
        {data.cause && <Row label={t('scan_cause_weather', 'Cause (Weather)')} value={data.cause} />}

        {data.lifespan && <Row label={t('scan_lifespan', 'Lifespan')} value={data.lifespan} />}
        {Array.isArray(data.suitable_soil) && data.suitable_soil.length > 0 && (
          <Row label={t('scan_suitable_soil', 'Suitable Soil')} value={data.suitable_soil.join(', ')} />
        )}
        {yieldText && <Row label={t('scan_expected_yield', 'Expected Yield')} value={yieldText} />}
        {data.msp_rs_per_quintal > 0 && (
          <Row label={t('scan_msp', 'MSP')} value={`₹${Number(data.msp_rs_per_quintal).toLocaleString('en-IN')}/${t('scan_unit_quintal', 'quintal')}`} />
        )}

        {data.soil_type && <Row label={t('scan_soil_type', 'Soil Type')} value={data.soil_type} />}
        {data.characteristics && typeof data.characteristics === 'object' && Object.values(data.characteristics).some(Boolean) && (
          <div className="w-full space-y-1.5 text-left">
            <p className="w-full text-xs font-semibold uppercase tracking-wide text-gray-500">{t('scan_characteristics', 'Characteristics')}</p>
            <div className="w-full rounded-lg border border-amber-200 bg-amber-50/70 p-3.5 space-y-3 text-left">
              {Object.entries(data.characteristics).map(([k, v]) => v ? (
                <div key={k} className="w-full flex flex-col gap-0.5 text-left">
                  <p className="w-full text-xs font-semibold uppercase tracking-wide text-amber-700 capitalize">{charLabels[k] || k.replace(/_/g, ' ')}</p>
                  <p className="w-full text-[15px] sm:text-base font-medium text-amber-900 leading-relaxed break-words">{v}</p>
                </div>
              ) : null)}
            </div>
          </div>
        )}
        <BulletList label={t('scan_deficiencies', 'Deficiencies')} items={data.deficiencies} badgeClass="bg-amber-50 border-amber-200 text-amber-900" />
      </SectionBlock>

      {/* 2. Uses & Solution */}
      <SectionBlock
        icon={Sprout}
        title={t('scan_section_solution', 'Uses & Solution')}
        accentClass="text-blue-600"
        speakKey="section-solution"
        speakTextValue={sectionSpeech.solution}
        ttsLoadingKey={ttsLoadingKey}
        ttsPlayingKey={ttsPlayingKey}
        onSpeak={onSpeak}
        uiLabels={uiLabels}
        shortLang={shortLang}
      >
        {data.purpose && <Row label={t('scan_uses_purpose', 'Uses / Purpose')} value={data.purpose} />}
        <BulletList label={t('scan_target_uses', 'Target Uses')} items={data.uses} badgeClass="bg-blue-50 border-blue-200 text-blue-900" />
        {Array.isArray(data.crops_suitable) && data.crops_suitable.length > 0 && (
          <Row label={t('scan_suitable_crops', 'Suitable Crops')} value={data.crops_suitable.join(', ')} />
        )}
        <BulletList label={t('scan_organic_treatments', 'Organic Treatments')} items={data.organic_treatments} badgeClass="bg-green-50 border-green-200 text-green-800" />
        <BulletList label={t('scan_chemical_treatments', 'Chemical Treatments')} items={data.chemical_treatments} badgeClass="bg-blue-50 border-blue-200 text-blue-800" />
        {data.recommended_fertilizers && <Row label={t('scan_nutrition_support', 'Nutrition Support')} value={data.recommended_fertilizers} />}
        <BulletList label={t('scan_cultivation_steps', 'Cultivation Steps')} items={data.cultivation_steps} badgeClass="bg-green-50 border-green-200 text-green-800" />
        <BulletList label={t('scan_soil_amendments', 'Soil Amendments')} items={data.amendments_recommended} badgeClass="bg-amber-50 border-amber-200 text-amber-900" />
        {Array.isArray(data.ranked_suitable_crops) && data.ranked_suitable_crops.length > 0 && (
          <div className="w-full space-y-1.5 text-left">
            <p className="w-full text-xs font-semibold uppercase tracking-wide text-gray-500">{t('scan_recommended_crops', 'Recommended Crops')}</p>
            <div className="w-full rounded-lg border border-green-200 bg-green-50/70 p-3.5 space-y-3 text-left">
              {data.ranked_suitable_crops.map((c, idx) => (
                <div key={idx} className="w-full flex flex-col gap-0.5 text-left">
                  <p className="w-full text-[15px] sm:text-base font-semibold text-gray-900 leading-snug break-words">
                    {c.rank || idx + 1}. {c.crop}
                  </p>
                  {c.reason && (
                    <p className="w-full text-[15px] sm:text-base text-gray-700 leading-relaxed break-words">
                      {c.reason}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
        {data.current_weather_context && <Row label={t('scan_weather_context', 'Weather Context')} value={data.current_weather_context} />}
      </SectionBlock>

      {/* 3. Dosage & Method */}
      <SectionBlock
        icon={Droplets}
        title={t('scan_section_dosage', 'Dosage & Method')}
        accentClass="text-sky-600"
        speakKey="section-dosage"
        speakTextValue={sectionSpeech.dosage}
        ttsLoadingKey={ttsLoadingKey}
        ttsPlayingKey={ttsPlayingKey}
        onSpeak={onSpeak}
        uiLabels={uiLabels}
        shortLang={shortLang}
      >
        {hasDosage && (
          <div className="w-full rounded-lg border border-blue-200 bg-blue-50/70 p-3.5 space-y-3 text-left">
            {dosage.per_litre && <Row label={t('scan_per_litre', 'Per Litre')} value={dosage.per_litre} />}
            {dosage.per_knapsack_15L && <Row label={t('scan_per_knapsack_15L', 'Per 15L Knapsack')} value={dosage.per_knapsack_15L} />}
            {dosage.per_barrel_200L && <Row label={t('scan_per_barrel_200L', 'Per 200L Barrel')} value={dosage.per_barrel_200L} />}
            {dosage.per_acre && <Row label={t('scan_per_acre', 'Per Acre')} value={dosage.per_acre} />}
          </div>
        )}
        {data.using_method && <Row label={t('scan_using_method', 'Using Method')} value={data.using_method} />}
        {data.dosage_and_method && data.dosage_and_method !== data.using_method && data.dosage_and_method !== data.spray_frequency && (
          <Row label={t('scan_schedule_rate', 'Schedule / Rate')} value={data.dosage_and_method} />
        )}
        {data.application_method && <Row label={t('scan_application', 'Application')} value={data.application_method} />}
        {data.spray_frequency && <Row label={t('scan_spray_frequency', 'Spray Frequency')} value={data.spray_frequency} />}
        {Array.isArray(data.recommended_pesticides) && data.recommended_pesticides.length > 0 && (
          <Row label={t('scan_recommended', 'Recommended')} value={data.recommended_pesticides.join(', ')} />
        )}
        {data.suitable_weather && <Row label={t('scan_spray_weather', 'Spray Weather')} value={data.suitable_weather} />}
        {heightText && <Row label={t('scan_crop_height', 'Crop Height')} value={heightText} />}
        {spacingText && <Row label={t('scan_spacing', 'Spacing')} value={spacingText} />}
        {waterText && <Row label={t('scan_water_need', 'Water Need')} value={waterText} />}
        {data.irrigation_method && <Row label={t('scan_irrigation', 'Irrigation')} value={data.irrigation_method} />}
        {data.harvest_timing && <Row label={t('scan_harvest_timing', 'Harvest Timing')} value={data.harvest_timing} />}
      </SectionBlock>

      {/* 4. Safety Cautions & Weather Advice */}
      <SectionBlock
        icon={ShieldAlert}
        title={t('scan_section_safety', 'Safety Cautions & Weather Advice')}
        accentClass="text-red-600"
        speakKey="section-safety"
        speakTextValue={sectionSpeech.safety}
        ttsLoadingKey={ttsLoadingKey}
        ttsPlayingKey={ttsPlayingKey}
        onSpeak={onSpeak}
        uiLabels={uiLabels}
        shortLang={shortLang}
      >
        <BulletList label={t('scan_precautions_phi', 'Precautions & PHI')} items={data.safety_cautions} badgeClass="bg-red-50 border-red-200 text-red-800" />
        <BulletList label={t('scan_side_effects', 'Side Effects / Risks')} items={data.side_effects} badgeClass="bg-amber-50 border-amber-200 text-amber-900" />
        {data.weather_note && data.weather_note !== data.cause && (
          <Row label={t('scan_weather_advice', 'Weather Advice')} value={data.weather_note} />
        )}
        {data.mfr_date_check && <Row label={t('scan_expiry_check', 'Expiry Check')} value={data.mfr_date_check} />}
        {data.prevention && <Row label={t('scan_prevention', 'Prevention')} value={data.prevention} />}
        <BulletList label={t('scan_not_recommended', 'Not Recommended')} items={data.not_recommended} badgeClass="bg-red-50 border-red-200 text-red-800" />
      </SectionBlock>
    </div>
  )
}

function VoiceStatusBanner({ isListening, isTranscribing, errorMessage, onDismissError }) {
  if (!isListening && !isTranscribing && !errorMessage) return null
  return (
    <div className="space-y-1">
      {isListening && (
        <div className="flex items-center gap-1.5 text-xs font-medium text-red-600 px-1">
          <span className="inline-block w-2 h-2 rounded-full bg-red-500 animate-ping" />
          <span>Listening... Tap to stop</span>
        </div>
      )}
      {isTranscribing && (
        <div className="flex items-center gap-1.5 text-xs font-medium text-emerald-700 px-1">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          <span>Transcribing audio…</span>
        </div>
      )}
      {errorMessage && (
        <div className="bg-red-50 border border-red-200 rounded-xl px-2.5 py-1.5 text-xs text-red-700 flex items-start justify-between gap-2">
          <div className="flex items-start gap-1.5 min-w-0">
            <AlertTriangle className="w-3.5 h-3.5 text-red-600 shrink-0 mt-0.5" />
            <span className="break-words">{errorMessage}</span>
          </div>
          <button
            type="button"
            onClick={onDismissError}
            className="text-red-500 hover:text-red-700 font-bold shrink-0 px-1"
            aria-label="Dismiss microphone error"
          >
            ×
          </button>
        </div>
      )}
    </div>
  )
}

const RECENT_SCANS_STORAGE_KEY = 'farmAdvisor_recent_scans_v1'
const MAX_RECENT_SCANS = 5

function readRecentScans() {
  try {
    if (typeof window === 'undefined') return []
    const raw = localStorage.getItem(RECENT_SCANS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveRecentScanToStorage(scanResponse, targetLang = 'en') {
  try {
    if (typeof window === 'undefined' || !scanResponse || typeof scanResponse !== 'object') return []
    const scanObj = scanResponse.analysis || scanResponse.result || {}
    if (isLowConfidenceOrUnclearScan(scanObj, scanResponse.mode)) {
      return readRecentScans()
    }
    const entry = {
      id: `scan-${Date.now()}`,
      scannedAt: new Date().toISOString(),
      language: targetLang,
      mode: scanResponse.mode || 'crop',
      modeName: scanObj.mode_name || scanResponse.mode || 'Scan',
      subject:
        scanObj.identified_subject ||
        scanObj.product_name ||
        scanObj.disease_name ||
        scanObj.detected_crop ||
        scanObj.soil_type ||
        scanObj.title ||
        'Saved Scan',
      summary: scanObj.summary || '',
      payload: scanResponse,
    }
    const prev = readRecentScans().filter((item) => item && item.payload)
    const next = [entry, ...prev].slice(0, MAX_RECENT_SCANS)
    localStorage.setItem(RECENT_SCANS_STORAGE_KEY, JSON.stringify(next))
    return next
  } catch {
    return readRecentScans()
  }
}

export default function CameraScanner({ onConsultAgronomist = null, onBrowseShopOffers = null }) {
  const { lang, t } = useI18n()
  const { location } = useLocationContext()
  const isOnline = useOnlineStatus()

  const [mode, setMode] = useState(1)
  const [imageFile, setImageFile] = useState(null)
  const [imagePreview, setImagePreview] = useState(null)
  const [question, setQuestion] = useState('')
  const [listeningTarget, setListeningTarget] = useState(null) // null | 'question' | 'followup'
  const [transcribingTarget, setTranscribingTarget] = useState(null) // null | 'question' | 'followup'
  const [micError, setMicError] = useState(null) // { target, message } | null
  const [scanning, setScanning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [recentScans, setRecentScans] = useState(() => readRecentScans())

  // TTS read-aloud state
  const [ttsLoadingKey, setTtsLoadingKey] = useState(null)
  const [ttsPlayingKey, setTtsPlayingKey] = useState(null)
  const [ttsError, setTtsError] = useState(null)

  // Follow-up conversation state
  const [followUpMessages, setFollowUpMessages] = useState([])
  const [followUpInput, setFollowUpInput] = useState('')
  const [followUpLoading, setFollowUpLoading] = useState(false)

  const fileInputRef = useRef(null)
  const cameraInputRef = useRef(null)
  const speechRecRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const chunksRef = useRef([])
  const liveTranscriptRef = useRef('')
  const prefixTextRef = useRef('')
  const activeMicTargetRef = useRef(null)
  const recordingActiveStartTimeRef = useRef(0)
  const stopDelayTimerRef = useRef(null)
  const handledByPointerRef = useRef(false)
  const wasRecordingOnDownRef = useRef(false)
  const audioRef = useRef(null)
  const audioUrlRef = useRef(null)
  const audioCacheRef = useRef(new Map())
  const ttsRequestIdRef = useRef(0)
  const followUpBottomRef = useRef(null)

  const shortLang = (lang || 'en').split('-')[0].toLowerCase()
  const bcpLang = LANG_BCP47[shortLang] || 'en-IN'
  const uiLabels = LISTEN_UI_LABELS[shortLang] || LISTEN_UI_LABELS.en
  const quickChips = FOLLOWUP_CHIPS[shortLang] || FOLLOWUP_CHIPS.en

  const clearAudioCache = () => {
    for (const entry of audioCacheRef.current.values()) {
      if (entry?.url) {
        try {
          URL.revokeObjectURL(entry.url)
        } catch {
          // ignore
        }
      }
    }
    audioCacheRef.current.clear()
  }

  const isUrlCached = (url) => {
    for (const entry of audioCacheRef.current.values()) {
      if (entry?.url === url) return true
    }
    return false
  }

  const stopAudio = () => {
    ttsRequestIdRef.current += 1
    if (audioRef.current) {
      try {
        audioRef.current.pause()
        audioRef.current.currentTime = 0
      } catch {
        // ignore
      }
      audioRef.current = null
    }
    if (audioUrlRef.current && !isUrlCached(audioUrlRef.current)) {
      URL.revokeObjectURL(audioUrlRef.current)
    }
    audioUrlRef.current = null
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      window.speechSynthesis.cancel()
    }
    setTtsLoadingKey(null)
    setTtsPlayingKey(null)
  }

  useEffect(() => {
    return () => {
      stopAudio()
      clearAudioCache()
      if (stopDelayTimerRef.current) {
        clearTimeout(stopDelayTimerRef.current)
        stopDelayTimerRef.current = null
      }
      activeMicTargetRef.current = null
      try {
        speechRecRef.current?.stop()
      } catch {
        // ignore
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        try {
          mediaRecorderRef.current.stop()
        } catch {
          // ignore
        }
      }
    }
  }, [])

  useEffect(() => {
    if (followUpMessages.length > 0 || followUpLoading) {
      followUpBottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [followUpMessages, followUpLoading])

  const speakWithBrowserFallback = (text, key, reqId = null) => {
    if (typeof window === 'undefined' || !window.speechSynthesis) return false
    if (reqId != null && ttsRequestIdRef.current !== reqId) return false
    const cleanText = (text || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
    if (!cleanText) return false

    const voices = window.speechSynthesis.getVoices()
    const matchingVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(shortLang))

    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(cleanText)
    utter.lang = bcpLang
    if (matchingVoice) utter.voice = matchingVoice
    utter.rate = 0.94
    utter.onend = () => {
      if (reqId == null || ttsRequestIdRef.current === reqId) {
        setTtsPlayingKey((curr) => (curr === key ? null : curr))
      }
    }
    utter.onerror = () => {
      if (reqId == null || ttsRequestIdRef.current === reqId) {
        setTtsPlayingKey((curr) => (curr === key ? null : curr))
      }
    }
    setTtsPlayingKey(key)
    window.speechSynthesis.speak(utter)
    return true
  }

  const playCachedAudioEntry = async (entry, text, key, reqId, cacheKey) => {
    if (!entry?.url || !entry?.blob || entry.blob.size < 2048) {
      return false
    }
    if (ttsRequestIdRef.current !== reqId) return true
    const audio = new Audio(entry.url)
    audioRef.current = audio
    audioUrlRef.current = entry.url
    audio.onended = () => {
      if (ttsRequestIdRef.current === reqId) {
        stopAudio()
      }
    }
    audio.onerror = (ev) => {
      console.error('[CameraScanner TTS] HTMLAudioElement error:', ev)
      if (ttsRequestIdRef.current !== reqId) return
      audioCacheRef.current.delete(cacheKey)
      stopAudio()
      const spoke = speakWithBrowserFallback(text, key, ttsRequestIdRef.current)
      if (!spoke) setTtsError('Audio playback failed in this browser.')
    }
    setTtsLoadingKey(null)
    setTtsPlayingKey(key)
    try {
      await audio.play()
      if (ttsRequestIdRef.current !== reqId) {
        try {
          audio.pause()
          audio.currentTime = 0
        } catch {
          // ignore
        }
      }
      return true
    } catch (playErr) {
      console.error('[CameraScanner TTS] Audio playback rejected:', playErr)
      if (ttsRequestIdRef.current === reqId) {
        audioCacheRef.current.delete(cacheKey)
        audioRef.current = null
        audioUrlRef.current = null
        setTtsPlayingKey(null)
      }
      return false
    }
  }

  const handleSpeak = async (text, key) => {
    const cleanedForTts = (text || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
    if (!cleanedForTts) return
    if (ttsPlayingKey === key) {
      stopAudio()
      return
    }
    stopAudio()
    const reqId = ++ttsRequestIdRef.current
    setTtsError(null)

    const cacheKey = `${key}:${bcpLang}:${cleanedForTts}`
    const cachedEntry = audioCacheRef.current.get(cacheKey)
    if (cachedEntry && cachedEntry.blob?.size >= 2048) {
      const played = await playCachedAudioEntry(cachedEntry, cleanedForTts, key, reqId, cacheKey)
      if (played || ttsRequestIdRef.current !== reqId) return
      const spoke = speakWithBrowserFallback(cleanedForTts, key, reqId)
      if (!spoke) {
        setTtsError('Audio readout unavailable for this language right now.')
      }
      return
    }

    setTtsLoadingKey(key)
    let fallbackNeeded = false

    try {
      const res = await voiceApi.tts(cleanedForTts, bcpLang)
      if (ttsRequestIdRef.current !== reqId) return

      const audioB64 = res?.data?.audio_base64
      const audioMime = res?.data?.audio_mime || 'audio/mpeg'
      if (!audioB64) {
        console.error('[CameraScanner TTS] /api/voice/tts returned empty audio_base64:', res?.data)
        fallbackNeeded = true
      } else {
        const binary = atob(audioB64)
        const bytes = new Uint8Array(binary.length)
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
        if (bytes.length < 2048) {
          console.error('[CameraScanner TTS] /api/voice/tts returned audio < 2048 bytes:', bytes.length)
          fallbackNeeded = true
        } else {
          const blob = new Blob([bytes], { type: audioMime })
          const url = URL.createObjectURL(blob)
          const entry = { blob, url, mime: audioMime }
          audioCacheRef.current.set(cacheKey, entry)
          const played = await playCachedAudioEntry(entry, cleanedForTts, key, reqId, cacheKey)
          if (!played && ttsRequestIdRef.current === reqId) {
            fallbackNeeded = true
          }
        }
      }
    } catch (err) {
      console.error('[CameraScanner TTS] /api/voice/tts request failed:', err)
      if (ttsRequestIdRef.current === reqId) {
        fallbackNeeded = true
      }
    } finally {
      if (ttsRequestIdRef.current === reqId) {
        setTtsLoadingKey(null)
      }
    }

    if (fallbackNeeded && ttsRequestIdRef.current === reqId) {
      const spoke = speakWithBrowserFallback(cleanedForTts, key, reqId)
      if (!spoke) {
        setTtsError('Audio readout unavailable for this language right now.')
      }
    }
  }

  const clearScanResult = () => {
    stopAudio()
    clearAudioCache()
    setTtsError(null)
    setResult(null)
    setFollowUpMessages([])
    setFollowUpInput('')
    setFollowUpLoading(false)
  }

  const handleFileSelect = (e) => {
    const file = e.target.files[0]
    if (!file) return
    setImageFile(file)
    clearScanResult()
    setError(null)
    const reader = new FileReader()
    reader.onload = ev => setImagePreview(ev.target.result)
    reader.readAsDataURL(file)
  }

  const flushActiveRecorderStop = () => {
    if (stopDelayTimerRef.current) {
      clearTimeout(stopDelayTimerRef.current)
      stopDelayTimerRef.current = null
    }
    try {
      speechRecRef.current?.stop()
    } catch {
      // ignore
    }
    speechRecRef.current = null
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
  }

  const stopVoiceCapture = (immediate = false) => {
    activeMicTargetRef.current = null
    recordingActiveStartTimeRef.current = 0
    setListeningTarget(null)
    if (immediate) {
      flushActiveRecorderStop()
      return
    }
    if (stopDelayTimerRef.current) {
      clearTimeout(stopDelayTimerRef.current)
    }
    stopDelayTimerRef.current = setTimeout(() => {
      stopDelayTimerRef.current = null
      flushActiveRecorderStop()
    }, 250)
  }

  const startVoiceCapture = async (target) => {
    flushActiveRecorderStop()
    const currentText = target === 'question' ? question : followUpInput
    const applyText = target === 'question' ? setQuestion : setFollowUpInput

    setMicError(null)
    setError(null)
    activeMicTargetRef.current = target
    setListeningTarget(target)
    liveTranscriptRef.current = ''
    prefixTextRef.current = currentText.trim()
    chunksRef.current = []
    recordingActiveStartTimeRef.current = 0

    const isMobile = isMobileOrTouchDevice()

    // On mobile/touch devices, never run SpeechRecognition alongside MediaRecorder
    // because Android/iOS locks the microphone to a single stream and aborts silently.
    if (!isMobile) {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
      if (SpeechRecognition) {
        try {
          const rec = new SpeechRecognition()
          rec.lang = bcpLang
          rec.continuous = true
          rec.interimResults = true
          rec.maxAlternatives = 1
          rec.onresult = (ev) => {
            let combined = ''
            for (let i = 0; i < ev.results.length; i++) {
              combined += ev.results[i][0].transcript
            }
            const cleaned = combined.trim()
            liveTranscriptRef.current = cleaned
            const prefix = prefixTextRef.current
            applyText(prefix ? `${prefix} ${cleaned}` : cleaned)
          }
          rec.onerror = () => {
            // Do not abort MediaRecorder if SpeechRecognition errors on desktop
          }
          speechRecRef.current = rec
          rec.start()
        } catch {
          speechRecRef.current = null
        }
      }
    }

    try {
      const stream = await requestMicrophoneStream(isMobile)
      if (activeMicTargetRef.current !== target) {
        stream.getTracks().forEach((tr) => tr.stop())
        return
      }
      const { recorder, preferredMimeType } = createAudioMediaRecorder(stream)
      mediaRecorderRef.current = recorder
      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunksRef.current.push(e.data)
      }
      recorder.onerror = (ev) => {
        stream.getTracks().forEach((tr) => tr.stop())
        if (mediaRecorderRef.current === recorder) {
          mediaRecorderRef.current = null
        }
        if (activeMicTargetRef.current === target) {
          activeMicTargetRef.current = null
          recordingActiveStartTimeRef.current = 0
          setListeningTarget(null)
        }
        setMicError({
          target,
          message: formatMicError(ev?.error, 'Audio recording error.'),
        })
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop())
        if (mediaRecorderRef.current === recorder) {
          mediaRecorderRef.current = null
        }
        const actualMime =
          recorder.mimeType ||
          preferredMimeType ||
          chunksRef.current[0]?.type ||
          'audio/webm'
        const browserTranscript = liveTranscriptRef.current.trim()
        const blob = new Blob(chunksRef.current, { type: actualMime })

        if (blob.size === 0) {
          if (browserTranscript) {
            const prefix = prefixTextRef.current
            applyText(prefix ? `${prefix} ${browserTranscript}` : browserTranscript)
          } else {
            setMicError({
              target,
              message: 'No audio captured. Tap the mic, speak clearly, and tap again to stop.',
            })
          }
          return
        }

        const ext = getAudioFileExtension(blob.type || actualMime)
        const fd = new FormData()
        fd.append('audio', blob, `recording.${ext}`)
        fd.append('language', bcpLang)
        if (browserTranscript) fd.append('browser_transcript', browserTranscript)

        setTranscribingTarget(target)
        try {
          const res = await voiceApi.stt(fd)
          const transcript = (
            res?.data?.transcript ||
            res?.data?.transcription ||
            browserTranscript ||
            ''
          ).trim()
          if (transcript) {
            const prefix = prefixTextRef.current
            applyText(prefix ? `${prefix} ${transcript}` : transcript)
          } else {
            setMicError({
              target,
              message: 'Could not transcribe audio. Please speak closer to the mic and try again.',
            })
          }
        } catch (err) {
          if (browserTranscript) {
            const prefix = prefixTextRef.current
            applyText(prefix ? `${prefix} ${browserTranscript}` : browserTranscript)
          } else {
            setMicError({
              target,
              message: formatMicError(err, 'Voice transcription failed (/api/voice/stt).'),
            })
          }
        } finally {
          setTranscribingTarget((curr) => (curr === target ? null : curr))
        }
      }
      recorder.start()
      recordingActiveStartTimeRef.current = Date.now()
      return
    } catch (err) {
      if (!isMobile && speechRecRef.current) {
        return
      }
      activeMicTargetRef.current = null
      recordingActiveStartTimeRef.current = 0
      setListeningTarget(null)
      setMicError({
        target,
        message: formatMicError(err, 'Microphone access denied or unavailable in this browser.'),
      })
    }
  }

  const handleMicPointerDown = (target, isDisabled, e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.preventDefault()
    if (isDisabled || transcribingTarget === target) return
    handledByPointerRef.current = true
    if (activeMicTargetRef.current === target) {
      wasRecordingOnDownRef.current = true
      stopVoiceCapture()
    } else {
      wasRecordingOnDownRef.current = false
      startVoiceCapture(target)
    }
  }

  const handleMicPointerUp = (target, e) => {
    e.preventDefault()
    if (wasRecordingOnDownRef.current) {
      wasRecordingOnDownRef.current = false
      return
    }
    if (activeMicTargetRef.current !== target) return
    // If held for > 350ms after recording started, treat as Hold-to-Talk; otherwise stay in Tap-to-Toggle mode
    if (
      mediaRecorderRef.current &&
      recordingActiveStartTimeRef.current > 0 &&
      Date.now() - recordingActiveStartTimeRef.current > 350
    ) {
      stopVoiceCapture()
    }
  }

  const handleMicClick = (target, isDisabled) => {
    if (handledByPointerRef.current) {
      handledByPointerRef.current = false
      return
    }
    if (isDisabled || transcribingTarget === target) return
    if (activeMicTargetRef.current === target) {
      stopVoiceCapture()
    } else {
      startVoiceCapture(target)
    }
  }

  const handleScan = async () => {
    if (!imageFile) return
    if (!isOnline) {
      setError('You are offline. Live Gemini Vision scanning requires internet — view your saved recent scans below.')
      return
    }
    stopVoiceCapture(true)
    setScanning(true)
    setError(null)
    clearScanResult()

    let uploadFile = imageFile
    try {
      uploadFile = await compressImage(imageFile)
    } catch {
      uploadFile = imageFile
    }

    const fd = new FormData()
    fd.append('image', uploadFile, uploadFile?.name || 'scan.jpg')
    fd.append('mode', mode)
    fd.append('language', bcpLang)
    fd.append('strict_language', 'true')
    if (question.trim()) fd.append('question', question.trim())
    if (location?.lat != null) fd.append('lat', String(location.lat))
    if (location?.lon != null) fd.append('lon', String(location.lon))
    if (location?.location_name) fd.append('location_name', location.location_name)

    try {
      const r = await scanApi.scan(fd)
      setResult(r.data)
      setRecentScans(saveRecentScanToStorage(r.data, shortLang))
    } catch (err) {
      setError(err.response?.data?.detail || 'Live Gemini scan failed. Please try again.')
    } finally {
      setScanning(false)
    }
  }

  const sendFollowUpQuestion = async (overrideText = null, isRetry = false) => {
    const q = (overrideText ?? followUpInput).trim()
    if (!q || followUpLoading || !result) return

    if (listeningTarget === 'followup') {
      stopVoiceCapture(true)
    }
    if (overrideText === null) {
      setFollowUpInput('')
    }

    const historyPayload = followUpMessages
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => ({ role: m.role, content: m.text }))

    if (!isRetry) {
      setFollowUpMessages((prev) => [
        ...prev,
        { id: `u-${Date.now()}`, role: 'user', text: q },
      ])
    }
    setFollowUpLoading(true)

    const scanData = result.analysis || result.result || {}
    const scanContextPayload = {
      ...scanData,
      ...(result.weather_context ? { weather_context: result.weather_context } : {}),
    }

    try {
      const res = await scanApi.followUp({
        question: q,
        mode: result.mode || activeMode.name,
        language: bcpLang,
        scan_context: scanContextPayload,
        history: historyPayload,
        image_base64: typeof imagePreview === 'string' && imagePreview.startsWith('data:') ? imagePreview : null,
        ...(location?.lat != null ? { lat: location.lat } : {}),
        ...(location?.lon != null ? { lon: location.lon } : {}),
        ...(location?.location_name ? { location_name: location.location_name } : {}),
      })
      const reply = (res?.data?.reply || '').trim()
      if (!reply) throw new Error('Empty response returned by AI.')

      setFollowUpMessages((prev) => [
        ...prev,
        { id: `a-${Date.now()}`, role: 'assistant', text: reply },
      ])
    } catch (err) {
      const detail = err.response?.data?.detail || err.message || 'Follow-up query failed.'
      setFollowUpMessages((prev) => [
        ...prev,
        { id: `e-${Date.now()}`, role: 'error', text: detail, retryQuestion: q },
      ])
    } finally {
      setFollowUpLoading(false)
    }
  }

  const reset = () => {
    stopVoiceCapture(true)
    setImageFile(null)
    setImagePreview(null)
    setQuestion('')
    clearScanResult()
    setMicError(null)
    setError(null)
  }

  const activeMode = MODES.find(m => m.id === mode)
  const activeModeLabel = activeMode.subtitles?.[shortLang] || activeMode.name
  const colors = COLOR_MAP[activeMode.color]
  const scanData = result ? (result.analysis || result.result || {}) : null
  const speechLabels = {
    perLitre: t('scan_per_litre', 'Per Litre'),
    perKnapsack15L: t('scan_per_knapsack_15L', 'Per 15L Knapsack'),
    perBarrel200L: t('scan_per_barrel_200L', 'Per 200L Barrel'),
    perAcre: t('scan_per_acre', 'Per Acre'),
    usingMethod: t('scan_using_method', 'Using Method'),
    application: t('scan_application', 'Application'),
    sprayFrequency: t('scan_spray_frequency', 'Spray Frequency'),
    irrigation: t('scan_irrigation', 'Irrigation'),
    harvestTiming: t('scan_harvest_timing', 'Harvest Timing'),
  }
  const sectionSpeech = scanData ? buildSectionSpeechTexts(scanData, speechLabels) : { diagnosis: '', solution: '', dosage: '', safety: '', full: '' }
  const isListeningQuestion = listeningTarget === 'question'
  const isListeningFollowUp = listeningTarget === 'followup'

  return (
    <div className="bg-white rounded-2xl border border-gray-200 shadow-sm overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 bg-gradient-to-r from-green-700 to-green-600 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Camera className="w-5 h-5 text-white shrink-0" />
          <div className="min-w-0">
            <h2 className="text-white font-bold text-sm truncate">
              {t('scanner_title', 'Smart Crop Scanner')}
            </h2>
            <p className="text-green-200 text-xs truncate">
              {SCANNER_SUBTITLES[shortLang] || SCANNER_SUBTITLES.en}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1 text-[10px] text-green-100 bg-white/15 px-2 py-1 rounded-full max-w-[160px] truncate">
          <MapPin className="w-3 h-3 shrink-0" />
          <span className="truncate">{location?.location_name || 'Set location'}</span>
        </div>
      </div>

      <div className="p-4 space-y-4">
        {/* Mode selector */}
        <div>
          <p className="text-xs font-semibold text-gray-500 mb-2 uppercase tracking-wide">
            {shortLang === 'en' ? 'Select Scan Mode' : (t('scanner_sub', 'Select Scan Mode'))}
          </p>
          <div className="grid grid-cols-2 gap-2 sm:gap-3">
            {MODES.map(m => {
              const c = COLOR_MAP[m.color]
              const Icon = m.icon
              const isActive = mode === m.id
              const localizedTitle = shortLang === 'en' ? m.name : (m.subtitles?.[shortLang] || m.name)
              const localizedSub = shortLang === 'en' ? m.description : (m.subtitles?.[shortLang] || m.description)
              return (
                <button
                  key={m.id}
                  onClick={() => { setMode(m.id); clearScanResult() }}
                  className={`flex items-center gap-2 p-2.5 rounded-xl border-2 text-left transition-all min-w-0 ${
                    isActive
                      ? `ring-2 ${c.active} border-transparent`
                      : `${c.bg} ${c.border} ${c.text} hover:opacity-80`
                  }`}
                >
                  <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-white' : ''}`} />
                  <div className="min-w-0">
                    <p className={`text-xs font-bold truncate ${isActive ? 'text-white' : ''}`}>{localizedTitle}</p>
                    {shortLang === 'en' && (
                      <p className={`text-[10px] leading-tight truncate ${isActive ? 'text-white/80' : 'opacity-70'}`}>{localizedSub}</p>
                    )}
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Image input */}
        {!imagePreview ? (
          <div className="flex gap-2">
            <button
              onClick={() => fileInputRef.current?.click()}
              className={`flex-1 flex flex-col items-center gap-1.5 py-6 rounded-xl border-2 border-dashed ${colors.border} ${colors.bg} ${colors.text} hover:opacity-80 transition-opacity`}
            >
              <Upload className="w-6 h-6" />
              <span className="text-xs font-medium">Upload Photo</span>
            </button>
            <button
              onClick={() => cameraInputRef.current?.click()}
              className={`flex-1 flex flex-col items-center gap-1.5 py-6 rounded-xl border-2 border-dashed ${colors.border} ${colors.bg} ${colors.text} hover:opacity-80 transition-opacity`}
            >
              <Camera className="w-6 h-6" />
              <span className="text-xs font-medium">Take Photo</span>
            </button>
            <input ref={fileInputRef}   type="file" accept="image/*" className="hidden" onChange={handleFileSelect} />
            <input ref={cameraInputRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={handleFileSelect} />
          </div>
        ) : (
          <div className="relative rounded-xl overflow-hidden border border-gray-200">
            <img src={imagePreview} alt="Selected" className="w-full h-40 object-cover" />
            <button onClick={reset} className="absolute top-2 right-2 bg-black/60 text-white rounded-full p-1 hover:bg-black/80">
              <X className="w-4 h-4" />
            </button>
            <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/60 to-transparent p-2">
              <p className="text-white text-xs">{imageFile?.name}</p>
            </div>
          </div>
        )}

        {/* Optional Photo Question Input (Text + Voice) */}
        <div className="space-y-1.5">
          <label className="block text-xs font-semibold text-gray-600">
            Ask a specific question about this photo (optional)
          </label>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder='e.g., "Check for Tomato Late Blight / Sugarcane Red Rot / Mango Anthracnose"'
              disabled={scanning || transcribingTarget === 'question'}
              className="flex-1 text-xs rounded-xl border border-gray-300 px-3 py-2 bg-gray-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-green-500"
            />
            <button
              type="button"
              onPointerDown={(e) => handleMicPointerDown('question', scanning, e)}
              onPointerUp={(e) => handleMicPointerUp('question', e)}
              onClick={() => handleMicClick('question', scanning)}
              onContextMenu={(e) => e.preventDefault()}
              disabled={scanning || transcribingTarget === 'question'}
              style={{
                touchAction: 'manipulation',
                WebkitTouchCallout: 'none',
                WebkitUserSelect: 'none',
                userSelect: 'none',
              }}
              className={`w-9 h-9 rounded-xl flex items-center justify-center border transition-colors shrink-0 select-none ${
                isListeningQuestion
                  ? 'bg-red-500 text-white border-red-600 animate-pulse'
                  : 'bg-gray-100 text-gray-700 border-gray-300 hover:bg-green-50 hover:text-green-700'
              } disabled:opacity-50`}
              title={isListeningQuestion ? 'Listening... Tap to stop' : 'Tap or hold to speak your question'}
              aria-label={isListeningQuestion ? 'Listening... Tap to stop' : 'Speak your question'}
            >
              {transcribingTarget === 'question' ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : isListeningQuestion ? (
                <MicOff className="w-4 h-4" />
              ) : (
                <Mic className="w-4 h-4" />
              )}
            </button>
          </div>
          <VoiceStatusBanner
            isListening={isListeningQuestion}
            isTranscribing={transcribingTarget === 'question'}
            errorMessage={micError?.target === 'question' ? micError.message : null}
            onDismissError={() => setMicError(null)}
          />
        </div>

        {/* Offline scan note */}
        {!isOnline && !result && (
          <div className="bg-amber-50 border border-amber-200 rounded-xl px-3 py-2 flex items-center gap-2 text-xs text-amber-800">
            <WifiOff className="w-4 h-4 shrink-0 text-amber-700" />
            <span>Live Vision scanning requires internet. Saved recent scans remain viewable offline below.</span>
          </div>
        )}

        {/* Scan button */}
        {imageFile && !result && (
          <button
            onClick={handleScan}
            disabled={scanning || !isOnline}
            className={`w-full py-3 rounded-xl text-white font-semibold flex items-center justify-center gap-2 transition-all ${colors.btn} disabled:opacity-60`}
          >
            {scanning ? (
              <><Loader2 className="w-4 h-4 animate-spin" /> Analyzing with Live Gemini…</>
            ) : !isOnline ? (
              <><WifiOff className="w-4 h-4" /> Internet Required for Live Scan</>
            ) : (
              <><Camera className="w-4 h-4" /> Analyze with {activeMode.name}</>
            )}
          </button>
        )}

        {/* Recent Scan History (cached locally for offline field access) */}
        {!result && recentScans.length > 0 && (
          <div className="rounded-xl border border-gray-200 bg-gray-50/80 p-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-gray-700">
                <History className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span>Recent Scans (Offline Ready)</span>
              </div>
              <span className="text-[11px] text-gray-500">{recentScans.length} saved</span>
            </div>
            <div className="space-y-1.5">
              {recentScans.map((entry) => (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => {
                    clearScanResult()
                    setError(null)
                    setResult(entry.payload)
                  }}
                  className="w-full text-left bg-white hover:bg-emerald-50/60 border border-gray-200 rounded-lg px-3 py-2 transition-colors flex items-center justify-between gap-2"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold text-gray-800 truncate">{entry.subject}</p>
                    {entry.summary && (
                      <p className="text-[11px] text-gray-500 truncate">{entry.summary}</p>
                    )}
                  </div>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 shrink-0 capitalize">
                    {entry.modeName}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Error */}
        {error && (
          <div className="bg-red-50 border border-red-200 rounded-xl p-3 flex items-start justify-between gap-2">
            <div className="flex gap-2">
              <AlertTriangle className="w-4 h-4 text-red-600 flex-shrink-0 mt-0.5" />
              <p className="text-xs text-red-700">{error}</p>
            </div>
            {imageFile && (
              <button
                onClick={handleScan}
                className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-red-600 text-white hover:bg-red-700 shrink-0"
              >
                Retry
              </button>
            )}
          </div>
        )}

        {/* Result card */}
        {result && (
          <div className={`${colors.bg} ${colors.border} border rounded-2xl p-3 sm:p-4 pb-24 sm:pb-4 space-y-4`}>
            <div className="flex items-center gap-2 flex-wrap">
              <CheckCircle className={`w-4 h-4 ${colors.text} shrink-0`} />
              <span className={`text-xs font-bold uppercase tracking-wide ${colors.text} min-w-0 flex-1 leading-snug`}>
                {(shortLang === 'en' ? activeMode.name : activeModeLabel)} – {t('scan_live_analysis', 'Live Gemini Analysis')}
              </span>
              <span className="text-[11px] text-gray-500 shrink-0">{result.file_size_kb} KB</span>
              <ListenButton
                speakKey="full"
                text={sectionSpeech.full}
                ttsLoadingKey={ttsLoadingKey}
                ttsPlayingKey={ttsPlayingKey}
                onSpeak={handleSpeak}
                uiLabels={uiLabels}
                shortLang={shortLang}
              />
            </div>

            {ttsError && (
              <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-2.5 text-sm text-amber-800 text-left">
                {ttsError}
              </div>
            )}

            <StructuredScanReport
              data={scanData || {}}
              effectiveMode={result.mode}
              onReset={reset}
              sectionSpeech={sectionSpeech}
              ttsLoadingKey={ttsLoadingKey}
              ttsPlayingKey={ttsPlayingKey}
              onSpeak={handleSpeak}
              uiLabels={uiLabels}
              shortLang={shortLang}
              t={t}
            />

            {/* Nearby Verified Agri-Shops for Disease, Fertilizer & Soil scans */}
            {!isLowConfidenceOrUnclearScan(scanData, result.mode) && (
              <NearbyVerifiedShopsCard
                scanData={scanData || {}}
                effectiveMode={result.mode || (mode === 2 ? 'disease' : mode === 3 ? 'fertilizer' : mode === 4 ? 'soil' : 'crop')}
                district={location?.district || location?.location_name || ''}
              />
            )}

            {onConsultAgronomist &&
              !isLowConfidenceOrUnclearScan(scanData, result.mode) &&
              (['crop', 'disease', 'soil'].includes(String(result?.mode || scanData?.detected_mode || '').toLowerCase()) ||
                (!result?.mode && !scanData?.detected_mode && [1, 2, 4].includes(mode))) && (
                <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between bg-white/90 border border-emerald-200 rounded-xl px-3.5 py-3 w-full min-w-0 overflow-hidden">
                  <div className="flex items-center gap-2 min-w-0">
                    <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span className="text-xs text-gray-700 leading-snug">
                      Need field-specific verification?
                    </span>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center w-full sm:w-auto">
                    {onBrowseShopOffers && (
                      <button
                        type="button"
                        onClick={() => onBrowseShopOffers()}
                        className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-300 text-xs font-bold transition-colors"
                      >
                        <span>Check Shop Stock &amp; Prices</span>
                        <ArrowRight className="w-3.5 h-3.5 shrink-0" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onConsultAgronomist()}
                      className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-300 text-xs font-bold transition-colors"
                    >
                      <span>Consult Verified Agronomist</span>
                      <ArrowRight className="w-3.5 h-3.5 shrink-0" />
                    </button>
                  </div>
                </div>
              )}

            {/* Continue Conversation / Follow-Up Thread */}
            {!isLowConfidenceOrUnclearScan(scanData, result.mode) && (
              <div className="w-full bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 space-y-4 shadow-sm text-left">
                <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-gray-100">
                  <div className="flex items-center gap-2 min-w-0">
                    <MessageSquare className="w-4 h-4 text-emerald-600 shrink-0" />
                    <div className="min-w-0">
                      <h4 className="text-sm font-bold text-gray-800 leading-snug">
                        {uiLabels.followupTitle}
                      </h4>
                    </div>
                  </div>
                </div>

                {/* Quick suggested follow-up chips */}
                <div className="flex flex-wrap gap-2 pr-14 sm:pr-0">
                  {quickChips.map((chip, idx) => (
                    <button
                      key={idx}
                      type="button"
                      disabled={followUpLoading}
                      onClick={() => sendFollowUpQuestion(chip)}
                      className="px-3 py-1.5 text-xs sm:text-[13px] font-medium rounded-full bg-emerald-50 hover:bg-emerald-100 text-emerald-900 border border-emerald-200 transition-colors disabled:opacity-50 text-left"
                    >
                      {chip}
                    </button>
                  ))}
                </div>

                {/* Thread messages */}
                {followUpMessages.length > 0 && (
                  <div className="w-full space-y-4">
                    {followUpMessages.map((msg) => {
                      if (msg.role === 'error') {
                        return (
                          <div
                            key={msg.id}
                            className="w-full bg-red-50 border border-red-200 rounded-xl px-4 py-3 text-[15px] sm:text-base text-red-700 flex flex-wrap items-center justify-between gap-2 text-left leading-relaxed"
                          >
                            <span className="flex-1 min-w-0">{msg.text}</span>
                            {msg.retryQuestion && (
                              <button
                                type="button"
                                onClick={() => {
                                  setFollowUpMessages((prev) => prev.filter((m) => m.id !== msg.id))
                                  sendFollowUpQuestion(msg.retryQuestion, true)
                                }}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 text-white text-xs font-semibold shrink-0"
                              >
                                <RotateCcw className="w-3.5 h-3.5" />
                                Retry
                              </button>
                            )}
                          </div>
                        )
                      }

                      const isUser = msg.role === 'user'
                      if (isUser) {
                        return (
                          <div key={msg.id} className="w-full flex justify-end">
                            <div className="max-w-[90%] sm:max-w-[82%] rounded-2xl rounded-br-sm bg-green-600 text-white px-4 py-2.5 text-[15px] sm:text-base leading-relaxed text-left">
                              <div className="whitespace-pre-wrap break-words">{msg.text}</div>
                            </div>
                          </div>
                        )
                      }

                      return (
                        <div key={msg.id} className="w-full">
                          <div className="w-full rounded-2xl bg-gray-50 border border-gray-200 text-gray-800 px-4 py-3.5 text-left space-y-3">
                            <div className="flex items-center justify-between gap-2 pb-2 border-b border-gray-200">
                              <span className="text-xs font-bold text-emerald-700 uppercase tracking-wide">
                                {t('scan_farm_advisor', 'Farm Advisor')}
                              </span>
                              <ListenButton
                                speakKey={`followup-${msg.id}`}
                                text={msg.text}
                                ttsLoadingKey={ttsLoadingKey}
                                ttsPlayingKey={ttsPlayingKey}
                                onSpeak={handleSpeak}
                                uiLabels={uiLabels}
                                shortLang={shortLang}
                                compact
                              />
                            </div>
                            <FormattedMessageText text={msg.text} />
                          </div>
                        </div>
                      )
                    })}
                    {followUpLoading && (
                      <div className="w-full">
                        <div className="w-full bg-gray-50 border border-gray-200 rounded-2xl px-4 py-3 text-[15px] sm:text-base text-gray-600 flex items-center gap-2 text-left">
                          <Loader2 className="w-4 h-4 animate-spin text-emerald-600 shrink-0" />
                          <span>Thinking…</span>
                        </div>
                      </div>
                    )}
                    <div ref={followUpBottomRef} />
                  </div>
                )}

                {followUpMessages.length === 0 && followUpLoading && (
                  <div className="w-full bg-gray-50 border border-gray-200 rounded-2xl px-4 py-3 text-[15px] sm:text-base text-gray-600 flex items-center gap-2 text-left">
                    <Loader2 className="w-4 h-4 animate-spin text-emerald-600 shrink-0" />
                    <span>Thinking…</span>
                  </div>
                )}

                {/* Follow-up input + mic + send */}
                <VoiceStatusBanner
                  isListening={isListeningFollowUp}
                  isTranscribing={transcribingTarget === 'followup'}
                  errorMessage={micError?.target === 'followup' ? micError.message : null}
                  onDismissError={() => setMicError(null)}
                />
                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="text"
                    value={followUpInput}
                    onChange={(e) => setFollowUpInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault()
                        sendFollowUpQuestion()
                      }
                    }}
                    placeholder={uiLabels.followupPlaceholder}
                    disabled={followUpLoading || transcribingTarget === 'followup'}
                    className="flex-1 min-w-0 text-[15px] sm:text-base rounded-xl border border-gray-300 px-3.5 py-2.5 bg-gray-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <button
                    type="button"
                    onPointerDown={(e) => handleMicPointerDown('followup', followUpLoading, e)}
                    onPointerUp={(e) => handleMicPointerUp('followup', e)}
                    onClick={() => handleMicClick('followup', followUpLoading)}
                    onContextMenu={(e) => e.preventDefault()}
                    disabled={followUpLoading || transcribingTarget === 'followup'}
                    style={{
                      touchAction: 'manipulation',
                      WebkitTouchCallout: 'none',
                      WebkitUserSelect: 'none',
                      userSelect: 'none',
                    }}
                    className={`w-10 h-10 rounded-xl flex items-center justify-center border transition-colors shrink-0 select-none ${
                      isListeningFollowUp
                        ? 'bg-red-500 text-white border-red-600 animate-pulse'
                        : 'bg-gray-100 text-gray-700 border-gray-300 hover:bg-green-50 hover:text-green-700'
                    } disabled:opacity-50`}
                    title={isListeningFollowUp ? 'Listening... Tap to stop' : 'Tap or hold to speak follow-up question'}
                    aria-label={isListeningFollowUp ? 'Listening... Tap to stop' : 'Speak follow-up question'}
                  >
                    {transcribingTarget === 'followup' ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : isListeningFollowUp ? (
                      <MicOff className="w-4 h-4" />
                    ) : (
                      <Mic className="w-4 h-4" />
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => sendFollowUpQuestion()}
                    disabled={followUpLoading || !followUpInput.trim()}
                    className="w-10 h-10 rounded-xl flex items-center justify-center bg-emerald-600 hover:bg-emerald-700 text-white transition-colors shrink-0 disabled:opacity-50"
                    title="Send follow-up question"
                  >
                    {followUpLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            )}

            <button onClick={reset} className="mt-2 w-full text-xs text-gray-500 underline hover:text-gray-700">
              {t('scan_another_image', 'Scan another image')}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
