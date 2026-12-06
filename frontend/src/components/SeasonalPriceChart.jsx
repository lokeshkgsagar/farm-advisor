import React, { useMemo } from 'react'
import { Building2, Calendar, Info, Sparkles } from 'lucide-react'
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from 'recharts'
import { useI18n } from '../context/I18nContext'

const CURRENCY = '₹'

export function formatCompactInr(val) {
  const n = Number(val)
  if (!Number.isFinite(n)) return ''
  if (n >= 10000) {
    const k = (n / 1000).toFixed(1).replace(/\.0$/, '')
    return `${CURRENCY}${k}k`
  }
  return `${CURRENCY}${Math.round(n)}`
}

function shortMandiLabel(name) {
  if (!name) return ''
  return String(name)
    .replace(/\s+APMC$/i, '')
    .replace(/\s+Regulated Market$/i, '')
    .replace(/\s+Market$/i, '')
    .slice(0, 16)
}

export default function SeasonalPriceChart({
  chartView = 'apmc_comparison',
  onChartViewChange,
  stateName = 'Karnataka',
  unitLabel = 'quintal',
  crossMandiComparison = [],
  recordedHistory = [],
  recordedDatesCount = 0,
  firstRecordedDate = null,
  latestRecordedDate = null,
  trackingNotice = null,
  sellingAdvisory = null,
  dataSource = 'Awaiting Agmarknet Sync',
  hasLiveSync = false,
}) {
  const { t } = useI18n()

  const mandiChartData = useMemo(
    () =>
      (crossMandiComparison || []).map((m) => ({
        ...m,
        short_market: shortMandiLabel(m.market_name),
      })),
    [crossMandiComparison]
  )

  const historyChartData = useMemo(
    () =>
      (recordedHistory || []).map((pt) => ({
        ...pt,
        date_label: pt.label || pt.display_date || pt.date,
        modal_price_inr: Number(pt.modal_price_inr ?? pt.avg_price ?? 0),
        min_price_inr: Number(pt.min_price_inr ?? pt.modal_price_inr ?? 0),
        max_price_inr: Number(pt.max_price_inr ?? pt.modal_price_inr ?? 0),
      })),
    [recordedHistory]
  )

  const isLive = Boolean(hasLiveSync || dataSource === 'Live Agmarknet Synced')
  const badgeLabel = dataSource || (isLive ? 'Live Agmarknet Synced' : 'Awaiting Agmarknet Sync')
  const effectiveFirstDate = firstRecordedDate || historyChartData[0]?.date || latestRecordedDate
  const effectiveTrackingNotice =
    trackingNotice ||
    (effectiveFirstDate
      ? `Live Agmarknet tracking active since ${effectiveFirstDate} — daily mandi prices are recorded automatically`
      : 'Live Agmarknet tracking is ready — daily mandi prices are recorded automatically once synced.')

  const isMandiView = chartView !== 'recorded_history'

  return (
    <div className="bg-white rounded-2xl border border-gray-200 px-2.5 py-4 sm:px-6 sm:py-5 shadow-sm space-y-4 w-full min-w-0">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
              {isMandiView ? (
                <Building2 className="w-4 h-4 text-emerald-600 shrink-0" />
              ) : (
                <Calendar className="w-4 h-4 text-emerald-600 shrink-0" />
              )}
              <span>
                {isMandiView
                  ? t('markets_apmc_comparison_title', 'Across {state} APMCs (Live Real Rates)').replace('{state}', stateName)
                  : t('markets_recorded_history_title', 'Recorded Price History (Real Synced Data)')}
              </span>
            </h3>
            <span
              data-testid="market-data-source-badge"
              className={`inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-0.5 rounded-full border shrink-0 ${
                isLive
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : 'bg-slate-100 text-slate-700 border-slate-200'
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${isLive ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
              {badgeLabel}
            </span>
          </div>
          <p className="text-xs text-gray-500">
            {isMandiView
              ? latestRecordedDate
                ? t('markets_apmc_comparison_subtitle_date', 'Actual min, modal, and max rates across reporting {state} mandis on {date} (₹/{unit}).')
                    .replace('{state}', stateName)
                    .replace('{date}', latestRecordedDate)
                    .replace('{unit}', unitLabel)
                : t('markets_apmc_comparison_subtitle', 'Actual min, modal, and max rates across reporting {state} mandis from data.gov.in.')
                    .replace('{state}', stateName)
              : t('markets_recorded_history_subtitle', 'Verified mandi dates recorded in PostgreSQL from Agmarknet live sync & official CSV.')}
          </p>
        </div>

        <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl self-start sm:self-auto text-xs shrink-0">
          <button
            type="button"
            onClick={() => onChartViewChange && onChartViewChange('apmc_comparison')}
            className={`px-2.5 py-1 rounded-lg transition-colors ${
              isMandiView ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
            }`}
          >
            {t('markets_view_across_apmcs', 'Across APMCs')}
          </button>
          <button
            type="button"
            onClick={() => onChartViewChange && onChartViewChange('recorded_history')}
            className={`px-2.5 py-1 rounded-lg transition-colors ${
              !isMandiView ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
            }`}
          >
            {t('markets_view_recorded_history', 'Recorded History')}
          </button>
        </div>
      </div>

      {/* View 1: Across Karnataka APMCs (Live Real Rates) */}
      {isMandiView ? (
        mandiChartData.length === 0 ? (
          <div className="rounded-xl border border-dashed border-gray-200 bg-gray-50 p-6 text-center space-y-2">
            <Info className="w-6 h-6 text-gray-400 mx-auto" />
            <p className="text-sm font-semibold text-gray-700">
              {t('markets_no_mandi_records', 'No live APMC rates recorded yet for this crop in {state}.').replace('{state}', stateName)}
            </p>
            <p className="text-xs text-gray-500">
              {effectiveTrackingNotice}
            </p>
          </div>
        ) : (
          <div className="w-full min-w-0">
            <ResponsiveContainer width="100%" height={265}>
              <BarChart data={mandiChartData} margin={{ top: 10, right: 12, left: 0, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                <XAxis
                  dataKey="short_market"
                  interval={0}
                  tick={{ fontSize: 11 }}
                  angle={mandiChartData.length > 5 ? -18 : 0}
                  textAnchor={mandiChartData.length > 5 ? 'end' : 'middle'}
                  height={mandiChartData.length > 5 ? 46 : 28}
                />
                <YAxis
                  width={46}
                  tick={{ fontSize: 11 }}
                  tickFormatter={formatCompactInr}
                  domain={[(min) => Math.max(0, Math.floor(min * 0.9)), (max) => Math.ceil(max * 1.06)]}
                />
                <Tooltip
                  formatter={(val, name) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}/${unitLabel}`, name]}
                  labelFormatter={(_, payload) => {
                    const row = payload?.[0]?.payload
                    if (!row) return ''
                    return `${row.market_name} (${row.district}) · ${row.arrival_date}`
                  }}
                  contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Bar dataKey="min_price" name={t('markets_col_min_rate', 'Min Rate')} fill="#94a3b8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="modal_price" name={t('markets_col_modal_price', 'Modal Price')} fill="#059669" radius={[4, 4, 0, 0]} />
                <Bar dataKey="max_price" name={t('markets_col_max_rate', 'Max Rate')} fill="#2563eb" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )
      ) : (
        /* View 2: Recorded Price History (Real Synced Data) */
        recordedDatesCount < 2 || historyChartData.length < 2 ? (
          <div
            data-testid="recorded-history-insufficient-notice"
            className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5 space-y-3"
          >
            <div className="flex items-start gap-3">
              <Calendar className="w-5 h-5 text-emerald-700 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <p className="text-sm font-semibold text-emerald-950">
                  {effectiveTrackingNotice}
                </p>
                <p className="text-xs text-emerald-800/80">
                  {t(
                    'markets_recorded_history_building',
                    'Multi-day trend charts will plot automatically as each daily Agmarknet sync or official agmarknet.gov.in CSV import adds verified dates.'
                  )}
                </p>
              </div>
            </div>

            {historyChartData.length === 1 && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-emerald-200/70 text-xs">
                <div className="bg-white rounded-lg p-2.5 border border-emerald-100">
                  <span className="text-gray-500 block">{t('markets_col_date', 'Date')}</span>
                  <span className="font-bold text-gray-900">{historyChartData[0].display_date || historyChartData[0].date}</span>
                </div>
                <div className="bg-white rounded-lg p-2.5 border border-emerald-100">
                  <span className="text-gray-500 block">{t('markets_col_min_rate', 'Min Rate')}</span>
                  <span className="font-bold text-gray-900">{CURRENCY}{historyChartData[0].min_price_inr.toLocaleString('en-IN')}</span>
                </div>
                <div className="bg-white rounded-lg p-2.5 border border-emerald-100">
                  <span className="text-gray-500 block">{t('markets_col_modal_price', 'Modal Price')}</span>
                  <span className="font-bold text-emerald-700">{CURRENCY}{historyChartData[0].modal_price_inr.toLocaleString('en-IN')}</span>
                </div>
                <div className="bg-white rounded-lg p-2.5 border border-emerald-100">
                  <span className="text-gray-500 block">{t('markets_col_max_rate', 'Max Rate')}</span>
                  <span className="font-bold text-gray-900">{CURRENCY}{historyChartData[0].max_price_inr.toLocaleString('en-IN')}</span>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="w-full min-w-0">
            <ResponsiveContainer width="100%" height={265}>
              <LineChart data={historyChartData} margin={{ top: 10, right: 12, left: 0, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                <XAxis dataKey="date_label" tick={{ fontSize: 11 }} />
                <YAxis
                  width={46}
                  tick={{ fontSize: 11 }}
                  tickFormatter={formatCompactInr}
                  domain={[(min) => Math.max(0, Math.floor(min * 0.94)), (max) => Math.ceil(max * 1.05)]}
                />
                <Tooltip
                  formatter={(val, name) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}/${unitLabel}`, name]}
                  labelFormatter={(_, payload) => {
                    const row = payload?.[0]?.payload
                    if (!row) return ''
                    return `${row.display_date || row.date} · ${row.market_count || 1} APMC(s) · ${row.source}`
                  }}
                  contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Line
                  type="monotone"
                  dataKey="min_price_inr"
                  name={t('markets_col_min_rate', 'Min Rate')}
                  stroke="#94a3b8"
                  strokeWidth={1.8}
                  dot={{ r: 2.5 }}
                />
                <Line
                  type="monotone"
                  dataKey="modal_price_inr"
                  name={t('markets_col_modal_price', 'Modal Price')}
                  stroke="#059669"
                  strokeWidth={2.5}
                  dot={{ r: 3.5, fill: '#059669' }}
                />
                <Line
                  type="monotone"
                  dataKey="max_price_inr"
                  name={t('markets_col_max_rate', 'Max Rate')}
                  stroke="#2563eb"
                  strokeWidth={1.8}
                  dot={{ r: 2.5 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )
      )}

      {/* Selling Timing Advisory Banner */}
      {sellingAdvisory && (
        <div className="bg-gradient-to-r from-emerald-50 to-teal-50 border border-emerald-200 rounded-xl p-3.5 sm:p-4">
          <div className="flex items-start gap-2.5">
            <Sparkles className="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5" />
            <div className="min-w-0">
              <p className="text-xs font-bold text-emerald-800 uppercase tracking-wide">
                {t('markets_farmer_selling_advisory', 'Farmer Selling Advisory')}: {sellingAdvisory.headline}
              </p>
              <p className="text-xs text-gray-700 mt-2 leading-relaxed">
                {sellingAdvisory.advice}
              </p>
              <div className="mt-2.5 flex flex-wrap gap-3 text-xs text-emerald-900 font-medium">
                <span>📅 {t('markets_best_window', 'Best Window')}: <strong>{sellingAdvisory.best_selling_window}</strong></span>
                <span>🏛️ {t('markets_storage_viability', 'Storage Viability')}: <strong>{sellingAdvisory.storage_feasibility}</strong></span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
