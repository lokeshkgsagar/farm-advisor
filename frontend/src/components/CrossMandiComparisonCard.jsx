import React, { useEffect, useMemo, useState } from 'react'
import { Building2, ChevronDown, ChevronRight, ChevronUp, LineChart as LineChartIcon, X, TrendingUp, TrendingDown, Minus } from 'lucide-react'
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

const CURRENCY = '₹'

export default function CrossMandiComparisonCard({
  commodityName = '',
  displayCommodityName = '',
  unitLabel = 'quintal',
  stateName = 'Karnataka',
  districtName = null,
  locationName = null,
  lat = null,
  lon = null,
  selectedVariety = null,
  crossMandiComparison = [],
  bestMandi = null,
  highestModalPrice = null,
  currentPrice = null,
  dataSource = null,
  trackingNotice = null,
  onSelectMandi = null,
}) {
  const { t, getMarketName, getDistrictName, getVarietyName, getStateName } = useI18n()
  const [selectedMandi, setSelectedMandi] = useState(null)
  const [mandiDays, setMandiDays] = useState(30)
  const [mandiHistory, setMandiHistory] = useState(null)
  const [mandiLoading, setMandiLoading] = useState(false)
  const [mandiError, setMandiError] = useState(null)

  // Clear active drill-down when user switches commodities
  useEffect(() => {
    setSelectedMandi(null)
    setMandiHistory(null)
    setMandiError(null)
  }, [commodityName])

  // Fetch per-mandi 15D / 30D daily price history whenever a mandi row or toggle changes
  useEffect(() => {
    if (!selectedMandi || !commodityName) return
    let active = true
    setMandiLoading(true)
    setMandiError(null)
    marketApi
      .getMandiHistory(
        commodityName,
        selectedMandi.market_name,
        stateName,
        districtName,
        locationName,
        lat,
        lon,
        mandiDays,
        selectedVariety
      )
      .then((res) => {
        if (!active) return
        setMandiHistory(res.data)
        setMandiLoading(false)
      })
      .catch(() => {
        if (!active) return
        setMandiError(t('markets_mandi_history_failed', 'Unable to load daily history for this mandi right now.'))
        setMandiLoading(false)
      })
    return () => {
      active = false
    }
  }, [selectedMandi, commodityName, stateName, districtName, locationName, lat, lon, mandiDays, selectedVariety, t])

  const drillChartData = useMemo(() => {
    const rows = Array.isArray(mandiHistory?.history) ? mandiHistory.history : []
    return rows.slice(-mandiDays).map((pt) => ({
      ...pt,
      date_label: pt.short_label || pt.arrival_date || pt.date || '',
      min_price_inr: Number(pt.min_price_inr || 0),
      modal_price_inr: Number(pt.modal_price_inr || 0),
      max_price_inr: Number(pt.max_price_inr || 0),
    }))
  }, [mandiHistory, mandiDays])

  const drillTableRows = useMemo(() => [...drillChartData].reverse(), [drillChartData])

  const rowsList = Array.isArray(crossMandiComparison) ? crossMandiComparison : []
  const translateActionLabel = (label) => {
    if (!label) return label
    if (label === 'Favorable to Sell') return t('markets_action_sell_now', label)
    if (label === 'Hold if Storable') return t('markets_action_hold_storable', label)
    if (label === 'Sell Gradually / Watch') return t('markets_action_stagger_sell', label)
    if (label === 'Building Daily Trend') return t('markets_action_hold_wait', label)
    return label
  }

  const mom = mandiHistory?.momentum_15d || {}
  const pct15d = Number(mom.pct_change_15d)
  const hasPct15d = mom.has_data && Number.isFinite(pct15d) && drillChartData.length >= 2
  const signalTone =
    mom.signal === 'sell'
      ? 'bg-emerald-600 text-white'
      : mom.signal === 'hold'
      ? 'bg-amber-600 text-white'
      : 'bg-slate-700 text-white'

  const handleRowClick = (mandiRow) => {
    if (onSelectMandi) {
      onSelectMandi(mandiRow)
      return
    }
    if (selectedMandi && selectedMandi.market_name === mandiRow.market_name) {
      setSelectedMandi(null)
      setMandiHistory(null)
      return
    }
    setSelectedMandi(mandiRow)
  }

  return (
    <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3.5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
        <div>
          <h3 className="font-bold text-gray-800 flex items-center gap-2">
            <Building2 className="w-4 h-4 text-blue-600" />
            <span>{t('markets_cross_mandi_title', 'Cross-Mandi Selling Price Comparison (Today)')}</span>
          </h3>
          <p className="text-xs text-gray-500">
            {t('markets_cross_mandi_subtitle', 'Side-by-side selling prices across regional APMC markets for {commodity} (₹/{unit})')
              .replace('{commodity}', displayCommodityName || commodityName)
              .replace('{unit}', unitLabel)}{' '}
            <span className="text-emerald-700 font-medium">
              ·{' '}
              {onSelectMandi
                ? t('markets_click_mandi_open_hint', 'Click any mandi row to view its varieties, trends & forecast')
                : t('markets_click_mandi_hint', 'Click any mandi row to inspect its 15–30 day daily trend')}
            </span>
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {rowsList.length > 0 && (
            <span className="text-xs bg-emerald-100 text-emerald-800 px-2.5 py-0.5 rounded-full font-semibold">
              {rowsList.length} {t('markets_apmcs_label', 'APMCs')}
            </span>
          )}
          <span className="text-xs bg-blue-100 text-blue-800 px-2.5 py-0.5 rounded-full font-semibold">
            {dataSource === 'Live KRAMA Karnataka APMC'
              ? t('markets_live_krama_badge', dataSource)
              : (dataSource || t('markets_agmarknet_badge', 'Agmarknet'))}
          </span>
        </div>
      </div>

      {rowsList.length === 0 ? (
        <div className="py-6 text-center text-xs text-gray-500">
          {trackingNotice ||
            t('markets_no_mandi_records', 'No live APMC rates recorded yet for this crop in {state}.').replace(
              '{state}',
              getStateName(stateName)
            )}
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
                {rowsList.map((m) => {
                  const isRowOpen = selectedMandi?.market_name === m.market_name
                  return (
                    <tr
                      key={`${m.market_name}-${m.arrival_date}`}
                      data-testid={`mandi-row-${m.market_name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                      onClick={() => handleRowClick(m)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          handleRowClick(m)
                        }
                      }}
                      className={`cursor-pointer transition-colors ${
                        isRowOpen
                          ? 'bg-emerald-100/80 ring-1 ring-inset ring-emerald-300 font-semibold'
                          : m.is_highest
                          ? 'bg-emerald-50/70 hover:bg-emerald-100/60 font-semibold'
                          : 'hover:bg-blue-50/50'
                      }`}
                    >
                      <td className="py-3 px-3">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <LineChartIcon className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                          <span>{getMarketName(m.market_name)}</span>
                          {m.is_highest && (
                            <span className="bg-emerald-600 text-white text-[10px] px-1.5 py-0.5 rounded font-bold">
                              {t('markets_top_rate', 'TOP RATE')}
                            </span>
                          )}
                          {m.variety && (
                            <span className="bg-amber-100 text-amber-800 text-[10px] px-1.5 py-0.5 rounded font-semibold">
                              {getVarietyName(m.variety)}
                            </span>
                          )}
                          {m.is_variety_fallback && selectedVariety && (
                            <span className="bg-gray-100 text-gray-600 text-[10px] px-1.5 py-0.5 rounded">
                              {t('markets_overall_crop_badge', 'Overall')}
                            </span>
                          )}
                          {onSelectMandi ? (
                            <ChevronRight className="w-4 h-4 text-emerald-600 ml-auto shrink-0" />
                          ) : isRowOpen ? (
                            <ChevronUp className="w-3.5 h-3.5 text-emerald-700 ml-auto" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5 text-gray-400 ml-auto" />
                          )}
                        </div>
                      </td>
                      <td className="py-3 px-3 text-gray-500 text-xs">{getDistrictName(m.district)}</td>
                      <td className="py-3 px-3 text-right text-gray-600">
                        {m.min_price != null ? `${CURRENCY}${Number(m.min_price).toLocaleString('en-IN')}` : '—'}
                      </td>
                      <td className="py-3 px-3 text-right text-gray-600">
                        {m.max_price != null ? `${CURRENCY}${Number(m.max_price).toLocaleString('en-IN')}` : '—'}
                      </td>
                      <td className={`py-3 px-3 text-right text-base font-bold ${m.is_highest ? 'text-emerald-700' : 'text-gray-900'}`}>
                        {m.modal_price != null ? `${CURRENCY}${Number(m.modal_price).toLocaleString('en-IN')}` : '—'}
                      </td>
                      <td className="py-3 px-3 text-right text-gray-500 text-xs">{m.arrival_date}</td>
                      <td
                        className={`py-3 px-3 text-right text-xs font-semibold ${
                          m.diff_from_base > 0
                            ? 'text-emerald-600'
                            : m.diff_from_base < 0
                            ? 'text-red-500'
                            : 'text-gray-400'
                        }`}
                      >
                        {m.diff_from_base > 0
                          ? `+${CURRENCY}${m.diff_from_base}`
                          : m.diff_from_base < 0
                          ? `-${CURRENCY}${Math.abs(m.diff_from_base)}`
                          : t('markets_base', 'Avg')}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* Interactive Mandi Drill-Down Panel (for non-page drill-down commodities) */}
          {!onSelectMandi && selectedMandi && (
            <div
              data-testid="mandi-drilldown-panel"
              className="rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50/70 via-white to-blue-50/50 p-3.5 sm:p-4 space-y-3.5 shadow-xs"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-emerald-100">
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="font-bold text-gray-900 text-sm sm:text-base">
                      {getMarketName(selectedMandi.market_name)}
                    </h4>
                    {selectedMandi.district && (
                      <span className="text-xs text-gray-500">({getDistrictName(selectedMandi.district)})</span>
                    )}
                    {(selectedVariety || selectedMandi.variety) && (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200">
                        {mandiHistory?.variety_fallback_used
                          ? `${t('markets_overall_crop_badge', 'Overall')} (${getVarietyName(selectedVariety)} N/A)`
                          : getVarietyName(selectedVariety || selectedMandi.variety)}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-gray-500">
                    {t('markets_mandi_drilldown_subtitle', 'Past {days}-day daily min, modal & max rates for {commodity}')
                      .replace('{days}', String(mandiDays))
                      .replace('{commodity}', displayCommodityName || commodityName)}
                  </p>
                </div>

                <div className="flex items-center gap-2 self-start sm:self-auto shrink-0">
                  <div className="flex items-center gap-0.5 bg-emerald-100/80 border border-emerald-200 p-0.5 rounded-lg text-[11px]">
                    <button
                      type="button"
                      data-testid="mandi-toggle-15d"
                      onClick={() => setMandiDays(15)}
                      className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                        mandiDays === 15 ? 'bg-emerald-700 text-white shadow-xs' : 'text-emerald-800 hover:bg-emerald-200/70'
                      }`}
                    >
                      15D
                    </button>
                    <button
                      type="button"
                      data-testid="mandi-toggle-30d"
                      onClick={() => setMandiDays(30)}
                      className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                        mandiDays === 30 ? 'bg-emerald-700 text-white shadow-xs' : 'text-emerald-800 hover:bg-emerald-200/70'
                      }`}
                    >
                      30D
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedMandi(null)
                      setMandiHistory(null)
                    }}
                    className="p-1.5 rounded-lg text-gray-500 hover:text-gray-800 hover:bg-gray-100"
                    aria-label={t('news_close', 'Close')}
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {mandiLoading ? (
                <div className="py-8 flex items-center justify-center gap-2 text-xs text-gray-500">
                  <div className="w-5 h-5 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
                  <span>{t('markets_loading_mandi_history', 'Loading daily mandi trend…')}</span>
                </div>
              ) : mandiError ? (
                <div className="py-4 text-center text-xs text-red-600">{mandiError}</div>
              ) : drillChartData.length === 0 ? (
                <div className="py-4 text-center text-xs text-gray-500">
                  {t('markets_no_mandi_history', 'No multi-day history recorded yet for this APMC.')}
                </div>
              ) : (
                <>
                  {/* Mandi-specific 15D Momentum & Sell/Hold Note */}
                  {mom.has_data && (
                    <div className="flex flex-wrap items-center gap-2 bg-white border border-emerald-200/80 rounded-xl px-3 py-2 text-xs">
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${signalTone}`}>
                        {translateActionLabel(mom.action_label)}
                      </span>
                      {hasPct15d && (
                        <span
                          className={`inline-flex items-center gap-0.5 font-bold ${
                            pct15d > 0 ? 'text-emerald-700' : pct15d < 0 ? 'text-red-600' : 'text-gray-600'
                          }`}
                        >
                          {pct15d > 0 ? (
                            <TrendingUp className="w-3.5 h-3.5" />
                          ) : pct15d < 0 ? (
                            <TrendingDown className="w-3.5 h-3.5" />
                          ) : (
                            <Minus className="w-3.5 h-3.5" />
                          )}
                          15D: {pct15d > 0 ? '+' : ''}
                          {pct15d.toFixed(1)}%
                        </span>
                      )}
                      <span className="text-gray-700">{mom.insight}</span>
                    </div>
                  )}

                  {/* Mandi Daily Trend Line Chart */}
                  {drillChartData.length >= 2 && (
                    <div className="w-full min-w-0 bg-white rounded-xl border border-gray-100 p-2">
                      <ResponsiveContainer width="100%" height={220}>
                        <LineChart data={drillChartData} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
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
                              return `${row.display_date || row.arrival_date}${row.variety ? ` · ${getVarietyName(row.variety)}` : ''}`
                            }}
                            contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                          />
                          <Legend wrapperStyle={{ fontSize: '11px' }} />
                          <Line
                            type="monotone"
                            dataKey="min_price_inr"
                            name={t('markets_col_min_rate', 'Min Rate')}
                            stroke="#94a3b8"
                            strokeWidth={1.6}
                            dot={{ r: 2 }}
                          />
                          <Line
                            type="monotone"
                            dataKey="modal_price_inr"
                            name={t('markets_col_modal_price', 'Modal Price')}
                            stroke="#059669"
                            strokeWidth={2.5}
                            dot={{ r: 3, fill: '#059669' }}
                          />
                          <Line
                            type="monotone"
                            dataKey="max_price_inr"
                            name={t('markets_col_max_rate', 'Max Rate')}
                            stroke="#2563eb"
                            strokeWidth={1.6}
                            dot={{ r: 2 }}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  )}

                  {/* Mandi Daily Observation Table */}
                  <div className="overflow-x-auto bg-white rounded-xl border border-gray-100">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[10px]">
                          <th className="py-2 px-3">{t('markets_col_date', 'Date')}</th>
                          <th className="py-2 px-3">{t('markets_col_variety', 'Variety')}</th>
                          <th className="py-2 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                          <th className="py-2 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                          <th className="py-2 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {drillTableRows.map((pt) => (
                          <tr key={pt.arrival_date} className="hover:bg-gray-50">
                            <td className="py-1.5 px-3 font-medium text-gray-700">{pt.display_date || pt.arrival_date}</td>
                            <td className="py-1.5 px-3 text-gray-500">{pt.variety ? getVarietyName(pt.variety) : '—'}</td>
                            <td className="py-1.5 px-3 text-right text-gray-600">
                              {CURRENCY}
                              {pt.min_price_inr.toLocaleString('en-IN')}
                            </td>
                            <td className="py-1.5 px-3 text-right font-bold text-emerald-800">
                              {CURRENCY}
                              {pt.modal_price_inr.toLocaleString('en-IN')}
                            </td>
                            <td className="py-1.5 px-3 text-right text-gray-600">
                              {CURRENCY}
                              {pt.max_price_inr.toLocaleString('en-IN')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          )}

          {bestMandi && highestModalPrice != null && currentPrice != null && (
            <p className="text-[11px] text-gray-400 pt-1">
              {t(
                'markets_cross_mandi_tip',
                '💡 Farmers in neighboring taluks can divert produce to {mandi} for up to {margin} per {unit} above the state average.'
              )
                .replace('{mandi}', getMarketName(bestMandi))
                .replace('{margin}', `${CURRENCY}${Math.max(0, Math.round(highestModalPrice - currentPrice))}`)
                .replace('{unit}', unitLabel)}
            </p>
          )}
        </>
      )}
    </div>
  )
}
