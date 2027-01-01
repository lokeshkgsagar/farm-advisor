import React, { Suspense, lazy, useState, useEffect } from 'react'
import CommodityTicker from './components/CommodityTicker'
import OfflineBanner from './components/OfflineBanner'
import Navigation, { ComingSoonPage, NAV_ITEMS } from './components/Navigation'
import { schemesApi, profileApi } from './api/client'
import { I18nProvider, useI18n } from './context/I18nContext'
import { LocationProvider, useLocation } from './context/LocationContext'
import { AuthProvider, useAuth, normalizeBackendRole, isPartnerPortalRole, isFarmerPortalRole } from './context/AuthContext'
import ErrorBoundary from './components/ErrorBoundary'

const VoiceAssistant = lazy(() => import('./components/VoiceAssistant'))
const NotificationDrawer = lazy(() => import('./components/NotificationDrawer'))
const RTCLandholdingModal = lazy(() => import('./components/RTCLandholdingModal'))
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
const AdminLoginPage = lazy(() => import('./pages/AdminLoginPage'))
const AdminDashboardPage = lazy(() => import('./pages/AdminDashboardPage'))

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

function isAdminLoginPath(pathname) {
  return Boolean(pathname && /^\/admin-login\/?$/i.test(pathname))
}

const ADMIN_PORTAL_SWITCHES = [
  { id: 'admin', label: 'Admin Overview' },
  { id: 'farmer', label: 'Farmer View' },
  { id: 'milk_collection_center', label: 'Milk Center' },
  { id: 'shop_owner', label: 'Agri-Shop' },
  { id: 'service_provider', label: 'Service Pro' },
]

function stripStaleMarketsQueryParams() {
  if (typeof window === 'undefined') return
  const url = new URL(window.location.href)
  const currentTab = (url.searchParams.get('tab') || '').toLowerCase()
  let changed = false
  if (currentTab === 'markets' || currentTab === 'market') {
    url.searchParams.delete('tab')
    changed = true
  }
  if (url.searchParams.has('crop')) {
    url.searchParams.delete('crop')
    changed = true
  }
  if (changed) {
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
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
  const [adminLoginRoute, setAdminLoginRoute] = useState(() => isAdminLoginPath(initialPathname))
  const [adminInspectPortal, setAdminInspectPortal] = useState('admin')
  const [activeTab, setActiveTab] = useState(startsAtDairy ? 'dairy' : 'home')
  const [helpCategoryFilter, setHelpCategoryFilter] = useState({ category: 'All', nonce: 0 })
  const [selectedMarketCrop, setSelectedMarketCrop] = useState('Areca Nut')
  const [marketSelectionNonce, setMarketSelectionNonce] = useState(0)
  const [marketViewAllNonce, setMarketViewAllNonce] = useState(0)
  const [voiceQueryTrigger, setVoiceQueryTrigger] = useState(null)
  const [isNotificationOpen, setIsNotificationOpen] = useState(false)
  const [notificationInitialCategory, setNotificationInitialCategory] = useState(null)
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
    stripStaleMarketsQueryParams()
    const handlePopState = () => {
      setVerifyRoute(parseVerifyCertificateRoute(window.location.pathname))
      setAdminLoginRoute(isAdminLoginPath(window.location.pathname))
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const isAdminSession = isAuthenticated && role === 'admin'
  const effectivePortalRole = isAdminSession ? adminInspectPortal : portalRole
  const isFarmerPortal = isFarmerPortalRole(effectivePortalRole)
  const isPartnerPortal = isPartnerPortalRole(effectivePortalRole)

  // Listen for cross-component requests to open the Notification Drawer (e.g. Dairy SNF pill)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const handleOpenNotifications = (event) => {
      if (isPartnerPortal) return
      const requestedCategory = event?.detail?.category || null
      setNotificationInitialCategory(requestedCategory)
      setIsNotificationOpen(true)
    }
    window.addEventListener('farmAdvisor:openNotifications', handleOpenNotifications)
    return () => window.removeEventListener('farmAdvisor:openNotifications', handleOpenNotifications)
  }, [isPartnerPortal])

  // Close NotificationDrawer whenever any modal/drawer triggers a voice query
  useEffect(() => {
    if (typeof window === 'undefined') return
    const handleVoiceQueryHandoff = () => {
      setIsNotificationOpen(false)
      setNotificationInitialCategory(null)
    }
    window.addEventListener('farmAdvisor:voiceQuery', handleVoiceQueryHandoff)
    return () => window.removeEventListener('farmAdvisor:voiceQuery', handleVoiceQueryHandoff)
  }, [])

  // Reset admin portal inspector to Admin Overview whenever an admin signs in
  useEffect(() => {
    if (isAdminSession) {
      setAdminInspectPortal('admin')
      if (typeof window !== 'undefined' && isAdminLoginPath(window.location.pathname)) {
        window.history.replaceState({}, '', '/')
        setAdminLoginRoute(false)
      }
    }
  }, [isAdminSession])

  const openAdminLogin = () => {
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', '/admin-login')
    }
    setVerifyRoute(null)
    setAdminLoginRoute(true)
  }

  const closeAdminLogin = () => {
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', '/login')
    }
    setAdminLoginRoute(false)
  }

  const openCertificateVerifier = (certNumber = '') => {
    const cleaned = String(certNumber || '').trim()
    const targetPath = cleaned
      ? `/verify-certificate/${encodeURIComponent(cleaned)}`
      : '/verify-certificate'
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', targetPath)
    }
    setAdminLoginRoute(false)
    setVerifyRoute({ certNumber: cleaned })
  }

  const closeCertificateVerifier = () => {
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', '/')
    }
    setVerifyRoute(null)
    if (isAuthenticated && effectivePortalRole === 'farmer') {
      setActiveTab('dairy')
    }
  }

  // Check farmer RTC & landholding profile on startup (only when authenticated as an actual farmer)
  useEffect(() => {
    if (!isAuthenticated || role === 'admin' || !isFarmerPortal || !farmerProfileUserId) return
    const controller = new AbortController()
    profileApi.getLandholding({ user_id: farmerProfileUserId, phone_number: user?.phone_number }, controller.signal)
      .then(res => {
        const data = res.data || {}
        setFarmerProfile(data)
        const alreadyDismissed = sessionStorage.getItem(`farmAdvisor_land_prompt_dismissed_${farmerProfileUserId}`) === '1'
        const configuredLocally = localStorage.getItem(`farmAdvisor_land_configured_${farmerProfileUserId}`) === '1'
        if (!data?.exists && !alreadyDismissed && !configuredLocally) {
          setIsLandModalOpen(true)
        }
      })
      .catch(() => {})
    return () => controller.abort()
  }, [isAuthenticated, role, isFarmerPortal, farmerProfileUserId, user?.phone_number])

  // Fetch eligible scheme count whenever location, language, or profile changes (Farmer portal only)
  useEffect(() => {
    if (!isAuthenticated || !isFarmerPortal || !farmerProfileUserId) return
    const controller = new AbortController()
    const langParam = activeLang.includes('-') ? activeLang : `${activeLang}-IN`
    schemesApi.getEligibleSchemes(
      { user_id: farmerProfileUserId, state, category: 'all', language: langParam },
      controller.signal
    )
      .then(res => setUnreadNotificationsCount(res.data.eligible_count ?? res.data.total ?? 0))
      .catch(() => {})
    return () => controller.abort()
  }, [isAuthenticated, isFarmerPortal, farmerProfileUserId, state, district, location_name, activeLang, profileVersion])

  const syncMarketsQueryParams = () => {
    stripStaleMarketsQueryParams()
  }

  const handleSelectCommodity = (commodityName) => {
    if (isAdminSession && adminInspectPortal !== 'farmer') {
      setAdminInspectPortal('farmer')
    }
    if (commodityName) {
      setSelectedMarketCrop(commodityName)
      setMarketSelectionNonce(n => n + 1)
    } else {
      setMarketViewAllNonce(n => n + 1)
    }
    setActiveTab('market')
    syncMarketsQueryParams(true, commodityName || null)
  }

  const handleOpenMarkets = () => {
    if (isAdminSession && adminInspectPortal !== 'farmer') {
      setAdminInspectPortal('farmer')
    }
    setMarketViewAllNonce(n => n + 1)
    setActiveTab('market')
    syncMarketsQueryParams(true, null)
  }

  const handleAskVoice = (prompt, context = null) => {
    setVoiceQueryTrigger({ prompt, context, timestamp: Date.now() })
  }

  const handleTabChange = (tabId, options = null) => {
    if (tabId === 'whatsapp') {
      if (!isPartnerPortal) setIsWhatsAppModalOpen(true)
    } else {
      if (tabId === 'help_contacts' && options?.category) {
        setHelpCategoryFilter({ category: options.category, nonce: Date.now() })
      }
      setActiveTab(tabId)
      syncMarketsQueryParams(tabId === 'market')
    }
  }

  const handleSwitchRoleOrAccount = () => {
    logout('')
  }

  const renderPage = () => {
    if (effectivePortalRole === 'admin') {
      return <AdminDashboardPage onSwitchPortal={(nextPortal) => setAdminInspectPortal(nextPortal)} />
    }
    if (effectivePortalRole === 'shop_owner' || effectivePortalRole === 'service_provider') {
      return <BusinessPortalPage portalRole={effectivePortalRole} />
    }
    if (effectivePortalRole === 'milk_collection_center') {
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
            defaultCommodity={selectedMarketCrop || 'Areca Nut'}
            selectionNonce={marketSelectionNonce}
            viewAllNonce={marketViewAllNonce}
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
        return <FinancePage onAskVoice={handleAskVoice} farmerProfile={farmerProfile} />
      case 'help_contacts':
        return (
          <HelpContactsPage
            initialCategory={helpCategoryFilter.category}
            initialCategoryNonce={helpCategoryFilter.nonce}
          />
        )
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
    if (adminLoginRoute) {
      return (
        <>
          <OfflineBanner />
          <Suspense fallback={<PageFallback />}>
            <AdminLoginPage onBackToPortals={closeAdminLogin} />
          </Suspense>
        </>
      )
    }
    return (
      <>
        <OfflineBanner />
        <Suspense fallback={<PageFallback />}>
          <LoginPage
            initialRole={initialQueryRole}
            onOpenCertificateVerifier={openCertificateVerifier}
            onOpenAdminLogin={openAdminLogin}
          />
        </Suspense>
      </>
    )
  }

  return (
    <Navigation
      activeTab={activeTab}
      onTabChange={handleTabChange}
      portalRole={effectivePortalRole}
      user={user}
      authRole={role}
      onSwitchRole={isAdminSession ? () => setAdminInspectPortal('admin') : handleSwitchRoleOrAccount}
      onLogout={() => logout('')}
      unreadNotificationsCount={unreadNotificationsCount}
      onOpenNotifications={() => {
        if (!isPartnerPortal) {
          setNotificationInitialCategory(null)
          setIsNotificationOpen(true)
        }
      }}
      onOpenLandModal={() => {
        if (isFarmerPortal) setIsLandModalOpen(true)
      }}
    >
      <OfflineBanner />

      {/* Authoritative Admin Governance Mode Banner with Quick Portal Switcher */}
      {isAdminSession && (
        <div className="bg-slate-900 border-b border-slate-800 px-3 sm:px-5 py-2 text-white">
          <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-[10px] uppercase tracking-wider">
                Admin Mode
              </span>
              <span className="text-slate-300 font-medium hidden sm:inline">
                Inspect any portal or return to Governance Overview:
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {ADMIN_PORTAL_SWITCHES.map((sw) => {
                const active = adminInspectPortal === sw.id
                return (
                  <button
                    key={sw.id}
                    type="button"
                    onClick={() => setAdminInspectPortal(sw.id)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-colors ${
                      active
                        ? 'bg-emerald-600 text-white shadow-2xs'
                        : 'bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white border border-slate-700'
                    }`}
                  >
                    {sw.label}
                  </button>
                )
              })}
            </div>
          </div>
        </div>
      )}

      {/* Sticky ticker at very top (Farmer portal only) */}
      {isFarmerPortal && (
        <ErrorBoundary sectionName="Commodity Ticker">
          <CommodityTicker
            onSelectCommodity={handleSelectCommodity}
            onViewAll={handleOpenMarkets}
          />
        </ErrorBoundary>
      )}

      {/* Main page content */}
      <ErrorBoundary sectionName="Main View" key={`${effectivePortalRole}-${activeTab}`}>
        <Suspense fallback={<PageFallback />}>
          {renderPage()}
        </Suspense>
      </ErrorBoundary>

      {/* WhatsApp AI Simulator Modal wired to /api/whatsapp/simulate */}
      {!isPartnerPortal && isWhatsAppModalOpen && (
        <Suspense fallback={null}>
          <WhatsAppSimulatorModal
            isOpen={isWhatsAppModalOpen}
            onClose={() => setIsWhatsAppModalOpen(false)}
          />
        </Suspense>
      )}

      {/* Slide-over Notification Drawer for Schemes, Relief & Insurance */}
      {!isPartnerPortal && isNotificationOpen && (
        <Suspense fallback={null}>
          <NotificationDrawer
            isOpen={isNotificationOpen}
            initialCategory={notificationInitialCategory}
            onClose={() => {
              setIsNotificationOpen(false)
              setNotificationInitialCategory(null)
            }}
            onUnreadCountChange={setUnreadNotificationsCount}
            farmerId={farmerProfileUserId}
            farmerProfile={farmerProfile}
            profileVersion={profileVersion}
            onEditProfile={() => setIsLandModalOpen(true)}
          />
        </Suspense>
      )}

      {/* Farmer RTC (Pahani) Landholding Modal with OCR Upload & Manual Edit */}
      {isFarmerPortal && isLandModalOpen && (
        <Suspense fallback={null}>
          <RTCLandholdingModal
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

      {/* Floating multilingual voice assistant (Farmer/non-partner portals only) */}
      {!isPartnerPortal && (
        <Suspense fallback={null}>
          <VoiceAssistant
            initialQuery={voiceQueryTrigger?.prompt}
            initialTrigger={voiceQueryTrigger}
            autoOpen={!!voiceQueryTrigger}
          />
        </Suspense>
      )}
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
