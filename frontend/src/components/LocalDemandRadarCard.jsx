import React, { useEffect, useState, useCallback } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  MapPin,
  PackagePlus,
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
  inventoryVersion = 0,
  onQuickAddToStock,
}) {
  const [district, setDistrict] = useState(defaultDistrict || 'Hassan')
  const [days, setDays] = useState(15)
  const [radar, setRadar] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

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

  useEffect(() => {
    fetchRadar()
  }, [fetchRadar, inventoryVersion])

  const districtOptions = Array.from(
    new Set([
      ...(district && district !== 'ALL' ? [district] : []),
      ...(radar?.available_districts || []),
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
            onClick={fetchRadar}
            className="p-2 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-white transition-colors"
            title="Refresh demand radar"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Body */}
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
                <div className="py-6 text-center text-xs text-gray-400">
                  No outbreak clusters recorded for {district === 'ALL' ? 'all districts' : district} yet.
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
                        <span className="px-1.5 py-0.5 rounded bg-gray-100 text-gray-700 font-semibold">
                          7d: {item.trailing_7d_display}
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
                        <span className="shrink-0 text-[11px] font-extrabold text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded-lg">
                          {inp.display_count}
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
                              <span>Add to Shop Stock</span>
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
    </section>
  )
}
