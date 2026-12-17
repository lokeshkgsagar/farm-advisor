import React, { useState, useEffect } from 'react'
import {
  Home, Cloud, BarChart2, Newspaper, Beef, Bell, Wallet,
  Menu, X, Sprout, ChevronRight, MessageSquare, Globe, Check,
  PhoneCall, PawPrint, MapPin, Navigation as NavigationIcon, Loader2,
  Store, Wrench, Tractor, Milk, LogOut, ArrowLeftRight, ShieldCheck, FileText,
  WifiOff, RefreshCw, CloudUpload
} from 'lucide-react'
import { useI18n, LANGUAGES } from '../context/I18nContext'
import { useLocationContext, getDisplayLocationName } from '../context/LocationContext'
import { isPartnerPortalRole, isFarmerPortalRole } from '../context/AuthContext'
import { useOnlineStatus } from './OfflineBanner'
import { flushOfflineQueue, subscribeOfflineQueue } from '../utils/offlineQueue'

const NAV_ITEMS = [
  { id: 'home',           label: 'Home',             labelKn: 'ಮುಖಪುಟ',                  icon: Home,          active: true  },
  { id: 'weather',        label: 'Weather',          labelKn: 'ಹವಾಮಾನ',                  icon: Cloud,         active: true  },
  { id: 'market',         label: 'Markets',          labelKn: 'ಮಾರುಕಟ್ಟೆ',                icon: BarChart2,     active: true  },
  { id: 'news',           label: 'Agri News',        labelKn: 'ಕೃಷಿ ಸುದ್ದಿ',              icon: Newspaper,     active: true  },
  { id: 'dairy',          label: 'Dairy',            labelKn: 'ಹೈನುಗಾರಿಕೆ',              icon: Beef,          active: true  },
  { id: 'finances',       label: 'Finances',         labelKn: 'ಆರ್ಥಿಕ',                  icon: Wallet,        active: true  },
  { id: 'help_contacts',  label: 'Help & Contacts',  labelKn: 'ಸಹಾಯ & ಸಂಪರ್ಕಗಳು',        icon: PhoneCall,     active: true  },
  { id: 'livestock_pets', label: 'Livestock & Pets', labelKn: 'ಜಾನುವಾರು & ಸಾಕುಪ್ರಾಣಿಗಳು', icon: PawPrint,      active: true  },
  { id: 'whatsapp',       label: 'WhatsApp Bot',     labelKn: 'ವಾಟ್ಸಾಪ್ ಬೋಟ್',          icon: MessageSquare, active: true  },
]

function ComingSoonPage({ item }) {
  const { t } = useI18n()
  const Icon = item.icon
  const localizedLabel = t(item.id, item.label)

  return (
    <div className="flex flex-col items-center justify-center py-20 px-6 text-center">
      <div className="w-20 h-20 rounded-full bg-green-50 border-2 border-green-100 flex items-center justify-center mb-4">
        <Icon className="w-10 h-10 text-green-400" />
      </div>
      <h2 className="text-xl font-bold text-gray-700 mb-1">{localizedLabel}</h2>
      <p className="text-sm text-gray-400 mb-2">{item.labelKn}</p>
      <span className="text-xs bg-amber-100 text-amber-700 px-3 py-1 rounded-full font-medium">
        🚀 {t('coming_soon')}
      </span>
      <p className="text-xs text-gray-400 mt-4 max-w-xs leading-relaxed">
        This feature is planned for the next sprint. The navigation shell and routing are ready.
      </p>
    </div>
  )
}

const ROLE_BADGE_META = {
  farmer: {
    label: 'Farmer View',
    shortLabel: 'Farmer',
    icon: Tractor,
    pillBg: 'bg-emerald-50 border-emerald-200 text-emerald-900',
    badgeBg: 'bg-emerald-600 text-white',
    entityBg: 'bg-white border-emerald-200 text-emerald-800',
  },
  milk_collection_center: {
    label: 'Milk Center',
    shortLabel: 'Milk Center',
    icon: Milk,
    pillBg: 'bg-blue-50 border-blue-200 text-blue-900',
    badgeBg: 'bg-blue-600 text-white',
    entityBg: 'bg-white border-blue-200 text-blue-800',
  },
  shop_owner: {
    label: 'Agri-Shop',
    shortLabel: 'Agri-Shop',
    icon: Store,
    pillBg: 'bg-indigo-50 border-indigo-200 text-indigo-900',
    badgeBg: 'bg-indigo-600 text-white',
    entityBg: 'bg-white border-indigo-200 text-indigo-800',
  },
  service_provider: {
    label: 'Service Pro',
    shortLabel: 'Service Pro',
    icon: Wrench,
    pillBg: 'bg-amber-50 border-amber-200 text-amber-900',
    badgeBg: 'bg-amber-600 text-white',
    entityBg: 'bg-white border-amber-200 text-amber-800',
  },
  admin: {
    label: 'Admin Gov',
    shortLabel: 'Admin',
    icon: ShieldCheck,
    pillBg: 'bg-slate-900 border-slate-700 text-slate-100',
    badgeBg: 'bg-emerald-600 text-white',
    entityBg: 'bg-slate-800 border-slate-700 text-emerald-300',
  },
}

export default function Navigation({
  activeTab,
  onTabChange,
  portalRole = 'farmer',
  user = null,
  onSwitchRole,
  onLogout,
  unreadNotificationsCount = 0,
  onOpenNotifications,
  onOpenLandModal,
  children,
}) {
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [langMenuOpen, setLangMenuOpen] = useState(false)
  const [locMenuOpen, setLocMenuOpen] = useState(false)
  const [pendingSyncCount, setPendingSyncCount] = useState(0)
  const [isFlushingQueue, setIsFlushingQueue] = useState(false)
  const isOnline = useOnlineStatus()
  const { lang, setLang, t, currentLanguage } = useI18n()

  useEffect(() => {
    return subscribeOfflineQueue(({ pendingCount }) => {
      setPendingSyncCount(pendingCount)
    })
  }, [])

  const handleManualSync = async () => {
    if (!isOnline || isFlushingQueue) return
    setIsFlushingQueue(true)
    try {
      await flushOfflineQueue()
    } finally {
      setIsFlushingQueue(false)
    }
  }
  const {
    location,
    gpsStatus,
    districts,
    needsManualPicker,
    setNeedsManualPicker,
    detectGpsLocation,
    selectDistrict,
  } = useLocationContext()

  const isFarmerPortal = isFarmerPortalRole(portalRole)
  const isPartnerPortal = isPartnerPortalRole(portalRole)
  const bottomItems = NAV_ITEMS.slice(0, 5)  // first 5 in bottom bar
  const roleMeta = ROLE_BADGE_META[portalRole] || ROLE_BADGE_META.farmer
  const RoleIcon = roleMeta.icon
  const displayLocationName = getDisplayLocationName(location, districts, lang)

  return (
    <div className="min-h-screen flex flex-col w-full max-w-full overflow-x-clip">
      {/* Top app bar */}
      <header className="bg-white border-b border-gray-200 px-2.5 sm:px-4 py-2 flex flex-wrap items-center justify-between gap-1.5 sm:gap-2 shadow-xs sticky top-0 z-50 w-full max-w-full min-w-0">
        <div
          className={`flex items-center gap-2 min-w-0 max-w-full ${isFarmerPortal ? 'cursor-pointer' : 'cursor-default'}`}
          onClick={() => {
            if (isFarmerPortal) onTabChange('home')
          }}
        >
          <div className="w-8 h-8 rounded-lg bg-green-600 flex items-center justify-center shrink-0">
            <Sprout className="w-5 h-5 text-white" />
          </div>
          <div className="min-w-0">
            <h1 className="text-sm font-bold text-gray-800 leading-tight truncate">{t('app_title')}</h1>
            <p className="text-[10px] text-green-600 leading-tight truncate">{t('app_subtitle')}</p>
          </div>
        </div>

        {/* Authenticated User & Role Pill */}
        {user && (
          <div className={`hidden md:flex items-center gap-2 border rounded-xl px-2.5 py-1 shadow-2xs ${roleMeta.pillBg}`}>
            <div className={`w-6 h-6 rounded-lg flex items-center justify-center shrink-0 ${roleMeta.badgeBg}`}>
              <RoleIcon className="w-3.5 h-3.5" />
            </div>
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-xs font-bold truncate max-w-[150px]">{user.full_name}</span>
              <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-md whitespace-nowrap ${roleMeta.badgeBg}`}>
                {roleMeta.label}
              </span>
              {user.linked_entity_id && (
                <span className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded-md border whitespace-nowrap ${roleMeta.entityBg}`}>
                  {user.linked_entity_id}
                </span>
              )}
            </div>
            <div className="flex items-center gap-1 pl-1.5 border-l border-gray-300/70">
              {onSwitchRole && (
                <button
                  type="button"
                  onClick={onSwitchRole}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-white hover:bg-gray-50 border border-gray-200 text-[11px] font-semibold text-gray-700 transition-colors whitespace-nowrap"
                  title="Switch Role or Account"
                >
                  <ArrowLeftRight className="w-3 h-3" />
                  <span>Switch Role</span>
                </button>
              )}
              {onLogout && (
                <button
                  type="button"
                  onClick={onLogout}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-white hover:bg-red-50 border border-gray-200 hover:border-red-200 text-[11px] font-semibold text-red-700 transition-colors whitespace-nowrap"
                  title="Sign out"
                >
                  <LogOut className="w-3 h-3" />
                  <span>Logout</span>
                </button>
              )}
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-1.5 sm:gap-2 w-full sm:w-auto min-w-0">
          {/* Compact Offline Sync Pill (visible only when offline or items queued) */}
          {(!isOnline || pendingSyncCount > 0) && (
            <div
              data-testid="offline-sync-pill"
              className={`flex items-center gap-1.5 px-2 py-1 rounded-lg border text-[11px] font-semibold shrink-0 max-w-full ${
                !isOnline
                  ? 'bg-amber-50 border-amber-300 text-amber-900'
                  : 'bg-sky-50 border-sky-200 text-sky-900'
              }`}
              role="status"
              aria-live="polite"
            >
              {!isOnline ? (
                <WifiOff className="w-3.5 h-3.5 text-amber-700 shrink-0" />
              ) : (
                <CloudUpload className="w-3.5 h-3.5 text-sky-600 shrink-0" />
              )}
              <span className="truncate">
                {!isOnline
                  ? pendingSyncCount > 0
                    ? `Offline Mode · ${pendingSyncCount} queued`
                    : 'Offline Mode'
                  : `${pendingSyncCount} ${pendingSyncCount === 1 ? 'item' : 'items'} pending sync`}
              </span>
              {pendingSyncCount > 0 && isOnline && (
                <button
                  type="button"
                  onClick={handleManualSync}
                  disabled={isFlushingQueue}
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-sky-600 hover:bg-sky-700 text-white text-[10px] font-bold transition-colors disabled:opacity-60 whitespace-nowrap"
                >
                  <RefreshCw className={`w-2.5 h-2.5 ${isFlushingQueue ? 'animate-spin' : ''}`} />
                  <span>{isFlushingQueue ? 'Syncing…' : 'Sync Now'}</span>
                </button>
              )}
            </div>
          )}

          {/* Compact Live Location Pill (Farmer/non-partner portals only) */}
          {!isPartnerPortal && (
            <div className="relative min-w-0 mr-auto sm:mr-0">
            <button
              onClick={() => {
                setLocMenuOpen(!locMenuOpen)
                setNeedsManualPicker(false)
              }}
              className={`flex items-center gap-1 px-2 sm:px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors max-w-full ${
                location
                  ? 'bg-sky-50 hover:bg-sky-100 border-sky-200 text-sky-800'
                  : 'bg-amber-50 hover:bg-amber-100 border-amber-300 text-amber-800'
              }`}
              title={displayLocationName ? `Active Location: ${displayLocationName}` : 'Set your taluk or district'}
              aria-label="Location selector"
            >
              {gpsStatus === 'detecting' ? (
                <Loader2 className="w-3.5 h-3.5 text-sky-600 animate-spin shrink-0" />
              ) : (
                <MapPin className={`w-3.5 h-3.5 shrink-0 ${location ? 'text-sky-600' : 'text-amber-600'}`} />
              )}
              <span className="max-w-[115px] sm:max-w-[170px] truncate">
                {displayLocationName || (gpsStatus === 'detecting' ? 'Locating…' : 'Set District')}
              </span>
            </button>

            {(locMenuOpen || needsManualPicker) && (
              <>
                <div
                  className="fixed inset-0 z-50"
                  onClick={() => {
                    setLocMenuOpen(false)
                    setNeedsManualPicker(false)
                  }}
                />
                <div className="absolute left-0 sm:left-auto sm:right-0 mt-2 w-64 max-w-[calc(100vw-1.5rem)] bg-white rounded-xl shadow-xl border border-gray-200 p-2.5 z-[60] space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] uppercase font-bold text-gray-400">
                      Farm Location (Taluk / District)
                    </span>
                    <button
                      onClick={() => detectGpsLocation()}
                      className="flex items-center gap-1 text-[11px] font-semibold text-sky-600 hover:text-sky-700"
                      title="Detect live GPS location"
                    >
                      <NavigationIcon className="w-3 h-3" />
                      Use GPS
                    </button>
                  </div>

                  {gpsStatus === 'denied' && !location && (
                    <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1.5">
                      GPS permission denied. Please pick your district below for local weather & crop advice:
                    </p>
                  )}

                  {location && (
                    <div className="text-[11px] bg-sky-50 border border-sky-100 rounded-lg px-2.5 py-1.5 text-sky-900">
                      <span className="font-semibold">Active:</span> {displayLocationName || location.location_name}
                      {location.source === 'gps' && (
                        <span className="ml-1 text-[10px] text-emerald-700 font-semibold">(Live GPS)</span>
                      )}
                    </div>
                  )}

                  <div>
                    <label className="block text-[10px] font-semibold text-gray-500 mb-1">
                      Select District Manually
                    </label>
                    <select
                      value={
                        districts.find(
                          (d) =>
                            d.name === location?.location_name ||
                            d.district === location?.district ||
                            (location?.location_name && d.name.startsWith(location.location_name))
                        )?.id || ''
                      }
                      onChange={(e) => {
                        if (e.target.value) {
                          selectDistrict(e.target.value)
                          setLocMenuOpen(false)
                        }
                      }}
                      className="w-full text-xs bg-gray-50 border border-gray-300 rounded-lg px-2.5 py-1.5 text-gray-800 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    >
                      <option value="">-- Choose District --</option>
                      {districts.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.name}{d.name_kannada ? ` (${d.name_kannada})` : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </>
            )}
            </div>
          )}

          {/* Language Selector Dropdown */}
          <div className="relative shrink-0">
            <button
              onClick={() => setLangMenuOpen(!langMenuOpen)}
              className="flex items-center gap-1 sm:gap-1.5 px-2 sm:px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-gray-50 hover:bg-gray-100 border border-gray-200 text-gray-700 transition-colors shrink-0"
              title={t('select_language')}
              aria-label="Language selector"
            >
              <Globe className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
              <span className="font-bold max-w-[68px] sm:max-w-none truncate">{currentLanguage.name}</span>
            </button>

            {langMenuOpen && (
              <>
                <div className="fixed inset-0 z-50" onClick={() => setLangMenuOpen(false)} />
                <div className="absolute right-0 mt-2 w-48 max-w-[calc(100vw-1.5rem)] max-h-72 overflow-y-auto overscroll-contain bg-white rounded-xl shadow-xl border border-gray-200 py-1.5 z-[60]">
                  <div className="px-3 py-1 text-[10px] uppercase font-bold text-gray-400">
                    {t('select_language')}
                  </div>
                  {LANGUAGES.map((l) => (
                    <button
                      key={l.code}
                      onClick={() => {
                        setLang(l.code)
                        setLangMenuOpen(false)
                      }}
                      className={`w-full flex items-center justify-between px-3 py-1.5 text-xs text-left transition-colors ${
                        lang === l.code ? 'bg-emerald-50 text-emerald-700 font-bold' : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span>{l.flag}</span>
                        <span>{l.name}</span>
                      </div>
                      {lang === l.code ? (
                        <Check className="w-3.5 h-3.5 text-emerald-600" />
                      ) : (
                        <span className="text-[10px] text-gray-400">{l.label}</span>
                      )}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>

          {/* Quick WhatsApp Bot Shortcut Pill (Farmer/non-partner portals only) */}
          {!isPartnerPortal && (
            <button
              onClick={() => onTabChange('whatsapp')}
              className={`flex items-center gap-1.5 px-2 sm:px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-colors shrink-0 ${
                activeTab === 'whatsapp'
                  ? 'bg-emerald-700 text-white'
                  : 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200'
              }`}
              title="Open WhatsApp AI Advisory Simulator"
            >
              <MessageSquare className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden sm:inline">{t('whatsapp')}</span>
            </button>
          )}

          {/* Notification Bell Button (Farmer/non-partner portals only) */}
          {!isPartnerPortal && (
            <button
              onClick={onOpenNotifications || (() => onTabChange('notifications'))}
              className="relative p-1.5 sm:p-2 text-gray-600 hover:text-green-700 hover:bg-green-50 rounded-lg transition-colors shrink-0"
              aria-label="Notifications"
              title="Open Scheme & Relief Notifications"
            >
              <Bell className="w-5 h-5" />
              {unreadNotificationsCount > 0 && (
                <span className="absolute top-0.5 right-0.5 sm:top-1 sm:right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-red-600 text-white text-[10px] font-bold flex items-center justify-center ring-2 ring-white">
                  {unreadNotificationsCount}
                </span>
              )}
            </button>
          )}

          <button
            onClick={() => setDrawerOpen(true)}
            className={`p-1.5 sm:p-2 text-gray-500 hover:text-green-600 hover:bg-green-50 rounded-lg transition-colors shrink-0 ${isPartnerPortal ? 'md:hidden' : ''}`}
            aria-label="Open menu"
          >
            <Menu className="w-5 h-5" />
          </button>
        </div>
      </header>

      {/* Main content */}
      <main className={`flex-1 w-full min-w-0 overflow-y-auto overflow-x-hidden ${isFarmerPortal ? 'pb-24 sm:pb-20' : 'pb-8'}`}>
        {children}
      </main>

      {/* Bottom navigation bar (mobile, Farmer view) */}
      {isFarmerPortal && (
        <nav className="fixed bottom-0 left-0 right-0 z-20 bg-white border-t border-gray-200 safe-area-pb">
          <div className="flex items-center justify-around px-2 py-1">
            {bottomItems.map(item => {
              const Icon = item.icon
              const isActive = activeTab === item.id
              const itemLabel = t(item.id, item.label)
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`flex flex-col items-center gap-0.5 px-2 py-1.5 rounded-xl transition-all min-w-[52px]
                    ${isActive ? 'text-green-600 bg-green-50' : 'text-gray-400 hover:text-gray-600'}`}
                >
                  <Icon className={`w-5 h-5 ${isActive ? 'stroke-[2.5]' : 'stroke-2'}`} />
                  <span className={`text-[9px] font-medium leading-none ${isActive ? 'text-green-600' : ''}`}>
                    {itemLabel}
                  </span>
                  {isActive && <span className="w-1 h-1 rounded-full bg-green-500" />}
                </button>
              )
            })}
          </div>
        </nav>
      )}

      {/* Side drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-[70] flex">
          <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" onClick={() => setDrawerOpen(false)} />
          <div className="relative ml-auto w-72 bg-white h-full shadow-2xl flex flex-col">
            {/* Drawer header */}
            <div className="bg-gradient-to-br from-green-700 to-green-600 px-4 py-6">
              <button onClick={() => setDrawerOpen(false)} className="absolute top-3 right-3 text-white/70 hover:text-white p-1">
                <X className="w-5 h-5" />
              </button>
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-full bg-white/20 flex items-center justify-center">
                  <Sprout className="w-7 h-7 text-white" />
                </div>
                <div>
                  <h2 className="text-white font-bold">{t('app_title')}</h2>
                  <p className="text-green-200 text-xs">{t('app_subtitle')}</p>
                </div>
              </div>
            </div>

            {/* Authenticated Account Panel inside Mobile Drawer */}
            {user && (
              <div className="p-3.5 bg-slate-50 border-b border-gray-200 space-y-2.5">
                <div className="flex items-start gap-2.5">
                  <div className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${roleMeta.badgeBg}`}>
                    <RoleIcon className="w-5 h-5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-bold text-gray-900 truncate">{user.full_name}</p>
                    <div className="flex flex-wrap items-center gap-1 mt-1">
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${roleMeta.badgeBg}`}>
                        {roleMeta.label}
                      </span>
                      {user.linked_entity_id && (
                        <span className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border ${roleMeta.entityBg}`}>
                          {user.linked_entity_id}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {onSwitchRole && (
                    <button
                      type="button"
                      onClick={() => {
                        setDrawerOpen(false)
                        onSwitchRole()
                      }}
                      className="flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-white border border-gray-300 text-[11px] font-semibold text-gray-700 hover:bg-gray-100"
                    >
                      <ArrowLeftRight className="w-3.5 h-3.5" />
                      <span>Switch Role</span>
                    </button>
                  )}
                  {onLogout && (
                    <button
                      type="button"
                      onClick={() => {
                        setDrawerOpen(false)
                        onLogout()
                      }}
                      className="flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-white border border-red-200 text-[11px] font-semibold text-red-700 hover:bg-red-50"
                    >
                      <LogOut className="w-3.5 h-3.5" />
                      <span>Logout</span>
                    </button>
                  )}
                </div>
              </div>
            )}

            {/* Drawer nav items (Farmer/non-partner) or Language selector (Partner mobile drawer) */}
            {isPartnerPortal ? (
              <div className="flex-1 p-3.5 overflow-y-auto space-y-2">
                <div className="text-[10px] uppercase font-bold text-gray-400 px-1">
                  {t('select_language')}
                </div>
                <div className="space-y-1">
                  {LANGUAGES.map((l) => (
                    <button
                      key={l.code}
                      type="button"
                      onClick={() => {
                        setLang(l.code)
                        setDrawerOpen(false)
                      }}
                      className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs text-left transition-colors ${
                        lang === l.code
                          ? 'bg-emerald-50 text-emerald-700 font-bold border border-emerald-200'
                          : 'text-gray-700 hover:bg-gray-50 border border-transparent'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span>{l.flag}</span>
                        <span>{l.name}</span>
                      </div>
                      {lang === l.code ? (
                        <Check className="w-3.5 h-3.5 text-emerald-600" />
                      ) : (
                        <span className="text-[10px] text-gray-400">{l.label}</span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                <nav className="flex-1 py-3 overflow-y-auto">
                  {isFarmerPortal && onOpenLandModal && (
                    <button
                      type="button"
                      onClick={() => {
                        setDrawerOpen(false)
                        onOpenLandModal()
                      }}
                      className="w-full flex items-center gap-3 px-4 py-3 text-left transition-colors bg-emerald-50/70 hover:bg-emerald-100/80 text-emerald-900 border-b border-emerald-100"
                    >
                      <FileText className="w-5 h-5 flex-shrink-0 text-emerald-700" />
                      <div className="flex-1">
                        <p className="text-sm font-bold">My Land (RTC)</p>
                        <p className="text-xs text-emerald-700">ಪಹಣಿ / Landholding &amp; FRUITS ID</p>
                      </div>
                      <ChevronRight className="w-4 h-4 text-emerald-500" />
                    </button>
                  )}
                  {NAV_ITEMS.map(item => {
                    const Icon = item.icon
                    const isActive = activeTab === item.id
                    const itemLabel = t(item.id, item.label)
                    const subLabel = item.id === 'help_contacts' || item.id === 'livestock_pets'
                      ? t(`${item.id}_sub`, item.labelKn)
                      : item.labelKn
                    return (
                      <button
                        key={item.id}
                        onClick={() => { onTabChange(item.id); setDrawerOpen(false) }}
                        className={`w-full flex items-center gap-3 px-4 py-3 text-left transition-colors
                          ${isActive ? 'bg-green-50 border-r-4 border-green-600 text-green-700' : 'text-gray-600 hover:bg-gray-50'}`}
                      >
                        <Icon className="w-5 h-5 flex-shrink-0" />
                        <div className="flex-1">
                          <p className="text-sm font-medium">{itemLabel}</p>
                          <p className="text-xs text-gray-400">{subLabel}</p>
                        </div>
                        {!item.active && (
                          <span className="text-[10px] bg-amber-100 text-amber-600 px-1.5 py-0.5 rounded font-medium">Soon</span>
                        )}
                        <ChevronRight className="w-4 h-4 text-gray-300" />
                      </button>
                    )
                  })}
                </nav>

                <div className="px-4 py-3 border-t text-xs text-gray-400 text-center">
                  Karnataka Farmer Advisory · Indic Multilingual
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

export { ComingSoonPage, NAV_ITEMS }
