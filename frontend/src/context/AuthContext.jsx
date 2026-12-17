import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import {
  API_BASE_URL,
  authApi,
  configApi,
  AUTH_TOKEN_STORAGE_KEY,
  AUTH_USER_STORAGE_KEY,
  setOnUnauthorizedHandler,
} from '../api/client'

export const BACKEND_TO_PORTAL_ROLE = {
  farmer: 'farmer',
  amcs_operator: 'milk_collection_center',
  agri_shop: 'shop_owner',
  service_provider: 'service_provider',
  admin: 'admin',
}

export const PORTAL_TO_BACKEND_ROLE = {
  farmer: 'farmer',
  milk_collection_center: 'amcs_operator',
  collection_center: 'amcs_operator',
  shop_owner: 'agri_shop',
  service_provider: 'service_provider',
  admin: 'admin',
}

export function normalizeBackendRole(rawRole) {
  if (!rawRole) return null
  const cleaned = String(rawRole).trim().toLowerCase()
  if (cleaned in BACKEND_TO_PORTAL_ROLE) return cleaned
  if (cleaned in PORTAL_TO_BACKEND_ROLE) return PORTAL_TO_BACKEND_ROLE[cleaned]
  return null
}

export const PARTNER_PORTAL_ROLES = [
  'shop_owner',
  'milk_collection_center',
  'collection_center',
  'service_provider',
]

export function isPartnerPortalRole(portalRole) {
  return PARTNER_PORTAL_ROLES.includes(portalRole)
}

export function isFarmerPortalRole(portalRole) {
  return portalRole === 'farmer'
}

const AuthContext = createContext(null)

function readStoredUser() {
  try {
    if (typeof window === 'undefined') return null
    const raw = localStorage.getItem(AUTH_USER_STORAGE_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readStoredToken() {
  try {
    if (typeof window === 'undefined') return null
    return localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) || null
  } catch {
    return null
  }
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => readStoredToken())
  const [user, setUser] = useState(() => readStoredUser())
  const [isVerifying, setIsVerifying] = useState(() => Boolean(readStoredToken()))
  const [sessionNotice, setSessionNotice] = useState('')
  const [enableDemoControls, setEnableDemoControls] = useState(false)

  const persistSession = useCallback((nextToken, nextUser) => {
    setToken(nextToken || null)
    setUser(nextUser || null)
    try {
      if (typeof window !== 'undefined') {
        if (nextToken && nextUser) {
          localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, nextToken)
          localStorage.setItem(AUTH_USER_STORAGE_KEY, JSON.stringify(nextUser))
        } else {
          localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
          localStorage.removeItem(AUTH_USER_STORAGE_KEY)
        }
      }
    } catch {
      // Ignore storage write errors
    }
  }, [])

  const logout = useCallback(
    (notice = '') => {
      persistSession(null, null)
      setSessionNotice(notice || '')
    },
    [persistSession]
  )

  useEffect(() => {
    setOnUnauthorizedHandler((msg) => {
      logout(msg || 'Your session expired. Please sign in again.')
    })
    return () => setOnUnauthorizedHandler(null)
  }, [logout])

  useEffect(() => {
    if (!token) {
      setIsVerifying(false)
      return
    }
    let cancelled = false
    setIsVerifying(true)
    authApi
      .me()
      .then((res) => {
        if (cancelled) return
        if (res.data?.user) {
          persistSession(token, res.data.user)
        }
        setIsVerifying(false)
      })
      .catch((err) => {
        if (cancelled) return
        if (err?.response?.status === 401) {
          logout('Session expired or invalid. Please log in again.')
        }
        setIsVerifying(false)
      })
    return () => {
      cancelled = true
    }
  }, []) // Run once on startup to validate persisted token

  useEffect(() => {
    let active = true
    configApi
      .getConfig()
      .then((res) => {
        if (!active) return
        setEnableDemoControls(Boolean(res.data?.enable_demo_controls))
      })
      .catch(() => {
        if (active) setEnableDemoControls(false)
      })
    return () => {
      active = false
    }
  }, [])

  const login = useCallback(
    async (payload) => {
      const res = await authApi.login(payload)
      const { access_token, user: nextUser } = res.data || {}
      if (!access_token || !nextUser) {
        throw new Error('Authentication response missing token or user profile')
      }
      setSessionNotice('')
      persistSession(access_token, nextUser)
      return res.data
    },
    [persistSession]
  )

  const register = useCallback(
    async (payload) => {
      const res = await authApi.register(payload)
      const { access_token, user: nextUser } = res.data || {}
      if (!access_token || !nextUser) {
        throw new Error('Registration response missing token or user profile')
      }
      setSessionNotice('')
      persistSession(access_token, nextUser)
      return res.data
    },
    [persistSession]
  )

  const requestOtp = useCallback(async (payload) => {
    const res = await authApi.requestOtp(payload)
    return res.data
  }, [])

  const authFetch = useCallback(
    async (url, options = {}) => {
      const headers = new Headers(options.headers || {})
      const activeToken = token || readStoredToken()
      if (activeToken && !headers.has('Authorization')) {
        headers.set('Authorization', `Bearer ${activeToken}`)
      }
      const targetUrl =
        typeof url === 'string' && url.startsWith('/api')
          ? `${API_BASE_URL}${url}`
          : url
      const response = await fetch(targetUrl, { ...options, headers })
      if (response.status === 401 && !String(url).includes('/api/auth/')) {
        logout('Your session expired. Please sign in again.')
      }
      return response
    },
    [token, logout]
  )

  const role = user?.role || null
  const portalRole = BACKEND_TO_PORTAL_ROLE[role] || 'farmer'
  const isAuthenticated = Boolean(token && user)
  const isAdmin = role === 'admin'
  const showDemoControls = Boolean(enableDemoControls || isAdmin)

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        role,
        portalRole,
        isAuthenticated,
        isVerifying,
        enableDemoControls,
        showDemoControls,
        sessionNotice,
        clearSessionNotice: () => setSessionNotice(''),
        login,
        register,
        requestOtp,
        logout,
        authFetch,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
