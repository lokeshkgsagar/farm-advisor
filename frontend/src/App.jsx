import React, { Suspense, lazy, useState, useEffect } from 'react'
import CommodityTicker from './components/CommodityTicker'
import OfflineBanner from './components/OfflineBanner'
import Navigation, { ComingSoonPage, NAV_ITEMS } from './components/Navigation'
import { schemesApi, profileApi } from './api/client'
import { I18nProvider, useI18n } from './context/I18nContext'
import { LocationProvider, useLocation } from './context/LocationContext'
import { AuthProvider, useAuth, normalizeBackendRole } from './context/AuthContext'
import ErrorBoundary from './components/ErrorBoundary'

const CommodityAnalyticsModal = lazy(() => import('./components/CommodityAnalyticsModal'))
const VoiceAssistant = lazy(() => import('./components/VoiceAssistant'))
const NotificationDrawer = lazy(() => import('./components/NotificationDrawer'))
const LandOnboardingModal = lazy(() => import('./components/LandOnboardingModal'))
const WhatsAppSimulatorModal = lazy(() => import('./components/WhatsAppSimulatorModal'))
const HomePage = lazy(() => import('./pages/HomePage'))
const WeatherPage = lazy(() => import('./pages/WeatherPage'))
const MarketsPage = lazy(() => import('./pages/MarketsPage'))
const NewsPage = lazy(() => import('./pages/NewsPage'))
const DairyPage = lazy(() => import('./pages/DairyPage'))
const FinancePage = lazy(() => import('./pages/FinancePage'))
const HelpContactsPage = lazy(() => import('./pages/HelpContactsPage'))
const LivestockPetsPage = lazy(() => import('./pages/LivestockPetsPage'))
const BusinessPortalPage = lazy(() => import('./pages/BusinessPortalPage'))
const MilkCollectionCenterPortal = lazy(() => import('./pages/MilkCollectionCenterPortal'))
const VerifyCertificatePage = lazy(() => import('./pages/VerifyCertificatePage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))

function PageFallback() {
  return (
    <div className="min-h-[40vh] flex items-center justify-center p-6 text-emerald-700 text-xs font-medium">
      <div className="flex items-center gap-2">
        <span className="w-4 h-4 border-2 border-emerald-600 border-t-transparent rounded-full animate-spin" />
        <span>Loading module...</span>
      </div>
    </div>
  )
}

function parseVerifyCertificateRoute(pathname) {
  if (!pathname) return null
  const match = pathname.match(/^\/verify-certificate(?:\/([^/]+))?\/?$/i)
  if (!match) return null
  return {
    certNumber: match[1] ? decodeURIComponent(match[1]) : '',
  }
}

function AppContent() {
  const initialSearchParams = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null
  const initialPathname = typeof window !== 'undefined' ? window.location.pathname : ''
  const initialDairySubTab = initialSearchParams?.get('tab') || null
  const initialQueryRole = normalizeBackendRole(initialSearchParams?.get('role'))
  const startsAtDairy = initialPathname.startsWith('/dairy') || initialDairySubTab === 'passbook'

  const {
    user,
    role,
    portalRole,
    isAuthenticated,
    isVerifying,
    logout,
  } = useAuth()

  const [verifyRoute, setVerifyRoute] = useState(() => parseVerifyCertificateRoute(initialPathname))
  const [activeTab, setActiveTab] = useState(startsAtDairy ? 'dairy' : 'home')
  const [selectedCommodityModal, setSelectedCommodityModal] = useState(null)
  const [voiceQueryTrigger, setVoiceQueryTrigger] = useState(null)
  const [isNotificationOpen, setIsNotificationOpen] = useState(false)
  const [unreadNotificationsCount, setUnreadNotificationsCount] = useState(0)
  const [isWhatsAppModalOpen, setIsWhatsAppModalOpen] = useState(false)
  const [farmerProfile, setFarmerProfile] = useState(null)
  const [isLandModalOpen, setIsLandModalOpen] = useState(false)
  const [profileVersion, setProfileVersion] = useState(0)
  const { t, lang, language } = useI18n()
  const { location } = useLocation()
  const state = location?.state || 'Karnataka'
  const district = location?.district || ''
  const location_name = location?.location_name || location?.name || ''
  const activeLang = lang || language || 'en'

  const farmerProfileUserId = isAuthenticated
    ? (user?.linked_entity_id || (user?.id != null ? String(user.id) : '') || user?.phone_number || '')
    : ''

  useEffect(() => {
    if (typeof window === 'undefined') return
    const handlePopState = () => {
      setVerifyRoute(parseVerifyCertificateRoute(window.location.pathname))
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const openCertificateVerifier = (certNumber = '') => {
    const cleaned = String(certNumber || '').trim()
    const targetPath = cleaned
      ? `/verify-certificate/${encodeURIComponent(cleaned)}`
      : '/verify-certificate'
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', targetPath)
    }
    setVerifyRoute({ certNumber: cleaned })
  }

  const closeCertificateVerifier = () => {
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', '/')
    }
    setVerifyRoute(null)
    if (isAuthenticated && portalRole === 'farmer') {
      setActiveTab('dairy')
    }
  }

  // Check farmer RTC & landholding profile on startup (only when authenticated in Farmer view)
  useEffect(() => {
    if (!isAuthenticated || portalRole !== 'farmer' || !farmerProfileUserId) return
    const controller = new AbortController()
    profileApi.getLandProfile({ user_id: farmerProfileUserId, phone_number: user?.phone_number }, controller.signal)
      .then(res => {
        setFarmerProfile(res.data)
        const alreadyDismissed = sessionStorage.getItem(`farmAdvisor_land_prompt_dismissed_${farmerProfileUserId}`) === '1'
        const configuredLocally = localStorage.getItem(`farmAdvisor_land_configured_${farmerProfileUserId}`) === '1'
        if (!res.data?.exists && !alreadyDismissed && !configuredLocally) {
          setIsLandModalOpen(true)
        }
      })
      .catch(() => {})
    return () => controller.abort()
  }, [isAuthenticated, portalRole, farmerProfileUserId, user?.phone_number])

  // Fetch eligible scheme count whenever location, language, or profile changes
  useEffect(() => {
    if (!isAuthenticated || !farmerProfileUserId) return
    const controller = new AbortController()
    const langParam = activeLang.includes('-') ? activeLang : `${activeLang}-IN`
    schemesApi.getEligibleSchemes(
      { user_id: farmerProfileUserId, state, category: 'all', language: langParam },
      controller.signal
    )
      .then(res => setUnreadNotificationsCount(res.data.eligible_count ?? res.data.total ?? 0))
      .catch(() => {})
    return () => controller.abort()
  }, [isAuthenticated, farmerProfileUserId, state, district, location_name, activeLang, profileVersion])

  const handleSelectCommodity = (commodityName) => {
    setSelectedCommodityModal(commodityName)
  }

  const handleAskVoice = (prompt) => {
    setVoiceQueryTrigger({ prompt, timestamp: Date.now() })
  }

  const handleTabChange = (tabId) => {
    if (tabId === 'whatsapp') {
      setIsWhatsAppModalOpen(true)
    } else {
      setActiveTab(tabId)
    }
  }

  const handleSwitchRoleOrAccount = () => {
    logout('')
  }

  const renderPage = () => {
    if (portalRole === 'shop_owner' || portalRole === 'service_provider') {
      return <BusinessPortalPage portalRole={portalRole} />
    }
    if (portalRole === 'milk_collection_center') {
      return <MilkCollectionCenterPortal onOpenCertificateVerifier={openCertificateVerifier} />
    }
    switch (activeTab) {
      case 'home':
        return (
          <HomePage
            onSelectCommodity={handleSelectCommodity}
            onNavigate={handleTabChange}
          />
        )
      case 'weather':
        return <WeatherPage />
      case 'market':
        return (
          <MarketsPage
            defaultCommodity={selectedCommodityModal || 'Areca Nut (Chali)'}
          />
        )
      case 'news':
        return <NewsPage onAskVoice={handleAskVoice} />
      case 'dairy':
        return (
          <DairyPage
            onAskVoice={handleAskVoice}
            initialSubTab={initialDairySubTab}
            onOpenCertificateVerifier={openCertificateVerifier}
          />
        )
      case 'finances':
        return <FinancePage onAskVoice={handleAskVoice} />
      case 'help_contacts':
        return <HelpContactsPage />
      case 'livestock_pets':
        return <LivestockPetsPage />
      case 'whatsapp':
        return (
          <div className="py-6 px-4 max-w-lg mx-auto text-center">
            <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-6 space-y-3">
              <div className="w-12 h-12 bg-emerald-600 rounded-full flex items-center justify-center mx-auto text-white">
                <span className="text-xl">💬</span>
              </div>
              <h2 className="text-lg font-bold text-gray-800">{t('whatsapp_sim_title')}</h2>
              <p className="text-xs text-gray-600 leading-relaxed">
                {t('whatsapp_sim_sub')}
              </p>
              <button
                onClick={() => setIsWhatsAppModalOpen(true)}
                className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold rounded-xl shadow-xs transition-colors"
              >
                {t('open_whatsapp_sim')}
              </button>
            </div>
          </div>
        )
      default: {
        const item = NAV_ITEMS.find((n) => n.id === activeTab) || {
          id: activeTab,
          label: activeTab,
          labelKn: '',
          icon: () => null,
        }
        return <ComingSoonPage item={item} />
      }
    }
  }

  if (verifyRoute !== null) {
    return (
      <>
        <OfflineBanner />
        <Suspense fallback={<PageFallback />}>
          <VerifyCertificatePage
            initialCertNumber={verifyRoute.certNumber}
            onBackToApp={closeCertificateVerifier}
          />
        </Suspense>
      </>
    )
  }

  if (!isAuthenticated) {
    if (isVerifying) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-emerald-50 text-emerald-800 text-sm font-semibold">
          Verifying session...
        </div>
      )
    }
    return (
      <>
        <OfflineBanner />
        <Suspense fallback={<PageFallback />}>
          <LoginPage
            initialRole={initialQueryRole}
            onOpenCertificateVerifier={openCertificateVerifier}
          />
        </Suspense>
      </>
    )
  }

  return (
    <Navigation
      activeTab={activeTab}
      onTabChange={handleTabChange}
      portalRole={portalRole}
      user={user}
      authRole={role}
      onSwitchRole={handleSwitchRoleOrAccount}
      onLogout={() => logout('')}
      unreadNotificationsCount={unreadNotificationsCount}
      onOpenNotifications={() => setIsNotificationOpen(true)}
    >
      <OfflineBanner />

      {/* Sticky ticker at very top (inside shell, below app header) */}
      <ErrorBoundary sectionName="Commodity Ticker">
        <CommodityTicker onSelectCommodity={handleSelectCommodity} />
      </ErrorBoundary>

      {/* Main page content */}
      <ErrorBoundary sectionName="Main View" key={`${portalRole}-${activeTab}`}>
        <Suspense fallback={<PageFallback />}>
          {renderPage()}
        </Suspense>
      </ErrorBoundary>

      {/* Interactive 6-Year Historical Analytics Modal when any commodity chip or row is clicked */}
      {selectedCommodityModal && (
        <Suspense fallback={null}>
          <CommodityAnalyticsModal
            commodityName={selectedCommodityModal}
            onClose={() => setSelectedCommodityModal(null)}
          />
        </Suspense>
      )}

      {/* WhatsApp AI Simulator Modal wired to /api/whatsapp/simulate */}
      {isWhatsAppModalOpen && (
        <Suspense fallback={null}>
          <WhatsAppSimulatorModal
            isOpen={isWhatsAppModalOpen}
            onClose={() => setIsWhatsAppModalOpen(false)}
          />
        </Suspense>
      )}

      {/* Slide-over Notification Drawer for Schemes, Relief & Insurance */}
      {isNotificationOpen && (
        <Suspense fallback={null}>
          <NotificationDrawer
            isOpen={isNotificationOpen}
            onClose={() => setIsNotificationOpen(false)}
            onUnreadCountChange={setUnreadNotificationsCount}
            farmerId={farmerProfileUserId}
            farmerProfile={farmerProfile}
            profileVersion={profileVersion}
            onEditProfile={() => setIsLandModalOpen(true)}
          />
        </Suspense>
      )}

      {/* Farmer RTC & Landholding Onboarding / Edit Modal */}
      {isLandModalOpen && (
        <Suspense fallback={null}>
          <LandOnboardingModal
            isOpen={isLandModalOpen}
            initialProfile={farmerProfile}
            farmerId={farmerProfileUserId}
            onClose={() => {
              if (farmerProfileUserId) {
                sessionStorage.setItem(`farmAdvisor_land_prompt_dismissed_${farmerProfileUserId}`, '1')
              }
              setIsLandModalOpen(false)
            }}
            onSaved={(savedProfile) => {
              if (farmerProfileUserId) {
                localStorage.setItem(`farmAdvisor_land_configured_${farmerProfileUserId}`, '1')
              }
              setFarmerProfile(savedProfile)
              setProfileVersion(v => v + 1)
              setIsLandModalOpen(false)
            }}
          />
        </Suspense>
      )}

      {/* Floating multilingual voice assistant (Sprint 1 component, always available) */}
      <Suspense fallback={null}>
        <VoiceAssistant
          initialQuery={voiceQueryTrigger?.prompt}
          autoOpen={!!voiceQueryTrigger}
        />
      </Suspense>
    </Navigation>
  )
}

export default function App() {
  return (
    <ErrorBoundary sectionName="Farm Advisor">
      <I18nProvider>
        <LocationProvider>
          <AuthProvider>
            <AppContent />
          </AuthProvider>
        </LocationProvider>
      </I18nProvider>
    </ErrorBoundary>
  )
}
