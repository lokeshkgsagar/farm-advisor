import React, { useMemo } from 'react'
import { Calendar, Sparkles } from 'lucide-react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Area,
  ComposedChart,
} from 'recharts'
import { useI18n } from '../context/I18nContext'

const CURRENCY = '₹'
const TWELVE_MONTH_TICKS = ['Jan', 'Mar', 'May', 'Jul', 'Sep', 'Nov']

export function formatCompactInr(val) {
  const n = Number(val)
  if (!Number.isFinite(n)) return ''
  if (n >= 10000) {
    const k = (n / 1000).toFixed(1).replace(/\.0$/, '')
    return `${CURRENCY}${k}k`
  }
  return `${CURRENCY}${Math.round(n)}`
}

export default function SeasonalPriceChart({
  chartView,
  onChartViewChange,
  monthlyPattern = [],
  sixYearSeasonal = [],
  peakMonths = [],
  dropMonths = [],
  sellingAdvisory = null,
  dataSource = 'APMC Historical Dataset',
  hasLiveSync = false,
}) {
  const { t, getMonthLabel } = useI18n()

  const normalizedSixYear = useMemo(
    () =>
      (sixYearSeasonal || []).map((pt) => ({
        ...pt,
        avg_price: pt.avg_price ?? pt.modal_price_inr ?? 0,
      })),
    [sixYearSeasonal]
  )

  const { sixYearTicks, labelToPoint } = useMemo(() => {
    const byYear = new Map()
    const ptMap = new Map()
    for (const pt of normalizedSixYear) {
      ptMap.set(pt.label, pt)
      if (!byYear.has(pt.year) || pt.month === 1) {
        byYear.set(pt.year, pt.label)
      }
    }
    return {
      sixYearTicks: Array.from(byYear.values()),
      labelToPoint: ptMap,
    }
  }, [normalizedSixYear])

  const formatYearTick = (lbl) => {
    const pt = labelToPoint.get(lbl)
    if (pt?.year) return String(pt.year)
    const match = String(lbl || '').match(/(\d{2})$/)
    return match ? `20${match[1]}` : String(lbl || '')
  }

  const formatTooltipDate = (lbl) => {
    const pt = labelToPoint.get(lbl)
    if (pt) {
      return `${getMonthLabel(pt.month_name)} ${pt.year}`
    }
    const parts = String(lbl || '').split(' ')
    if (parts.length >= 2) {
      return `${getMonthLabel(parts[0])} ${parts.slice(1).join(' ')}`
    }
    return getMonthLabel(lbl)
  }

  const isLive = Boolean(hasLiveSync || dataSource === 'Live Agmarknet Synced')
  const badgeLabel = dataSource || (isLive ? 'Live Agmarknet Synced' : 'APMC Historical Dataset')

  return (
    <div className="bg-white rounded-2xl border border-gray-200 px-2.5 py-4 sm:px-6 sm:py-5 shadow-sm space-y-4 w-full min-w-0">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
              <Calendar className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>{t('markets_seasonal_chart_title', '5-to-6 Year Seasonal Price History (2021 – 2026)')}</span>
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
            {t('markets_seasonal_chart_subtitle', 'Agmarknet monthly modal prices. Notice predictable seasonal peak and post-harvest glut drop months.')}
          </p>
        </div>

        <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl self-start sm:self-auto text-xs shrink-0">
          <button
            type="button"
            onClick={() => onChartViewChange('seasonal_pattern')}
            className={`px-2.5 py-1 rounded-lg transition-colors ${
              chartView === 'seasonal_pattern' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
            }`}
          >
            {t('markets_12m_curve', '12-Month Curve')}
          </button>
          <button
            type="button"
            onClick={() => onChartViewChange('six_year_trend')}
            className={`px-2.5 py-1 rounded-lg transition-colors ${
              chartView === 'six_year_trend' ? 'bg-white shadow-sm font-bold text-emerald-800' : 'text-gray-600'
            }`}
          >
            {t('markets_6y_trend', 'Full 6-Year Trend')}
          </button>
        </div>
      </div>

      {/* Recharts Chart Component */}
      <div className="w-full min-w-0">
        <ResponsiveContainer width="100%" height={250}>
          {chartView === 'seasonal_pattern' ? (
            <ComposedChart data={monthlyPattern} margin={{ top: 10, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis
                dataKey="month"
                ticks={TWELVE_MONTH_TICKS}
                interval={0}
                tick={{ fontSize: 11 }}
                tickFormatter={(m) => getMonthLabel(m)}
              />
              <YAxis
                width={42}
                tick={{ fontSize: 11 }}
                tickFormatter={formatCompactInr}
                domain={[(min) => Math.floor(min * 0.96), (max) => Math.ceil(max * 1.04)]}
              />
              <Tooltip
                formatter={(val) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}`, t('markets_6y_avg_modal', '6-Year Average Modal')]}
                labelFormatter={(label) => `${t('markets_month_label', 'Month')}: ${getMonthLabel(label)}`}
                contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
              />
              <Area type="monotone" dataKey="six_year_avg" fill="#dcfce7" stroke="#16a34a" strokeWidth={2} />
              <Line type="monotone" dataKey="six_year_avg" stroke="#15803d" strokeWidth={3} dot={{ r: 3.5, fill: '#15803d' }} />
            </ComposedChart>
          ) : (
            <LineChart data={normalizedSixYear} margin={{ top: 10, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis
                dataKey="label"
                ticks={sixYearTicks}
                interval={0}
                tick={{ fontSize: 11 }}
                tickFormatter={formatYearTick}
              />
              <YAxis
                width={42}
                tick={{ fontSize: 11 }}
                tickFormatter={formatCompactInr}
                domain={[(min) => Math.floor(min * 0.96), (max) => Math.ceil(max * 1.04)]}
              />
              <Tooltip
                formatter={(val, name, item) => [
                  `${CURRENCY}${Number(val).toLocaleString('en-IN')}`,
                  item?.payload?.is_peak
                    ? t('markets_peak_price_month', '🌟 Peak Price Month')
                    : item?.payload?.is_drop
                    ? t('markets_harvest_drop_month', '🔻 Harvest Drop Month')
                    : t('markets_modal_price_label', 'Modal Price'),
                ]}
                labelFormatter={(l) => `${t('markets_date_label', 'Date')}: ${formatTooltipDate(l)}`}
                contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
              />
              <Line type="monotone" dataKey="avg_price" stroke="#059669" strokeWidth={2.5} dot={false} />
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Seasonal Insight Pill */}
      <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
        <span className="font-semibold text-gray-700">{t('markets_seasonal_peak_months', 'Seasonal Peak Months:')}</span>
        {peakMonths?.map((m) => (
          <span key={m} className="bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded-full font-bold">
            ▲ {getMonthLabel(m)} ({t('markets_sell_window', 'Sell Window')})
          </span>
        ))}
        <span className="font-semibold text-gray-700 sm:ml-2">{t('markets_seasonal_drop_months', 'Seasonal Drop Months:')}</span>
        {dropMonths?.map((m) => (
          <span key={m} className="bg-red-100 text-red-700 px-2 py-0.5 rounded-full font-medium">
            ▼ {getMonthLabel(m)} ({t('markets_harvest_glut', 'Harvest Glut')})
          </span>
        ))}
      </div>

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
