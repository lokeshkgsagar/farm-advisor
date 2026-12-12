import React, { useMemo } from 'react'
import { AlertTriangle, Calendar, ShieldCheck, Sparkles, TrendingDown, TrendingUp, Minus } from 'lucide-react'
import { useI18n } from '../context/I18nContext'
import { formatOrdinal } from '../utils/formatters'

const CURRENCY = '₹'

function formatInr(val) {
  const n = Number(val)
  if (!Number.isFinite(n)) return '—'
  return `${CURRENCY}${Math.round(n).toLocaleString('en-IN')}`
}

function formatPct(val) {
  const n = Number(val)
  if (!Number.isFinite(n)) return '0.0%'
  const sign = n > 0 ? '+' : ''
  return `${sign}${n.toFixed(1)}%`
}

export default function PriceForecastCard({
  priceForecast = null,
  unitLabel = 'quintal',
  isStale = null,
  latestRateDate = null,
  staleWarning = null,
}) {
  const { t, getMonthLabel } = useI18n()

  const horizons = useMemo(() => {
    if (!priceForecast || !priceForecast.available) return []
    return [
      {
        key: '15d',
        title: t('markets_forecast_15d', '15-Day Forecast'),
        data: priceForecast.forecast_15d,
      },
      {
        key: '30d',
        title: t('markets_forecast_30d', '30-Day Forecast'),
        data: priceForecast.forecast_30d,
      },
      {
        key: '90d',
        title: t('markets_forecast_90d', '90-Day Outlook'),
        data: priceForecast.forecast_90d,
      },
    ].filter((item) => item.data && item.data.predicted_modal_inr != null)
  }, [priceForecast, t])

  const peakMonths = useMemo(() => {
    const raw = Array.isArray(priceForecast?.seasonal_peak_months) ? priceForecast.seasonal_peak_months : []
    return raw.map((m) => (typeof m === 'string' ? getMonthLabel(m) : getMonthLabel(m?.month_name || '')))
  }, [priceForecast?.seasonal_peak_months, getMonthLabel])

  const troughMonths = useMemo(() => {
    const raw = Array.isArray(priceForecast?.seasonal_trough_months) ? priceForecast.seasonal_trough_months : []
    return raw.map((m) => (typeof m === 'string' ? getMonthLabel(m) : getMonthLabel(m?.month_name || '')))
  }, [priceForecast?.seasonal_trough_months, getMonthLabel])

  if (!priceForecast || !priceForecast.available || horizons.length === 0) {
    return null
  }

  const f30 = priceForecast.forecast_30d || priceForecast.forecast_15d
  const mapePct = Number(f30?.model_mape_pct)
  const confidencePct = Number.isFinite(mapePct)
    ? Math.max(0, Math.min(99.9, Number((100 - mapePct).toFixed(1))))
    : Number(f30?.confidence_pct || 0)

  const percentile = Number(priceForecast.historical_percentile)
  const hasPercentile = Number.isFinite(percentile)
  const advisory = priceForecast.hold_sell_advisory || null
  const percentileOrdinal = hasPercentile
    ? advisory?.historical_percentile_ordinal ||
      advisory?.current_price_percentile_ordinal ||
      formatOrdinal(percentile)
    : '—'
  const effectiveIsStale = Boolean(isStale ?? priceForecast.is_stale)
  const effectiveLatestDate =
    latestRateDate || priceForecast.latest_rate_date || priceForecast.anchor_date || ''
  const effectiveStaleWarning = staleWarning || priceForecast.stale_warning || ''
  const action = advisory?.action || 'stagger_sell'
  const actionBadgeClass =
    action === 'sell'
      ? 'bg-emerald-600 text-white'
      : action === 'hold'
      ? 'bg-amber-600 text-white'
      : 'bg-indigo-600 text-white'

  return (
    <div
      data-testid="price-forecast-card"
      className="rounded-2xl border border-purple-200 bg-gradient-to-br from-purple-50/70 via-white to-indigo-50/60 p-3.5 sm:p-5 shadow-sm space-y-4"
    >
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2.5 border-b border-purple-100">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="font-bold text-gray-900 text-sm sm:text-base flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-purple-600 shrink-0" />
              <span>{t('markets_forecast_card_title', '15–30 Day Price Forecast & Seasonal Insight')}</span>
            </h4>
            {priceForecast.months_trained > 0 && (
              <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-200">
                {priceForecast.months_trained}m ({priceForecast.trained_window || '2021–2026'})
              </span>
            )}
          </div>
          <p className="text-xs text-gray-500">
            {t(
              'markets_forecast_card_subtitle',
              'Anchored on live modal rate {price}/{unit} using walk-forward Ridge + seasonal decomposition.'
            )
              .replace('{price}', formatInr(priceForecast.anchor_modal_inr))
              .replace('{unit}', unitLabel)}
          </p>
        </div>

        <div className="flex items-center gap-1.5 self-start sm:self-auto shrink-0 bg-white border border-purple-200 px-2.5 py-1 rounded-full text-xs font-semibold text-purple-900">
          <ShieldCheck className="w-3.5 h-3.5 text-purple-600" />
          <span>
            {t('markets_model_confidence', 'Confidence')}: {confidencePct.toFixed(1)}%
          </span>
          {Number.isFinite(mapePct) && (
            <span className="text-[10px] text-gray-500 font-normal">
              (MAPE {mapePct.toFixed(1)}%)
            </span>
          )}
        </div>
      </div>

      {/* Stale Mandi Data Warning */}
      {effectiveIsStale && (
        <div
          data-testid="stale-mandi-warning"
          className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 flex items-start gap-2.5 text-amber-950"
        >
          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-0.5 text-xs">
            <div className="inline-flex flex-wrap items-center gap-1.5 font-bold text-amber-900">
              <span className="px-2 py-0.5 rounded-full bg-amber-200/80 text-amber-950 text-[11px]">
                Stale Mandi Data{effectiveLatestDate ? ` — last updated ${effectiveLatestDate}` : ''}
              </span>
            </div>
            {effectiveStaleWarning && (
              <p className="text-[11px] text-amber-800 leading-relaxed">{effectiveStaleWarning}</p>
            )}
          </div>
        </div>
      )}

      {/* Horizon Cards (15D, 30D, 90D) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {horizons.map(({ key, title, data }) => {
          const chg = Number(data.expected_change_pct || 0)
          const isUp = chg > 0.2
          const isDown = chg < -0.2
          const moveColor = isUp ? 'text-emerald-700' : isDown ? 'text-red-600' : 'text-gray-600'
          const MoveIcon = isUp ? TrendingUp : isDown ? TrendingDown : Minus
          const horizonSub =
            data.horizon_label || (data.target_month ? getMonthLabel(data.target_month) : data.target_date)
          return (
            <div
              key={key}
              data-testid={`forecast-horizon-${key}`}
              className="bg-white rounded-xl border border-purple-100 p-3 space-y-1.5"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] font-semibold text-gray-500 uppercase tracking-wide">
                <span>{title}</span>
                <span className="truncate">{horizonSub}</span>
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-lg sm:text-xl font-extrabold text-gray-900">
                  {formatInr(data.predicted_modal_inr)}
                  <span className="text-[11px] font-normal text-gray-500 ml-1">/{unitLabel}</span>
                </p>
                <span className={`inline-flex items-center gap-0.5 text-xs font-bold ${moveColor}`}>
                  <MoveIcon className="w-3.5 h-3.5" />
                  {formatPct(chg)}
                </span>
              </div>
              <p className="text-[11px] text-gray-500">
                {t('markets_predicted_band', 'Expected band')}:{' '}
                <strong className="text-gray-700">
                  {formatInr(data.low_inr)} – {formatInr(data.high_inr)}
                </strong>
              </p>
            </div>
          )
        })}
      </div>

      {/* Seasonal Peak Months & Historical Percentile */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="bg-white rounded-xl border border-purple-100 p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-bold text-gray-800">
            <Calendar className="w-3.5 h-3.5 text-purple-600" />
            <span>{t('markets_best_selling_months', 'Best Historical Selling Months')}</span>
          </div>
          {peakMonths.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              {peakMonths.map((m, i) => (
                <span
                  key={`${m}-${i}`}
                  className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200"
                >
                  {m}
                </span>
              ))}
              {troughMonths.length > 0 && (
                <span className="text-[11px] text-gray-500 ml-1">
                  ({t('markets_trough_months_short', 'Low')}: {troughMonths.join(', ')})
                </span>
              )}
            </div>
          ) : (
            <p className="text-xs text-gray-500">—</p>
          )}
        </div>

        <div className="bg-white rounded-xl border border-purple-100 p-3 space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-gray-800">
            <span>{t('markets_historical_percentile', '6-Year Price Percentile')}</span>
            <span className="text-purple-700" data-testid="forecast-percentile-kpi">
              {hasPercentile ? `${percentileOrdinal} %ile` : '—'}
            </span>
          </div>
          {hasPercentile && (
            <div className="w-full h-2 bg-gray-100 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-amber-500 via-purple-500 to-emerald-500 rounded-full transition-all"
                style={{ width: `${Math.max(4, Math.min(100, percentile))}%` }}
              />
            </div>
          )}
        </div>
      </div>

      {/* Hold vs. Sell Advisory */}
      {advisory && (
        <div className="bg-white rounded-xl border border-purple-200/80 p-3 space-y-1.5" data-testid="hold-sell-advisory-card">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${actionBadgeClass}`}>
              {advisory.action_label}
            </span>
            <span className="text-xs font-semibold text-gray-800">
              {t('markets_hold_sell_advisory', 'Hold vs. Sell Advisory')}
            </span>
            {hasPercentile && (
              <span className="text-[11px] font-bold text-purple-700 bg-purple-50 border border-purple-200 px-2 py-0.5 rounded-full ml-auto">
                {percentileOrdinal} percentile
              </span>
            )}
          </div>
          <p className="text-xs text-gray-700 leading-relaxed">{advisory.rationale}</p>
        </div>
      )}
    </div>
  )
}
