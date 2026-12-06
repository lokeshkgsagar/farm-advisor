import React, { useState, useEffect, useCallback } from 'react'
import {
  ShieldCheck,
  Users,
  Tractor,
  Milk,
  Store,
  Wrench,
  Bell,
  Award,
  Activity,
  RefreshCw,
  AlertTriangle,
  FileText,
  MessageSquare,
  CheckCircle2,
  XCircle,
  ArrowRight,
  Loader2,
  Database,
  Stethoscope,
  MapPin,
  PhoneCall,
  Clock,
  Sprout,
  Plus,
  GraduationCap,
  Crown,
} from 'lucide-react'
import { adminApi, helpApi } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { HELP_CATEGORIES } from './HelpContactsPage'

const PORTAL_INSPECT_CARDS = [
  {
    portalRole: 'farmer',
    label: 'Farmer View',
    desc: 'Advisory, Markets, Weather, Dairy Passbook & Finance',
    icon: Tractor,
    accent: 'border-emerald-200 bg-emerald-50/70 hover:border-emerald-400 text-emerald-900',
    iconBg: 'bg-emerald-600 text-white',
  },
  {
    portalRole: 'milk_collection_center',
    label: 'Milk Collection Center',
    desc: 'AMCS Sync, Members, Security Alerts & Yield Certs',
    icon: Milk,
    accent: 'border-blue-200 bg-blue-50/70 hover:border-blue-400 text-blue-900',
    iconBg: 'bg-blue-600 text-white',
  },
  {
    portalRole: 'shop_owner',
    label: 'Agri-Shop Owner',
    desc: 'Sales & Stock Ledger, Farmer Credit & Trust Scores',
    icon: Store,
    accent: 'border-indigo-200 bg-indigo-50/70 hover:border-indigo-400 text-indigo-900',
    iconBg: 'bg-indigo-600 text-white',
  },
  {
    portalRole: 'service_provider',
    label: 'Service Provider',
    desc: 'Field Jobs, Parts vs. Profit & Verified Ratings',
    icon: Wrench,
    accent: 'border-amber-200 bg-amber-50/70 hover:border-amber-400 text-amber-900',
    iconBg: 'bg-amber-600 text-white',
  },
]

const ROLE_LABELS = {
  farmer: { label: 'Farmer', cls: 'bg-emerald-100 text-emerald-800' },
  amcs_operator: { label: 'Milk Center', cls: 'bg-blue-100 text-blue-800' },
  agri_shop: { label: 'Agri-Shop', cls: 'bg-indigo-100 text-indigo-800' },
  service_provider: { label: 'Service Pro', cls: 'bg-amber-100 text-amber-800' },
  admin: { label: 'Admin', cls: 'bg-slate-800 text-emerald-300' },
}

export default function AdminDashboardPage({ onSwitchPortal }) {
  const { user } = useAuth()
  const [overview, setOverview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [auditTab, setAuditTab] = useState('security') // 'security' | 'pours' | 'sms'
  const [reviewingDoctorId, setReviewingDoctorId] = useState(null)
  const [reviewNotice, setReviewNotice] = useState(null)
  const [reviewingContactId, setReviewingContactId] = useState(null)
  const [specialistNotice, setSpecialistNotice] = useState(null)
  const [showAddSpecialistForm, setShowAddSpecialistForm] = useState(false)
  const [savingSpecialist, setSavingSpecialist] = useState(false)
  const [updatingPassUserId, setUpdatingPassUserId] = useState(null)
  const [passNotice, setPassNotice] = useState(null)
  const [specialistForm, setSpecialistForm] = useState({
    category: 'Agronomist',
    name: '',
    qualification_or_reg: '',
    specialization: '',
    phone: '',
    location: '',
    notes: '',
  })

  const loadOverview = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await adminApi.getOverview()
      setOverview(res.data)
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load Admin Governance overview.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadOverview()
  }, [loadOverview])

  const users = overview?.users || { total: 0, verified: 0, by_role: {}, recent: [] }
  const stats = overview?.stats || {}
  const alerts = overview?.alerts || {}
  const auditLogs = overview?.audit_logs || { security_alerts: [], pour_audits: [], sms_logs: [] }
  const pendingVetDoctors = overview?.pending_vet_doctors || []
  const pendingServiceContacts = overview?.pending_service_contacts || []
  const system = overview?.system || {}

  const handleReviewServiceContact = async (contactId, action) => {
    setReviewingContactId(contactId)
    setSpecialistNotice(null)
    try {
      const res = await adminApi.reviewServiceContact(contactId, action)
      const contactName = res?.data?.contact?.name || `Specialist #${contactId}`
      setSpecialistNotice({
        type: action === 'approve' ? 'success' : 'warning',
        text:
          action === 'approve'
            ? `Approved "${contactName}" — now live in Farmer Help & Service.`
            : `Rejected "${contactName}" — excluded from the public directory.`,
      })
      await loadOverview()
    } catch (err) {
      setSpecialistNotice({
        type: 'error',
        text: err?.response?.data?.detail || `Failed to ${action} specialist application.`,
      })
    } finally {
      setReviewingContactId(null)
    }
  }

  const handleAddVerifiedSpecialist = async (e) => {
    e.preventDefault()
    setSavingSpecialist(true)
    setSpecialistNotice(null)
    try {
      const res = await helpApi.createContact({
        category: specialistForm.category,
        name: specialistForm.name,
        qualification_or_reg: specialistForm.qualification_or_reg?.trim() || null,
        specialization: specialistForm.specialization?.trim() || null,
        phone: specialistForm.phone,
        location: specialistForm.location,
        notes: specialistForm.notes?.trim() || null,
      })
      setSpecialistNotice({
        type: 'success',
        text: `Published verified specialist "${res?.data?.name || specialistForm.name}" to Farmer Help & Service.`,
      })
      setSpecialistForm({
        category: 'Agronomist',
        name: '',
        qualification_or_reg: '',
        specialization: '',
        phone: '',
        location: '',
        notes: '',
      })
      setShowAddSpecialistForm(false)
      await loadOverview()
    } catch (err) {
      setSpecialistNotice({
        type: 'error',
        text: err?.response?.data?.detail || 'Failed to add verified specialist.',
      })
    } finally {
      setSavingSpecialist(false)
    }
  }

  const handleToggleMonthlyPass = async (targetUser) => {
    const nextPlan = targetUser.is_monthly_pass ? 'free' : 'monthly_pass'
    setUpdatingPassUserId(targetUser.id)
    setPassNotice(null)
    try {
      const res = await adminApi.updateUserSubscription(targetUser.id, nextPlan, 30)
      const updatedUser = res?.data?.user
      setPassNotice({
        type: nextPlan === 'monthly_pass' ? 'success' : 'warning',
        text:
          nextPlan === 'monthly_pass'
            ? `Activated 30-day Monthly Pass for "${updatedUser?.full_name || targetUser.full_name}".`
            : `Revoked Monthly Pass for "${updatedUser?.full_name || targetUser.full_name}" (reverted to Free Tier).`,
      })
      await loadOverview()
    } catch (err) {
      setPassNotice({
        type: 'error',
        text: err?.response?.data?.detail || 'Failed to update subscription pass.',
      })
    } finally {
      setUpdatingPassUserId(null)
    }
  }

  const handleReviewVetDoctor = async (doctorId, action) => {
    setReviewingDoctorId(doctorId)
    setReviewNotice(null)
    try {
      const res = await adminApi.reviewVetDoctor(doctorId, action)
      const docName = res?.data?.doctor?.name || `Doctor #${doctorId}`
      setReviewNotice({
        type: action === 'approve' ? 'success' : 'warning',
        text:
          action === 'approve'
            ? `Approved "${docName}" — now visible in the verified farmer directory.`
            : `Rejected "${docName}" — excluded from the farmer directory.`,
      })
      await loadOverview()
    } catch (err) {
      setReviewNotice({
        type: 'error',
        text: err?.response?.data?.detail || `Failed to ${action} vet doctor application.`,
      })
    } finally {
      setReviewingDoctorId(null)
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-3.5 sm:px-6 py-5 space-y-5">
      {/* Executive Header */}
      <section className="rounded-2xl bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950 text-white p-5 sm:p-6 shadow-lg border border-slate-800">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3.5">
            <div className="w-12 h-12 rounded-2xl bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center shrink-0">
              <ShieldCheck className="w-6 h-6 text-emerald-400" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg sm:text-xl font-extrabold tracking-tight">
                  Platform Governance & System Overview
                </h2>
                <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                  role=&quot;admin&quot;
                </span>
              </div>
              <p className="text-xs text-slate-300 mt-1">
                Signed in as <span className="font-bold text-white">{user?.full_name || 'Platform Administrator'}</span>
                {user?.linked_entity_id ? ` · ${user.linked_entity_id}` : ''}
                {system?.env ? ` · ENV: ${system.env}` : ''}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={loadOverview}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-bold text-slate-100 transition-colors disabled:opacity-60"
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5 text-emerald-400" />}
            <span>Refresh Telemetry</span>
          </button>
        </div>

        {/* Quick Portal Inspector Row */}
        <div className="mt-5 pt-4 border-t border-slate-800">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2.5">
            Quick Portal Inspector — Switch View Anytime
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
            {PORTAL_INSPECT_CARDS.map((p) => {
              const Icon = p.icon
              return (
                <button
                  key={p.portalRole}
                  type="button"
                  onClick={() => onSwitchPortal?.(p.portalRole)}
                  className="text-left rounded-xl bg-slate-800/80 hover:bg-slate-800 border border-slate-700 hover:border-emerald-500/50 p-3 transition-all flex items-center justify-between gap-2.5 group"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${p.iconBg}`}>
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-white truncate">{p.label}</p>
                      <p className="text-[10px] text-slate-400 truncate">{p.desc}</p>
                    </div>
                  </div>
                  <ArrowRight className="w-4 h-4 text-slate-400 group-hover:text-emerald-400 shrink-0 transition-transform group-hover:translate-x-0.5" />
                </button>
              )
            })}
          </div>
        </div>
      </section>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 rounded-xl px-4 py-3 text-xs font-semibold flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* System Metrics Grid */}
      <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Total Users</span>
            <Users className="w-4 h-4 text-emerald-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{users.total ?? 0}</p>
          <p className="text-[10px] text-emerald-700 font-semibold mt-0.5">
            {users.verified ?? 0} verified accounts
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Dairy Members</span>
            <Milk className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{stats.dairy_members ?? 0}</p>
          <p className="text-[10px] text-blue-700 font-semibold mt-0.5">
            {stats.dairy_pours ?? 0} pours · {stats.dairy_litres_total ?? 0} L
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Yield Certs</span>
            <Award className="w-4 h-4 text-emerald-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{stats.certificates ?? 0}</p>
          <p className="text-[10px] text-gray-500 font-medium mt-0.5">SHA-256 sealed</p>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Business Ledger</span>
            <Store className="w-4 h-4 text-indigo-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{stats.business_ledger_entries ?? 0}</p>
          <p className="text-[10px] text-gray-500 font-medium mt-0.5">
            {stats.verified_reviews ?? 0} verified reviews
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Farm Ledger</span>
            <Database className="w-4 h-4 text-amber-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{stats.farm_ledger_entries ?? 0}</p>
          <p className="text-[10px] text-gray-500 font-medium mt-0.5">
            {stats.schemes ?? 0} schemes · {stats.commodities ?? 0} crops
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-2xs">
          <div className="flex items-center justify-between text-gray-500 text-[11px] font-bold">
            <span>Daily Alerts</span>
            <Bell className="w-4 h-4 text-rose-600" />
          </div>
          <p className="text-2xl font-extrabold text-gray-900 mt-1">{alerts.today_dispatched ?? 0}</p>
          <p className="text-[10px] text-gray-500 font-medium mt-0.5">
            IST {alerts.today_ist || 'Today'} · {alerts.total_dispatched ?? 0} total
          </p>
        </div>
      </section>

      {/* Pending Specialist & Agronomist Approvals + Add Verified Specialist */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-2xs overflow-hidden">
        <div className="px-4 py-3 border-b border-gray-100 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sprout className="w-4 h-4 text-emerald-600" />
            <h3 className="text-sm font-extrabold text-gray-900">
              Pending Specialist Approvals &amp; Agronomist Directory
            </h3>
            <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
              pendingServiceContacts.length > 0
                ? 'bg-amber-100 text-amber-800 border border-amber-200'
                : 'bg-emerald-100 text-emerald-800'
            }`}>
              {pendingServiceContacts.length} pending
            </span>
          </div>
          <button
            type="button"
            onClick={() => setShowAddSpecialistForm((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-2xs transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>{showAddSpecialistForm ? 'Close Form' : '+ Add Verified Agronomist / Specialist'}</span>
          </button>
        </div>

        <div className="p-4 space-y-4">
          {specialistNotice && (
            <div
              className={`rounded-xl px-3.5 py-2.5 text-xs font-semibold border flex items-center justify-between gap-2 ${
                specialistNotice.type === 'success'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                  : specialistNotice.type === 'warning'
                    ? 'bg-amber-50 border-amber-200 text-amber-800'
                    : 'bg-red-50 border-red-200 text-red-800'
              }`}
            >
              <span>{specialistNotice.text}</span>
              <button
                type="button"
                onClick={() => setSpecialistNotice(null)}
                className="text-[11px] underline opacity-80 hover:opacity-100"
              >
                Dismiss
              </button>
            </div>
          )}

          {showAddSpecialistForm && (
            <form
              onSubmit={handleAddVerifiedSpecialist}
              className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 space-y-3"
            >
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-extrabold uppercase tracking-wider text-emerald-900">
                  Publish Admin-Verified Agronomist / Specialist
                </h4>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Category *</label>
                  <select
                    value={specialistForm.category}
                    onChange={(e) => setSpecialistForm({ ...specialistForm, category: e.target.value })}
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  >
                    {HELP_CATEGORIES.map((cat) => (
                      <option key={cat.value} value={cat.value}>
                        {cat.fallback || cat.value}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Full Name *</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Dr. Suresh Kulkarni"
                    value={specialistForm.name}
                    onChange={(e) => setSpecialistForm({ ...specialistForm, name: e.target.value })}
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Qualification / Reg No.</label>
                  <input
                    type="text"
                    placeholder="e.g. M.Sc. Agronomy (UAS Bengaluru)"
                    value={specialistForm.qualification_or_reg}
                    onChange={(e) =>
                      setSpecialistForm({ ...specialistForm, qualification_or_reg: e.target.value })
                    }
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Specialization</label>
                  <input
                    type="text"
                    placeholder="e.g. Paddy, Areca & Soil Nutrient Management"
                    value={specialistForm.specialization}
                    onChange={(e) => setSpecialistForm({ ...specialistForm, specialization: e.target.value })}
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Phone *</label>
                  <input
                    type="text"
                    required
                    placeholder="+91 98450 12345"
                    value={specialistForm.phone}
                    onChange={(e) => setSpecialistForm({ ...specialistForm, phone: e.target.value })}
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-gray-700 mb-1">Location / District *</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Sagara / Shivamogga"
                    value={specialistForm.location}
                    onChange={(e) => setSpecialistForm({ ...specialistForm, location: e.target.value })}
                    className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-bold text-gray-700 mb-1">Advisory Notes</label>
                <input
                  type="text"
                  placeholder="Optional crops, office hours, or field advisory notes"
                  value={specialistForm.notes}
                  onChange={(e) => setSpecialistForm({ ...specialistForm, notes: e.target.value })}
                  className="w-full text-xs bg-white border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowAddSpecialistForm(false)}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-gray-200 text-gray-600 hover:bg-gray-100"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingSpecialist}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-2xs disabled:opacity-60"
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>{savingSpecialist ? 'Publishing...' : 'Publish Verified Specialist'}</span>
                </button>
              </div>
            </form>
          )}

          {pendingServiceContacts.length === 0 ? (
            <div className="text-center py-6 text-xs text-gray-500 bg-slate-50 rounded-xl border border-dashed border-gray-200">
              No pending Agronomist or Service Specialist applications awaiting approval.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {pendingServiceContacts.map((item) => {
                const isBusy = reviewingContactId === item.id
                return (
                  <div
                    key={item.id}
                    className="rounded-xl border border-amber-200 bg-amber-50/30 p-3.5 flex flex-col justify-between gap-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold border bg-emerald-50 text-emerald-800 border-emerald-200">
                          {item.category}
                        </span>
                        {item.qualification_or_reg ? (
                          <span className="inline-flex items-center gap-1 text-[10px] font-mono font-bold px-2 py-0.5 rounded-md bg-white border border-sky-200 text-sky-800">
                            <GraduationCap className="w-3 h-3" />
                            <span>{item.qualification_or_reg}</span>
                          </span>
                        ) : (
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-gray-100 text-gray-600">
                            No Qual / Reg
                          </span>
                        )}
                      </div>

                      <h4 className="font-bold text-gray-900 text-sm">{item.name}</h4>

                      {item.specialization && (
                        <p className="text-xs text-gray-700">
                          <span className="font-semibold">Specialization:</span> {item.specialization}
                        </p>
                      )}

                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-gray-600">
                        <span className="inline-flex items-center gap-1">
                          <PhoneCall className="w-3 h-3 text-emerald-600" />
                          {item.phone}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="w-3 h-3 text-emerald-600" />
                          {item.location}
                        </span>
                      </div>

                      {item.notes && (
                        <p className="text-[11px] text-gray-600 bg-white/70 rounded-lg p-2 border border-amber-100">
                          {item.notes}
                        </p>
                      )}

                      {item.submitted_by_name && (
                        <p className="text-[10px] text-gray-500">
                          Submitted by: <span className="font-semibold text-gray-700">{item.submitted_by_name}</span>
                        </p>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-amber-200/70">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleReviewServiceContact(item.id, 'reject')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 transition-colors disabled:opacity-50"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Reject</span>
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleReviewServiceContact(item.id, 'approve')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-2xs transition-colors disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>{isBusy ? 'Processing...' : 'Approve'}</span>
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </section>

      {/* Pending Vet Verifications Queue */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-2xs overflow-hidden">
        <div className="px-4 py-3 border-b border-gray-100 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Stethoscope className="w-4 h-4 text-emerald-600" />
            <h3 className="text-sm font-extrabold text-gray-900">
              Pending Vet Verifications
            </h3>
            <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
              pendingVetDoctors.length > 0
                ? 'bg-amber-100 text-amber-800 border border-amber-200'
                : 'bg-emerald-100 text-emerald-800'
            }`}>
              {pendingVetDoctors.length} pending
            </span>
          </div>
          <p className="text-[11px] text-gray-500">
            Review service provider applications before publishing to the farmer directory
          </p>
        </div>

        <div className="p-4 space-y-3">
          {reviewNotice && (
            <div
              className={`rounded-xl px-3.5 py-2.5 text-xs font-semibold border flex items-center justify-between gap-2 ${
                reviewNotice.type === 'success'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                  : reviewNotice.type === 'warning'
                    ? 'bg-amber-50 border-amber-200 text-amber-800'
                    : 'bg-red-50 border-red-200 text-red-800'
              }`}
            >
              <span>{reviewNotice.text}</span>
              <button
                type="button"
                onClick={() => setReviewNotice(null)}
                className="text-[11px] underline opacity-80 hover:opacity-100"
              >
                Dismiss
              </button>
            </div>
          )}

          {pendingVetDoctors.length === 0 ? (
            <div className="text-center py-6 text-xs text-gray-500 bg-slate-50 rounded-xl border border-dashed border-gray-200">
              No pending Cow &amp; Vet Doctor applications awaiting verification.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {pendingVetDoctors.map((doc) => {
                const isBusy = reviewingDoctorId === doc.id
                return (
                  <div
                    key={doc.id}
                    className="rounded-xl border border-amber-200 bg-amber-50/30 p-3.5 flex flex-col justify-between gap-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          doc.doctor_type === 'Veterinary Doctor'
                            ? 'bg-blue-50 text-blue-800 border-blue-200'
                            : 'bg-amber-50 text-amber-800 border-amber-200'
                        }`}>
                          {doc.doctor_type}
                        </span>
                        {doc.registration_number ? (
                          <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-md bg-white border border-emerald-200 text-emerald-800">
                            Reg: {doc.registration_number}
                          </span>
                        ) : (
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-gray-100 text-gray-600">
                            No Reg. No.
                          </span>
                        )}
                      </div>

                      <h4 className="font-bold text-gray-900 text-sm">{doc.name}</h4>

                      {doc.specialization && (
                        <p className="text-xs text-gray-600">{doc.specialization}</p>
                      )}

                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-gray-600">
                        <span className="inline-flex items-center gap-1">
                          <PhoneCall className="w-3 h-3 text-emerald-600" />
                          {doc.phone}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="w-3 h-3 text-emerald-600" />
                          {doc.location}
                        </span>
                        {doc.availability && (
                          <span className="inline-flex items-center gap-1">
                            <Clock className="w-3 h-3 text-amber-600" />
                            {doc.availability}
                          </span>
                        )}
                      </div>

                      {doc.submitted_by_name && (
                        <p className="text-[10px] text-gray-500">
                          Submitted by: <span className="font-semibold text-gray-700">{doc.submitted_by_name}</span>
                        </p>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-amber-200/70">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleReviewVetDoctor(doc.id, 'reject')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 transition-colors disabled:opacity-50"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Reject</span>
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleReviewVetDoctor(doc.id, 'approve')}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-2xs transition-colors disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>{isBusy ? 'Processing...' : 'Approve'}</span>
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </section>

      {/* Role Breakdown & Daily Alert Trigger Status */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Role Counts & Directory */}
        <section className="lg:col-span-7 bg-white rounded-2xl border border-gray-200 shadow-2xs overflow-hidden">
          <div className="px-4 py-3 border-b border-gray-100 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-extrabold text-gray-900 flex items-center gap-2">
              <Users className="w-4 h-4 text-emerald-600" />
              <span>User Counts by Role & Directory</span>
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(users.by_role || {}).map(([roleKey, count]) => {
                const meta = ROLE_LABELS[roleKey] || { label: roleKey, cls: 'bg-gray-100 text-gray-700' }
                return (
                  <span key={roleKey} className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${meta.cls}`}>
                    {meta.label}: {count}
                  </span>
                )
              })}
            </div>
          </div>

          {passNotice && (
            <div
              className={`mx-4 mt-3 rounded-xl px-3.5 py-2 text-xs font-semibold border flex items-center justify-between gap-2 ${
                passNotice.type === 'success'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                  : passNotice.type === 'warning'
                    ? 'bg-amber-50 border-amber-200 text-amber-800'
                    : 'bg-red-50 border-red-200 text-red-800'
              }`}
            >
              <span>{passNotice.text}</span>
              <button
                type="button"
                onClick={() => setPassNotice(null)}
                className="text-[11px] underline opacity-80 hover:opacity-100"
              >
                Dismiss
              </button>
            </div>
          )}

          <div className="overflow-x-auto max-h-72 overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="bg-slate-50 text-[10px] uppercase text-gray-500 sticky top-0">
                <tr>
                  <th className="px-4 py-2 font-bold">User</th>
                  <th className="px-3 py-2 font-bold">Role</th>
                  <th className="px-3 py-2 font-bold">Entity ID</th>
                  <th className="px-3 py-2 font-bold">Location</th>
                  <th className="px-3 py-2 font-bold">Monthly Pass</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(users.recent || []).map((u) => {
                  const meta = ROLE_LABELS[u.role] || { label: u.role, cls: 'bg-gray-100 text-gray-700' }
                  const isSeller = u.role === 'agri_shop' || u.role === 'service_provider'
                  const isBusy = updatingPassUserId === u.id
                  return (
                    <tr key={u.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-2.5">
                        <p className="font-bold text-gray-900">{u.full_name}</p>
                        <p className="text-[10px] font-mono text-gray-500">{u.masked_phone}</p>
                      </td>
                      <td className="px-3 py-2.5">
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full whitespace-nowrap ${meta.cls}`}>
                          {meta.label}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-gray-700">
                        {u.linked_entity_id || '—'}
                      </td>
                      <td className="px-3 py-2.5 text-[11px] text-gray-600">
                        {u.village_or_city || '—'}
                      </td>
                      <td className="px-3 py-2.5">
                        {isSeller ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {u.is_monthly_pass ? (
                              <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-900 border border-amber-300 whitespace-nowrap">
                                <Crown className="w-3 h-3 text-amber-600" />
                                <span>
                                  Active{u.subscription_expires_at ? ` · ${String(u.subscription_expires_at).slice(0, 10)}` : ''}
                                </span>
                              </span>
                            ) : (
                              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-gray-100 text-gray-600">
                                Free Tier
                              </span>
                            )}
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => handleToggleMonthlyPass(u)}
                              className={`text-[10px] font-bold px-2 py-1 rounded-lg border transition-colors whitespace-nowrap disabled:opacity-50 ${
                                u.is_monthly_pass
                                  ? 'bg-rose-50 hover:bg-rose-100 text-rose-700 border-rose-200'
                                  : 'bg-emerald-600 hover:bg-emerald-700 text-white border-emerald-700'
                              }`}
                            >
                              {isBusy ? 'Saving...' : u.is_monthly_pass ? 'Revoke Pass' : 'Activate 30d Pass'}
                            </button>
                          </div>
                        ) : (
                          <span className="text-[10px] text-gray-400">—</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
                {(!users.recent || users.recent.length === 0) && (
                  <tr>
                    <td colSpan={5} className="px-4 py-6 text-center text-gray-400">
                      {loading ? 'Loading users...' : 'No registered users found.'}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        {/* Daily Alert Trigger Status */}
        <section className="lg:col-span-5 bg-white rounded-2xl border border-gray-200 shadow-2xs overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-gray-100 flex items-center justify-between">
            <h3 className="text-sm font-extrabold text-gray-900 flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-600" />
              <span>Daily Alert Trigger Status</span>
            </h3>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
              IST {alerts.today_ist || '—'}
            </span>
          </div>

          <div className="p-4 space-y-3 flex-1">
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded-xl border border-gray-200 bg-slate-50 p-2.5">
                <span className="text-[10px] font-bold text-gray-500 uppercase">Cron Auth Gate</span>
                <div className="mt-1 flex items-center gap-1.5 font-bold">
                  {alerts.cron_secret_configured ? (
                    <>
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span className="text-emerald-800">CRON_SECRET Set</span>
                    </>
                  ) : (
                    <>
                      <XCircle className="w-3.5 h-3.5 text-amber-600" />
                      <span className="text-amber-800">Not Configured</span>
                    </>
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-gray-200 bg-slate-50 p-2.5">
                <span className="text-[10px] font-bold text-gray-500 uppercase">WhatsApp API</span>
                <div className="mt-1 flex items-center gap-1.5 font-bold">
                  <span className={`w-2 h-2 rounded-full ${alerts.whatsapp_configured ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                  <span className="text-gray-800">
                    {alerts.whatsapp_configured ? 'Live Cloud API' : 'Local / Demo Mode'}
                  </span>
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between text-xs bg-emerald-50/70 border border-emerald-200 rounded-xl px-3 py-2">
              <span className="font-semibold text-emerald-900">Active WhatsApp Sessions</span>
              <span className="font-extrabold text-emerald-800">{alerts.active_whatsapp_sessions ?? 0}</span>
            </div>

            <div>
              <p className="text-[11px] font-bold text-gray-500 uppercase mb-1.5">
                Recent Daily Dispatches
              </p>
              <div className="space-y-1.5 max-h-40 overflow-y-auto">
                {(alerts.recent_dispatches || []).map((d) => (
                  <div key={d.id} className="flex items-center justify-between gap-2 text-[11px] bg-gray-50 border border-gray-200 rounded-lg px-2.5 py-1.5">
                    <div className="min-w-0">
                      <span className="font-mono font-bold text-gray-800">{d.masked_phone}</span>
                      <span className="ml-1.5 text-gray-500">({d.alert_type})</span>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="text-[10px] text-gray-500">{d.alert_date_ist}</span>
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                        {d.delivery_status}
                      </span>
                    </div>
                  </div>
                ))}
                {(!alerts.recent_dispatches || alerts.recent_dispatches.length === 0) && (
                  <p className="text-xs text-gray-400 italic py-2">
                    No daily alerts dispatched yet.
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Audit & Security Logs */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-2xs overflow-hidden">
        <div className="px-4 py-3 border-b border-gray-100 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-extrabold text-gray-900 flex items-center gap-2">
            <FileText className="w-4 h-4 text-emerald-600" />
            <span>Governance Audit & Security Logs</span>
          </h3>

          <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl border border-gray-200">
            <button
              type="button"
              onClick={() => setAuditTab('security')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors ${
                auditTab === 'security' ? 'bg-slate-900 text-white' : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              Security Alerts ({auditLogs.security_alerts?.length || 0})
            </button>
            <button
              type="button"
              onClick={() => setAuditTab('pours')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors ${
                auditTab === 'pours' ? 'bg-slate-900 text-white' : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              Pour Audits ({auditLogs.pour_audits?.length || 0})
            </button>
            <button
              type="button"
              onClick={() => setAuditTab('sms')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors ${
                auditTab === 'sms' ? 'bg-slate-900 text-white' : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              SMS Outbox ({auditLogs.sms_logs?.length || 0})
            </button>
          </div>
        </div>

        <div className="p-4 max-h-80 overflow-y-auto">
          {auditTab === 'security' && (
            <div className="space-y-2">
              {(auditLogs.security_alerts || []).map((a) => (
                <div key={a.id} className="rounded-xl border border-red-200 bg-red-50/50 p-3 text-xs flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-red-800">{a.alert_type}</span>
                      {a.farmer_id && (
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-red-200 text-red-700">
                          {a.farmer_id}
                        </span>
                      )}
                    </div>
                    <p className="text-gray-700">{a.details}</p>
                  </div>
                  <span className="text-[10px] text-gray-500 font-mono">
                    {a.created_at ? a.created_at.slice(0, 19).replace('T', ' ') : ''}
                  </span>
                </div>
              ))}
              {(!auditLogs.security_alerts || auditLogs.security_alerts.length === 0) && (
                <p className="text-xs text-gray-400 text-center py-6">
                  No security or tamper alerts recorded.
                </p>
              )}
            </div>
          )}

          {auditTab === 'pours' && (
            <div className="space-y-2">
              {(auditLogs.pour_audits || []).map((p) => (
                <div key={p.id} className="rounded-xl border border-gray-200 bg-slate-50 p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-bold text-gray-900">
                      Pour #{p.pour_id} ({p.farmer_id || 'Unknown'}) · {p.old_litres}L → {p.new_litres}L
                    </p>
                    <p className="text-gray-600 mt-0.5">
                      Reason: {p.reason} · Edited by {p.edited_by}
                    </p>
                  </div>
                  <span className="text-[10px] font-mono text-gray-500">
                    ₹{p.old_amount} → ₹{p.new_amount}
                  </span>
                </div>
              ))}
              {(!auditLogs.pour_audits || auditLogs.pour_audits.length === 0) && (
                <p className="text-xs text-gray-400 text-center py-6">
                  No immutable pour audits recorded.
                </p>
              )}
            </div>
          )}

          {auditTab === 'sms' && (
            <div className="space-y-2">
              {(auditLogs.sms_logs || []).map((s) => (
                <div key={s.id} className="rounded-xl border border-gray-200 bg-slate-50 p-3 text-xs flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <MessageSquare className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                      <span className="font-mono font-bold text-gray-800">{s.masked_phone}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-bold">
                        {s.provider} · {s.status}
                      </span>
                    </div>
                    <p className="text-gray-700 mt-1 break-words">{s.message_text}</p>
                  </div>
                </div>
              ))}
              {(!auditLogs.sms_logs || auditLogs.sms_logs.length === 0) && (
                <p className="text-xs text-gray-400 text-center py-6">
                  No SMS outbox logs recorded.
                </p>
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
