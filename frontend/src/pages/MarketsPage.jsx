import React, { useState, useEffect } from 'react'
import {
  BarChart2, TrendingUp, TrendingDown, Minus, Building2,
  Clock, Filter, ArrowRight, MapPin
} from 'lucide-react'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'
import VoiceSearchInput from '../components/VoiceSearchInput'
import SeasonalPriceChart from '../components/SeasonalPriceChart'

const CURRENCY = '₹'

const CATEGORY_FILTERS = [
  { id: 'all', key: 'markets_cat_all', fallback: 'All' },
  { id: 'fruits', key: 'markets_cat_fruits', fallback: 'Fruits' },
  { id: 'vegetables', key: 'markets_cat_vegetables', fallback: 'Vegetables' },
  { id: 'sugarcane_cash', key: 'markets_cat_sugarcane_cash', fallback: 'Sugarcane & Cash' },
  { id: 'grains_pulses', key: 'markets_cat_grains_pulses', fallback: 'Grains & Pulses' },
  { id: 'oilseeds_plantation', key: 'markets_cat_oilseeds_plantation', fallback: 'Oilseeds & Plantation' },
]

export default function MarketsPage({ defaultCommodity = 'Areca Nut (Chali)' }) {
  const { lang, t, getCommodityName, getStateName, getMonthLabel, getUnitLabel } = useI18n()
  const { location } = useLocationContext()
  const [commodities, setCommodities] = useState([])
  const [selectedCommodity, setSelectedCommodity] = useState(defaultCommodity)
  const [analytics, setAnalytics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [chartView, setChartView] = useState('apmc_comparison') // 'apmc_comparison' or 'recorded_history'
  const [activeCategory, setActiveCategory] = useState('all')
  const [search, setSearch] = useState('')

  const activeState = location?.state || 'Karnataka'

  // Load commodities list when location/state or language changes
  useEffect(() => {
    let active = true
    marketApi.getList(location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang)
      .then(res => {
        if (!active) return
        const list = res.data || []
        setCommodities(list)
        if (list.length > 0) {
          const exists = list.some(c => c.name.toLowerCase() === selectedCommodity.toLowerCase())
          if (!exists) {
            setSelectedCommodity(list[0].name)
          }
        }
      })
      .catch(() => {})
    return () => { active = false }
  }, [location?.state, location?.district, location?.location_name, location?.lat, location?.lon, lang])

  // Load analytics for selected commodity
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

  const filteredCommodities = commodities.filter(c => {
    const matchesCat = activeCategory === 'all' || c.category === activeCategory
    const q = search.trim().toLowerCase()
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
                {arrow} {CURRENCY}{c.current_price.toLocaleString('en-IN')}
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
      ) : (
        <>
          {/* Key Metric Highlights (Computed Dynamically from Real Fetched Mandi Records) */}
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
                {analytics.recorded_dates_count >= 2 ? (
                  <span className={`font-semibold ${analytics.commodity.trend === 'up' ? 'text-emerald-700' : analytics.commodity.trend === 'down' ? 'text-red-600' : 'text-gray-600'}`}>
                    {analytics.commodity.trend === 'up' ? '▲ +' : analytics.commodity.trend === 'down' ? '▼ -' : '— '}{Math.abs(analytics.commodity.change_pct)}%
                  </span>
                ) : (
                  <span className="text-emerald-700 font-medium">
                    {analytics.latest_recorded_date || t('markets_awaiting_sync', 'Awaiting Sync')}
                  </span>
                )}
                <span className="text-gray-500 font-medium">₹/{localizedActiveUnit}</span>
              </div>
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

            <div className="bg-amber-50 border border-amber-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-amber-800 uppercase tracking-wide">
                {t('markets_min_max_spread', 'Min–Max Spread')}
              </span>
              <p className="text-xl font-black text-amber-950 mt-1">
                {analytics.min_max_spread != null
                  ? `${CURRENCY}${analytics.min_max_spread.toLocaleString('en-IN')}`
                  : '—'}
              </p>
              <p className="text-[11px] text-amber-800 mt-1 truncate">
                {analytics.state_min_price != null && analytics.state_max_price != null
                  ? `${CURRENCY}${analytics.state_min_price.toLocaleString('en-IN')} – ${CURRENCY}${analytics.state_max_price.toLocaleString('en-IN')}`
                  : t('markets_no_spread_yet', 'Sync live rates to compute')}
              </p>
            </div>

            <div className="bg-purple-50 border border-purple-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-purple-800 uppercase tracking-wide">
                {t('markets_farmer_selling_advisory', 'Farmer Selling Advisory')}
              </span>
              <p className="text-sm font-bold text-purple-950 mt-1 truncate">
                {analytics.selling_advisory?.best_selling_window || t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
              <p className="text-[11px] text-purple-700 mt-1">
                {analytics.cross_mandi_comparison?.length
                  ? `${analytics.cross_mandi_comparison.length} ${t('markets_apmcs_reporting', 'APMC(s) reporting')}`
                  : t('markets_awaiting_sync', 'Awaiting Sync')}
              </p>
            </div>
          </div>

          {/* PANEL 1: Real APMC Comparison & Recorded Price History */}
          <SeasonalPriceChart
            chartView={chartView}
            onChartViewChange={setChartView}
            stateName={localizedRegionTitle}
            unitLabel={localizedActiveUnit}
            crossMandiComparison={analytics.cross_mandi_comparison}
            recordedHistory={analytics.recorded_history}
            recordedDatesCount={analytics.recorded_dates_count}
            firstRecordedDate={analytics.first_recorded_date}
            latestRecordedDate={analytics.latest_recorded_date}
            trackingNotice={analytics.tracking_notice}
            sellingAdvisory={analytics.selling_advisory}
            dataSource={analytics.data_source}
            hasLiveSync={analytics.has_live_sync}
          />

          {/* PANEL 2: Cross-Mandi Selling Price Comparison */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2">
                  <Building2 className="w-4 h-4 text-blue-600" />
                  {t('markets_cross_mandi_title', 'Cross-Mandi Selling Price Comparison (Today)')}
                </h3>
                <p className="text-xs text-gray-500">
                  {t('markets_cross_mandi_subtitle', 'Side-by-side selling prices across regional APMC markets for {commodity} (₹/{unit})')
                    .replace('{commodity}', displaySelectedCommodity)
                    .replace('{unit}', localizedActiveUnit)}
                </p>
              </div>
              <span className="text-xs bg-blue-100 text-blue-800 px-2.5 py-0.5 rounded-full font-semibold">
                {analytics.data_source || t('markets_agmarknet_badge', 'Agmarknet')}
              </span>
            </div>

            {!analytics.cross_mandi_comparison?.length ? (
              <div className="py-6 text-center text-xs text-gray-500">
                {analytics.tracking_notice || t('markets_no_mandi_records', 'No live APMC rates recorded yet for this crop in {state}.').replace('{state}', localizedRegionTitle)}
              </div>
            ) : (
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
                    {analytics.cross_mandi_comparison.map((m) => (
                      <tr
                        key={`${m.market_name}-${m.arrival_date}`}
                        className={`transition-colors ${m.is_highest ? 'bg-emerald-50/70 font-semibold' : 'hover:bg-gray-50'}`}
                      >
                        <td className="py-3 px-3">
                          <div className="flex items-center gap-1.5">
                            <span>{m.market_name}</span>
                            {m.is_highest && (
                              <span className="bg-emerald-600 text-white text-[10px] px-1.5 py-0.5 rounded font-bold">
                                {t('markets_top_rate', 'TOP RATE')}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-3 text-gray-500 text-xs">{m.district}</td>
                        <td className="py-3 px-3 text-right text-gray-600">{CURRENCY}{m.min_price.toLocaleString('en-IN')}</td>
                        <td className="py-3 px-3 text-right text-gray-600">{CURRENCY}{m.max_price.toLocaleString('en-IN')}</td>
                        <td className={`py-3 px-3 text-right text-base font-bold ${m.is_highest ? 'text-emerald-700' : 'text-gray-900'}`}>
                          {CURRENCY}{m.modal_price.toLocaleString('en-IN')}
                        </td>
                        <td className="py-3 px-3 text-right text-gray-500 text-xs">{m.arrival_date}</td>
                        <td className={`py-3 px-3 text-right text-xs font-semibold ${m.diff_from_base > 0 ? 'text-emerald-600' : m.diff_from_base < 0 ? 'text-red-500' : 'text-gray-400'}`}>
                          {m.diff_from_base > 0 ? `+${CURRENCY}${m.diff_from_base}` : m.diff_from_base < 0 ? `-${CURRENCY}${Math.abs(m.diff_from_base)}` : t('markets_base', 'Avg')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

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

            {analytics.two_week_history?.length > 0 && (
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
                    {analytics.two_week_history.map((h, i) => (
                      <tr key={h.iso_date || h.day_offset} className="hover:bg-gray-50">
                        <td className="py-2.5 px-3 font-medium text-gray-700">
                          {formatHistoryDate(h.date)} {i === 0 ? <span className="text-emerald-600 text-xs font-bold ml-1">({t('markets_latest', 'Latest')})</span> : ''}
                        </td>
                        <td className="py-2.5 px-3 text-right text-gray-500">{CURRENCY}{h.min_price.toLocaleString('en-IN')}</td>
                        <td className="py-2.5 px-3 text-right text-gray-500">{CURRENCY}{h.max_price.toLocaleString('en-IN')}</td>
                        <td className="py-2.5 px-3 text-right font-bold text-emerald-800">
                          {CURRENCY}{h.modal_price.toLocaleString('en-IN')}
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
