import React, { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, Building2, Calendar, ChevronRight, Layers, MapPin } from 'lucide-react'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { cleanCropDisplayName } from '../utils/cropNames'

const CURRENCY = '₹'

const JUNK_VARIETIES = new Set([
  'api',
  'api/na',
  'all',
  'all varieties',
  'any',
  'none',
  'null',
  'nr',
  'na',
  'n/a',
  '-',
  '--',
  'unknown',
  'unspecified',
  'test',
  'other',
  'faq',
  'local',
  'desi',
  'misc',
  'mixed',
])

function isValidVarietyRow(row) {
  const name = String(row?.variety || '').trim()
  if (!name) return false
  if (JUNK_VARIETIES.has(name.toLowerCase())) return false
  if (name.length <= 1 || /^[\d\W_]+$/.test(name)) return false
  const modal = Number(row?.modal_price)
  return Number.isFinite(modal) && modal > 0
}

export default function MandiDetailView({
  commodityName = 'Areca Nut',
  displayCommodityName = '',
  mandi,
  initialData = null,
  stateName = 'Karnataka',
  districtName = null,
  locationName = null,
  lat = null,
  lon = null,
  unitLabel = 'quintal',
  onBack,
  onSelectVariety,
}) {
  const { t, getMarketName, getDistrictName, getVarietyName, getStateName } = useI18n()
  const [data, setData] = useState(initialData)
  const [loading, setLoading] = useState(!initialData)
  const [error, setError] = useState(null)

  const marketName = mandi?.market_name || ''
  const cleanCrop = cleanCropDisplayName(displayCommodityName || commodityName)

  useEffect(() => {
    if (initialData && initialData.market_name === marketName) {
      setData(initialData)
      setLoading(false)
      return
    }
    if (!marketName || !commodityName) return
    let active = true
    setLoading(true)
    setError(null)
    marketApi
      .getMandiVarieties(commodityName, marketName, stateName, districtName, locationName, lat, lon)
      .then((res) => {
        if (!active) return
        setData(res.data)
        setLoading(false)
      })
      .catch(() => {
        if (!active) return
        setError(
          t('markets_mandi_varieties_failed_crop', 'Unable to load {commodity} varieties for this mandi right now.')
            .replace('{commodity}', cleanCrop)
        )
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [commodityName, marketName, stateName, districtName, locationName, lat, lon, initialData, cleanCrop, t])

  const varieties = useMemo(() => {
    const raw = Array.isArray(data?.varieties) ? data.varieties : []
    return raw.filter(isValidVarietyRow)
  }, [data])

  const displayDistrict = data?.district || mandi?.district || ''
  const latestDate = data?.latest_date || mandi?.arrival_date || ''
  const generalSummary = data?.general_summary

  return (
    <div data-testid="mandi-detail-view" className="space-y-4">
      {/* Back Button + Mandi Header */}
      <div className="bg-white rounded-2xl border border-emerald-200 p-4 sm:p-5 shadow-sm space-y-3">
        <button
          type="button"
          data-testid="back-to-all-mandis-btn"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 hover:text-emerald-900 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 px-3 py-1.5 rounded-lg transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>{t('markets_back_to_all_mandis', '← Back to All Mandis').replace(/^←\s*/, '')}</span>
        </button>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-1">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Building2 className="w-5 h-5 text-emerald-700 shrink-0" />
              <h2 className="text-lg sm:text-xl font-bold text-gray-900">{getMarketName(data?.market_name || marketName)}</h2>
              <span className="text-[11px] font-semibold bg-emerald-100 text-emerald-800 px-2.5 py-0.5 rounded-full">
                {cleanCrop}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
              {displayDistrict && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 text-gray-400" />
                  {getDistrictName(displayDistrict)}, {getStateName(data?.state || stateName)}
                </span>
              )}
              {latestDate && (
                <span className="inline-flex items-center gap-1">
                  <Calendar className="w-3.5 h-3.5 text-gray-400" />
                  {t('markets_latest_reporting_date', 'Latest sync date')}: <strong className="text-gray-700">{latestDate}</strong>
                </span>
              )}
            </div>
          </div>

          {!loading && !error && (
            <span className="text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 px-3 py-1 rounded-full self-start sm:self-auto shrink-0">
              {varieties.length} {t('markets_varieties_available_in_mandi', 'varieties available')}
            </span>
          )}
        </div>
      </div>

      {/* Varieties Table strictly for this Mandi */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3.5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 pb-2 border-b border-gray-100">
          <div>
            <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
              <Layers className="w-4 h-4 text-amber-600 shrink-0" />
              <span>
                {t('markets_mandi_varieties_title_crop', 'Available {commodity} Varieties').replace('{commodity}', cleanCrop)}
              </span>
            </h3>
            <p className="text-xs text-gray-500">
              {t(
                'markets_mandi_varieties_subtitle',
                'Showing only varieties with recorded prices at {mandi}. Click any variety to view 1-Year / 6-Year trends, forecast & daily history.'
              ).replace('{mandi}', getMarketName(data?.market_name || marketName))}
            </p>
          </div>
        </div>

        {loading ? (
          <div className="py-10 flex items-center justify-center gap-2 text-xs text-gray-500">
            <div className="w-5 h-5 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
            <span>{t('markets_loading_mandi_varieties', 'Loading varieties for this mandi…')}</span>
          </div>
        ) : error ? (
          <div className="py-6 text-center text-xs text-red-600">{error}</div>
        ) : varieties.length === 0 ? (
          generalSummary ? (
            <div className="space-y-3">
              <p className="text-xs text-gray-500">
                {t(
                  'markets_mandi_untagged_only_hint_crop',
                  'This APMC reports consolidated {commodity} rates without sub-variety labels. Click below to inspect its 1-Year / 6-Year trend & forecast:'
                ).replace('{commodity}', cleanCrop)}
              </p>
              <button
                type="button"
                onClick={() => onSelectVariety && onSelectVariety('General')}
                className="w-full flex items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/60 hover:bg-emerald-100/60 px-4 py-3 text-left transition-colors"
              >
                <div>
                  <p className="text-sm font-bold text-gray-900">Standard / General {cleanCrop}</p>
                  <p className="text-xs text-gray-500">
                    Min {CURRENCY}{Number(generalSummary.min_price).toLocaleString('en-IN')} · Modal{' '}
                    <strong className="text-emerald-800">
                      {CURRENCY}{Number(generalSummary.modal_price).toLocaleString('en-IN')}/{unitLabel}
                    </strong>{' '}
                    · Max {CURRENCY}{Number(generalSummary.max_price).toLocaleString('en-IN')}
                  </p>
                </div>
                <ChevronRight className="w-4 h-4 text-emerald-700 shrink-0" />
              </button>
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-gray-500">
              {t('markets_no_mandi_varieties', 'No valid variety price records found for this mandi yet.')}
            </div>
          )
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs sm:text-sm" data-testid="mandi-varieties-table">
              <thead>
                <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                  <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_variety', 'Variety Name')}</th>
                  <th className="py-2.5 px-3 text-right">{t('markets_col_min_price_q', 'Minimum Price')}</th>
                  <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_avg_q', 'Average / Modal Price')}</th>
                  <th className="py-2.5 px-3 text-right">{t('markets_col_max_price_q', 'Maximum Price')}</th>
                  <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_date', 'Date')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {varieties.map((v) => (
                  <tr
                    key={v.variety}
                    data-testid={`mandi-variety-row-${v.variety.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                    onClick={() => onSelectVariety && onSelectVariety(v.variety)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        onSelectVariety && onSelectVariety(v.variety)
                      }
                    }}
                    className="cursor-pointer hover:bg-emerald-50/70 transition-colors group"
                  >
                    <td className="py-3 px-3 font-semibold text-gray-900">
                      <div className="flex items-center gap-2">
                        <span>{getVarietyName(v.variety)}</span>
                        <span className="text-[10px] font-medium text-gray-400">
                          ({v.observations_count}d)
                        </span>
                      </div>
                    </td>
                    <td className="py-3 px-3 text-right text-gray-600">
                      {CURRENCY}{Number(v.min_price).toLocaleString('en-IN')}
                      <span className="text-[10px] text-gray-400">/{unitLabel}</span>
                    </td>
                    <td className="py-3 px-3 text-right font-bold text-emerald-700 text-sm sm:text-base">
                      {CURRENCY}{Number(v.modal_price).toLocaleString('en-IN')}
                      <span className="text-[11px] font-normal text-gray-500">/{unitLabel}</span>
                    </td>
                    <td className="py-3 px-3 text-right text-gray-600">
                      {CURRENCY}{Number(v.max_price).toLocaleString('en-IN')}
                      <span className="text-[10px] text-gray-400">/{unitLabel}</span>
                    </td>
                    <td className="py-3 px-3 text-right text-gray-500 text-xs">
                      <div className="inline-flex items-center justify-end gap-1.5">
                        <span>{v.latest_date}</span>
                        <ChevronRight className="w-4 h-4 text-gray-400 group-hover:text-emerald-700 transition-colors" />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
