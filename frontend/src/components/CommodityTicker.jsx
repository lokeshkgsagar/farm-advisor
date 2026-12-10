import React, { useState, useEffect } from 'react'
import { ExternalLink } from 'lucide-react'
import { commodityApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import { cleanCropDisplayName } from '../utils/cropNames'

const CURRENCY = '₹'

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
      type="button"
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

export default function CommodityTicker({ onSelectCommodity, onViewAll }) {
  const { lang, t, getStateName } = useI18n()
  const { location } = useLocationContext()
  const [items, setItems] = useState([])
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
        type="button"
        onClick={() => (onViewAll ? onViewAll() : onSelectCommodity && onSelectCommodity(null))}
        className="shrink-0 flex items-center gap-1 px-2.5 sm:px-3 h-9 bg-emerald-700 hover:bg-emerald-600 text-white text-xs font-semibold transition-colors whitespace-nowrap border-l border-gray-700 shadow-sm cursor-pointer"
      >
        {t('view_all', 'View All')} <ExternalLink className="w-3 h-3 shrink-0" />
      </button>
    </div>
  )
}
