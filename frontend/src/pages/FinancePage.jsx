import React, { useState, useEffect, useRef } from 'react'
import {
  Wallet, DollarSign, TrendingUp, TrendingDown, Plus, Trash2,
  Calendar, Layers, CheckCircle2, AlertTriangle, ArrowRight,
  ShieldCheck, Droplets, SunMedium, Landmark, Award, BookOpen,
  PieChart as PieIcon, BarChart3, HelpCircle, FileText, ChevronRight,
  PiggyBank, Star, Sparkles, X, Camera, Mic, Square, Loader2, Volume2
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  Legend, ResponsiveContainer, Cell
} from 'recharts'
import { financeApi, successRatesApi, ledgerApi, voiceApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import { compressImage } from '../utils/compressImage'
import {
  isMobileOrTouchDevice,
  getAudioFileExtension,
  createAudioMediaRecorder,
  requestMicrophoneStream,
  formatMicError,
} from '../utils/audioCapture'
import MoneyManagementTab from '../components/MoneyManagementTab'
import RateReviewModal from '../components/RateReviewModal'
import SuccessRateBadge from '../components/SuccessRateBadge'
import { buildLocalizedVoicePrompt } from '../utils/formatters'
import {
  enqueueMutation,
  generateClientMutationId,
  isNetworkError,
  subscribeOfflineQueue,
} from '../utils/offlineQueue'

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

export default function FinancePage({ onAskVoice, farmerProfile = null }) {
  const { t, lang, getCommodityName, getMonthLabel } = useI18n()
  const { location } = useLocationContext()
  const shortLang = String(lang || 'en').split('-')[0].toLowerCase()

  const localizeCropOrArea = (name) => {
    const trimmed = String(name || '').trim()
    if (!trimmed) return ''
    if (trimmed === 'General/Household') {
      return t('finance_cat_general_household', 'General / Household')
    }
    if (trimmed === 'Dairy') {
      return t('finance_cat_dairy', 'Dairy')
    }
    return getCommodityName(trimmed)
  }

  const localizeLedgerCategory = (cat) => {
    const key = String(cat || '').trim().toLowerCase()
    const map = {
      dairy: ['finance_cat_dairy', 'Dairy'],
      crop_sales: ['finance_cat_crop_sales', 'Crop Sales'],
      cultivation: ['finance_cat_cultivation', 'Cultivation'],
      irrigation: ['finance_cat_irrigation', 'Irrigation'],
      harvest: ['finance_cat_harvest', 'Harvest'],
      household: ['finance_cat_household', 'Household'],
    }
    if (map[key]) {
      return t(map[key][0], map[key][1])
    }
    return String(cat || '').replace('_', ' ')
  }

  const localizeChartMonth = (label) => {
    if (!label) return ''
    const parts = String(label).trim().split(/\s+/)
    if (parts.length > 1) {
      return `${getMonthLabel(parts[0])} ${parts.slice(1).join(' ')}`
    }
    return getMonthLabel(label)
  }
  const [activeSubTab, setActiveSubTab] = useState('balancesheet') // 'balancesheet', 'comparator', 'advisory', 'wealth'
  
  // Ledger / Balance Sheet State
  const [balanceSheetData, setBalanceSheetData] = useState(null)
  const [ledgerEntries, setLedgerEntries] = useState([])
  const [pendingReviews, setPendingReviews] = useState([])
  const [monthlyChart, setMonthlyChart] = useState([])
  const [loadingLedger, setLoadingLedger] = useState(true)
  const [filterCrop, setFilterCrop] = useState('All')
  const [filterType, setFilterType] = useState('All')

  // Product / Service Catalog & Expense-to-Review Trigger State
  const [catalogEntities, setCatalogEntities] = useState([])
  const [justSavedReviewPrompt, setJustSavedReviewPrompt] = useState(null)
  const [reviewModalTarget, setReviewModalTarget] = useState(null)
  const [reviewSuccessNotice, setReviewSuccessNotice] = useState(null)

  // New Transaction Modal State
  const [showAddModal, setShowAddModal] = useState(false)
  const [newEntry, setNewEntry] = useState({
    entry_date: new Date().toISOString().slice(0, 10),
    crop_tag: 'Paddy',
    entry_type: 'expense',
    category: 'cultivation',
    sub_category: 'Seeds & Nursery',
    description: '',
    amount: '',
    notes: '',
    entity_id: '',
    product_or_provider_name: '',
  })
  const [addingEntry, setAddingEntry] = useState(false)
  const [detectedProducts, setDetectedProducts] = useState([])
  const [unreadableCount, setUnreadableCount] = useState(0)
  const [usedPhotoScan, setUsedPhotoScan] = useState(false)
  const [usedVoice, setUsedVoice] = useState(false)
  const [scanningPhoto, setScanningPhoto] = useState(false)
  const [scanNotice, setScanNotice] = useState(null)
  const [isRecordingVoice, setIsRecordingVoice] = useState(false)
  const [transcribingVoice, setTranscribingVoice] = useState(false)
  const [voiceTranscript, setVoiceTranscript] = useState('')
  const [expenseSavedToast, setExpenseSavedToast] = useState(null)

  const photoInputRef = useRef(null)
  const voiceRecorderRef = useRef(null)
  const voiceStreamRef = useRef(null)
  const voiceChunksRef = useRef([])
  const voiceSpeechRef = useRef(null)
  const voiceBrowserTranscriptRef = useRef('')
  const wantVoiceRecordRef = useRef(false)
  const voiceCancelledRef = useRef(false)
  const confirmAudioRef = useRef(null)

  // Crop Comparator State
  const [selectedSoil, setSelectedSoil] = useState('Red Sandy Loam')
  const [comparatorTemp, setComparatorTemp] = useState(27.0)
  const [farmerCrops, setFarmerCrops] = useState([])
  const [recommendedAlternatives, setRecommendedAlternatives] = useState([])
  const [allBenchmarks, setAllBenchmarks] = useState([])
  const [showAllBenchmarks, setShowAllBenchmarks] = useState(true)
  const [availableSoils, setAvailableSoils] = useState([])
  const [availableSoilsLocalized, setAvailableSoilsLocalized] = useState({})
  const [localizedSelectedSoil, setLocalizedSelectedSoil] = useState('')
  const [comparatorLoading, setComparatorLoading] = useState(false)

  // Credit Advisory State
  const [advisoryData, setAdvisoryData] = useState(null)
  const [advisoryLoading, setAdvisoryLoading] = useState(false)
  const [activeCreditPillar, setActiveCreditPillar] = useState('kcc')

  // Interactive Loan Calculator inside advisory (RBI KCC Directions, 2026 — eff. Jan 1, 2027)
  const [calcAcreage, setCalcAcreage] = useState(() => {
    const rtcAcres = Number(farmerProfile?.total_acres ?? farmerProfile?.land_acres)
    return Number.isFinite(rtcAcres) && rtcAcres > 0 ? rtcAcres : 2.0
  })
  const [calcCropType, setCalcCropType] = useState('Paddy')
  const [calcPromptPay, setCalcPromptPay] = useState(true)
  const [kccAlliedLimit, setKccAlliedLimit] = useState(0)
  const [kccIncludeInsurance, setKccIncludeInsurance] = useState(false)
  const [kccInsurancePremium, setKccInsurancePremium] = useState(3500)
  const [kccResult, setKccResult] = useState(null)
  const [kccLoading, setKccLoading] = useState(false)
  const [kccError, setKccError] = useState(null)
  const kccAcreageTouchedRef = useRef(false)

  // Sync default acreage from farmer's RTC profile if loaded after mount
  useEffect(() => {
    if (kccAcreageTouchedRef.current) return
    const rtcAcres = Number(farmerProfile?.total_acres ?? farmerProfile?.land_acres)
    if (Number.isFinite(rtcAcres) && rtcAcres > 0) {
      setCalcAcreage(rtcAcres)
    }
  }, [farmerProfile?.total_acres, farmerProfile?.land_acres])

  // Refresh ledger automatically when offline mutations finish syncing
  useEffect(() => {
    return subscribeOfflineQueue(({ syncedTypes }) => {
      if (Array.isArray(syncedTypes) && syncedTypes.includes('finance_entry')) {
        setExpenseSavedToast('Offline ledger entry synced successfully.')
        setTimeout(() => setExpenseSavedToast(null), 5000)
        fetchLedger()
      }
    })
  }, [])

  // Fetch ledger data
  useEffect(() => {
    fetchLedger()
  }, [filterCrop, filterType, lang])

  useEffect(() => {
    successRatesApi.getSuccessRates({ limit: 100 })
      .then((res) => setCatalogEntities(res.data?.items || []))
      .catch(() => {})
  }, [])

  const fetchLedger = () => {
    setLoadingLedger(true)
    financeApi.getLedger(filterCrop, filterType, lang)
      .then(res => {
        setBalanceSheetData(res.data.balance_sheet)
        setLedgerEntries(res.data.entries || [])
        setPendingReviews(res.data.pending_reviews || [])
        setMonthlyChart(res.data.monthly_chart || [])
        setLoadingLedger(false)
      })
      .catch(() => setLoadingLedger(false))
  }

  // Fetch profit comparator
  useEffect(() => {
    if (activeSubTab === 'comparator') {
      setComparatorLoading(true)
      financeApi.getProfitComparison(selectedSoil, comparatorTemp, lang)
        .then(res => {
          setFarmerCrops(res.data.farmer_crops || [])
          setRecommendedAlternatives(res.data.recommended_alternatives || [])
          setAllBenchmarks(res.data.all_benchmarks || res.data.recommended_alternatives || [])
          setAvailableSoils(res.data.available_soils || [])
          setAvailableSoilsLocalized(res.data.available_soils_localized || {})
          setLocalizedSelectedSoil(res.data.localized_selected_soil || '')
          setComparatorLoading(false)
        })
        .catch(() => setComparatorLoading(false))
    }
  }, [activeSubTab, selectedSoil, comparatorTemp, lang])

  // Fetch advisory data
  useEffect(() => {
    if (activeSubTab === 'advisory') {
      setAdvisoryLoading(true)
      financeApi.getAdvisory(lang)
        .then(res => {
          setAdvisoryData(res.data)
          setAdvisoryLoading(false)
        })
        .catch(() => setAdvisoryLoading(false))
    }
  }, [activeSubTab, lang])

  // Fetch RBI KCC Directions 2026 (eff. Jan 1, 2027) breakdown from backend
  useEffect(() => {
    if (activeSubTab !== 'advisory' || activeCreditPillar !== 'kcc' || !advisoryData) return
    const kccPillar = (advisoryData.credit_pillars || []).find((p) => p.id === 'kcc')
    const scaleMap = kccPillar?.calculator_defaults?.scale_per_acre || {}
    const scalePerAcre = scaleMap[calcCropType] || 34000
    const rtcOwnership = farmerProfile?.ownership_type || farmerProfile?.rtc_ownership_type || undefined

    let cancelled = false
    const timer = setTimeout(() => {
      setKccLoading(true)
      setKccError(null)
      financeApi
        .calculateKcc({
          crop: calcCropType === 'Areca' ? 'Arecanut' : calcCropType,
          acres: Number(calcAcreage) > 0 ? Number(calcAcreage) : 0,
          scale_of_finance_per_acre: scalePerAcre,
          allied_limit: Math.max(0, Number(kccAlliedLimit) || 0),
          insurance_premium: kccIncludeInsurance ? Math.max(0, Number(kccInsurancePremium) || 0) : 0,
          farmer_consent_insurance: kccIncludeInsurance,
          language: lang,
          ...(rtcOwnership ? { ownership_type: rtcOwnership } : {}),
        })
        .then((res) => {
          if (cancelled) return
          setKccResult(res.data || null)
          setKccLoading(false)
        })
        .catch(() => {
          if (cancelled) return
          setKccError(t('finance_kcc_error_fallback', 'Unable to fetch live KCC 2027 breakdown. Showing estimated figures.'))
          setKccLoading(false)
        })
    }, 180)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [
    activeSubTab,
    activeCreditPillar,
    advisoryData,
    calcCropType,
    calcAcreage,
    kccAlliedLimit,
    kccIncludeInsurance,
    kccInsurancePremium,
    farmerProfile?.ownership_type,
    farmerProfile?.rtc_ownership_type,
    lang,
  ])

  const EQUIPMENT_SUBCATEGORIES = ['Machinery', 'Tools', 'Water Pumps', 'Service Providers']
  const isEquipmentOrServiceSubcat =
    newEntry.entry_type === 'expense' && EQUIPMENT_SUBCATEGORIES.includes(newEntry.sub_category)

  const bcpLang = LANG_BCP47[lang] || 'en-IN'

  const resetCaptureState = () => {
    setDetectedProducts([])
    setUnreadableCount(0)
    setUsedPhotoScan(false)
    setUsedVoice(false)
    setScanningPhoto(false)
    setScanNotice(null)
    setVoiceTranscript('')
    setIsRecordingVoice(false)
    setTranscribingVoice(false)
    wantVoiceRecordRef.current = false
  }

  const speakExpenseConfirmation = async (amountVal, cropVal, productsList) => {
    const names = (productsList || []).map((p) => p.product_name).filter(Boolean).slice(0, 4).join(', ')
    if (!names) return
    const amtFormatted = Number(amountVal || 0).toLocaleString('en-IN')
    const confirmText =
      lang === 'kn'
        ? `${cropVal} ಬೆಳೆಗೆ ${amtFormatted} ರೂಪಾಯಿ ಉಳಿಸಲಾಗಿದೆ — ${names} ಪತ್ತೆಯಾಗಿದೆ.`
        : `Saved ₹${amtFormatted} for ${cropVal} — detected ${names}.`
    setExpenseSavedToast(confirmText)
    setTimeout(() => setExpenseSavedToast(null), 6000)

    const fallbackBrowserSpeak = () => {
      try {
        if (typeof window !== 'undefined' && window.speechSynthesis) {
          window.speechSynthesis.cancel()
          const utter = new SpeechSynthesisUtterance(confirmText)
          utter.lang = bcpLang
          window.speechSynthesis.speak(utter)
        }
      } catch {
        // ignore browser speech errors
      }
    }

    try {
      const ttsRes = await voiceApi.tts(confirmText, bcpLang)
      const b64 = ttsRes?.data?.audio_base64
      const mime = ttsRes?.data?.audio_mime || 'audio/mpeg'
      if (!b64) {
        fallbackBrowserSpeak()
        return
      }
      const binary = atob(b64)
      const bytes = new Uint8Array(binary.length)
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
      const blob = new Blob([bytes], { type: mime })
      const url = URL.createObjectURL(blob)
      if (confirmAudioRef.current) {
        try {
          confirmAudioRef.current.pause()
        } catch {
          // ignore
        }
      }
      const audio = new Audio(url)
      confirmAudioRef.current = audio
      audio.onended = () => {
        try {
          URL.revokeObjectURL(url)
        } catch {
          // ignore
        }
      }
      audio.play().catch(() => {
        try {
          URL.revokeObjectURL(url)
        } catch {
          // ignore
        }
        fallbackBrowserSpeak()
      })
    } catch {
      fallbackBrowserSpeak()
    }
  }

  const handleGroupPhotoSelected = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setScanningPhoto(true)
    setScanNotice(null)
    try {
      // Compress at high label readability (max 1600px, JPEG quality 0.85)
      const compressed = await compressImage(file, { maxDimension: 1600, quality: 0.85 })
      const fd = new FormData()
      fd.append('file', compressed, compressed.name || 'products.jpg')
      fd.append('language', bcpLang)
      if (newEntry.crop_tag && newEntry.crop_tag !== 'General/Household') {
        fd.append('crop_name', newEntry.crop_tag)
      }
      if (location?.district || location?.location_name) {
        fd.append('district', location.district || location.location_name)
      }
      const res = await ledgerApi.scanProducts(fd)
      const data = res?.data || {}
      const prods = Array.isArray(data.detected_products) ? data.detected_products : []
      const unclear = Number(data.unreadable_count || 0)

      setDetectedProducts(prods)
      setUnreadableCount(unclear)
      setUsedPhotoScan(true)

      setNewEntry((prev) => {
        const next = { ...prev, entry_type: 'expense' }
        if (data.detected_total_amount && Number(data.detected_total_amount) > 0) {
          next.amount = String(data.detected_total_amount)
        }
        if (!prev.description?.trim() && prods.length > 0) {
          next.description = prods.map((p) => p.product_name).join(', ')
        }
        if (prods.some((p) => ['fertilizer', 'pesticide', 'fungicide', 'herbicide', 'bio_input'].includes(p.category))) {
          next.sub_category = 'Fertilizers'
        } else if (prods.some((p) => p.category === 'seed')) {
          next.sub_category = 'Seeds & Nursery'
        }
        return next
      })

      if (unclear > 0) {
        setScanNotice({
          type: 'warning',
          text: `${prods.length} product${prods.length === 1 ? '' : 's'} detected, ${unclear} label unclear — tap 📷 to retake or keep saved.`,
        })
      } else if (prods.length > 0) {
        setScanNotice({
          type: 'success',
          text: data.summary_text || `${prods.length} product(s) detected and added below.`,
        })
      } else {
        setScanNotice({
          type: 'warning',
          text: data.summary_text || 'No clear product labels detected — tap 📷 to retake or enter manually.',
        })
      }
    } catch (err) {
      setScanNotice({
        type: 'error',
        text: err?.response?.data?.detail || 'Could not scan product photo. Please try again or enter manually.',
      })
    } finally {
      setScanningPhoto(false)
    }
  }

  const applyParsedVoiceExpense = async (transcriptText) => {
    const clean = (transcriptText || '').trim()
    if (!clean) return
    setVoiceTranscript(clean)
    setUsedVoice(true)
    try {
      const res = await ledgerApi.parseVoiceExpense(clean, bcpLang)
      const parsed = res?.data || {}
      setNewEntry((prev) => {
        const next = { ...prev, entry_type: 'expense' }
        if (parsed.total_amount != null && Number(parsed.total_amount) > 0) {
          next.amount = String(parsed.total_amount)
        }
        if (parsed.crop_name) {
          next.crop_tag = parsed.crop_name
        }
        if (parsed.category && ['cultivation', 'irrigation', 'harvest', 'household'].includes(parsed.category)) {
          next.category = parsed.category
        }
        if (!prev.description?.trim()) {
          next.description = clean
        }
        if (parsed.notes && !prev.notes?.trim()) {
          next.notes = parsed.notes
        }
        return next
      })
    } catch {
      setNewEntry((prev) => ({
        ...prev,
        description: prev.description?.trim() ? prev.description : clean,
      }))
    }
  }

  const stopVoiceExpenseRecording = () => {
    wantVoiceRecordRef.current = false
    setIsRecordingVoice(false)
    try {
      voiceSpeechRef.current?.stop?.()
    } catch {
      // ignore
    }
    voiceSpeechRef.current = null
    if (voiceRecorderRef.current && voiceRecorderRef.current.state !== 'inactive') {
      try {
        voiceRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
  }

  const startVoiceExpenseRecording = async () => {
    if (isRecordingVoice) {
      stopVoiceExpenseRecording()
      return
    }
    if (transcribingVoice) return
    setScanNotice(null)
    voiceCancelledRef.current = false
    wantVoiceRecordRef.current = true
    setIsRecordingVoice(true)
    voiceChunksRef.current = []
    voiceBrowserTranscriptRef.current = ''

    const isMobile = isMobileOrTouchDevice()
    const SpeechRecognition =
      typeof window !== 'undefined' &&
      (window.SpeechRecognition || window.webkitSpeechRecognition)
    if (!isMobile && SpeechRecognition) {
      try {
        const rec = new SpeechRecognition()
        rec.continuous = true
        rec.interimResults = true
        rec.lang = bcpLang
        rec.onresult = (ev) => {
          let combined = ''
          for (let i = 0; i < ev.results.length; i++) combined += ev.results[i][0].transcript
          voiceBrowserTranscriptRef.current = combined.trim()
        }
        rec.onerror = () => {}
        rec.start()
        voiceSpeechRef.current = rec
      } catch {
        voiceSpeechRef.current = null
      }
    }

    try {
      const stream = await requestMicrophoneStream(isMobile)
      if (!wantVoiceRecordRef.current || voiceCancelledRef.current) {
        stream.getTracks().forEach((tr) => tr.stop())
        return
      }
      voiceStreamRef.current = stream
      const { recorder, preferredMimeType } = createAudioMediaRecorder(stream)
      voiceRecorderRef.current = recorder
      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0 && !voiceCancelledRef.current) {
          voiceChunksRef.current.push(ev.data)
        }
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop())
        if (voiceStreamRef.current === stream) voiceStreamRef.current = null
        if (voiceRecorderRef.current === recorder) voiceRecorderRef.current = null
        if (voiceCancelledRef.current) return

        const browserTxt = voiceBrowserTranscriptRef.current.trim()
        const mime = recorder.mimeType || preferredMimeType || 'audio/webm'
        const blob = new Blob(voiceChunksRef.current, { type: mime })
        setTranscribingVoice(true)
        try {
          let finalTranscript = browserTxt
          if (blob.size > 0) {
            const ext = getAudioFileExtension(blob.type)
            const fd = new FormData()
            fd.append('audio', blob, `expense.${ext}`)
            fd.append('language', bcpLang)
            if (browserTxt) fd.append('browser_transcript', browserTxt)
            const sttRes = await voiceApi.stt(fd)
            finalTranscript = (sttRes?.data?.transcript || browserTxt || '').trim()
          }
          if (finalTranscript) {
            await applyParsedVoiceExpense(finalTranscript)
          } else {
            setScanNotice({ type: 'warning', text: 'Could not hear amount or crop clearly. Please speak again.' })
          }
        } catch (err) {
          if (browserTxt) {
            await applyParsedVoiceExpense(browserTxt)
          } else {
            setScanNotice({
              type: 'error',
              text: formatMicError(err, 'Voice transcription failed. Please type amount & crop.'),
            })
          }
        } finally {
          setTranscribingVoice(false)
        }
      }
      recorder.start()
    } catch (err) {
      wantVoiceRecordRef.current = false
      setIsRecordingVoice(false)
      setScanNotice({
        type: 'error',
        text: formatMicError(err, 'Microphone access unavailable.'),
      })
    }
  }

  const handleAddEntry = async (e) => {
    e.preventDefault()
    if (!newEntry.amount || isNaN(parseFloat(newEntry.amount))) return
    setAddingEntry(true)
    const entrySource =
      usedPhotoScan && usedVoice
        ? 'photo_and_voice'
        : usedPhotoScan
        ? 'photo_scan'
        : usedVoice
        ? 'voice'
        : 'manual'
    const clientMutationId = generateClientMutationId('ledger')
    const payload = {
      ...newEntry,
      amount: parseFloat(newEntry.amount),
      entity_id: newEntry.entity_id ? Number(newEntry.entity_id) : null,
      product_or_provider_name: newEntry.product_or_provider_name?.trim() || null,
      detected_products: detectedProducts,
      unreadable_count: unreadableCount,
      entry_source: entrySource,
      district: location?.district || location?.location_name || undefined,
      client_mutation_id: clientMutationId,
    }
    const savedProductsSnapshot = [...detectedProducts]

    const resetModalForm = () => {
      setShowAddModal(false)
      setAddingEntry(false)
      setNewEntry({
        entry_date: new Date().toISOString().slice(0, 10),
        crop_tag: 'Paddy',
        entry_type: 'expense',
        category: 'cultivation',
        sub_category: 'Seeds & Nursery',
        description: '',
        amount: '',
        notes: '',
        entity_id: '',
        product_or_provider_name: '',
      })
      resetCaptureState()
    }

    const queueOfflineLedgerEntry = async () => {
      await enqueueMutation({
        type: 'finance_entry',
        endpoint: '/api/finance/ledger',
        payload,
        client_mutation_id: clientMutationId,
      })
      resetModalForm()
      setExpenseSavedToast(
        `Saved offline: ₹${Number(payload.amount).toLocaleString('en-IN')} (${payload.crop_tag}). Will auto-sync when online.`
      )
      setTimeout(() => setExpenseSavedToast(null), 6000)
    }

    try {
      if (typeof navigator !== 'undefined' && !navigator.onLine) {
        await queueOfflineLedgerEntry()
        return
      }
      const res = await financeApi.addLedgerEntry(payload, {
        headers: { 'X-Idempotency-Key': clientMutationId },
      })
      if (savedProductsSnapshot.length > 0 && payload.entry_type === 'expense') {
        speakExpenseConfirmation(payload.amount, payload.crop_tag, savedProductsSnapshot)
      }
      if (res.data?.is_review_eligible) {
        const matchedEntity = catalogEntities.find(
          (c) => String(c.id) === String(res.data.entity_id || payload.entity_id)
        )
        setJustSavedReviewPrompt({
          expenseId: res.data.entry_id,
          entity: matchedEntity || null,
          productName:
            res.data.product_or_provider_name ||
            payload.product_or_provider_name ||
            payload.description,
          subCategory: payload.sub_category,
          amount: payload.amount,
        })
      }
      resetModalForm()
      fetchLedger()
    } catch (err) {
      if (isNetworkError(err)) {
        try {
          await queueOfflineLedgerEntry()
        } catch {
          setAddingEntry(false)
        }
      } else {
        setAddingEntry(false)
      }
    }
  }

  const openReviewForExpense = (item) => {
    const matchedEntity = item.entity_id
      ? catalogEntities.find((c) => c.id === item.entity_id)
      : catalogEntities.find((c) =>
          (item.product_or_provider_name || item.productName || '')
            .toLowerCase()
            .includes(c.name.toLowerCase())
        )
    const subLower = (item.sub_category || item.subCategory || '').toLowerCase()
    const inferredType = subLower.includes('service') ? 'service_provider' : 'product'
    const inferredCategory = subLower.includes('pump')
      ? 'water_pump'
      : subLower.includes('tool')
        ? 'tools'
        : subLower.includes('service')
          ? 'contract_service'
          : 'machinery'

    setReviewModalTarget({
      linkedExpenseId: item.expenseId || item.id,
      entity: matchedEntity || null,
      initialEntityName:
        item.product_or_provider_name || item.productName || item.description,
      initialEntityType: matchedEntity?.entity_type || inferredType,
      initialEntityCategory: matchedEntity?.category || inferredCategory,
    })
  }

  const handleDeleteEntry = (id) => {
    if (!window.confirm(t('finance_confirm_delete', 'Are you sure you want to delete this ledger entry?'))) return
    financeApi.deleteLedgerEntry(id)
      .then(() => fetchLedger())
      .catch(() => {})
  }

  const inferCropCategory = (cropName) => {
    const low = String(cropName || '').toLowerCase()
    if (/pigeon pea|tur|arhar|gram|pulse|moong/.test(low)) return 'pulses'
    if (/ginger|pepper|turmeric|cardamom|spice/.test(low)) return 'spices'
    if (/areca|coconut|sugarcane|coffee/.test(low)) return 'plantation'
    if (/tomato|onion|banana|mango|chilli|pomegranate/.test(low)) return 'horticulture'
    if (/paddy|rice|maize|corn|ragi|jowar|wheat/.test(low)) return 'cereals'
    if (/groundnut|soybean|mustard/.test(low)) return 'oilseeds'
    return 'general'
  }

  const triggerVoiceWithPrompt = (prompt, context = null) => {
    if (onAskVoice) {
      onAskVoice(prompt, context)
    } else {
      window.dispatchEvent(
        new CustomEvent('farmAdvisor:voiceQuery', {
          detail: { prompt, ...(context || {}) },
        })
      )
    }
  }

  return (
    <div className="px-4 py-4 pb-24 space-y-5 max-w-4xl mx-auto">
      {/* Header */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center text-emerald-700">
            <Wallet className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-base sm:text-lg font-bold text-gray-800">
              {t('finance_page_title', 'Farm & Household Finances')}
            </h1>
            <p className="text-xs text-gray-500">
              {t('finance_page_subtitle', 'Whole-Year Balance Sheet, Crop Profit Ratio & Credit Advisory Hub')}
            </p>
          </div>
        </div>

        {activeSubTab === 'balancesheet' && (
          <button
            onClick={() => {
              resetCaptureState()
              setShowAddModal(true)
            }}
            className="flex items-center justify-center gap-1.5 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs sm:text-sm font-bold shadow-sm transition-all"
          >
            <Plus className="w-4 h-4" />
            <span>{t('finance_record_entry', 'Record Entry (Expense / Income)')}</span>
          </button>
        )}
      </div>

      {expenseSavedToast && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-2xl px-4 py-3 flex items-center justify-between gap-2 text-xs text-emerald-900 font-semibold shadow-2xs">
          <div className="flex items-center gap-2">
            <Volume2 className="w-4 h-4 text-emerald-700 shrink-0" />
            <span>{expenseSavedToast}</span>
          </div>
          <button
            type="button"
            onClick={() => setExpenseSavedToast(null)}
            className="text-emerald-700 hover:text-emerald-900 font-bold px-1"
          >
            ✕
          </button>
        </div>
      )}

      {/* SUB-TABS NAVIGATION */}
      <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar border-b border-gray-200">
        {[
          { id: 'balancesheet', label: t('finance_tab_balance_sheet', 'Annual Balance Sheet'), icon: BarChart3 },
          { id: 'comparator', label: t('finance_tab_profit_ratio', 'Crop Profit Ratio Engine'), icon: TrendingUp },
          { id: 'advisory', label: t('finance_tab_credit_hub', 'Financing & Credit Hub'), icon: Landmark },
          { id: 'wealth', label: t('wealth_tab_title', t('finance_tab_money_mgmt', 'Money Management & Wealth')), icon: PiggyBank },
        ].map((tab) => {
          const Icon = tab.icon
          const isActive = activeSubTab === tab.id
          return (
            <button
              key={tab.id}
              onClick={() => setActiveSubTab(tab.id)}
              className={`flex-shrink-0 flex items-center gap-2 px-4 py-2.5 rounded-t-xl text-xs sm:text-sm font-semibold transition-all border-b-2 ${
                isActive
                  ? 'border-emerald-600 text-emerald-800 bg-emerald-50/70'
                  : 'border-transparent text-gray-600 hover:text-gray-900 hover:bg-gray-50'
              }`}
            >
              <Icon className={`w-4 h-4 ${isActive ? 'text-emerald-600' : 'text-gray-400'}`} />
              <span>{tab.label}</span>
            </button>
          )
        })}
      </div>

      {/* =========================================================================
          MODULE 2: WHOLE-YEAR FARM & HOUSEHOLD BALANCE SHEET
         ========================================================================= */}
      {activeSubTab === 'balancesheet' && (
        <div className="space-y-5">
          {/* Review Confirmation Banner */}
          {reviewSuccessNotice && (
            <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-3.5 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-emerald-900">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>{reviewSuccessNotice}</span>
              </div>
              <button
                onClick={() => setReviewSuccessNotice(null)}
                className="text-emerald-700 hover:text-emerald-900 p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Immediate Post-Save Expense-to-Review Prompt Card */}
          {justSavedReviewPrompt && (
            <div className="bg-gradient-to-r from-amber-50 via-white to-emerald-50 border-2 border-emerald-300 rounded-2xl p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shrink-0">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">
                    Expense Recorded · Closed-Loop Verification (60% Weight)
                  </span>
                  <h3 className="text-sm font-bold text-gray-900">
                    Rate Product / Service Success: {justSavedReviewPrompt.productName}
                  </h3>
                  <p className="text-xs text-gray-600">
                    Share how this {justSavedReviewPrompt.subCategory} purchase (₹{Number(justSavedReviewPrompt.amount).toLocaleString()}) performed to help fellow farmers.
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => setJustSavedReviewPrompt(null)}
                  className="px-3 py-1.5 rounded-xl text-xs font-semibold text-gray-600 bg-white border border-gray-200 hover:bg-gray-50"
                >
                  Later
                </button>
                <button
                  type="button"
                  onClick={() => {
                    openReviewForExpense(justSavedReviewPrompt)
                    setJustSavedReviewPrompt(null)
                  }}
                  className="px-4 py-2 rounded-xl text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 shadow-xs inline-flex items-center gap-1.5"
                >
                  <Star className="w-3.5 h-3.5 fill-amber-300 text-amber-200" />
                  <span>Rate Now</span>
                </button>
              </div>
            </div>
          )}

          {/* Pending Reviews Banner for Unrated Equipment/Service Expenses */}
          {pendingReviews.length > 0 && (
            <div className="bg-amber-50/90 border border-amber-200 rounded-2xl p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Star className="w-4 h-4 text-amber-600 fill-amber-400 shrink-0" />
                  <span className="text-xs font-bold text-amber-900">
                    {t('finance_pending_reviews_title', 'Pending Reviews ({count} unrated equipment/service expenses)').replace('{count}', pendingReviews.length)}
                  </span>
                </div>
                <span className="text-[10px] font-semibold text-amber-700">
                  {t('finance_pending_reviews_weight', 'Expense-verified reviews carry 80% weight')}
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {pendingReviews.slice(0, 4).map((pr) => (
                  <button
                    key={pr.id}
                    type="button"
                    onClick={() => openReviewForExpense(pr)}
                    className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white hover:bg-amber-100/70 border border-amber-300 text-xs text-gray-800 shadow-2xs transition-colors"
                  >
                    <span className="font-semibold truncate max-w-[200px]">
                      {lang !== 'en'
                        ? (pr.localized_description || pr.product_or_provider_name || pr.description)
                        : (pr.product_or_provider_name || pr.description)}
                    </span>
                    <span className="text-[10px] text-gray-500">
                      ₹{Number(pr.amount).toLocaleString()}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-emerald-600 text-white text-[10px] font-bold">
                      {t('finance_rate_btn', 'Rate')}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {loadingLedger ? (
            <div className="p-12 text-center text-gray-400">
              {t('finance_loading', 'Loading financial records...')}
            </div>
          ) : balanceSheetData ? (
            <>
              {/* Top Metrics Cards Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2.5">
                <div className="bg-white border border-gray-200 p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-gray-400">
                    {t('finance_kpi_cultivation', 'Cultivation Cost')}
                  </span>
                  <div className="text-sm sm:text-base font-bold text-gray-800 mt-0.5">
                    ₹{balanceSheetData.total_cultivation_cost.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-gray-500">
                    {t('finance_kpi_cultivation_sub', 'Seeds, fertilizer, labor')}
                  </span>
                </div>

                <div className="bg-white border border-gray-200 p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-gray-400">
                    {t('finance_kpi_irrigation', 'Irrigation Cost')}
                  </span>
                  <div className="text-sm sm:text-base font-bold text-gray-800 mt-0.5">
                    ₹{balanceSheetData.total_irrigation_cost.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-gray-500">
                    {t('finance_kpi_irrigation_sub', 'Power, canal & pumps')}
                  </span>
                </div>

                <div className="bg-white border border-gray-200 p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-gray-400">
                    {t('finance_kpi_harvest', 'Harvest Expenses')}
                  </span>
                  <div className="text-sm sm:text-base font-bold text-gray-800 mt-0.5">
                    ₹{balanceSheetData.total_harvest_expense.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-gray-500">
                    {t('finance_kpi_harvest_sub', 'Cutting, bagging, transport')}
                  </span>
                </div>

                <div className="bg-white border border-gray-200 p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-gray-400">
                    {t('finance_kpi_household', 'Household Living')}
                  </span>
                  <div className="text-sm sm:text-base font-bold text-rose-700 mt-0.5">
                    ₹{balanceSheetData.household_living_expenses.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-gray-500">
                    {t('finance_kpi_household_sub', 'Groceries & school')}
                  </span>
                </div>

                <div className="bg-white border border-gray-200 p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-gray-400">
                    {t('finance_kpi_revenue', 'Crop Sales Revenue')}
                  </span>
                  <div className="text-sm sm:text-base font-bold text-emerald-700 mt-0.5">
                    ₹{balanceSheetData.gross_crop_revenue.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-gray-500">
                    {t('finance_kpi_revenue_sub', 'Mandi auctions')}
                  </span>
                </div>

                <div className="bg-gradient-to-br from-emerald-600 to-green-700 text-white p-3 rounded-2xl shadow-xs">
                  <span className="text-[10px] uppercase font-bold text-emerald-100 leading-tight block">
                    {t('finance_kpi_net_profit', 'Net Farm Operating Profit (Pre-Household)')}
                  </span>
                  <div className="text-sm sm:text-base font-bold mt-0.5">
                    ₹{balanceSheetData.net_farm_profit.toLocaleString()}
                  </div>
                  <span className="text-[10px] text-emerald-100">
                    {t('finance_kpi_roi', 'ROI')}: {balanceSheetData.overall_farm_roi_percent}%
                  </span>
                </div>
              </div>

              {/* Monthly Income vs Expense Bar Chart */}
              <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-xs space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <h3 className="font-bold text-gray-800 text-sm sm:text-base">
                      {t('finance_cashflow_title', '12-Month Farm & Household Cashflow Breakdown')}
                    </h3>
                    <p className="text-xs text-gray-500">
                      {t('finance_cashflow_sub', 'Monthly incoming revenues vs outgoing cultivation and living expenses ({year})').replace('{year}', '2026')}
                    </p>
                  </div>
                  <div className="flex items-center gap-3 text-xs font-medium">
                    <span className="flex items-center gap-1.5 text-emerald-700">
                      <span className="w-3 h-3 rounded-xs bg-emerald-600 inline-block" /> {t('finance_cashflow_inflow', 'Total Inflow')}
                    </span>
                    <span className="flex items-center gap-1.5 text-rose-600">
                      <span className="w-3 h-3 rounded-xs bg-rose-500 inline-block" /> {t('finance_cashflow_outflow', 'Total Outflow')}
                    </span>
                  </div>
                </div>

                <div className="h-64 w-full pt-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={monthlyChart} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E5E7EB" />
                      <XAxis dataKey="month" tick={{ fontSize: 11 }} tickFormatter={localizeChartMonth} />
                      <YAxis tick={{ fontSize: 11 }} tickFormatter={(val) => `₹${val/1000}k`} />
                      <Tooltip
                        formatter={(val) => [`₹${Number(val).toLocaleString()}`, '']}
                        labelFormatter={localizeChartMonth}
                        labelStyle={{ fontWeight: 'bold' }}
                        contentStyle={{ borderRadius: '12px', fontSize: '12px' }}
                      />
                      <Bar dataKey="income" name={t('finance_cashflow_inflow', 'Total Inflow')} fill="#059669" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="expense" name={t('finance_cashflow_outflow', 'Total Outflow')} fill="#E11D48" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Crop Wise Summary Table */}
              <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-xs space-y-3">
                <h3 className="font-bold text-gray-800 text-sm sm:text-base">
                  {t('finance_crop_perf_title', 'Crop Wise Performance Breakdown')}
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[600px] text-left text-xs sm:text-sm">
                    <thead>
                      <tr className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 whitespace-nowrap">
                        <th className="py-2.5 px-3">{t('finance_col_crop_name', 'Crop Name')}</th>
                        <th className="py-2.5 px-3 text-right">{t('finance_col_prod_cost', 'Total Production Cost')}</th>
                        <th className="py-2.5 px-3 text-right">{t('finance_col_mandi_rev', 'Mandi Sales Revenue')}</th>
                        <th className="py-2.5 px-3 text-right font-bold text-gray-900">{t('finance_col_net_profit', 'Net Crop Profit')}</th>
                        <th className="py-2.5 px-3 text-right text-emerald-700 font-bold">{t('finance_col_profit_ratio', 'Profit Ratio')}</th>
                        <th className="py-2.5 px-3 text-right">{t('finance_col_roi_pct', 'ROI %')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {balanceSheetData.crop_summary.map((c, i) => (
                        <tr key={i} className="hover:bg-emerald-50/40 transition-colors whitespace-nowrap">
                          <td className="py-2.5 px-3 font-bold text-gray-800">{localizeCropOrArea(c.crop)}</td>
                          <td className="py-2.5 px-3 text-right text-gray-600">₹{c.cost.toLocaleString()}</td>
                          <td className="py-2.5 px-3 text-right text-gray-800 font-semibold">₹{c.revenue.toLocaleString()}</td>
                          <td className="py-2.5 px-3 text-right font-bold text-emerald-800">₹{c.net_profit.toLocaleString()}</td>
                          <td className="py-2.5 px-3 text-right font-bold text-emerald-700">{c.profit_ratio}x</td>
                          <td className="py-2.5 px-3 text-right font-semibold text-gray-800">{c.roi_percent}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Transactions Ledger Table with Filters */}
              <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-xs space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <h3 className="font-bold text-gray-800 text-sm sm:text-base">
                      {t('finance_ledger_title', 'Transaction Ledger ({count} Records)').replace('{count}', ledgerEntries.length)}
                    </h3>
                    <p className="text-xs text-gray-500">
                      {t('finance_ledger_sub', 'Itemized transactions tagged by crop, cultivation, irrigation, harvest, and household')}
                    </p>
                  </div>

                  <div className="flex gap-2">
                    <select
                      value={filterCrop}
                      onChange={(e) => setFilterCrop(e.target.value)}
                      className="text-xs font-semibold bg-gray-50 border border-gray-200 rounded-xl px-2.5 py-1.5"
                    >
                      <option value="All">{t('finance_filter_all_crops', 'All Crops')}</option>
                      <option value="Paddy">{localizeCropOrArea('Paddy')}</option>
                      <option value="Areca">{localizeCropOrArea('Areca')}</option>
                      <option value="Ginger">{localizeCropOrArea('Ginger')}</option>
                      <option value="Sugarcane">{localizeCropOrArea('Sugarcane')}</option>
                      <option value="Tomato">{localizeCropOrArea('Tomato')}</option>
                      <option value="Onion">{localizeCropOrArea('Onion')}</option>
                      <option value="Banana">{localizeCropOrArea('Banana')}</option>
                      <option value="Mango">{localizeCropOrArea('Mango')}</option>
                      <option value="Tur">{localizeCropOrArea('Tur')}</option>
                      <option value="Groundnut">{localizeCropOrArea('Groundnut')}</option>
                      <option value="Cotton">{localizeCropOrArea('Cotton')}</option>
                      <option value="General/Household">{localizeCropOrArea('General/Household')}</option>
                    </select>

                    <select
                      value={filterType}
                      onChange={(e) => setFilterType(e.target.value)}
                      className="text-xs font-semibold bg-gray-50 border border-gray-200 rounded-xl px-2.5 py-1.5"
                    >
                      <option value="All">{t('finance_filter_all_types', 'All Types')}</option>
                      <option value="expense">{t('finance_type_expense', 'Expense')}</option>
                      <option value="revenue">{t('finance_type_revenue', 'Revenue / Income')}</option>
                    </select>
                  </div>
                </div>

                <div className="overflow-x-auto max-h-96">
                  <table className="w-full min-w-[640px] text-left text-xs">
                    <thead className="sticky top-0 bg-gray-50 border-b border-gray-200 text-gray-600 font-semibold z-10 whitespace-nowrap">
                      <tr>
                        <th className="py-2.5 px-3">{t('finance_col_date', 'Date')}</th>
                        <th className="py-2.5 px-3">{t('finance_col_crop_area', 'Crop / Area')}</th>
                        <th className="py-2.5 px-3">{t('finance_col_category', 'Category')}</th>
                        <th className="py-2.5 px-3">{t('finance_col_description', 'Description')}</th>
                        <th className="py-2.5 px-3 text-right">{t('finance_col_amount', 'Amount')}</th>
                        <th className="py-2.5 px-3 text-center">{t('finance_col_action', 'Action')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {ledgerEntries.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="py-8 px-3 text-center text-gray-400">
                            {t('finance_ledger_empty', 'No transactions recorded for this filter.')}
                          </td>
                        </tr>
                      ) : ledgerEntries.map((e) => {
                        const isExpense = e.entry_type === 'expense'
                        const displayDesc = lang !== 'en' ? (e.localized_description || e.description) : e.description
                        return (
                          <tr key={e.id} className="hover:bg-gray-50/70 transition-colors">
                            <td className="py-2 px-3 text-gray-500 whitespace-nowrap">{e.entry_date}</td>
                            <td className="py-2 px-3 font-semibold text-gray-800">
                              <span className="px-2 py-0.5 rounded-full bg-gray-100 text-gray-700 text-[10px]">
                                {localizeCropOrArea(e.crop_tag)}
                              </span>
                            </td>
                            <td className="py-2 px-3 text-gray-600 capitalize">
                              {localizeLedgerCategory(e.category)}
                            </td>
                            <td className="py-2 px-3 text-gray-800 max-w-xs truncate" title={displayDesc}>
                              <div className="truncate">{displayDesc}</div>
                              {(e.sub_category === 'Milk Center Auto-Sync' || e.category?.toLowerCase() === 'dairy') && (
                                <span className="inline-flex items-center mt-0.5 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                                  {t('finance_badge_milk_auto_sync', 'Milk Center Auto-Sync')}
                                </span>
                              )}
                              {e.product_or_provider_name && (
                                <div className="text-[10px] text-emerald-700 font-semibold truncate">
                                  🔗 {e.product_or_provider_name}
                                </div>
                              )}
                              {Array.isArray(e.detected_products) && e.detected_products.length > 0 && (
                                <div className="flex flex-wrap gap-1 mt-1">
                                  {e.detected_products.map((prod, pIdx) => (
                                    <span
                                      key={pIdx}
                                      title={prod.active_ingredient || prod.category || prod.product_name}
                                      className="inline-flex items-center px-1.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[10px] font-semibold text-emerald-800"
                                    >
                                      {prod.product_name}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className={`py-2 px-3 text-right font-bold whitespace-nowrap ${
                              isExpense ? 'text-rose-600' : 'text-emerald-700'
                            }`}>
                              {isExpense ? '-₹' : '+₹'}{e.amount.toLocaleString()}
                            </td>
                            <td className="py-2 px-3 text-center whitespace-nowrap">
                              <div className="inline-flex items-center gap-1.5">
                                {e.is_review_eligible && !e.has_review && (
                                  <button
                                    type="button"
                                    onClick={() => openReviewForExpense(e)}
                                    className="px-2 py-0.5 rounded-lg bg-amber-100 hover:bg-amber-200 text-amber-800 text-[10px] font-bold"
                                  >
                                    {t('finance_rate_btn', 'Rate')}
                                  </button>
                                )}
                                {e.has_review && (
                                  <span className="px-2 py-0.5 rounded-lg bg-emerald-100 text-emerald-700 text-[10px] font-bold">
                                    ✓ Rated
                                  </span>
                                )}
                                <button
                                  onClick={() => handleDeleteEntry(e.id)}
                                  className="p-1 text-gray-400 hover:text-rose-600 rounded-md transition-colors"
                                  title="Delete entry"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : null}
        </div>
      )}

      {/* =========================================================================
          MODULE 3: CROP PROFIT-RATIO ENGINE & WEATHER/SOIL ALTERNATIVE COMPARATOR
         ========================================================================= */}
      {activeSubTab === 'comparator' && (() => {
        const displaySoil =
          shortLang !== 'en'
            ? (localizedSelectedSoil || availableSoilsLocalized[selectedSoil] || selectedSoil)
            : selectedSoil
        const visibleBenchmarks = showAllBenchmarks ? allBenchmarks : recommendedAlternatives
        return (
        <div className="space-y-5">
          {/* Controls: Soil Selector and Temperature */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="font-bold text-gray-800 text-sm sm:text-base flex items-center gap-2">
                <TrendingUp className="w-4 h-4 text-emerald-600" />
                {t('finance_comp_title', 'Soil & Weather-Matched Alternative Crop Comparator')}
              </h3>
              <p className="text-xs text-gray-500">
                {t('finance_comp_subtitle', 'Compare your current crop ROI against alternative high-profit crops adapted to your soil & climate')}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <label className="text-xs font-bold text-gray-600">{t('finance_comp_select_soil', 'Select Soil')}:</label>
              <select
                value={selectedSoil}
                onChange={(e) => setSelectedSoil(e.target.value)}
                className="text-xs font-semibold bg-gray-50 border border-gray-300 rounded-xl px-3 py-1.5 focus:ring-2 focus:ring-emerald-500"
              >
                {availableSoils.map((s, idx) => (
                  <option key={idx} value={s}>
                    {shortLang !== 'en' ? (availableSoilsLocalized[s] || s) : s}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {comparatorLoading ? (
            <div className="p-12 text-center text-gray-400">
              {t('finance_comp_loading', 'Evaluating soil and weather-matched crop alternatives…')}
            </div>
          ) : (
            <>
              {/* Currently Cultivated Crops Profit Ratios */}
              <div className="space-y-3">
                <h4 className="text-xs font-bold uppercase tracking-wider text-gray-500">
                  {t('finance_comp_current_crops_title', 'Your Current Farm Crops (Recorded in Balance Sheet)')}:
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  {farmerCrops.map((c, i) => (
                    <div key={i} className="bg-white rounded-2xl border border-emerald-200 p-4 shadow-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-gray-900 text-base">{localizeCropOrArea(c.crop_name)}</span>
                        <span className="text-[10px] bg-emerald-100 text-emerald-800 font-bold px-2 py-0.5 rounded-full">
                          {t('finance_comp_cultivated', 'Cultivated')}
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-1 text-xs">
                        <span className="text-gray-500">{t('finance_comp_cost_short', 'Cost')}: ₹{c.total_cost.toLocaleString()}</span>
                        <span className="text-gray-800 font-semibold text-right">{t('finance_comp_rev_short', 'Rev')}: ₹{c.gross_revenue.toLocaleString()}</span>
                      </div>
                      <div className="pt-2 border-t border-gray-100 flex items-center justify-between">
                        <div>
                          <span className="text-[10px] text-gray-400 uppercase font-semibold">{t('finance_col_profit_ratio', 'Profit Ratio')}</span>
                          <div className="text-sm font-bold text-emerald-700">{c.profit_ratio}x</div>
                        </div>
                        <div className="text-right">
                          <span className="text-[10px] text-gray-400 uppercase font-semibold">{t('finance_comp_net_profit', 'Net Profit')}</span>
                          <div className="text-sm font-bold text-gray-900">₹{c.net_profit.toLocaleString()}</div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Recommended Alternative Crops Matching Soil & Weather */}
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-gray-500">
                      {t('finance_comp_benchmarks_title', 'Crop Profit-Ratio Benchmarks for {soil} ({count} Crops)')
                        .replace('{soil}', displaySoil)
                        .replace('{count}', visibleBenchmarks.length)}:
                    </h4>
                    <span className="text-xs text-emerald-700 font-semibold">
                      {t('finance_comp_benchmarks_sub', 'Includes Sugarcane, Fruits, Vegetables, Pulses, Oilseeds & Plantation · {temp}°C climate')
                        .replace('{temp}', comparatorTemp)}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl text-xs">
                    <button
                      type="button"
                      onClick={() => setShowAllBenchmarks(true)}
                      className={`px-2.5 py-1 rounded-lg font-semibold transition-colors ${showAllBenchmarks ? 'bg-white shadow-xs text-emerald-800' : 'text-gray-600'}`}
                    >
                      {t('finance_comp_all_crops', 'All Crops ({count})').replace('{count}', allBenchmarks.length)}
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowAllBenchmarks(false)}
                      className={`px-2.5 py-1 rounded-lg font-semibold transition-colors ${!showAllBenchmarks ? 'bg-white shadow-xs text-emerald-800' : 'text-gray-600'}`}
                    >
                      {t('finance_comp_top_matched', 'Top Matched ({count})').replace('{count}', recommendedAlternatives.length)}
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {visibleBenchmarks.map((alt) => {
                    const displayCropName =
                      shortLang !== 'en'
                        ? (alt.localized_crop_name || (shortLang === 'kn' ? alt.crop_kannada : null) || alt.crop_name)
                        : alt.crop_name
                    return (
                    <div
                      key={alt.id}
                      className="bg-white rounded-2xl border border-gray-200 p-4 shadow-xs hover:border-emerald-300 transition-colors space-y-3 flex flex-col justify-between"
                    >
                      <div>
                        {/* Header */}
                        <div className="flex items-center justify-between gap-2">
                          <div>
                            <h5 className="font-bold text-gray-900 text-base">{displayCropName}</h5>
                          </div>
                          <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border shrink-0 ${
                            alt.is_soil_match
                              ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
                              : 'bg-amber-100 text-amber-800 border-amber-200'
                          }`}>
                            {alt.is_soil_match
                              ? t('finance_comp_soil_matched', '✓ Soil Matched')
                              : t('finance_comp_moderate_match', 'Moderate Match')}
                          </span>
                        </div>

                        {/* Primary Profit Metrics */}
                        <div className="grid grid-cols-3 gap-2 bg-gray-50 p-2.5 rounded-xl text-center mt-3 text-xs">
                          <div>
                            <span className="text-[10px] text-gray-400 uppercase font-semibold">{t('finance_comp_cost_acre', 'Cost / Acre')}</span>
                            <div className="font-bold text-gray-800 mt-0.5">₹{Number(alt.avg_cost_per_acre || 0).toLocaleString()}</div>
                          </div>
                          <div>
                            <span className="text-[10px] text-gray-400 uppercase font-semibold">{t('finance_comp_net_acre', 'Net / Acre')}</span>
                            <div className="font-bold text-emerald-800 mt-0.5">₹{Number(alt.avg_net_profit_per_acre || 0).toLocaleString()}</div>
                          </div>
                          <div>
                            <span className="text-[10px] text-gray-400 uppercase font-semibold">{t('finance_col_profit_ratio', 'Profit Ratio')}</span>
                            <div className="font-bold text-emerald-700 mt-0.5">{alt.profit_ratio}x ({alt.roi_percent}%)</div>
                          </div>
                        </div>

                        {/* Secondary Yield & Water Row */}
                        <div className="grid grid-cols-2 gap-2 mt-2 text-[11px] bg-blue-50/50 border border-blue-100 rounded-xl px-3 py-2">
                          <div>
                            <span className="text-gray-500">{t('finance_comp_avg_yield', 'Avg Yield / Acre')}: </span>
                            <strong className="text-gray-800">
                              {shortLang !== 'en' ? (alt.localized_avg_yield || alt.avg_yield_per_acre) : alt.avg_yield_per_acre}
                            </strong>
                          </div>
                          <div className="text-right">
                            <span className="text-gray-500">{t('finance_comp_water', 'Water')}: </span>
                            <strong className="text-blue-800">
                              {shortLang !== 'en' ? (alt.localized_water_demand || alt.water_demand) : alt.water_demand}
                            </strong>
                          </div>
                        </div>

                        {/* Advantages */}
                        <div className="mt-3 p-2.5 bg-emerald-50/60 rounded-xl border border-emerald-100 text-xs text-emerald-950">
                          <span className="font-semibold text-emerald-900 block mb-0.5">{t('finance_comp_advantage', 'Agronomic Advantage')}:</span>
                          <p className="text-[11px] leading-relaxed">
                            {shortLang !== 'en' ? (alt.localized_advantages || alt.advantages) : alt.advantages}
                          </p>
                        </div>
                      </div>

                      <div className="pt-3 border-t border-gray-100 flex items-center justify-between text-xs">
                        <span className="text-gray-500">
                          {t('finance_comp_duration', 'Duration')}: <strong>{t('finance_comp_days', '{days} days').replace('{days}', alt.growth_duration_days)}</strong>
                        </span>
                        <button
                          onClick={() =>
                            triggerVoiceWithPrompt(
                              buildLocalizedVoicePrompt('crop_profit', { cropName: displayCropName }, lang),
                              {
                                source: 'crop_profit_engine',
                                crop_name: alt.crop_name,
                                crop_category: alt.crop_category || inferCropCategory(alt.crop_name),
                                soil_type: selectedSoil,
                                water_requirement: alt.water_demand,
                                current_crops: farmerCrops.map((c) => c.crop_name).filter(Boolean),
                              }
                            )
                          }
                          className="text-emerald-700 font-semibold hover:underline flex items-center gap-1"
                        >
                          {t('ask_voice_advisor', 'Ask Voice Advisor')} <ArrowRight className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                    )
                  })}
                </div>
              </div>
            </>
          )}
        </div>
        )
      })()}

      {/* =========================================================================
          MODULE 4: AGRICULTURAL FINANCING & CREDIT ADVISORY HUB
         ========================================================================= */}
      {activeSubTab === 'advisory' && (
        <div className="space-y-5">
          {advisoryLoading || !advisoryData ? (
            <div className="p-12 text-center text-gray-400">
              {t('finance_adv_loading', 'Loading agricultural financing guide…')}
            </div>
          ) : (
            <>
              {/* Credit Pillars Category Selector */}
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2">
                {advisoryData.credit_pillars.map((pillar) => {
                  const isSelected = activeCreditPillar === pillar.id
                  const pillarBadge = shortLang !== 'en' ? (pillar.localized_badge || pillar.badge) : pillar.badge
                  const pillarShortTitle =
                    shortLang !== 'en'
                      ? (pillar.localized_short_title || pillar.localized_title || (shortLang === 'kn' ? pillar.title_kannada : null) || pillar.title.split('&')[0])
                      : pillar.title.split('&')[0]
                  return (
                    <button
                      key={pillar.id}
                      onClick={() => setActiveCreditPillar(pillar.id)}
                      className={`p-3 rounded-2xl border text-left transition-all ${
                        isSelected
                          ? 'bg-emerald-700 text-white border-emerald-800 shadow-sm ring-2 ring-emerald-600'
                          : 'bg-white text-gray-700 border-gray-200 hover:border-gray-300'
                      }`}
                    >
                      <span className={`text-[10px] font-bold uppercase tracking-wider block ${
                        isSelected ? 'text-emerald-200' : 'text-emerald-700'
                      }`}>
                        {pillarBadge}
                      </span>
                      <h4 className="font-bold text-xs mt-1 leading-tight line-clamp-2">
                        {pillarShortTitle}
                      </h4>
                    </button>
                  )
                })}
              </div>

              {/* Active Credit Pillar Details Card */}
              {(() => {
                const pillar = advisoryData.credit_pillars.find(p => p.id === activeCreditPillar) || advisoryData.credit_pillars[0]
                const displayPillarTitle =
                  shortLang !== 'en'
                    ? (pillar.localized_title || (shortLang === 'kn' ? pillar.title_kannada : null) || pillar.title)
                    : pillar.title
                const displayPillarBadge =
                  shortLang !== 'en' ? (pillar.localized_badge || pillar.badge) : pillar.badge
                const displayPillarDesc =
                  shortLang !== 'en' ? (pillar.localized_description || pillar.description) : pillar.description
                const displayHighlights =
                  shortLang !== 'en' && Array.isArray(pillar.localized_key_highlights) && pillar.localized_key_highlights.length > 0
                    ? pillar.localized_key_highlights
                    : pillar.key_highlights
                const displayDocs =
                  shortLang !== 'en' && Array.isArray(pillar.localized_required_documents) && pillar.localized_required_documents.length > 0
                    ? pillar.localized_required_documents
                    : pillar.required_documents
                return (
                  <div className="bg-white rounded-2xl border border-gray-200 p-5 shadow-xs space-y-4">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-gray-100 pb-3">
                      <div>
                        <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200">
                          {displayPillarBadge}
                        </span>
                        <h3 className="font-bold text-gray-900 text-base sm:text-lg mt-1.5">
                          {displayPillarTitle}
                        </h3>
                      </div>

                      <button
                        onClick={() =>
                          triggerVoiceWithPrompt(
                            buildLocalizedVoicePrompt('credit_pillar', { title: displayPillarTitle }, lang)
                          )
                        }
                        className="self-start sm:self-center px-3.5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-all shadow-xs"
                      >
                        {t('ask_voice_advisor', 'Ask Voice Advisor')}
                      </button>
                    </div>

                    <p className="text-xs text-gray-600 leading-relaxed">
                      {displayPillarDesc}
                    </p>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Key Highlights */}
                      <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-3.5 space-y-2">
                        <h5 className="font-bold text-emerald-900 uppercase text-[10px] tracking-wide">
                          {t('finance_adv_highlights_title', 'Key Scheme Highlights & Benefits')}:
                        </h5>
                        <ul className="space-y-1.5">
                          {displayHighlights.map((h, i) => (
                            <li key={i} className="flex items-start gap-2 text-xs text-emerald-950 font-medium">
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0 mt-0.5" />
                              <span>{h}</span>
                            </li>
                          ))}
                        </ul>
                      </div>

                      {/* Required Documents */}
                      <div className="bg-gray-50 border border-gray-200 rounded-xl p-3.5 space-y-2">
                        <h5 className="font-bold text-gray-800 uppercase text-[10px] tracking-wide">
                          {t('finance_adv_docs_title', 'Mandatory Verification Documents')}:
                        </h5>
                        <ul className="space-y-1.5">
                          {displayDocs.map((d, i) => (
                            <li key={i} className="flex items-start gap-2 text-xs text-gray-700">
                              <FileText className="w-3.5 h-3.5 text-gray-400 flex-shrink-0 mt-0.5" />
                              <span>{d}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {/* Interactive RBI KCC 2027 Scale-of-Finance Credit Limit Calculator */}
                    {pillar.id === 'kcc' && (() => {
                      const scalePerAcre = pillar.calculator_defaults?.scale_per_acre?.[calcCropType] || 34000
                      const fallbackBase = Math.round(calcAcreage * scalePerAcre)
                      const fallback10 = Math.round(fallbackBase * 0.1)
                      const fallback20 = Math.round(fallbackBase * 0.2)
                      const fallbackAllied = Math.max(0, Number(kccAlliedLimit) || 0)
                      const fallbackIns = kccIncludeInsurance ? Math.max(0, Number(kccInsurancePremium) || 0) : 0
                      const fallbackTotal =
                        Math.round((fallbackBase + fallback10 + fallback20 + fallbackAllied + fallbackIns) / 1000) * 1000

                      const baseLimit = kccResult?.base_crop_limit ?? fallbackBase
                      const postHarvest10 = kccResult?.post_harvest_consumption_10pct ?? fallback10
                      const maintTech20 = kccResult?.maintenance_and_tech_20pct ?? fallback20
                      const appliedAllied = kccResult?.allied_limit ?? fallbackAllied
                      const appliedIns = kccResult?.insurance_premium ?? fallbackIns
                      const sanctionedLimit = kccResult?.sanctioned_limit ?? fallbackTotal
                      const seasonType =
                        kccResult?.crop_season_type ||
                        (['Areca', 'Arecanut', 'Sugarcane', 'Banana', 'Mango', 'Ginger'].includes(calcCropType)
                          ? 'long_duration'
                          : 'short_duration')
                      const repaymentMonths = kccResult?.repayment_window_months || (seasonType === 'long_duration' ? 18 : 12)
                      const tenureYears = kccResult?.tenure_years || 6
                      const seasonBadgeLabel =
                        repaymentMonths >= 18
                          ? t('finance_kcc_long_duration', '18 Months · Long Duration')
                          : t('finance_kcc_short_duration', '12 Months · Short Duration')
                      const kccFrameworkText =
                        shortLang !== 'en'
                          ? (kccResult?.localized_framework || t('finance_kcc_framework', 'RBI KCC Directions, 2026 (Effective Jan 1, 2027)'))
                          : (kccResult?.framework || t('finance_kcc_framework', 'RBI KCC Directions, 2026 (Effective Jan 1, 2027)'))

                      const rawOwnership = String(
                        kccResult?.ownership_type ||
                          farmerProfile?.ownership_type ||
                          farmerProfile?.rtc_ownership_type ||
                          'owner'
                      )
                        .trim()
                        .toLowerCase()
                      const isTenantLike = [
                        'tenant',
                        'sharecropper',
                        'oral_lessee',
                        'lease_tenant',
                        'lessee',
                      ].includes(rawOwnership)
                      const isMarginal =
                        kccResult?.is_marginal_farmer != null
                          ? Boolean(kccResult.is_marginal_farmer)
                          : calcAcreage > 0 && calcAcreage <= 2.47

                      return (
                        <div className="space-y-3" data-testid="kcc-2027-calculator">
                          <div className="bg-gradient-to-br from-emerald-50 via-teal-50/70 to-white border border-emerald-200 rounded-xl p-4 space-y-3.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <h5 className="font-bold text-emerald-950 text-xs sm:text-sm">
                                  {t('finance_kcc_title', 'KCC Scale-of-Finance Credit Limit Calculator')}
                                </h5>
                                <p className="text-[11px] text-emerald-800/80">
                                  {kccFrameworkText}
                                </p>
                              </div>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span
                                  data-testid="kcc-season-badge"
                                  className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200"
                                >
                                  {seasonBadgeLabel}
                                </span>
                                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-white text-emerald-800 border border-emerald-200">
                                  {t('finance_kcc_tenure', '{years}-Yr Tenure').replace('{years}', tenureYears)}
                                </span>
                              </div>
                            </div>

                            {/* Inputs */}
                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                              <div>
                                <label className="text-[11px] font-bold text-gray-700 block mb-1">
                                  {t('finance_kcc_crop_type', 'Crop Type')}
                                </label>
                                <select
                                  value={calcCropType}
                                  onChange={(e) => setCalcCropType(e.target.value)}
                                  className="w-full text-xs font-semibold bg-white border border-gray-300 rounded-lg p-2"
                                >
                                  {[
                                    ['Paddy', 34000],
                                    ['Areca', 85000],
                                    ['Ginger', 95000],
                                    ['Corn', 26000],
                                    ['Sugarcane', 68000],
                                    ['Tomato', 55000],
                                    ['Onion', 40000],
                                    ['Banana', 85000],
                                    ['Mango', 45000],
                                    ['Tur', 24000],
                                    ['Groundnut', 28000],
                                    ['Cotton', 36000],
                                  ].map(([cropKey, defaultRate]) => {
                                    const rate = pillar.calculator_defaults?.scale_per_acre?.[cropKey] || defaultRate
                                    return (
                                      <option key={cropKey} value={cropKey}>
                                        {`${localizeCropOrArea(cropKey)} (₹${rate.toLocaleString('en-IN')}${t('finance_kcc_per_acre', '/Acre')})`}
                                      </option>
                                    )
                                  })}
                                </select>
                              </div>
                              <div>
                                <label className="text-[11px] font-bold text-gray-700 block mb-1">
                                  {t('finance_kcc_land_area', 'Land Area (Acres)')}
                                </label>
                                <input
                                  type="number"
                                  step="0.25"
                                  min="0.25"
                                  max="50"
                                  value={calcAcreage}
                                  onChange={(e) => {
                                    kccAcreageTouchedRef.current = true
                                    setCalcAcreage(parseFloat(e.target.value) || 0)
                                  }}
                                  className="w-full text-xs font-semibold bg-white border border-gray-300 rounded-lg p-2"
                                />
                              </div>
                              <div>
                                <label className="text-[11px] font-bold text-gray-700 block mb-1">
                                  {t('finance_kcc_allied_limit', 'Dairy / Allied Limit (Optional, ₹)')}
                                </label>
                                <input
                                  type="number"
                                  step="5000"
                                  min="0"
                                  max="300000"
                                  value={kccAlliedLimit}
                                  onChange={(e) => setKccAlliedLimit(Math.max(0, parseFloat(e.target.value) || 0))}
                                  placeholder="0"
                                  className="w-full text-xs font-semibold bg-white border border-gray-300 rounded-lg p-2"
                                />
                              </div>
                            </div>

                            {/* Optional Crop Insurance Toggle (Unchecked by default) */}
                            <div className="bg-white/90 border border-gray-200 rounded-lg px-3 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                              <label className="flex items-start gap-2 text-xs text-gray-800 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={kccIncludeInsurance}
                                  onChange={(e) => setKccIncludeInsurance(e.target.checked)}
                                  className="mt-0.5 rounded border-gray-300 text-emerald-600 focus:ring-emerald-500"
                                />
                                <span>
                                  <strong className="font-bold text-gray-900">
                                    {t('finance_kcc_include_ins', 'Include Crop Insurance Premium')}
                                  </strong>
                                  <span className="block text-[11px] text-gray-500">
                                    {t('finance_kcc_include_ins_sub', 'Optional — requires explicit farmer consent (unchecked by default; never auto-deducted).')}
                                  </span>
                                </span>
                              </label>
                              {kccIncludeInsurance && (
                                <div className="flex items-center gap-1.5 shrink-0 pl-5 sm:pl-0">
                                  <span className="text-[11px] font-semibold text-gray-600">₹</span>
                                  <input
                                    type="number"
                                    min="0"
                                    step="500"
                                    value={kccInsurancePremium}
                                    onChange={(e) => setKccInsurancePremium(Math.max(0, parseFloat(e.target.value) || 0))}
                                    className="w-24 text-xs font-semibold bg-white border border-gray-300 rounded-lg px-2 py-1"
                                    aria-label="Crop insurance premium amount"
                                  />
                                </div>
                              )}
                            </div>

                            {kccError && (
                              <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
                                {kccError}
                              </p>
                            )}

                            {/* Itemized RBI 2027 Breakdown */}
                            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 items-stretch">
                              <div className="lg:col-span-2 bg-white rounded-xl border border-emerald-200/80 divide-y divide-gray-100 text-xs">
                                <div className="flex items-center justify-between gap-2 px-3 py-2">
                                  <div>
                                    <span className="font-semibold text-gray-800">
                                      {t('finance_kcc_base_limit', 'Base Cultivation Limit')}
                                    </span>
                                    <span className="text-[11px] text-gray-500 block">
                                      {t('finance_kcc_sof_formula', 'SoF (₹{rate}/ac) × {acres} ac')
                                        .replace('{rate}', Math.round(scalePerAcre).toLocaleString('en-IN'))
                                        .replace('{acres}', calcAcreage)}
                                    </span>
                                  </div>
                                  <span className="font-bold text-gray-900">
                                    ₹{Math.round(baseLimit).toLocaleString('en-IN')}
                                  </span>
                                </div>

                                <div className="flex items-center justify-between gap-2 px-3 py-2">
                                  <div>
                                    <span className="font-semibold text-gray-800">
                                      {t('finance_kcc_post_harvest', '+10% Post-Harvest & Household Consumption')}
                                    </span>
                                    <span className="text-[11px] text-emerald-700 block">
                                      {t('finance_kcc_post_harvest_sub', 'Counted once even when combining crop + dairy/allied limits')}
                                    </span>
                                  </div>
                                  <span className="font-bold text-gray-900">
                                    ₹{Math.round(postHarvest10).toLocaleString('en-IN')}
                                  </span>
                                </div>

                                <div className="flex items-center justify-between gap-2 px-3 py-2">
                                  <div>
                                    <span className="font-semibold text-gray-800">
                                      {t('finance_kcc_maint_tech', '+20% Farm Maintenance & Agri-Tech')}
                                    </span>
                                    <span className="text-[11px] text-gray-500 block">
                                      {t('finance_kcc_maint_tech_sub', 'Soil Testing, Digital Advisory, Drone Spraying & Certification')}
                                    </span>
                                  </div>
                                  <span className="font-bold text-gray-900">
                                    ₹{Math.round(maintTech20).toLocaleString('en-IN')}
                                  </span>
                                </div>

                                {appliedAllied > 0 && (
                                  <div className="flex items-center justify-between gap-2 px-3 py-2">
                                    <span className="font-semibold text-gray-800">
                                      {t('finance_kcc_allied_row', 'Dairy / Allied Activity Limit')}
                                    </span>
                                    <span className="font-bold text-gray-900">
                                      ₹{Math.round(appliedAllied).toLocaleString('en-IN')}
                                    </span>
                                  </div>
                                )}

                                <div className="flex items-center justify-between gap-2 px-3 py-2">
                                  <div>
                                    <span className="font-semibold text-gray-800">
                                      {t('finance_kcc_ins_row', 'Crop Insurance Premium')}
                                    </span>
                                    <span className="text-[11px] text-gray-500 block">
                                      {kccIncludeInsurance
                                        ? t('finance_kcc_ins_opted_in', 'Included with farmer consent')
                                        : t('finance_kcc_ins_not_opted', 'Not opted in (consent required)')}
                                    </span>
                                  </div>
                                  <span className="font-bold text-gray-900">
                                    ₹{Math.round(appliedIns).toLocaleString('en-IN')}
                                  </span>
                                </div>
                              </div>

                              {/* Rounded Sanctioned Limit Summary Box */}
                              <div className="bg-emerald-700 text-white rounded-xl p-3.5 flex flex-col items-center justify-center text-center space-y-1 shadow-xs">
                                <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-100">
                                  {t('finance_kcc_sanctioned_label', 'Sanctioned Limit (nearest ₹1,000)')}
                                </span>
                                <div className="text-2xl font-black tracking-tight flex items-center gap-1.5">
                                  {kccLoading && <Loader2 className="w-4 h-4 animate-spin text-emerald-200" />}
                                  <span>₹{Math.round(sanctionedLimit).toLocaleString('en-IN')}</span>
                                </div>
                                <span className="text-[11px] text-emerald-100 font-semibold">
                                  {t('finance_kcc_net_interest_badge', '4% net effective interest (MISS)')}
                                </span>
                                <span className="text-[10px] text-emerald-200 pt-1">
                                  {seasonBadgeLabel}
                                </span>
                              </div>
                            </div>
                          </div>

                          {/* Dynamic RTC-linked Guidance Cards */}
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                            {isTenantLike && (
                              <div
                                data-testid="kcc-tenant-callout"
                                className="md:col-span-2 bg-emerald-50 border border-emerald-300 rounded-xl p-3.5 flex items-start gap-2.5 text-emerald-950"
                              >
                                <ShieldCheck className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
                                <div className="space-y-0.5">
                                  <h6 className="font-bold text-emerald-900">
                                    {t('finance_kcc_tenant_title', 'Tenant / Sharecropper / Oral Lessee Pathway')}
                                  </h6>
                                  <p className="text-[11px] leading-relaxed text-emerald-900/90">
                                    {shortLang !== 'en'
                                      ? (kccResult?.localized_documentation_pathway || t('finance_kcc_tenant_fallback', 'Eligible via Panchayat or local administration cultivation certification. Where certification is difficult, the ₹50,000 self-affidavit pathway allows streamlined access to KCC credit.'))
                                      : (kccResult?.documentation_pathway || t('finance_kcc_tenant_fallback', 'Eligible via Panchayat or local administration cultivation certification. Where certification is difficult, the ₹50,000 self-affidavit pathway allows streamlined access to KCC credit.'))}
                                  </p>
                                </div>
                              </div>
                            )}

                            {isMarginal && (
                              <div
                                data-testid="kcc-flexi-card"
                                className="bg-teal-50 border border-teal-200 rounded-xl p-3.5 flex items-start gap-2.5 text-teal-950"
                              >
                                <Sparkles className="w-4 h-4 text-teal-700 shrink-0 mt-0.5" />
                                <div className="space-y-0.5">
                                  <h6 className="font-bold text-teal-900">
                                    {t('finance_kcc_flexi_title', 'Marginal Farmer Flexi KCC ({range})').replace('{range}', kccResult?.flexi_kcc_range || '₹10,000 – ₹50,000')}
                                  </h6>
                                  <p className="text-[11px] leading-relaxed text-teal-900/90">
                                    {t('finance_kcc_flexi_desc', 'Your holding is ≤ 2.47 acres. You qualify for the flexible ₹10,000 – ₹50,000 Flexi KCC limit without rigid crop-wise sub-caps.')}
                                  </p>
                                </div>
                              </div>
                            )}

                            <div className={`bg-white border border-gray-200 rounded-xl p-3.5 space-y-1.5 ${isMarginal ? '' : 'md:col-span-2'}`}>
                              <h6 className="font-bold text-gray-900 flex items-center gap-1.5">
                                <Landmark className="w-4 h-4 text-emerald-700 shrink-0" />
                                <span>{t('finance_kcc_rules_title', 'Collateral & Interest Subvention Rules (MISS)')}</span>
                              </h6>
                              <ul className="space-y-1 text-[11px] text-gray-700">
                                <li>{t('finance_kcc_rule_collateral', 'Collateral-Free: Up to ₹2 Lakh collateral-free (₹3 Lakh with recovery tie-up & crop hypothecation).')}</li>
                                <li>{t('finance_kcc_rule_subvention', '4% Net Effective Interest: 7% base minus 3% Prompt Repayment Incentive under MISS up to ₹3 Lakh (₹2 Lakh allied-only).')}</li>
                              </ul>
                            </div>
                          </div>
                        </div>
                      )
                    })()}
                  </div>
                )
              })()}
            </>
          )}
        </div>
      )}

      {/* =========================================================================
          MODULE 5: MONEY MANAGEMENT & FUTURE INVESTING
         ========================================================================= */}
      {activeSubTab === 'wealth' && (
        <MoneyManagementTab
          netFarmProfit={balanceSheetData?.net_farm_profit}
          householdLivingExpenses={balanceSheetData?.household_living_expenses}
        />
      )}

      {/* =========================================================================
          MODAL: ADD NEW TRANSACTION RECORD
         ========================================================================= */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-xs p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 shadow-2xl space-y-4 max-h-[92vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-gray-100 pb-2">
              <h3 className="font-bold text-gray-900 text-base">Record Farm Transaction</h3>
              <button
                type="button"
                onClick={() => {
                  resetCaptureState()
                  setShowAddModal(false)
                }}
                className="text-gray-400 hover:text-gray-600"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleAddEntry} className="space-y-3 text-xs">
              {newEntry.entry_type === 'expense' && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 space-y-2.5">
                  <div className="text-[11px] font-bold text-emerald-900">
                    Quick Photo &amp; Voice Expense Capture
                  </div>
                  <input
                    ref={photoInputRef}
                    type="file"
                    accept="image/*"
                    capture="environment"
                    onChange={handleGroupPhotoSelected}
                    className="hidden"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => photoInputRef.current?.click()}
                      disabled={scanningPhoto || isRecordingVoice}
                      className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-white hover:bg-emerald-100 border border-emerald-300 text-emerald-900 font-bold text-xs transition-colors disabled:opacity-50"
                    >
                      {scanningPhoto ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin text-emerald-700" />
                          <span>Scanning…</span>
                        </>
                      ) : (
                        <>
                          <Camera className="w-4 h-4 text-emerald-700" />
                          <span>📷 Snap All Products</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={startVoiceExpenseRecording}
                      disabled={scanningPhoto || transcribingVoice}
                      className={`flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border font-bold text-xs transition-colors disabled:opacity-50 ${
                        isRecordingVoice
                          ? 'bg-red-600 hover:bg-red-700 border-red-700 text-white animate-pulse'
                          : 'bg-white hover:bg-indigo-50 border-indigo-300 text-indigo-900'
                      }`}
                    >
                      {transcribingVoice ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin text-indigo-700" />
                          <span>Parsing…</span>
                        </>
                      ) : isRecordingVoice ? (
                        <>
                          <Square className="w-3.5 h-3.5 fill-current" />
                          <span>Stop Voice</span>
                        </>
                      ) : (
                        <>
                          <Mic className="w-4 h-4 text-indigo-700" />
                          <span>🎙️ Speak Total &amp; Crop</span>
                        </>
                      )}
                    </button>
                  </div>

                  {voiceTranscript && (
                    <div className="text-[11px] bg-white border border-indigo-200 rounded-lg px-2.5 py-1.5 text-indigo-900">
                      <span className="font-bold">Heard:</span> “{voiceTranscript}”
                    </div>
                  )}

                  {scanNotice && (
                    <div
                      className={`text-[11px] rounded-lg px-2.5 py-1.5 border font-medium ${
                        scanNotice.type === 'error'
                          ? 'bg-rose-50 border-rose-200 text-rose-800'
                          : scanNotice.type === 'warning'
                          ? 'bg-amber-50 border-amber-200 text-amber-900'
                          : 'bg-emerald-100/70 border-emerald-300 text-emerald-900'
                      }`}
                    >
                      {scanNotice.text}
                    </div>
                  )}

                  {detectedProducts.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-bold uppercase text-emerald-800">
                        Detected Products ({detectedProducts.length})
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {detectedProducts.map((prod, idx) => (
                          <span
                            key={`${prod.product_name}-${idx}`}
                            title={prod.active_ingredient || prod.category}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-white border border-emerald-300 text-[11px] font-bold text-emerald-900 shadow-2xs"
                          >
                            <span>{prod.product_name}</span>
                            {prod.pack_size && (
                              <span className="text-[10px] font-normal text-gray-500">
                                ({prod.pack_size})
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() =>
                                setDetectedProducts((prev) => prev.filter((_, i) => i !== idx))
                              }
                              aria-label={`Remove ${prod.product_name}`}
                              className="ml-0.5 text-gray-400 hover:text-rose-600 font-bold"
                            >
                              ×
                            </button>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-gray-700 block mb-1">Date</label>
                  <input
                    type="date"
                    value={newEntry.entry_date}
                    onChange={(e) => setNewEntry({ ...newEntry, entry_date: e.target.value })}
                    required
                    className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl"
                  />
                </div>
                <div>
                  <label className="font-bold text-gray-700 block mb-1">Type</label>
                  <select
                    value={newEntry.entry_type}
                    onChange={(e) => setNewEntry({ ...newEntry, entry_type: e.target.value })}
                    className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl font-semibold"
                  >
                    <option value="expense">Expense (ವೆಚ್ಚ)</option>
                    <option value="revenue">Revenue (ಆದಾಯ)</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-gray-700 block mb-1">Crop / Target</label>
                  <select
                    value={newEntry.crop_tag}
                    onChange={(e) => setNewEntry({ ...newEntry, crop_tag: e.target.value })}
                    className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl font-semibold"
                  >
                    <option value="Paddy">Paddy</option>
                    <option value="Areca">Arecanut</option>
                    <option value="Ginger">Ginger</option>
                    <option value="Corn">Corn / Maize</option>
                    <option value="Sugarcane">Sugarcane</option>
                    <option value="Tomato">Tomato</option>
                    <option value="Onion">Onion</option>
                    <option value="Banana">Banana</option>
                    <option value="Mango">Mango</option>
                    <option value="Tur">Tur (Arhar)</option>
                    <option value="Groundnut">Groundnut</option>
                    <option value="Cotton">Cotton</option>
                    <option value="General/Household">Household</option>
                  </select>
                </div>
                <div>
                  <label className="font-bold text-gray-700 block mb-1">Category</label>
                  <select
                    value={newEntry.category}
                    onChange={(e) => setNewEntry({ ...newEntry, category: e.target.value })}
                    className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl font-semibold"
                  >
                    <option value="cultivation">Cultivation</option>
                    <option value="irrigation">Irrigation</option>
                    <option value="harvest">Harvest</option>
                    <option value="crop_sales">Crop Sales</option>
                    <option value="household">Household</option>
                  </select>
                </div>
              </div>

              {newEntry.entry_type === 'expense' && (
                <div>
                  <label className="font-bold text-gray-700 block mb-1">Expense Sub-Category</label>
                  <select
                    value={newEntry.sub_category || 'General'}
                    onChange={(e) => setNewEntry({ ...newEntry, sub_category: e.target.value })}
                    className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl font-semibold"
                  >
                    <option value="Seeds & Nursery">Seeds & Nursery</option>
                    <option value="Fertilizers">Fertilizers & Micronutrients</option>
                    <option value="Machinery">Machinery (Tillers, Tractors, Cutters)</option>
                    <option value="Tools">Tools (Sprayers, Chainsaws, Drip Kits)</option>
                    <option value="Water Pumps">Water Pumps (Submersible, Solar, Monoblock)</option>
                    <option value="Service Providers">Service Providers (Borewell, Mechanic, Electrician)</option>
                    <option value="Labor & Weeding">Labor & Weeding</option>
                    <option value="General">General / Other</option>
                  </select>
                </div>
              )}

              {isEquipmentOrServiceSubcat && (
                <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-3 space-y-2">
                  <label className="font-bold text-emerald-900 block">
                    Product / Brand or Service Provider Name
                  </label>
                  <select
                    value={newEntry.entity_id}
                    onChange={(e) => {
                      const eid = e.target.value
                      const found = catalogEntities.find((c) => String(c.id) === eid)
                      setNewEntry({
                        ...newEntry,
                        entity_id: eid,
                        product_or_provider_name: found ? found.name : newEntry.product_or_provider_name,
                        description: newEntry.description || (found ? `${found.name} (${newEntry.sub_category})` : ''),
                      })
                    }}
                    className="w-full p-2 bg-white border border-emerald-200 rounded-xl font-semibold text-gray-800"
                  >
                    <option value="">-- Select from Rated Catalog (or type below) --</option>
                    {catalogEntities.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.success_rate_pct}% Success)
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    placeholder="Or enter Product / Brand / Provider name manually…"
                    value={newEntry.product_or_provider_name}
                    onChange={(e) =>
                      setNewEntry({
                        ...newEntry,
                        entity_id: '',
                        product_or_provider_name: e.target.value,
                      })
                    }
                    className="w-full p-2 bg-white border border-emerald-200 rounded-xl"
                  />
                  <p className="text-[10px] text-emerald-700">
                    After saving, you can submit an Expense-Verified Success Rating (60% engine weight).
                  </p>
                </div>
              )}

              <div>
                <label className="font-bold text-gray-700 block mb-1">Description</label>
                <input
                  type="text"
                  placeholder="e.g. 2 bags Urea or Tractor harvest rent"
                  value={newEntry.description}
                  onChange={(e) => setNewEntry({ ...newEntry, description: e.target.value })}
                  required
                  className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl"
                />
              </div>

              <div>
                <label className="font-bold text-gray-700 block mb-1">Amount (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  placeholder="e.g. 4500"
                  value={newEntry.amount}
                  onChange={(e) => setNewEntry({ ...newEntry, amount: e.target.value })}
                  required
                  className="w-full p-2 bg-gray-50 border border-gray-300 rounded-xl font-bold text-sm"
                />
              </div>

              <div className="pt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => {
                    resetCaptureState()
                    setShowAddModal(false)
                  }}
                  className="px-4 py-2 border border-gray-300 rounded-xl text-gray-700 font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={addingEntry}
                  className="px-5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl font-bold transition-colors"
                >
                  {addingEntry ? 'Saving…' : 'Save Entry'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Expense-to-Review Modal */}
      <RateReviewModal
        isOpen={!!reviewModalTarget}
        onClose={() => setReviewModalTarget(null)}
        entity={reviewModalTarget?.entity || null}
        initialEntityName={reviewModalTarget?.initialEntityName || ''}
        initialEntityType={reviewModalTarget?.initialEntityType || 'product'}
        initialEntityCategory={reviewModalTarget?.initialEntityCategory || 'machinery'}
        linkedExpenseId={reviewModalTarget?.linkedExpenseId || null}
        reviewerRole="farmer"
        onSubmitted={(data) => {
          const ent = data?.entity
          setReviewSuccessNotice(
            ent
              ? `Verified review saved! ${ent.name} now has ${ent.success_rate_pct}% Success Rate (${ent.total_reviews} reviews).`
              : 'Verified review saved!'
          )
          fetchLedger()
          successRatesApi.getSuccessRates({ limit: 100 })
            .then((r) => setCatalogEntities(r.data?.items || []))
            .catch(() => {})
        }}
      />
    </div>
  )
}
