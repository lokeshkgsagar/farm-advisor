import React, { useState, useEffect } from 'react'
import {
  BarChart2, TrendingUp, TrendingDown, Minus, Building2,
  Calendar, Clock, Sparkles, Filter, Search, ArrowRight, MapPin, Package
} from 'lucide-react'
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis,
  Tooltip, CartesianGrid, Area, ComposedChart
} from 'recharts'
import { marketApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useLocationContext } from '../context/LocationContext'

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
  const [chartView, setChartView] = useState('seasonal_pattern') // 'seasonal_pattern' or 'six_year_trend'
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
  const byProducts = analytics?.by_products || analytics?.commodity?.by_products || []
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
    <div className="px-4 py-4 space-y-5 max-w-4xl mx-auto">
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
        <div className="relative w-full sm:w-64">
          <Search className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder={searchPlaceholderText}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 bg-gray-50 border border-gray-200 rounded-xl text-xs sm:text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />
        </div>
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
          {/* Key Metric Highlights */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-emerald-50 border border-emerald-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-emerald-800 uppercase tracking-wide">
                {activeUnit === 'tonne'
                  ? t('markets_frp_mill_rate', 'FRP / Mill Rate')
                  : t('markets_modal_price', 'Modal Price')}
              </span>
              <p className="text-2xl font-black text-emerald-950 mt-1">
                {CURRENCY}{analytics.commodity.current_price.toLocaleString('en-IN')}
              </p>
              <div className="flex items-center gap-1.5 mt-1 text-xs">
                <span className={`font-semibold ${analytics.commodity.trend === 'up' ? 'text-emerald-700' : analytics.commodity.trend === 'down' ? 'text-red-600' : 'text-gray-600'}`}>
                  {analytics.commodity.trend === 'up' ? '▲ +' : analytics.commodity.trend === 'down' ? '▼ -' : '— '}{Math.abs(analytics.commodity.change_pct)}%
                </span>
                <span className="text-gray-500 font-medium">₹/{localizedActiveUnit}</span>
              </div>
            </div>

            <div className="bg-blue-50 border border-blue-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-blue-800 uppercase tracking-wide">
                {t('markets_top_regional_mandi', 'Top Regional Mandi')}
              </span>
              <p className="text-base font-bold text-blue-950 mt-1 truncate">{analytics.best_mandi}</p>
              <p className="text-xs font-bold text-blue-700 mt-1">
                {CURRENCY}{analytics.highest_modal_price?.toLocaleString('en-IN')} /{localizedActiveUnit}
              </p>
            </div>

            <div className="bg-amber-50 border border-amber-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-amber-800 uppercase tracking-wide">
                {t('markets_peak_selling_cycle', 'Peak Selling Cycle')}
              </span>
              <p className="text-sm font-bold text-amber-950 mt-1">
                {analytics.peak_months?.length
                  ? analytics.peak_months.map(m => getMonthLabel(m)).join(', ')
                  : t('markets_seasonal', 'Seasonal')}
              </p>
              <p className="text-[11px] text-amber-700 mt-1">
                {t('markets_highest_yearly_margin', 'Highest yearly margin')}
              </p>
            </div>

            <div className="bg-purple-50 border border-purple-100 rounded-2xl p-4">
              <span className="text-[11px] font-bold text-purple-800 uppercase tracking-wide">
                {t('markets_warehouse_advisory', 'Warehouse Advisory')}
              </span>
              <p className="text-sm font-bold text-purple-950 mt-1">
                {analytics.selling_advisory?.best_selling_window}
              </p>
              <p className="text-[11px] text-purple-700 mt-1">
                {t('markets_recommended_sale_period', 'Recommended sale period')}
              </p>
            </div>
          </div>

          {/* BY-PRODUCTS & DERIVATIVES CARDS */}
          {byProducts.length > 0 && (
            <div className="bg-white rounded-2xl border border-amber-200 p-4 sm:p-5 shadow-sm space-y-3">
              <div className="flex items-center justify-between pb-2 border-b border-amber-100">
                <div>
                  <h3 className="font-bold text-gray-800 flex items-center gap-2 text-sm sm:text-base">
                    <Package className="w-4 h-4 text-amber-600" />
                    {t('markets_byproducts_title', 'By-Products & Value-Added Derivatives')} ({displaySelectedCommodity})
                  </h3>
                  <p className="text-xs text-gray-500">
                    {t('markets_byproducts_subtitle', 'Secondary processing rates & value-addition benchmarks across India')}
                  </p>
                </div>
                <span className="text-[11px] bg-amber-100 text-amber-800 px-2.5 py-0.5 rounded-full font-semibold">
                  {byProducts.length} {t('markets_derivatives_badge', 'Derivatives')}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                {byProducts.map((bp, idx) => (
                  <div key={idx} className="bg-amber-50/60 border border-amber-200 rounded-xl p-3 flex flex-col justify-between">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="font-bold text-gray-900 text-xs sm:text-sm leading-snug">{bp.name}</h4>
                        <span className="text-xs font-black text-emerald-700 whitespace-nowrap">
                          {CURRENCY}{Number(bp.price).toLocaleString('en-IN')}/{bp.unit_localized || getUnitLabel(bp.unit)}
                        </span>
                      </div>
                      {bp.note && (
                        <p className="text-[11px] text-gray-600 mt-1.5 leading-relaxed">{bp.note}</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* PANEL 1: 5-to-6 Year Seasonal Price Chart */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2">
                  <Calendar className="w-4 h-4 text-emerald-600" />
                  {t('markets_seasonal_chart_title', '5-to-6 Year Seasonal Price History (2021 – 2026)')}
                </h3>
                <p className="text-xs text-gray-500">
                  {t('markets_seasonal_chart_subtitle', 'Agmarknet monthly modal prices. Notice predictable seasonal peak and post-harvest glut drop months.')}
                </p>
              </div>

              {/* View Switcher */}
              <div className="flex items-center gap-1 bg-gray-100 p-1 rounded-xl text-xs self-start sm:self-auto">
                <button
                  onClick={() => setChartView('seasonal_pattern')}
                  className={`px-3 py-1 rounded-lg transition-colors font-medium ${
                    chartView === 'seasonal_pattern' ? 'bg-white shadow-sm text-emerald-800 font-bold' : 'text-gray-600'
                  }`}
                >
                  {t('markets_12m_curve', '12-Month Curve')}
                </button>
                <button
                  onClick={() => setChartView('six_year_trend')}
                  className={`px-3 py-1 rounded-lg transition-colors font-medium ${
                    chartView === 'six_year_trend' ? 'bg-white shadow-sm text-emerald-800 font-bold' : 'text-gray-600'
                  }`}
                >
                  {t('markets_6y_trend', 'Full 6-Year Trend')}
                </button>
              </div>
            </div>

            {/* Recharts Component */}
            <div className="w-full h-64 sm:h-72">
              <ResponsiveContainer width="100%" height="100%">
                {chartView === 'seasonal_pattern' ? (
                  <ComposedChart data={analytics.monthly_pattern} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} tickFormatter={(m) => getMonthLabel(m)} />
                    <YAxis tick={{ fontSize: 11 }} domain={['dataMin - 100', 'dataMax + 100']} />
                    <Tooltip
                      formatter={(val) => [`${CURRENCY}${Number(val).toLocaleString('en-IN')}`, t('markets_6y_avg_modal', '6-Year Average Modal')]}
                      labelFormatter={(l) => `${t('markets_month_label', 'Month')}: ${getMonthLabel(l)}`}
                      contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                    />
                    <Area type="monotone" dataKey="six_year_avg" fill="#ecfdf5" stroke="#10b981" strokeWidth={2} />
                    <Line type="monotone" dataKey="six_year_avg" stroke="#047857" strokeWidth={3} dot={{ r: 4, fill: '#047857' }} />
                  </ComposedChart>
                ) : (
                  <LineChart data={analytics.six_year_seasonal} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="label" tick={{ fontSize: 10 }} interval={5} tickFormatter={formatSeasonalLabel} />
                    <YAxis tick={{ fontSize: 11 }} domain={['dataMin - 150', 'dataMax + 150']} />
                    <Tooltip
                      formatter={(val, name, item) => [
                        `${CURRENCY}${Number(val).toLocaleString('en-IN')}`,
                        item.payload.is_peak
                          ? t('markets_peak_price_month', '🌟 Peak Price Month')
                          : item.payload.is_drop
                          ? t('markets_harvest_drop_month', '🔻 Harvest Drop Month')
                          : t('markets_modal_price_label', 'Modal Price')
                      ]}
                      labelFormatter={(l) => `${t('markets_date_label', 'Date')}: ${formatSeasonalLabel(l)}`}
                      contentStyle={{ borderRadius: '0.75rem', borderColor: '#cbd5e1', fontSize: '12px' }}
                    />
                    <Line type="monotone" dataKey="avg_price" stroke="#059669" strokeWidth={2.5} dot={false} />
                  </LineChart>
                )}
              </ResponsiveContainer>
            </div>

            {/* Peak & Drop Season Badges */}
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <span className="font-semibold text-gray-700">{t('markets_seasonal_peak_months', 'Seasonal Peak Months:')}</span>
              {analytics.peak_months?.map(m => (
                <span key={m} className="bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded-full font-bold">
                  ▲ {getMonthLabel(m)} ({t('markets_sell_window', 'Sell Window')})
                </span>
              ))}
              <span className="font-semibold text-gray-700 ml-2">{t('markets_seasonal_drop_months', 'Seasonal Drop Months:')}</span>
              {analytics.drop_months?.map(m => (
                <span key={m} className="bg-red-100 text-red-700 px-2 py-0.5 rounded-full font-medium">
                  ▼ {getMonthLabel(m)} ({t('markets_harvest_glut', 'Harvest Glut')})
                </span>
              ))}
            </div>

            {/* Actionable Advice Banner */}
            {analytics.selling_advisory && (
              <div className="bg-gradient-to-r from-emerald-50 to-teal-50 border border-emerald-200 rounded-xl p-4">
                <div className="flex items-start gap-2.5">
                  <Sparkles className="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="text-xs font-bold text-emerald-800 uppercase tracking-wide">
                      {t('markets_farmer_selling_advisory', 'Farmer Selling Advisory')}: {analytics.selling_advisory.headline}
                    </p>
                    <p className="text-xs text-gray-700 mt-2 leading-relaxed">
                      {analytics.selling_advisory.advice}
                    </p>
                    <div className="mt-2.5 flex flex-wrap gap-4 text-xs text-emerald-900 font-medium">
                      <span>📅 {t('markets_best_window', 'Best Window')}: <strong>{analytics.selling_advisory.best_selling_window}</strong></span>
                      <span>🏛️ {t('markets_storage_viability', 'Storage Viability')}: <strong>{analytics.selling_advisory.storage_feasibility}</strong></span>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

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
                {t('markets_agmarknet_badge', 'Agmarknet')}
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs sm:text-sm">
                <thead>
                  <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                    <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_apmc_market', 'APMC Market')}</th>
                    <th className="py-2.5 px-3">{t('markets_col_district', 'District')}</th>
                    <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                    <th className="py-2.5 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                    <th className="py-2.5 px-3 text-right font-bold">{t('markets_col_modal_price', 'Modal Price')}</th>
                    <th className="py-2.5 px-3 text-right">{t('markets_col_daily_arrivals', 'Daily Arrivals')}</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">{t('markets_col_diff_base', 'Diff vs Base')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {analytics.cross_mandi_comparison?.map((m) => (
                    <tr
                      key={m.market_name}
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
                      <td className="py-3 px-3 text-right text-gray-500 text-xs">{m.arrivals_tonnes} {t('markets_tonnes_short', 't')}</td>
                      <td className={`py-3 px-3 text-right text-xs font-semibold ${m.diff_from_base > 0 ? 'text-emerald-600' : m.diff_from_base < 0 ? 'text-red-500' : 'text-gray-400'}`}>
                        {m.diff_from_base > 0 ? `+${CURRENCY}${m.diff_from_base}` : m.diff_from_base < 0 ? `-${CURRENCY}${Math.abs(m.diff_from_base)}` : t('markets_base', 'Base')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* PANEL 3: Past 2-Week Daily Price History */}
          <div className="bg-white rounded-2xl border border-gray-200 p-4 sm:p-5 shadow-sm space-y-3">
            <div className="flex items-center justify-between pb-2 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-gray-800 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-purple-600" />
                  {t('markets_two_week_title', 'Past 2-Week Daily Price History (14 Days)')}
                </h3>
                <p className="text-xs text-gray-500">
                  {t('markets_two_week_subtitle', 'Daily price movement at {market}').replace('{market}', analytics.commodity.market)}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs sm:text-sm">
                <thead>
                  <tr className="bg-gray-50 text-gray-500 text-left uppercase text-[11px]">
                    <th className="py-2.5 px-3 rounded-l-lg">{t('markets_col_date', 'Date')}</th>
                    <th className="py-2.5 px-3 text-right">{t('markets_col_min_rate', 'Min Rate')}</th>
                    <th className="py-2.5 px-3 text-right">{t('markets_col_max_rate', 'Max Rate')}</th>
                    <th className="py-2.5 px-3 text-right font-bold rounded-r-lg">{t('markets_col_modal_price', 'Modal Price')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {analytics.two_week_history?.map((h, i) => (
                    <tr key={h.day_offset} className="hover:bg-gray-50">
                      <td className="py-2.5 px-3 font-medium text-gray-700">
                        {formatHistoryDate(h.date)} {i === 0 ? <span className="text-emerald-600 text-xs font-bold ml-1">({t('markets_today', 'Today')})</span> : ''}
                      </td>
                      <td className="py-2.5 px-3 text-right text-gray-500">{CURRENCY}{h.min_price.toLocaleString('en-IN')}</td>
                      <td className="py-2.5 px-3 text-right text-gray-500">{CURRENCY}{h.max_price.toLocaleString('en-IN')}</td>
                      <td className="py-2.5 px-3 text-right font-bold text-emerald-800">
                        {CURRENCY}{h.modal_price.toLocaleString('en-IN')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
