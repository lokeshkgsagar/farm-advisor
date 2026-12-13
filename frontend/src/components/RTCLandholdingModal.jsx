import React, { useState, useEffect, useMemo, useRef } from 'react'
import {
  X,
  Camera,
  Upload,
  Loader2,
  Sprout,
  ShieldCheck,
  AlertTriangle,
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  Landmark,
  FileText,
  Edit3,
  RotateCcw,
} from 'lucide-react'
import { profileApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import { useAuth } from '../context/AuthContext'
import { compressImage } from '../utils/compressImage'

const ACRE_TO_HECTARE = 0.404686

const OWNERSHIP_OPTIONS = [
  { id: 'sole_owner', label: 'Sole Owner', desc: 'Individual Bhoomi RTC / Pahani in your name' },
  { id: 'joint_holder', label: 'Joint Holder', desc: 'Shared family khata / ancestral RTC' },
  { id: 'tenant', label: 'Tenant', desc: 'Leased land cultivation' },
  { id: 'sharecropper', label: 'Sharecropper', desc: 'Sharecropping / crop-sharing arrangement' },
]

const IRRIGATION_OPTIONS = [
  { id: '', label: 'Select irrigation type' },
  { id: 'rainfed', label: 'Rainfed' },
  { id: 'borewell', label: 'Borewell' },
  { id: 'open_well', label: 'Open Well' },
  { id: 'canal', label: 'Canal' },
  { id: 'drip', label: 'Drip / Micro-Irrigation' },
  { id: 'sprinkler', label: 'Sprinkler' },
]

const SOIL_OPTIONS = [
  { id: '', label: 'Select soil type' },
  { id: 'red_loam', label: 'Red Loam' },
  { id: 'black_cotton', label: 'Black Cotton' },
  { id: 'laterite', label: 'Laterite' },
  { id: 'alluvial', label: 'Alluvial' },
  { id: 'clay', label: 'Clay' },
  { id: 'sandy_loam', label: 'Sandy Loam' },
]

function normalizeOwnershipForForm(raw) {
  const val = String(raw || '').trim().toLowerCase()
  if (val === 'sole_owner' || val === 'sole owner') return 'sole_owner'
  if (val === 'joint_holder' || val === 'joint_family' || val === 'joint holder') return 'joint_holder'
  if (val === 'tenant' || val === 'lease_tenant') return 'tenant'
  if (val === 'sharecropper') return 'sharecropper'
  return 'sole_owner'
}

function deriveCategoryLabel(acres) {
  const n = Number(acres) || 0
  if (n <= 0) return 'Landless'
  if (n <= 2.47) return 'Marginal'
  if (n <= 4.94) return 'Small'
  return 'Medium/Large'
}

export default function RTCLandholdingModal({
  isOpen,
  initialProfile = null,
  farmerId = '',
  onClose,
  onSaved,
}) {
  const { lang, language } = useI18n()
  const { location, districts } = useLocationContext()
  const { user } = useAuth()
  const fileInputRef = useRef(null)
  const cameraInputRef = useRef(null)

  const effectiveFarmerId =
    farmerId || user?.linked_entity_id || (user?.id != null ? String(user.id) : '') || ''
  const activeLang = lang || language || 'en'
  const langParam = activeLang.includes('-') ? activeLang : `${activeLang}-IN`

  const [activeTab, setActiveTab] = useState('manual') // 'scan' | 'manual'
  const [district, setDistrict] = useState('')
  const [taluk, setTaluk] = useState('')
  const [village, setVillage] = useState('')
  const [surveyNumber, setSurveyNumber] = useState('')
  const [hissaNumber, setHissaNumber] = useState('')
  const [totalAcres, setTotalAcres] = useState('2')
  const [ownershipType, setOwnershipType] = useState('sole_owner')
  const [irrigationType, setIrrigationType] = useState('')
  const [soilType, setSoilType] = useState('')
  const [fruitsFid, setFruitsFid] = useState('')
  const [socialCategory, setSocialCategory] = useState('general')
  const [primaryCrops, setPrimaryCrops] = useState([])

  // OCR states
  const [ocrLoading, setOcrLoading] = useState(false)
  const [ocrError, setOcrError] = useState('')
  const [ocrResult, setOcrResult] = useState(null) // { needs_retake, retake_reason, confidence, previewUrl }
  const [previewUrl, setPreviewUrl] = useState('')

  // Save states
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')

  useEffect(() => {
    if (!isOpen) return
    setSaveError('')
    setOcrError('')
    setOcrResult(null)
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return ''
    })

    if (initialProfile && (initialProfile.exists || initialProfile.total_acres != null || initialProfile.land_acres != null)) {
      const legacyAcres =
        Number(initialProfile.land_acres || 0) + Number(initialProfile.land_guntas || 0) / 40
      const resolvedAcres =
        initialProfile.total_acres != null ? Number(initialProfile.total_acres) : legacyAcres
      setDistrict(initialProfile.district || location?.district || '')
      setTaluk(initialProfile.taluk || '')
      setVillage(initialProfile.village || '')
      setSurveyNumber(initialProfile.survey_number || '')
      setHissaNumber(initialProfile.hissa_number || '')
      setTotalAcres(resolvedAcres > 0 ? String(Number(resolvedAcres.toFixed(2))) : '0')
      setOwnershipType(
        normalizeOwnershipForForm(initialProfile.ownership_type || initialProfile.rtc_ownership_type)
      )
      setIrrigationType(initialProfile.irrigation_type || '')
      setSoilType(initialProfile.soil_type || '')
      setFruitsFid(initialProfile.fruits_fid || '')
      setSocialCategory((initialProfile.social_category || 'general').toLowerCase())
      setPrimaryCrops(Array.isArray(initialProfile.primary_crops) ? initialProfile.primary_crops : [])
      setActiveTab('manual')
    } else {
      setDistrict(location?.district || '')
      setTaluk('')
      setVillage('')
      setSurveyNumber('')
      setHissaNumber('')
      setTotalAcres('2')
      setOwnershipType('sole_owner')
      setIrrigationType('')
      setSoilType('')
      setFruitsFid('')
      setSocialCategory('general')
      setPrimaryCrops([])
      setActiveTab('scan')
    }
  }, [isOpen, initialProfile, location?.district])

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  const parsedAcres = Math.max(0, Number(totalAcres) || 0)
  const computedHa = parsedAcres * ACRE_TO_HECTARE
  const computedCategory = deriveCategoryLabel(parsedAcres)

  const districtNames = useMemo(() => {
    const set = new Set()
    if (Array.isArray(districts)) {
      districts.forEach((d) => {
        if (d?.district) set.add(d.district)
        else if (d?.name) set.add(d.name)
      })
    }
    if (district) set.add(district)
    return Array.from(set).sort()
  }, [districts, district])

  if (!isOpen) return null

  const handleRtcFileChange = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    setOcrError('')
    setOcrResult(null)
    setOcrLoading(true)

    const nextPreview = URL.createObjectURL(file)
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return nextPreview
    })

    try {
      const compressed = await compressImage(file, { maxDimension: 1280, quality: 0.82 })
      const formData = new FormData()
      formData.append('file', compressed, compressed.name || 'rtc-pahani.jpg')
      formData.append('language', langParam)

      const res = await profileApi.extractRtc(formData)
      const data = res.data || {}
      const confidence = Number(data.confidence ?? 0)
      const needsRetake = Boolean(data.needs_retake) || confidence < 0.55

      setOcrResult({
        needs_retake: needsRetake,
        retake_reason:
          data.retake_reason ||
          (needsRetake
            ? 'The RTC/Pahani photo looks blurry or incomplete. Please retake in bright daylight with all text visible.'
            : null),
        confidence,
        crops: Array.isArray(data.crops) ? data.crops : [],
      })

      // Pre-fill extracted fields (never auto-save)
      if (data.district) setDistrict(data.district)
      if (data.taluk) setTaluk(data.taluk)
      if (data.village) setVillage(data.village)
      if (data.survey_number) setSurveyNumber(data.survey_number)
      if (data.hissa_number) setHissaNumber(data.hissa_number)
      if (data.total_acres != null && Number.isFinite(Number(data.total_acres))) {
        setTotalAcres(String(Number(data.total_acres)))
      }
      if (data.ownership_type) {
        setOwnershipType(normalizeOwnershipForForm(data.ownership_type))
      }
      if (Array.isArray(data.crops) && data.crops.length > 0) {
        setPrimaryCrops(data.crops)
      }

      if (!needsRetake) {
        setActiveTab('manual')
      }
    } catch (err) {
      setOcrError(
        err?.response?.data?.detail ||
          'Could not read the RTC photo right now. You can retry with a clearer photo or enter details manually.'
      )
    } finally {
      setOcrLoading(false)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSaveError('')
    setSaving(true)

    try {
      const payload = {
        user_id: effectiveFarmerId || undefined,
        phone_number: user?.phone_number || undefined,
        state: location?.state || 'Karnataka',
        district: district.trim() || undefined,
        taluk: taluk.trim() || undefined,
        village: village.trim() || undefined,
        survey_number: surveyNumber.trim() || undefined,
        hissa_number: hissaNumber.trim() || undefined,
        total_acres: Math.max(0, parseFloat(totalAcres) || 0),
        ownership_type: ownershipType,
        irrigation_type: irrigationType || undefined,
        soil_type: soilType || undefined,
        fruits_fid: fruitsFid.trim() || undefined,
        primary_crops: primaryCrops.length > 0 ? primaryCrops : undefined,
        social_category: socialCategory || 'general',
      }
      const res = await profileApi.putLandholding(payload)
      const saved = {
        exists: true,
        ...(res.data?.landholding || res.data),
      }
      // Keep backward-compatible fields for existing components
      if (saved.land_acres == null) saved.land_acres = saved.total_acres ?? payload.total_acres
      if (saved.land_guntas == null) saved.land_guntas = 0
      if (!saved.rtc_ownership_type) saved.rtc_ownership_type = saved.ownership_type || payload.ownership_type
      if (onSaved) onSaved(saved)
    } catch (err) {
      setSaveError(
        err?.response?.data?.detail ||
          'Could not save your RTC landholding details. Please verify the fields and try again.'
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center p-3 sm:p-4 bg-black/60 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="My Land (RTC) Profile"
    >
      <div className="w-full max-w-lg bg-white rounded-2xl shadow-2xl border border-emerald-200 overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="px-4 sm:px-5 py-3.5 bg-gradient-to-r from-emerald-800 to-green-900 text-white flex items-start justify-between gap-3 shrink-0">
          <div className="flex items-start gap-2.5 min-w-0">
            <div className="p-2 rounded-xl bg-white/15 text-emerald-100 mt-0.5 shrink-0">
              <Sprout className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm sm:text-base font-bold leading-snug">
                My Land (RTC / Pahani) Profile
              </h2>
              <p className="text-[11px] sm:text-xs text-emerald-100/90 mt-0.5 leading-relaxed">
                Scan your Karnataka Bhoomi RTC photo or edit manually to recalculate your exact scheme benefits.
              </p>
            </div>
          </div>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-white/15 text-white/80 hover:text-white transition-colors shrink-0"
              aria-label="Close"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Path Tabs */}
        <div className="px-4 sm:px-5 pt-3 pb-2 bg-slate-50 border-b border-gray-200 grid grid-cols-2 gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setActiveTab('scan')}
            className={`inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-bold transition-all border ${
              activeTab === 'scan'
                ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                : 'bg-white text-gray-700 border-gray-200 hover:bg-emerald-50'
            }`}
          >
            <Camera className="w-3.5 h-3.5" />
            <span>Scan / Upload RTC</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('manual')}
            className={`inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-bold transition-all border ${
              activeTab === 'manual'
                ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                : 'bg-white text-gray-700 border-gray-200 hover:bg-emerald-50'
            }`}
          >
            <Edit3 className="w-3.5 h-3.5" />
            <span>Manual Edit &amp; Confirm</span>
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto overscroll-contain p-4 sm:p-5 space-y-4">
          {/* Hidden File Inputs */}
          <input
            ref={cameraInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            className="hidden"
            onChange={handleRtcFileChange}
          />
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleRtcFileChange}
          />

          {/* OCR Status Banner (visible across tabs after a scan) */}
          {ocrResult && (
            <div
              className={`rounded-xl border p-3 text-xs flex items-start gap-2.5 ${
                ocrResult.needs_retake
                  ? 'bg-amber-50 border-amber-300 text-amber-950'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-950'
              }`}
            >
              {ocrResult.needs_retake ? (
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              )}
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-bold">
                    {ocrResult.needs_retake
                      ? 'Low OCR Confidence — Please Retake Photo'
                      : 'RTC Details Extracted (Review & Confirm)'}
                  </span>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                      ocrResult.needs_retake
                        ? 'bg-amber-200 text-amber-950'
                        : 'bg-emerald-200 text-emerald-900'
                    }`}
                  >
                    {Math.round(ocrResult.confidence * 100)}% confidence
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed">
                  {ocrResult.needs_retake
                    ? ocrResult.retake_reason
                    : 'Fields have been pre-filled below. Please verify Survey/Hissa No., Acreage, and Ownership before saving.'}
                </p>
                {ocrResult.needs_retake && (
                  <button
                    type="button"
                    onClick={() => cameraInputRef.current?.click()}
                    className="inline-flex items-center gap-1 mt-1 px-2.5 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-bold"
                  >
                    <RotateCcw className="w-3 h-3" />
                    Retake RTC Photo
                  </button>
                )}
              </div>
            </div>
          )}

          {ocrError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
              <span>{ocrError}</span>
            </div>
          )}

          {/* Path A: Scan / Upload RTC Photo */}
          {activeTab === 'scan' && (
            <div className="space-y-4">
              <div className="rounded-2xl border-2 border-dashed border-emerald-300 bg-emerald-50/50 p-5 text-center space-y-3">
                {ocrLoading ? (
                  <div className="py-6 space-y-2.5">
                    <Loader2 className="w-8 h-8 text-emerald-700 animate-spin mx-auto" />
                    <p className="text-xs font-bold text-emerald-900">
                      Reading your RTC (Pahani) document…
                    </p>
                    <p className="text-[11px] text-emerald-700">
                      Compressing photo &amp; extracting Survey No., Acreage, Village &amp; Ownership.
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="w-12 h-12 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto">
                      <FileText className="w-6 h-6" />
                    </div>
                    <div className="space-y-1">
                      <h3 className="text-sm font-bold text-gray-900">
                        Upload or Take a Photo of Your RTC (Pahani)
                      </h3>
                      <p className="text-[11px] text-gray-600 leading-relaxed max-w-sm mx-auto">
                        We compress the photo on your phone before upload for low bandwidth. Nothing is auto-saved until you confirm in the form.
                      </p>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                      <button
                        type="button"
                        onClick={() => cameraInputRef.current?.click()}
                        className="inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold shadow-xs transition-colors"
                      >
                        <Camera className="w-4 h-4" />
                        <span>Take RTC Photo</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        className="inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-white hover:bg-emerald-50 text-emerald-800 border border-emerald-300 text-xs font-bold transition-colors"
                      >
                        <Upload className="w-4 h-4" />
                        <span>Upload from Gallery</span>
                      </button>
                    </div>
                  </>
                )}
              </div>

              {previewUrl && (
                <div className="rounded-xl border border-gray-200 overflow-hidden bg-gray-50 p-2 space-y-2">
                  <img
                    src={previewUrl}
                    alt="Uploaded RTC Preview"
                    className="w-full max-h-48 object-contain rounded-lg bg-white"
                  />
                  {!ocrLoading && (
                    <button
                      type="button"
                      onClick={() => setActiveTab('manual')}
                      className="w-full py-2 rounded-xl bg-gray-900 hover:bg-gray-800 text-white text-xs font-bold"
                    >
                      Review &amp; Edit Extracted Fields →
                    </button>
                  )}
                </div>
              )}

              <div className="text-center">
                <button
                  type="button"
                  onClick={() => setActiveTab('manual')}
                  className="text-xs font-semibold text-emerald-700 hover:text-emerald-900 hover:underline"
                >
                  Skip photo scan &amp; enter details manually →
                </button>
              </div>
            </div>
          )}

          {/* Path B: Manual Edit & Confirm Form */}
          {activeTab === 'manual' && (
            <form id="rtc-landholding-form" onSubmit={handleSubmit} className="space-y-4">
              {saveError && (
                <div className="flex items-center gap-2 p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
                  <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                  <span>{saveError}</span>
                </div>
              )}

              {/* Location Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">District</label>
                  <input
                    list="ka-rtc-districts"
                    type="text"
                    value={district}
                    onChange={(e) => setDistrict(e.target.value)}
                    placeholder="e.g. Hassan"
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <datalist id="ka-rtc-districts">
                    {districtNames.map((d) => (
                      <option key={d} value={d} />
                    ))}
                  </datalist>
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Taluk</label>
                  <input
                    type="text"
                    value={taluk}
                    onChange={(e) => setTaluk(e.target.value)}
                    placeholder="e.g. Belur"
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Village</label>
                  <input
                    type="text"
                    value={village}
                    onChange={(e) => setVillage(e.target.value)}
                    placeholder="e.g. Kerekoppa"
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </div>

              {/* Survey / Hissa & Acreage */}
              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Survey No.</label>
                  <input
                    type="text"
                    value={surveyNumber}
                    onChange={(e) => setSurveyNumber(e.target.value)}
                    placeholder="e.g. 42"
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Hissa No.</label>
                  <input
                    type="text"
                    value={hissaNumber}
                    onChange={(e) => setHissaNumber(e.target.value)}
                    placeholder="e.g. 2A"
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Acreage (Ac)</label>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    required
                    value={totalAcres}
                    onChange={(e) => setTotalAcres(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 text-xs font-bold text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </div>

              {/* Live Hectares / Category Badge */}
              <div className="flex items-center justify-between px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-xs">
                <div className="flex items-center gap-1.5 text-emerald-900 font-semibold">
                  <Landmark className="w-4 h-4 text-emerald-700 shrink-0" />
                  <span>
                    Computed: <strong className="text-emerald-800">{computedHa.toFixed(2)} ha</strong>
                  </span>
                </div>
                <span className="px-2.5 py-0.5 rounded-full bg-emerald-700 text-white text-[10px] font-bold">
                  {computedCategory}
                </span>
              </div>

              {/* Ownership Type */}
              <div className="space-y-1.5">
                <label className="block text-[11px] font-bold text-gray-700 uppercase tracking-wide">
                  Ownership Type
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {OWNERSHIP_OPTIONS.map((opt) => {
                    const selected = ownershipType === opt.id
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setOwnershipType(opt.id)}
                        className={`text-left p-2.5 rounded-xl border transition-all ${
                          selected
                            ? 'bg-emerald-50 border-emerald-500 ring-1 ring-emerald-400 text-emerald-950'
                            : 'bg-white border-gray-200 text-gray-700 hover:bg-gray-50'
                        }`}
                      >
                        <div className="text-xs font-bold">{opt.label}</div>
                        <div className="text-[10px] text-gray-500 mt-0.5 leading-snug">{opt.desc}</div>
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* Irrigation & Soil Type */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Irrigation Type</label>
                  <select
                    value={irrigationType}
                    onChange={(e) => setIrrigationType(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 bg-white text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  >
                    {IRRIGATION_OPTIONS.map((opt) => (
                      <option key={opt.id || 'none'} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Soil Type</label>
                  <select
                    value={soilType}
                    onChange={(e) => setSoilType(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-gray-300 bg-white text-xs font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  >
                    {SOIL_OPTIONS.map((opt) => (
                      <option key={opt.id || 'none'} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Optional FRUITS FID */}
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <label className="text-[11px] font-bold text-gray-800 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-700" />
                    <span>FRUITS FID (Optional)</span>
                  </label>
                  <a
                    href="https://fruits.karnataka.gov.in"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 hover:underline"
                  >
                    <span>Get / Verify FID</span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
                <input
                  type="text"
                  value={fruitsFid}
                  onChange={(e) => setFruitsFid(e.target.value)}
                  placeholder="e.g. FID-KA-998811"
                  className="w-full px-3 py-2 rounded-xl border border-emerald-200 bg-white text-xs font-mono font-semibold text-gray-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <p className="text-[10px] text-gray-500">
                  Required for direct DBT in Karnataka schemes (Parihara, Raitha Siri, PMKSY).
                </p>
              </div>
            </form>
          )}
        </div>

        {/* Sticky Footer */}
        <div className="px-4 sm:px-5 py-3 bg-gray-50 border-t border-gray-200 flex flex-col sm:flex-row gap-2 shrink-0">
          {activeTab === 'manual' ? (
            <button
              type="submit"
              form="rtc-landholding-form"
              disabled={saving}
              className="flex-1 py-2.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 disabled:bg-emerald-400 text-white text-xs font-bold shadow-xs transition-colors inline-flex items-center justify-center gap-1.5"
            >
              {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>{saving ? 'Saving RTC Profile…' : 'Confirm & Save Landholding'}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setActiveTab('manual')}
              className="flex-1 py-2.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold shadow-xs transition-colors"
            >
              Continue to Manual Form
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="py-2.5 px-4 rounded-xl bg-white border border-gray-200 hover:bg-gray-100 text-gray-700 text-xs font-semibold transition-colors"
            >
              Cancel
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
