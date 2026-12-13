import React, { useState, useEffect, useMemo } from 'react'
import {
  Milk,
  Upload,
  Users,
  Plus,
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  RefreshCw,
  ClipboardList,
  Layers,
  X,
  Landmark,
  MapPin,
  Calendar,
  Droplet,
  CheckCircle2,
  Award,
} from 'lucide-react'
import { dairyApi } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { PassbookTable, SmsAlertsBanner } from '../components/DairyPassbookComponents'
import MilkYieldCertificateModal from '../components/MilkYieldCertificateModal'
import VoiceSearchInput from '../components/VoiceSearchInput'
import {
  enqueueMutation,
  generateClientMutationId,
  isNetworkError,
  subscribeOfflineQueue,
} from '../utils/offlineQueue'

const PORTAL_SECTIONS = [
  { id: 'all', label: 'All Console Tools', icon: Layers },
  { id: 'amcs', label: 'AMCS / Collection Center Sync', icon: Upload },
  { id: 'manual', label: 'Manual Pour & Immutable Ledger', icon: ClipboardList },
  { id: 'security', label: 'Security & Hardware Integrity Log', icon: ShieldAlert },
  { id: 'members', label: 'Dairy Members Directory', icon: Users },
]

const getCurrentMonthKey = () => {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  return `${y}-${m}`
}

export default function MilkCollectionCenterPortal({ onOpenCertificateVerifier }) {
  const { user, showDemoControls } = useAuth()
  const [activeSection, setActiveSection] = useState('all')

  // Passbook & SMS Alerts State
  const [passbookLogs, setPassbookLogs] = useState([])
  const [distinctMembersCount, setDistinctMembersCount] = useState(0)
  const [selectedSession, setSelectedSession] = useState('AM')
  const [sessionStats, setSessionStats] = useState({
    today_date: '',
    today_am_litres: 0,
    today_pm_litres: 0,
    today_am_amount: 0,
    today_pm_amount: 0,
    today_am_count: 0,
    today_pm_count: 0,
  })
  const [smsLogs, setSmsLogs] = useState([])
  const [passbookLoading, setPassbookLoading] = useState(false)
  const [syncMessage, setSyncMessage] = useState('')
  const [expandedAuditId, setExpandedAuditId] = useState(null)

  // Security & Hardware Integrity Log State
  const [securityAlerts, setSecurityAlerts] = useState([])
  const [securityLoading, setSecurityLoading] = useState(false)
  const [securityFilter, setSecurityFilter] = useState('ALL')

  // Manual Pour Entry State
  const [pourSubmitting, setPourSubmitting] = useState(false)
  const [queuedNotice, setQueuedNotice] = useState(false)
  const [pourForm, setPourForm] = useState({
    shift: 'AM',
    litres: '12.5',
    fat_pct: '4.2',
    snf_pct: '8.5',
    farmer_id: 'DCS-101',
    recipient_phone: '+919845011223',
  })

  // Dairy Members Directory State
  const [dairyMembers, setDairyMembers] = useState([])
  const [activeMemberId, setActiveMemberId] = useState('DCS-101')
  const [memberSearch, setMemberSearch] = useState('DCS-101 · Ramesh Gowda · +919845011223')
  const [showMemberDropdown, setShowMemberDropdown] = useState(false)
  const [directorySearch, setDirectorySearch] = useState('')

  // Add New Member Modal State
  const [isAddMemberModalOpen, setIsAddMemberModalOpen] = useState(false)
  const [memberForm, setMemberForm] = useState({
    name: '',
    village: '',
    bank_account_number: '',
    phone_number: '',
    bank_name: '',
    cattle_count: '2',
  })
  const [memberSaving, setMemberSaving] = useState(false)
  const [memberModalError, setMemberModalError] = useState('')
  const [createdMemberResult, setCreatedMemberResult] = useState(null)
  const [memberNotice, setMemberNotice] = useState('')

  // Member Monthly Pour History Modal State
  const [selectedHistoryMember, setSelectedHistoryMember] = useState(null)
  const [historyMonth, setHistoryMonth] = useState(getCurrentMonthKey)
  const [memberHistoryData, setMemberHistoryData] = useState(null)
  const [memberHistoryLoading, setMemberHistoryLoading] = useState(false)
  const [memberHistoryError, setMemberHistoryError] = useState('')

  // Cattle Milk Yield Certificate Modal State
  const [certificateMember, setCertificateMember] = useState(null)

  // AMCS / Collection Center Sync State
  const [amcsSocietyCode, setAmcsSocietyCode] = useState(user?.linked_entity_id || 'DCS-KA-101')
  const [amcsOperatorName, setAmcsOperatorName] = useState(user?.full_name || 'Suresh Naik')
  const [amcsQueue, setAmcsQueue] = useState([
    { id: 'q-1', farmer_id: 'DCS-101', shift: 'AM', litres: 14.0, fat: 4.3, snf: 8.6 },
    { id: 'q-2', farmer_id: 'DCS-102', shift: 'AM', litres: 9.5, fat: 4.6, snf: 8.7 },
    { id: 'q-3', farmer_id: 'DCS-103', shift: 'AM', litres: 18.2, fat: 6.2, snf: 9.0 },
  ])
  const [amcsNewItem, setAmcsNewItem] = useState({
    farmer_id: 'DCS-101',
    shift: 'AM',
    litres: '12.0',
    fat: '4.2',
    snf: '8.5',
  })
  const [amcsSyncing, setAmcsSyncing] = useState(false)
  const [amcsResults, setAmcsResults] = useState([])
  const [amcsNotice, setAmcsNotice] = useState('')
  const [amcsNoticeType, setAmcsNoticeType] = useState('success') // 'success' | 'error'
  const [csvUploading, setCsvUploading] = useState(false)

  const loadDairyMembers = async () => {
    try {
      const res = await dairyApi.getMembers()
      const list = res.data?.members || []
      setDairyMembers(list)
      if (list.length > 0 && !pourForm.farmer_id) {
        const first = list[0]
        setPourForm((prev) => ({
          ...prev,
          farmer_id: first.farmer_id,
          recipient_phone: first.phone_number,
        }))
        setMemberSearch(`${first.farmer_id} · ${first.name} · ${first.phone_number}`)
      }
    } catch (e) {
      console.error('Failed to load dairy members:', e)
    }
  }

  const memberNamesById = useMemo(() => {
    const map = {}
    dairyMembers.forEach((m) => {
      if (m.farmer_id) {
        map[m.farmer_id.trim().toUpperCase()] = m.name
      }
    })
    return map
  }, [dairyMembers])

  const loadPassbookAndSms = async () => {
    setPassbookLoading(true)
    try {
      const [poursRes, smsRes] = await Promise.all([
        dairyApi.getPours(),
        dairyApi.getSmsLogs(10),
      ])
      const logs = poursRes.data?.pours || poursRes.data?.logs || []
      setPassbookLogs(logs)
      if (poursRes.data?.active_member?.farmer_id) {
        setActiveMemberId(poursRes.data.active_member.farmer_id)
      }
      const distinctCount =
        poursRes.data?.distinct_members_count ??
        new Set(
          logs
            .map((l) => (l.farmer_id || '').trim().toUpperCase())
            .filter((fid) => fid && fid !== '-')
        ).size
      setDistinctMembersCount(distinctCount)
      setSessionStats({
        today_date: poursRes.data?.today_date || '',
        today_am_litres: poursRes.data?.today_am_litres || 0,
        today_pm_litres: poursRes.data?.today_pm_litres || 0,
        today_am_amount: poursRes.data?.today_am_amount || 0,
        today_pm_amount: poursRes.data?.today_pm_amount || 0,
        today_am_count: poursRes.data?.today_am_count || 0,
        today_pm_count: poursRes.data?.today_pm_count || 0,
      })
      setSmsLogs(smsRes.data?.sms_logs || [])
    } catch (e) {
      console.error('Failed to load dairy passbook:', e)
    } finally {
      setPassbookLoading(false)
    }
  }

  const loadSecurityAlerts = async () => {
    setSecurityLoading(true)
    try {
      const typeParam = securityFilter === 'ALL' ? undefined : securityFilter
      const res = await dairyApi.getSecurityAlerts(50, typeParam)
      setSecurityAlerts(res.data?.alerts || [])
    } catch (e) {
      console.error('Failed to load security alerts:', e)
    } finally {
      setSecurityLoading(false)
    }
  }

  useEffect(() => {
    loadDairyMembers()
    loadPassbookAndSms()
  }, [])

  useEffect(() => {
    return subscribeOfflineQueue(({ syncedTypes }) => {
      if (Array.isArray(syncedTypes) && syncedTypes.includes('amcs_pour')) {
        setQueuedNotice(false)
        setSyncMessage('Offline milk pour(s) synced & locked to the ledger.')
        loadPassbookAndSms()
      }
    })
  }, [])

  useEffect(() => {
    loadSecurityAlerts()
  }, [securityFilter])

  const matchesMemberFilter = (m, query) => {
    const q = query.trim().toLowerCase()
    if (!q) return true
    return (
      m.farmer_id.toLowerCase().includes(q) ||
      m.name.toLowerCase().includes(q) ||
      m.phone_number.toLowerCase().includes(q) ||
      (m.village || '').toLowerCase().includes(q)
    )
  }

  const filteredMemberOptions = dairyMembers.filter((m) => matchesMemberFilter(m, memberSearch))
  const filteredDirectoryMembers = dairyMembers.filter((m) => matchesMemberFilter(m, directorySearch))

  const handleSelectMemberForPour = (m) => {
    setPourForm((prev) => ({
      ...prev,
      farmer_id: m.farmer_id,
      recipient_phone: m.phone_number,
    }))
    setMemberSearch(`${m.farmer_id} · ${m.name} · ${m.phone_number}`)
    setShowMemberDropdown(false)
  }

  const handleSaveMember = async (e) => {
    e.preventDefault()
    if (!memberForm.name.trim() || !memberForm.village.trim() || !memberForm.bank_account_number.trim()) {
      setMemberModalError('Please enter Member Name, Village, and Bank Account Number.')
      return
    }
    const accountDigits = memberForm.bank_account_number.replace(/\D/g, '')
    if (accountDigits.length < 3) {
      setMemberModalError('Please enter a valid Bank Account Number (at least 3 digits).')
      return
    }
    setMemberSaving(true)
    setMemberModalError('')
    setMemberNotice('')
    try {
      const res = await dairyApi.upsertMember({
        farmer_id: 'AUTO',
        name: memberForm.name.trim(),
        village: memberForm.village.trim(),
        bank_account_number: memberForm.bank_account_number.trim(),
        ...(memberForm.phone_number.trim() ? { phone_number: memberForm.phone_number.trim() } : {}),
        ...(memberForm.bank_name.trim() ? { bank_name: memberForm.bank_name.trim() } : {}),
        cattle_count: Number(memberForm.cattle_count || 1),
      })
      const saved = res.data?.member
      const newId = res.data?.generated_farmer_id || saved?.farmer_id
      setCreatedMemberResult(saved || { farmer_id: newId, name: memberForm.name.trim() })
      setMemberNotice(`Registered new member ${newId} (${saved?.name}).`)
      setMemberForm({
        name: '',
        village: '',
        bank_account_number: '',
        phone_number: '',
        bank_name: '',
        cattle_count: '2',
      })
      await loadDairyMembers()
      if (saved) {
        handleSelectMemberForPour(saved)
      }
    } catch (err) {
      setMemberModalError(err?.response?.data?.detail || 'Failed to register dairy member.')
    } finally {
      setMemberSaving(false)
    }
  }

  const fetchMemberMonthlyHistory = async (memberObj, monthKey) => {
    setMemberHistoryLoading(true)
    setMemberHistoryError('')
    try {
      const res = await dairyApi.getMemberMonthlyHistory(memberObj.farmer_id, monthKey)
      setMemberHistoryData(res.data)
    } catch (err) {
      setMemberHistoryError(err?.response?.data?.detail || 'Failed to load monthly pour history.')
      setMemberHistoryData(null)
    } finally {
      setMemberHistoryLoading(false)
    }
  }

  const handleOpenMemberHistory = async (memberObj) => {
    const defaultMonth = getCurrentMonthKey()
    setSelectedHistoryMember(memberObj)
    setHistoryMonth(defaultMonth)
    setMemberHistoryData(null)
    await fetchMemberMonthlyHistory(memberObj, defaultMonth)
  }

  const handleHistoryMonthChange = async (newMonth) => {
    setHistoryMonth(newMonth)
    if (selectedHistoryMember && newMonth) {
      await fetchMemberMonthlyHistory(selectedHistoryMember, newMonth)
    }
  }

  const handleLogPourSms = async (e) => {
    e.preventDefault()
    setPourSubmitting(true)
    setSyncMessage('')
    setQueuedNotice(false)
    const trimmedPhone = pourForm.recipient_phone.trim()
    const clientMutationId = generateClientMutationId('pour')
    const payload = {
      shift: pourForm.shift,
      litres: Number(pourForm.litres),
      fat_pct: Number(pourForm.fat_pct),
      snf_pct: Number(pourForm.snf_pct),
      source_device: 'MANUAL-DCS-CONSOLE',
      client_mutation_id: clientMutationId,
      ...(pourForm.farmer_id ? { farmer_id: pourForm.farmer_id } : {}),
      ...(trimmedPhone ? { recipient_phone: trimmedPhone } : {}),
    }

    const queueOfflinePour = async () => {
      await enqueueMutation({
        type: 'amcs_pour',
        endpoint: '/api/dairy/collection-sync',
        payload,
        client_mutation_id: clientMutationId,
      })
      setQueuedNotice(true)
      setSyncMessage(
        `Saved offline (${pourForm.farmer_id || 'DCS'} · ${pourForm.litres}L ${pourForm.shift}). Will auto-sync & send SMS when back online.`
      )
    }

    try {
      if (typeof navigator !== 'undefined' && !navigator.onLine) {
        await queueOfflinePour()
        return
      }
      const res = await dairyApi.syncCollection(payload, {
        headers: { 'X-Idempotency-Key': clientMutationId },
      })
      const smsStatus = res.data?.sms_receipt?.status || 'sent'
      const smsTarget = res.data?.sms_receipt?.recipient_phone || trimmedPhone || ''
      const replayTag = res.data?.idempotent_replay ? ' (deduplicated replay)' : ''
      setSyncMessage(
        `Pour logged & locked (SHA-256 sealed)${replayTag}. SMS ${smsStatus}${smsTarget ? ` to ${smsTarget}` : ''} (${res.data?.sms_receipt?.char_count || 0} chars).`
      )
      await loadPassbookAndSms()
    } catch (err) {
      if (isNetworkError(err)) {
        try {
          await queueOfflinePour()
        } catch {
          setSyncMessage('Offline and unable to save pour locally. Please retry.')
        }
      } else {
        setSyncMessage(err?.response?.data?.detail || 'Failed to log milk pour.')
      }
    } finally {
      setPourSubmitting(false)
    }
  }

  const handleConfirmAmcsBatch = async (entriesToSync) => {
    if (!entriesToSync || entriesToSync.length === 0) return
    setAmcsSyncing(true)
    setAmcsNotice('')
    try {
      const payload = entriesToSync.map((item) => ({
        society_code: amcsSocietyCode.trim() || 'DCS-KA-101',
        farmer_id: item.farmer_id,
        shift: item.shift,
        litres: Number(item.litres),
        fat: Number(item.fat),
        snf: Number(item.snf),
        source_device: 'AMCS-IOT-SCALE',
        operator_name: amcsOperatorName.trim() || 'AMCS Operator',
        confirmed: true,
      }))
      const res = await dairyApi.amcsSync({ entries: payload })
      const syncedIds = new Set(
        entriesToSync
          .filter((item) =>
            (res.data?.results || []).some(
              (r) =>
                r.status === 'confirmed_synced' &&
                r.farmer_id?.toUpperCase() === item.farmer_id?.toUpperCase()
            )
          )
          .map((i) => i.id)
          .filter(Boolean)
      )
      if (syncedIds.size > 0) {
        setAmcsQueue((prev) => prev.filter((q) => !syncedIds.has(q.id)))
      }
      setAmcsResults((prev) => [...(res.data?.results || []), ...prev])
      if (res.data?.rejected_count > 0) {
        setAmcsNoticeType('error')
        setAmcsNotice(
          `Confirmed ${res.data?.confirmed_count || 0} pour(s), rejected ${res.data.rejected_count} due to out-of-range readings: ${(res.data?.calibration_warnings || []).join(' | ')}`
        )
      } else {
        setAmcsNoticeType('success')
        setAmcsNotice(
          `Confirmed, locked & synced ${res.data?.confirmed_count || 0} AMCS IoT pour(s) with automated SMS alerts.`
        )
      }
      await Promise.all([loadPassbookAndSms(), loadSecurityAlerts()])
    } catch (err) {
      setAmcsNoticeType('error')
      setAmcsNotice(err?.response?.data?.detail || 'Failed to sync AMCS entries.')
      await loadSecurityAlerts()
    } finally {
      setAmcsSyncing(false)
    }
  }

  const handleSimulateOperatorConfirm = async () => {
    const target = amcsQueue[0] || {
      id: `sim-${Date.now()}`,
      farmer_id: dairyMembers[0]?.farmer_id || 'DCS-101',
      shift: 'AM',
      litres: 13.5,
      fat: 4.4,
      snf: 8.6,
    }
    await handleConfirmAmcsBatch([target])
  }

  const handleAmcsCsvUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setCsvUploading(true)
    setAmcsNotice('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('society_code', amcsSocietyCode.trim() || 'DCS-KA-101')
      fd.append('operator_name', amcsOperatorName.trim() || 'AMCS CSV Operator')
      fd.append('confirmed', 'true')
      const res = await dairyApi.amcsCsv(fd)
      setAmcsResults((prev) => [...(res.data?.results || []), ...prev])
      if (res.data?.rejected_count > 0) {
        setAmcsNoticeType('error')
        setAmcsNotice(
          `Uploaded ${file.name}: synced ${res.data?.confirmed_count || 0}, rejected ${res.data.rejected_count} out-of-range row(s). ${(res.data?.calibration_warnings || []).join(' | ')}`
        )
      } else {
        setAmcsNoticeType('success')
        setAmcsNotice(
          `Uploaded ${file.name}: synced & locked ${res.data?.confirmed_count || 0} row(s) with SMS alerts.`
        )
      }
      await Promise.all([loadPassbookAndSms(), loadSecurityAlerts()])
    } catch (err) {
      setAmcsNoticeType('error')
      setAmcsNotice(err?.response?.data?.detail || 'Failed to process AMCS CSV upload.')
      await loadSecurityAlerts()
    } finally {
      setCsvUploading(false)
      e.target.value = ''
    }
  }

  const showAmcs = activeSection === 'all' || activeSection === 'amcs'
  const showManual = activeSection === 'all' || activeSection === 'manual'
  const showSecurity = activeSection === 'all' || activeSection === 'security'
  const showMembers = activeSection === 'all' || activeSection === 'members'

  const activeSessionLitres =
    selectedSession === 'AM' ? sessionStats.today_am_litres : sessionStats.today_pm_litres
  const activeSessionAmount =
    selectedSession === 'AM' ? sessionStats.today_am_amount : sessionStats.today_pm_amount
  const activeSessionCount =
    selectedSession === 'AM' ? sessionStats.today_am_count : sessionStats.today_pm_count

  return (
    <div className="px-4 py-4 pb-24 space-y-5 max-w-5xl mx-auto">
      {/* Portal Header */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center text-blue-700 shrink-0">
            <Milk className="w-6 h-6" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base sm:text-lg font-bold text-gray-800">
                Milk Collection Center Portal
              </h1>
              <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-blue-100 text-blue-800">
                AMCS &amp; DCS Operator Console
              </span>
              <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                <ShieldCheck className="w-3 h-3" />
                IoT Immutable Ledger
              </span>
            </div>
            <p className="text-xs text-gray-500 mt-0.5">
              Society AMCS sync with hardware range checks, SHA-256 locked collection logs, security integrity alerts, and member directory.
            </p>
          </div>
        </div>
        <div className="text-xs bg-blue-50 border border-blue-200 rounded-xl px-3.5 py-2.5 text-blue-900 shrink-0 space-y-1.5">
          <div className="flex items-center justify-between gap-3">
            <span className="text-[10px] font-bold uppercase tracking-wider text-blue-700">
              Session Collected Volume
            </span>
            <div className="inline-flex items-center rounded-lg bg-white border border-blue-200 p-0.5">
              <button
                type="button"
                onClick={() => setSelectedSession('AM')}
                className={`px-2 py-0.5 rounded-md text-[10px] font-bold transition-colors cursor-pointer ${
                  selectedSession === 'AM'
                    ? 'bg-blue-600 text-white'
                    : 'text-blue-700 hover:bg-blue-50'
                }`}
              >
                Morning (AM)
              </button>
              <button
                type="button"
                onClick={() => setSelectedSession('PM')}
                className={`px-2 py-0.5 rounded-md text-[10px] font-bold transition-colors cursor-pointer ${
                  selectedSession === 'PM'
                    ? 'bg-blue-600 text-white'
                    : 'text-blue-700 hover:bg-blue-50'
                }`}
              >
                Evening (PM)
              </button>
            </div>
          </div>
          <div className="font-bold text-sm text-blue-950">
            {Number(activeSessionLitres || 0).toFixed(1)} L{' '}
            <span className="text-[11px] font-semibold text-blue-700">
              ({selectedSession === 'AM' ? 'Morning AM' : 'Evening PM'} · {sessionStats.today_date || 'Today'})
            </span>
          </div>
          <div className="text-[11px] text-blue-700">
            {activeSessionCount} pour{activeSessionCount === 1 ? '' : 's'} · Rs.{Number(activeSessionAmount || 0).toLocaleString()} · {dairyMembers.length} members · {securityAlerts.length} alerts
          </div>
        </div>
      </div>

      {/* Section Filter Tabs */}
      <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar border-b border-gray-200">
        {PORTAL_SECTIONS.map((sec) => {
          const Icon = sec.icon
          const isActive = activeSection === sec.id
          return (
            <button
              key={sec.id}
              type="button"
              onClick={() => setActiveSection(sec.id)}
              className={`flex-shrink-0 flex items-center gap-2 px-3.5 py-2.5 rounded-t-xl text-xs sm:text-sm font-semibold transition-all border-b-2 ${
                isActive
                  ? 'border-blue-600 text-blue-800 bg-blue-50/70'
                  : 'border-transparent text-gray-600 hover:text-gray-900 hover:bg-gray-50'
              }`}
            >
              <Icon className={`w-4 h-4 ${isActive ? 'text-blue-600' : 'text-gray-400'}`} />
              <span>{sec.label}</span>
            </button>
          )
        })}
      </div>

      {/* 1. AMCS / COLLECTION CENTER SYNC CONSOLE */}
      {showAmcs && (
        <section className="space-y-4">
          <div className="bg-gradient-to-r from-indigo-700 to-blue-800 text-white rounded-2xl p-4 shadow-md flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-1.5 bg-white/20 text-white text-[11px] font-bold px-2.5 py-0.5 rounded-full mb-1.5">
                Automatic Milk Collection System (AMCS) Operator Bridge
              </div>
              <h2 className="text-lg font-bold">AMCS / Collection Center Sync</h2>
              <p className="text-xs text-blue-100 mt-0.5">
                Confirm queued weighing-scale &amp; Fat/SNF analyzer readings (Fat 2.0–10.0%, SNF 6.0–11.0%) to seal immutable SHA-256 logs and send SMS receipts.
              </p>
            </div>
            {showDemoControls && (
              <button
                type="button"
                disabled={amcsSyncing}
                onClick={handleSimulateOperatorConfirm}
                className="px-4 py-2.5 rounded-xl bg-white text-indigo-900 font-bold text-xs shadow hover:bg-blue-50 disabled:opacity-50 whitespace-nowrap cursor-pointer"
              >
                {amcsSyncing ? 'Confirming...' : 'Simulate AMCS Operator Confirm'}
              </button>
            )}
          </div>

          {amcsNotice && (
            <div
              className={`text-xs font-semibold px-4 py-2.5 rounded-xl border ${
                amcsNoticeType === 'error'
                  ? 'bg-red-50 border-red-200 text-red-800'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-800'
              }`}
            >
              {amcsNotice}
            </div>
          )}

          {/* Society & Operator Metadata + CSV Import */}
          <div className="bg-white border border-gray-200 rounded-2xl p-4 grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
            <div>
              <label className="text-[11px] font-bold text-gray-600 block mb-1">Society Code</label>
              <input
                type="text"
                value={amcsSocietyCode}
                onChange={(e) => setAmcsSocietyCode(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
              />
            </div>
            <div>
              <label className="text-[11px] font-bold text-gray-600 block mb-1">Operator Name</label>
              <input
                type="text"
                value={amcsOperatorName}
                onChange={(e) => setAmcsOperatorName(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
              />
            </div>
            <div>
              <label className="text-[11px] font-bold text-gray-600 block mb-1">Upload AMCS Session CSV</label>
              <label className="w-full px-3 py-2 rounded-lg border border-dashed border-indigo-300 bg-indigo-50/60 hover:bg-indigo-100/60 text-indigo-900 font-semibold text-xs flex items-center justify-center gap-2 cursor-pointer">
                <Upload className="w-3.5 h-3.5" />
                <span>{csvUploading ? 'Uploading CSV...' : 'Choose CSV & Sync'}</span>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  disabled={csvUploading}
                  onChange={handleAmcsCsvUpload}
                  className="hidden"
                />
              </label>
            </div>
          </div>

          {/* Operator Confirmation Queue */}
          <div className="bg-white border border-gray-200 rounded-2xl p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-gray-800">
                Operator Confirmation Queue ({amcsQueue.length} pending)
              </h3>
              <button
                type="button"
                disabled={amcsSyncing || amcsQueue.length === 0}
                onClick={() => handleConfirmAmcsBatch(amcsQueue)}
                className="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold disabled:opacity-50"
              >
                Confirm &amp; Sync All ({amcsQueue.length})
              </button>
            </div>

            <div className="overflow-x-auto border border-gray-100 rounded-xl">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 whitespace-nowrap">
                  <tr>
                    <th className="py-2 px-3">Farmer ID</th>
                    <th className="py-2 px-3">Member &amp; Phone</th>
                    <th className="py-2 px-3">Shift</th>
                    <th className="py-2 px-3 text-right">Litres</th>
                    <th className="py-2 px-3 text-right">Fat %</th>
                    <th className="py-2 px-3 text-right">SNF %</th>
                    <th className="py-2 px-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {amcsQueue.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="py-5 text-center text-gray-400">
                        {showDemoControls
                          ? 'Queue empty — add an entry below or click Simulate AMCS Operator Confirm.'
                          : 'Queue empty — add an entry below or upload an AMCS session CSV.'}
                      </td>
                    </tr>
                  ) : (
                    amcsQueue.map((item) => {
                      const matched = dairyMembers.find(
                        (m) => m.farmer_id.toUpperCase() === item.farmer_id.toUpperCase()
                      )
                      return (
                        <tr key={item.id} className="hover:bg-gray-50 whitespace-nowrap">
                          <td className="py-2 px-3 font-bold text-indigo-800">{item.farmer_id}</td>
                          <td className="py-2 px-3 text-gray-700">
                            {matched ? `${matched.name} (${matched.phone_number})` : 'Fallback Phone'}
                          </td>
                          <td className="py-2 px-3">{item.shift}</td>
                          <td className="py-2 px-3 text-right">{item.litres} L</td>
                          <td className="py-2 px-3 text-right">{item.fat}%</td>
                          <td className="py-2 px-3 text-right">{item.snf}%</td>
                          <td className="py-2 px-3 text-right">
                            <button
                              type="button"
                              disabled={amcsSyncing}
                              onClick={() => handleConfirmAmcsBatch([item])}
                              className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-[11px] disabled:opacity-50 whitespace-nowrap"
                            >
                              Confirm &amp; SMS
                            </button>
                          </td>
                        </tr>
                      )
                    })
                  )}
                </tbody>
              </table>
            </div>

            {/* Add entry to queue */}
            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 items-end pt-2 border-t border-gray-100">
              <div>
                <label className="text-[10px] font-bold text-gray-500 block mb-1">Farmer ID</label>
                <select
                  value={amcsNewItem.farmer_id}
                  onChange={(e) => setAmcsNewItem({ ...amcsNewItem, farmer_id: e.target.value })}
                  className="w-full px-2 py-1.5 rounded-lg border border-gray-200 text-xs bg-white"
                >
                  {(dairyMembers.length > 0 ? dairyMembers : [{ farmer_id: 'DCS-101', name: 'Ramesh Gowda' }]).map((m) => (
                    <option key={m.farmer_id} value={m.farmer_id}>
                      {m.farmer_id} ({m.name})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-[10px] font-bold text-gray-500 block mb-1">Shift</label>
                <select
                  value={amcsNewItem.shift}
                  onChange={(e) => setAmcsNewItem({ ...amcsNewItem, shift: e.target.value })}
                  className="w-full px-2 py-1.5 rounded-lg border border-gray-200 text-xs bg-white"
                >
                  <option value="AM">AM</option>
                  <option value="PM">PM</option>
                </select>
              </div>
              <div>
                <label className="text-[10px] font-bold text-gray-500 block mb-1">Litres</label>
                <input
                  type="number"
                  step="0.1"
                  value={amcsNewItem.litres}
                  onChange={(e) => setAmcsNewItem({ ...amcsNewItem, litres: e.target.value })}
                  className="w-full px-2 py-1.5 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <div>
                <label className="text-[10px] font-bold text-gray-500 block mb-1">Fat %</label>
                <input
                  type="number"
                  step="0.1"
                  value={amcsNewItem.fat}
                  onChange={(e) => setAmcsNewItem({ ...amcsNewItem, fat: e.target.value })}
                  className="w-full px-2 py-1.5 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <div>
                <label className="text-[10px] font-bold text-gray-500 block mb-1">SNF %</label>
                <input
                  type="number"
                  step="0.1"
                  value={amcsNewItem.snf}
                  onChange={(e) => setAmcsNewItem({ ...amcsNewItem, snf: e.target.value })}
                  className="w-full px-2 py-1.5 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <button
                type="button"
                onClick={() =>
                  setAmcsQueue((prev) => [
                    ...prev,
                    {
                      id: `q-${Date.now()}`,
                      farmer_id: amcsNewItem.farmer_id,
                      shift: amcsNewItem.shift,
                      litres: Number(amcsNewItem.litres),
                      fat: Number(amcsNewItem.fat),
                      snf: Number(amcsNewItem.snf),
                    },
                  ])
                }
                className="col-span-2 sm:col-span-1 px-3 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-900 text-white font-bold text-xs inline-flex items-center justify-center gap-1 whitespace-nowrap"
              >
                <Plus className="w-3.5 h-3.5 shrink-0" />
                Add to Queue
              </button>
            </div>
          </div>

          {/* Synced Results Log */}
          {amcsResults.length > 0 && (
            <div className="bg-white border border-gray-200 rounded-2xl p-4 space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gray-600">
                Recent AMCS Sync &amp; SMS Dispatch Results
              </h3>
              <div className="space-y-1.5">
                {amcsResults.slice(0, 8).map((r, idx) => (
                  <div
                    key={idx}
                    className={`border rounded-lg px-3 py-2 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${
                      r.status === 'rejected_hardware_malfunction'
                        ? 'bg-red-50 border-red-200 text-red-900'
                        : 'bg-gray-50 border-gray-200'
                    }`}
                  >
                    {r.status === 'rejected_hardware_malfunction' ? (
                      <>
                        <div>
                          <strong className="text-red-800">{r.farmer_id}</strong> ·{' '}
                          {r.calibration_warning}
                        </div>
                        <span className="text-[11px] font-bold px-2 py-0.5 rounded bg-red-100 text-red-800 shrink-0">
                          HARDWARE_MALFUNCTION
                        </span>
                      </>
                    ) : (
                      <>
                        <div>
                          <strong className="text-indigo-800">{r.farmer_id}</strong>{' '}
                          {r.farmer_name ? `(${r.farmer_name})` : ''} ·{' '}
                          {r.collection_log?.litres}L (F:{r.collection_log?.fat_pct}% S:{r.collection_log?.snf_pct}%) ={' '}
                          <strong>Rs.{r.collection_log?.total_amount}</strong>
                        </div>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-100 text-emerald-900">
                          SMS {r.sms_receipt?.status} · {r.phone_number}
                        </span>
                      </>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* 2. MANUAL POUR ENTRY & IMMUTABLE SOCIETY LEDGER */}
      {showManual && (
        <section className="space-y-4">
          {syncMessage && (
            <div
              className={`text-xs font-semibold px-4 py-2.5 rounded-xl border ${
                queuedNotice
                  ? 'bg-amber-50 border-amber-300 text-amber-900'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-800'
              }`}
            >
              {syncMessage}
            </div>
          )}

          {/* Manual Pour Entry Form */}
          <form
            onSubmit={handleLogPourSms}
            className="bg-white border border-gray-200 rounded-2xl p-4 space-y-3"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-gray-800">
                Manual Pour Entry (Log Pour &amp; Send SMS)
              </h3>
              <span className="text-[11px] text-gray-500">
                Records are SHA-256 sealed &amp; locked on confirmation
              </span>
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="relative flex-1">
                <label className="text-[11px] font-bold text-gray-600 block mb-1">
                  Farmer ID / Name / Phone (Auto-fills +91 Number)
                </label>
                <VoiceSearchInput
                  value={memberSearch}
                  onFocus={() => setShowMemberDropdown(true)}
                  onChange={(val) => {
                    setMemberSearch(val)
                    setShowMemberDropdown(true)
                  }}
                  placeholder="Search DCS-101, name, or +91 phone..."
                  inputClassName="rounded-lg bg-white text-xs py-2"
                />
                {showMemberDropdown && filteredMemberOptions.length > 0 && (
                  <div className="absolute z-20 mt-1 w-full bg-white border border-gray-200 rounded-xl shadow-lg max-h-48 overflow-y-auto">
                    {filteredMemberOptions.map((m) => (
                      <button
                        key={m.farmer_id}
                        type="button"
                        onClick={() => handleSelectMemberForPour(m)}
                        className="w-full text-left px-3 py-2 text-xs hover:bg-amber-50 flex items-center justify-between border-b border-gray-100 last:border-b-0"
                      >
                        <span>
                          <strong className="text-amber-800">{m.farmer_id}</strong> · {m.name}
                          {m.village ? <span className="text-gray-400"> ({m.village})</span> : null}
                        </span>
                        <span className="font-mono text-[11px] text-gray-600">{m.phone_number}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 text-xs shrink-0">
                <span className="text-[10px] font-bold text-amber-800 block">Selected Member &amp; SMS Target</span>
                <span className="font-mono font-semibold text-gray-800">
                  {pourForm.farmer_id || 'Custom'} · {pourForm.recipient_phone || '+919999999999'}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 items-end">
              <div>
                <label className="text-[11px] font-bold text-gray-600 block mb-1">Shift</label>
                <select
                  value={pourForm.shift}
                  onChange={(e) => setPourForm({ ...pourForm, shift: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs bg-white"
                >
                  <option value="AM">AM</option>
                  <option value="PM">PM</option>
                </select>
              </div>
              <div>
                <label className="text-[11px] font-bold text-gray-600 block mb-1">Litres (L)</label>
                <input
                  type="number"
                  step="0.1"
                  required
                  value={pourForm.litres}
                  onChange={(e) => setPourForm({ ...pourForm, litres: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <div>
                <label className="text-[11px] font-bold text-gray-600 block mb-1">Fat %</label>
                <input
                  type="number"
                  step="0.1"
                  required
                  value={pourForm.fat_pct}
                  onChange={(e) => setPourForm({ ...pourForm, fat_pct: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <div>
                <label className="text-[11px] font-bold text-gray-600 block mb-1">SNF %</label>
                <input
                  type="number"
                  step="0.1"
                  required
                  value={pourForm.snf_pct}
                  onChange={(e) => setPourForm({ ...pourForm, snf_pct: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={pourSubmitting}
                className="col-span-2 sm:col-span-1 px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-bold text-xs transition-all cursor-pointer disabled:opacity-50"
              >
                {pourSubmitting ? 'Sending SMS...' : 'Log Pour & Send SMS'}
              </button>
            </div>
          </form>

          {/* Immutable Society Collection Ledger */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 px-1">
              <h3 className="text-sm font-bold text-gray-800">
                Society Collection Logs (Immutable AMCS IoT Ledger)
              </h3>
              <span className="text-xs text-emerald-700 font-medium inline-flex items-center gap-1">
                <ShieldCheck className="w-3.5 h-3.5" />
                Confirmed pours are SHA-256 sealed and permanently locked against editing
              </span>
            </div>
            <PassbookTable
              logs={passbookLogs}
              loading={passbookLoading}
              fallbackMemberId={activeMemberId}
              expandedAuditId={expandedAuditId}
              onToggleAudit={(id) => setExpandedAuditId(expandedAuditId === id ? null : id)}
              showMemberName={true}
              showFinanceSync={false}
              distinctMembersCount={distinctMembersCount}
              memberNamesById={memberNamesById}
            />
          </div>

          {/* Recent Dairy SMS Alerts Sent */}
          <SmsAlertsBanner
            smsLogs={smsLogs}
            emptyMessage="No dairy SMS alerts sent yet. Log a milk pour or confirm an AMCS entry to dispatch a single-line SMS."
          />
        </section>
      )}

      {/* 3. SECURITY & HARDWARE INTEGRITY LOG */}
      {showSecurity && (
        <section className="bg-white border border-gray-200 rounded-2xl p-4 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                <ShieldAlert className="w-4 h-4 text-red-600" />
                Security &amp; Hardware Integrity Log
              </h3>
              <p className="text-xs text-gray-500">
                Flags blocked post-pour tamper attempts (HTTP 403), pre-confirmation IoT overrides, and out-of-range analyzer calibration faults.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={securityFilter}
                onChange={(e) => setSecurityFilter(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg border border-gray-200 text-xs bg-white font-semibold text-gray-700"
              >
                <option value="ALL">All Alerts</option>
                <option value="TAMPER_ATTEMPT">TAMPER_ATTEMPT</option>
                <option value="HARDWARE_MALFUNCTION">HARDWARE_MALFUNCTION</option>
              </select>
              <button
                type="button"
                onClick={loadSecurityAlerts}
                disabled={securityLoading}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-gray-200 bg-gray-50 hover:bg-gray-100 text-xs font-semibold text-gray-700 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${securityLoading ? 'animate-spin' : ''}`} />
                Refresh
              </button>
            </div>
          </div>

          {securityLoading ? (
            <div className="py-6 text-center text-xs text-gray-400">Loading security alerts...</div>
          ) : securityAlerts.length === 0 ? (
            <div className="py-6 text-center bg-emerald-50/50 border border-emerald-100 rounded-xl text-xs text-emerald-800 font-medium">
              No tamper attempts or hardware malfunction alerts recorded. All AMCS sensors and locked pours are intact.
            </div>
          ) : (
            <div className="space-y-2">
              {securityAlerts.map((alert) => {
                const isTamper = alert.alert_type === 'TAMPER_ATTEMPT'
                return (
                  <div
                    key={alert.id}
                    className={`border rounded-xl p-3 text-xs space-y-1.5 ${
                      isTamper
                        ? 'bg-red-50/70 border-red-200'
                        : 'bg-amber-50/70 border-amber-200'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            isTamper
                              ? 'bg-red-100 text-red-800 border border-red-200'
                              : 'bg-amber-100 text-amber-900 border border-amber-200'
                          }`}
                        >
                          {isTamper ? (
                            <ShieldAlert className="w-3 h-3" />
                          ) : (
                            <AlertTriangle className="w-3 h-3" />
                          )}
                          {alert.alert_type}
                        </span>
                        {alert.farmer_id && (
                          <span className="font-bold text-gray-800">{alert.farmer_id}</span>
                        )}
                        {alert.pour_id != null && (
                          <span className="font-mono text-[11px] text-gray-600">
                            Pour #{alert.pour_id}
                          </span>
                        )}
                        {alert.operator_name && (
                          <span className="text-[11px] text-gray-600">
                            Operator: <strong>{alert.operator_name}</strong>
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                            alert.sms_dispatched
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-gray-100 text-gray-600'
                          }`}
                        >
                          {alert.sms_dispatched ? 'Security SMS Dispatched' : 'No SMS'}
                        </span>
                        {alert.created_at && (
                          <span className="text-[10px] text-gray-500 font-mono">
                            {new Date(alert.created_at).toLocaleString()}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="text-gray-800 leading-relaxed">{alert.details}</p>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      {/* 4. DAIRY MEMBERS DIRECTORY */}
      {showMembers && (
        <section className="bg-white border border-gray-200 rounded-2xl p-4 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                <Users className="w-4 h-4 text-amber-600" />
                Dairy Members Directory (Farmer ID &amp; +91 Phone Lookup)
              </h3>
              <p className="text-xs text-gray-500">
                Click any Member Name to view whole-month pour history &amp; totals, select a member for manual pour entry, or register a new member.
              </p>
            </div>
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <VoiceSearchInput
                value={directorySearch}
                onChange={setDirectorySearch}
                placeholder="Search ID, name, +91 phone..."
                className="w-full sm:w-64"
                inputClassName="py-1.5 rounded-lg bg-white text-xs"
              />
              <button
                type="button"
                onClick={() => {
                  setCreatedMemberResult(null)
                  setMemberModalError('')
                  setIsAddMemberModalOpen(true)
                }}
                className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs shadow-sm whitespace-nowrap cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>+ Add New Member</span>
              </button>
            </div>
          </div>

          {memberNotice && (
            <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold px-3 py-2 rounded-lg">
              {memberNotice}
            </div>
          )}

          <div className="overflow-x-auto border border-gray-100 rounded-xl">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 whitespace-nowrap">
                <tr>
                  <th className="py-2 px-3">Member ID</th>
                  <th className="py-2 px-3">Name</th>
                  <th className="py-2 px-3">Phone</th>
                  <th className="py-2 px-3">Bank Account</th>
                  <th className="py-2 px-3">Village</th>
                  <th className="py-2 px-3 text-right">Cattle</th>
                  <th className="py-2 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filteredDirectoryMembers.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-4 text-center text-gray-400">
                      No matching dairy members found.
                    </td>
                  </tr>
                ) : (
                  filteredDirectoryMembers.map((m) => (
                    <tr key={m.farmer_id} className="hover:bg-amber-50/40 whitespace-nowrap">
                      <td className="py-2 px-3 font-bold font-mono text-amber-800">{m.farmer_id}</td>
                      <td className="py-2 px-3 font-medium text-gray-900">
                        <button
                          type="button"
                          onClick={() => handleOpenMemberHistory(m)}
                          className="text-left font-semibold text-blue-700 hover:text-blue-900 hover:underline cursor-pointer"
                          title="Click to view monthly pour history & totals"
                        >
                          {m.name}
                        </button>
                        {m.user_id === 'default_farmer' && (
                          <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-bold">
                            Primary Profile
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-3 font-mono text-gray-700">{m.phone_number || '—'}</td>
                      <td className="py-2 px-3 text-gray-700">
                        {m.bank_account_last3 ? (
                          <div>
                            <span className="font-mono font-semibold text-sky-900">
                              XXXXXX{m.bank_account_last3}
                            </span>
                            {m.bank_name && (
                              <span className="block text-[10px] text-gray-500">{m.bank_name}</span>
                            )}
                          </div>
                        ) : (
                          <span className="text-gray-400">—</span>
                        )}
                      </td>
                      <td className="py-2 px-3 text-gray-500">{m.village || '—'}</td>
                      <td className="py-2 px-3 text-right">{m.cattle_count}</td>
                      <td className="py-2 px-3 text-right">
                        <div className="inline-flex items-center justify-end gap-1.5 flex-wrap">
                          <button
                            type="button"
                            onClick={() => setCertificateMember(m)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-100 hover:bg-emerald-200 text-emerald-900 font-bold text-[11px] cursor-pointer whitespace-nowrap"
                          >
                            <Award className="w-3 h-3" />
                            Issue Yield Certificate
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSelectMemberForPour(m)}
                            className="px-2.5 py-1 rounded bg-amber-100 hover:bg-amber-200 text-amber-900 font-bold text-[11px] cursor-pointer whitespace-nowrap"
                          >
                            Select for Pour
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* MEMBER MONTHLY POUR HISTORY MODAL */}
      {selectedHistoryMember && (
        <div
          className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setSelectedHistoryMember(null)}
        >
          <div
            className="bg-white rounded-2xl border border-gray-200 shadow-2xl w-full max-w-3xl max-h-[90vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div className="px-5 py-4 bg-gradient-to-r from-blue-700 to-indigo-800 text-white flex items-start justify-between gap-3">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-blue-100">
                  Member Monthly Pour History
                </div>
                <h3 className="text-lg font-bold mt-0.5">
                  {memberHistoryData?.member?.name || selectedHistoryMember.name}
                </h3>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-blue-100 mt-1.5">
                  <span className="inline-flex items-center gap-1 font-mono bg-white/15 px-2 py-0.5 rounded-md font-bold text-white">
                    ID: {memberHistoryData?.member?.farmer_id || selectedHistoryMember.farmer_id}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5" />
                    {memberHistoryData?.member?.village || selectedHistoryMember.village || 'Village not specified'}
                  </span>
                  <span className="inline-flex items-center gap-1 font-mono">
                    <Landmark className="w-3.5 h-3.5" />
                    {memberHistoryData?.member?.bank_account_last3 || selectedHistoryMember.bank_account_last3
                      ? `XXXXXX${memberHistoryData?.member?.bank_account_last3 || selectedHistoryMember.bank_account_last3}`
                      : 'Bank N/A'}
                    {(memberHistoryData?.member?.bank_name || selectedHistoryMember.bank_name)
                      ? ` (${memberHistoryData?.member?.bank_name || selectedHistoryMember.bank_name})`
                      : ''}
                  </span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedHistoryMember(null)}
                className="p-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-white cursor-pointer"
                aria-label="Close member monthly history"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-5 space-y-4 overflow-y-auto">
              {/* Month Selector + Two Summary Cards */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-xs font-semibold text-gray-700">
                  <Calendar className="w-4 h-4 text-blue-600" />
                  <label htmlFor="member-history-month">Billing Month:</label>
                  <input
                    id="member-history-month"
                    type="month"
                    value={historyMonth}
                    onChange={(e) => handleHistoryMonthChange(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg border border-gray-200 text-xs font-semibold bg-gray-50"
                  />
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs text-gray-500">
                    {memberHistoryData?.pours?.length || 0} confirmed pour{(memberHistoryData?.pours?.length || 0) === 1 ? '' : 's'}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const targetMember = memberHistoryData?.member || selectedHistoryMember
                      setSelectedHistoryMember(null)
                      setCertificateMember(targetMember)
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold cursor-pointer shadow-xs"
                  >
                    <Award className="w-3.5 h-3.5" />
                    Issue Yield Certificate
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="bg-blue-50 border border-blue-200 rounded-xl p-4">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-blue-800 flex items-center gap-1.5">
                    <Droplet className="w-3.5 h-3.5 text-blue-600" />
                    Total Litres This Month
                  </div>
                  <div className="text-2xl font-extrabold text-blue-950 mt-1">
                    {Number(memberHistoryData?.total_litres_month || 0).toFixed(2)} L
                  </div>
                </div>
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-800">
                    Total Amount This Month
                  </div>
                  <div className="text-2xl font-extrabold text-emerald-950 mt-1">
                    Rs.{Number(memberHistoryData?.total_amount_month || 0).toLocaleString()}
                  </div>
                </div>
              </div>

              {memberHistoryError && (
                <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-semibold px-3 py-2 rounded-lg">
                  {memberHistoryError}
                </div>
              )}

              {/* Full Monthly Pour Table */}
              <div className="overflow-x-auto border border-gray-200 rounded-xl">
                <table className="w-full text-left text-xs">
                  <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200">
                    <tr>
                      <th className="py-2.5 px-3">Date</th>
                      <th className="py-2.5 px-3">Shift</th>
                      <th className="py-2.5 px-3 text-right">Litres</th>
                      <th className="py-2.5 px-3 text-right">Fat %</th>
                      <th className="py-2.5 px-3 text-right">SNF %</th>
                      <th className="py-2.5 px-3 text-right">Amount</th>
                      <th className="py-2.5 px-3 text-center">IoT Integrity</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {memberHistoryLoading ? (
                      <tr>
                        <td colSpan={7} className="py-6 text-center text-gray-400">
                          Loading monthly pour history...
                        </td>
                      </tr>
                    ) : !memberHistoryData?.pours || memberHistoryData.pours.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="py-6 text-center text-gray-400">
                          No confirmed milk pours found for {historyMonth}.
                        </td>
                      </tr>
                    ) : (
                      memberHistoryData.pours.map((p) => (
                        <tr key={p.id} className="hover:bg-gray-50">
                          <td className="py-2 px-3 font-medium text-gray-900">{p.collection_date}</td>
                          <td className="py-2 px-3">
                            <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-amber-100 text-amber-800">
                              {p.shift}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-right">{p.litres} L</td>
                          <td className="py-2 px-3 text-right">{p.fat_pct}%</td>
                          <td className="py-2 px-3 text-right">{p.snf_pct}%</td>
                          <td className="py-2 px-3 text-right font-bold text-gray-900">
                            Rs.{Number(p.total_amount).toLocaleString()}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200 whitespace-nowrap">
                              <ShieldCheck className="w-3 h-3 text-emerald-700" />
                              IoT Verified • Locked
                              {p.integrity_hash ? (
                                <span className="font-mono text-[9px] text-emerald-700">
                                  #{p.integrity_hash.slice(0, 8)}
                                </span>
                              ) : null}
                            </span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* + ADD NEW MEMBER MODAL */}
      {isAddMemberModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setIsAddMemberModalOpen(false)}
        >
          <div
            className="bg-white rounded-2xl border border-gray-200 shadow-2xl w-full max-w-md overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 bg-emerald-700 text-white flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold">Add New Dairy Member</h3>
                <p className="text-[11px] text-emerald-100">
                  Milk Union Member ID (e.g. DCS-106) is auto-generated sequentially.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsAddMemberModalOpen(false)}
                className="p-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-white cursor-pointer"
                aria-label="Close add member modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 space-y-4">
              {createdMemberResult && (
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4 space-y-2">
                  <div className="flex items-center gap-2 text-emerald-800 font-bold text-xs">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    Member Registered Successfully
                  </div>
                  <div className="bg-white border border-emerald-200 rounded-lg px-3 py-2.5 flex items-center justify-between">
                    <div>
                      <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
                        Generated Milk Union Member ID
                      </div>
                      <div className="text-lg font-extrabold font-mono text-amber-800">
                        {createdMemberResult.farmer_id}
                      </div>
                    </div>
                    <div className="text-right text-xs">
                      <div className="font-bold text-gray-900">{createdMemberResult.name}</div>
                      {createdMemberResult.bank_account_last3 && (
                        <div className="font-mono text-[11px] text-sky-900">
                          XXXXXX{createdMemberResult.bank_account_last3}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {memberModalError && (
                <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-semibold px-3 py-2 rounded-lg">
                  {memberModalError}
                </div>
              )}

              <form onSubmit={handleSaveMember} className="space-y-3">
                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Member Name <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Kavitha Rao"
                    value={memberForm.name}
                    onChange={(e) => setMemberForm({ ...memberForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                  />
                </div>

                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Village <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Maddur, Mandya"
                    value={memberForm.village}
                    onChange={(e) => setMemberForm({ ...memberForm, village: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                  />
                </div>

                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Bank Account Number <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    inputMode="numeric"
                    placeholder="Enter full bank account number"
                    value={memberForm.bank_account_number}
                    onChange={(e) =>
                      setMemberForm({ ...memberForm, bank_account_number: e.target.value })
                    }
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs font-mono"
                  />
                  <p className="text-[10px] text-gray-500 mt-1">
                    Only the last 3 digits are stored for payout privacy
                    {memberForm.bank_account_number.replace(/\D/g, '').length >= 3
                      ? ` -> Masked as XXXXXX${memberForm.bank_account_number.replace(/\D/g, '').slice(-3)}`
                      : '.'}
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-bold text-gray-700 block mb-1">
                      Phone Number <span className="text-gray-400 font-normal">(optional)</span>
                    </label>
                    <input
                      type="tel"
                      placeholder="+919845000000"
                      value={memberForm.phone_number}
                      onChange={(e) =>
                        setMemberForm({ ...memberForm, phone_number: e.target.value })
                      }
                      className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-gray-700 block mb-1">
                      Bank Name <span className="text-gray-400 font-normal">(optional)</span>
                    </label>
                    <input
                      type="text"
                      placeholder="Karnataka Gramin Bank"
                      value={memberForm.bank_name}
                      onChange={(e) =>
                        setMemberForm({ ...memberForm, bank_name: e.target.value })
                      }
                      className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
                  <button
                    type="button"
                    onClick={() => setIsAddMemberModalOpen(false)}
                    className="px-3.5 py-2 rounded-lg border border-gray-200 text-xs font-semibold text-gray-700 hover:bg-gray-50 cursor-pointer"
                  >
                    Close
                  </button>
                  <button
                    type="submit"
                    disabled={memberSaving}
                    className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs disabled:opacity-50 cursor-pointer"
                  >
                    {memberSaving ? 'Registering...' : 'Create Member & Generate ID'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}
      {/* AUTHORIZE & PRINT CATTLE MILK YIELD CERTIFICATE MODAL */}
      <MilkYieldCertificateModal
        isOpen={!!certificateMember}
        onClose={() => setCertificateMember(null)}
        member={certificateMember}
        defaultSecretary={amcsOperatorName}
        defaultSocietyCode={amcsSocietyCode}
        onOpenVerifier={onOpenCertificateVerifier}
      />
    </div>
  )
}
