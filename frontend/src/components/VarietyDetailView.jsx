import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  Clock,
  Lightbulb,
  MapPin,
  Sparkles,
  TrendingUp,
} from 'lucide-react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from 'recharts'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { formatCompactInr } from './SeasonalPriceChart'
import PriceForecastCard from './PriceForecastCard'
import { cleanCropDisplayName } from '../utils/cropNames'
import { formatOrdinal, formatSyncTimestamp } from '../utils/formatters'

const CURRENCY = '₹'
const OUTLIER_MAX_RATIO = 3.5
const OUTLIER_MIN_RATIO = 0.2

function computeMedian(values) {
  const sorted = values.filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b)
  if (sorted.length < 3) return null
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid]
}

function sanitizeSeriesWithRelativeMedian(rawPoints) {
  const list = Array.isArray(rawPoints) ? rawPoints : []
  const modalValues = list
    .map((pt) => Number(pt?.modal_price_inr ?? pt?.modal_price ?? 0))
    .filter((v) => Number.isFinite(v) && v > 0)
  const refMedian = computeMedian(modalValues)
  const upper = refMedian ? refMedian * OUTLIER_MAX_RATIO : null
  const lower = refMedian ? refMedian * OUTLIER_MIN_RATIO : null

  return list
    .map((pt) => {
      const modalRaw = Number(pt?.modal_price_inr ?? pt?.modal_price ?? 0)
      if (!Number.isFinite(modalRaw) || modalRaw <= 0) return null
      if (upper !== null && lower !== null && (modalRaw > upper || modalRaw < lower)) {
        return null
      }

      const rawMin = Number(pt?.min_price_inr ?? pt?.min_price ?? modalRaw)
      const rawMax = Number(pt?.max_price_inr ?? pt?.max_price ?? modalRaw)
      let minVal = Number.isFinite(rawMin) && rawMin > 0 ? rawMin : modalRaw
      let maxVal = Number.isFinite(rawMax) && rawMax > 0 ? rawMax : modalRaw

      if (upper !== null && lower !== null) {
        if (minVal > upper || minVal < lower) minVal = modalRaw
        if (maxVal > upper || maxVal < lower) maxVal = modalRaw
      }
      if (maxVal > modalRaw * OUTLIER_MAX_RATIO) maxVal = modalRaw
      if (minVal < modalRaw * OUTLIER_MIN_RATIO || minVal > modalRaw * OUTLIER_MAX_RATIO) minVal = modalRaw

      return {
        ...pt,
        date_label: pt?.label || pt?.short_label || pt?.display_date || pt?.date || '',
        min_price_inr: Math.min(minVal, maxVal),
        modal_price_inr: modalRaw,
        max_price_inr: Math.max(minVal, maxVal),
      }
    })
    .filter(Boolean)
}

export default function VarietyDetailView({
  commodityName = 'Areca Nut',
  displayCommodityName = '',
  mandi,
  variety,
  autoSkipped = false,
  stateName = 'Karnataka',
  districtName = null,
  locationName = null,
  lat = null,
  lon = null,
  lang = 'en',
  unitLabel = 'quintal',
  onBack,
}) {
  const { t, getMonthLabel } = useI18n()
  const [trendRange, setTrendRange] = useState('1y') // Strictly '1y' or '6y'
  const [historyDays, setHistoryDays] = useState(30) // 15 or 30
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const marketName = mandi?.market_name || ''
  const cleanCrop = cleanCropDisplayName(displayCommodityName || commodityName)

  useEffect(() => {
    if (!marketName || !variety || !commodityName) return
    let active = true
    setLoading(true)
    setError(null)
    marketApi
      .getMandiVarietyAnalytics(
        commodityName,
        marketName,
        variety,
        stateName,
        districtName,
        locationName,
        lat,
        lon,
        lang
      )
      .then((res) => {
        if (!active) return
        setData(res.data)
        setLoading(false)
      })
      .catch(() => {
        if (!active) return
        setError(t('markets_variety_detail_failed', 'Unable to load analytics for this mandi and variety right now.'))
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [commodityName, marketName, variety, stateName, districtName, locationName, lat, lon, lang, t])

  const series1Y = useMemo(() => sanitizeSeriesWithRelativeMedian(data?.series_1y), [data])
  const series6Y = useMemo(() => sanitizeSeriesWithRelativeMedian(data?.series_6y), [data])

  const activeChartData = trendRange === '6y' ? series6Y : series1Y

  const historyRows = useMemo(() => {
    const sanitized = sanitizeSeriesWithRelativeMedian(data?.history_30d)
    return sanitized.slice(-historyDays).reverse()
  }, [data, historyDays])

  const latestRates = data?.latest_rates || null
  const advice = data?.advice_suggestion || null
  const priceForecast = data?.price_forecast || null
  const displayMarket = data?.market_name || marketName
  const displayDistrict = data?.district || mandi?.district || ''
  const displayVariety = data?.variety || variety
  const resolvedCropLabel = cleanCropDisplayName(displayCommodityName || data?.display_name || data?.commodity || cleanCrop)

  const recAction = advice?.recommendation || 'stagger_sell'
  const recBadgeClass =
    recAction === 'sell'
      ? 'bg-emerald-600 text-white'
      : recAction === 'hold'
      ? 'bg-amber-600 text-white'
      : 'bg-indigo-600 text-white'

  const peakMonths = useMemo(() => {
    const list = Array.isArray(advice?.peak_selling_months) ? advice.peak_selling_months : []
    return list.map((m) => getMonthLabel(m))
  }, [advice?.peak_selling_months, getMonthLabel])

  const offPeakMonths = useMemo(() => {
    const list = Array.isArray(advice?.off_peak_months) ? advice.off_peak_months : []
    return list.map((m) => getMonthLabel(m))
  }, [advice?.off_peak_months, getMonthLabel])

  return (
    <div data-testid="variety-detail-view" className="space-y-5">
      {/* Header + Back Button + Today's Min / Modal / Max Rates */}
      <div className="bg-white rounded-2xl border border-emerald-200 p-4 sm:p-5 shadow-sm space-y-4">
        <button
          type="button"
          data-testid={autoSkipped ? 'back-to-all-mandis-btn' : 'back-to-mandi-btn'}
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 hover:text-emerald-900 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-3 py-1.5 rounded-lg transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>
            {autoSkipped
              ? t('markets_back_to_all_mandis', '← Back to All Mandis').replace(/^←\s*/, '')
              : t('markets_back_to_mandi', 'Back to {mandi}').replace('{mandi}', displayMarket)}
          </span>
        </button>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg sm:text-xl font-bold text-gray-900">
                {resolvedCropLabel} · {displayVariety} — {displayMarket}
              </h2>
              <span className="text-[11px] font-semibold bg-amber-100 text-amber-800 border border-amber-200 px-2.5 py-0.5 rounded-full">
                {displayVariety}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
              {displayDistrict && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 text-gray-400" />
                  {displayDistrict}, {data?.state || stateName}
                </span>
              )}
              {latestRates?.arrival_date && (
                <span className="inline-flex items-center gap-1">
                  <Calendar className="w-3.5 h-3.5 text-gray-400" />
                  {t('markets_latest_rate_date', 'Latest rate date')}: <strong className="text-gray-700">{latestRates.display_date || latestRates.arrival_date}</strong>
                </span>
              )}
              {(data?.last_synced_at || latestRates?.arrival_date) && (
                <span
                  data-testid="variety-last-synced-at"
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                    data?.is_stale
                      ? 'bg-amber-50 text-amber-900 border-amber-300'
                      : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  }`}
                >
                  <Clock className="w-3 h-3 shrink-0" />
                  <span>
                    Last synced:{' '}
                    <strong>
                      {formatSyncTimestamp(data?.last_synced_at || data?.latest_rate_date || latestRates?.arrival_date)}
                    </strong>
                  </span>
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Today's Min / Modal / Max Cards */}
        {!loading && latestRates && (
          <div className="grid grid-cols-3 gap-2.5 sm:gap-3">
            <div className="bg-slate-50 border border-slate-200 rounded-xl p-3">
              <span className="text-[11px] font-bold text-slate-600 uppercase tracking-wide block">
                {t('markets_col_min_rate', 'Min Rate')}
              </span>
              <p className="text-base sm:text-xl font-black text-slate-900 mt-1">
                {CURRENCY}{Number(latestRates.min_price).toLocaleString('en-IN')}
                <span className="text-[11px] font-normal text-gray-500 ml-1">/{unitLabel}</span>
              </p>
            </div>
            <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3">
              <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide block">
                {t('markets_modal_price', 'Modal Price')}
              </span>
              <p className="text-base sm:text-xl font-black text-emerald-950 mt-1">
                {CURRENCY}{Number(latestRates.modal_price).toLocaleString('en-IN')}
                <span className="text-[11px] font-normal text-gray-600 ml-1">/{unitLabel}</span>
              </p>
            </div>
            <div className="bg-blue-50 border border-blue-200 rounded-xl p-3">
              <span className="text-[11px] font-bold text-blue-800 uppercase tracking-wide block">
                {t('markets_col_max_rate', 'Max Rate')}
              </span>
              <p className="text-base sm:text-xl font-black text-blue-950 mt-1">
                {CURRENCY}{Number(latestRates.max_price).toLocaleString('en-IN')}
                <span className="text-[11px] font-normal text-gray-600 ml-1">/{unitLabel}</span>
              </p>
            </div>
          </div>
        )}
      </div>

      {loading ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-12 flex flex-col items-center justify-center text-gray-400 gap-3">
          <div className="w-8 h-8 border-4 border-emerald-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm">
            {t('markets_loading_variety_detail', 'Loading 1-Year / 6-Year trend, forecast & daily history…')}
          </p>
        </div>
      ) : error || !data?.has_data ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-8 text-center text-sm text-gray-500">
          {error || t('markets_no_variety_records', 'No recorded price history found for this mandi and variety.')}
        </div>
      ) : (
        <>
          {/* 1. CHART SECTION (TOP): ONLY 1-Year and 6-Year Historical Trend Toggles */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
                  <TrendingUp className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>
                    {trendRange === '1y'
                      ? t('markets_one_year_trend_title', '1-Year Historical Price Trend')
                      : t('markets_six_year_trend_title', '6-Year Historical Price Trend')}
                  </span>
                </h3>
                <p className="text-xs text-gray-500">
                  {resolvedCropLabel} ({displayVariety}) @ {displayMarket} (₹/{unitLabel}) ·{' '}
                  {trendRange === '1y'
                    ? t('markets_one_year_trend_subtitle', 'Past 12 months sanitized Agmarknet rates')
                    : t('markets_six_year_trend_subtitle_relative', 'Multi-year monthly averages (relative median outlier guard active)')}
                </p>
              </div>

              <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl text-xs self-start sm:self-auto shrink-0">
                <button
                  type="button"
                  data-testid="trend-toggle-1y"
                  onClick={() => setTrendRange('1y')}
                  className={`px-3 py-1.5 rounded-lg font-semibold transition-colors whitespace-nowrap ${
                    trendRange === '1y' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600 hover:text-gray-900'
                  }`}
                >
                  {t('markets_toggle_1_year', '1-Year')}
                </button>
                <button
                  type="button"
                  data-testid="trend-toggle-6y"
                  onClick={() => setTrendRange('6y')}
                  className={`px-3 py-1.5 rounded-lg font-semibold transition-colors whitespace-nowrap ${
                    trendRange === '6y' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600 hover:text-gray-900'
                  }`}
                >
                  {t('markets_toggle_6_year', '6-Year')}
                </button>
              </div>
            </div>

            {activeChartData.length < 2 ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 text-xs text-emerald-900">
                {t(
                  'markets_variety_chart_single_point',
                  'Only {count} observation recorded for this timeframe so far. Trend lines plot automatically once 2+ dates are recorded.'
                ).replace('{count}', String(activeChartData.length))}
              </div>
            ) : (
              <div className="w-full min-w-0" data-testid="variety-historical-chart">
                <ResponsiveContainer width="100%" height={270}>
                  <LineChart data={activeChartData} margin={{ top: 10, right: 12, left: 0, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="date_label" tick={{ fontSize: 11 }} minTickGap={20} />
                    <YAxis
                      width={48}
                      tick={{ fontSize: 11 }}
                      tickFormatter={formatCompactInr}
                      domain={[
                        (min) => Math.max(0, Math.floor(min * 0.92)),
                        (max) => Math.ceil(max * 1.05),
                      ]}
                    />
                    <Tooltip
                      formatter={(val, name) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}/${unitLabel}`, name]}
                      labelFormatter={(_, payload) => {
                        const row = payload?.[0]?.payload
                        if (!row) return ''
                        return `${row.display_date || row.date || row.date_label}${row.observations ? ` · ${row.observations} obs` : ''}`
                      }}
                      contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Line
                      type="monotone"
                      dataKey="min_price_inr"
                      name={t('markets_col_min_rate', 'Min Rate')}
                      stroke="#94a3b8"
                      strokeWidth={1.6}
                      dot={activeChartData.length <= 45 ? { r: 2 } : false}
                    />
                    <Line
                      type="monotone"
                      dataKey="modal_price_inr"
                      name={t('markets_col_modal_price', 'Modal Price')}
                      stroke="#059669"
                      strokeWidth={2.5}
                      dot={activeChartData.length <= 45 ? { r: 3, fill: '#059669' } : false}
                    />
                    <Line
                      type="monotone"
                      dataKey="max_price_inr"
                      name={t('markets_col_max_rate', 'Max Rate')}
                      stroke="#2563eb"
                      strokeWidth={1.6}
                      dot={activeChartData.length <= 45 ? { r: 2 } : false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* 2. FORECAST & ADVISORY SECTION (DIRECTLY BELOW CHART) */}
          <div className="space-y-4" data-testid="variety-forecast-advisory-section">
            {priceForecast?.available ? (
              <PriceForecastCard
                priceForecast={priceForecast}
                unitLabel={unitLabel}
                isStale={Boolean(data?.is_stale ?? priceForecast?.is_stale)}
                latestRateDate={data?.latest_rate_date || latestRates?.display_date || latestRates?.arrival_date}
                staleWarning={data?.stale_warning || priceForecast?.stale_warning}
              />
            ) : (
              <div className="space-y-3">
                {Boolean(data?.is_stale) && (
                  <div
                    data-testid="stale-mandi-warning"
                    className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 flex items-start gap-2.5 text-amber-950"
                  >
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                    <div className="text-xs space-y-0.5">
                      <span className="inline-block font-bold px-2 py-0.5 rounded-full bg-amber-200/80 text-amber-950 text-[11px]">
                        Stale Mandi Data
                        {(data?.latest_rate_date || latestRates?.display_date || latestRates?.arrival_date)
                          ? ` — last updated ${data?.latest_rate_date || latestRates?.display_date || latestRates?.arrival_date}`
                          : ''}
                      </span>
                      {data?.stale_warning && (
                        <p className="text-[11px] text-amber-800">{data.stale_warning}</p>
                      )}
                    </div>
                  </div>
                )}
                <div className="rounded-2xl border border-purple-200 bg-purple-50/50 p-4 space-y-1">
                  <h4 className="font-bold text-gray-900 text-sm sm:text-base flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-purple-600 shrink-0" />
                    <span>{t('markets_forecast_card_title', '15–30 Day Price Forecast & Seasonal Insight')}</span>
                  </h4>
                  <p className="text-xs text-gray-600">
                    {t(
                      'markets_forecast_building_notice_crop',
                      'Seasonal insights and sell-vs-hold guidance below are derived from {mandi} historical records and seasonal profile for {commodity} ({variety}).'
                    )
                      .replace('{mandi}', displayMarket)
                      .replace('{commodity}', resolvedCropLabel)
                      .replace('{variety}', displayVariety)}
                  </p>
                </div>
              </div>
            )}

            {/* Advice & Suggestion Subsection */}
            {advice && (
              <div
                data-testid="advice-suggestion-panel"
                className="rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50/80 via-white to-teal-50/60 p-4 sm:p-5 shadow-sm space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-emerald-100">
                  <div className="flex items-center gap-2">
                    <Lightbulb className="w-4 h-4 text-emerald-700 shrink-0" />
                    <h4 className="font-bold text-gray-900 text-sm sm:text-base">
                      {t('markets_advice_suggestion_title', 'Advice & Suggestion')}
                    </h4>
                  </div>
                  <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${recBadgeClass}`}>
                    {advice.action_label}
                  </span>
                </div>

                <p className="text-xs sm:text-sm text-gray-800 leading-relaxed">{advice.summary}</p>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                  <div className="bg-white rounded-xl border border-emerald-100 p-3 space-y-1">
                    <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide block">
                      {t('markets_peak_selling_months', 'Peak Selling Months')}
                    </span>
                    <p className="font-bold text-gray-900">
                      {peakMonths.length > 0 ? peakMonths.join(', ') : '—'}
                    </p>
                  </div>
                  <div className="bg-white rounded-xl border border-amber-100 p-3 space-y-1">
                    <span className="text-[11px] font-bold text-amber-800 uppercase tracking-wide block">
                      {t('markets_off_peak_months', 'Off-Peak Months')}
                    </span>
                    <p className="font-bold text-gray-900">
                      {offPeakMonths.length > 0 ? offPeakMonths.join(', ') : '—'}
                    </p>
                  </div>
                  <div className="bg-white rounded-xl border border-purple-100 p-3 space-y-1">
                    <span className="text-[11px] font-bold text-purple-800 uppercase tracking-wide block">
                      {t('markets_current_price_percentile', 'Current Price Percentile')}
                    </span>
                    <p className="font-bold text-purple-900" data-testid="advice-percentile-value">
                      {(() => {
                        const pct = priceForecast?.historical_percentile ?? advice.current_price_percentile
                        if (pct == null || !Number.isFinite(Number(pct))) return '—'
                        const ordinal =
                          advice.current_price_percentile_ordinal ||
                          priceForecast?.hold_sell_advisory?.historical_percentile_ordinal ||
                          formatOrdinal(pct)
                        return `${ordinal} %ile`
                      })()}
                    </p>
                  </div>
                </div>

                {Array.isArray(advice.bullets) && advice.bullets.length > 0 && (
                  <ul className="space-y-1 text-xs text-gray-600 list-disc pl-4">
                    {advice.bullets.map((b, idx) => (
                      <li key={idx}>{b}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {/* 3. PRICE HISTORY TABLE (DIRECTLY BELOW FORECAST & ADVICE) */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
                  <Clock className="w-4 h-4 text-purple-600 shrink-0" />
                  <span>{t('markets_past_15_30d_history_title', 'Past 15 and 30 Days Price History')}</span>
                </h3>
                <p className="text-xs text-gray-500">
                  {resolvedCropLabel} ({displayVariety}) @ {displayMarket} (₹/{unitLabel})
                </p>
              </div>

              <div className="flex items-center gap-1 bg-emerald-50 border border-emerald-200 p-0.5 rounded-lg text-xs self-start sm:self-auto shrink-0">
                <button
                  type="button"
                  data-testid="history-toggle-15d"
                  onClick={() => setHistoryDays(15)}
                  className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                    historyDays === 15 ? 'bg-emerald-700 text-white shadow-xs' : 'text-emerald-800 hover:bg-emerald-100'
                  }`}
                >
                  {t('markets_15_days', '15 Days')}
                </button>
                <button
                  type="button"
                  data-testid="history-toggle-30d"
                  onClick={() => setHistoryDays(30)}
                  className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                    historyDays === 30 ? 'bg-emerald-700 text-white shadow-xs' : 'text-emerald-800 hover:bg-emerald-100'
                  }`}
                >
                  {t('markets_30_days', '30 Days')}
                </button>
              </div>
            </div>

            {historyRows.length === 0 ? (
              <div className="py-6 text-center text-xs text-gray-500">
                {t('markets_no_daily_history_rows', 'No recent daily price rows recorded for this mandi and variety.')}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs sm:text-sm" data-testid="variety-price-history-table">
                  <thead>
                    <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                      <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_date', 'Date')}</th>
                      <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                      <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                      <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_max_rate', 'Max Rate')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {historyRows.map((row, idx) => (
                      <tr key={row.date || idx} className="hover:bg-gray-50">
                        <td className="py-2.5 px-3 font-medium text-gray-700">
                          {row.display_date || row.date}
                          {idx === 0 && (
                            <span className="text-emerald-600 text-xs font-bold ml-1.5">
                              ({t('markets_latest', 'Latest')})
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-600">
                          {CURRENCY}{Number(row.min_price_inr).toLocaleString('en-IN')}
                        </td>
                        <td className="py-2.5 px-3 text-right font-bold text-emerald-700">
                          {CURRENCY}{Number(row.modal_price_inr).toLocaleString('en-IN')}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-600">
                          {CURRENCY}{Number(row.max_price_inr).toLocaleString('en-IN')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
