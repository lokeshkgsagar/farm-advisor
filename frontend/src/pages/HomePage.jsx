import React, { Suspense, lazy } from 'react'
import { Sprout, ArrowRight, MessageSquare } from 'lucide-react'
import { useI18n } from '../context/I18nContext'
import { useLocationContext, getDisplayLocationName } from '../context/LocationContext'
import { getDynamicSeasonHeader } from '../utils/formatters'

const CameraScanner = lazy(() => import('../components/CameraScanner'))

const GREETINGS = {
  kn: 'ನಮಸ್ಕಾರ · ಶುಭೋದಯ',
  hi: 'नमस्ते · शुभ प्रभात',
  te: 'నమస్కారం · శుభోదయం',
  ta: 'வணக்கம் · காலை வணக்கம்',
  mr: 'नमस्कार · शुभ प्रभात',
  ml: 'നമസ്കാരം · ശുഭോദയം',
  bn: 'নমস্কার · সুপ্রভাত',
  gu: 'નમસ્તે · શુભ સવાર',
  pa: 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ · ਸ਼ੁਭ ਸਵੇਰ',
  en: 'Namaste · Good morning',
}

function SectionHeader({ title, titleKn, icon: Icon, onMore, moreText }) {
  const { t } = useI18n()
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 mb-3 min-w-0">
      <div className="flex items-center gap-2 min-w-0">
        {Icon && <Icon className="w-4 h-4 text-emerald-600 shrink-0" />}
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-gray-800 truncate">{title}</h2>
          {titleKn && <p className="text-[10px] text-gray-400 truncate">{titleKn}</p>}
        </div>
      </div>
      {onMore && (
        <button
          onClick={onMore}
          className="text-xs text-emerald-700 hover:text-emerald-800 font-semibold flex items-center gap-1 shrink-0"
        >
          {moreText || t('view_all')} <ArrowRight className="w-3 h-3 shrink-0" />
        </button>
      )}
    </div>
  )
}

export default function HomePage({ onNavigate }) {
  const { lang, t } = useI18n()
  const { location, districts } = useLocationContext()
  const shortLang = (lang || 'en').split('-')[0].toLowerCase()
  const greeting = GREETINGS[shortLang] || GREETINGS['en']
  const activeState = location?.state || 'Karnataka'
  const activeLocLabel = getDisplayLocationName(location, districts, lang) || activeState

  return (
    <div className="w-full px-3 sm:px-4 py-4 space-y-4 sm:space-y-5 max-w-2xl mx-auto min-w-0 overflow-x-hidden">
      {/* Greeting Banner & WhatsApp Simulator CTA */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="min-w-0">
          <p className="text-xs text-emerald-700 font-medium">{greeting} · {activeLocLabel}</p>
          <h1 className="text-lg sm:text-xl font-bold text-gray-800 truncate">{t('app_title')}</h1>
          <p className="text-xs text-gray-500">{getDynamicSeasonHeader(lang)}</p>
        </div>
        <button
          onClick={() => onNavigate && onNavigate('whatsapp')}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-xs transition-colors shrink-0"
        >
          <MessageSquare className="w-3.5 h-3.5 shrink-0" />
          <span>{t('whatsapp_sim_title')}</span>
        </button>
      </div>

      {/* Camera scanner (Sprint 1 component, kept 100% intact) */}
      <div className="min-w-0">
        <SectionHeader
          title={t('scanner_title')}
          titleKn={t('scanner_sub')}
          icon={Sprout}
        />
        <Suspense
          fallback={
            <div className="rounded-2xl border border-emerald-100 bg-white p-6 text-center text-xs text-emerald-700">
              Loading camera scanner...
            </div>
          }
        >
          <CameraScanner
            onConsultAgronomist={() =>
              onNavigate && onNavigate('help_contacts', { category: 'Agronomist' })
            }
            onBrowseShopOffers={() =>
              onNavigate && onNavigate('help_contacts', { category: 'ShopOffers' })
            }
          />
        </Suspense>
      </div>

      {/* Spacer for bottom nav & FAB */}
      <div className="h-20 sm:h-6" />
    </div>
  )
}
