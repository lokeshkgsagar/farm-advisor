import React, { useState, useEffect } from 'react'
import {
  Store, Wrench, Plus, Trash2, ThumbsUp, MinusCircle, AlertTriangle,
  IndianRupee, TrendingUp, Package, CheckCircle2, Star, Clock, RefreshCw
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from 'recharts'
import { successRatesApi } from '../api/client'
import { useLocationContext } from '../context/LocationContext'
import { useAuth } from '../context/AuthContext'
import SuccessRateBadge from '../components/SuccessRateBadge'

export default function BusinessPortalPage({ portalRole = 'shop_owner' }) {
  const isShop = portalRole === 'shop_owner'
  const { location } = useLocationContext()
  const { user } = useAuth()

  const [catalogEntities, setCatalogEntities] = useState([])
  const [ledgerData, setLedgerData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [statusBanner, setStatusBanner] = useState(null)

  const defaultBusinessName =
    user?.full_name &&
    ((isShop && user?.role === 'agri_shop') || (!isShop && user?.role === 'service_provider'))
      ? user.full_name
      : isShop
        ? 'Raitha Mitra Agro Centre'
        : 'Sri Vinayaka Borewells'

  const [selectedBusinessFilter, setSelectedBusinessFilter] = useState(defaultBusinessName)

  const [form, setForm] = useState({
    business_name: defaultBusinessName,
    district: user?.village_or_city || location?.district || location?.location_name || (isShop ? 'Hassan' : 'Tumakuru'),
    entry_date: new Date().toISOString().slice(0, 10),
    entity_id: '',
    item_or_service_name: '',
    quantity_or_units: '1',
    revenue_amount: '',
    expense_cost: '',
    credit_pending: '0',
    customer_impression: 'positive',
    notes: '',
  })

  // Reset defaults cleanly when switching between Shop Owner and Service Provider portals
  useEffect(() => {
    const defaultBiz = defaultBusinessName
    const defaultDist = user?.village_or_city || location?.district || location?.location_name || (isShop ? 'Hassan' : 'Tumakuru')
    setSelectedBusinessFilter(defaultBiz)
    setStatusBanner(null)
    setForm({
      business_name: defaultBiz,
      district: defaultDist,
      entry_date: new Date().toISOString().slice(0, 10),
      entity_id: '',
      item_or_service_name: '',
      quantity_or_units: '1',
      revenue_amount: '',
      expense_cost: '',
      credit_pending: '0',
      customer_impression: 'positive',
      notes: '',
    })
  }, [portalRole, defaultBusinessName])

  // Load catalog entities matching portal role
  useEffect(() => {
    successRatesApi
      .getSuccessRates({
        entity_type: isShop ? 'product' : 'service_provider',
        limit: 100,
      })
      .then((res) => {
        const items = res.data?.items || []
        setCatalogEntities(items)
        if (items.length > 0) {
          if (isShop) {
            setForm((prev) => ({
              ...prev,
              entity_id: prev.entity_id || String(items[0].id),
              item_or_service_name: prev.item_or_service_name || items[0].name,
            }))
          } else {
            const matchedProvider =
              items.find((it) => it.name === (user?.full_name || 'Sri Vinayaka Borewells')) ||
              items.find((it) => it.name === 'Sri Vinayaka Borewells') ||
              items[0]
            setForm((prev) => ({
              ...prev,
              business_name: user?.full_name || matchedProvider.name,
              entity_id: String(matchedProvider.id),
              district: user?.village_or_city || matchedProvider.district || prev.district,
              item_or_service_name: prev.item_or_service_name || `${matchedProvider.category.replace('_', ' ')} field job`,
            }))
          }
        }
      })
      .catch(() => {})
  }, [portalRole, isShop])

  const fetchLedger = () => {
    setLoading(true)
    successRatesApi
      .getBusinessLedger({
        business_role: portalRole,
        business_name: selectedBusinessFilter === 'ALL' ? undefined : selectedBusinessFilter,
      })
      .then((res) => {
        setLedgerData(res.data)
        setLoading(false)
      })
      .catch(() => setLoading(false))
  }

  useEffect(() => {
    fetchLedger()
  }, [portalRole, selectedBusinessFilter])

  const handleEntitySelect = (eid) => {
    const found = catalogEntities.find((e) => String(e.id) === String(eid))
    if (isShop) {
      setForm((prev) => ({
        ...prev,
        entity_id: eid,
        item_or_service_name: found ? found.name : prev.item_or_service_name,
      }))
    } else {
      setForm((prev) => ({
        ...prev,
        entity_id: eid,
        business_name: found ? found.name : prev.business_name,
        district: found?.district || prev.district,
      }))
      if (found) {
        setSelectedBusinessFilter(found.name)
      }
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!form.item_or_service_name.trim()) return
    setSaving(true)
    setStatusBanner(null)
    try {
      const payload = {
        business_role: portalRole,
        business_name: form.business_name.trim(),
        district: form.district.trim() || 'Karnataka',
        entry_date: form.entry_date,
        item_or_service_name: form.item_or_service_name.trim(),
        entity_id: form.entity_id ? Number(form.entity_id) : null,
        quantity_or_units: parseFloat(form.quantity_or_units) || 1,
        revenue_amount: parseFloat(form.revenue_amount) || 0,
        expense_cost: parseFloat(form.expense_cost) || 0,
        credit_pending: parseFloat(form.credit_pending) || 0,
        customer_impression: form.customer_impression,
        notes: form.notes.trim() || null,
      }
      const res = await successRatesApi.addBusinessLedgerEntry(payload)
      const updated = res.data?.updated_entity
      setStatusBanner({
        text: updated
          ? `Saved! ${updated.name} live success rate updated to ${updated.success_rate_pct}%`
          : `Saved daily ${isShop ? 'sale' : 'service job'} entry successfully.`,
        rate: updated?.success_rate_pct,
      })
      if (form.business_name.trim() !== selectedBusinessFilter && selectedBusinessFilter !== 'ALL') {
        setSelectedBusinessFilter(form.business_name.trim())
      } else {
        fetchLedger()
      }
      setForm((prev) => ({
        ...prev,
        revenue_amount: '',
        expense_cost: '',
        credit_pending: '0',
        notes: '',
      }))
    } catch {
      setStatusBanner({ error: true, text: 'Could not save entry. Please check numeric inputs.' })
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this business ledger entry?')) return
    await successRatesApi.deleteBusinessLedgerEntry(id).catch(() => {})
    fetchLedger()
  }

  const summary = ledgerData?.summary || {
    total_revenue: 0,
    total_expense: 0,
    net_profit: 0,
    total_credit_pending: 0,
    total_units_or_jobs: 0,
    positive_count: 0,
    neutral_count: 0,
    complaint_count: 0,
    entries_count: 0,
  }

  const publicProviderProfile =
    !isShop
      ? (ledgerData?.linked_entities?.[0] ||
        catalogEntities.find((c) => c.name === selectedBusinessFilter) ||
        catalogEntities[0])
      : null

  return (
    <div className="px-4 py-4 space-y-5 max-w-5xl mx-auto">
      {/* Portal Header */}
      <div className={`rounded-2xl border p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
        isShop
          ? 'bg-gradient-to-r from-indigo-50 via-white to-blue-50 border-indigo-200'
          : 'bg-gradient-to-r from-amber-50 via-white to-orange-50 border-amber-200'
      }`}>
        <div className="flex items-center gap-3">
          <div className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${
            isShop ? 'bg-indigo-600 text-white' : 'bg-amber-600 text-white'
          }`}>
            {isShop ? <Store className="w-6 h-6" /> : <Wrench className="w-6 h-6" />}
          </div>
          <div>
            <h1 className="text-base sm:text-lg font-bold text-gray-900">
              {isShop
                ? 'Agri-Shop Owner Portal · Daily Sales & Stock Balance Sheet'
                : 'Service Provider Portal · Daily Jobs, Earnings & Public Trust'}
            </h1>
            <p className="text-xs text-gray-600">
              {isShop
                ? 'End-of-day sold register, pending farmer credit & 1-tap customer impression logging (25% Success Engine Weight)'
                : 'Track service fee vs. parts/fuel cost = Net Profit & view your live public Success Rate (15% Repeat/Completion Weight)'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <select
            value={selectedBusinessFilter}
            onChange={(e) => {
              const val = e.target.value
              setSelectedBusinessFilter(val)
              if (val !== 'ALL') {
                const ent = catalogEntities.find((c) => c.name === val)
                setForm((prev) => ({
                  ...prev,
                  business_name: val,
                  ...(ent ? { entity_id: String(ent.id), district: ent.district || prev.district } : {}),
                }))
              }
            }}
            className="text-xs font-semibold bg-white border border-gray-300 rounded-xl px-3 py-2 text-gray-800 shadow-xs"
          >
            <option value="ALL">All {isShop ? 'Agri Shops' : 'Service Providers'}</option>
            {user?.full_name && (
              <option value={user.full_name}>
                {user.full_name} ({user.linked_entity_id || (isShop ? 'Shop' : 'Service')})
              </option>
            )}
            {isShop ? (
              <>
                <option value="Raitha Mitra Agro Centre">Raitha Mitra Agro Centre (Hassan)</option>
                <option value="Annapoorneshwari Agro Depot">Annapoorneshwari Agro Depot (Dharwad)</option>
              </>
            ) : (
              catalogEntities.map((p) => (
                <option key={p.id} value={p.name}>
                  {p.name} ({p.district})
                </option>
              ))
            )}
          </select>
          <button
            onClick={fetchLedger}
            className="p-2 rounded-xl bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"
            title="Refresh ledger"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Live Public Success Rate Card for Service Provider Portal */}
      {!isShop && publicProviderProfile && (
        <div className="bg-white rounded-2xl border border-amber-200 p-4 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                Public Farmer Trust Profile
              </span>
              <SuccessRateBadge
                rate={publicProviderProfile.success_rate_pct}
                totalReviews={publicProviderProfile.total_reviews}
                complaintCount={publicProviderProfile.complaint_count}
                size="lg"
              />
            </div>
            <h2 className="text-base font-bold text-gray-900">{publicProviderProfile.name}</h2>
            <p className="text-xs text-gray-600">
              {publicProviderProfile.brand_or_specialty} · {publicProviderProfile.district}, {publicProviderProfile.state}
            </p>
            {publicProviderProfile.top_tags?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {publicProviderProfile.top_tags.map((tag, idx) => (
                  <span
                    key={idx}
                    className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[10px] font-semibold text-emerald-800"
                  >
                    ✓ {tag}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-3 gap-2 text-center shrink-0">
            <div className="bg-emerald-50 border border-emerald-100 rounded-xl px-3 py-2">
              <div className="text-[10px] font-bold text-emerald-700 uppercase">Farmer Verified</div>
              <div className="text-base font-bold text-emerald-900">
                {publicProviderProfile.farmer_verified_count}
              </div>
            </div>
            <div className="bg-amber-50 border border-amber-100 rounded-xl px-3 py-2">
              <div className="text-[10px] font-bold text-amber-700 uppercase">Jobs Logged</div>
              <div className="text-base font-bold text-amber-900">
                {publicProviderProfile.provider_log_count || summary.entries_count}
              </div>
            </div>
            <div className="bg-rose-50 border border-rose-100 rounded-xl px-3 py-2">
              <div className="text-[10px] font-bold text-rose-700 uppercase">Complaints</div>
              <div className="text-base font-bold text-rose-900">
                {publicProviderProfile.complaint_count}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* KPI Balance Sheet Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3">
        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-xs">
          <span className="text-[10px] font-bold uppercase text-gray-400">
            {isShop ? 'Total Sales Revenue' : 'Gross Service Fees'}
          </span>
          <div className="text-base sm:text-lg font-bold text-emerald-700 mt-0.5">
            ₹{summary.total_revenue.toLocaleString()}
          </div>
          <span className="text-[10px] text-gray-500">
            {summary.total_units_or_jobs} {isShop ? 'units sold' : 'jobs completed'}
          </span>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-xs">
          <span className="text-[10px] font-bold uppercase text-gray-400">
            {isShop ? 'Stock / Purchase Cost' : 'Parts, Fuel & Crew Cost'}
          </span>
          <div className="text-base sm:text-lg font-bold text-rose-600 mt-0.5">
            ₹{summary.total_expense.toLocaleString()}
          </div>
          <span className="text-[10px] text-gray-500">Operating outlay</span>
        </div>

        <div className={`rounded-2xl p-3.5 shadow-xs text-white ${
          summary.net_profit >= 0
            ? 'bg-gradient-to-br from-emerald-600 to-green-700'
            : 'bg-gradient-to-br from-rose-600 to-red-700'
        }`}>
          <span className="text-[10px] font-bold uppercase opacity-85">Net Daily Profit</span>
          <div className="text-base sm:text-lg font-bold mt-0.5">
            ₹{summary.net_profit.toLocaleString()}
          </div>
          <span className="text-[10px] opacity-85">Revenue − Operating Cost</span>
        </div>

        <div className="bg-white rounded-2xl border border-amber-200 p-3.5 shadow-xs">
          <span className="text-[10px] font-bold uppercase text-amber-600">Credit Pending (Udhar)</span>
          <div className="text-base sm:text-lg font-bold text-amber-800 mt-0.5">
            ₹{summary.total_credit_pending.toLocaleString()}
          </div>
          <span className="text-[10px] text-gray-500">Receivable from farmers</span>
        </div>

        <div className="bg-white rounded-2xl border border-gray-200 p-3.5 shadow-xs">
          <span className="text-[10px] font-bold uppercase text-gray-400">Customer Impressions</span>
          <div className="flex items-center gap-2 mt-1 text-xs font-bold">
            <span className="text-emerald-700">👍 {summary.positive_count}</span>
            <span className="text-amber-600">😐 {summary.neutral_count}</span>
            <span className="text-rose-600">⚠️ {summary.complaint_count}</span>
          </div>
          <span className="text-[10px] text-gray-500">{summary.entries_count} logged entries</span>
        </div>
      </div>

      {/* Main Split: End-of-Day Register Form + Daily Balance Sheet Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Entry Form */}
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-5 bg-white rounded-2xl border border-gray-200 p-4 shadow-sm space-y-3 text-xs"
        >
          <div className="flex items-center justify-between border-b border-gray-100 pb-2">
            <h3 className="font-bold text-gray-900 text-sm flex items-center gap-1.5">
              <Plus className="w-4 h-4 text-emerald-600" />
              {isShop ? 'Log End-of-Day Sale & Impression' : 'Log Service Job & Net Earnings'}
            </h3>
          </div>

          {statusBanner && (
            <div className={`p-2.5 rounded-xl border text-xs font-semibold flex items-center gap-2 ${
              statusBanner.error
                ? 'bg-rose-50 border-rose-200 text-rose-700'
                : 'bg-emerald-50 border-emerald-200 text-emerald-800'
            }`}>
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{statusBanner.text}</span>
            </div>
          )}

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="font-bold text-gray-700 block mb-1">
                {isShop ? 'Shop Name' : 'Provider / Business Name'}
              </label>
              <input
                type="text"
                required
                value={form.business_name}
                onChange={(e) => setForm({ ...form, business_name: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl"
              />
            </div>
            <div>
              <label className="font-bold text-gray-700 block mb-1">Date</label>
              <input
                type="date"
                required
                value={form.entry_date}
                onChange={(e) => setForm({ ...form, entry_date: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl"
              />
            </div>
          </div>

          <div>
            <label className="font-bold text-gray-700 block mb-1">
              {isShop ? 'Link Sold Product to Success Engine' : 'Link Provider Profile'}
            </label>
            <select
              value={form.entity_id}
              onChange={(e) => handleEntitySelect(e.target.value)}
              className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl font-semibold"
            >
              <option value="">-- Custom / Unlisted --</option>
              {catalogEntities.map((ent) => (
                <option key={ent.id} value={ent.id}>
                  {ent.name} ({ent.success_rate_pct}%)
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div className="col-span-2">
              <label className="font-bold text-gray-700 block mb-1">
                {isShop ? 'Product Sold *' : 'Service Job Description *'}
              </label>
              <input
                type="text"
                required
                placeholder={isShop ? 'e.g. Kirloskar 5HP Submersible Pump' : 'e.g. 420ft Borewell Drilling'}
                value={form.item_or_service_name}
                onChange={(e) => setForm({ ...form, item_or_service_name: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl"
              />
            </div>
            <div>
              <label className="font-bold text-gray-700 block mb-1">
                {isShop ? 'Units' : 'Jobs'}
              </label>
              <input
                type="number"
                min="1"
                step="1"
                value={form.quantity_or_units}
                onChange={(e) => setForm({ ...form, quantity_or_units: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl font-bold"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="font-bold text-gray-700 block mb-1">
                {isShop ? 'Sale Rev (₹)' : 'Service Fee (₹)'}
              </label>
              <input
                type="number"
                min="0"
                step="1"
                required
                placeholder="25000"
                value={form.revenue_amount}
                onChange={(e) => setForm({ ...form, revenue_amount: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl font-bold text-emerald-700"
              />
            </div>
            <div>
              <label className="font-bold text-gray-700 block mb-1">
                {isShop ? 'Cost (₹)' : 'Parts/Fuel (₹)'}
              </label>
              <input
                type="number"
                min="0"
                step="1"
                required
                placeholder="21000"
                value={form.expense_cost}
                onChange={(e) => setForm({ ...form, expense_cost: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl font-bold text-rose-600"
              />
            </div>
            <div>
              <label className="font-bold text-gray-700 block mb-1">Credit Due (₹)</label>
              <input
                type="number"
                min="0"
                step="1"
                value={form.credit_pending}
                onChange={(e) => setForm({ ...form, credit_pending: e.target.value })}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl font-bold text-amber-700"
              />
            </div>
          </div>

          {/* 1-Tap Customer Impression Logger */}
          <div>
            <label className="font-bold text-gray-700 block mb-1.5">
              1-Tap Customer Impression (Updates Live Success Rate)
            </label>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => setForm({ ...form, customer_impression: 'positive' })}
                className={`py-2 px-2 rounded-xl border font-bold flex items-center justify-center gap-1 transition-all ${
                  form.customer_impression === 'positive'
                    ? 'bg-emerald-600 text-white border-emerald-700 shadow-xs'
                    : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-emerald-50'
                }`}
              >
                <ThumbsUp className="w-3.5 h-3.5" />
                <span>Positive</span>
              </button>
              <button
                type="button"
                onClick={() => setForm({ ...form, customer_impression: 'neutral' })}
                className={`py-2 px-2 rounded-xl border font-bold flex items-center justify-center gap-1 transition-all ${
                  form.customer_impression === 'neutral'
                    ? 'bg-amber-500 text-white border-amber-600 shadow-xs'
                    : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-amber-50'
                }`}
              >
                <MinusCircle className="w-3.5 h-3.5" />
                <span>Neutral</span>
              </button>
              <button
                type="button"
                onClick={() => setForm({ ...form, customer_impression: 'complaint' })}
                className={`py-2 px-2 rounded-xl border font-bold flex items-center justify-center gap-1 transition-all ${
                  form.customer_impression === 'complaint'
                    ? 'bg-rose-600 text-white border-rose-700 shadow-xs'
                    : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-rose-50'
                }`}
              >
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Complaint</span>
              </button>
            </div>
          </div>

          <div>
            <label className="font-bold text-gray-700 block mb-1">Notes / Customer Feedback</label>
            <input
              type="text"
              placeholder={isShop ? 'Warranty slip issued, farmer feedback…' : 'Parts replaced, repeat visit notes…'}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl"
            />
          </div>

          <button
            type="submit"
            disabled={saving}
            className={`w-full py-2.5 rounded-xl font-bold text-white shadow-sm transition-colors ${
              isShop ? 'bg-indigo-600 hover:bg-indigo-700' : 'bg-amber-600 hover:bg-amber-700'
            }`}
          >
            {saving
              ? 'Saving & Recalculating Success Rate…'
              : isShop
                ? 'Save Daily Sale & Log Impression'
                : 'Save Service Job & Update Earnings'}
          </button>
        </form>

        {/* Chart & Product Impression Rollup */}
        <div className="lg:col-span-7 space-y-4">
          <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-gray-800 text-sm">
                Daily Revenue vs. Cost & Net Profit
              </h3>
              <span className="text-[11px] text-gray-400">
                {ledgerData?.daily_chart?.length || 0} active days
              </span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={ledgerData?.daily_chart || []} margin={{ top: 10, right: 10, left: -15, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E5E7EB" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `₹${Math.round(v / 1000)}k`} />
                  <Tooltip formatter={(v) => [`₹${Number(v).toLocaleString()}`, '']} />
                  <Bar dataKey="revenue" name="Revenue" fill="#059669" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="expense" name="Cost" fill="#E11D48" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="net_profit" name="Net Profit" fill="#4F46E5" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Service Provider Recent Public Farmer Reviews OR Shop Product Impression Summary */}
          {!isShop && publicProviderProfile?.recent_reviews?.length > 0 ? (
            <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm space-y-2.5">
              <h3 className="font-bold text-gray-800 text-sm">
                Verified Farmer Reviews for {publicProviderProfile.name}
              </h3>
              <div className="space-y-2 max-h-56 overflow-y-auto">
                {publicProviderProfile.recent_reviews.map((rev) => (
                  <div key={rev.id} className="p-2.5 rounded-xl bg-gray-50 border border-gray-100 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-gray-800">
                        {rev.farmer_name} · <span className="font-normal text-gray-500">{rev.district}</span>
                      </span>
                      <span className="inline-flex items-center gap-0.5 font-bold text-amber-600">
                        <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-500" />
                        {rev.rating_score}/5
                      </span>
                    </div>
                    {rev.comment_text && <p className="text-gray-600">{rev.comment_text}</p>}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm space-y-2.5">
              <h3 className="font-bold text-gray-800 text-sm">
                Product / Service Impression Breakdown
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-gray-50 text-gray-600 border-b border-gray-200">
                    <tr>
                      <th className="py-2 px-2.5">Item / Service</th>
                      <th className="py-2 px-2.5 text-right">Units</th>
                      <th className="py-2 px-2.5 text-right">Revenue</th>
                      <th className="py-2 px-2.5 text-center">Impressions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(ledgerData?.item_summary || []).map((row, idx) => (
                      <tr key={idx}>
                        <td className="py-2 px-2.5 font-semibold text-gray-800">{row.name}</td>
                        <td className="py-2 px-2.5 text-right">{row.units}</td>
                        <td className="py-2 px-2.5 text-right font-bold text-emerald-700">
                          ₹{row.revenue.toLocaleString()}
                        </td>
                        <td className="py-2 px-2.5 text-center">
                          <span className="text-emerald-700 font-bold mr-2">👍{row.positive}</span>
                          <span className="text-amber-600 font-bold mr-2">😐{row.neutral}</span>
                          <span className="text-rose-600 font-bold">⚠️{row.complaint}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Register Table */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-gray-800 text-sm">
            {isShop ? 'Sold Product Register' : 'Completed Jobs & Daily Balance Register'} ({ledgerData?.entries?.length || 0})
          </h3>
        </div>
        {loading ? (
          <div className="p-8 text-center text-xs text-gray-400">Loading business ledger…</div>
        ) : (
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-gray-50 border-b border-gray-200 text-gray-600">
                <tr>
                  <th className="py-2 px-3">Date</th>
                  <th className="py-2 px-3">{isShop ? 'Product' : 'Job / Service'}</th>
                  <th className="py-2 px-3 text-right">{isShop ? 'Revenue' : 'Fee'}</th>
                  <th className="py-2 px-3 text-right">Cost</th>
                  <th className="py-2 px-3 text-right">Net Profit</th>
                  <th className="py-2 px-3 text-right">Credit Due</th>
                  <th className="py-2 px-3 text-center">Impression</th>
                  <th className="py-2 px-3 text-center">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(ledgerData?.entries || []).map((entry) => (
                  <tr key={entry.id} className="hover:bg-gray-50">
                    <td className="py-2 px-3 text-gray-500 whitespace-nowrap">{entry.entry_date}</td>
                    <td className="py-2 px-3">
                      <div className="font-semibold text-gray-800">{entry.item_or_service_name}</div>
                      {entry.notes && <div className="text-[10px] text-gray-500 truncate max-w-xs">{entry.notes}</div>}
                    </td>
                    <td className="py-2 px-3 text-right font-semibold text-emerald-700">
                      ₹{Number(entry.revenue_amount).toLocaleString()}
                    </td>
                    <td className="py-2 px-3 text-right text-rose-600">
                      ₹{Number(entry.expense_cost).toLocaleString()}
                    </td>
                    <td className={`py-2 px-3 text-right font-bold ${entry.net_profit >= 0 ? 'text-gray-900' : 'text-rose-700'}`}>
                      ₹{Number(entry.net_profit).toLocaleString()}
                    </td>
                    <td className="py-2 px-3 text-right text-amber-700 font-semibold">
                      {entry.credit_pending > 0 ? `₹${Number(entry.credit_pending).toLocaleString()}` : '—'}
                    </td>
                    <td className="py-2 px-3 text-center">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold capitalize ${
                        entry.customer_impression === 'positive'
                          ? 'bg-emerald-100 text-emerald-800'
                          : entry.customer_impression === 'complaint'
                            ? 'bg-rose-100 text-rose-800'
                            : 'bg-amber-100 text-amber-800'
                      }`}>
                        {entry.customer_impression}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-center">
                      <button
                        onClick={() => handleDelete(entry.id)}
                        className="p-1 text-gray-400 hover:text-rose-600"
                        title="Delete entry"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
