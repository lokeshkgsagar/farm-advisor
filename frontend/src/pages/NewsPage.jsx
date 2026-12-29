import React, { useState, useEffect, useRef } from 'react'
import {
  Newspaper, TrendingUp, Tractor, CloudRain, Tag, Landmark,
  ShieldCheck, Gauge, Sparkles, SunMedium, Clock,
  ArrowRight, CheckCircle2, Filter, Volume2, ExternalLink,
  Trophy, MapPin, PhoneCall
} from 'lucide-react'
import api, { newsApi, successRatesApi } from '../api/client'
import { useLocationContext } from '../context/LocationContext'
import { useI18n } from '../context/I18nContext'
import SuccessRateBadge from '../components/SuccessRateBadge'
import VoiceSearchInput from '../components/VoiceSearchInput'

const CATEGORY_ICONS = {
  TrendingUp: TrendingUp,
  Tractor: Tractor,
  CloudRain: CloudRain,
  Tag: Tag,
  Landmark: Landmark,
  ShieldCheck: ShieldCheck,
  Gauge: Gauge,
  Sparkles: Sparkles,
  SunMedium: SunMedium,
}

const BADGE_COLORS = {
  emerald: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  blue:    'bg-blue-100 text-blue-800 border-blue-200',
  sky:     'bg-sky-100 text-sky-800 border-sky-200',
  rose:    'bg-rose-100 text-rose-800 border-rose-200',
  purple:  'bg-purple-100 text-purple-800 border-purple-200',
  amber:   'bg-amber-100 text-amber-800 border-amber-200',
  teal:    'bg-teal-100 text-teal-800 border-teal-200',
  indigo:  'bg-indigo-100 text-indigo-800 border-indigo-200',
  yellow:  'bg-yellow-100 text-yellow-800 border-yellow-200',
}

function getFallbackThumb(article) {
  const topicId = Number(article?.topic || article?.category_id || 1)
  const clamped = Number.isFinite(topicId) && topicId >= 1 && topicId <= 9 ? topicId : 1
  return article?.fallback_image_url || `/news-thumbs/topic-${clamped}.jpg`
}

function getThumbSrc(article) {
  return article?.image_url || getFallbackThumb(article)
}

function handleThumbError(e, article) {
  const img = e.currentTarget
  if (img.dataset.fallbackApplied === '1') return
  img.dataset.fallbackApplied = '1'
  img.src = getFallbackThumb(article)
}

function normalizeCompareText(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function isPlaceholderText(text) {
  const trimmed = String(text || '').trim().toLowerCase()
  if (!trimmed) return true
  return (
    trimmed.includes('open the original article') ||
    trimmed.includes('open original article') ||
    trimmed.includes('source:') ||
    trimmed.includes('topic:') ||
    (trimmed.includes('reported by') && trimmed.includes('original article'))
  )
}

function getCleanSummary(article) {
  const raw = String(article?.summary || '').trim()
  if (!raw) return ''
  const kept = raw
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter((s) => s && !isPlaceholderText(s))
  const joined = kept.join(' ').trim()
  return isPlaceholderText(joined) ? '' : joined
}

function getCleanTakeaways(article, cleanSummaryOverride) {
  const raw = Array.isArray(article?.key_takeaways) ? article.key_takeaways : []
  const summaryNorm = normalizeCompareText(
    cleanSummaryOverride !== undefined ? cleanSummaryOverride : getCleanSummary(article)
  )
  const seen = new Set()
  const out = []
  for (const item of raw) {
    const text = String(item || '').trim()
    if (!text || isPlaceholderText(text)) continue
    const norm = normalizeCompareText(text)
    if (!norm || seen.has(norm)) continue
    if (summaryNorm && norm === summaryNorm) continue
    seen.add(norm)
    out.push(text)
  }
  return out
}

function getDistinctContent(article, cleanSummaryOverride) {
  const rawContent = String(article?.content || '').trim()
  if (!rawContent || isPlaceholderText(rawContent)) return ''
  const contentNorm = normalizeCompareText(rawContent)
  const summaryNorm = normalizeCompareText(
    cleanSummaryOverride !== undefined ? cleanSummaryOverride : getCleanSummary(article)
  )
  if (!contentNorm) return ''
  if (
    summaryNorm &&
    (contentNorm === summaryNorm ||
      summaryNorm.includes(contentNorm) ||
      contentNorm.includes(summaryNorm))
  ) {
    return ''
  }
  return rawContent
}

function buildGroundedVoicePrompt(article, fallbackState) {
  const title = String(article?.title || '').trim()
  const scopeLabel =
    article?.scope === 'central' || article?.state === 'All India'
      ? 'All India (Central)'
      : (article?.state || fallbackState || 'India')
  const summary = getCleanSummary(article)
  const takeaways = getCleanTakeaways(article, summary)

  const lines = [
    'Give me clear, practical farmer takeaways from this agri news update in simple spoken language so I do not need to read the original article myself.',
    'Explain what changed, any amounts, rates, dates, or eligibility, and the exact next steps I should take.',
  ]
  if (title) lines.push(`Headline: ${title}`)
  lines.push(`Region/Scope: ${scopeLabel}`)
  if (summary) lines.push(`Summary: ${summary}`)
  if (takeaways.length > 0) {
    lines.push(`Key Takeaways: ${takeaways.map((tk, i) => `${i + 1}) ${tk}`).join(' ')}`)
  }
  return lines.join('\n')
}

function renderScopeBadge(article, fallbackState) {
  const isState =
    article?.scope === 'state' ||
    (article?.scope !== 'central' && Boolean(article?.state) && article.state !== 'All India')
  if (isState) {
    const label = article?.state && article.state !== 'All India'
      ? article.state
      : (fallbackState || 'State')
    return (
      <span
        className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-700/95 text-white border border-emerald-300/70 shadow-sm backdrop-blur-sm"
      >
        <span aria-hidden="true">📍</span>
        <span className="truncate max-w-[140px]">{label}</span>
      </span>
    )
  }
  return (
    <span
      className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-blue-700/95 text-white border border-blue-300/70 shadow-sm backdrop-blur-sm"
    >
      <span aria-hidden="true">🇮🇳</span>
      <span>All India</span>
    </span>
  )
}

function NewsSkeletonGrid() {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4" aria-busy="true" aria-label="Loading curated news">
      {Array.from({ length: 6 }).map((_, idx) => (
        <div
          key={idx}
          className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm animate-pulse"
        >
          <div className="w-full h-44 bg-gray-200 rounded-t-xl" />
          <div className="p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="h-5 w-40 bg-purple-100 rounded-full" />
              <div className="h-4 w-16 bg-gray-100 rounded-full" />
            </div>
            <div className="space-y-2 pt-1">
              <div className="h-4 w-full bg-gray-200 rounded" />
              <div className="h-4 w-3/4 bg-gray-200 rounded" />
            </div>
            <div className="space-y-1.5">
              <div className="h-3 w-full bg-gray-100 rounded" />
              <div className="h-3 w-5/6 bg-gray-100 rounded" />
            </div>
            <div className="bg-gray-50 rounded-xl p-2.5 space-y-1.5">
              <div className="h-2.5 w-24 bg-gray-200 rounded" />
              <div className="h-3 w-11/12 bg-gray-100 rounded" />
              <div className="h-3 w-4/5 bg-gray-100 rounded" />
            </div>
            <div className="pt-3 border-t border-gray-100 flex items-center justify-between">
              <div className="h-3 w-28 bg-gray-100 rounded" />
              <div className="h-5 w-20 bg-purple-50 rounded-lg" />
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

export default function NewsPage({ onAskVoice }) {
  const { location } = useLocationContext()
  const { lang, t } = useI18n()

  const activeLocation = location?.district || location?.location_name || location?.name || ''
  const activeState = location?.state || ''
  const activeDistrict = location?.district || location?.location_name || ''

  const [categories, setCategories] = useState([])
  const [selectedCatId, setSelectedCatId] = useState(null) // null = all
  const [scope, setScope] = useState('all') // 'all' | 'state' | 'central'
  const [scopeCounts, setScopeCounts] = useState(null)
  const [articles, setArticles] = useState([])
  const [resolvedState, setResolvedState] = useState(activeState)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [activeArticleModal, setActiveArticleModal] = useState(null)
  const [briefLoadingId, setBriefLoadingId] = useState(null)
  const briefAbortRef = useRef(null)

  // Live Field-Tested Leaderboard State (Category 8: Quality Reviews of Agri Products)
  const [leaderboardItems, setLeaderboardItems] = useState([])
  const [leaderboardLoading, setLeaderboardLoading] = useState(false)
  const [leaderboardFilter, setLeaderboardFilter] = useState('all')
  const [districtOnly, setDistrictOnly] = useState(false)

  // Abort any in-flight brief fetch on unmount
  useEffect(() => {
    return () => {
      if (briefAbortRef.current) {
        briefAbortRef.current.abort()
        briefAbortRef.current = null
      }
    }
  }, [])

  // Close open article modal and clear stale scope counts when location or language changes
  useEffect(() => {
    if (briefAbortRef.current) {
      briefAbortRef.current.abort()
      briefAbortRef.current = null
    }
    setBriefLoadingId(null)
    setActiveArticleModal(null)
    setScopeCounts(null)
  }, [activeLocation, activeState, lang])

  // Fetch location-, scope-, and language-aware articles & categories
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)

    api
      .get('/news/', {
        params: {
          category_id: selectedCatId || undefined,
          search: search || undefined,
          ...(activeLocation ? { location: activeLocation } : {}),
          ...(activeState ? { state: activeState } : {}),
          ...(lang ? { lang } : {}),
          scope,
        },
        signal: controller.signal,
        timeout: 35000,
      })
      .then((res) => {
        setArticles(res.data?.articles || [])
        if (Array.isArray(res.data?.categories)) {
          setCategories(res.data.categories)
        }
        if (res.data?.state) {
          setResolvedState(res.data.state)
        }
        if (res.data?.scope_counts && typeof res.data.scope_counts === 'object') {
          setScopeCounts(res.data.scope_counts)
        }
        setLoading(false)
      })
      .catch((err) => {
        if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') {
          return
        }
        setLoading(false)
      })

    return () => controller.abort()
  }, [selectedCatId, search, activeLocation, activeState, lang, scope])

  // Fetch Field-Tested Success Leaderboard when Quality Reviews tab (id=8) is active
  useEffect(() => {
    if (selectedCatId !== 8) return
    setLeaderboardLoading(true)
    const params = {
      limit: 20,
      ...(districtOnly && activeDistrict ? { district: activeDistrict } : {}),
      ...(leaderboardFilter === 'service_provider'
        ? { entity_type: 'service_provider' }
        : leaderboardFilter !== 'all'
          ? { category: leaderboardFilter }
          : {}),
      ...(search.trim() ? { q: search.trim() } : {}),
    }
    successRatesApi
      .getSuccessRates(params)
      .then((res) => {
        setLeaderboardItems(res.data?.items || [])
        setLeaderboardLoading(false)
      })
      .catch(() => setLeaderboardLoading(false))
  }, [selectedCatId, leaderboardFilter, districtOnly, activeDistrict, search])

  const renderCatIcon = (iconName, className = 'w-4 h-4') => {
    const Comp = CATEGORY_ICONS[iconName] || Newspaper
    return <Comp className={className} />
  }

  const triggerVoiceWithPrompt = (prompt) => {
    if (onAskVoice) {
      onAskVoice(prompt)
    } else {
      window.dispatchEvent(new CustomEvent('farmAdvisor:voiceQuery', { detail: { prompt } }))
    }
  }

  const closeArticleModal = () => {
    if (briefAbortRef.current) {
      briefAbortRef.current.abort()
      briefAbortRef.current = null
    }
    setBriefLoadingId(null)
    setActiveArticleModal(null)
  }

  const openArticleModal = (article) => {
    if (!article) return
    if (briefAbortRef.current) {
      briefAbortRef.current.abort()
      briefAbortRef.current = null
    }
    setActiveArticleModal(article)

    const cleanTakeaways = getCleanTakeaways(article)
    const shouldFetchBrief =
      article.id != null &&
      article.is_live !== false &&
      (Boolean(article.needs_brief) || cleanTakeaways.length < 3)

    if (!shouldFetchBrief) {
      setBriefLoadingId(null)
      return
    }

    const targetId = article.id
    const controller = new AbortController()
    briefAbortRef.current = controller
    setBriefLoadingId(targetId)

    newsApi
      .getBrief(targetId, { lang }, controller.signal)
      .then((res) => {
        const brief = res?.data
        if (!brief || controller.signal.aborted) return
        const patch = {
          ...(brief.title ? { title: brief.title } : {}),
          ...(brief.summary ? { summary: brief.summary } : {}),
          ...(Array.isArray(brief.key_takeaways) ? { key_takeaways: brief.key_takeaways } : {}),
          ...(brief.source ? { source: brief.source } : {}),
          ...(brief.source_url ? { source_url: brief.source_url } : {}),
          ...(brief.state ? { state: brief.state } : {}),
          ...(brief.scope ? { scope: brief.scope } : {}),
          needs_brief: false,
          enriched: Boolean(brief.enriched),
        }
        setActiveArticleModal((prev) =>
          prev && String(prev.id) === String(targetId) ? { ...prev, ...patch } : prev
        )
        setArticles((prev) =>
          prev.map((item) =>
            String(item.id) === String(targetId) ? { ...item, ...patch } : item
          )
        )
        setBriefLoadingId((prev) => (String(prev) === String(targetId) ? null : prev))
      })
      .catch((err) => {
        if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') {
          return
        }
        setBriefLoadingId((prev) => (String(prev) === String(targetId) ? null : prev))
      })
  }

  const stateForSubtitle = activeState || resolvedState || 'Karnataka'
  const placeLabel = activeLocation
    ? (stateForSubtitle && !activeLocation.toLowerCase().includes(stateForSubtitle.toLowerCase())
        ? `${activeLocation}, ${stateForSubtitle}`
        : activeLocation)
    : stateForSubtitle

  const formatReadTime = (article) => {
    if (article?.read_time_minutes) {
      return `${article.read_time_minutes} ${t('news_min_read', 'min read')}`
    }
    if (article?.read_time) {
      const match = String(article.read_time).match(/^(\d+)/)
      if (match) {
        return `${match[1]} ${t('news_min_read', 'min read')}`
      }
      return article.read_time
    }
    return `3 ${t('news_min_read', 'min read')}`
  }

  return (
    <div className="px-4 py-4 space-y-5 max-w-4xl mx-auto">
      {/* Header */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-purple-100 flex items-center justify-center text-purple-700 shrink-0">
            <Newspaper className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base sm:text-lg font-bold text-gray-800">
              {t('news_header_title', 'Agri-Only Curated News & Insights')}
            </h1>
            <p className="text-xs text-gray-500">
              {t('news_header_subtitle', 'Strictly 9 Essential Farm Topics for {place} Farmers').replace('{place}', placeLabel)}
            </p>
          </div>
        </div>

        {/* Search */}
        <VoiceSearchInput
          value={search}
          onChange={setSearch}
          placeholder={t('news_search_placeholder', 'Search news & schemes...')}
          className="w-full sm:w-64 sm:shrink-0"
          inputClassName="py-1.5 focus:ring-purple-500"
        />
      </div>

      {/* COMPACT 3-BUTTON SCOPE TOGGLE */}
      <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="News scope filter">
        {[
          {
            value: 'all',
            label: t('news_scope_all', 'All News'),
            count: scopeCounts?.all,
            activeClass: 'bg-purple-700 text-white border-purple-800 shadow-sm',
            badgeActiveClass: 'bg-purple-900 text-white',
          },
          {
            value: 'state',
            label: t('news_scope_state', '{state} News').replace(
              '{state}',
              resolvedState || activeState || 'My State'
            ),
            count: scopeCounts?.state,
            activeClass: 'bg-emerald-700 text-white border-emerald-800 shadow-sm',
            badgeActiveClass: 'bg-emerald-900 text-white',
          },
          {
            value: 'central',
            label: t('news_scope_central', 'All India (Central)'),
            count: scopeCounts?.central,
            activeClass: 'bg-blue-700 text-white border-blue-800 shadow-sm',
            badgeActiveClass: 'bg-blue-900 text-white',
          },
        ].map((opt) => {
          const isActive = scope === opt.value
          return (
            <button
              key={opt.value}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => setScope(opt.value)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border transition-all ${
                isActive
                  ? opt.activeClass
                  : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
              }`}
            >
              <span>{opt.label}</span>
              {typeof opt.count === 'number' && (
                <span
                  className={`text-[10px] px-1.5 py-0.2 rounded-full font-bold ${
                    isActive ? opt.badgeActiveClass : 'bg-gray-100 text-gray-600'
                  }`}
                >
                  {opt.count}
                </span>
              )}
            </button>
          )
        })}
      </div>

      {/* STRICT 9 CATEGORY FILTER PILLS */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wider text-gray-500 flex items-center gap-1.5">
            <Filter className="w-3.5 h-3.5 text-purple-600" />
            {t('news_select_topic', 'Select Agricultural Topic')} ({categories.length || 9})
          </span>
          {selectedCatId && (
            <button
              onClick={() => setSelectedCatId(null)}
              className="text-xs text-purple-600 font-semibold hover:underline"
            >
              {t('news_show_all_topics', 'Show All Topics')}
            </button>
          )}
        </div>

        <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar">
          <button
            onClick={() => setSelectedCatId(null)}
            className={`flex-shrink-0 px-3 py-2 rounded-xl text-xs font-semibold transition-all border ${
              selectedCatId === null
                ? 'bg-purple-700 text-white border-purple-800 shadow-sm'
                : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
            }`}
          >
            {t('news_all_9_topics', 'All 9 Topics')}
          </button>

          {categories.map((cat) => {
            const isSelected = selectedCatId === cat.id
            const catLabel = t(`news_cat_${cat.id}`, cat.name)
            return (
              <button
                key={cat.id}
                onClick={() => setSelectedCatId(cat.id)}
                className={`flex-shrink-0 flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium transition-all border ${
                  isSelected
                    ? 'bg-purple-700 text-white border-purple-800 shadow-sm font-semibold'
                    : 'bg-white text-gray-700 border-gray-200 hover:bg-purple-50 hover:border-purple-200'
                }`}
              >
                <span className={isSelected ? 'text-white' : 'text-purple-600'}>
                  {renderCatIcon(cat.icon, 'w-3.5 h-3.5')}
                </span>
                <span>{catLabel}</span>
                <span className={`text-[10px] px-1.5 py-0.2 rounded-full ${
                  isSelected ? 'bg-purple-900 text-white' : 'bg-gray-100 text-gray-500'
                }`}>
                  {cat.article_count}
                </span>
              </button>
            )
          })}
        </div>
      </div>

      {/* FIELD-TESTED PRODUCT & SERVICE SUCCESS LEADERBOARD (Category 8) */}
      {selectedCatId === 8 && (
        <div className="bg-gradient-to-br from-indigo-50 via-white to-emerald-50 rounded-2xl border border-indigo-200 p-4 sm:p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shrink-0">
                <Trophy className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-sm sm:text-base font-bold text-gray-900">
                  Field-Tested Product & Service Success Leaderboard
                </h2>
                <p className="text-xs text-gray-600">
                  Ranked by 60% Farmer Expense-Verified Reviews · 25% Shop Sales Logs · 15% Provider Completion
                </p>
              </div>
            </div>

            {activeDistrict && (
              <button
                type="button"
                onClick={() => setDistrictOnly((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors self-start sm:self-center ${
                  districtOnly
                    ? 'bg-indigo-600 text-white border-indigo-700'
                    : 'bg-white text-indigo-800 border-indigo-200 hover:bg-indigo-50'
                }`}
              >
                <MapPin className="w-3.5 h-3.5" />
                <span>{districtOnly ? `Filtered: ${activeDistrict}` : `Focus: ${activeDistrict}`}</span>
              </button>
            )}
          </div>

          <div className="flex gap-1.5 overflow-x-auto pb-1 no-scrollbar">
            {[
              { id: 'all', label: 'All Top Rated' },
              { id: 'water_pump', label: 'Water Pumps' },
              { id: 'machinery', label: 'Machinery & Tillers' },
              { id: 'tools', label: 'Tools & Sprayers' },
              { id: 'service_provider', label: 'Service Providers' },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setLeaderboardFilter(tab.id)}
                className={`flex-shrink-0 px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
                  leaderboardFilter === tab.id
                    ? 'bg-indigo-700 text-white border-indigo-800'
                    : 'bg-white text-gray-700 border-gray-200 hover:bg-indigo-50'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {leaderboardLoading ? (
            <div className="p-8 text-center text-xs text-gray-500">Loading live field rankings…</div>
          ) : leaderboardItems.length === 0 ? (
            <div className="bg-white rounded-xl border border-indigo-100 p-6 text-center text-xs text-gray-500 space-y-2">
              <p>No rated items found for {districtOnly ? activeDistrict : 'this filter'} yet.</p>
              {districtOnly && (
                <button
                  type="button"
                  onClick={() => setDistrictOnly(false)}
                  className="text-indigo-700 font-bold underline"
                >
                  Show All Regional & Pan-India Rankings
                </button>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {leaderboardItems.slice(0, 8).map((item, idx) => (
                <div
                  key={item.id}
                  className="bg-white rounded-xl border border-indigo-100 p-3.5 shadow-2xs flex flex-col justify-between gap-2.5"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className={`w-6 h-6 rounded-full text-[11px] font-bold flex items-center justify-center shrink-0 ${
                          idx === 0
                            ? 'bg-amber-400 text-amber-950'
                            : idx === 1
                              ? 'bg-gray-200 text-gray-800'
                              : idx === 2
                                ? 'bg-orange-200 text-orange-900'
                                : 'bg-indigo-50 text-indigo-700'
                        }`}>
                          #{idx + 1}
                        </span>
                        <div className="min-w-0">
                          <h3 className="font-bold text-gray-900 text-xs sm:text-sm truncate">
                            {item.name}
                          </h3>
                          <p className="text-[11px] text-gray-500 truncate">
                            {item.district}, {item.state} · {item.category.replace('_', ' ')}
                          </p>
                        </div>
                      </div>
                      <SuccessRateBadge
                        rate={item.success_rate_pct}
                        totalReviews={item.total_reviews}
                        complaintCount={item.complaint_count}
                      />
                    </div>

                    {item.top_tags?.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {item.top_tags.slice(0, 3).map((tg, tIdx) => (
                          <span
                            key={tIdx}
                            className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-semibold"
                          >
                            {tg}
                          </span>
                        ))}
                      </div>
                    )}

                    {item.recent_reviews?.[0]?.comment_text && (
                      <p className="text-[11px] text-gray-600 italic line-clamp-2 bg-gray-50 rounded-lg px-2.5 py-1.5">
                        "{item.recent_reviews[0].comment_text}"
                      </p>
                    )}
                  </div>

                  <div className="pt-2 border-t border-gray-100 flex items-center justify-between text-[11px]">
                    <span className="text-gray-500 font-medium">
                      {item.farmer_verified_count} farmer · {item.complaint_count} complaints
                    </span>
                    <div className="flex items-center gap-2">
                      {item.contact_phone && (
                        <a
                          href={`tel:${item.contact_phone.replace(/\s+/g, '')}`}
                          className="inline-flex items-center gap-1 text-emerald-700 font-bold hover:underline"
                        >
                          <PhoneCall className="w-3 h-3" /> Call
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => triggerVoiceWithPrompt(`Success rate and farmer reviews of ${item.name}`)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 font-semibold"
                      >
                        <Volume2 className="w-3 h-3" /> {t('news_ask_voice', 'Ask Voice')}
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ARTICLES LIST */}
      {loading ? (
        <NewsSkeletonGrid />
      ) : articles.length === 0 ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-12 text-center text-gray-400 space-y-2">
          <p className="text-sm font-semibold text-gray-600">
            {t('news_no_results', 'No articles found matching your filter.')}
          </p>
          <button
            onClick={() => { setSelectedCatId(null); setSearch(''); setScope('all') }}
            className="text-xs text-purple-600 font-medium underline"
          >
            {t('news_reset_filters', 'Reset Filters')}
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {articles.map((article) => {
            const badgeClass = BADGE_COLORS[article.badge_color] || BADGE_COLORS.emerald
            const cardCatName = t(`news_cat_${article.category_id}`, article.category_name)
            const cardSummary = getCleanSummary(article)
            const cardTakeaways = getCleanTakeaways(article, cardSummary)
            return (
              <article
                key={article.id}
                onClick={() => openArticleModal(article)}
                className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm hover:shadow-md hover:border-purple-300 transition-all cursor-pointer flex flex-col justify-between group"
              >
                <div>
                  {/* 16:9 Thumbnail Banner */}
                  <div className="w-full h-44 bg-gray-100 overflow-hidden rounded-t-xl relative">
                    <div className="absolute top-2.5 left-2.5 z-10 pointer-events-none">
                      {renderScopeBadge(article, resolvedState || activeState)}
                    </div>
                    <img
                      src={getThumbSrc(article)}
                      alt={article.title}
                      className="object-cover w-full h-44 rounded-t-xl group-hover:scale-[1.03] transition-transform duration-300"
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      onError={(e) => handleThumbError(e, article)}
                    />
                  </div>

                  <div className="p-5 pb-0">
                    {/* Category Pill & Read Time */}
                    <div className="flex items-center justify-between gap-2 mb-2.5">
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${badgeClass} flex items-center gap-1.5 min-w-0`}>
                        {renderCatIcon(article.icon, 'w-3 h-3 shrink-0')}
                        <span className="truncate max-w-[190px]">{cardCatName}</span>
                      </span>
                      <span className="text-[11px] text-gray-400 flex items-center gap-1 shrink-0">
                        <Clock className="w-3 h-3" /> {formatReadTime(article)}
                      </span>
                    </div>

                    {/* Title */}
                    <h3 className="font-bold text-gray-800 text-sm sm:text-base leading-snug group-hover:text-purple-700 transition-colors">
                      {article.title}
                    </h3>
                    {lang === 'kn' && article.title_kannada && article.title_kannada !== article.title && (
                      <p className="text-xs font-semibold text-purple-900 mt-1 line-clamp-1">
                        {article.title_kannada}
                      </p>
                    )}

                    {/* Summary */}
                    {cardSummary && (
                      <p className="text-xs text-gray-600 mt-2 line-clamp-2 leading-relaxed">
                        {cardSummary}
                      </p>
                    )}

                    {/* Key Takeaways Preview */}
                    {cardTakeaways.length > 0 ? (
                      <div className="mt-3 bg-gray-50 rounded-xl p-2.5 space-y-1">
                        <p className="text-[10px] font-bold uppercase text-gray-500 tracking-wider">
                          {t('news_key_takeaways', 'KEY TAKEAWAYS')}:
                        </p>
                        {cardTakeaways.slice(0, 2).map((takeaway, idx) => (
                          <div key={idx} className="flex items-start gap-1.5 text-xs text-gray-700">
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0 mt-0.5" />
                            <span className="line-clamp-1">{takeaway}</span>
                          </div>
                        ))}
                      </div>
                    ) : article.is_live !== false ? (
                      <p className="mt-3 text-[11px] font-medium text-purple-600/90 bg-purple-50/70 border border-purple-100 rounded-lg px-2.5 py-1.5">
                        {t('news_tap_read_brief', 'Tap Read -> for instant farmer summary & takeaways')}
                      </p>
                    ) : null}
                  </div>
                </div>

                {/* Footer */}
                <div className="mx-5 mb-5 mt-4 pt-3 border-t border-gray-100 flex items-center justify-between gap-2 text-xs text-gray-400">
                  <div className="min-w-0 truncate">
                    <span className="font-medium text-gray-500">{article.source}</span>
                    {article.published_date && (
                      <span className="text-gray-400"> · {article.published_date}</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {(article.voice_query_prompt || article.title) && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          triggerVoiceWithPrompt(buildGroundedVoicePrompt(article, resolvedState || activeState))
                        }}
                        className="px-2.5 py-1 rounded-lg bg-purple-50 text-purple-700 hover:bg-purple-100 font-semibold flex items-center gap-1 text-[11px]"
                        title={t('news_ask_voice_lang', 'Ask Voice Advisor in My Language')}
                      >
                        <Volume2 className="w-3.5 h-3.5" />
                        <span>{t('news_ask_voice', 'Ask Voice')}</span>
                      </button>
                    )}
                    <span className="flex items-center gap-1 font-semibold text-purple-600 group-hover:translate-x-1 transition-transform">
                      {t('news_read_more', 'Read')} <ArrowRight className="w-3.5 h-3.5" />
                    </span>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}

      {/* ARTICLE DETAIL MODAL */}
      {activeArticleModal && (() => {
        const modalSummary = getCleanSummary(activeArticleModal)
        const modalTakeaways = getCleanTakeaways(activeArticleModal, modalSummary)
        const modalDistinctContent = getDistinctContent(activeArticleModal, modalSummary)
        const isBriefLoading =
          briefLoadingId != null && String(briefLoadingId) === String(activeArticleModal.id)
        return (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/70 backdrop-blur-sm p-0 sm:p-4">
          <div className="w-full sm:max-w-2xl bg-white rounded-t-3xl sm:rounded-2xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden">
            {/* Modal Header */}
            <div className="px-5 py-4 bg-purple-800 text-white flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0 flex-wrap">
                {renderScopeBadge(activeArticleModal, resolvedState || activeState)}
                <span className="text-xs font-bold uppercase tracking-wider text-purple-200 truncate">
                  {t(`news_cat_${activeArticleModal.category_id}`, activeArticleModal.category_name)}
                </span>
              </div>
              <button
                onClick={closeArticleModal}
                className="p-1 rounded-full text-white/80 hover:text-white hover:bg-white/10 shrink-0"
              >
                ✕
              </button>
            </div>

            {/* Modal Body */}
            <div className="overflow-y-auto">
              {/* Thumbnail Banner */}
              <div className="w-full h-52 sm:h-60 bg-gray-100 overflow-hidden">
                <img
                  src={getThumbSrc(activeArticleModal)}
                  alt={activeArticleModal.title}
                  className="object-cover w-full h-full"
                  referrerPolicy="no-referrer"
                  onError={(e) => handleThumbError(e, activeArticleModal)}
                />
              </div>

              <div className="p-5 sm:p-6 space-y-4">
              <div>
                <span className="text-xs text-gray-400">
                  {activeArticleModal.published_date} · {activeArticleModal.source} · {formatReadTime(activeArticleModal)}
                </span>
                <h2 className="text-lg sm:text-xl font-bold text-gray-900 mt-1">
                  {activeArticleModal.title}
                </h2>
                {lang === 'kn' && activeArticleModal.title_kannada && activeArticleModal.title_kannada !== activeArticleModal.title && (
                  <p className="text-sm font-semibold text-purple-900 mt-1">
                    {activeArticleModal.title_kannada}
                  </p>
                )}
              </div>

              {modalSummary && (
                <div className="bg-purple-50 border border-purple-100 rounded-xl p-3.5 space-y-1">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-purple-700">
                    {t('news_at_a_glance', 'At-a-Glance Summary')}
                  </p>
                  <p className="text-xs sm:text-sm text-purple-950 font-medium leading-relaxed">
                    {modalSummary}
                  </p>
                </div>
              )}

              {modalDistinctContent && (
                <div className="text-sm text-gray-700 leading-relaxed space-y-2">
                  <p>{modalDistinctContent}</p>
                </div>
              )}

              {(isBriefLoading || modalTakeaways.length > 0) && (
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4 space-y-2">
                  <p className="text-xs font-bold text-emerald-800 uppercase tracking-wide">
                    {t('news_action_points', 'Farmer Action Points:')}
                  </p>
                  {isBriefLoading ? (
                    <div className="space-y-2 pt-0.5 animate-pulse" aria-busy="true" aria-label="Loading farmer takeaways">
                      <div className="flex items-center gap-2">
                        <div className="w-4 h-4 rounded-full bg-emerald-200 shrink-0" />
                        <div className="h-3 w-11/12 rounded bg-emerald-200/80" />
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="w-4 h-4 rounded-full bg-emerald-200 shrink-0" />
                        <div className="h-3 w-4/5 rounded bg-emerald-200/80" />
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="w-4 h-4 rounded-full bg-emerald-200 shrink-0" />
                        <div className="h-3 w-5/6 rounded bg-emerald-200/80" />
                      </div>
                    </div>
                  ) : (
                    <ul className="space-y-1.5">
                      {modalTakeaways.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2 text-xs text-emerald-950 font-medium">
                          <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="px-5 py-3 bg-gray-50 border-t border-gray-200 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-gray-500">
              <span>
                {t('news_modal_footer', 'Category {id} of 9 · Farm Advisor News').replace('{id}', activeArticleModal.category_id)}
              </span>
              <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-end">
                {(activeArticleModal.source_url || activeArticleModal.action_url) && (
                  <a
                    href={activeArticleModal.source_url || activeArticleModal.action_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-3.5 py-1.5 bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 font-semibold flex items-center gap-1.5 shadow-sm"
                  >
                    <span>{t('news_read_original', 'Read Original Article')}</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
                {(activeArticleModal.voice_query_prompt || activeArticleModal.title) && (
                  <button
                    onClick={() => {
                      triggerVoiceWithPrompt(buildGroundedVoicePrompt(activeArticleModal, resolvedState || activeState))
                      closeArticleModal()
                    }}
                    className="px-3.5 py-1.5 bg-purple-700 text-white rounded-lg hover:bg-purple-800 font-semibold flex items-center gap-1.5 shadow-sm"
                  >
                    <Volume2 className="w-3.5 h-3.5" />
                    {t('news_ask_voice_lang', 'Ask Voice Advisor in My Language')}
                  </button>
                )}
                <button
                  onClick={closeArticleModal}
                  className="px-4 py-1.5 bg-gray-800 text-white rounded-lg hover:bg-gray-700 font-medium"
                >
                  {t('news_close', 'Close')}
                </button>
              </div>
            </div>
          </div>
        </div>
        )
      })()}
    </div>
  )
}
