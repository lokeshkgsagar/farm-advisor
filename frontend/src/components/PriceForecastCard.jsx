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

function getModelLabel(modelType) {
  const norm = String(modelType || '').toLowerCase()
  if (norm === 'quantile_gbdt' || norm.includes('quantile')) return 'Quantile ML'
  if (norm === 'ridge_seasonal' || norm.includes('ridge')) return 'Seasonal Ridge'
  return modelType ? String(modelType) : 'Seasonal Ridge'
}

function formatTrainedDate(rawTs) {
  if (!rawTs) return ''
  const dt = new Date(rawTs)
  if (Number.isNaN(dt.getTime())) return ''
  return dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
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
    ].filter((item) => item.data && (item.data.p50 ?? item.data.predicted_modal_inr ?? item.data.forecast_price) != null)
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

  const topModelType = priceForecast.model_type || f30?.model_type || ''
  const topModelLabel = getModelLabel(topModelType)
  const topTrainedDate = formatTrainedDate(priceForecast.trained_at || f30?.trained_at)
  const isQuantileMl = String(topModelType).toLowerCase().includes('quantile')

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
            {isQuantileMl
              ? `Anchored on live modal rate ${formatInr(priceForecast.anchor_modal_inr)}/${unitLabel} using precomputed Quantile ML (P10 / P50 / P90).`
              : t(
                  'markets_forecast_card_subtitle',
                  'Anchored on live modal rate {price}/{unit} using walk-forward Ridge + seasonal decomposition.'
                )
                  .replace('{price}', formatInr(priceForecast.anchor_modal_inr))
                  .replace('{unit}', unitLabel)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 self-start sm:self-auto shrink-0">
          {topModelType && (
            <span
              data-testid="forecast-model-pill"
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold border ${
                isQuantileMl
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-slate-50 text-slate-700 border-slate-200'
              }`}
            >
              <span>{topModelLabel}</span>
              {topTrainedDate && (
                <span className="font-normal opacity-80">· {topTrainedDate}</span>
              )}
            </span>
          )}
          <div className="flex items-center gap-1.5 bg-white border border-purple-200 px-2.5 py-1 rounded-full text-xs font-semibold text-purple-900">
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
          const p50 = data.p50 ?? data.predicted_modal_inr ?? data.forecast_price
          const p10 = data.p10 ?? data.expected_band?.p10 ?? data.low_inr
          const p90 = data.p90 ?? data.expected_band?.p90 ?? data.high_inr
          const cardModelType = data.model_type || priceForecast.model_type
          const cardModelLabel = getModelLabel(cardModelType)
          const cardIsQuantile = String(cardModelType || '').toLowerCase().includes('quantile')
          const cardTrainedDate = formatTrainedDate(data.trained_at || priceForecast.trained_at)
          const n10 = Number(p10)
          const n50 = Number(p50)
          const n90 = Number(p90)
          const hasBand = Number.isFinite(n10) && Number.isFinite(n50) && Number.isFinite(n90) && n90 > n10
          const medianPosPct = hasBand ? Math.max(6, Math.min(94, ((n50 - n10) / (n90 - n10)) * 100)) : 50

          return (
            <div
              key={key}
              data-testid={`forecast-horizon-${key}`}
              className="bg-white rounded-xl border border-purple-100 p-3 space-y-2"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] font-semibold text-gray-500 uppercase tracking-wide">
                <span>{title}</span>
                <span className="truncate">{horizonSub}</span>
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-lg sm:text-xl font-extrabold text-gray-900">
                  {formatInr(p50)}
                  <span className="text-[11px] font-normal text-gray-500 ml-1">/{unitLabel}</span>
                </p>
                <span className={`inline-flex items-center gap-0.5 text-xs font-bold ${moveColor}`}>
                  <MoveIcon className="w-3.5 h-3.5" />
                  {formatPct(chg)}
                </span>
              </div>

              {/* P10 – P90 Price Band with P50 Median marker */}
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-[11px] text-gray-600">
                  <span className="font-semibold text-gray-500">P50 median</span>
                  <span>
                    P10–P90:{' '}
                    <strong className="text-gray-800">
                      {formatInr(p10)} – {formatInr(p90)}
                    </strong>
                  </span>
                </div>
                {hasBand && (
                  <div className="relative h-1.5 bg-purple-100 rounded-full overflow-visible">
                    <div
                      className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-purple-700 border border-white shadow-xs"
                      style={{ left: `${medianPosPct}%` }}
                      title={`P50 median: ${formatInr(p50)}`}
                    />
                  </div>
                )}
              </div>

              {/* Model & trained_at pill */}
              <div className="flex flex-wrap items-center justify-between gap-1 pt-0.5">
                <span
                  className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                    cardIsQuantile
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-slate-50 text-slate-700 border-slate-200'
                  }`}
                >
                  {cardModelLabel}
                </span>
                {cardTrainedDate && (
                  <span className="text-[10px] text-gray-400">
                    Trained {cardTrainedDate}
                  </span>
                )}
              </div>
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
