import React, { useState, useEffect } from 'react'
import { TrendingUp, TrendingDown, Minus, ExternalLink, X, BarChart2 } from 'lucide-react'
import { commodityApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import VoiceSearchInput from './VoiceSearchInput'
import { cleanCropDisplayName } from '../utils/cropNames'

const CURRENCY = '₹'

const CATEGORY_PILLS = [
  { id: 'all', key: 'markets_cat_all', fallback: 'All' },
  { id: 'fruits', key: 'markets_cat_fruits', fallback: 'Fruits' },
  { id: 'vegetables', key: 'markets_cat_vegetables', fallback: 'Vegetables' },
  { id: 'sugarcane_cash', key: 'markets_cat_sugarcane_cash', fallback: 'Sugarcane & Cash' },
  { id: 'grains_pulses', key: 'markets_cat_grains_pulses', fallback: 'Grains & Pulses' },
  { id: 'oilseeds_plantation', key: 'markets_cat_oilseeds_plantation', fallback: 'Oilseeds & Plantation' },
]

function PriceTag({ item, onClick }) {
  const { t, getCommodityName, getUnitLabel } = useI18n()
  const color = item.trend === 'up' ? 'text-emerald-400' : item.trend === 'down' ? 'text-red-400' : 'text-gray-300'
  const arrow = item.trend === 'up' ? '▲' : item.trend === 'down' ? '▼' : '—'
  const pct = Math.abs(item.change_pct)
  const displayName = cleanCropDisplayName(getCommodityName(item.name) || item.localized_name || item.name)
  const rawUnit = item.unit === 'tonne' ? 'tonne' : (item.unit || 'quintal')
  const unitLabel = item.unit_localized || getUnitLabel(rawUnit)

  return (
    <button
      onClick={() => onClick && onClick(item.name)}
      className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1 whitespace-nowrap select-none hover:bg-gray-800 rounded transition-all cursor-pointer group shrink-0 min-w-0"
      title={t('markets_ticker_tooltip_real', 'Click to view live APMC rates & history for {commodity}').replace('{commodity}', displayName)}
    >
      <span className="text-gray-100 font-medium text-xs sm:text-sm group-hover:text-emerald-300 underline-offset-2 group-hover:underline truncate">
        {displayName}
      </span>
      <span className={`font-bold text-xs sm:text-sm ${color} shrink-0`}>
        {arrow} {CURRENCY}{item.current_price.toLocaleString('en-IN')}
        <span className="text-[10px] sm:text-xs font-normal ml-0.5 opacity-80">/{unitLabel}</span>
      </span>
      {pct > 0 && (
        <span className={`text-[10px] rounded px-1 py-0.5 font-semibold shrink-0 ${item.trend === 'up' ? 'bg-emerald-900/60 text-emerald-300' : 'bg-red-900/60 text-red-300'}`}>
          {item.trend === 'up' ? '+' : '-'}{pct}%
        </span>
      )}
      <span className="text-gray-600 mx-1 shrink-0">|</span>
    </button>
  )
}

// Full commodity rates modal
function AllRatesModal({ onClose, onSelectCommodity, activeState, location }) {
  const { lang, t, getCommodityName, getStateName, getUnitLabel } = useI18n()
  const [commodities, setCommodities] = useState([])
  const [loading, setLoading] = useState(true)
  const [filterCat, setFilterCat] = useState('all')
  const [searchTerm, setSearchTerm] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    commodityApi.getAll(
      undefined,
      location?.state,
      location?.district,
      location?.location_name,
      location?.lat,
      location?.lon,
      lang
    ).then(r => {
      if (!active) return
      setCommodities(r.data)
      setLoading(false)
    }).catch(() => {
      if (!active) return
      setLoading(false)
    })
    return () => { active = false }
  }, [location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  const localizedState = activeState ? getStateName(activeState) : t('markets_pan_india', 'Pan-India')

  const filtered = commodities.filter(c => {
    const matchesCat = filterCat === 'all' || c.category === filterCat
    const q = searchTerm.trim().toLowerCase()
    const locName = (getCommodityName(c.name) || c.localized_name || '').toLowerCase()
    const matchesSearch = !q ||
      c.name.toLowerCase().includes(q) ||
      locName.includes(q) ||
      (c.name_kannada && c.name_kannada.toLowerCase().includes(q)) ||
      (c.name_hindi && c.name_hindi.toLowerCase().includes(q)) ||
      (c.market && c.market.toLowerCase().includes(q))
    return matchesCat && matchesSearch
  })

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm w-full max-w-full overflow-x-hidden box-border">
      <div className="w-full max-w-full sm:max-w-3xl box-border bg-white rounded-t-2xl sm:rounded-2xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-start sm:items-center justify-between gap-2 px-3 sm:px-4 py-3 border-b bg-emerald-800 text-white rounded-t-2xl w-full max-w-full min-w-0 box-border">
          <div className="min-w-0 flex-1">
            <h2 className="text-white font-bold text-base sm:text-lg flex items-center gap-2 min-w-0 leading-snug">
              <BarChart2 className="w-5 h-5 text-emerald-300 shrink-0" />
              <span className="break-words">
                {t('markets_all_rates_title', '{state} APMC & FRP Market Rates').replace('{state}', localizedState)}
              </span>
            </h2>
            <p className="text-emerald-200 text-[11px] sm:text-xs leading-snug break-words mt-0.5">
              {t('markets_all_rates_subtitle_real', 'Click any crop to open Live APMC Comparison & Recorded Agmarknet History')}
            </p>
          </div>
          <button
            onClick={onClose}
            className="text-white/80 hover:text-white p-1.5 rounded-full hover:bg-white/10 shrink-0"
            aria-label="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Category filter pills & search */}
        <div className="px-3 sm:px-4 py-2.5 space-y-2 border-b bg-gray-50 w-full max-w-full min-w-0 box-border">
          <div className="flex gap-1.5 w-full max-w-full overflow-x-auto no-scrollbar">
            {CATEGORY_PILLS.map(cat => (
              <button key={cat.id}
                onClick={() => setFilterCat(cat.id)}
                className={`px-3 py-1 rounded-full text-xs font-semibold whitespace-nowrap shrink-0 transition-colors
                  ${filterCat === cat.id ? 'bg-emerald-600 text-white shadow-xs' : 'bg-white text-gray-600 border hover:bg-emerald-50'}`}>
                {t(cat.key, cat.fallback)}
              </button>
            ))}
          </div>
          <VoiceSearchInput
            value={searchTerm}
            onChange={setSearchTerm}
            placeholder={t('markets_all_rates_search_placeholder', 'Search crop or mandi (e.g. Sugarcane, Mango, Tur)…')}
            className="w-full min-w-0"
            inputClassName="py-1.5 text-xs bg-white"
          />
        </div>

        {/* List / Table */}
        <div className="overflow-y-auto overflow-x-hidden flex-1 w-full max-w-full min-w-0 box-border">
          {loading ? (
            <div className="flex items-center justify-center h-32 text-gray-400">
              {t('markets_loading_rates', 'Loading rates…')}
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex items-center justify-center h-32 text-gray-400 text-xs">
              {t('markets_no_commodities_filter', 'No commodities match your filter.')}
            </div>
          ) : (
            <>
              {/* Mobile single-column card list (< 640px) */}
              <div className="sm:hidden divide-y divide-gray-100 w-full max-w-full box-border">
                {filtered.map(c => {
                  const color = c.trend === 'up' ? 'text-emerald-600' : c.trend === 'down' ? 'text-red-500' : 'text-gray-500'
                  const arrow = c.trend === 'up' ? '▲' : c.trend === 'down' ? '▼' : '—'
                  const rawUnit = c.unit === 'tonne' ? 'tonne' : (c.unit || 'quintal')
                  const unitLabel = c.unit_localized || getUnitLabel(rawUnit)
                  const displayName = getCommodityName(c.name) || c.localized_name || c.name
                  return (
                    <button
                      key={`m-${c.id || c.name}`}
                      type="button"
                      onClick={() => {
                        onClose()
                        onSelectCommodity && onSelectCommodity(c.name)
                      }}
                      className="w-full text-left px-3 py-3 hover:bg-emerald-50 active:bg-emerald-100 transition-colors box-border flex flex-col gap-1 min-w-0"
                    >
                      <div className="flex items-start justify-between gap-2 w-full min-w-0">
                        <div className="min-w-0 flex-1">
                          <div className="font-semibold text-sm text-gray-800 flex flex-wrap items-center gap-1.5 min-w-0">
                            <span className="break-words">{displayName}</span>
                            <span className="text-[10px] bg-emerald-100 text-emerald-800 px-1.5 py-0.5 rounded font-medium shrink-0">
                              {t('markets_analytics_arrow', 'Analytics →')}
                            </span>
                          </div>
                          {lang !== 'en' && displayName !== c.name && (
                            <div className="text-[11px] text-gray-400 truncate mt-0.5">{c.name}</div>
                          )}
                        </div>
                        <div className="shrink-0 text-right">
                          <div className={`text-sm font-bold leading-tight whitespace-nowrap ${color}`}>
                            {CURRENCY}{c.current_price.toLocaleString('en-IN')}
                          </div>
                          <div className="flex items-center justify-end gap-1.5 mt-0.5 whitespace-nowrap">
                            <span className="text-[10px] text-gray-500">₹/{unitLabel}</span>
                            <span className={`text-[11px] font-semibold ${color}`}>
                              {arrow} {Math.abs(c.change_pct)}%
                            </span>
                          </div>
                        </div>
                      </div>
                      <div className="text-xs text-gray-500 leading-snug break-words w-full">
                        {c.market}
                      </div>
                    </button>
                  )
                })}
              </div>

              {/* Desktop / tablet 4-column table (>= 640px) */}
              <table className="hidden sm:table w-full text-sm">
                <thead className="sticky top-0 bg-gray-100 z-10">
                  <tr className="text-left text-xs text-gray-500 uppercase tracking-wide">
                    <th className="px-4 py-2">{t('markets_col_commodity_click', 'Commodity (Click for Analytics)')}</th>
                    <th className="px-4 py-2">{t('markets_col_market', 'Market')}</th>
                    <th className="px-4 py-2 text-right">{t('markets_col_price', 'Price')}</th>
                    <th className="px-4 py-2 text-right">{t('markets_col_change', 'Change')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {filtered.map(c => {
                    const color = c.trend === 'up' ? 'text-emerald-600' : c.trend === 'down' ? 'text-red-500' : 'text-gray-500'
                    const arrow = c.trend === 'up' ? '▲' : c.trend === 'down' ? '▼' : '—'
                    const rawUnit = c.unit === 'tonne' ? 'tonne' : (c.unit || 'quintal')
                    const unitLabel = c.unit_localized || getUnitLabel(rawUnit)
                    const displayName = getCommodityName(c.name) || c.localized_name || c.name
                    return (
                      <tr
                        key={c.id || c.name}
                        onClick={() => {
                          onClose()
                          onSelectCommodity && onSelectCommodity(c.name)
                        }}
                        className="hover:bg-emerald-50 cursor-pointer transition-colors"
                      >
                        <td className="px-4 py-3">
                          <div className="font-semibold text-gray-800 flex flex-wrap items-center gap-1.5 hover:text-emerald-700">
                            <span>{displayName}</span>
                            <span className="text-[10px] bg-emerald-100 text-emerald-800 px-1.5 py-0.2 rounded font-medium">
                              {t('markets_analytics_arrow', 'Analytics →')}
                            </span>
                          </div>
                          {lang !== 'en' && displayName !== c.name && (
                            <div className="text-xs text-gray-400">{c.name}</div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs text-gray-500">{c.market}</td>
                        <td className={`px-4 py-3 text-right font-bold ${color}`}>
                          {CURRENCY}{c.current_price.toLocaleString('en-IN')}
                          <div className="text-[10px] font-normal text-gray-500">₹/{unitLabel}</div>
                        </td>
                        <td className={`px-4 py-3 text-right text-xs font-semibold ${color}`}>
                          {arrow} {Math.abs(c.change_pct)}%
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </>
          )}
        </div>

        <div className="px-3 sm:px-4 py-2 text-[11px] sm:text-xs text-gray-400 border-t text-center bg-gray-50 w-full max-w-full box-border">
          {t('markets_all_rates_footer_real', 'Source: APMC {state} (data.gov.in / Agmarknet) • Click any commodity for live mandi rates & recorded history')
            .replace('{state}', localizedState)}
        </div>
      </div>
    </div>
  )
}

export default function CommodityTicker({ onSelectCommodity }) {
  const { lang, t, getStateName } = useI18n()
  const { location } = useLocationContext()
  const [items, setItems] = useState([])
  const [showModal, setShowModal] = useState(false)
  const [loading, setLoading] = useState(true)

  const activeState = location?.state || 'Karnataka'
  const localizedState = getStateName(activeState) || activeState

  const fetchTicker = () => {
    commodityApi.getTicker(
      location?.state,
      location?.district,
      location?.location_name,
      location?.lat,
      location?.lon,
      lang
    )
      .then(r => { setItems(r.data); setLoading(false) })
      .catch(() => setLoading(false))
  }

  useEffect(() => {
    setLoading(true)
    fetchTicker()
    const interval = setInterval(fetchTicker, 60000)
    return () => clearInterval(interval)
  }, [location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  if (loading) {
    return (
      <div className="sticky top-0 z-30 h-9 bg-gray-900 flex items-center px-4 text-gray-400 text-xs animate-pulse">
        {t('markets_loading_ticker', 'Loading {state} APMC market rates…').replace('{state}', localizedState)}
      </div>
    )
  }

  const doubled = [...items, ...items]

  return (
    <>
      <div className="sticky top-0 z-30 bg-gray-900 border-b border-gray-700 overflow-hidden h-9 flex items-center min-w-0">
        {/* Scrolling ticker */}
        <div className="flex-1 overflow-hidden min-w-0">
          <div className="ticker-scroll flex items-center h-9">
            {doubled.map((item, idx) => (
              <PriceTag
                key={`${item.id}-${idx}`}
                item={item}
                onClick={onSelectCommodity}
              />
            ))}
          </div>
        </div>

        {/* View All button */}
        <button
          onClick={() => setShowModal(true)}
          className="shrink-0 flex items-center gap-1 px-2.5 sm:px-3 h-9 bg-emerald-700 hover:bg-emerald-600 text-white text-xs font-semibold transition-colors whitespace-nowrap border-l border-gray-700 shadow-sm"
        >
          {t('view_all', 'View All')} <ExternalLink className="w-3 h-3 shrink-0" />
        </button>
      </div>

      {showModal && (
        <AllRatesModal
          onClose={() => setShowModal(false)}
          onSelectCommodity={onSelectCommodity}
          activeState={activeState}
          location={location}
        />
      )}
    </>
  )
}
