import React, { useState, useRef, useEffect } from 'react'
import {
  Mic, Camera, Send, Volume2, VolumeX, Square, X, Loader2,
  MessageCircle, Zap, AlertCircle, RotateCcw, MapPin, PhoneCall, Store, Package, UserCheck
} from 'lucide-react'
import { voiceApi, scanApi, analyticsApi } from '../api/client'
import { useI18n, LANGUAGES } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import SuccessRateBadge from './SuccessRateBadge'
import { compressImage } from '../utils/compressImage'
import {
  isMobileOrTouchDevice,
  getAudioFileExtension,
  createAudioMediaRecorder,
  requestMicrophoneStream,
  formatMicError,
} from '../utils/audioCapture'

const AGRICULTURAL_KEYTERMS = [
  "APMC", "mandi", "paddy", "arecanut", "NPK", "urea",
  "DAP", "fungicide", "blight", "PM-KISAN", "KCC", "acre", "barrel"
]

const LANG_BCP47 = {
  kn: 'kn-IN',
  hi: 'hi-IN',
  ta: 'ta-IN',
  te: 'te-IN',
  mr: 'mr-IN',
  en: 'en-IN',
}

const RECORDING_CAP_SECONDS = 28

const PLACEHOLDERS = {
  kn: 'ನಿಮ್ಮ ಪ್ರಶ್ನೆ ಟೈಪ್ ಮಾಡಿ…',
  hi: 'अपना सवाल टाइप करें…',
  ta: 'உங்கள் கேள்வியை தட்டச்சு செய்யுங்கள்…',
  te: 'మీ ప్రశ్న టైప్ చేయండి…',
  mr: 'तुमचा प्रश्न टाइप करा…',
  en: 'Ask your farming question…',
}

const DEFAULT_PHOTO_PROMPTS = {
  kn: 'ಈ ಫೋಟೋವನ್ನು ಪರಿಶೀಲಿಸಿ, ಬೆಳೆ, ರೋಗ, ಉತ್ಪನ್ನ ಅಥವಾ ಯಂತ್ರವನ್ನು ಗುರುತಿಸಿ ಮತ್ತು ಸ್ಥಳೀಯ ಸಲಹೆ ಹಾಗೂ ಬೆಲೆ ಮಾಹಿತಿ ನೀಡಿ.',
  hi: 'इस फ़ोटो की जांच करें, फसल, रोग, उत्पाद या मशीन की पहचान करें और स्थानीय सलाह तथा दुकान की कीमत बताएं।',
  te: 'ఈ ఫోటోను పరిశీలించి, పంట, వ్యాధి, ఉత్పత్తి లేదా యంత్రాన్ని గుర్తించి స్థానిక సలహా మరియు ధర వివరాలు చెప్పండి.',
  ta: 'இந்தப் புகைப்படத்தை ஆய்வு செய்து, பயிர், நோய், பொருள் அல்லது இயந்திரத்தை அடையாளம் கண்டு உள்ளூர் ஆலோசனை மற்றும் விலை விவரங்களைக் கூறவும்.',
  mr: 'या फोटोची तपासणी करून पीक, रोग, उत्पादन किंवा यंत्र ओळखा आणि स्थानिक सल्ला व किंमत सांगा.',
  ml: 'ഈ ഫോട്ടോ പരിശോധിച്ച് വിള, രോഗം, ഉൽപ്പന്നം അല്ലെങ്കിൽ യന്ത്രം തിരിച്ചറിഞ്ഞ് പ്രാദേശിക നിർദ്ദേശവും വിലയും നൽകുക.',
  en: 'Identify this crop, disease, product, or machine and provide local advice, dosage, or shop prices.',
}

const LISTEN_LABELS = {
  kn: { listen: 'ಆಲಿಸಿ', stop: 'ನಿಲ್ಲಿಸಿ', loading: 'ಲೋಡ್…' },
  hi: { listen: 'सुनें', stop: 'रोकें', loading: 'लोड…' },
  te: { listen: 'వినండి', stop: 'ఆపండి', loading: 'లోడ్…' },
  ta: { listen: 'கேளுங்கள்', stop: 'நிறுத்து', loading: 'ஏற்றுகிறது…' },
  mr: { listen: 'ऐका', stop: 'थांबवा', loading: 'लोड…' },
  en: { listen: 'Listen', stop: 'Stop', loading: 'Loading…' },
}

function formatScanAnalysisReply(scanData) {
  const res = scanData?.result || scanData?.analysis || {}
  if (res.is_blurry_or_unreadable) {
    return (
      res.retake_reason ||
      res.retake_photo_message ||
      'Photo is unclear. Please capture a sharp, well-lit close-up photo and try again.'
    )
  }

  const lines = []
  if (res.identified_subject) {
    lines.push(res.identified_subject)
  }
  if (res.direct_answer_to_question) {
    lines.push(res.direct_answer_to_question)
  }
  if (res.summary && res.summary !== res.direct_answer_to_question) {
    lines.push(res.summary)
  }
  const dosageParts = []
  if (res.dosage_per_acre) dosageParts.push(`Per acre: ${res.dosage_per_acre}`)
  if (res.dosage_per_barrel) dosageParts.push(`Per barrel/tank: ${res.dosage_per_barrel}`)
  if (dosageParts.length > 0) {
    lines.push(dosageParts.join(' • '))
  }
  if (Array.isArray(res.action_steps) && res.action_steps.length > 0) {
    lines.push(
      res.action_steps
        .slice(0, 4)
        .map((step, i) => `${i + 1}. ${step}`)
        .join('\n')
    )
  }
  if (Array.isArray(res.safety_and_weather_notes) && res.safety_and_weather_notes.length > 0) {
    lines.push(res.safety_and_weather_notes.slice(0, 2).join(' '))
  }
  return lines.filter(Boolean).join('\n\n') || 'Photo analyzed successfully.'
}

const MIN_TTS_AUDIO_BYTES = 2048

const isAbortError = (err) =>
  Boolean(
    err &&
    (err.name === 'CanceledError' ||
      err.name === 'AbortError' ||
      err.code === 'ERR_CANCELED')
  )

/** Decode base64 WAV/MP3 audio into a Blob + object URL when >= 2048 bytes */
function createCachedAudioEntry(b64, mimeType = 'audio/mpeg') {
  try {
    if (!b64) return null
    const binary = atob(b64)
    if (binary.length < MIN_TTS_AUDIO_BYTES) return null
    const bytes = new Uint8Array(binary.length)
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
    const blob = new Blob([bytes], { type: mimeType || 'audio/mpeg' })
    const url = URL.createObjectURL(blob)
    return { blob, url, mime: mimeType || 'audio/mpeg' }
  } catch {
    return null
  }
}

/** Browser speech synthesis fallback when TTS audio is unavailable or < 2048 bytes */
function speakText(text, langCode, onFinish = null) {
  if (typeof window === 'undefined' || !window.speechSynthesis) return false
  const cleanText = (text || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
  if (!cleanText) return false

  const langPrefix = (langCode || 'en').toLowerCase().split('-')[0]
  const voices = window.speechSynthesis.getVoices()
  const matchingVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(langPrefix))

  window.speechSynthesis.cancel()
  const utter = new SpeechSynthesisUtterance(cleanText)
  utter.lang = LANG_BCP47[langPrefix] || 'en-IN'
  if (matchingVoice) {
    utter.voice = matchingVoice
  }
  utter.rate = 0.92
  if (onFinish) {
    utter.onend = onFinish
    utter.onerror = onFinish
  }
  window.speechSynthesis.speak(utter)
  return true
}

function renderInlineFormatting(lineText) {
  const parts = String(lineText || '').split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-gray-900">
          {part.slice(2, -2)}
        </strong>
      )
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={idx} className="italic">
          {part.slice(1, -1)}
        </em>
      )
    }
    return <React.Fragment key={idx}>{part.replace(/\*\*/g, '')}</React.Fragment>
  })
}

function FormattedAssistantText({ text }) {
  const rawLines = String(text || '').split(/\r?\n/)
  const blocks = []
  let listItems = []
  let listType = null

  const flushList = () => {
    if (listItems.length > 0) {
      blocks.push({ type: listType, items: listItems })
      listItems = []
      listType = null
    }
  }

  for (const rawLine of rawLines) {
    const trimmed = rawLine.trim()
    if (!trimmed) {
      flushList()
      continue
    }
    const bulletMatch = trimmed.match(/^[-•*]\s+(.+)$/)
    const numMatch = trimmed.match(/^\d+[.)]\s+(.+)$/)
    const headingMatch = trimmed.match(/^#{1,4}\s+(.+)$/)

    if (headingMatch) {
      flushList()
      blocks.push({ type: 'heading', text: headingMatch[1] })
    } else if (bulletMatch) {
      if (listType !== 'ul') {
        flushList()
        listType = 'ul'
      }
      listItems.push(bulletMatch[1])
    } else if (numMatch) {
      if (listType !== 'ol') {
        flushList()
        listType = 'ol'
      }
      listItems.push(numMatch[1])
    } else {
      flushList()
      blocks.push({ type: 'p', text: trimmed })
    }
  }
  flushList()

  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-gray-800">
      {blocks.map((blk, idx) => {
        if (blk.type === 'heading') {
          return (
            <div key={idx} className="font-bold text-gray-900 text-xs sm:text-sm pt-0.5">
              {renderInlineFormatting(blk.text)}
            </div>
          )
        }
        if (blk.type === 'ul') {
          return (
            <ul key={idx} className="list-disc pl-4 space-y-1">
              {blk.items.map((item, itemIdx) => (
                <li key={itemIdx}>{renderInlineFormatting(item)}</li>
              ))}
            </ul>
          )
        }
        if (blk.type === 'ol') {
          return (
            <ol key={idx} className="list-decimal pl-4 space-y-1">
              {blk.items.map((item, itemIdx) => (
                <li key={itemIdx}>{renderInlineFormatting(item)}</li>
              ))}
            </ol>
          )
        }
        return <p key={idx}>{renderInlineFormatting(blk.text)}</p>
      })}
    </div>
  )
}

export default function VoiceAssistant({ initialQuery = null, initialTrigger = null, autoOpen = false }) {
  const [expanded, setExpanded] = useState(autoOpen)
  const { lang, setLang, t } = useI18n()
  const { location } = useLocationContext()
  const [text, setText] = useState('')
  const [isRecording, setIsRecording] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [loading, setLoading] = useState(false)
  const [conversation, setConversation] = useState([])
  const [apiStatus, setApiStatus] = useState('ready') // 'ready' | 'live' | 'error'
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [speakingMsgId, setSpeakingMsgId] = useState(null)
  const [ttsLoadingMsgId, setTtsLoadingMsgId] = useState(null)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [liveTranscript, setLiveTranscript] = useState('')
  const [micLevel, setMicLevel] = useState(0)
  const [selectedImage, setSelectedImage] = useState(null)

  const mediaRecorderRef = useRef(null)
  const mediaStreamRef = useRef(null)
  const chunksRef = useRef([])
  const wantRecordingRef = useRef(false)
  const cancelledRef = useRef(false)
  const abortControllerRef = useRef(null)
  const ttsAbortControllerRef = useRef(null)
  const fileInputRef = useRef(null)
  const imageUrlsRef = useRef(new Set())
  const bottomRef = useRef(null)
  const speechRecognitionRef = useRef(null)
  const audioRef = useRef(null)
  const audioCacheRef = useRef(new Map())
  const ttsRequestIdRef = useRef(0)
  const recordingTimerRef = useRef(null)
  const recordingActiveStartTimeRef = useRef(0)
  const stopDelayTimerRef = useRef(null)
  const handledByPointerRef = useRef(false)
  const wasRecordingOnDownRef = useRef(false)
  const liveTranscriptRef = useRef('')
  const audioContextRef = useRef(null)
  const analyserRafRef = useRef(null)
  const [errorToast, setErrorToast] = useState(null)
  const errorToastTimerRef = useRef(null)
  const activeCropContextRef = useRef(null)
  const lastHandledTriggerTsRef = useRef(null)

  const showErrorToast = (msg, autoDismiss = false) => {
    setErrorToast(msg)
    if (errorToastTimerRef.current) {
      clearTimeout(errorToastTimerRef.current)
      errorToastTimerRef.current = null
    }
    if (autoDismiss) {
      errorToastTimerRef.current = setTimeout(() => setErrorToast(null), 5000)
    }
  }

  useEffect(() => {
    if (initialTrigger?.prompt) {
      if (lastHandledTriggerTsRef.current === initialTrigger.timestamp) return
      lastHandledTriggerTsRef.current = initialTrigger.timestamp
      const ctx = initialTrigger.context || null
      activeCropContextRef.current = ctx?.crop_name || ctx?.source === 'crop_profit_engine' ? ctx : null
      setExpanded(true)
      submitTextInternal(initialTrigger.prompt, lang, false, activeCropContextRef.current, false)
    } else if (initialQuery) {
      activeCropContextRef.current = null
      setExpanded(true)
      submitTextInternal(initialQuery, lang, false, null, false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery, initialTrigger])

  useEffect(() => {
    const handleVoiceEvent = (e) => {
      const detail = e.detail || {}
      const prompt = detail.prompt
      if (prompt) {
        const hasCropCtx = Boolean(detail.crop_name || detail.source === 'crop_profit_engine')
        const ctx = hasCropCtx
          ? {
              source: detail.source || 'crop_profit_engine',
              crop_name: detail.crop_name,
              crop_category: detail.crop_category,
              soil_type: detail.soil_type,
              water_requirement: detail.water_requirement,
              current_crops: detail.current_crops || [],
            }
          : null
        activeCropContextRef.current = ctx
        setExpanded(true)
        submitTextInternal(prompt, lang, false, ctx, false)
        window.requestAnimationFrame(() => {
          bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
        })
      }
    }
    window.addEventListener('farmAdvisor:voiceQuery', handleVoiceEvent)
    return () => window.removeEventListener('farmAdvisor:voiceQuery', handleVoiceEvent)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang, location])

  const stopAllAudio = () => {
    ttsRequestIdRef.current += 1
    if (ttsAbortControllerRef.current) {
      try {
        ttsAbortControllerRef.current.abort()
      } catch {
        // ignore
      }
      ttsAbortControllerRef.current = null
    }
    if (audioRef.current) {
      try {
        audioRef.current.pause()
        audioRef.current.currentTime = 0
      } catch {
        // ignore
      }
      audioRef.current = null
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      window.speechSynthesis.cancel()
    }
    setIsSpeaking(false)
    setSpeakingMsgId(null)
    setTtsLoadingMsgId(null)
  }

  const abortInFlightRequests = () => {
    if (abortControllerRef.current) {
      try {
        abortControllerRef.current.abort()
      } catch {
        // ignore
      }
      abortControllerRef.current = null
    }
  }

  useEffect(() => {
    if (!expanded) {
      stopAllAudio()
    }
  }, [expanded])

  useEffect(() => {
    return () => {
      cancelledRef.current = true
      abortInFlightRequests()
      stopAllAudio()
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
      for (const objUrl of imageUrlsRef.current) {
        try {
          URL.revokeObjectURL(objUrl)
        } catch {
          // ignore
        }
      }
      imageUrlsRef.current.clear()
      wantRecordingRef.current = false
      if (recordingTimerRef.current) clearInterval(recordingTimerRef.current)
      if (stopDelayTimerRef.current) clearTimeout(stopDelayTimerRef.current)
      if (errorToastTimerRef.current) clearTimeout(errorToastTimerRef.current)
      stopAudioMeter()
      try {
        speechRecognitionRef.current?.abort?.() || speechRecognitionRef.current?.stop?.()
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
      if (mediaStreamRef.current) {
        try {
          mediaStreamRef.current.getTracks().forEach(tr => tr.stop())
        } catch {
          // ignore
        }
        mediaStreamRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    if (!expanded) return
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [conversation, loading, expanded])

  // ─── Core: submit text query ────────────────────────────────────────────────
  const submitTextInternal = async (
    queryText,
    currentLang,
    isRetry = false,
    explicitContext = undefined,
    isFollowup = true
  ) => {
    if (!queryText.trim()) return
    abortInFlightRequests()
    const controller = new AbortController()
    abortControllerRef.current = controller
    setLoading(true)
    if (!isRetry) {
      setConversation(prev => [...prev, { role: 'user', text: queryText }])
    }
    const baseCropCtx =
      explicitContext !== undefined ? explicitContext : activeCropContextRef.current
    const extraContextPayload = baseCropCtx
      ? {
          ...baseCropCtx,
          district: location?.district || location?.location_name || undefined,
          is_followup: Boolean(isFollowup),
        }
      : null
    try {
      const bcpLang = LANG_BCP47[currentLang] || currentLang || 'kn-IN'
      const r = await voiceApi.textQuery(
        queryText,
        bcpLang,
        AGRICULTURAL_KEYTERMS,
        location,
        controller.signal,
        extraContextPayload
      )
      if (controller.signal.aborted) return
      const data = r.data
      const responseText = data.reply_text || data.response || data.response_text
      if (!responseText) {
        throw new Error('Empty response returned by Gemini.')
      }
      const speechText = data.speech_text || responseText
      const audioB64 = data.audio_base64 || null
      const audioMime = data.audio_mime || 'audio/wav'
      const successRateCards = Array.isArray(data.success_rate_cards) ? data.success_rate_cards : []
      const matchedAgronomist = data.matched_agronomist || null
      const resolvedCropCtx = data.crop_context || extraContextPayload || null
      setApiStatus('live')

      const msgId = conversation.length + (isRetry ? 0 : 1)
      stopAllAudio()
      const reqId = ++ttsRequestIdRef.current
      const cleanedSpeech = (speechText || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
      const targetLang = data.language || bcpLang
      const cacheKey = `${msgId}:${targetLang}:${cleanedSpeech}`
      const entry = createCachedAudioEntry(audioB64, audioMime)
      if (entry) {
        audioCacheRef.current.set(cacheKey, entry)
        const audio = new Audio(entry.url)
        audioRef.current = audio
        setIsSpeaking(true)
        setSpeakingMsgId(msgId)
        audio.onended = () => {
          if (ttsRequestIdRef.current === reqId) {
            setIsSpeaking(false)
            setSpeakingMsgId(null)
          }
        }
        audio.onerror = () => {
          if (ttsRequestIdRef.current !== reqId) return
          audioCacheRef.current.delete(cacheKey)
          const spoke = speakText(speechText, (data.language || currentLang).slice(0, 2), () => {
            if (ttsRequestIdRef.current === reqId) {
              setIsSpeaking(false)
              setSpeakingMsgId(null)
            }
          })
          setIsSpeaking(spoke)
          setSpeakingMsgId(spoke ? msgId : null)
        }
        audio.play().catch(() => {
          if (ttsRequestIdRef.current !== reqId) return
          const spoke = speakText(speechText, (data.language || currentLang).slice(0, 2), () => {
            if (ttsRequestIdRef.current === reqId) {
              setIsSpeaking(false)
              setSpeakingMsgId(null)
            }
          })
          setIsSpeaking(spoke)
          setSpeakingMsgId(spoke ? msgId : null)
        })
      } else {
        const spoke = speakText(speechText, (data.language || currentLang).slice(0, 2), () => {
          if (ttsRequestIdRef.current === reqId) {
            setIsSpeaking(false)
            setSpeakingMsgId(null)
          }
        })
        setIsSpeaking(spoke)
        setSpeakingMsgId(spoke ? msgId : null)
      }

      setConversation(prev => [
        ...prev,
        {
          role: 'assistant',
          text: responseText,
          speech_text: speechText,
          audio_b64: audioB64,
          audio_mime: audioMime,
          success_rate_cards: successRateCards,
          matched_agronomist: matchedAgronomist,
          crop_context: resolvedCropCtx,
          status: 'live',
          detectedLang: data.language,
        }
      ])
    } catch (err) {
      if (isAbortError(err) || controller.signal.aborted) {
        return
      }
      setApiStatus('error')
      const detail = err.response?.data?.detail || err.message || 'Live Gemini service is temporarily unavailable.'
      setConversation(prev => [
        ...prev,
        {
          role: 'error',
          text: `Live AI error: ${detail}`,
          retryType: 'text',
          retryPayload: { queryText, currentLang },
        }
      ])
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
      setLoading(false)
    }
  }

  // ─── Microphone (MediaRecorder + simultaneous SpeechRecognition) ──────────
  const stopAudioMeter = () => {
    if (analyserRafRef.current) {
      cancelAnimationFrame(analyserRafRef.current)
      analyserRafRef.current = null
    }
    if (audioContextRef.current) {
      audioContextRef.current.close().catch(() => {})
      audioContextRef.current = null
    }
    setMicLevel(0)
  }

  const startAudioMeter = (stream) => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (!AudioCtx) return
      const ctx = new AudioCtx()
      audioContextRef.current = ctx
      const source = ctx.createMediaStreamSource(stream)
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 256
      source.connect(analyser)
      const dataArray = new Uint8Array(analyser.frequencyBinCount)

      const tick = () => {
        if (!wantRecordingRef.current) return
        analyser.getByteFrequencyData(dataArray)
        let sum = 0
        for (let i = 0; i < dataArray.length; i++) sum += dataArray[i]
        const avg = sum / dataArray.length
        setMicLevel(Math.min(100, Math.round((avg / 128) * 100)))
        analyserRafRef.current = requestAnimationFrame(tick)
      }
      analyserRafRef.current = requestAnimationFrame(tick)
    } catch {
      // Ignore Web Audio API errors
    }
  }

  const startSpeechRecognition = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRecognition) return null
    try {
      const recognition = new SpeechRecognition()
      recognition.continuous = true
      recognition.interimResults = true
      recognition.maxAlternatives = 1
      recognition.lang = LANG_BCP47[lang] || 'en-IN'
      recognition.onresult = (e) => {
        let combined = ''
        for (let i = 0; i < e.results.length; i++) {
          combined += e.results[i][0].transcript
        }
        const cleaned = combined.trim()
        liveTranscriptRef.current = cleaned
        setLiveTranscript(cleaned)
        setText(cleaned)
      }
      recognition.onerror = () => {}
      recognition.start()
      return recognition
    } catch {
      return null
    }
  }

  const flushPendingStop = () => {
    if (stopDelayTimerRef.current) {
      clearTimeout(stopDelayTimerRef.current)
      stopDelayTimerRef.current = null
    }
    try {
      speechRecognitionRef.current?.stop()
    } catch {
      // ignore
    }
    speechRecognitionRef.current = null
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
  }

  const startRecording = async () => {
    stopAllAudio()
    flushPendingStop()
    setErrorToast(null)
    cancelledRef.current = false
    wantRecordingRef.current = true
    setIsRecording(true)
    setRecordingSeconds(0)
    setLiveTranscript('')
    liveTranscriptRef.current = ''
    chunksRef.current = []
    recordingActiveStartTimeRef.current = 0

    if (recordingTimerRef.current) clearInterval(recordingTimerRef.current)
    recordingTimerRef.current = setInterval(() => {
      if (!recordingActiveStartTimeRef.current) return
      const elapsed = Math.floor((Date.now() - recordingActiveStartTimeRef.current) / 1000)
      setRecordingSeconds(elapsed)
      if (elapsed >= RECORDING_CAP_SECONDS) {
        stopRecording()
      }
    }, 500)

    const isMobile = isMobileOrTouchDevice()

    // On mobile/touch devices, never run SpeechRecognition alongside MediaRecorder
    // because Android/iOS locks the microphone to a single stream and aborts silently.
    if (!isMobile) {
      speechRecognitionRef.current = startSpeechRecognition()
    } else {
      speechRecognitionRef.current = null
    }

    try {
      const stream = await requestMicrophoneStream(isMobile)
      if (!wantRecordingRef.current || cancelledRef.current) {
        stream.getTracks().forEach(tr => tr.stop())
        return
      }
      mediaStreamRef.current = stream
      if (!isMobile) {
        startAudioMeter(stream)
      }
      const { recorder, preferredMimeType } = createAudioMediaRecorder(stream)
      mediaRecorderRef.current = recorder
      recorder.ondataavailable = e => {
        if (e.data && e.data.size > 0 && !cancelledRef.current) {
          chunksRef.current.push(e.data)
        }
      }
      recorder.onerror = (ev) => {
        stopAudioMeter()
        stream.getTracks().forEach(tr => tr.stop())
        if (mediaStreamRef.current === stream) {
          mediaStreamRef.current = null
        }
        if (mediaRecorderRef.current === recorder) {
          mediaRecorderRef.current = null
        }
        wantRecordingRef.current = false
        setIsRecording(false)
        setRecordingSeconds(0)
        if (recordingTimerRef.current) {
          clearInterval(recordingTimerRef.current)
          recordingTimerRef.current = null
        }
        if (!cancelledRef.current) {
          showErrorToast(formatMicError(ev?.error, 'Audio recording error.'))
        }
      }
      recorder.onstop = async () => {
        stopAudioMeter()
        stream.getTracks().forEach(tr => tr.stop())
        if (mediaStreamRef.current === stream) {
          mediaStreamRef.current = null
        }
        if (mediaRecorderRef.current === recorder) {
          mediaRecorderRef.current = null
        }
        if (cancelledRef.current) {
          chunksRef.current = []
          liveTranscriptRef.current = ''
          setLiveTranscript('')
          setRecordingSeconds(0)
          return
        }
        const activeStart = recordingActiveStartTimeRef.current
        const durationMs = activeStart > 0 ? Date.now() - activeStart : 0
        const capturedBrowserTranscript = liveTranscriptRef.current.trim()
        const actualMime =
          recorder.mimeType ||
          preferredMimeType ||
          chunksRef.current[0]?.type ||
          'audio/webm'
        const blob = new Blob(chunksRef.current, { type: actualMime })

        if (durationMs < 600 && !capturedBrowserTranscript) {
          setLiveTranscript('')
          setText('')
          const shortMsg = 'Recording too short (< 0.6s). Tap mic, speak your question, and tap Stop to send.'
          showErrorToast(shortMsg)
          return
        }

        if (blob.size > 0) {
          setLiveTranscript('')
          await transcribeAudioBlob(blob, capturedBrowserTranscript)
        } else if (capturedBrowserTranscript) {
          setLiveTranscript('')
          setText(capturedBrowserTranscript)
        } else {
          setLiveTranscript('')
          showErrorToast('No audio captured. Please tap the mic, speak clearly, and tap Stop to send.')
        }
      }
      recorder.start()
      recordingActiveStartTimeRef.current = Date.now()
      return
    } catch (err) {
      if (cancelledRef.current) {
        return
      }
      if (!isMobile && speechRecognitionRef.current) {
        recordingActiveStartTimeRef.current = Date.now()
        return
      }

      setIsRecording(false)
      wantRecordingRef.current = false
      recordingActiveStartTimeRef.current = 0
      if (recordingTimerRef.current) {
        clearInterval(recordingTimerRef.current)
        recordingTimerRef.current = null
      }
      const micErr = formatMicError(err, 'Microphone access denied or unavailable in this browser.')
      showErrorToast(micErr)
    }
  }

  const stopRecording = () => {
    if (!wantRecordingRef.current) return
    cancelledRef.current = false
    wantRecordingRef.current = false
    if (recordingTimerRef.current) {
      clearInterval(recordingTimerRef.current)
      recordingTimerRef.current = null
    }
    setIsRecording(false)
    setRecordingSeconds(0)
    flushPendingStop()
  }

  const cancelRecording = () => {
    cancelledRef.current = true
    wantRecordingRef.current = false
    if (recordingTimerRef.current) {
      clearInterval(recordingTimerRef.current)
      recordingTimerRef.current = null
    }
    if (stopDelayTimerRef.current) {
      clearTimeout(stopDelayTimerRef.current)
      stopDelayTimerRef.current = null
    }
    stopAudioMeter()
    try {
      speechRecognitionRef.current?.abort?.() || speechRecognitionRef.current?.stop?.()
    } catch {
      // ignore
    }
    speechRecognitionRef.current = null
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
    mediaRecorderRef.current = null
    if (mediaStreamRef.current) {
      try {
        mediaStreamRef.current.getTracks().forEach(t => t.stop())
      } catch {
        // ignore
      }
      mediaStreamRef.current = null
    }
    chunksRef.current = []
    liveTranscriptRef.current = ''
    recordingActiveStartTimeRef.current = 0
    setLiveTranscript('')
    setRecordingSeconds(0)
    setIsRecording(false)
  }

  const cancelInFlight = () => {
    abortInFlightRequests()
    stopAllAudio()
    setTranscribing(false)
    setLoading(false)
  }

  const handleCloseDrawer = () => {
    if (wantRecordingRef.current || isRecording) {
      cancelRecording()
    }
    cancelInFlight()
    setExpanded(false)
  }

  const handleMicPointerDown = (e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.preventDefault()
    if (loading || transcribing) return
    handledByPointerRef.current = true
    if (wantRecordingRef.current) {
      wasRecordingOnDownRef.current = true
      stopRecording()
    } else {
      wasRecordingOnDownRef.current = false
      startRecording()
    }
  }

  const handleMicPointerUp = (e) => {
    e.preventDefault()
    if (wasRecordingOnDownRef.current) {
      wasRecordingOnDownRef.current = false
      return
    }
    if (!wantRecordingRef.current) return
    // If held for > 350ms after recording started, treat as Hold-to-Talk; otherwise stay in Tap-to-Toggle mode
    if (
      mediaRecorderRef.current &&
      recordingActiveStartTimeRef.current > 0 &&
      Date.now() - recordingActiveStartTimeRef.current > 350
    ) {
      stopRecording()
    }
  }

  const handleMicClick = () => {
    if (handledByPointerRef.current) {
      handledByPointerRef.current = false
      return
    }
    if (loading || transcribing) return
    if (wantRecordingRef.current) {
      stopRecording()
    } else {
      startRecording()
    }
  }

  const transcribeAudioBlob = async (blob, browserTranscript = '') => {
    abortInFlightRequests()
    const controller = new AbortController()
    abortControllerRef.current = controller
    setTranscribing(true)
    const ext = getAudioFileExtension(blob.type)
    const fd = new FormData()
    fd.append('audio', blob, `recording.${ext}`)
    fd.append('language', LANG_BCP47[lang] || 'auto')
    if (browserTranscript) {
      fd.append('browser_transcript', browserTranscript)
    }

    try {
      const r = await voiceApi.stt(fd, controller.signal)
      if (controller.signal.aborted) return
      const transcript = (r?.data?.transcript || r?.data?.transcription || browserTranscript || '').trim()
      if (transcript) {
        setText(transcript)
      } else {
        showErrorToast('Could not transcribe audio. Please speak closer to the mic and try again.')
      }
    } catch (err) {
      if (isAbortError(err) || controller.signal.aborted) {
        return
      }
      const msg = formatMicError(err, 'Voice transcription failed (/api/voice/stt). Please try again.')
      showErrorToast(msg)
      if (browserTranscript) {
        setText(browserTranscript)
      }
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
      setTranscribing(false)
    }
  }

  const sendAudioBlob = async (blob, isRetry = false, browserTranscript = '') => {
    abortInFlightRequests()
    const controller = new AbortController()
    abortControllerRef.current = controller
    setLoading(true)
    const ext = getAudioFileExtension(blob.type)
    const fd = new FormData()
    fd.append('audio', blob, `recording.${ext}`)
    fd.append('language', LANG_BCP47[lang] || 'auto')
    if (browserTranscript) {
      fd.append('browser_transcript', browserTranscript)
    }
    fd.append('keyterms', JSON.stringify(AGRICULTURAL_KEYTERMS))
    if (location?.lat != null) fd.append('lat', String(location.lat))
    if (location?.lon != null) fd.append('lon', String(location.lon))
    if (location?.location_name) fd.append('location_name', location.location_name)
    if (activeCropContextRef.current) {
      const ctx = activeCropContextRef.current
      if (ctx.source) fd.append('source', ctx.source)
      if (ctx.crop_name) fd.append('crop_name', ctx.crop_name)
      if (ctx.crop_category) fd.append('crop_category', ctx.crop_category)
      if (ctx.soil_type) fd.append('soil_type', ctx.soil_type)
      if (ctx.water_requirement) fd.append('water_requirement', ctx.water_requirement)
      if (Array.isArray(ctx.current_crops) && ctx.current_crops.length > 0) {
        fd.append('current_crops', JSON.stringify(ctx.current_crops))
      }
      if (location?.district || location?.location_name) {
        fd.append('district', location.district || location.location_name)
      }
      fd.append('is_followup', 'true')
    }

    try {
      const r = await voiceApi.voiceQuery(fd, controller.signal)
      if (controller.signal.aborted) return
      const data = r.data
      const transcript = data.transcript || data.transcription || browserTranscript
      const responseText = data.reply_text || data.response || data.response_text
      if (!responseText) {
        throw new Error('Incomplete response from Sarvam STT / Gemini.')
      }
      const speechText = data.speech_text || responseText
      const audioB64 = data.audio_base64 || null
      const audioMime = data.audio_mime || 'audio/mpeg'
      const successRateCards = Array.isArray(data.success_rate_cards) ? data.success_rate_cards : []
      const matchedAgronomist = data.matched_agronomist || null
      const resolvedCropCtx = data.crop_context || activeCropContextRef.current || null
      const detectedLang = data.language || LANG_BCP47[lang]
      setApiStatus('live')

      const msgId = conversation.length + (isRetry ? 0 : 1)
      stopAllAudio()
      const reqId = ++ttsRequestIdRef.current
      const cleanedSpeech = (speechText || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
      const cacheKey = `${msgId}:${detectedLang}:${cleanedSpeech}`
      const entry = createCachedAudioEntry(audioB64, audioMime)
      if (entry) {
        audioCacheRef.current.set(cacheKey, entry)
        const audio = new Audio(entry.url)
        audioRef.current = audio
        setIsSpeaking(true)
        setSpeakingMsgId(msgId)
        audio.onended = () => {
          if (ttsRequestIdRef.current === reqId) {
            setIsSpeaking(false)
            setSpeakingMsgId(null)
          }
        }
        audio.onerror = () => {
          if (ttsRequestIdRef.current !== reqId) return
          audioCacheRef.current.delete(cacheKey)
          const spoke = speakText(speechText, detectedLang.slice(0, 2), () => {
            if (ttsRequestIdRef.current === reqId) {
              setIsSpeaking(false)
              setSpeakingMsgId(null)
            }
          })
          setIsSpeaking(spoke)
          setSpeakingMsgId(spoke ? msgId : null)
        }
        audio.play().catch(() => {
          if (ttsRequestIdRef.current !== reqId) return
          const spoke = speakText(speechText, detectedLang.slice(0, 2), () => {
            if (ttsRequestIdRef.current === reqId) {
              setIsSpeaking(false)
              setSpeakingMsgId(null)
            }
          })
          setIsSpeaking(spoke)
          setSpeakingMsgId(spoke ? msgId : null)
        })
      } else {
        const spoke = speakText(speechText, detectedLang.slice(0, 2), () => {
          if (ttsRequestIdRef.current === reqId) {
            setIsSpeaking(false)
            setSpeakingMsgId(null)
          }
        })
        setIsSpeaking(spoke)
        setSpeakingMsgId(spoke ? msgId : null)
      }

      setConversation(prev => [
        ...prev,
        ...(isRetry ? [] : [{
          role: 'user',
          text: transcript,
          isTranscript: true,
          detectedLang,
        }]),
        {
          role: 'assistant',
          text: responseText,
          speech_text: speechText,
          audio_b64: audioB64,
          audio_mime: audioMime,
          success_rate_cards: successRateCards,
          matched_agronomist: matchedAgronomist,
          crop_context: resolvedCropCtx,
          status: 'live',
          detectedLang,
        }
      ])
    } catch (err) {
      if (isAbortError(err) || controller.signal.aborted) {
        return
      }
      setApiStatus('error')
      const detail = err.response?.data?.detail || err.message || 'Could not transcribe or answer audio.'
      setConversation(prev => [
        ...prev,
        {
          role: 'error',
          text: `Voice query failed: ${detail}`,
          retryType: 'audio',
          retryPayload: blob,
        }
      ])
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
      setLoading(false)
    }
  }

  const handleImageSelected = (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) {
      showErrorToast('Please select a valid image file.', true)
      return
    }
    if (selectedImage?.previewUrl) {
      try {
        URL.revokeObjectURL(selectedImage.previewUrl)
        imageUrlsRef.current.delete(selectedImage.previewUrl)
      } catch {
        // ignore
      }
    }
    const previewUrl = URL.createObjectURL(file)
    imageUrlsRef.current.add(previewUrl)
    setErrorToast(null)
    setSelectedImage({
      file,
      previewUrl,
      name: file.name || 'photo.jpg',
    })
  }

  const clearSelectedImage = () => {
    if (selectedImage?.previewUrl) {
      try {
        URL.revokeObjectURL(selectedImage.previewUrl)
        imageUrlsRef.current.delete(selectedImage.previewUrl)
      } catch {
        // ignore
      }
    }
    setSelectedImage(null)
  }

  const submitImageQuery = async (imageObj, customQuery, currentLang, isRetry = false) => {
    if (!imageObj?.file) return
    abortInFlightRequests()
    const controller = new AbortController()
    abortControllerRef.current = controller

    const bcpLang = LANG_BCP47[currentLang] || currentLang || 'kn-IN'
    const shortLang = bcpLang.slice(0, 2)
    const promptText =
      (customQuery || '').trim() ||
      DEFAULT_PHOTO_PROMPTS[shortLang] ||
      DEFAULT_PHOTO_PROMPTS.en

    setLoading(true)
    if (!isRetry) {
      setConversation((prev) => [
        ...prev,
        {
          role: 'user',
          text: promptText,
          imageUrl: imageObj.previewUrl,
        },
      ])
    }

    try {
      const compressedFile = await compressImage(imageObj.file)
      if (controller.signal.aborted) return

      const fd = new FormData()
      fd.append('file', compressedFile, imageObj.name || 'farm-photo.jpg')
      fd.append('mode', 'auto')
      fd.append('question', promptText)
      fd.append('language', bcpLang)
      if (location?.lat != null) fd.append('lat', String(location.lat))
      if (location?.lon != null) fd.append('lon', String(location.lon))
      if (location?.location_name) fd.append('location_name', location.location_name)

      const r = await scanApi.scan(fd, controller.signal)
      if (controller.signal.aborted) return

      const data = r.data || {}
      const responseText = formatScanAnalysisReply(data)
      const successRateCards = Array.isArray(data.success_rate_cards)
        ? data.success_rate_cards
        : []
      const targetLang = data.language || bcpLang
      setApiStatus('live')

      const msgId = conversation.length + (isRetry ? 0 : 1)
      stopAllAudio()
      const reqId = ++ttsRequestIdRef.current
      let audioB64 = null
      let audioMime = 'audio/mpeg'
      let speechText = responseText

      const ttsController = new AbortController()
      ttsAbortControllerRef.current = ttsController
      try {
        const ttsRes = await voiceApi.tts(responseText, targetLang, ttsController.signal)
        if (!ttsController.signal.aborted && ttsRequestIdRef.current === reqId) {
          audioB64 = ttsRes?.data?.audio_base64 || null
          audioMime = ttsRes?.data?.audio_mime || 'audio/mpeg'
          speechText = ttsRes?.data?.speech_text || responseText
        }
      } catch (ttsErr) {
        if (isAbortError(ttsErr) || ttsController.signal.aborted) {
          return
        }
      } finally {
        if (ttsAbortControllerRef.current === ttsController) {
          ttsAbortControllerRef.current = null
        }
      }

      if (controller.signal.aborted) return

      const cleanedSpeech = (speechText || '').replace(/[*#_`~>|]/g, '').replace(/\s+/g, ' ').trim()
      const cacheKey = `${msgId}:${targetLang}:${cleanedSpeech}`
      const entry = createCachedAudioEntry(audioB64, audioMime)
      if (entry) {
        audioCacheRef.current.set(cacheKey, entry)
        const played = await playAudioEntryWithFallback(
          entry,
          speechText,
          targetLang,
          msgId,
          reqId,
          cacheKey
        )
        if (!played && ttsRequestIdRef.current === reqId) {
          const spoke = speakText(speechText, targetLang.slice(0, 2), () => {
            if (ttsRequestIdRef.current === reqId) {
              setIsSpeaking(false)
              setSpeakingMsgId(null)
            }
          })
          setIsSpeaking(spoke)
          setSpeakingMsgId(spoke ? msgId : null)
        }
      } else {
        const spoke = speakText(speechText, targetLang.slice(0, 2), () => {
          if (ttsRequestIdRef.current === reqId) {
            setIsSpeaking(false)
            setSpeakingMsgId(null)
          }
        })
        setIsSpeaking(spoke)
        setSpeakingMsgId(spoke ? msgId : null)
      }

      setConversation((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: responseText,
          speech_text: speechText,
          audio_b64: audioB64,
          audio_mime: audioMime,
          success_rate_cards: successRateCards,
          status: 'live',
          detectedLang: targetLang,
        },
      ])
    } catch (err) {
      if (isAbortError(err) || controller.signal.aborted) {
        return
      }
      setApiStatus('error')
      const detail =
        err.response?.data?.detail || err.message || 'Could not analyze the uploaded photo.'
      setConversation((prev) => [
        ...prev,
        {
          role: 'error',
          text: `Photo analysis error: ${detail}`,
          retryType: 'image',
          retryPayload: { imageObj, customQuery: promptText, currentLang },
        },
      ])
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
      setLoading(false)
    }
  }

  const handleRetry = (errMsg, idx) => {
    setConversation(prev => prev.filter((_, i) => i !== idx))
    if (errMsg.retryType === 'text' && errMsg.retryPayload) {
      submitTextInternal(errMsg.retryPayload.queryText, errMsg.retryPayload.currentLang, true)
    } else if (errMsg.retryType === 'audio' && errMsg.retryPayload) {
      sendAudioBlob(errMsg.retryPayload, true)
    } else if (errMsg.retryType === 'image' && errMsg.retryPayload) {
      submitImageQuery(
        errMsg.retryPayload.imageObj,
        errMsg.retryPayload.customQuery,
        errMsg.retryPayload.currentLang,
        true
      )
    }
  }

  const sendText = async () => {
    if (selectedImage) {
      const imageToSend = selectedImage
      const q = text.trim()
      setSelectedImage(null)
      setText('')
      await submitImageQuery(imageToSend, q, lang)
      return
    }
    if (!text.trim()) return
    const q = text.trim()
    setText('')
    await submitTextInternal(q, lang)
  }

  const playAudioEntryWithFallback = async (entry, speechText, targetLang, msgId, reqId, cacheKey) => {
    if (!entry?.url || !entry?.blob || entry.blob.size < MIN_TTS_AUDIO_BYTES) {
      return false
    }
    if (ttsRequestIdRef.current !== reqId) return true
    const audio = new Audio(entry.url)
    audioRef.current = audio
    setIsSpeaking(true)
    setSpeakingMsgId(msgId)
    audio.onended = () => {
      if (ttsRequestIdRef.current === reqId) {
        setIsSpeaking(false)
        setSpeakingMsgId(null)
      }
    }
    audio.onerror = (ev) => {
      console.error('[VoiceAssistant TTS] HTMLAudioElement playback error:', ev)
      if (ttsRequestIdRef.current !== reqId) return
      audioCacheRef.current.delete(cacheKey)
      const spoke = speakText(speechText, targetLang.slice(0, 2), () => {
        if (ttsRequestIdRef.current === reqId) {
          setIsSpeaking(false)
          setSpeakingMsgId(null)
        }
      })
      setIsSpeaking(spoke)
      setSpeakingMsgId(spoke ? msgId : null)
    }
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
      console.error('[VoiceAssistant TTS] Audio play() rejected:', playErr)
      if (ttsRequestIdRef.current === reqId) {
        audioCacheRef.current.delete(cacheKey)
        audioRef.current = null
        setIsSpeaking(false)
        setSpeakingMsgId(null)
      }
      return false
    }
  }

  const replayMessage = async (msg, idx) => {
    const cleanedText = (msg.speech_text || msg.text || '')
      .replace(/[*#_`~>|]/g, '')
      .replace(/\s+/g, ' ')
      .trim()
    if (!cleanedText) return

    if (isSpeaking && speakingMsgId === idx) {
      stopAllAudio()
      return
    }
    stopAllAudio()
    const reqId = ++ttsRequestIdRef.current
    const targetLang = msg.detectedLang || LANG_BCP47[lang] || 'kn-IN'
    const cacheKey = `${idx}:${targetLang}:${cleanedText}`

    let entry = audioCacheRef.current.get(cacheKey)
    if (!entry && msg.audio_b64) {
      entry = createCachedAudioEntry(msg.audio_b64, msg.audio_mime || 'audio/mpeg')
      if (entry) {
        audioCacheRef.current.set(cacheKey, entry)
      }
    }

    if (entry && entry.blob?.size >= MIN_TTS_AUDIO_BYTES) {
      const played = await playAudioEntryWithFallback(entry, cleanedText, targetLang, idx, reqId, cacheKey)
      if (played || ttsRequestIdRef.current !== reqId) return
    }

    setTtsLoadingMsgId(idx)
    const ttsController = new AbortController()
    ttsAbortControllerRef.current = ttsController
    let fallbackNeeded = false
    try {
      const res = await voiceApi.tts(cleanedText, targetLang, ttsController.signal)
      if (ttsRequestIdRef.current !== reqId || ttsController.signal.aborted) return
      const b64 = res?.data?.audio_base64
      const mime = res?.data?.audio_mime || 'audio/mpeg'
      entry = createCachedAudioEntry(b64, mime)
      if (!entry) {
        console.error('[VoiceAssistant TTS] /api/voice/tts returned empty or < 2048 byte audio:', res?.data)
        fallbackNeeded = true
      } else {
        audioCacheRef.current.set(cacheKey, entry)
        const played = await playAudioEntryWithFallback(entry, cleanedText, targetLang, idx, reqId, cacheKey)
        if (!played && ttsRequestIdRef.current === reqId) {
          fallbackNeeded = true
        }
      }
    } catch (err) {
      if (isAbortError(err) || ttsController.signal.aborted) {
        return
      }
      console.error('[VoiceAssistant TTS] /api/voice/tts request failed:', err)
      if (ttsRequestIdRef.current === reqId) {
        fallbackNeeded = true
      }
    } finally {
      if (ttsAbortControllerRef.current === ttsController) {
        ttsAbortControllerRef.current = null
      }
      if (ttsRequestIdRef.current === reqId) {
        setTtsLoadingMsgId(null)
      }
    }

    if (fallbackNeeded && ttsRequestIdRef.current === reqId) {
      const spoke = speakText(cleanedText, targetLang.slice(0, 2), () => {
        if (ttsRequestIdRef.current === reqId) {
          setIsSpeaking(false)
          setSpeakingMsgId(null)
        }
      })
      setIsSpeaking(spoke)
      setSpeakingMsgId(spoke ? idx : null)
    }
  }

  const currentLang = LANGUAGES.find(l => l.code === lang)
  const isBusy = loading || transcribing

  return (
    <>
      {/* Floating mic button */}
      {!expanded && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          onContextMenu={(e) => e.preventDefault()}
          style={{
            touchAction: 'manipulation',
            WebkitTouchCallout: 'none',
            WebkitUserSelect: 'none',
            userSelect: 'none',
          }}
          className="fixed bottom-[4.75rem] right-3 sm:bottom-20 sm:right-4 z-30 w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-green-600 hover:bg-green-500 text-white shadow-lg shadow-green-900/40 flex items-center justify-center transition-transform hover:scale-105 active:scale-95 select-none"
          aria-label="Open voice assistant"
        >
          <Mic className="w-5 h-5 sm:w-6 sm:h-6" />
        </button>
      )}

      {/* Expanded panel */}
      {expanded && (
        <div className="fixed bottom-0 left-0 right-0 z-30 sm:bottom-6 sm:right-4 sm:left-auto sm:w-96">
          <div className="bg-white rounded-t-2xl sm:rounded-2xl shadow-2xl border border-gray-200 flex flex-col max-h-[82vh]">

            {/* Header */}
            <div className="flex items-center justify-between px-4 py-3 bg-green-700 rounded-t-2xl">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <Mic className="w-4 h-4 text-white shrink-0" />
                  <span className="text-white font-semibold text-sm truncate">{t('voice_title')}</span>
                  <span className="text-green-200 text-xs shrink-0">{currentLang?.name}</span>
                </div>
                <div className="flex items-center gap-1 text-[10px] text-green-100 mt-0.5 truncate">
                  <MapPin className="w-3 h-3 shrink-0" />
                  <span className="truncate">
                    {location?.location_name || 'Location not set (pick in header)'}
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {isSpeaking && (
                  <button
                    onClick={stopAllAudio}
                    className="flex items-center gap-1 text-xs px-2 py-1 rounded-full font-semibold bg-red-500 hover:bg-red-600 text-white shadow-sm transition-colors"
                    title={t('stop_audio')}
                  >
                    <Square className="w-3 h-3 fill-current" />
                    <span>{t('stop_audio')}</span>
                  </button>
                )}
                <span className={`flex items-center gap-1 text-xs px-2 py-0.5 rounded-full font-medium ${
                  apiStatus === 'error'
                    ? 'bg-red-500/40 text-red-100'
                    : 'bg-green-500/30 text-green-100'
                }`}>
                  {apiStatus === 'error' ? <AlertCircle className="w-3 h-3" /> : <Zap className="w-3 h-3" />}
                  {apiStatus === 'error' ? 'Error' : 'Live AI'}
                </span>
                <button
                  type="button"
                  onClick={handleCloseDrawer}
                  className="text-white/70 hover:text-white p-1"
                  title="Close"
                  aria-label="Close voice assistant"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Language selector */}
            <div className="px-3 py-2 border-b bg-green-50 flex gap-1.5 overflow-x-auto">
              {LANGUAGES.map(l => (
                <button
                  key={l.code}
                  onClick={() => setLang(l.code)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium whitespace-nowrap transition-colors
                    ${lang === l.code ? 'bg-green-600 text-white' : 'bg-white text-gray-600 border hover:bg-green-100'}`}
                >
                  {l.name}
                </button>
              ))}
            </div>

            {/* Conversation history */}
            <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3 min-h-[160px]">
              {conversation.length === 0 && (
                <div className="flex flex-col items-center justify-center py-4 text-center text-gray-400 gap-2">
                  <MessageCircle className="w-9 h-9 text-green-200" />
                  <p className="text-sm">Ask anything about farming in {currentLang?.label}</p>
                  <p className="text-xs opacity-70">ಬೆಲೆ, ರೋಗ, ಹವಾಮಾನ, ಪಂಪ್ / ಬೋರ್‌ವೆಲ್ ರೇಟಿಂಗ್…</p>
                  <div className="flex flex-wrap justify-center gap-1.5 pt-1">
                    {[
                      'Success rate of Kirloskar pump',
                      'Best borewell digger nearby',
                    ].map((sample) => (
                      <button
                        key={sample}
                        type="button"
                        onClick={() => submitTextInternal(sample, lang)}
                        className="px-2.5 py-1 rounded-full bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-[11px] font-semibold text-emerald-800 transition-colors"
                      >
                        {sample}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {conversation.map((msg, i) => {
                if (msg.role === 'error') {
                  return (
                    <div key={i} className="bg-red-50 border border-red-200 rounded-xl p-2.5 text-xs text-red-800 space-y-1.5">
                      <div className="flex items-start gap-1.5">
                        <AlertCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                        <span>{msg.text}</span>
                      </div>
                      {msg.retryType && (
                        <button
                          onClick={() => handleRetry(msg, i)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-red-600 hover:bg-red-700 text-white font-semibold text-[11px] transition-colors"
                        >
                          <RotateCcw className="w-3 h-3" />
                          Retry
                        </button>
                      )}
                    </div>
                  )
                }

                return (
                  <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                    <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm leading-relaxed ${
                      msg.role === 'user'
                        ? 'bg-green-600 text-white rounded-br-sm'
                        : 'bg-gray-100 text-gray-800 rounded-bl-sm'
                    }`}>
                      {msg.role === 'user' && (
                        <div className="flex items-center justify-between gap-2 text-[10px] text-green-100 font-semibold mb-1 border-b border-green-500/40 pb-0.5">
                          <span>{msg.isTranscript ? '🎙️ You asked:' : 'You asked:'}</span>
                          {msg.detectedLang && <span className="bg-green-700/70 px-1.5 rounded">{msg.detectedLang}</span>}
                        </div>
                      )}
                      {msg.role === 'assistant' && (
                        <div className="text-[10px] text-green-700 font-semibold mb-1 border-b border-gray-200 pb-0.5">
                          Farm Advisor:
                        </div>
                      )}
                      {msg.imageUrl && (
                        <img
                          src={msg.imageUrl}
                          alt="Uploaded farm photo"
                          className="mb-1.5 w-full max-h-40 object-cover rounded-xl border border-green-500/40"
                        />
                      )}
                      {msg.role === 'assistant' ? (
                        <FormattedAssistantText text={msg.text} />
                      ) : (
                        <div className="whitespace-pre-wrap">{msg.text}</div>
                      )}
                      {msg.role === 'assistant' && msg.success_rate_cards?.length > 0 && (
                        <div className="mt-2 space-y-1.5">
                          {msg.success_rate_cards.map((card, cIdx) => {
                            const hasPrice = card.selling_price_inr !== null && card.selling_price_inr !== undefined
                            const stockCount = Number(card.available_stock || 0)
                            const isOos = Boolean(card.is_out_of_stock) || stockCount <= 0
                            const unitLabel = card.unit || 'unit'
                            const stockText = isOos
                              ? 'Out of Stock'
                              : `${stockCount} ${unitLabel}${stockCount === 1 ? '' : 's'} in stock`
                            const dialPhone = card.phone_number || card.contact_phone

                            return (
                              <div
                                key={card.id || cIdx}
                                className={`bg-white border rounded-xl p-2.5 text-xs text-gray-800 shadow-2xs space-y-1.5 ${
                                  hasPrice && isOos ? 'border-gray-200 opacity-85' : 'border-emerald-200'
                                }`}
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <div className="min-w-0">
                                    <div className="font-bold text-gray-900 truncate">
                                      {card.item_name || card.name}
                                    </div>
                                    {card.brand_or_model && (
                                      <div className="text-[10px] text-gray-500 truncate">
                                        {card.brand_or_model}
                                      </div>
                                    )}
                                    <div className="text-[10px] text-gray-500 truncate flex items-center gap-1 mt-0.5">
                                      {card.shop_name ? (
                                        <>
                                          <Store className="w-2.5 h-2.5 text-indigo-600 shrink-0" />
                                          <span className="font-semibold text-gray-700 truncate">
                                            {card.shop_name}
                                          </span>
                                          <span>·</span>
                                          <span className="truncate">{card.district || 'India'}</span>
                                        </>
                                      ) : (
                                        <span>
                                          {card.district || 'India'} · {(card.category || '').replace('_', ' ')}
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                  <SuccessRateBadge
                                    rate={card.success_rate_pct}
                                    totalReviews={card.total_reviews}
                                    complaintCount={card.complaint_count}
                                  />
                                </div>

                                {hasPrice && (
                                  <div className="flex flex-wrap items-center justify-between gap-1.5 bg-gray-50 border border-gray-100 rounded-lg px-2 py-1">
                                    <div className="flex items-baseline gap-1.5">
                                      <span className="text-xs font-extrabold text-emerald-700">
                                        ₹{Number(card.selling_price_inr).toLocaleString('en-IN')}
                                      </span>
                                      {card.mrp_inr && card.mrp_inr > card.selling_price_inr && (
                                        <span className="text-[10px] text-gray-400 line-through">
                                          ₹{Number(card.mrp_inr).toLocaleString('en-IN')}
                                        </span>
                                      )}
                                    </div>
                                    <span
                                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-bold ${
                                        isOos
                                          ? 'bg-rose-100 text-rose-800 border border-rose-200'
                                          : 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                                      }`}
                                    >
                                      {!isOos && <Package className="w-2.5 h-2.5 shrink-0" />}
                                      <span>{stockText}</span>
                                    </span>
                                  </div>
                                )}

                                {card.top_tags?.length > 0 && (
                                  <div className="flex flex-wrap gap-1">
                                    {card.top_tags.slice(0, 3).map((tg, tIdx) => (
                                      <span
                                        key={tIdx}
                                        className="px-1.5 py-0.2 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[9px] font-semibold"
                                      >
                                        {tg}
                                      </span>
                                    ))}
                                  </div>
                                )}

                                {dialPhone && (
                                  <a
                                    href={`tel:${String(dialPhone).replace(/\s+/g, '')}`}
                                    className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-700 hover:underline"
                                  >
                                    <PhoneCall className="w-3 h-3" /> {dialPhone}
                                  </a>
                                )}
                              </div>
                            )
                          })}
                        </div>
                      )}
                      {msg.role === 'assistant' && (() => {
                        const listenUi = LISTEN_LABELS[lang] || LISTEN_LABELS.en
                        const isMsgLoading = ttsLoadingMsgId === i
                        const isMsgPlaying = isSpeaking && speakingMsgId === i
                        return (
                          <div className="flex items-center gap-1.5 mt-1.5">
                            <button
                              type="button"
                              onClick={() => replayMessage(msg, i)}
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold transition-colors ${
                                isMsgPlaying
                                  ? 'bg-red-100 text-red-700 hover:bg-red-200'
                                  : isMsgLoading
                                  ? 'bg-emerald-100 text-emerald-700'
                                  : 'text-gray-500 hover:text-green-600 hover:bg-green-50'
                              }`}
                              title={isMsgPlaying ? listenUi.stop : listenUi.listen}
                            >
                              {isMsgLoading ? (
                                <>
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                  <span>{listenUi.loading}</span>
                                </>
                              ) : isMsgPlaying ? (
                                <>
                                  <Square className="w-3 h-3 fill-current" />
                                  <span>{listenUi.stop}</span>
                                </>
                              ) : (
                                <>
                                  <Volume2 className="w-3.5 h-3.5" />
                                  <span>{listenUi.listen}</span>
                                </>
                              )}
                            </button>
                            <span className="text-[9px] bg-green-100 text-green-700 px-1.5 py-0.5 rounded-full font-semibold flex items-center gap-0.5">
                              <Zap className="w-2.5 h-2.5" />Live Gemini
                            </span>
                            {msg.detectedLang && (
                              <span className="text-[9px] text-gray-400">{msg.detectedLang}</span>
                            )}
                          </div>
                        )
                      })()}
                      {msg.role === 'assistant' && msg.matched_agronomist && (() => {
                        const agro = msg.matched_agronomist
                        const cropCtx = msg.crop_context || activeCropContextRef.current || {}
                        const targetCrop = cropCtx.crop_name || 'Diversification Crop'
                        const soilType = cropCtx.soil_type || ''
                        const districtName =
                          cropCtx.district ||
                          location?.district ||
                          location?.location_name ||
                          agro.district ||
                          'Karnataka'
                        const cleanPhone = String(agro.phone || '').replace(/\s+/g, '')
                        const waDigits = String(agro.whatsapp_number || cleanPhone).replace(/\D/g, '')
                        const waPrefill = encodeURIComponent(
                          `Namaste ${agro.name}, I am exploring ${targetCrop}${soilType ? ` for ${soilType} soil` : ''} in ${districtName} on Farm Advisor. Please advise on cultivation & inputs.`
                        )
                        const trackClick = (eventType) => {
                          analyticsApi.trackDiversificationEventKeepalive({
                            district: districtName,
                            soil_type: soilType || undefined,
                            current_crops: Array.isArray(cropCtx.current_crops) ? cropCtx.current_crops : undefined,
                            target_crop: targetCrop,
                            crop_category: cropCtx.crop_category || undefined,
                            water_requirement: cropCtx.water_requirement || undefined,
                            event_type: eventType,
                            agronomist_id: agro.id,
                          })
                        }
                        return (
                          <div className="mt-2 rounded-xl border border-emerald-200 bg-white p-2.5 shadow-2xs space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wide text-emerald-700">
                                  <UserCheck className="w-3 h-3 shrink-0" />
                                  <span>
                                    {lang === 'kn' ? 'ಶಿಫಾರಸು ಮಾಡಿದ ಬೆಳೆ ತಜ್ಞರು' : 'Recommended Crop Specialist'}
                                  </span>
                                </div>
                                <div className="text-xs font-bold text-gray-900 mt-0.5 truncate">
                                  {agro.name}
                                </div>
                                <div className="text-[11px] text-gray-600 leading-snug">
                                  {agro.specialization_label}
                                </div>
                                <div className="text-[10px] text-gray-500 mt-0.5 flex items-center gap-1">
                                  <MapPin className="w-2.5 h-2.5 text-emerald-600 shrink-0" />
                                  <span>{agro.district}</span>
                                  {agro.qualification && (
                                    <>
                                      <span>·</span>
                                      <span className="truncate">{agro.qualification}</span>
                                    </>
                                  )}
                                </div>
                              </div>
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                              {cleanPhone && (
                                <a
                                  href={`tel:${cleanPhone}`}
                                  onClick={() => trackClick('agronomist_call_click')}
                                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition-colors"
                                >
                                  <PhoneCall className="w-3 h-3" />
                                  <span>Call Agronomist</span>
                                </a>
                              )}
                              {waDigits && (
                                <a
                                  href={`https://wa.me/${waDigits}?text=${waPrefill}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  onClick={() => trackClick('agronomist_whatsapp_click')}
                                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-green-50 hover:bg-green-100 text-green-800 border border-green-300 text-[11px] font-bold transition-colors"
                                >
                                  <MessageCircle className="w-3 h-3" />
                                  <span>WhatsApp</span>
                                </a>
                              )}
                            </div>
                          </div>
                        )
                      })()}
                    </div>
                  </div>
                )
              })}
              {isRecording && (
                <div className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-br-sm px-3 py-2 text-sm bg-green-50 border border-green-200 text-green-900">
                    <div className="flex items-center gap-2 text-[10px] font-semibold text-green-700 mb-1">
                      <span className="inline-block w-2 h-2 rounded-full bg-red-500 animate-ping" />
                      <span>Listening... Tap to stop</span>
                      <div className="flex items-end gap-0.5 h-3 ml-auto">
                        {[0.3, 0.6, 1, 0.7, 0.4].map((scale, idx) => (
                          <span
                            key={idx}
                            className="w-1 bg-green-600 rounded-full transition-all duration-75"
                            style={{ height: `${Math.max(20, Math.min(100, micLevel * scale))}%` }}
                          />
                        ))}
                      </div>
                    </div>
                    <div className="whitespace-pre-wrap text-xs">
                      {liveTranscript || 'Listening... Tap to stop'}
                    </div>
                  </div>
                </div>
              )}
              {(loading || transcribing) && (
                <div className="flex justify-start">
                  <div className="bg-gray-100 rounded-2xl rounded-bl-sm px-3.5 py-2 flex items-center gap-2.5 text-xs text-gray-600">
                    <Loader2 className="w-4 h-4 animate-spin text-green-600 shrink-0" />
                    <span>{transcribing ? 'Transcribing audio...' : 'Thinking...'}</span>
                    <button
                      type="button"
                      onClick={cancelInFlight}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white hover:bg-red-50 text-gray-700 hover:text-red-700 border border-gray-300 hover:border-red-300 text-[11px] font-semibold transition-colors"
                      aria-label="Cancel request"
                    >
                      <X className="w-3 h-3" />
                      <span>Cancel</span>
                    </button>
                  </div>
                </div>
              )}
              <div ref={bottomRef} />
            </div>

            {/* Error toast */}
            {errorToast && (
              <div className="mx-3 mb-2 px-3 py-2 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-start justify-between gap-2">
                <div className="flex items-start gap-1.5 min-w-0">
                  <AlertCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                  <span className="break-words">{errorToast}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setErrorToast(null)}
                  className="text-red-500 hover:text-red-700 font-bold shrink-0 px-1"
                  aria-label="Dismiss error"
                >
                  ×
                </button>
              </div>
            )}

            {/* Input bar */}
            <div className="px-3 py-3 border-t bg-gray-50 rounded-b-2xl">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                onChange={handleImageSelected}
                className="hidden"
              />

              {selectedImage && (
                <div className="mb-2 flex items-center gap-2 bg-white border border-emerald-200 rounded-xl p-1.5 shadow-2xs">
                  <img
                    src={selectedImage.previewUrl}
                    alt="Selected farm photo"
                    className="w-10 h-10 rounded-lg object-cover border border-gray-200 shrink-0"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="text-[11px] font-semibold text-gray-800 truncate">
                      {selectedImage.name}
                    </div>
                    <div className="text-[10px] text-emerald-700 truncate">
                      Tap Send, or type/speak a question
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={clearSelectedImage}
                    title="Remove photo"
                    aria-label="Remove attached photo"
                    className="w-6 h-6 rounded-full bg-gray-100 hover:bg-red-50 text-gray-500 hover:text-red-600 flex items-center justify-center shrink-0 transition-colors"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onPointerDown={handleMicPointerDown}
                  onPointerUp={handleMicPointerUp}
                  onClick={handleMicClick}
                  onContextMenu={(e) => e.preventDefault()}
                  disabled={isBusy}
                  style={{
                    touchAction: 'manipulation',
                    WebkitTouchCallout: 'none',
                    WebkitUserSelect: 'none',
                    userSelect: 'none',
                  }}
                  className={`flex-shrink-0 w-9 h-9 rounded-full flex items-center justify-center transition-all select-none ${
                    isRecording
                      ? 'bg-red-600 hover:bg-red-700 text-white animate-pulse shadow-sm'
                      : 'bg-green-600 text-white hover:bg-green-500'
                  } disabled:opacity-50`}
                  title={isRecording ? 'Stop' : 'Tap or hold to record voice'}
                  aria-label={isRecording ? 'Stop' : 'Tap or hold to record voice'}
                >
                  {transcribing ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : isRecording ? (
                    <Square className="w-4 h-4 fill-current" />
                  ) : (
                    <Mic className="w-4 h-4" />
                  )}
                </button>

                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isBusy || isRecording}
                  title="Capture or upload photo"
                  aria-label="Capture or upload photo"
                  className="flex-shrink-0 w-9 h-9 rounded-full bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 flex items-center justify-center transition-colors disabled:opacity-40"
                >
                  <Camera className="w-4 h-4" />
                </button>

                <input
                  type="text"
                  value={text}
                  onChange={e => setText(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && !isBusy && !isRecording && sendText()}
                  placeholder={PLACEHOLDERS[lang] || t('voice_placeholder')}
                  disabled={isBusy || isRecording}
                  className="flex-1 min-w-0 rounded-full border border-gray-200 px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-green-400"
                />

                <button
                  type="button"
                  onClick={sendText}
                  disabled={(!text.trim() && !selectedImage) || isBusy || isRecording}
                  aria-label="Send message"
                  className="flex-shrink-0 w-9 h-9 rounded-full bg-green-600 text-white flex items-center justify-center hover:bg-green-500 disabled:opacity-40 transition-colors"
                >
                  <Send className="w-4 h-4" />
                </button>
              </div>
              {isRecording ? (
                <div className="mt-2 flex items-center justify-between gap-2 rounded-xl bg-red-50 border border-red-200 px-2.5 py-1.5 text-xs">
                  <div className="flex items-center gap-1.5 text-red-700 font-semibold min-w-0">
                    <span className="inline-block w-2 h-2 rounded-full bg-red-600 animate-ping shrink-0" />
                    <span className="truncate">
                      Recording... ({recordingSeconds}s / {RECORDING_CAP_SECONDS}s)
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={stopRecording}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-red-600 hover:bg-red-700 text-white text-[11px] font-bold shadow-2xs transition-colors"
                      aria-label="Stop"
                    >
                      <Square className="w-2.5 h-2.5 fill-current" />
                      <span>Stop &amp; Send</span>
                    </button>
                    <button
                      type="button"
                      onClick={cancelRecording}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-white hover:bg-gray-100 text-gray-700 border border-gray-300 text-[11px] font-semibold transition-colors"
                      aria-label="Cancel recording"
                    >
                      <X className="w-3 h-3" />
                      <span>Cancel</span>
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-center text-xs mt-1.5 text-gray-400">
                  {transcribing
                    ? 'Transcribing audio via Sarvam saaras:v4…'
                    : 'Tap or hold mic, or type · Sarvam saaras:v4 + Live Gemini'}
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  )
}
