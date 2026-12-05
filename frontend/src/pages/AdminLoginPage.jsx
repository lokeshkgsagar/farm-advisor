import React, { useState } from 'react'
import {
  ArrowLeft,
  ShieldCheck,
  Lock,
  UserCheck,
  Eye,
  EyeOff,
  AlertCircle,
  Loader2,
  Sprout,
  ChevronDown,
  Terminal,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export default function AdminLoginPage({ onBackToPortals }) {
  const { login, sessionNotice, clearSessionNotice } = useAuth()

  const [identifier, setIdentifier] = useState('')
  const [pinInput, setPinInput] = useState('')
  const [showPin, setShowPin] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [showDevHint, setShowDevHint] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    clearSessionNotice?.()
    setErrorMsg('')

    const cleanedId = identifier.trim()
    const cleanedPin = pinInput.trim()

    if (!cleanedId) {
      setErrorMsg('Please enter your Admin ID, registered phone, or admin email.')
      return
    }
    if (!cleanedPin) {
      setErrorMsg('Please enter your Admin Security PIN / Password.')
      return
    }

    setSubmitting(true)
    try {
      await login({
        role: 'admin',
        phone_number: cleanedId,
        identifier: cleanedId,
        pin: cleanedPin,
      })
    } catch (err) {
      setErrorMsg(
        err?.response?.data?.detail ||
          'Authentication failed. Verify your Admin ID and Security PIN.'
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-[100dvh] bg-slate-950 text-slate-100 flex flex-col relative overflow-hidden">
      {/* Subtle executive background accents */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute -top-32 -right-32 w-96 h-96 rounded-full bg-emerald-500/10 blur-3xl" />
        <div className="absolute -bottom-32 -left-32 w-96 h-96 rounded-full bg-slate-800/40 blur-3xl" />
      </div>

      {/* Top Executive Bar */}
      <header className="relative z-10 border-b border-slate-800/80 bg-slate-900/70 backdrop-blur-md px-4 sm:px-6 py-3">
        <div className="max-w-4xl mx-auto flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={onBackToPortals}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5 text-emerald-400" />
            <span>Back to Portals</span>
          </button>

          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center">
              <Sprout className="w-4 h-4 text-emerald-400" />
            </div>
            <span className="text-xs font-bold tracking-wide text-slate-300 uppercase">
              Farm Advisor · Governance
            </span>
          </div>
        </div>
      </header>

      {/* Main Executive Card */}
      <main className="relative z-10 flex-1 flex items-center justify-center px-4 py-6">
        <div className="w-full max-w-md space-y-4">
          {sessionNotice && (
            <div className="bg-amber-950/70 border border-amber-700/60 text-amber-200 rounded-xl px-4 py-3 flex items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-amber-400 shrink-0" />
                <span>{sessionNotice}</span>
              </div>
              <button
                type="button"
                onClick={() => clearSessionNotice?.()}
                className="text-amber-300 hover:underline font-semibold shrink-0"
              >
                Dismiss
              </button>
            </div>
          )}

          <div className="bg-slate-900/90 backdrop-blur-xl border border-slate-800 rounded-2xl shadow-2xl overflow-hidden">
            {/* Authoritative Header */}
            <div className="px-6 pt-6 pb-5 border-b border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950/40">
              <div className="flex items-center gap-3.5">
                <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center shadow-inner shrink-0">
                  <ShieldCheck className="w-6 h-6 text-emerald-400" />
                </div>
                <div>
                  <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-[10px] font-bold uppercase tracking-wider text-emerald-300 mb-1">
                    Restricted Executive Access
                  </div>
                  <h1 className="text-lg font-extrabold text-white tracking-tight">
                    Admin Governance Portal
                  </h1>
                </div>
              </div>
              <p className="text-xs text-slate-400 mt-3 leading-relaxed">
                Sign in with your provisioned Admin credentials to inspect system telemetry, audit logs, daily WhatsApp alerts, and field portals.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="p-6 space-y-4">
              {errorMsg && (
                <div
                  role="alert"
                  className="bg-rose-950/70 border border-rose-700/70 text-rose-200 rounded-xl px-3.5 py-2.5 text-xs font-medium flex items-start gap-2"
                >
                  <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                  <span>{errorMsg}</span>
                </div>
              )}

              <div>
                <label
                  htmlFor="admin-identifier"
                  className="block text-xs font-bold text-slate-300 mb-1.5"
                >
                  Admin ID / Phone / Email
                </label>
                <div className="relative">
                  <UserCheck className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                  <input
                    id="admin-identifier"
                    type="text"
                    autoComplete="username"
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    placeholder="ADMIN-KA-01 or admin@farmadvisor.in"
                    className="w-full pl-10 pr-3.5 py-2.5 text-sm bg-slate-950/80 border border-slate-700 rounded-xl text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                    required
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="admin-pin"
                  className="block text-xs font-bold text-slate-300 mb-1.5"
                >
                  Security PIN / Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                  <input
                    id="admin-pin"
                    type={showPin ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={pinInput}
                    onChange={(e) => setPinInput(e.target.value)}
                    placeholder="Enter Security PIN or Password"
                    className="w-full pl-10 pr-10 py-2.5 text-sm font-mono tracking-wider bg-slate-950/80 border border-slate-700 rounded-xl text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPin((v) => !v)}
                    aria-label={showPin ? 'Hide security PIN' : 'Show security PIN'}
                    className="absolute right-3 top-3 text-slate-400 hover:text-emerald-400 transition-colors"
                  >
                    {showPin ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-3 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white font-bold text-sm shadow-lg shadow-emerald-950/50 flex items-center justify-center gap-2 transition-all"
              >
                {submitting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <ShieldCheck className="w-4 h-4" />
                )}
                <span>Sign In to Admin Console</span>
              </button>
            </form>

            {/* Collapsible Dev Credentials Helper */}
            <div className="px-6 pb-5 pt-1 border-t border-slate-800/80 bg-slate-950/40">
              <button
                type="button"
                onClick={() => setShowDevHint((v) => !v)}
                className="w-full flex items-center justify-between py-2 text-[11px] font-semibold text-slate-400 hover:text-slate-200 transition-colors"
              >
                <span className="flex items-center gap-1.5">
                  <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Local Dev Default Credentials</span>
                </span>
                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${showDevHint ? 'rotate-180' : ''}`} />
              </button>

              {showDevHint && (
                <div className="mt-1.5 rounded-xl bg-slate-900 border border-slate-800 p-3 flex items-center justify-between gap-2">
                  <div className="text-[11px] text-slate-300 font-mono space-y-0.5">
                    <div>ID: <span className="text-emerald-400 font-bold">ADMIN-KA-01</span></div>
                    <div>Email: <span className="text-slate-400">admin@farmadvisor.in</span></div>
                    <div>PIN: <span className="text-emerald-400 font-bold">1234</span></div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setIdentifier('ADMIN-KA-01')
                      setPinInput('1234')
                      setErrorMsg('')
                    }}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-emerald-600 border border-slate-700 hover:border-emerald-500 text-[11px] font-bold text-slate-200 hover:text-white transition-colors shrink-0"
                  >
                    Pre-fill
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
