import React, { useEffect, useState, useCallback } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Droplets,
  FlaskConical,
  MapPin,
  PackageCheck,
  PackagePlus,
  PhoneCall,
  RefreshCw,
  ShieldCheck,
  Sprout,
  TrendingUp,
} from 'lucide-react'
import { insightsApi } from '../api/client'

const DEFAULT_DISTRICTS = ['Hassan', 'Shivamogga', 'Dharwad', 'Uttara Kannada', 'Tumakuru', 'Mysuru', 'Chikkamagaluru']

const CATEGORY_BADGE_STYLES = {
  fungicide: 'bg-rose-50 text-rose-700 border-rose-200',
  insecticide: 'bg-amber-50 text-amber-800 border-amber-200',
  herbicide: 'bg-orange-50 text-orange-800 border-orange-200',
  fertilizer: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  manure_organic: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  micronutrient: 'bg-cyan-50 text-cyan-800 border-cyan-200',
  bio_stimulant: 'bg-purple-50 text-purple-700 border-purple-200',
}

export default function LocalDemandRadarCard({
  defaultDistrict = 'Hassan',
  defaultTab = 'radar',
  inventoryVersion = 0,
  onQuickAddToStock,
}) {
  const [activeView, setActiveView] = useState(defaultTab || 'radar')
  const [district, setDistrict] = useState(defaultDistrict || 'Hassan')
  const [days, setDays] = useState(defaultTab === 'diversification' ? 30 : 15)
  const [radar, setRadar] = useState(null)
  const [divData, setDivData] = useState(null)
  const [vpData, setVpData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [divLoading, setDivLoading] = useState(false)
  const [vpLoading, setVpLoading] = useState(false)
  const [error, setError] = useState('')
  const [divError, setDivError] = useState('')
  const [vpError, setVpError] = useState('')

  useEffect(() => {
    if (defaultTab) {
      setActiveView(defaultTab)
    }
  }, [defaultTab])

  useEffect(() => {
    if (defaultDistrict && defaultDistrict.trim()) {
      setDistrict(defaultDistrict.trim())
    }
  }, [defaultDistrict])

  const fetchRadar = useCallback(() => {
    setLoading(true)
    setError('')
    insightsApi
      .getDemandRadar({
        district: district === 'ALL' ? undefined : district,
        days,
      })
      .then((res) => {
        setRadar(res.data)
        setLoading(false)
      })
      .catch((err) => {
        setError(err?.response?.data?.detail || 'Could not load local demand intelligence.')
        setLoading(false)
      })
  }, [district, days])

  const fetchDiversification = useCallback(() => {
    setDivLoading(true)
    setDivError('')
    insightsApi
      .getDiversificationInsights({
        district: district === 'ALL' ? undefined : district,
        days: Math.max(days, 30),
      })
      .then((res) => {
        setDivData(res.data)
        setDivLoading(false)
      })
      .catch((err) => {
        setDivError(err?.response?.data?.detail || 'Could not load crop diversification insights.')
        setDivLoading(false)
      })
  }, [district, days])

  const fetchVerifiedPurchases = useCallback(() => {
    setVpLoading(true)
    setVpError('')
    insightsApi
      .getVerifiedPurchases({
        district: district === 'ALL' ? undefined : district,
        days: Math.max(days, 30),
      })
      .then((res) => {
        setVpData(res.data)
        setVpLoading(false)
      })
      .catch((err) => {
        setVpError(err?.response?.data?.detail || 'Could not load verified ledger purchases.')
        setVpLoading(false)
      })
  }, [district, days])

  useEffect(() => {
    fetchRadar()
    fetchDiversification()
    fetchVerifiedPurchases()
  }, [fetchRadar, fetchDiversification, fetchVerifiedPurchases, inventoryVersion])

  const districtOptions = Array.from(
    new Set([
      ...(district && district !== 'ALL' ? [district] : []),
      ...(radar?.available_districts || []),
      ...(divData?.available_districts || []),
      ...(vpData?.available_districts || []),
      ...DEFAULT_DISTRICTS,
    ])
  )

  const summary = radar?.summary || {
    total_signals_display: '0',
    surging_outbreaks_count: 0,
    restock_recommended_count: 0,
    in_stock_high_demand_count: 0,
  }
  const outbreaks = radar?.top_crop_outbreaks || []
  const topInputs = radar?.top_searched_inputs || []
  const stockRecs = radar?.stock_recommendations || []

  return (
    <section className="bg-white rounded-2xl border border-indigo-200 shadow-sm overflow-hidden">
      {/* Header */}
      <div className="bg-gradient-to-r from-slate-900 via-indigo-950 to-emerald-950 text-white p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-500/20 text-emerald-200 border border-emerald-400/30">
              <Activity className="w-3 h-3" />
              Live Agri-Input Intelligence
            </span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-white/10 text-slate-200">
              <ShieldCheck className="w-3 h-3 text-emerald-300" />
              Anonymized · Counts &lt; 5 generalized
            </span>
          </div>
          <h2 className="text-base sm:text-lg font-bold tracking-tight">
            Local Demand &amp; Stock Radar
          </h2>
          <p className="text-xs text-slate-300">
            Real-time crop outbreaks, farmer input searches &amp; inventory restock opportunities in your region
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <div className="flex items-center gap-1.5 bg-white/10 border border-white/20 rounded-xl px-2.5 py-1.5">
            <MapPin className="w-3.5 h-3.5 text-emerald-300" />
            <select
              aria-label="Demand Radar District"
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              className="bg-transparent text-xs font-semibold text-white focus:outline-none cursor-pointer"
            >
              <option value="ALL" className="text-gray-900">All Districts</option>
              {districtOptions.map((d) => (
                <option key={d} value={d} className="text-gray-900">
                  {d}
                </option>
              ))}
            </select>
          </div>

          <select
            aria-label="Demand Radar Time Window"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="bg-white/10 border border-white/20 rounded-xl px-2.5 py-1.5 text-xs font-semibold text-white focus:outline-none cursor-pointer"
          >
            <option value={7} className="text-gray-900">Last 7 days</option>
            <option value={15} className="text-gray-900">Last 15 days</option>
            <option value={30} className="text-gray-900">Last 30 days</option>
          </select>

          <button
            type="button"
            onClick={() => {
              fetchRadar()
              fetchDiversification()
              fetchVerifiedPurchases()
            }}
            className="p-2 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-white transition-colors"
            title="Refresh demand radar"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${(loading || divLoading || vpLoading) ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* View Switcher Bar */}
      <div className="px-4 pt-3 pb-2 bg-slate-50 border-b border-gray-200 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setActiveView('radar')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${
            activeView === 'radar'
              ? 'bg-indigo-600 text-white shadow-2xs'
              : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-100'
          }`}
        >
          <Activity className="w-3.5 h-3.5" />
          <span>Outbreak &amp; Input Radar</span>
        </button>
        <button
          type="button"
          onClick={() => setActiveView('diversification')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${
            activeView === 'diversification'
              ? 'bg-emerald-700 text-white shadow-2xs'
              : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-100'
          }`}
        >
          <Sprout className="w-3.5 h-3.5" />
          <span>Crop Diversification &amp; Pre-Season Demand</span>
          {(divData?.summary?.emerging_shifts_count || 0) > 0 && (
            <span className={`px-1.5 py-0.2 rounded-full text-[10px] font-extrabold ${
              activeView === 'diversification'
                ? 'bg-emerald-500 text-white'
                : 'bg-emerald-100 text-emerald-800'
            }`}>
              {divData.summary.emerging_shifts_count} Emerging
            </span>
          )}
        </button>
        <button
          type="button"
          onClick={() => setActiveView('verified_purchases')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${
            activeView === 'verified_purchases'
              ? 'bg-amber-700 text-white shadow-2xs'
              : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-100'
          }`}
        >
          <PackageCheck className="w-3.5 h-3.5" />
          <span>Verified Purchases (Ledger)</span>
          {(vpData?.summary?.total_product_mentions || 0) > 0 && (
            <span className={`px-1.5 py-0.2 rounded-full text-[10px] font-extrabold ${
              activeView === 'verified_purchases'
                ? 'bg-amber-500 text-white'
                : 'bg-amber-100 text-amber-800'
            }`}>
              {vpData.summary.total_product_mentions}
            </span>
          )}
        </button>
      </div>

      {/* Body */}
      {activeView === 'verified_purchases' ? (
        <div className="p-4 space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-amber-800">Verified Input Mentions</div>
              <div className="text-lg font-extrabold text-amber-950 mt-0.5">
                {vpData?.summary?.total_product_mentions || 0}
              </div>
              <div className="text-[10px] text-amber-800">Scanned bills &amp; product bags</div>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-emerald-800">Unique Products Tracked</div>
              <div className="text-lg font-extrabold text-emerald-950 mt-0.5">
                {vpData?.summary?.unique_products_count || 0}
              </div>
              <div className="text-[10px] text-emerald-700">Grouped by active ingredient</div>
            </div>
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-indigo-800">Verified Expense Bills</div>
              <div className="text-lg font-extrabold text-indigo-950 mt-0.5">
                {vpData?.summary?.total_verified_entries || 0}
              </div>
              <div className="text-[10px] text-indigo-700">Saved farmer ledger rows</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[10px] font-bold uppercase text-slate-600">Privacy Threshold</div>
              <div className="text-lg font-extrabold text-slate-900 mt-0.5">
                ≥ {vpData?.privacy_threshold ?? 5} farmers
              </div>
              <div className="text-[10px] text-slate-500">
                {vpData?.district || district} · {vpData?.window_days || 30}d window
              </div>
            </div>
          </div>

          {vpError && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700">
              {vpError}
            </div>
          )}

          {vpLoading && !vpData ? (
            <div className="py-10 text-center text-xs text-gray-400">
              Aggregating anonymized verified ledger purchases…
            </div>
          ) : (vpData?.items || []).length === 0 ? (
            <div className="py-8 text-center text-xs text-gray-400 bg-slate-50 rounded-xl border border-dashed border-gray-200">
              No verified product purchases logged for {district === 'ALL' ? 'all districts' : district} yet.
              Entries appear automatically when farmers scan fertilizer/pesticide photos or bills into their Balance Sheet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {(vpData?.items || []).map((item, idx) => (
                <div
                  key={`${item.district}-${item.product_name}-${idx}`}
                  className="rounded-xl border border-gray-200 bg-white p-3 space-y-2 shadow-2xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <span
                        className={`inline-block text-[9px] font-bold uppercase px-1.5 py-0.5 rounded-full border mb-1 ${
                          CATEGORY_BADGE_STYLES[item.category] || 'bg-amber-50 text-amber-800 border-amber-200'
                        }`}
                      >
                        {item.category}
                      </span>
                      <div className="text-xs font-extrabold text-gray-900 truncate">
                        {item.product_name}
                      </div>
                      {item.active_ingredient && (
                        <div className="text-[10px] font-semibold text-emerald-800 truncate">
                          Active: {item.active_ingredient}
                        </div>
                      )}
                    </div>
                    <span className="shrink-0 text-[11px] font-extrabold text-amber-900 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-lg">
                      {item.mention_count}x
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px] text-gray-600">
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <MapPin className="w-3 h-3 text-emerald-600" />
                      {item.district}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded-full font-bold border ${
                        item.meets_privacy_threshold
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : 'bg-slate-100 text-slate-600 border-slate-200'
                      }`}
                    >
                      {item.meets_privacy_threshold
                        ? `${item.unique_farmer_count} farmers`
                        : 'Pilot (< threshold)'}
                    </span>
                  </div>

                  {item.top_crops?.length > 0 && (
                    <div className="text-[10px] text-gray-500 truncate">
                      Crops: <strong className="text-gray-700">{item.top_crops.join(', ')}</strong>
                    </div>
                  )}

                  {onQuickAddToStock && (
                    <button
                      type="button"
                      onClick={() =>
                        onQuickAddToStock({
                          recommended_molecule_or_product: item.active_ingredient
                            ? `${item.product_name} (${item.active_ingredient})`
                            : item.product_name,
                          input_category: item.category === 'pesticide' ? 'insecticide' : item.category,
                        })
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[10px] font-bold transition-colors"
                    >
                      <PackagePlus className="w-3 h-3" />
                      <span>Add to Shop Stock</span>
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : activeView === 'diversification' ? (
        <div className="p-4 space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-emerald-800">Emerging Crop Shifts</div>
              <div className="text-lg font-extrabold text-emerald-950 mt-0.5">
                {divData?.summary?.emerging_shifts_count || 0}
              </div>
              <div className="text-[10px] text-emerald-700">Score ≥ 15 or ≥ 3 specialist calls</div>
            </div>
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-indigo-800">High-Intent Agronomist Calls</div>
              <div className="text-lg font-extrabold text-indigo-950 mt-0.5">
                {divData?.summary?.total_high_intent_calls || 0}
              </div>
              <div className="text-[10px] text-indigo-700">Direct phone &amp; WhatsApp conversions</div>
            </div>
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-amber-800">Tracked Alternative Crops</div>
              <div className="text-lg font-extrabold text-amber-950 mt-0.5">
                {divData?.summary?.tracked_crops_count || 0}
              </div>
              <div className="text-[10px] text-amber-800">Pre-season farmer explorations</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[10px] font-bold uppercase text-slate-600">Anonymized Signals</div>
              <div className="text-lg font-extrabold text-slate-900 mt-0.5">
                {divData?.summary?.total_signals || 0}
              </div>
              <div className="text-[10px] text-slate-500">
                {divData?.district || district} · {divData?.window_days || 30}d window
              </div>
            </div>
          </div>

          {divError && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700">
              {divError}
            </div>
          )}

          {divLoading && !divData ? (
            <div className="py-10 text-center text-xs text-gray-400">
              Loading pre-season crop diversification shifts…
            </div>
          ) : (divData?.shifts || []).length === 0 ? (
            <div className="py-8 text-center text-xs text-gray-400 bg-slate-50 rounded-xl border border-dashed border-gray-200">
              No crop diversification signals recorded for {district === 'ALL' ? 'all districts' : district} yet.
              Signals appear automatically as farmers explore alternative crops in the Profit Ratio Engine and Voice Advisor.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {(divData?.shifts || []).map((shift, idx) => (
                <div
                  key={`${shift.district}-${shift.target_crop}-${idx}`}
                  className={`rounded-2xl border p-4 bg-white space-y-3 shadow-2xs ${
                    shift.is_emerging_shift ? 'border-emerald-300 ring-1 ring-emerald-200' : 'border-gray-200'
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-gray-100 pb-2.5">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-extrabold text-gray-900">{shift.target_crop}</span>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase bg-slate-100 text-slate-700 border border-slate-200">
                          {shift.crop_category}
                        </span>
                        {shift.is_emerging_shift && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">
                            <TrendingUp className="w-3 h-3" />
                            Emerging Shift
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-gray-500 mt-1 flex flex-wrap items-center gap-2">
                        <span className="inline-flex items-center gap-1 font-semibold text-gray-700">
                          <MapPin className="w-3 h-3 text-emerald-600" />
                          {shift.district}
                        </span>
                        <span>·</span>
                        <span>Water: <strong>{shift.water_requirement}</strong></span>
                        <span>·</span>
                        <span>Intent Score: <strong>{shift.total_intent_score}</strong></span>
                      </div>
                    </div>

                    {/* High-Intent Agronomist Calls Pill */}
                    <div className="rounded-xl bg-indigo-50 border border-indigo-200 px-2.5 py-1.5 text-right shrink-0">
                      <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase text-indigo-800">
                        <PhoneCall className="w-3 h-3" />
                        <span>High-Intent Agronomist Calls</span>
                      </div>
                      <div className="text-sm font-extrabold text-indigo-950">
                        {shift.high_intent_calls}{' '}
                        <span className="text-[10px] font-semibold text-indigo-700">
                          ({shift.total_explorations} explorations)
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* 1) Fertilizer & Pesticide Stocking Alerts */}
                  <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="text-[11px] font-bold text-amber-950 flex items-center gap-1.5">
                        <FlaskConical className="w-3.5 h-3.5 text-amber-700" />
                        <span>Fertilizer &amp; Pesticide Stocking Alerts</span>
                      </h4>
                      {onQuickAddToStock && shift.input_shop_recommendations?.[0] && (
                        <button
                          type="button"
                          onClick={() =>
                            onQuickAddToStock({
                              recommended_molecule_or_product: shift.input_shop_recommendations[0],
                              input_category: 'fertilizer',
                            })
                          }
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[10px] font-bold transition-colors"
                        >
                          <PackagePlus className="w-2.5 h-2.5" />
                          <span>Stock Top Input</span>
                        </button>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {(shift.input_shop_recommendations || []).map((item, rIdx) => (
                        <span
                          key={rIdx}
                          className="px-2 py-0.5 rounded-lg bg-white border border-amber-200 text-[10px] font-semibold text-gray-800"
                        >
                          {item}
                        </span>
                      ))}
                    </div>
                  </div>

                  {/* 2) Irrigation & Machinery Stocking Alerts */}
                  <div className="rounded-xl border border-cyan-200 bg-cyan-50/40 p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="text-[11px] font-bold text-cyan-950 flex items-center gap-1.5">
                        <Droplets className="w-3.5 h-3.5 text-cyan-700" />
                        <span>Irrigation &amp; Machinery Stocking Alerts</span>
                      </h4>
                      {onQuickAddToStock && shift.machinery_irrigation_recommendations?.[0] && (
                        <button
                          type="button"
                          onClick={() =>
                            onQuickAddToStock({
                              recommended_molecule_or_product: shift.machinery_irrigation_recommendations[0],
                              input_category: 'machinery',
                            })
                          }
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-cyan-700 hover:bg-cyan-800 text-white text-[10px] font-bold transition-colors"
                        >
                          <PackagePlus className="w-2.5 h-2.5" />
                          <span>Stock Equipment</span>
                        </button>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {(shift.machinery_irrigation_recommendations || []).map((item, mIdx) => (
                        <span
                          key={mIdx}
                          className="px-2 py-0.5 rounded-lg bg-white border border-cyan-200 text-[10px] font-semibold text-gray-800"
                        >
                          {item}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
      <div className="p-4 space-y-4">
        {/* KPI Strip */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
          <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-3">
            <div className="text-[10px] font-bold uppercase text-rose-700">Rising Outbreaks (7d)</div>
            <div className="text-lg font-extrabold text-rose-900 mt-0.5">
              {summary.surging_outbreaks_count}
            </div>
            <div className="text-[10px] text-rose-700">≥ 1.5x vs 30d weekly avg</div>
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
            <div className="text-[10px] font-bold uppercase text-amber-800">Restock Recommended</div>
            <div className="text-lg font-extrabold text-amber-950 mt-0.5">
              {summary.restock_recommended_count}
            </div>
            <div className="text-[10px] text-amber-800">Missing or out-of-stock inputs</div>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <div className="text-[10px] font-bold uppercase text-emerald-700">In Stock · High Demand</div>
            <div className="text-lg font-extrabold text-emerald-900 mt-0.5">
              {summary.in_stock_high_demand_count}
            </div>
            <div className="text-[10px] text-emerald-700">Ready in your shop stock</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[10px] font-bold uppercase text-slate-600">Anonymized Signals</div>
            <div className="text-lg font-extrabold text-slate-900 mt-0.5">
              {summary.total_signals_display}
            </div>
            <div className="text-[10px] text-slate-500">
              {radar?.district || district} · {days}d window
            </div>
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700">
            {error}
          </div>
        )}

        {loading && !radar ? (
          <div className="py-10 text-center text-xs text-gray-400">
            Scanning district outbreaks &amp; input demand…
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Column 1: Top Rising Crop Diseases & Outbreaks */}
            <div className="lg:col-span-4 rounded-xl border border-gray-200 bg-slate-50/50 p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-gray-900 flex items-center gap-1.5">
                  <Sprout className="w-4 h-4 text-rose-600" />
                  <span>Top Rising Crop Outbreaks</span>
                </h3>
                <span className="text-[10px] font-semibold text-gray-500">7d trend</span>
              </div>

              {outbreaks.length === 0 ? (
                <div className="py-6 px-3 text-center text-xs text-gray-500 bg-white rounded-xl border border-dashed border-gray-200">
                  No recent outbreak signals recorded for {district === 'ALL' ? 'all districts' : district} in the last {days} days.
                </div>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-0.5">
                  {outbreaks.slice(0, 6).map((item, idx) => (
                    <div
                      key={`${item.district}-${item.crop_name}-${item.detected_issue_or_topic}-${idx}`}
                      className={`rounded-xl border p-2.5 bg-white space-y-1.5 ${
                        item.is_surging ? 'border-rose-200' : 'border-gray-200'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-gray-900 truncate">
                            {item.crop_name} · {item.detected_issue_or_topic}
                          </div>
                          <div className="text-[10px] text-gray-500">
                            {item.taluk ? `${item.taluk}, ` : ''}{item.district}
                          </div>
                        </div>
                        <span
                          className={`shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                            item.is_surging
                              ? 'bg-rose-100 text-rose-800 border-rose-200'
                              : 'bg-slate-100 text-slate-700 border-slate-200'
                          }`}
                        >
                          {item.is_surging && <TrendingUp className="w-2.5 h-2.5" />}
                          {item.trend_badge}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px]">
                        <span className="text-gray-600">
                          Rx: <strong className="text-gray-800">{item.recommended_molecule_or_product || 'Diagnostic advisory'}</strong>
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded font-semibold ${
                            item.is_count_generalized || item.trailing_7d_display === '< 5' || item.display_count === '< 5'
                              ? 'bg-slate-100 text-slate-700 border border-slate-300'
                              : 'bg-gray-100 text-gray-700'
                          }`}
                          title={
                            item.is_count_generalized || item.trailing_7d_display === '< 5'
                              ? 'Counts below 5 are masked to protect individual farmer privacy'
                              : undefined
                          }
                        >
                          {(item.is_count_generalized || item.trailing_7d_display === '< 5') && (
                            <ShieldCheck className="w-2.5 h-2.5 text-slate-500" />
                          )}
                          <span>7d: {item.trailing_7d_display || item.display_count || '0'}</span>
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Column 2: Most Searched Fertilizers, Pesticides & Manures */}
            <div className="lg:col-span-4 rounded-xl border border-gray-200 bg-slate-50/50 p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-gray-900 flex items-center gap-1.5">
                  <FlaskConical className="w-4 h-4 text-indigo-600" />
                  <span>Most Searched Inputs</span>
                </h3>
                <span className="text-[10px] font-semibold text-gray-500">{days}d demand</span>
              </div>

              {topInputs.length === 0 ? (
                <div className="py-6 text-center text-xs text-gray-400">
                  No fertilizer, pesticide, or manure searches recorded yet.
                </div>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-0.5">
                  {topInputs.slice(0, 6).map((inp, idx) => (
                    <div
                      key={`${inp.input_category}-${inp.recommended_molecule_or_product}-${idx}`}
                      className="rounded-xl border border-gray-200 bg-white p-2.5 space-y-1.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <span
                            className={`inline-block text-[9px] font-bold uppercase px-1.5 py-0.5 rounded-full border mb-1 ${
                              CATEGORY_BADGE_STYLES[inp.input_category] || 'bg-gray-100 text-gray-700 border-gray-200'
                            }`}
                          >
                            {inp.input_category_label}
                          </span>
                          <div className="text-xs font-bold text-gray-900 leading-snug">
                            {inp.recommended_molecule_or_product}
                          </div>
                        </div>
                        <span
                          className={`shrink-0 inline-flex items-center gap-1 text-[11px] font-extrabold px-2 py-0.5 rounded-lg border ${
                            inp.is_count_generalized || inp.display_count === '< 5'
                              ? 'text-slate-700 bg-slate-100 border-slate-300'
                              : 'text-indigo-700 bg-indigo-50 border-indigo-200'
                          }`}
                          title={
                            inp.is_count_generalized || inp.display_count === '< 5'
                              ? 'Counts below 5 are masked to protect individual farmer privacy'
                              : undefined
                          }
                        >
                          {(inp.is_count_generalized || inp.display_count === '< 5') && (
                            <ShieldCheck className="w-3 h-3 text-slate-500" />
                          )}
                          <span>{inp.display_count}</span>
                        </span>
                      </div>

                      <div className="flex items-center justify-between text-[10px] text-gray-500">
                        <span className="truncate">
                          Crops: {inp.top_crops?.length ? inp.top_crops.join(', ') : 'Multiple'}
                        </span>
                        {inp.is_surging && (
                          <span className="text-rose-700 font-bold shrink-0 ml-1">
                            {inp.trend_badge}
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Column 3: Actionable Stocking Recommendations */}
            <div className="lg:col-span-4 rounded-xl border border-emerald-200 bg-emerald-50/30 p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-gray-900 flex items-center gap-1.5">
                  <PackagePlus className="w-4 h-4 text-emerald-700" />
                  <span>Actionable Stocking Insights</span>
                </h3>
                <span className="text-[10px] font-semibold text-emerald-700">
                  {radar?.shop_authenticated ? 'Matched to your stock' : 'Sign in to match stock'}
                </span>
              </div>

              {stockRecs.length === 0 ? (
                <div className="py-6 text-center text-xs text-gray-400">
                  No stocking recommendations for this window yet.
                </div>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-0.5">
                  {stockRecs.slice(0, 6).map((rec, idx) => {
                    const isInStock = rec.stock_status === 'in_stock'
                    return (
                      <div
                        key={`${rec.input_category}-${rec.recommended_molecule_or_product}-${idx}`}
                        className={`rounded-xl border p-2.5 bg-white space-y-1.5 ${
                          isInStock ? 'border-emerald-200' : 'border-amber-300'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="text-xs font-bold text-gray-900 leading-snug">
                              {rec.recommended_molecule_or_product}
                            </div>
                            <div className="text-[10px] text-gray-500">
                              {rec.input_category_label}
                              {rec.related_crop ? ` · ${rec.related_crop}` : ''}
                              {rec.related_issue ? ` (${rec.related_issue})` : ''}
                            </div>
                          </div>
                          {isInStock ? (
                            <span className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                              <CheckCircle2 className="w-3 h-3" />
                              In Stock — High Local Demand
                            </span>
                          ) : (
                            <span className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
                              <AlertTriangle className="w-3 h-3" />
                              Restock Recommended
                            </span>
                          )}
                        </div>

                        <p className="text-[10px] text-gray-600">{rec.action_hint}</p>

                        {isInStock && rec.matched_inventory_items?.length > 0 ? (
                          <div className="text-[10px] font-semibold text-emerald-800 bg-emerald-50 rounded-lg px-2 py-1">
                            Stocked: {rec.matched_inventory_items[0].item_name} ({rec.matched_inventory_items[0].available_stock}{' '}
                            {rec.matched_inventory_items[0].unit})
                          </div>
                        ) : (
                          onQuickAddToStock && (
                            <button
                              type="button"
                              onClick={() => onQuickAddToStock(rec)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[10px] font-bold transition-colors"
                            >
                              <PackagePlus className="w-3 h-3" />
                              <span>+ Add to My Stock</span>
                            </button>
                          )
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      )}
    </section>
  )
}
