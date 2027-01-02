import React, { useState, useEffect, useMemo } from 'react'
import { BarChart2, Clock, CheckCircle2, AlertTriangle } from 'lucide-react'
import { formatSyncTimestamp } from '../utils/formatters'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import VoiceSearchInput from '../components/VoiceSearchInput'
import CrossMandiComparisonCard from '../components/CrossMandiComparisonCard'
import MandiDetailView from '../components/MandiDetailView'
import VarietyDetailView from '../components/VarietyDetailView'
import { cleanCropDisplayName } from '../utils/cropNames'

const CURRENCY = '₹'

const CATEGORY_FILTERS = [
  { id: 'all', key: 'markets_cat_all', fallback: 'All' },
  { id: 'fruits', key: 'markets_cat_fruits', fallback: 'Fruits' },
  { id: 'vegetables', key: 'markets_cat_vegetables', fallback: 'Vegetables' },
  { id: 'sugarcane_cash', key: 'markets_cat_sugarcane_cash', fallback: 'Sugarcane & Cash' },
  { id: 'grains_pulses', key: 'markets_cat_grains_pulses', fallback: 'Grains & Pulses' },
  { id: 'oilseeds_plantation', key: 'markets_cat_oilseeds_plantation', fallback: 'Oilseeds & Plantation' },
]

export default function MarketsPage({ defaultCommodity = 'Areca Nut', selectionNonce = 0, viewAllNonce = 0 }) {
  const { lang, t, getCommodityName, getStateName, getMarketName, getDistrictName, getVarietyName, getUnitLabel } = useI18n()
  const { location } = useLocationContext()
  const [commodities, setCommodities] = useState([])
  const [selectedCommodity, setSelectedCommodity] = useState(defaultCommodity)
  const [selectedMandi, setSelectedMandi] = useState(null)
  const [mandiVarietiesData, setMandiVarietiesData] = useState(null)
  const [mandiCheckLoading, setMandiCheckLoading] = useState(false)
  const [selectedMandiVariety, setSelectedMandiVariety] = useState(null)
  const [autoSkippedToVariety, setAutoSkippedToVariety] = useState(false)
  const [analytics, setAnalytics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [activeCategory, setActiveCategory] = useState('all')
  const [search, setSearch] = useState('')

  const activeState = location?.state || 'Karnataka'

  const filteredCommodities = useMemo(() => {
    const list = Array.isArray(commodities) ? commodities : []
    const q = search.trim().toLowerCase()
    return list.filter(c => {
      const matchesCat = activeCategory === 'all' || c.category === activeCategory
      const locName = (getCommodityName(c.name) || c.localized_name || '').toLowerCase()
      const cleanLocName = cleanCropDisplayName(locName).toLowerCase()
      const matchesSearch = !q ||
        c.name.toLowerCase().includes(q) ||
        locName.includes(q) ||
        cleanLocName.includes(q) ||
        (c.name_kannada && c.name_kannada.toLowerCase().includes(q)) ||
        (c.name_hindi && c.name_hindi.toLowerCase().includes(q)) ||
        (Array.isArray(c.by_products) && c.by_products.some(bp =>
          bp.name?.toLowerCase().includes(q) ||
          bp.name_en?.toLowerCase().includes(q) ||
          bp.note?.toLowerCase().includes(q)
        ))
      return matchesCat && matchesSearch
    })
  }, [commodities, activeCategory, search, getCommodityName])

  const resolveCommodityName = (list, targetName) => {
    if (!Array.isArray(list) || list.length === 0) return targetName
    const needle = String(targetName || '').trim().toLowerCase()
    const exact = list.find(c => c.name.toLowerCase() === needle)
    if (exact) return exact.name
    const cleanMatch = list.find(
      c => cleanCropDisplayName(c.name).toLowerCase() === cleanCropDisplayName(targetName).toLowerCase()
    )
    return cleanMatch ? cleanMatch.name : null
  }

  const resetDrillDown = () => {
    setSelectedMandi(null)
    setMandiVarietiesData(null)
    setMandiCheckLoading(false)
    setSelectedMandiVariety(null)
    setAutoSkippedToVariety(false)
  }

  // Load commodities list when location/state or language changes
  useEffect(() => {
    let active = true
    marketApi.getList(location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang)
      .then(res => {
        if (!active) return
        const list = res.data || []
        setCommodities(list)
        if (list.length > 0) {
          setSelectedCommodity(prev => resolveCommodityName(list, prev) || list[0].name)
        }
      })
      .catch(() => {})
    return () => { active = false }
  }, [location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  // Sync when parent passes a new defaultCommodity or ticker selection
  useEffect(() => {
    if (defaultCommodity) {
      setSelectedCommodity(resolveCommodityName(commodities, defaultCommodity) || defaultCommodity)
    }
    if (selectionNonce > 0) {
      setActiveCategory('all')
      setSearch('')
      resetDrillDown()
    }
  }, [defaultCommodity, selectionNonce])

  // Reset drill-down back to full commodity list & cross-mandi comparison on View All
  useEffect(() => {
    if (viewAllNonce > 0) {
      setActiveCategory('all')
      setSearch('')
      resetDrillDown()
    }
  }, [viewAllNonce])

  // Reset drill-down state when commodity or state changes
  useEffect(() => {
    resetDrillDown()
  }, [selectedCommodity, location?.state])

  // Load Level 1 analytics for selected commodity
  useEffect(() => {
    if (!selectedCommodity) return
    let active = true
    setLoading(true)
    marketApi.getCommodityAnalytics(
      selectedCommodity,
      location?.state,
      location?.district,
      location?.location_name,
      location?.lat,
      location?.lon,
      lang
    )
      .then(res => {
        if (!active) return
        setAnalytics(res.data)
        setLoading(false)
      })
      .catch(() => {
        if (!active) return
        setLoading(false)
      })
    return () => { active = false }
  }, [selectedCommodity, location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  const handleCategoryChange = (catId) => {
    setActiveCategory(catId)
    const nextList = commodities.filter(c => catId === 'all' || c.category === catId)
    if (nextList.length > 0 && !nextList.some(c => c.name.toLowerCase() === selectedCommodity.toLowerCase())) {
      setSelectedCommodity(nextList[0].name)
    }
  }

  const canonicalCropName = analytics?.commodity?.name || selectedCommodity
  const regionTitle = analytics?.state || activeState
  const localizedRegionTitle = getStateName(regionTitle) || regionTitle
  const searchPlaceholderText = t('markets_search_placeholder', 'Search crop or by-product (Sugarcane, Mango, Tomato)…')

  const activeUnit = analytics?.commodity?.unit === 'tonne' ? 'tonne' : (analytics?.commodity?.unit || 'quintal')
  const localizedActiveUnit = analytics?.commodity?.unit_localized || getUnitLabel(activeUnit)
  const rawLocalizedCommodity = getCommodityName(canonicalCropName) || analytics?.commodity?.localized_name || canonicalCropName
  const displaySelectedCommodity = cleanCropDisplayName(rawLocalizedCommodity) || cleanCropDisplayName(canonicalCropName)

  const handleSelectMandi = async (mandiRow) => {
    if (!mandiRow?.market_name) return
    setSelectedMandi(mandiRow)
    setMandiVarietiesData(null)
    setSelectedMandiVariety(null)
    setAutoSkippedToVariety(false)
    setMandiCheckLoading(true)
    try {
      const res = await marketApi.getMandiVarieties(
        canonicalCropName,
        mandiRow.market_name,
        analytics?.state || activeState,
        location?.district,
        location?.location_name,
        location?.lat,
        location?.lon
      )
      const payload = res.data || {}
      setMandiVarietiesData(payload)
      const validList = Array.isArray(payload.varieties) ? payload.varieties : []
      const autoTarget =
        payload.auto_skip_to_variety ||
        (validList.length === 1
          ? validList[0].variety
          : validList.length === 0 && payload.general_summary
          ? 'General'
          : null)

      if (autoTarget) {
        setSelectedMandiVariety(autoTarget)
        setAutoSkippedToVariety(true)
      }
    } catch {
      // Fallback to Level 2 which will retry or display error cleanly
    } finally {
      setMandiCheckLoading(false)
    }
  }

  const translateActionLabel = (label) => {
    if (!label) return label
    if (label === 'Favorable to Sell') return t('markets_action_sell_now', label)
    if (label === 'Hold if Storable') return t('markets_action_hold_storable', label)
    if (label === 'Sell Gradually / Watch') return t('markets_action_stagger_sell', label)
    if (label === 'Building Daily Trend') return t('markets_action_hold_wait', label)
    return label
  }

  const mom = analytics?.momentum_15d || {}
  const trend15dPct = mom.has_data && mom.pct_change_15d != null ? mom.pct_change_15d : analytics?.commodity?.change_pct
  const trend15dUp = Number(trend15dPct) > 0
  const trend15dDown = Number(trend15dPct) < 0
  const sellWaitTone =
    mom.signal === 'sell'
      ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
      : mom.signal === 'hold'
      ? 'bg-amber-50 border-amber-200 text-amber-950'
      : 'bg-purple-50 border-purple-100 text-purple-950'

  return (
    <div className="px-2.5 sm:px-6 py-4 pb-24 space-y-5 max-w-4xl mx-auto">
      {/* Page Header */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center text-emerald-700">
            <BarChart2 className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base sm:text-lg font-bold text-gray-800">
              {t('markets_header_title', '{state} APMC & FRP Market Analytics').replace('{state}', localizedRegionTitle)}
            </h1>
            <p className="text-xs text-gray-500">
              {t('markets_header_subtitle', 'Fruits · Vegetables · Sugarcane & Cash · Grains & Pulses · Oilseeds & Plantation')}
            </p>
            {(analytics?.last_synced_at || analytics?.latest_recorded_date) && (
              <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                {analytics?.is_stale ? (
                  <span
                    data-testid="markets-header-stale-badge"
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300"
                  >
                    <AlertTriangle className="w-3 h-3 text-amber-700 shrink-0" />
                    <span>Stale Data</span>
                  </span>
                ) : (
                  <span
                    data-testid="markets-header-fresh-badge"
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200"
                  >
                    <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                    <span>{t('markets_agmarknet_synced', 'Agmarknet Synced')}</span>
                  </span>
                )}
                <span
                  data-testid="markets-last-synced-at"
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-gray-600"
                >
                  <Clock className="w-3 h-3 text-gray-400 shrink-0" />
                  <span>
                    {t('markets_last_synced', 'Last synced')}:{' '}
                    <strong className="text-gray-800">
                      {formatSyncTimestamp(analytics?.last_synced_at || analytics?.latest_recorded_date)}
                    </strong>
                  </span>
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Search */}
        <VoiceSearchInput
          value={search}
          onChange={setSearch}
          placeholder={searchPlaceholderText}
          className="w-full sm:w-64 sm:shrink-0"
          inputClassName="py-1.5"
        />
      </div>

      {/* Category Filter Pills */}
      <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar">
        {CATEGORY_FILTERS.map(cat => {
          const count = cat.id === 'all'
            ? commodities.length
            : commodities.filter(c => c.category === cat.id).length
          const isCatActive = activeCategory === cat.id
          return (
            <button
              key={cat.id}
              onClick={() => handleCategoryChange(cat.id)}
              className={`flex-shrink-0 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition-all border ${
                isCatActive
                  ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                  : 'bg-white text-gray-600 border-gray-200 hover:bg-emerald-50 hover:text-emerald-800'
              }`}
            >
              <span>{t(cat.key, cat.fallback)}</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded-full ${
                isCatActive ? 'bg-emerald-900/60 text-emerald-200' : 'bg-gray-100 text-gray-500'
              }`}>
                {count}
              </span>
            </button>
          )
        })}
      </div>

      {/* Commodity Selector Chips (normalized clean crop display names) */}
      <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar">
        {filteredCommodities.length === 0 ? (
          <div className="text-xs text-gray-400 py-2 px-1">
            {t('markets_no_match', 'No crops match "{search}" in this category.').replace('{search}', search)}
          </div>
        ) : filteredCommodities.map(c => {
          const isSelected = selectedCommodity === c.name || (analytics?.commodity?.name === c.name)
          const isUp = c.trend === 'up'
          const isDown = c.trend === 'down'
          const arrow = isUp ? '▲' : isDown ? '▼' : '—'
          const shortUnit = c.unit === 'tonne'
            ? `/${getUnitLabel('tonne')}`
            : `/${getUnitLabel('q')}`
          const pillLabel = cleanCropDisplayName(getCommodityName(c.name) || c.localized_name || c.display_name || c.name)
          return (
            <button
              key={c.id || c.name}
              onClick={() => setSelectedCommodity(c.name)}
              className={`flex-shrink-0 flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all border ${
                isSelected
                  ? 'bg-emerald-700 text-white border-emerald-800 shadow-sm'
                  : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
              }`}
            >
              <span>{pillLabel}</span>
              <span className={`text-[11px] font-bold ${
                isSelected
                  ? (isUp ? 'text-emerald-200' : isDown ? 'text-red-200' : 'text-gray-200')
                  : (isUp ? 'text-emerald-600' : isDown ? 'text-red-500' : 'text-gray-500')
              }`}>
                {arrow} {c.current_price != null ? `${CURRENCY}${Number(c.current_price).toLocaleString('en-IN')}` : '—'}
                <span className="text-[10px] font-normal opacity-85">{shortUnit}</span>
              </span>
            </button>
          )
        })}
      </div>

      {loading ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-12 flex flex-col items-center justify-center text-gray-400 gap-3">
          <div className="w-8 h-8 border-4 border-emerald-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm">
            {t('markets_loading', 'Loading market intelligence & historical analysis for {commodity}…')
              .replace('{commodity}', displaySelectedCommodity)}
          </p>
        </div>
      ) : !analytics ? (
        <div className="text-center py-12 text-gray-400">{t('markets_load_failed', 'Failed to load analytics data.')}</div>
      ) : mandiCheckLoading ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-12 flex flex-col items-center justify-center text-gray-400 gap-3">
          <div className="w-8 h-8 border-4 border-emerald-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm">
            {t('markets_loading_mandi_varieties', 'Loading varieties for {mandi}…')
              .replace('{mandi}', getMarketName(selectedMandi?.market_name || ''))}
          </p>
        </div>
      ) : selectedMandi && selectedMandiVariety ? (
        /* LEVEL 3: Variety Detail Page (for any commodity + mandi + variety) */
        <VarietyDetailView
          commodityName={canonicalCropName}
          displayCommodityName={displaySelectedCommodity}
          mandi={selectedMandi}
          variety={selectedMandiVariety}
          autoSkipped={autoSkippedToVariety}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          lang={lang}
          unitLabel={localizedActiveUnit}
          onBack={() => {
            if (autoSkippedToVariety) {
              setSelectedMandi(null)
              setMandiVarietiesData(null)
              setSelectedMandiVariety(null)
              setAutoSkippedToVariety(false)
            } else {
              setSelectedMandiVariety(null)
            }
          }}
        />
      ) : selectedMandi ? (
        /* LEVEL 2: Mandi Section (varieties available strictly in selected Mandi) */
        <MandiDetailView
          commodityName={canonicalCropName}
          displayCommodityName={displaySelectedCommodity}
          mandi={selectedMandi}
          initialData={mandiVarietiesData}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          unitLabel={localizedActiveUnit}
          onBack={() => {
            setSelectedMandi(null)
            setMandiVarietiesData(null)
            setSelectedMandiVariety(null)
            setAutoSkippedToVariety(false)
          }}
          onSelectVariety={(varName) => {
            setAutoSkippedToVariety(false)
            setSelectedMandiVariety(varName)
          }}
        />
      ) : (
        /* LEVEL 1: Commodity Overview (Summary KPI cards + Cross-Mandi Selling Price Comparison right at top) */
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-emerald-50 border border-emerald-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide">
                {activeUnit === 'tonne'
                  ? t('markets_frp_mill_rate', 'FRP / Mill Rate')
                  : t('markets_modal_price', 'Modal Price')}
              </span>
              <p className="text-2xl font-black text-emerald-950 mt-1">
                {analytics.commodity?.current_price != null
                  ? `${CURRENCY}${analytics.commodity.current_price.toLocaleString('en-IN')}`
                  : '—'}
              </p>
              <div className="flex items-center gap-1.5 mt-1 text-xs">
                {mom.days_15d >= 2 || analytics.recorded_dates_count >= 2 ? (
                  <span className={`font-semibold ${trend15dUp ? 'text-emerald-700' : trend15dDown ? 'text-red-600' : 'text-gray-600'}`}>
                    15D: {trend15dUp ? '▲ +' : trend15dDown ? '▼ -' : '— '}{Math.abs(Number(trend15dPct || 0))}%
                  </span>
                ) : (
                  <span className="text-emerald-700 font-medium">
                    {analytics.latest_recorded_date || t('markets_awaiting_sync', 'Awaiting Sync')}
                  </span>
                )}
                <span className="text-gray-500 font-medium">₹/{localizedActiveUnit}</span>
              </div>
            </div>

            <div className="bg-amber-50 border border-amber-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-amber-800 uppercase tracking-wide">
                {t('markets_15d_high_low', '15-Day High / Low')}
              </span>
              <p className="text-lg sm:text-xl font-black text-amber-950 mt-1 truncate">
                {mom.high_15d != null && mom.low_15d != null
                  ? `${CURRENCY}${mom.high_15d.toLocaleString('en-IN')} / ${CURRENCY}${mom.low_15d.toLocaleString('en-IN')}`
                  : '—'}
              </p>
              <p className="text-[11px] text-amber-800 mt-1 truncate">
                {analytics.min_max_spread != null
                  ? `${t('markets_spread_short', 'Spread')}: ${CURRENCY}${analytics.min_max_spread.toLocaleString('en-IN')}`
                  : t('markets_no_spread_yet', 'Sync live rates to compute')}
              </p>
            </div>

            <div className="bg-blue-50 border border-blue-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-blue-800 uppercase tracking-wide">
                {t('markets_top_regional_mandi', 'Top Regional Mandi')}
              </span>
              <p className="text-base font-bold text-blue-950 mt-1 truncate">
                {analytics.best_mandi ? getMarketName(analytics.best_mandi) : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-xs font-bold text-blue-700 mt-1">
                {analytics.highest_modal_price != null
                  ? `${CURRENCY}${analytics.highest_modal_price.toLocaleString('en-IN')} /${localizedActiveUnit}`
                  : '—'}
              </p>
            </div>

            <div className={`border rounded-2xl p-4 ${sellWaitTone}`}>
              <span className="text-[11px] font-bold uppercase tracking-wide opacity-80">
                {t('markets_sell_vs_wait', 'Sell vs. Wait Advisory')}
              </span>
              <p className="text-sm font-bold mt-1 truncate">
                {(mom.action_label ? translateActionLabel(mom.action_label) : '') || analytics.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-[11px] mt-1 opacity-85 truncate">
                {analytics.cross_mandi_comparison?.length
                  ? `${analytics.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                  : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
            </div>
          </div>

          <CrossMandiComparisonCard
            commodityName={canonicalCropName}
            displayCommodityName={displaySelectedCommodity}
            unitLabel={localizedActiveUnit}
            stateName={analytics.state || activeState}
            districtName={location?.district}
            locationName={location?.location_name}
            lat={location?.lat}
            lon={location?.lon}
            crossMandiComparison={analytics.cross_mandi_comparison}
            bestMandi={analytics.best_mandi}
            highestModalPrice={analytics.highest_modal_price}
            currentPrice={analytics.commodity?.current_price}
            dataSource={analytics.data_source}
            trackingNotice={analytics.tracking_notice}
            onSelectMandi={handleSelectMandi}
          />
        </>
      )}
    </div>
  )
}
