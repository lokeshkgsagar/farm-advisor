import React, { useMemo } from 'react'
import { Layers, Info } from 'lucide-react'
import { useI18n } from '../context/I18nContext'

const CURRENCY = '₹'

export const MALNAD_ARECA_VARIETIES = [
  'Rashi Idi',
  'Rashi Old',
  'Rashi New',
  'Handbette',
  'Kempgotu',
  'Chali',
  'Kalvara',
  'B.Gotu',
  'Sippegotu',
  'Sippegotu Old',
]

export default function ArecaVarietySection({
  commodityName = '',
  availableVarieties = [],
  selectedVariety = null,
  onSelectVariety,
  varietyFallbackUsed = false,
  unitLabel = 'quintal',
}) {
  const { t } = useI18n()

  const isArecaNut = commodityName === 'Areca Nut' || commodityName === 'Areca Nut (Chali)'

  const varietyRows = useMemo(() => {
    const incoming = Array.isArray(availableVarieties) ? availableVarieties : []
    const byName = new Map()
    incoming.forEach((item) => {
      if (item?.variety) {
        byName.set(item.variety, item)
      }
    })

    if (!isArecaNut) {
      return incoming.filter((item) => item?.variety && item?.has_data)
    }

    const merged = MALNAD_ARECA_VARIETIES.map((name) => {
      const existing = byName.get(name)
      if (existing) return existing
      return {
        variety: name,
        has_data: false,
        min_price: null,
        max_price: null,
        modal_price: null,
        latest_date: null,
        top_market: null,
        market_count: 0,
        observations_count: 0,
      }
    })

    incoming.forEach((item) => {
      if (item?.variety && !MALNAD_ARECA_VARIETIES.includes(item.variety)) {
        merged.push(item)
      }
    })
    return merged
  }, [availableVarieties, isArecaNut])

  if (!isArecaNut && varietyRows.length === 0) {
    return null
  }

  const activeVariety = selectedVariety || null
  const reportingRows = varietyRows.filter((row) => row.has_data)

  return (
    <div
      data-testid="areca-variety-section"
      className="bg-white rounded-2xl border border-amber-200/80 p-3.5 sm:p-5 shadow-sm space-y-3.5"
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-amber-100">
        <div>
          <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
            <Layers className="w-4 h-4 text-amber-600 shrink-0" />
            <span>
              {isArecaNut
                ? t('markets_malnad_areca_varieties_title', 'Malnad Areca Nut Varieties')
                : t('markets_commodity_varieties_title', 'Reported Varieties')}
            </span>
          </h3>
          <p className="text-xs text-gray-500">
            {isArecaNut
              ? t(
                  'markets_malnad_areca_varieties_subtitle',
                  'Filter rates, charts & forecasts across official Karnataka / Malnad varieties (APSCOS, MAMCOS, CAMPCO, TSS & APMCs).'
                )
              : t('markets_commodity_varieties_subtitle', 'Select a variety to filter charts and mandi rates.')}
          </p>
        </div>
        {reportingRows.length > 0 && (
          <span className="text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200 px-2.5 py-0.5 rounded-full self-start sm:self-auto shrink-0">
            {reportingRows.length} {t('markets_varieties_reporting', 'varieties reporting')}
          </span>
        )}
      </div>

      {/* Variety Filter Pills */}
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Areca Nut Varieties">
        <button
          type="button"
          data-testid="variety-pill-all"
          onClick={() => onSelectVariety && onSelectVariety(null)}
          className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-all border ${
            !activeVariety
              ? 'bg-amber-700 text-white border-amber-800 shadow-xs'
              : 'bg-amber-50/50 text-gray-700 border-amber-200/70 hover:bg-amber-100/70'
          }`}
        >
          {t('markets_all_varieties', 'All Varieties')}
        </button>

        {varietyRows.map((row) => {
          const isSelected = activeVariety === row.variety
          return (
            <button
              key={row.variety}
              type="button"
              data-testid={`variety-pill-${row.variety.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
              onClick={() => onSelectVariety && onSelectVariety(isSelected ? null : row.variety)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold transition-all border ${
                isSelected
                  ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                  : row.has_data
                  ? 'bg-white text-gray-800 border-gray-200 hover:border-emerald-300 hover:bg-emerald-50/60'
                  : 'bg-gray-50 text-gray-500 border-gray-200 hover:bg-gray-100'
              }`}
            >
              <span>{row.variety}</span>
              {row.has_data && row.modal_price != null && (
                <span
                  className={`text-[10px] font-bold px-1.5 py-0.2 rounded-full ${
                    isSelected ? 'bg-emerald-900/60 text-emerald-100' : 'bg-emerald-50 text-emerald-700'
                  }`}
                >
                  {CURRENCY}
                  {Number(row.modal_price).toLocaleString('en-IN')}
                </span>
              )}
            </button>
          )
        })}
      </div>

      {activeVariety && varietyFallbackUsed && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
          <Info className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <span>
            {t(
              'markets_variety_fallback_notice',
              'No separate "{variety}" sub-variety rates recorded yet — showing overall {commodity} APMC rates.'
            )
              .replace('{variety}', activeVariety)
              .replace('{commodity}', commodityName)}
          </span>
        </div>
      )}

      {/* Variety Breakdown Table (shown when at least 1 variety has recorded rates) */}
      {reportingRows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-amber-50/70 text-gray-600 text-left uppercase text-[10px]">
                <th className="py-2 px-3 rounded-l-lg">{t('markets_col_variety', 'Variety')}</th>
                <th className="py-2 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                <th className="py-2 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                <th className="py-2 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                <th className="py-2 px-3">{t('markets_top_regional_mandi', 'Top Mandi / Society')}</th>
                <th className="py-2 px-3 text-right rounded-r-lg">{t('markets_col_date', 'Date')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {varietyRows.map((row) => {
                const isSelected = activeVariety === row.variety
                return (
                  <tr
                    key={row.variety}
                    onClick={() => onSelectVariety && onSelectVariety(isSelected ? null : row.variety)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-emerald-50 font-semibold'
                        : row.has_data
                        ? 'hover:bg-amber-50/40'
                        : 'text-gray-400 hover:bg-gray-50'
                    }`}
                  >
                    <td className="py-2 px-3 font-semibold text-gray-800">
                      <span>{row.variety}</span>
                    </td>
                    <td className="py-2 px-3 text-right">
                      {row.min_price != null ? `${CURRENCY}${Number(row.min_price).toLocaleString('en-IN')}` : '—'}
                    </td>
                    <td className="py-2 px-3 text-right font-bold text-emerald-800">
                      {row.modal_price != null
                        ? `${CURRENCY}${Number(row.modal_price).toLocaleString('en-IN')}/${unitLabel}`
                        : '—'}
                    </td>
                    <td className="py-2 px-3 text-right">
                      {row.max_price != null ? `${CURRENCY}${Number(row.max_price).toLocaleString('en-IN')}` : '—'}
                    </td>
                    <td className="py-2 px-3 text-gray-600 truncate max-w-[180px]">
                      {row.top_market || t('markets_awaiting_sync', 'Awaiting Sync')}
                    </td>
                    <td className="py-2 px-3 text-right text-gray-500">
                      {row.latest_date || '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
