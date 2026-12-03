import React, { useState, useEffect } from 'react'
import {
  X, TrendingUp, TrendingDown, Minus, Building2, Calendar,
  BarChart2, ArrowRight, ShieldCheck, Clock, Award, Info, Sparkles
} from 'lucide-react'
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis,
  Tooltip, CartesianGrid, Legend, ReferenceLine, Area, ComposedChart
} from 'recharts'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'

const CURRENCY = '₹'

export default function CommodityAnalyticsModal({ commodityName, onClose }) {
  const { lang, t, getCommodityName, getMonthLabel, getUnitLabel } = useI18n()
  const { location } = useLocationContext()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [chartView, setChartView] = useState('seasonal_pattern') // 'seasonal_pattern' or 'six_year_trend'
  const [activeTab, setActiveTab] = useState('overview') // 'overview', 'mandi', 'seasonal', 'history'

  useEffect(() => {
    if (!commodityName) return
    let active = true
    setLoading(true)
    marketApi.getCommodityAnalytics(
      commodityName,
      location?.state,
      location?.district,
      location?.location_name,
      location?.lat,
      location?.lon,
      lang
    )
      .then(res => {
        if (!active) return
        setData(res.data)
        setLoading(false)
      })
      .catch(() => {
        if (!active) return
        setLoading(false)
      })
    return () => { active = false }
  }, [commodityName, location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  if (!commodityName) return null

  const canonicalCropName = data?.commodity?.name || commodityName
  const displayCropName = getCommodityName(canonicalCropName) || data?.commodity?.localized_name || canonicalCropName
  const rawUnit = data?.commodity?.unit || 'quintal'
  const localizedUnit = data?.commodity?.unit_localized || getUnitLabel(rawUnit)
  const byProducts = data?.by_products || data?.commodity?.by_products || []

  const formatSeasonalLabel = (label) => {
    if (!label) return ''
    const parts = String(label).split(' ')
    if (parts.length >= 2) {
      return `${getMonthLabel(parts[0])} ${parts.slice(1).join(' ')}`
    }
    return getMonthLabel(label)
  }

  const formatHistoryDate = (dateStr) => {
    if (!dateStr) return ''
    const parts = String(dateStr).trim().split(' ')
    if (parts.length === 2 && /^[A-Za-z]{3,}$/.test(parts[1])) {
      return `${parts[0]} ${getMonthLabel(parts[1])}`
    }
    return dateStr
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/70 backdrop-blur-sm p-0 sm:p-4">
      <div className="w-full sm:max-w-4xl bg-white rounded-t-3xl sm:rounded-2xl max-h-[92vh] flex flex-col shadow-2xl overflow-hidden border border-gray-100">
        {/* Header */}
        <div className="px-5 py-4 bg-gradient-to-r from-emerald-800 via-green-800 to-emerald-900 text-white flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-white/10 flex items-center justify-center">
              <BarChart2 className="w-6 h-6 text-emerald-300" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-lg sm:text-xl font-bold">{displayCropName}</h2>
                {lang !== 'en' && displayCropName !== canonicalCropName && (
                  <span className="text-xs bg-emerald-900/60 text-emerald-200 px-2 py-0.5 rounded-full border border-emerald-700/50">
                    {canonicalCropName}
                  </span>
                )}
              </div>
              <p className="text-xs text-emerald-200/80 mt-0.5">
                {t('markets_modal_subtitle', 'Market Analytics & 6-Year Historical Price Cycle (Agmarknet APMC)')}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-full text-white/80 hover:text-white hover:bg-white/10 transition-colors"
            aria-label={t('news_close', 'Close')}
          >
            <X className="w-6 h-6" />
          </button>
        </div>

        {/* Navigation tabs within modal */}
        <div className="flex items-center gap-1 px-4 py-2 bg-gray-50 border-b border-gray-200 overflow-x-auto text-xs font-medium">
          <button
            onClick={() => setActiveTab('overview')}
            className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition-colors ${
              activeTab === 'overview'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-gray-200/60'
            }`}
          >
            {t('markets_tab_overview', 'Overview & Advisory')}
          </button>
          <button
            onClick={() => setActiveTab('mandi')}
            className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition-colors ${
              activeTab === 'mandi'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-gray-200/60'
            }`}
          >
            {t('markets_tab_mandi', 'Cross-Mandi Rates')} ({data?.cross_mandi_comparison?.length || 0})
          </button>
          <button
            onClick={() => setActiveTab('seasonal')}
            className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition-colors ${
              activeTab === 'seasonal'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-gray-200/60'
            }`}
          >
            {t('markets_tab_seasonal', '6-Year Seasonal Chart')}
          </button>
          <button
            onClick={() => setActiveTab('history')}
            className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition-colors ${
              activeTab === 'history'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-gray-200/60'
            }`}
          >
            {t('markets_tab_history', '14-Day History Table')}
          </button>
        </div>

        {/* Content body */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6">
          {loading ? (
            <div className="flex flex-col items-center justify-center h-64 text-gray-400 gap-3">
              <div className="w-8 h-8 border-4 border-emerald-500 border-t-transparent rounded-full animate-spin" />
              <p className="text-sm">{t('markets_loading_modal', 'Fetching Agmarknet Mandi Analytics & Historical Data…')}</p>
            </div>
          ) : !data ? (
            <div className="text-center py-12 text-gray-400">
              {t('markets_no_analytics_found', 'No analytics data found for {commodity}.').replace('{commodity}', displayCropName)}
            </div>
          ) : (
            <>
              {/* Top Quick Metrics */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-emerald-50 border border-emerald-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-emerald-700 uppercase tracking-wide">
                    {rawUnit === 'tonne'
                      ? t('markets_frp_mill_rate', 'FRP / Mill Rate')
                      : t('markets_modal_price', 'Modal Price')}
                  </p>
                  <p className="text-xl font-bold text-emerald-950 mt-1">
                    {CURRENCY}{data.commodity.current_price.toLocaleString('en-IN')}
                    <span className="text-xs font-normal text-gray-500 ml-1">/{localizedUnit}</span>
                  </p>
                  <p className={`text-xs mt-1 font-medium ${data.commodity.trend === 'up' ? 'text-emerald-700' : data.commodity.trend === 'down' ? 'text-red-600' : 'text-gray-500'}`}>
                    {data.commodity.trend === 'up' ? '▲ +' : data.commodity.trend === 'down' ? '▼ -' : '— '}{Math.abs(data.commodity.change_pct)}% {t('today_diff', 'today')}
                  </p>
                </div>

                <div className="bg-blue-50 border border-blue-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-blue-700 uppercase tracking-wide">
                    {t('markets_best_regional_mandi', 'Best Regional Mandi')}
                  </p>
                  <p className="text-base font-bold text-blue-950 mt-1 truncate">{data.best_mandi || 'APMC'}</p>
                  <p className="text-xs text-blue-700 font-semibold mt-1">
                    {CURRENCY}{data.highest_modal_price?.toLocaleString('en-IN')} /{localizedUnit}
                  </p>
                </div>

                <div className="bg-amber-50 border border-amber-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-amber-800 uppercase tracking-wide">
                    {t('markets_peak_season', 'Peak Season')}
                  </p>
                  <p className="text-sm font-bold text-amber-950 mt-1 truncate">
                    {data.peak_months?.length
                      ? data.peak_months.map(m => getMonthLabel(m)).join(', ')
                      : t('markets_seasonal', 'Seasonal')}
                  </p>
                  <p className="text-[11px] text-amber-700 mt-1">
                    {t('markets_highest_yearly_window', 'Highest yearly rate window')}
                  </p>
                </div>

                <div className="bg-purple-50 border border-purple-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-purple-700 uppercase tracking-wide">
                    {t('markets_best_selling_time', 'Best Selling Time')}
                  </p>
                  <p className="text-sm font-bold text-purple-950 mt-1 truncate">
                    {data.selling_advisory?.best_selling_window || t('markets_post_harvest', 'Post-Harvest')}
                  </p>
                  <p className="text-[11px] text-purple-700 mt-1">
                    {t('markets_warehouse_holding_advisory', 'Warehouse holding advisory')}
                  </p>
                </div>
              </div>

              {/* OVERVIEW TAB */}
              {(activeTab === 'overview' || activeTab === 'seasonal') && (
                <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
                    <div>
                      <h3 className="font-bold text-gray-800 flex items-center gap-2">
                        <Calendar className="w-4 h-4 text-emerald-600" />
                        {t('markets_seasonal_chart_title', '5-to-6 Year Seasonal Price History (2021 – 2026)')}
                      </h3>
                      <p className="text-xs text-gray-500">
                        {t('markets_seasonal_chart_subtitle', 'Agmarknet monthly modal prices. Notice predictable seasonal peak and post-harvest glut drop months.')}
                      </p>
                    </div>
                    <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl self-start sm:self-auto text-xs">
                      <button
                        onClick={() => setChartView('seasonal_pattern')}
                        className={`px-2.5 py-1 rounded-lg transition-colors ${
                          chartView === 'seasonal_pattern' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
                        }`}
                      >
                        {t('markets_12m_curve', '12-Month Curve')}
                      </button>
                      <button
                        onClick={() => setChartView('six_year_trend')}
                        className={`px-2.5 py-1 rounded-lg transition-colors ${
                          chartView === 'six_year_trend' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
                        }`}
                      >
                        {t('markets_6y_trend', 'Full 6-Year Trend')}
                      </button>
                    </div>
                  </div>

                  {/* Recharts Chart Component */}
                  <div className="w-full h-64 sm:h-72">
                    <ResponsiveContainer width="100%" height="100%">
                      {chartView === 'seasonal_pattern' ? (
                        <ComposedChart data={data.monthly_pattern} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                          <XAxis dataKey="month" tick={{ fontSize: 11 }} tickFormatter={(m) => getMonthLabel(m)} />
                          <YAxis tick={{ fontSize: 11 }} domain={['dataMin - 50', 'dataMax + 50']} />
                          <Tooltip
                            formatter={(val) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}`, t('markets_6y_avg_modal', '6-Year Average Modal')]}
                            labelFormatter={(label) => `${t('markets_month_label', 'Month')}: ${getMonthLabel(label)}`}
                            contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                          />
                          <Area type="monotone" dataKey="six_year_avg" fill="#dcfce7" stroke="#16a34a" strokeWidth={2} />
                          <Line type="monotone" dataKey="six_year_avg" stroke="#15803d" strokeWidth={3} dot={{ r: 4, fill: '#15803d' }} />
                        </ComposedChart>
                      ) : (
                        <LineChart data={data.six_year_seasonal} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                          <XAxis dataKey="label" tick={{ fontSize: 10 }} interval={5} tickFormatter={formatSeasonalLabel} />
                          <YAxis tick={{ fontSize: 11 }} domain={['dataMin - 100', 'dataMax + 100']} />
                          <Tooltip
                            formatter={(val, name, item) => [
                              `${CURRENCY}${Number(val).toLocaleString('en-IN')}`,
                              item.payload.is_peak
                                ? t('markets_peak_price_month', '🌟 Peak Price Month')
                                : item.payload.is_drop
                                ? t('markets_harvest_drop_month', '🔻 Harvest Drop Month')
                                : t('markets_modal_price_label', 'Modal Price')
                            ]}
                            labelFormatter={(l) => `${t('markets_date_label', 'Date')}: ${formatSeasonalLabel(l)}`}
                            contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                          />
                          <Line type="monotone" dataKey="avg_price" stroke="#059669" strokeWidth={2.5} dot={false} />
                        </LineChart>
                      )}
                    </ResponsiveContainer>
                  </div>

                  {/* Seasonal Insight Pill */}
                  <div className="flex flex-wrap items-center gap-2 pt-2 text-xs">
                    <span className="font-semibold text-gray-700">{t('markets_seasonal_peak_months', 'Seasonal Peak Months:')}</span>
                    {data.peak_months?.map(m => (
                      <span key={m} className="bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded-full font-bold">
                        ▲ {getMonthLabel(m)} ({t('markets_sell_window', 'Sell Window')})
                      </span>
                    ))}
                    <span className="font-semibold text-gray-700 ml-2">{t('markets_seasonal_drop_months', 'Seasonal Drop Months:')}</span>
                    {data.drop_months?.map(m => (
                      <span key={m} className="bg-red-100 text-red-700 px-2 py-0.5 rounded-full font-medium">
                        ▼ {getMonthLabel(m)} ({t('markets_harvest_glut', 'Harvest Glut')})
                      </span>
                    ))}
                  </div>

                  {/* Selling Timing Advisory Banner */}
                  {data.selling_advisory && (
                    <div className="bg-gradient-to-r from-emerald-50 to-teal-50 border border-emerald-200 rounded-xl p-4">
                      <div className="flex items-start gap-2.5">
                        <Sparkles className="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5" />
                        <div>
                          <p className="text-xs font-bold text-emerald-800 uppercase tracking-wide">
                            {t('markets_farmer_selling_advisory', 'Farmer Selling Advisory')}: {data.selling_advisory.headline}
                          </p>
                          <p className="text-xs text-gray-700 mt-2 leading-relaxed">
                            {data.selling_advisory.advice}
                          </p>
                          <div className="mt-2.5 flex flex-wrap gap-3 text-xs text-emerald-900 font-medium">
                            <span>📅 {t('markets_best_window', 'Best Window')}: <strong>{data.selling_advisory.best_selling_window}</strong></span>
                            <span>🏛️ {t('markets_storage_viability', 'Storage Viability')}: <strong>{data.selling_advisory.storage_feasibility}</strong></span>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* CROSS-MANDI COMPARISON TAB */}
              {(activeTab === 'overview' || activeTab === 'mandi') && (
                <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between pb-2 border-b border-gray-100">
                    <div>
                      <h3 className="font-bold text-gray-800 flex items-center gap-2">
                        <Building2 className="w-4 h-4 text-blue-600" />
                        {t('markets_cross_mandi_title', 'Cross-Mandi Selling Price Comparison (Today)')}
                      </h3>
                      <p className="text-xs text-gray-500">
                        {t('markets_cross_mandi_subtitle', 'Side-by-side selling prices across regional APMC markets for {commodity} (₹/{unit})')
                          .replace('{commodity}', displayCropName)
                          .replace('{unit}', localizedUnit)}
                      </p>
                    </div>
                    <span className="text-xs bg-blue-50 text-blue-700 px-2.5 py-1 rounded-full font-semibold border border-blue-200">
                      {t('markets_live_apmc_feeds', 'Live APMC Feeds')}
                    </span>
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-xs sm:text-sm">
                      <thead>
                        <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                          <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_apmc_market', 'APMC Market')}</th>
                          <th className="py-2.5 px-3">{t('markets_col_district', 'District')}</th>
                          <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                          <th className="py-2.5 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                          <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                          <th className="py-2.5 px-3 text-right">{t('markets_col_arrivals', 'Arrivals')}</th>
                          <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_diff_base', 'Diff vs Base')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {data.cross_mandi_comparison?.map((m) => (
                          <tr
                            key={m.market_name}
                            className={`transition-colors ${m.is_highest ? 'bg-emerald-50/70 font-semibold' : 'hover:bg-gray-50'}`}
                          >
                            <td className="py-3 px-3">
                              <div className="flex items-center gap-1.5">
                                <span>{m.market_name}</span>
                                {m.is_highest && (
                                  <span className="bg-emerald-600 text-white text-[10px] px-1.5 py-0.5 rounded font-bold">
                                    {t('markets_highest_badge', 'HIGHEST')}
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="py-3 px-3 text-gray-500 text-xs">{m.district}</td>
                            <td className="py-3 px-3 text-right text-gray-600">{CURRENCY}{m.min_price.toLocaleString('en-IN')}</td>
                            <td className="py-3 px-3 text-right text-gray-600">{CURRENCY}{m.max_price.toLocaleString('en-IN')}</td>
                            <td className={`py-3 px-3 text-right text-base font-bold ${m.is_highest ? 'text-emerald-700' : 'text-gray-900'}`}>
                              {CURRENCY}{m.modal_price.toLocaleString('en-IN')}
                            </td>
                            <td className="py-3 px-3 text-right text-gray-500 text-xs">{m.arrivals_tonnes} {t('markets_tonnes_short', 't')}</td>
                            <td className={`py-3 px-3 text-right text-xs font-semibold ${m.diff_from_base > 0 ? 'text-emerald-600' : m.diff_from_base < 0 ? 'text-red-500' : 'text-gray-400'}`}>
                              {m.diff_from_base > 0 ? `+${CURRENCY}${m.diff_from_base}` : m.diff_from_base < 0 ? `-${CURRENCY}${Math.abs(m.diff_from_base)}` : t('markets_base', 'Base')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <p className="text-[11px] text-gray-400 pt-1">
                    {t('markets_cross_mandi_tip', '💡 Farmers in neighboring taluks can save logistics costs or divert trailers to {mandi} for a higher margin of {margin} per {unit}.')
                      .replace('{mandi}', data.best_mandi || '')
                      .replace('{margin}', `${CURRENCY}${data.highest_modal_price - data.commodity.current_price}`)
                      .replace('{unit}', localizedUnit)}
                  </p>
                </div>
              )}

              {/* BY-PRODUCTS & DERIVATIVES */}
              {byProducts.length > 0 && (
                <div className="bg-white rounded-2xl border border-amber-200 p-4 sm:p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between pb-2 border-b border-amber-100">
                    <div>
                      <h3 className="font-bold text-gray-800 text-sm">
                        {t('markets_byproducts_title', 'By-Products & Value-Added Derivatives')}
                      </h3>
                      <p className="text-xs text-gray-500">
                        {t('markets_byproducts_modal_subtitle', 'Secondary processing & derivative market benchmarks')}
                      </p>
                    </div>
                    <span className="text-[11px] bg-amber-100 text-amber-800 px-2.5 py-0.5 rounded-full font-semibold">
                      {byProducts.length} {t('markets_derivatives_badge', 'Derivatives')}
                    </span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {byProducts.map((bp, idx) => (
                      <div key={idx} className="bg-amber-50/70 border border-amber-200 rounded-xl p-3">
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-bold text-xs text-gray-900">{bp.name}</span>
                          <span className="text-xs font-extrabold text-emerald-700 whitespace-nowrap">
                            {CURRENCY}{Number(bp.price).toLocaleString('en-IN')}/{bp.unit_localized || getUnitLabel(bp.unit)}
                          </span>
                        </div>
                        {bp.note && <p className="text-[11px] text-gray-600 mt-1">{bp.note}</p>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 14-DAY HISTORY TAB */}
              {(activeTab === 'overview' || activeTab === 'history') && (
                <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between pb-2 border-b border-gray-100">
                    <div>
                      <h3 className="font-bold text-gray-800 flex items-center gap-2">
                        <Clock className="w-4 h-4 text-purple-600" />
                        {t('markets_two_week_title', 'Past 2-Week Daily Price History (14 Days)')}
                      </h3>
                      <p className="text-xs text-gray-500">
                        {t('markets_two_week_subtitle', 'Daily price movement at {market}').replace('{market}', data.commodity.market)}
                      </p>
                    </div>
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-xs sm:text-sm">
                      <thead>
                        <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                          <th className="py-2 px-3 rounded-l-lg">{t('markets_col_date', 'Date')}</th>
                          <th className="py-2 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                          <th className="py-2 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                          <th className="py-2 px-3 text-right font-bold rounded-r-lg">{t('markets_col_modal_price', 'Modal Price')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {data.two_week_history?.map((h, i) => (
                          <tr key={h.day_offset} className="hover:bg-gray-50">
                            <td className="py-2 px-3 font-medium text-gray-700">
                              {formatHistoryDate(h.date)} {i === 0 ? <span className="text-emerald-600 text-xs font-bold ml-1">({t('markets_today', 'Today')})</span> : ''}
                            </td>
                            <td className="py-2 px-3 text-right text-gray-500">{CURRENCY}{h.min_price.toLocaleString('en-IN')}</td>
                            <td className="py-2 px-3 text-right text-gray-500">{CURRENCY}{h.max_price.toLocaleString('en-IN')}</td>
                            <td className="py-2 px-3 text-right font-semibold text-emerald-800">
                              {CURRENCY}{h.modal_price.toLocaleString('en-IN')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        {/* Modal footer */}
        <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex items-center justify-between text-xs text-gray-500">
          <span>{t('markets_modal_footer', 'Source: Agmarknet & Karnataka State Agricultural Marketing Board (KSAMB)')}</span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 bg-gray-800 text-white rounded-lg hover:bg-gray-700 font-medium transition-colors"
          >
            {t('news_close', 'Close')}
          </button>
        </div>
      </div>
    </div>
  )
}
