import React, { useState, useRef, useEffect } from 'react'
import {
  Send, Mic, Square, Camera, Play, Pause, Volume2, Bot,
  CheckCircle, RefreshCw, X, Sparkles, MapPin, CornerDownRight
} from 'lucide-react'
import { whatsappApi } from '../api/client'

const SIM_PHONE = '919876543210'

const LANG_LABELS = {
  'kn-IN': 'Kannada',
  'hi-IN': 'Hindi',
  'te-IN': 'Telugu',
  'ta-IN': 'Tamil',
  'mr-IN': 'Marathi',
  'ml-IN': 'Malayalam',
  'bn-IN': 'Bengali',
  'gu-IN': 'Gujarati',
  'pa-IN': 'Punjabi',
  'en-IN': 'English',
}

const PIPELINE_STAGES = [
  { key: 'hi', label: '1. Hi' },
  { key: 'location', label: '2. Location' },
  { key: 'language', label: '3. Language' },
  { key: 'rtc', label: '4. RTC / Land' },
  { key: 'completed', label: '5. Schemes & AI' },
]

function getPipelineIndex(step) {
  if (!step) return 0
  if (step === 'awaiting_location') return 1
  if (step === 'awaiting_language_confirm' || step === 'awaiting_custom_language') return 2
  if (step === 'awaiting_rtc_ownership' || step === 'awaiting_land_extent' || step === 'awaiting_fruits_id') return 3
  if (step === 'completed') return 4
  return 0
}

function detectAudioDataUrl(base64Audio) {
  if (!base64Audio) return ''
  if (base64Audio.startsWith('data:')) return base64Audio
  let mime = 'audio/mpeg'
  if (base64Audio.startsWith('UklGR')) mime = 'audio/wav'
  else if (base64Audio.startsWith('T2dn')) mime = 'audio/ogg'
  return `data:${mime};base64,${base64Audio}`
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => {
      const result = String(reader.result || '')
      resolve(result.includes(',') ? result.split(',')[1] : result)
    }
    reader.onerror = reject
    reader.readAsDataURL(blob)
  })
}

const INITIAL_WELCOME_MESSAGE = {
  id: 'welcome',
  sender: 'bot',
  type: 'text',
  text:
    '🌿 *KrishiMitra WhatsApp Onboarding Simulator*\n\n' +
    'Follow the sequential onboarding pipeline:\n' +
    '*Hi → Location → Language → RTC / Land Records → Eligible Schemes & AI Advisory*\n\n' +
    'Send *"Hi"* (or tap *Say Hi* above) to begin.',
  time: 'Just now',
}

export default function WhatsAppSimulatorModal({ isOpen, onClose }) {
  const [messages, setMessages] = useState([INITIAL_WELCOME_MESSAGE])
  const [onboardingStep, setOnboardingStep] = useState(null)
  const [inputText, setInputText] = useState('')
  const [loading, setLoading] = useState(false)
  const [activeAudioId, setActiveAudioId] = useState(null)
  const [isRecording, setIsRecording] = useState(false)

  const messagesEndRef = useRef(null)
  const audioPlayerRef = useRef(null)
  const fileInputRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  useEffect(() => {
    return () => {
      if (audioPlayerRef.current) {
        audioPlayerRef.current.pause()
      }
    }
  }, [])

  if (!isOpen) return null

  const handlePlayAudio = (msgId, base64Audio) => {
    if (activeAudioId === msgId) {
      if (audioPlayerRef.current) {
        audioPlayerRef.current.pause()
      }
      setActiveAudioId(null)
      return
    }

    try {
      if (audioPlayerRef.current) {
        audioPlayerRef.current.pause()
      }
      const audioUrl = detectAudioDataUrl(base64Audio)
      const audio = new Audio(audioUrl)
      audioPlayerRef.current = audio
      setActiveAudioId(msgId)
      audio.onended = () => setActiveAudioId(null)
      audio.onerror = () => setActiveAudioId(null)
      audio.play().catch(() => setActiveAudioId(null))
    } catch {
      setActiveAudioId(null)
    }
  }

  const handleSendMessage = async (payloadOverride = null, displayOverride = null) => {
    const textToSend = payloadOverride
      ? (displayOverride || payloadOverride.displayText || payloadOverride.text || payloadOverride.caption || '')
      : inputText.trim()
    if (!textToSend && !payloadOverride) return

    const userMsgId = 'user_' + Date.now()
    const newMsg = {
      id: userMsgId,
      sender: 'user',
      type: payloadOverride?.type || 'text',
      text: textToSend,
      caption: payloadOverride?.caption,
      imagePreview: payloadOverride?.imagePreview,
      isAudio: payloadOverride?.type === 'audio',
      isLocation: payloadOverride?.type === 'location',
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    }

    setMessages(prev => [...prev, newMsg])
    if (!payloadOverride) setInputText('')
    setLoading(true)

    try {
      let apiPayload = {}
      if (payloadOverride) {
        const { displayText, imagePreview, ...rest } = payloadOverride
        apiPayload = { from: SIM_PHONE, ...rest }
      } else {
        apiPayload = {
          type: 'text',
          text: textToSend,
          from: SIM_PHONE,
        }
      }

      const res = await whatsappApi.simulate(apiPayload)
      const data = res.data?.result || {}

      if (data.whatsapp_onboarding_step !== undefined) {
        setOnboardingStep(data.whatsapp_onboarding_step)
      }

      const botMsgId = 'bot_' + Date.now()
      const botMsg = {
        id: botMsgId,
        sender: 'bot',
        type: data.type || 'text',
        text: data.reply_text || data.summary_text || 'ಧನ್ಯವಾದಗಳು. ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಸ್ವೀಕರಿಸಲಾಗಿದೆ.',
        confirmationText: data.confirmation_text || null,
        audioBase64: data.reply_audio_base64 || null,
        hasVoice: Boolean(data.voice || data.reply_audio_base64),
        language: data.language || data.suggested_lang || null,
        interactive: data.interactive || null,
        selectedButtonId: null,
        scanResult: data.scan_result || null,
        onboardingStep: data.whatsapp_onboarding_step || onboardingStep,
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      }

      setMessages(prev => [...prev, botMsg])
    } catch {
      setMessages(prev => [
        ...prev,
        {
          id: 'bot_err_' + Date.now(),
          sender: 'bot',
          text: '⚠️ Advisory simulator error. Please verify backend service.',
          time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleInteractiveButtonClick = (msgId, btn) => {
    if (loading) return
    const btnId = btn?.reply?.id
    const btnTitle = btn?.reply?.title || btnId
    if (!btnId) return

    setMessages(prev =>
      prev.map(m => (m.id === msgId ? { ...m, selectedButtonId: btnId } : m))
    )

    handleSendMessage(
      {
        type: 'interactive',
        button_id: btnId,
        interactive: {
          type: 'button_reply',
          button_reply: { id: btnId, title: btnTitle },
        },
        from: SIM_PHONE,
      },
      btnTitle
    )
  }

  const handleResetChat = async () => {
    if (audioPlayerRef.current) {
      audioPlayerRef.current.pause()
      setActiveAudioId(null)
    }
    setMessages([INITIAL_WELCOME_MESSAGE])
    setOnboardingStep(null)
    await handleSendMessage({ type: 'text', text: 'reset', from: SIM_PHONE }, 'reset')
  }

  const handleImageFileSelected = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    try {
      const base64Data = await blobToBase64(file)
      const previewUrl = URL.createObjectURL(file)
      const caption =
        onboardingStep === 'awaiting_land_extent'
          ? 'My Bhoomi RTC (Pahani) document'
          : 'Analyze this farm photo'
      await handleSendMessage(
        {
          type: 'image',
          caption,
          image_base64: base64Data,
          imagePreview: previewUrl,
          from: SIM_PHONE,
        },
        `📷 ${file.name}`
      )
    } catch {
      // ignore read failure
    }
  }

  const handleToggleMicRecording = async () => {
    if (isRecording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop()
      setIsRecording(false)
      return
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      // Fallback to a stage-appropriate simulated voice note when mic API is unavailable
      const fallbackText =
        onboardingStep === 'awaiting_location'
          ? 'Shivamogga, Karnataka'
          : onboardingStep === 'awaiting_custom_language'
            ? 'Tamil'
            : onboardingStep === 'awaiting_land_extent'
              ? '3 acres 10 guntas'
              : 'ಭತ್ತದ ರೋಗದ ಬಗ್ಗೆ ಸಲಹೆ ನೀಡಿ'
      await handleSendMessage(
        {
          type: 'audio',
          simulated_transcript: fallbackText,
          from: SIM_PHONE,
        },
        `🎤 Voice Note: "${fallbackText}"`
      )
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const recorder = new MediaRecorder(stream)
      audioChunksRef.current = []
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data)
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach(t => t.stop())
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' })
        const b64 = await blobToBase64(blob)
        await handleSendMessage(
          {
            type: 'audio',
            audio_base64: b64,
            from: SIM_PHONE,
          },
          '🎤 Recorded Voice Note'
        )
      }
      mediaRecorderRef.current = recorder
      recorder.start()
      setIsRecording(true)
    } catch {
      setIsRecording(false)
    }
  }

  const handleSamplePreset = async (preset) => {
    if (preset.type === 'upload_image') {
      fileInputRef.current?.click()
      return
    }
    if (preset.type === 'text') {
      handleSendMessage({ type: 'text', text: preset.text, from: SIM_PHONE })
    } else if (preset.type === 'audio') {
      handleSendMessage(
        {
          type: 'audio',
          simulated_transcript: preset.transcript,
          from: SIM_PHONE,
        },
        `🎤 Voice Note: "${preset.transcript}"`
      )
    } else if (preset.type === 'location') {
      handleSendMessage(
        {
          type: 'location',
          latitude: preset.latitude,
          longitude: preset.longitude,
          location_name: preset.location_name,
          from: SIM_PHONE,
        },
        `📍 GPS Pin: ${preset.location_name}`
      )
    } else if (preset.type === 'image') {
      try {
        setLoading(true)
        const fetchRes = await fetch(preset.sample)
        const blob = await fetchRes.blob()
        const base64Data = await blobToBase64(blob)
        setLoading(false)
        handleSendMessage({
          type: 'image',
          caption: preset.caption,
          image_base64: base64Data,
          imagePreview: preset.sample,
          from: SIM_PHONE,
        })
      } catch {
        setLoading(false)
        handleSendMessage({
          type: 'image',
          caption: preset.caption,
          from: SIM_PHONE,
        })
      }
    }
  }

  const getStageQuickPresets = () => {
    if (!onboardingStep || onboardingStep === 'awaiting_location') {
      return [
        { label: 'Say Hi', type: 'text', text: 'Hi' },
        { label: '🎤 Shivamogga, KA', type: 'audio', transcript: 'I am from Shivamogga, Karnataka' },
        { label: '📍 GPS: Pune, MH', type: 'location', latitude: 18.5204, longitude: 73.8567, location_name: 'Pune, Maharashtra' },
        { label: 'Hassan, Karnataka', type: 'text', text: 'Hassan, Karnataka' },
      ]
    }
    if (onboardingStep === 'awaiting_language_confirm' || onboardingStep === 'awaiting_custom_language') {
      return [
        { label: '🎤 Tamil (தமிழ்)', type: 'audio', transcript: 'தமிழ்' },
        { label: '🎤 Hindi (हिन्दी)', type: 'audio', transcript: 'हिन्दी' },
        { label: '🎤 Kannada (ಕನ್ನಡ)', type: 'audio', transcript: 'ಕನ್ನಡ' },
        { label: 'Reset', type: 'text', text: 'reset' },
      ]
    }
    if (
      onboardingStep === 'awaiting_rtc_ownership' ||
      onboardingStep === 'awaiting_land_extent' ||
      onboardingStep === 'awaiting_fruits_id'
    ) {
      return [
        { label: '🎤 3 acres 10 guntas', type: 'audio', transcript: '3 acres 10 guntas' },
        { label: '2.5 acres', type: 'text', text: '2.5 acres' },
        { label: '📷 Bhoomi RTC Photo', type: 'upload_image' },
        { label: 'Reset', type: 'text', text: 'reset' },
      ]
    }
    return [
      { label: 'My Schemes', type: 'text', text: 'my schemes' },
      { label: 'Paddy Price', type: 'text', text: "What is today's paddy price in Davangere APMC?" },
      { label: 'Areca Advisory', type: 'text', text: 'ಅಡಿಕೆ ತೋಟಕ್ಕೆ ಈಗ ಯಾವ ಗೊಬ್ಬರ ಹಾಕಬೇಕು?' },
      { label: 'Leaf Blight Photo', type: 'image', caption: 'Leaf spots disease on tomato', sample: '/samples/sample_leaf_blight.jpg' },
      { label: 'Fertilizer Bottle', type: 'image', caption: 'Check fertilizer dosage per acre', sample: '/samples/sample_pesticide.jpg' },
      { label: 'Reset', type: 'text', text: 'reset' },
    ]
  }

  const activeStageIdx = getPipelineIndex(onboardingStep)
  const quickPresets = getStageQuickPresets()

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4 bg-black/60 backdrop-blur-xs">
      <div className="bg-[#EFEAE2] w-full max-w-md h-[92vh] max-h-[760px] rounded-2xl shadow-2xl flex flex-col overflow-hidden border border-gray-300">

        {/* Top Bar (WhatsApp Green Header) */}
        <div className="bg-[#075E54] text-white px-3 py-2.5 flex items-center justify-between shadow shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="relative shrink-0">
              <div className="w-9 h-9 rounded-full bg-[#128C7E] flex items-center justify-center text-white border border-white/20">
                <Bot className="w-5 h-5" />
              </div>
              <span className="absolute bottom-0 right-0 w-2.5 h-2.5 bg-green-400 border-2 border-[#075E54] rounded-full" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold truncate leading-tight flex items-center gap-1.5">
                KrishiMitra Bot
                <span className="text-[10px] bg-green-600/60 px-1 rounded font-normal">WhatsApp AI</span>
              </h2>
              <p className="text-[10px] text-green-200 truncate leading-tight">
                Meta Cloud API v26.0 · +{SIM_PHONE.slice(0, 2)} {SIM_PHONE.slice(2, 7)} {SIM_PHONE.slice(7)}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <button
              onClick={handleResetChat}
              disabled={loading}
              className="p-1.5 hover:bg-white/10 rounded-full text-white/80 hover:text-white transition-colors"
              title="Restart onboarding (reset)"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 hover:bg-white/10 rounded-full text-white/80 hover:text-white transition-colors"
              title="Close simulator"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Sequential Onboarding Pipeline Indicator */}
        <div className="bg-[#054C44] text-white px-2.5 py-1.5 flex items-center justify-between gap-1 overflow-x-auto shrink-0 border-t border-white/10">
          {PIPELINE_STAGES.map((st, idx) => {
            const isDone = idx < activeStageIdx || (onboardingStep === 'completed' && idx === 4)
            const isActive = idx === activeStageIdx && onboardingStep !== 'completed'
            return (
              <span
                key={st.key}
                className={`text-[10px] px-1.5 py-0.5 rounded-full whitespace-nowrap font-medium transition-colors ${
                  isDone
                    ? 'bg-emerald-500/30 text-emerald-100 border border-emerald-400/40'
                    : isActive
                      ? 'bg-amber-400 text-gray-900 font-bold'
                      : 'text-white/60'
                }`}
              >
                {st.label}
              </span>
            )
          })}
        </div>

        {/* Quick Sample Presets Tray */}
        <div className="bg-[#f0f2f5] border-b border-gray-200 px-2.5 py-1.5 flex items-center gap-1.5 overflow-x-auto shrink-0">
          <span className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider shrink-0 flex items-center gap-0.5">
            <Sparkles className="w-3 h-3 text-amber-500" /> Quick:
          </span>
          <div className="flex items-center gap-1.5 flex-nowrap">
            {quickPresets.map((sc, idx) => (
              <button
                key={idx}
                onClick={() => handleSamplePreset(sc)}
                disabled={loading}
                className="px-2 py-0.5 text-[11px] rounded-full bg-white border border-gray-300 hover:border-green-600 hover:text-green-700 hover:bg-green-50 text-gray-700 whitespace-nowrap transition-colors shrink-0 shadow-2xs font-medium"
              >
                {sc.label}
              </button>
            ))}
          </div>
        </div>

        {/* Chat Messages Body */}
        <div className="flex-1 p-3 overflow-y-auto space-y-2.5">
          {messages.map((m) => {
            const isUser = m.sender === 'user'
            const langLabel = LANG_LABELS[m.language] || m.language || 'Voice Note'
            const replyButtons = m.interactive?.action?.buttons || []
            return (
              <div
                key={m.id}
                className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
              >
                <div
                  className={`max-w-[88%] rounded-lg px-3 py-2 shadow-xs text-xs leading-relaxed relative ${
                    isUser
                      ? 'bg-[#E7FFDB] text-gray-800 rounded-tr-none'
                      : 'bg-white text-gray-800 rounded-tl-none border border-gray-200'
                  }`}
                >
                  {/* Photo Preview if image message */}
                  {m.imagePreview && (
                    <div className="mb-1.5 rounded overflow-hidden border border-black/10">
                      <img src={m.imagePreview} alt="attachment" className="w-full max-h-36 object-cover" />
                    </div>
                  )}

                  {/* User audio / location note indicator */}
                  {m.isAudio && (
                    <div className="flex items-center gap-1.5 font-medium text-emerald-800">
                      <Mic className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                      <span>{m.text}</span>
                    </div>
                  )}

                  {m.isLocation && (
                    <div className="flex items-center gap-1.5 font-medium text-emerald-800">
                      <MapPin className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                      <span>{m.text}</span>
                    </div>
                  )}

                  {/* Optional language confirmation banner when advancing to RTC */}
                  {m.confirmationText && (
                    <div className="mb-2 pb-1.5 border-b border-emerald-100 text-emerald-800 font-medium whitespace-pre-wrap">
                      {m.confirmationText}
                    </div>
                  )}

                  {/* Message body text */}
                  {!m.isAudio && !m.isLocation && (
                    <div className="whitespace-pre-wrap font-sans break-words">
                      {m.text}
                    </div>
                  )}

                  {/* Voice reply player bubble */}
                  {m.hasVoice && m.audioBase64 && (
                    <div className="mt-2 pt-2 border-t border-gray-200/80 flex items-center justify-between gap-2 bg-emerald-50/70 p-1.5 rounded-md">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <Volume2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                        <span className="text-[10px] font-semibold text-emerald-800 truncate">
                          Voice Note ({langLabel})
                        </span>
                      </div>
                      <button
                        onClick={() => handlePlayAudio(m.id, m.audioBase64)}
                        className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-medium text-[10px] flex items-center gap-1 shrink-0 transition-colors"
                      >
                        {activeAudioId === m.id ? (
                          <><Pause className="w-3 h-3" /> Pause</>
                        ) : (
                          <><Play className="w-3 h-3" /> Play Audio</>
                        )}
                      </button>
                    </div>
                  )}

                  {/* Interactive Reply Buttons (<= 3 WhatsApp buttons) */}
                  {replyButtons.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-gray-200 flex flex-col gap-1.5">
                      {replyButtons.map((btn) => {
                        const btnId = btn?.reply?.id
                        const btnTitle = btn?.reply?.title
                        const isSelected = m.selectedButtonId === btnId
                        const isDisabled = loading || Boolean(m.selectedButtonId)
                        return (
                          <button
                            key={btnId}
                            type="button"
                            disabled={isDisabled}
                            onClick={() => handleInteractiveButtonClick(m.id, btn)}
                            className={`w-full py-1.5 px-2.5 rounded-md text-xs font-semibold flex items-center justify-center gap-1.5 border transition-colors ${
                              isSelected
                                ? 'bg-[#128C7E] text-white border-[#128C7E]'
                                : isDisabled
                                  ? 'bg-gray-50 text-gray-400 border-gray-200 cursor-not-allowed'
                                  : 'bg-[#f8fafc] hover:bg-emerald-50 text-[#075E54] border-emerald-200 shadow-2xs'
                            }`}
                          >
                            <CornerDownRight className="w-3 h-3 shrink-0" />
                            <span>{btnTitle}</span>
                          </button>
                        )
                      })}
                    </div>
                  )}

                  <div className="flex items-center justify-end gap-1 mt-1 text-[9px] text-gray-400">
                    <span>{m.time}</span>
                    {isUser && <CheckCircle className="w-2.5 h-2.5 text-blue-500" />}
                  </div>
                </div>
              </div>
            )
          })}

          {loading && (
            <div className="flex items-center gap-2 text-xs text-gray-500 bg-white border border-gray-200 px-3 py-1.5 rounded-lg max-w-[65%] shadow-2xs">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>KrishiMitra AI is replying…</span>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Hidden Image File Input for Bhoomi RTC / Crop Photos */}
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          onChange={handleImageFileSelected}
          className="hidden"
        />

        {/* Input Bar */}
        <div className="bg-[#f0f2f5] px-2.5 py-2 flex items-center gap-1.5 border-t border-gray-300 shrink-0">
          <button
            type="button"
            disabled={loading}
            onClick={() => fileInputRef.current?.click()}
            className="p-1.5 text-gray-500 hover:text-green-700 hover:bg-gray-200 rounded-full transition-colors shrink-0"
            title="Upload Bhoomi RTC or Crop Photo"
          >
            <Camera className="w-5 h-5" />
          </button>

          <button
            type="button"
            disabled={loading}
            onClick={handleToggleMicRecording}
            className={`p-1.5 rounded-full transition-colors shrink-0 ${
              isRecording
                ? 'bg-red-500 text-white animate-pulse'
                : 'text-gray-500 hover:text-green-700 hover:bg-gray-200'
            }`}
            title={isRecording ? 'Stop & Send Voice Note' : 'Record Voice Note'}
          >
            {isRecording ? <Square className="w-4 h-4" /> : <Mic className="w-5 h-5" />}
          </button>

          <input
            type="text"
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
            placeholder={
              onboardingStep === 'awaiting_location'
                ? 'Type village, district, or state...'
                : onboardingStep === 'awaiting_custom_language'
                  ? 'Type language (e.g. Tamil, Hindi)...'
                  : onboardingStep === 'awaiting_land_extent'
                    ? 'Acres & Guntas (e.g. 3 acres 10 guntas)...'
                    : 'Type WhatsApp message (or "hi" / "reset")...'
            }
            disabled={loading}
            className="flex-1 bg-white border border-gray-300 rounded-full px-3.5 py-1.5 text-xs text-gray-800 placeholder-gray-400 focus:outline-none focus:ring-1 focus:ring-green-600 min-w-0"
          />

          <button
            onClick={() => handleSendMessage()}
            disabled={loading || !inputText.trim()}
            className="w-8 h-8 rounded-full bg-[#128C7E] hover:bg-[#075E54] text-white flex items-center justify-center shrink-0 disabled:opacity-40 transition-colors shadow-2xs"
            title="Send"
          >
            <Send className="w-3.5 h-3.5 ml-0.5" />
          </button>
        </div>

      </div>
    </div>
  )
}
