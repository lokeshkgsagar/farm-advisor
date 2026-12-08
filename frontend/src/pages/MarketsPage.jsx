import React, { useState, useEffect, useMemo } from 'react'
import {
  BarChart2, TrendingUp, TrendingDown, Minus, Building2,
  Clock, Filter, ArrowRight, MapPin
} from 'lucide-react'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import VoiceSearchInput from '../components/VoiceSearchInput'
import SeasonalPriceChart from '../components/SeasonalPriceChart'
import ArecaVarietySection from '../components/ArecaVarietySection'
import CrossMandiComparisonCard from '../components/CrossMandiComparisonCard'
import ArecaMandiDetailView from '../components/ArecaMandiDetailView'
import ArecaVarietyDetailView from '../components/ArecaVarietyDetailView'

const CURRENCY = '₹'

const toFiniteNumber = (val) => {
  if (val === null || val === undefined || val === '') return null
  const num = Number(val)
  return Number.isFinite(num) ? num : null
}

const CATEGORY_FILTERS = [
  { id: 'all', key: 'markets_cat_all', fallback: 'All' },
  { id: 'fruits', key: 'markets_cat_fruits', fallback: 'Fruits' },
  { id: 'vegetables', key: 'markets_cat_vegetables', fallback: 'Vegetables' },
  { id: 'sugarcane_cash', key: 'markets_cat_sugarcane_cash', fallback: 'Sugarcane & Cash' },
  { id: 'grains_pulses', key: 'markets_cat_grains_pulses', fallback: 'Grains & Pulses' },
  { id: 'oilseeds_plantation', key: 'markets_cat_oilseeds_plantation', fallback: 'Oilseeds & Plantation' },
]

export default function MarketsPage({ defaultCommodity = 'Areca Nut' }) {
  const { lang, t, getCommodityName, getStateName, getMonthLabel, getUnitLabel } = useI18n()
  const { location } = useLocationContext()
  const [commodities, setCommodities] = useState([])
  const [selectedCommodity, setSelectedCommodity] = useState(defaultCommodity)
  const [selectedVariety, setSelectedVariety] = useState(null)
  const [selectedMandi, setSelectedMandi] = useState(null)
  const [selectedMandiVariety, setSelectedMandiVariety] = useState(null)
  const [analytics, setAnalytics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [chartView, setChartView] = useState('daily_recent') // 'daily_recent', 'apmc_comparison', or 'recorded_history'
  const [dayWindow, setDayWindow] = useState(30)
  const [activeCategory, setActiveCategory] = useState('all')
  const [search, setSearch] = useState('')

  const activeState = location?.state || 'Karnataka'

  const recentDailyTableRows = useMemo(() => {
    const src = Array.isArray(analytics?.daily_30d) ? analytics.daily_30d : []
    if (src.length > 0) {
      return [...src].slice(-dayWindow).reverse().map((pt, idx) => {
        const modalVal = toFiniteNumber(pt?.modal_price_inr ?? pt?.modal_price ?? pt?.avg_price)
        const minVal = toFiniteNumber(pt?.min_price_inr ?? pt?.min_price) ?? modalVal
        const maxVal = toFiniteNumber(pt?.max_price_inr ?? pt?.max_price) ?? modalVal
        return {
          day_offset: idx,
          date: pt?.display_date || pt?.date || '',
          iso_date: pt?.date || '',
          min_price: minVal,
          max_price: maxVal,
          modal_price: modalVal,
          market_count: pt?.market_count || 1,
          source: pt?.source,
        }
      })
    }
    return Array.isArray(analytics?.two_week_history) ? analytics.two_week_history : []
  }, [analytics?.daily_30d, analytics?.two_week_history, dayWindow])

  const filteredCommodities = useMemo(() => {
    const list = Array.isArray(commodities) ? commodities : []
    const q = search.trim().toLowerCase()
    return list.filter(c => {
      const matchesCat = activeCategory === 'all' || c.category === activeCategory
      const locName = (getCommodityName(c.name) || c.localized_name || '').toLowerCase()
      const matchesSearch = !q ||
        c.name.toLowerCase().includes(q) ||
        locName.includes(q) ||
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

  // Load commodities list when location/state or language changes
  useEffect(() => {
    let active = true
    marketApi.getList(location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang)
      .then(res => {
        if (!active) return
        const list = res.data || []
        setCommodities(list)
        if (list.length > 0) {
          setSelectedCommodity(prev => {
            const exists = list.some(c => c.name.toLowerCase() === String(prev || '').toLowerCase())
            return exists ? prev : list[0].name
          })
        }
      })
      .catch(() => {})
    return () => { active = false }
  }, [location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  // Reset selected variety and mandi drill-down when commodity or state changes
  useEffect(() => {
    setSelectedVariety(null)
    setSelectedMandi(null)
    setSelectedMandiVariety(null)
  }, [selectedCommodity, location?.state])

  // Load analytics for selected commodity (and optional variety filter)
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
      lang,
      selectedVariety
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
  }, [selectedCommodity, selectedVariety, location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  const handleCategoryChange = (catId) => {
    setActiveCategory(catId)
    const nextList = commodities.filter(c => catId === 'all' || c.category === catId)
    if (nextList.length > 0 && !nextList.some(c => c.name.toLowerCase() === selectedCommodity.toLowerCase())) {
      setSelectedCommodity(nextList[0].name)
    }
  }

  const regionTitle = analytics?.state || activeState
  const localizedRegionTitle = getStateName(regionTitle) || regionTitle
  const searchPlaceholderText = t('markets_search_placeholder', 'Search crop or by-product (Sugarcane, Mango, Tomato)…')

  const activeUnit = analytics?.commodity?.unit === 'tonne' ? 'tonne' : (analytics?.commodity?.unit || 'quintal')
  const localizedActiveUnit = analytics?.commodity?.unit_localized || getUnitLabel(activeUnit)
  const displaySelectedCommodity = getCommodityName(analytics?.commodity?.name || selectedCommodity) || selectedCommodity
  const isArecaNut =
    (analytics?.commodity?.name || selectedCommodity) === 'Areca Nut' ||
    (analytics?.commodity?.name || selectedCommodity) === 'Areca Nut (Chali)'

  const formatSeasonalLabel = (label) => {
    if (!label) return ''
    const parts = String(label).split(' ')
    if (parts.length >= 2) {
      return `${getMonthLabel(parts[0])} ${parts.slice(1).join(' ')}`
    }
    return getMonthLabel(label)
  }

  const formatHistoryDate = (dateStr) => {
    if (!dateStr) return ''
    const parts = String(dateStr).trim().split(' ')
    if (parts.length === 2 && /^[A-Za-z]{3,}$/.test(parts[1])) {
      return `${parts[0]} ${getMonthLabel(parts[1])}`
    }
    return dateStr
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
    <div className="px-2.5 sm:px-6 py-4 space-y-5 max-w-4xl mx-auto">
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

      {/* Commodity Selector Chips */}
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
              <span>{getCommodityName(c.name) || c.localized_name || c.name.split(' (')[0]}</span>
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
              .replace('{commodity}', getCommodityName(selectedCommodity) || selectedCommodity)}
          </p>
        </div>
      ) : !analytics ? (
        <div className="text-center py-12 text-gray-400">{t('markets_load_failed', 'Failed to load analytics data.')}</div>
      ) : isArecaNut && selectedMandi && selectedMandiVariety ? (
        /* LEVEL 3: Separate Variety Detail Page (for selected Mandi + Variety) */
        <ArecaVarietyDetailView
          mandi={selectedMandi}
          variety={selectedMandiVariety}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          lang={lang}
          unitLabel={localizedActiveUnit}
          onBack={() => setSelectedMandiVariety(null)}
        />
      ) : isArecaNut && selectedMandi ? (
        /* LEVEL 2: Separate Mandi Section (varieties available strictly in selected Mandi) */
        <ArecaMandiDetailView
          mandi={selectedMandi}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          unitLabel={localizedActiveUnit}
          onBack={() => {
            setSelectedMandi(null)
            setSelectedMandiVariety(null)
          }}
          onSelectVariety={(varName) => setSelectedMandiVariety(varName)}
        />
      ) : isArecaNut ? (
        /* LEVEL 1: Areca Nut Main View (KPI cards + Cross-Mandi Selling Price Comparison directly below) */
        <>
          {/* Key Metric Highlights (15D Trend %, 15D High/Low, Top Mandi & Spread, Sell vs. Wait) */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-emerald-50 border border-emerald-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide">
                {t('markets_modal_price', 'Modal Price')}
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
                {analytics.best_mandi || t('markets_awaiting_sync', 'Awaiting Sync')}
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
                {mom.action_label || analytics.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-[11px] mt-1 opacity-85 truncate">
                {analytics.cross_mandi_comparison?.length
                  ? `${analytics.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                  : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
            </div>
          </div>

          {/* Cross-Mandi Selling Price Comparison (Today) — clickable rows open Level 2 Mandi Section */}
          <CrossMandiComparisonCard
            commodityName={analytics.commodity?.name || selectedCommodity}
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
            onSelectMandi={(mandiRow) => {
              setSelectedMandi(mandiRow)
              setSelectedMandiVariety(null)
            }}
          />
        </>
      ) : (
        <>
          {/* Key Metric Highlights (15D Trend %, 15D High/Low, Top Mandi & Spread, Sell vs. Wait) */}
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
                ) : isArecaNut && selectedMandi && selectedMandiVariety ? (
        /* LEVEL 3: Separate Variety Detail Page (for selected Mandi + Variety) */
        <ArecaVarietyDetailView
          mandi={selectedMandi}
          variety={selectedMandiVariety}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          lang={lang}
          unitLabel={localizedActiveUnit}
          onBack={() => setSelectedMandiVariety(null)}
        />
      ) : isArecaNut && selectedMandi ? (
        /* LEVEL 2: Separate Mandi Section (varieties available strictly in selected Mandi) */
        <ArecaMandiDetailView
          mandi={selectedMandi}
          stateName={analytics.state || activeState}
          districtName={location?.district}
          locationName={location?.location_name}
          lat={location?.lat}
          lon={location?.lon}
          unitLabel={localizedActiveUnit}
          onBack={() => {
            setSelectedMandi(null)
            setSelectedMandiVariety(null)
          }}
          onSelectVariety={(varName) => setSelectedMandiVariety(varName)}
        />
      ) : isArecaNut ? (
        /* LEVEL 1: Areca Nut Main View (KPI cards + Cross-Mandi Selling Price Comparison directly below) */
        <>
          {/* Key Metric Highlights (15D Trend %, 15D High/Low, Top Mandi & Spread, Sell vs. Wait) */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-emerald-50 border border-emerald-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide">
                {t('markets_modal_price', 'Modal Price')}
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
                {analytics.best_mandi || t('markets_awaiting_sync', 'Awaiting Sync')}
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
                {mom.action_label || analytics.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-[11px] mt-1 opacity-85 truncate">
                {analytics.cross_mandi_comparison?.length
                  ? `${analytics.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                  : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
            </div>
          </div>

          {/* Cross-Mandi Selling Price Comparison (Today) — clickable rows open Level 2 Mandi Section */}
          <CrossMandiComparisonCard
            commodityName={analytics.commodity?.name || selectedCommodity}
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
            onSelectMandi={(mandiRow) => {
              setSelectedMandi(mandiRow)
              setSelectedMandiVariety(null)
            }}
          />
        </>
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
                {analytics.best_mandi || t('markets_awaiting_sync', 'Awaiting Sync')}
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
                {mom.action_label || analytics.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-[11px] mt-1 opacity-85 truncate">
                {analytics.cross_mandi_comparison?.length
                  ? `${analytics.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                  : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
            </div>
          </div>

          {/* ARECA NUT / VARIETY FILTER & BREAKDOWN */}
          <ArecaVarietySection
            commodityName={analytics.commodity?.name || selectedCommodity}
            availableVarieties={analytics.available_varieties}
            selectedVariety={selectedVariety}
            onSelectVariety={setSelectedVariety}
            varietyFallbackUsed={Boolean(analytics.variety_fallback_used)}
            unitLabel={localizedActiveUnit}
          />

          {/* PANEL 1: Past 15-30 Days Daily Trend (Default), Across APMCs, & 6-Year Trend */}
          <SeasonalPriceChart
            chartView={chartView}
            onChartViewChange={setChartView}
            dayWindow={dayWindow}
            onDayWindowChange={setDayWindow}
            stateName={localizedRegionTitle}
            unitLabel={localizedActiveUnit}
            crossMandiComparison={analytics.cross_mandi_comparison}
            daily30d={analytics.daily_30d}
            monthlyHistory={analytics.monthly_history}
            recordedHistory={analytics.recorded_history}
            recordedDatesCount={analytics.recorded_dates_count}
            firstRecordedDate={analytics.first_recorded_date}
            latestRecordedDate={analytics.latest_recorded_date}
            trackingNotice={analytics.tracking_notice}
            sellingAdvisory={analytics.selling_advisory}
            momentum15d={analytics.momentum_15d}
            priceForecast={analytics.price_forecast}
            dataSource={analytics.data_source}
            hasLiveSync={analytics.has_live_sync}
          />

          {/* PANEL 2: Cross-Mandi Selling Price Comparison + Interactive Drill-Down */}
          <CrossMandiComparisonCard
            commodityName={analytics.commodity?.name || selectedCommodity}
            displayCommodityName={displaySelectedCommodity}
            unitLabel={localizedActiveUnit}
            stateName={analytics.state || activeState}
            districtName={location?.district}
            locationName={location?.location_name}
            lat={location?.lat}
            lon={location?.lon}
            selectedVariety={selectedVariety}
            crossMandiComparison={analytics.cross_mandi_comparison}
            bestMandi={analytics.best_mandi}
            highestModalPrice={analytics.highest_modal_price}
            currentPrice={analytics.commodity?.current_price}
            dataSource={analytics.data_source}
            trackingNotice={analytics.tracking_notice}
          />

          {/* PANEL 3: Recorded Daily Price History (Real Synced Data) */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-purple-600" />
                  {t('markets_recorded_history_table_title', 'Recorded Daily Mandi Observations')}
                </h3>
                <p className="text-xs text-gray-500">
                  {t('markets_recorded_history_table_subtitle', 'Verified Agmarknet arrival dates stored in PostgreSQL')}
                </p>
              </div>
            </div>

            {analytics.recorded_dates_count < 2 && analytics.tracking_notice && (
              <div className="text-xs text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5 font-medium">
                {analytics.tracking_notice}
              </div>
            )}

            {recentDailyTableRows.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs sm:text-sm">
                  <thead>
                    <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                      <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_date', 'Date')}</th>
                      <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                      <th className="py-2.5 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                      <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                      <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_apmcs', 'APMCs')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {recentDailyTableRows.map((h, i) => (
                      <tr key={h.iso_date || h.day_offset} className="hover:bg-gray-50">
                        <td className="py-2.5 px-3 font-medium text-gray-700">
                          {formatHistoryDate(h.date)} {i === 0 ? <span className="text-emerald-600 text-xs font-bold ml-1">({t('markets_latest', 'Latest')})</span> : ''}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-500">
                          {h.min_price != null ? `${CURRENCY}${Number(h.min_price).toLocaleString('en-IN')}` : '—'}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-500">
                          {h.max_price != null ? `${CURRENCY}${Number(h.max_price).toLocaleString('en-IN')}` : '—'}
                        </td>
                        <td className="py-2.5 px-3 text-right font-bold text-emerald-800">
                          {h.modal_price != null ? `${CURRENCY}${Number(h.modal_price).toLocaleString('en-IN')}` : '—'}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-500 text-xs">{h.market_count || 1}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
