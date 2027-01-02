import axios from 'axios'

export const AUTH_TOKEN_STORAGE_KEY = 'farmAdvisor_auth_token'
export const AUTH_USER_STORAGE_KEY = 'farmAdvisor_auth_user'
export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

let unauthorizedHandler = null

export function setOnUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
}

const api = axios.create({
  baseURL: API_BASE_URL.endsWith('/api') ? API_BASE_URL : `${API_BASE_URL}/api`,
  timeout: 15000,
})

api.interceptors.request.use((config) => {
  try {
    const token = typeof window !== 'undefined' ? localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) : null
    if (token && !config.headers?.Authorization) {
      config.headers = config.headers || {}
      config.headers.Authorization = `Bearer ${token}`
    }
  } catch {
    // Ignore storage read errors
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const reqUrl = String(error?.config?.url || '')
    const isAuthMutation =
      reqUrl.includes('/auth/login') ||
      reqUrl.includes('/auth/register') ||
      reqUrl.includes('/auth/request-otp')
    if (status === 401 && !isAuthMutation && unauthorizedHandler) {
      unauthorizedHandler(error?.response?.data?.detail || 'Session expired. Please sign in again.')
    }
    return Promise.reject(error)
  }
)

export const configApi = {
  getConfig: () => api.get('/config'),
}

export const authApi = {
  requestOtp: (data) => api.post('/auth/request-otp', data),
  login: (data) => api.post('/auth/login', data),
  register: (data) => api.post('/auth/register', data),
  me: () => api.get('/auth/me'),
}

export const adminApi = {
  getOverview: () => api.get('/admin/overview'),
  reviewVetDoctor: (doctorId, action) =>
    api.post(`/admin/vet-doctors/${encodeURIComponent(doctorId)}/review`, { action }),
  reviewServiceContact: (contactId, action) =>
    api.post(`/admin/service-contacts/${encodeURIComponent(contactId)}/review`, { action }),
  updateUserSubscription: (userId, plan, days = 30) =>
    api.post(`/admin/users/${encodeURIComponent(userId)}/subscription`, { plan, days }),
}

export const commodityApi = {
  getTicker: (state, district, locationName, lat, lon, language) => api.get('/commodities/ticker', {
    params: {
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(locationName ? { location_name: locationName } : {}),
      ...(lat != null ? { lat } : {}),
      ...(lon != null ? { lon } : {}),
      ...(language ? { language } : {}),
    },
  }),
  getAll: (category, state, district, locationName, lat, lon, language) => api.get('/commodities/', {
    params: {
      ...(category ? { category } : {}),
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(locationName ? { location_name: locationName } : {}),
      ...(lat != null ? { lat } : {}),
      ...(lon != null ? { lon } : {}),
      ...(language ? { language } : {}),
    },
  }),
  simulateTick: (id) => api.post(`/commodities/${id}/simulate-tick`),
}

export const weatherApi = {
  getLocations: (state, district) => api.get('/weather/locations', {
    params: {
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
    },
  }),
  getForecast: (lat, lon, locationName, state, language) => api.get('/weather/forecast', {
    params: {
      lat: lat ?? 12.9716,
      lon: lon ?? 77.5946,
      location_name: locationName ?? 'Bengaluru',
      ...(state ? { state } : {}),
      ...(language ? { language } : {}),
    },
  }),
}

export const marketApi = {
  getList: (state, district, locationName, lat, lon, language) => api.get('/markets/commodities/list', {
    params: {
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(locationName ? { location_name: locationName } : {}),
      ...(lat != null ? { lat } : {}),
      ...(lon != null ? { lon } : {}),
      ...(language ? { language } : {}),
    },
    timeout: 45000,
  }),
  getCommodityAnalytics: (commodityName, state, district, locationName, lat, lon, language, variety) =>
    api.get(`/markets/${encodeURIComponent(commodityName)}`, {
      params: {
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
        ...(language ? { language } : {}),
        ...(variety ? { variety } : {}),
      },
      timeout: 45000,
    }),
  getHistory: (commodityName, state, district, locationName, lat, lon, years = 6, variety, marketName, days) =>
    api.get('/markets/history', {
      params: {
        commodity: commodityName,
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
        ...(variety ? { variety } : {}),
        ...(marketName ? { market_name: marketName } : {}),
        ...(days != null ? { days } : {}),
        years,
      },
      timeout: 45000,
    }),
  getMandiHistory: (commodityName, marketName, state, district, locationName, lat, lon, days = 30, variety) =>
    api.get('/markets/mandi-history', {
      params: {
        commodity: commodityName,
        market_name: marketName,
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
        days,
        ...(variety ? { variety } : {}),
      },
      timeout: 45000,
    }),
  getCommodityMandis: (commodityName, state, district, locationName, lat, lon, variety) => {
    const cSlug = encodeURIComponent(
      String(commodityName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || commodityName
    )
    return api.get(`/markets/${cSlug}/mandis`, {
      params: {
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
        ...(variety ? { variety } : {}),
      },
      timeout: 45000,
    })
  },
  getMandiVarieties: (commodityName, marketName, state, district, locationName, lat, lon) => {
    const cSlug = encodeURIComponent(
      String(commodityName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || commodityName
    )
    const mSlug = encodeURIComponent(
      String(marketName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || marketName
    )
    return api.get(`/markets/${cSlug}/mandis/${mSlug}/varieties`, {
      params: {
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
      },
      timeout: 45000,
    })
  },
  getMandiVarietyAnalytics: (commodityName, marketName, variety, state, district, locationName, lat, lon, language) => {
    const cSlug = encodeURIComponent(
      String(commodityName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || commodityName
    )
    const mSlug = encodeURIComponent(
      String(marketName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || marketName
    )
    const vSlug = encodeURIComponent(
      String(variety || 'general').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'general'
    )
    return api.get(`/markets/${cSlug}/mandis/${mSlug}/varieties/${vSlug}`, {
      params: {
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(locationName ? { location_name: locationName } : {}),
        ...(lat != null ? { lat } : {}),
        ...(lon != null ? { lon } : {}),
        ...(language ? { language } : {}),
      },
      timeout: 45000,
    })
  },
  syncLive: (state = 'Karnataka', limit = 500) =>
    api.post('/markets/sync-live', null, { params: { state, limit } }),
  importAgmarknetCsv: (formData) =>
    api.post('/markets/import-agmarknet-csv', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
}

export const newsApi = {
  getCategories: ({ location, state, lang } = {}, signal) =>
    api.get('/news/categories', {
      params: {
        ...(location ? { location } : {}),
        ...(state ? { state } : {}),
        ...(lang ? { lang } : {}),
      },
      signal,
    }),
  getArticles: (categoryId, search, { location, state, lang, refresh } = {}, signal) =>
    api.get('/news/', {
      params: {
        category_id: categoryId || undefined,
        search: search || undefined,
        ...(location ? { location } : {}),
        ...(state ? { state } : {}),
        ...(lang ? { lang } : {}),
        ...(refresh ? { refresh: true } : {}),
      },
      signal,
      timeout: 35000,
    }),
  getArticle: (id, { location, state, lang } = {}) =>
    api.get(`/news/${id}`, {
      params: {
        ...(location ? { location } : {}),
        ...(state ? { state } : {}),
        ...(lang ? { lang } : {}),
      },
    }),
  getBrief: (id, { lang } = {}, signal) =>
    api.get(`/news/${encodeURIComponent(id)}/brief`, {
      params: {
        ...(lang ? { lang } : {}),
      },
      signal,
      timeout: 30000,
    }),
}

export const dairyApi = {
  getOverview: (loc = {}, signal) =>
    api.get('/dairy/', { params: loc, signal }),
  getAdvisory: (loc = {}, signal) =>
    api.get('/dairy/advisory', { params: loc, signal }),
  getProcurementRates: (milkType, loc = {}, signal) =>
    api.get('/dairy/procurement-rates', {
      params: { ...(milkType ? { milk_type: milkType } : {}), ...loc },
      signal,
    }),
  calculatePayout: (data) => api.post('/dairy/calculate-payout', data),
  syncCollection: (data, config = undefined) => api.post('/dairy/collection-sync', data, config),
  getCollectionLogs: (monthOrParams, signal) => {
    const params =
      typeof monthOrParams === 'string'
        ? { month: monthOrParams }
        : monthOrParams && typeof monthOrParams === 'object'
        ? monthOrParams
        : {}
    return api.get('/dairy/collection-logs', { params, signal })
  },
  getPassbook: (memberId, month, signal) =>
    api.get(`/dairy/passbook/${encodeURIComponent(memberId)}`, {
      params: month ? { month } : {},
      signal,
    }),
  getPours: (params = {}, signal) =>
    api.get('/dairy/pours', { params, signal }),
  getSmsLogs: (limit = 15, signal) =>
    api.get('/dairy/sms-logs', { params: { limit }, signal }),
  settleMonthToFinance: (month) =>
    api.post('/dairy/settle-month-to-finance', null, { params: month ? { month } : {} }),
  getMembers: (q, signal) =>
    api.get('/dairy/members', { params: q ? { q } : {}, signal }),
  upsertMember: (data) => api.post('/dairy/members', data),
  getMemberMonthlyHistory: (farmerId, month, signal) =>
    api.get(`/dairy/members/${encodeURIComponent(farmerId)}/monthly-history`, {
      params: month ? { month } : {},
      signal,
    }),
  amcsSync: (data) => api.post('/dairy/amcs-sync', data),
  amcsCsv: (formData) =>
    api.post('/dairy/amcs-csv', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  getSecurityAlerts: (limit = 50, alertType, signal) =>
    api.get('/dairy/security-alerts', {
      params: { limit, ...(alertType ? { alert_type: alertType } : {}) },
      signal,
    }),
  getBreeds: (tempC, animalType, loc = {}, signal) =>
    api.get('/dairy/breeds', {
      params: { temp_c: tempC, animal_type: animalType, ...loc },
      signal,
    }),
  getFeedPlans: (animalType, stage, loc = {}, signal) =>
    api.get('/dairy/feed-plans', {
      params: { animal_type: animalType, stage, ...loc },
      signal,
    }),
  getBreedingGuide: (damBreed, loc = {}, signal) =>
    api.get('/dairy/breeding-guide', {
      params: { ...(damBreed ? { dam_breed: damBreed } : {}), ...loc },
      signal,
    }),
  getDiseaseAdvisor: (symptom, loc = {}, signal) =>
    api.get('/dairy/disease-advisor', {
      params: { ...(symptom ? { symptom } : {}), ...loc },
      signal,
    }),
  getCattleMarket: (loc = {}, signal) =>
    api.get('/dairy/cattle-market', {
      params: {
        state: loc?.state || undefined,
        district: loc?.district || undefined,
        location_name: loc?.location_name || undefined,
        include_all_india: loc?.include_all_india ? true : false,
      },
      signal,
    }),
  getDoctors: (doctorType, search, language, signal) => {
    const isSignal = language && typeof language === 'object' && 'aborted' in language
    const resolvedLang = isSignal ? undefined : language
    const resolvedSignal = isSignal ? language : signal
    return api.get('/dairy/doctors', {
      params: {
        doctor_type: doctorType || undefined,
        search: search || undefined,
        language: resolvedLang || undefined,
      },
      signal: resolvedSignal,
    })
  },
  createDoctor: (data) => api.post('/dairy/doctors', data),
  getCattle: ({ state, district, location_name, include_all_india = false, breed, animal_type, min_price, max_price, sort_by, language } = {}, signal) =>
    api.get('/dairy/cattle', {
      params: {
        state: state || undefined,
        district: district || undefined,
        location_name: location_name || undefined,
        include_all_india: Boolean(include_all_india),
        breed: breed || undefined,
        animal_type: animal_type || undefined,
        min_price: min_price !== '' && min_price != null ? min_price : undefined,
        max_price: max_price !== '' && max_price != null ? max_price : undefined,
        sort_by: sort_by || undefined,
        language: language || undefined,
      },
      signal,
    }),
  createCattle: (data) => api.post('/dairy/cattle', data),
  deleteCattle: (id) => api.delete(`/dairy/cattle/${id}`),
  issueCertificate: (data) => api.post('/dairy/certificates/issue', data),
  verifyCertificate: (certNumber, signal) =>
    api.get(`/dairy/certificates/verify/${encodeURIComponent(certNumber)}`, { signal }),
  getMemberCertificates: (farmerId, signal) =>
    api.get(`/dairy/members/${encodeURIComponent(farmerId)}/certificates`, { signal }),
}

export const helpApi = {
  getContacts: (category, search, language) =>
    api.get('/help-directory/contacts', {
      params: {
        category: category || undefined,
        search: search || undefined,
        language: language || undefined,
      },
    }),
  createContact: (data) => api.post('/help-directory/contacts', data),
  applyContact: (data) => api.post('/help-directory/contacts/apply', data),
  deleteContact: (id) => api.delete(`/help-directory/contacts/${id}`),
}

export const shopInventoryApi = {
  list: (sellerUserId) =>
    api.get('/shop/inventory', {
      params: sellerUserId ? { seller_user_id: sellerUserId } : {},
    }),
  create: (data) => api.post('/shop/inventory', data),
  update: (itemId, data) => api.patch(`/shop/inventory/${encodeURIComponent(itemId)}`, data),
  remove: (itemId) => api.delete(`/shop/inventory/${encodeURIComponent(itemId)}`),
}

export const catalogOffersApi = {
  searchOffers: ({ q, district, category, language } = {}) =>
    api.get('/catalog/search-offers', {
      params: {
        ...(q ? { q } : {}),
        ...(district ? { district } : {}),
        ...(category ? { category } : {}),
        language: language || undefined,
      },
    }),
}

export const shopsApi = {
  matchForScan: ({ district, recommended_input, query, crop, limit = 6 } = {}, signal) =>
    api.get('/shops/match-for-scan', {
      params: {
        ...(district ? { district } : {}),
        ...(recommended_input ? { recommended_input } : {}),
        ...(query ? { query } : {}),
        ...(crop ? { crop } : {}),
        limit,
      },
      signal,
    }),
}

export const insightsApi = {
  getDemandRadar: ({ district, taluk, days = 15, seller_user_id } = {}) =>
    api.get('/insights/demand-radar', {
      params: {
        ...(district && district !== 'ALL' ? { district } : {}),
        ...(taluk ? { taluk } : {}),
        days,
        ...(seller_user_id ? { seller_user_id } : {}),
      },
    }),
  getDiversificationInsights: ({ district, days = 30 } = {}) =>
    api.get('/insights/diversification', {
      params: {
        ...(district && district !== 'ALL' ? { district } : {}),
        days,
      },
    }),
  getVerifiedPurchases: ({ district, days = 30 } = {}) =>
    api.get('/insights/verified-purchases', {
      params: {
        ...(district && district !== 'ALL' ? { district } : {}),
        days,
      },
    }),
}

export const ledgerApi = {
  scanProducts: (formData, signal = undefined) =>
    api.post('/ledger/scan-products', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
      ...(signal ? { signal } : {}),
    }),
  parseVoiceExpense: (transcript, language = 'en') =>
    api.post('/ledger/parse-voice-expense', { transcript, language }, { timeout: 30000 }),
}

export const analyticsApi = {
  trackDiversificationEvent: (payload) =>
    api.post('/analytics/diversification-event', payload),
  trackDiversificationEventKeepalive: (payload) => {
    try {
      const base = API_BASE_URL.endsWith('/api') ? API_BASE_URL : `${API_BASE_URL}/api`
      const token =
        typeof window !== 'undefined' ? localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) : null
      const headers = {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      }
      if (typeof fetch === 'function') {
        return fetch(`${base}/analytics/diversification-event`, {
          method: 'POST',
          headers,
          body: JSON.stringify(payload),
          keepalive: true,
        }).catch(() => {})
      }
    } catch {
      // Ignore keepalive beacon errors
    }
    return Promise.resolve()
  },
}

export const livestockPetsApi = {
  getListings: ({ category, min_price, max_price, sort_by, language } = {}) =>
    api.get('/livestock-pets', {
      params: {
        category: category || undefined,
        min_price: min_price !== '' && min_price != null ? min_price : undefined,
        max_price: max_price !== '' && max_price != null ? max_price : undefined,
        sort_by: sort_by || undefined,
        language: language || undefined,
      },
    }),
  createListing: (data) => api.post('/livestock-pets', data),
  deleteListing: (id) => api.delete(`/livestock-pets/${id}`),
}

export const voiceApi = {
  getLanguages: () => api.get('/voice/languages'),
  textQuery: (text, language, keyterms, location = null, signal = undefined, extraContext = null) => api.post('/voice/text-query', {
    text,
    language,
    keyterms: keyterms || [
      "APMC", "mandi", "paddy", "arecanut", "NPK", "urea",
      "DAP", "fungicide", "blight", "PM-KISAN", "KCC", "acre", "barrel"
    ],
    ...(location?.lat != null ? { lat: location.lat } : {}),
    ...(location?.lon != null ? { lon: location.lon } : {}),
    ...(location?.location_name ? { location_name: location.location_name } : {}),
    ...(location?.district ? { district: location.district } : {}),
    ...(extraContext && typeof extraContext === 'object' ? extraContext : {}),
  }, { timeout: 60000, ...(signal ? { signal } : {}) }),
  voiceQuery: (formData, signal = undefined) => api.post('/voice/query', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
    ...(signal ? { signal } : {}),
  }),
  stt: (formData, signal = undefined) => api.post('/voice/stt', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
    ...(signal ? { signal } : {}),
  }),
  tts: (text, language = 'kn-IN', signal = undefined) => api.post('/voice/tts', { text, language }, {
    timeout: 30000,
    ...(signal ? { signal } : {}),
  }),
}

export const scanApi = {
  getModes: () => api.get('/scan/modes'),
  scan: (formData, signal = undefined) => api.post('/scan/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
    ...(signal ? { signal } : {}),
  }),
  followUp: (payload, signal = undefined) => api.post('/scan/follow-up', payload, {
    timeout: 45000,
    ...(signal ? { signal } : {}),
  }),
}

export const notificationApi = {
  getAll: (category = null, lang = null) => {
    const params =
      category && typeof category === 'object' && !Array.isArray(category)
        ? category
        : {
            ...(category ? { category } : {}),
            ...(lang ? { lang } : {}),
          }
    return api.get('/notifications/', { params })
  },
  getUnreadCount: () => api.get('/notifications/unread-count'),
  markRead: (id) => api.post(`/notifications/${id}/read`),
  markAllRead: () => api.post('/notifications/mark-all-read'),
  toggleChecklist: (notificationId, docKey, isCompleted) =>
    api.post(`/notifications/${notificationId}/checklist/${docKey}`, { is_completed: isCompleted }),
}

export const profileApi = {
  getLandProfile: ({ user_id, phone_number } = {}, signal) =>
    api.get('/profile/land', {
      params: {
        ...(user_id ? { user_id } : {}),
        ...(phone_number ? { phone_number } : {}),
      },
      signal,
    }),
  upsertLandProfile: (payload) => api.post('/profile/land', payload),
  getLandholding: ({ user_id, phone_number } = {}, signal) =>
    api.get('/profile/landholding', {
      params: {
        ...(user_id ? { user_id } : {}),
        ...(phone_number ? { phone_number } : {}),
      },
      signal,
    }),
  putLandholding: (payload) => api.put('/profile/landholding', payload),
  extractRtc: (formData, signal = undefined) =>
    api.post('/profile/landholding/extract-rtc', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
      ...(signal ? { signal } : {}),
    }),
}

export const schemesApi = {
  getSchemes: ({ state, district, location_name, category = 'all', language = 'en-IN' } = {}, signal) =>
    api.get('/schemes/', {
      params: {
        ...(state ? { state } : {}),
        ...(district ? { district } : {}),
        ...(location_name ? { location_name } : {}),
        category,
        language,
      },
      signal,
    }),
  getEligibleSchemes: ({ user_id, state, category = 'all', language = 'en-IN' } = {}, signal) =>
    api.get('/schemes/eligible', {
      params: {
        ...(user_id ? { user_id } : {}),
        ...(state ? { state } : {}),
        category,
        language,
      },
      signal,
    }),
  toggleChecklist: (schemeId, { document_name, farmer_id, checked } = {}) =>
    api.post(`/schemes/${encodeURIComponent(schemeId)}/checklist`, {
      document_name,
      ...(farmer_id ? { farmer_id } : {}),
      ...(checked !== undefined ? { checked } : {}),
    }),
  sendCowInsuranceReminder: (data = {}) =>
    api.post('/schemes/cow-insurance/test-reminder', data),
}

export const whatsappApi = {
  simulate: (payload) => api.post('/whatsapp/simulate', payload),
  verifyWebhook: (params) => api.get('/whatsapp/webhook', { params }),
}

export const financeApi = {
  getLedger: (cropTag, entryType, language) =>
    api.get('/finance/ledger', {
      params: {
        crop_tag: cropTag || undefined,
        entry_type: entryType || undefined,
        language: language || undefined,
      },
    }),
  addLedgerEntry: (data, config = undefined) => api.post('/finance/ledger', data, config),
  deleteLedgerEntry: (id) => api.delete(`/finance/ledger/${id}`),
  calculateKcc: (data) => api.post('/finance/kcc/calculate', data),
  getProfitComparison: (soilType, tempC, language) =>
    api.get('/finance/profit-comparison', {
      params: {
        soil_type: soilType,
        temp_c: tempC,
        language: language || undefined,
      },
    }),
  getAdvisory: (language) =>
    api.get('/finance/advisory', {
      params: { language: language || undefined },
    }),
  allocateWealth: (data) => api.post('/finance/wealth/allocate', data),
  checkPanLoans: (data) => api.post('/finance/wealth/pan-loans', data),
  addLoan: (data) => api.post('/finance/wealth/loans', data),
  closeLoan: (loanId) => api.patch(`/finance/wealth/loans/${loanId}/close`),
  getInvestPlan: (data) => api.post('/finance/wealth/invest-plan', data),
  calculateReturns: (data) => api.post('/finance/wealth/calculate-returns', data),
}

export const successRatesApi = {
  getSuccessRates: ({ entity_type, category, district, q, limit } = {}) =>
    api.get('/success-rates', {
      params: {
        ...(entity_type ? { entity_type } : {}),
        ...(category ? { category } : {}),
        ...(district ? { district } : {}),
        ...(q ? { q } : {}),
        ...(limit ? { limit } : {}),
      },
    }),
  getEntityDetail: (entityId) => api.get(`/success-rates/${entityId}`),
  submitReview: (data) => api.post('/reviews', data),
  getBusinessLedger: ({ business_role, business_name, district } = {}) =>
    api.get('/business-ledger', {
      params: {
        ...(business_role ? { business_role } : {}),
        ...(business_name ? { business_name } : {}),
        ...(district ? { district } : {}),
      },
    }),
  addBusinessLedgerEntry: (data) => api.post('/business-ledger', data),
  deleteBusinessLedgerEntry: (id) => api.delete(`/business-ledger/${id}`),
}

export default api
