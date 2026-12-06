import React, { useState, useEffect } from 'react'
import {
  X, TrendingUp, TrendingDown, Minus, Building2,
  BarChart2, ArrowRight, ShieldCheck, Clock, Award, Info
} from 'lucide-react'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import SeasonalPriceChart from './SeasonalPriceChart'

const CURRENCY = '₹'

export default function CommodityAnalyticsModal({ commodityName, onClose }) {
  const { lang, t, getCommodityName, getMonthLabel, getUnitLabel } = useI18n()
  const { location } = useLocationContext()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [chartView, setChartView] = useState('apmc_comparison') // 'apmc_comparison' or 'recorded_history'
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
                {t('markets_modal_subtitle_real', 'Live Agmarknet APMC Analytics & Recorded Price History')}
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
            {t('markets_tab_charts_real', 'APMC & History Charts')}
          </button>
          <button
            onClick={() => setActiveTab('history')}
            className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition-colors ${
              activeTab === 'history'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-gray-200/60'
            }`}
          >
            {t('markets_tab_history_real', 'Recorded Dates Table')}
          </button>
        </div>

        {/* Content body */}
        <div className="flex-1 overflow-y-auto px-2.5 py-4 sm:px-6 sm:py-6 space-y-5 sm:space-y-6">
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
              {/* Top Quick Metrics (Computed Dynamically from Real Fetched Mandi Records) */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-emerald-50 border border-emerald-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-emerald-700 uppercase tracking-wide">
                    {rawUnit === 'tonne'
                      ? t('markets_frp_mill_rate', 'FRP / Mill Rate')
                      : t('markets_modal_price', 'Modal Price')}
                  </p>
                  <p className="text-xl font-bold text-emerald-950 mt-1">
                    {data.commodity?.current_price != null
                      ? `${CURRENCY}${data.commodity.current_price.toLocaleString('en-IN')}`
                      : '—'}
                    <span className="text-xs font-normal text-gray-500 ml-1">/{localizedUnit}</span>
                  </p>
                  <p className={`text-xs mt-1 font-medium ${data.commodity.trend === 'up' ? 'text-emerald-700' : data.commodity.trend === 'down' ? 'text-red-600' : 'text-gray-500'}`}>
                    {data.recorded_dates_count >= 2
                      ? `${data.commodity.trend === 'up' ? '▲ +' : data.commodity.trend === 'down' ? '▼ -' : '— '}${Math.abs(data.commodity.change_pct)}%`
                      : (data.latest_recorded_date || t('markets_awaiting_sync', 'Awaiting Sync'))}
                  </p>
                </div>

                <div className="bg-blue-50 border border-blue-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-blue-700 uppercase tracking-wide">
                    {t('markets_top_regional_mandi', 'Top Regional Mandi')}
                  </p>
                  <p className="text-base font-bold text-blue-950 mt-1 truncate">
                    {data.best_mandi || t('markets_awaiting_sync', 'Awaiting Sync')}
                  </p>
                  <p className="text-xs text-blue-700 font-semibold mt-1">
                    {data.highest_modal_price != null
                      ? `${CURRENCY}${data.highest_modal_price.toLocaleString('en-IN')} /${localizedUnit}`
                      : '—'}
                  </p>
                </div>

                <div className="bg-amber-50 border border-amber-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-amber-800 uppercase tracking-wide">
                    {t('markets_min_max_spread', 'Min–Max Spread')}
                  </p>
                  <p className="text-lg font-bold text-amber-950 mt-1 truncate">
                    {data.min_max_spread != null
                      ? `${CURRENCY}${data.min_max_spread.toLocaleString('en-IN')}`
                      : '—'}
                  </p>
                  <p className="text-[11px] text-amber-700 mt-1 truncate">
                    {data.state_min_price != null && data.state_max_price != null
                      ? `${CURRENCY}${data.state_min_price.toLocaleString('en-IN')} – ${CURRENCY}${data.state_max_price.toLocaleString('en-IN')}`
                      : t('markets_no_spread_yet', 'Sync live rates to compute')}
                  </p>
                </div>

                <div className="bg-purple-50 border border-purple-100 rounded-xl p-3">
                  <p className="text-[11px] font-semibold text-purple-700 uppercase tracking-wide">
                    {t('markets_farmer_selling_advisory', 'Farmer Selling Advisory')}
                  </p>
                  <p className="text-sm font-bold text-purple-950 mt-1 truncate">
                    {data.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
                  </p>
                  <p className="text-[11px] text-purple-700 mt-1">
                    {data.cross_mandi_comparison?.length
                      ? `${data.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                      : t('markets_awaiting_sync', 'Awaiting Sync')}
                  </p>
                </div>
              </div>

              {/* OVERVIEW TAB */}
              {(activeTab === 'overview' || activeTab === 'seasonal') && (
                <SeasonalPriceChart
                  chartView={chartView}
                  onChartViewChange={setChartView}
                  stateName={data.state || location?.state || 'Karnataka'}
                  unitLabel={localizedUnit}
                  crossMandiComparison={data.cross_mandi_comparison}
                  recordedHistory={data.recorded_history}
                  recordedDatesCount={data.recorded_dates_count}
                  firstRecordedDate={data.first_recorded_date}
                  latestRecordedDate={data.latest_recorded_date}
                  trackingNotice={data.tracking_notice}
                  sellingAdvisory={data.selling_advisory}
                  dataSource={data.data_source}
                  hasLiveSync={data.has_live_sync}
                />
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
                      {data.data_source || t('markets_live_apmc_feeds', 'Live APMC Feeds')}
                    </span>
                  </div>

                  {!data.cross_mandi_comparison?.length ? (
                    <div className="py-6 text-center text-xs text-gray-500">
                      {data.tracking_notice || t('markets_no_mandi_records', 'No live APMC rates recorded yet for this crop.')}
                    </div>
                  ) : (
                    <>
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs sm:text-sm">
                          <thead>
                            <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                              <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_apmc_market', 'APMC Market')}</th>
                              <th className="py-2.5 px-3">{t('markets_col_district', 'District')}</th>
                              <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                              <th className="py-2.5 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                              <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                              <th className="py-2.5 px-3 text-right">{t('markets_col_date', 'Date')}</th>
                              <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_diff_base', 'Diff vs Avg')}</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-gray-100">
                            {data.cross_mandi_comparison.map((m) => (
                              <tr
                                key={`${m.market_name}-${m.arrival_date}`}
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
                                <td className="py-3 px-3 text-right text-gray-500 text-xs">{m.arrival_date}</td>
                                <td className={`py-3 px-3 text-right text-xs font-semibold ${m.diff_from_base > 0 ? 'text-emerald-600' : m.diff_from_base < 0 ? 'text-red-500' : 'text-gray-400'}`}>
                                  {m.diff_from_base > 0 ? `+${CURRENCY}${m.diff_from_base}` : m.diff_from_base < 0 ? `-${CURRENCY}${Math.abs(m.diff_from_base)}` : t('markets_base', 'Avg')}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>

                      {data.best_mandi && data.highest_modal_price != null && data.commodity?.current_price != null && (
                        <p className="text-[11px] text-gray-400 pt-1">
                          {t('markets_cross_mandi_tip', '💡 Farmers in neighboring taluks can divert produce to {mandi} for up to {margin} per {unit} above the state average.')
                            .replace('{mandi}', data.best_mandi)
                            .replace('{margin}', `${CURRENCY}${Math.max(0, Math.round(data.highest_modal_price - data.commodity.current_price))}`)
                            .replace('{unit}', localizedUnit)}
                        </p>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* RECORDED HISTORY TAB */}
              {(activeTab === 'overview' || activeTab === 'history') && (
                <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between pb-2 border-b border-gray-100">
                    <div>
                      <h3 className="font-bold text-gray-800 flex items-center gap-2">
                        <Clock className="w-4 h-4 text-purple-600" />
                        {t('markets_recorded_history_table_title', 'Recorded Daily Mandi Observations')}
                      </h3>
                      <p className="text-xs text-gray-500">
                        {t('markets_recorded_history_table_subtitle', 'Verified Agmarknet arrival dates stored in PostgreSQL')}
                      </p>
                    </div>
                  </div>

                  {data.recorded_dates_count < 2 && data.tracking_notice && (
                    <div className="text-xs text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5 font-medium">
                      {data.tracking_notice}
                    </div>
                  )}

                  {data.two_week_history?.length > 0 && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs sm:text-sm">
                        <thead>
                          <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                            <th className="py-2 px-3 rounded-l-lg">{t('markets_col_date', 'Date')}</th>
                            <th className="py-2 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                            <th className="py-2 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                            <th className="py-2 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                            <th className="py-2 px-3 text-right rounded-r-lg">{t('markets_col_apmcs', 'APMCs')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-100">
                          {data.two_week_history.map((h, i) => (
                            <tr key={h.iso_date || h.day_offset} className="hover:bg-gray-50">
                              <td className="py-2 px-3 font-medium text-gray-700">
                                {formatHistoryDate(h.date)} {i === 0 ? <span className="text-emerald-600 text-xs font-bold ml-1">({t('markets_latest', 'Latest')})</span> : ''}
                              </td>
                              <td className="py-2 px-3 text-right text-gray-500">{CURRENCY}{h.min_price.toLocaleString('en-IN')}</td>
                              <td className="py-2 px-3 text-right text-gray-500">{CURRENCY}{h.max_price.toLocaleString('en-IN')}</td>
                              <td className="py-2 px-3 text-right font-semibold text-emerald-800">
                                {CURRENCY}{h.modal_price.toLocaleString('en-IN')}
                              </td>
                              <td className="py-2 px-3 text-right text-gray-500 text-xs">{h.market_count || 1}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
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
