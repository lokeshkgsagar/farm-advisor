import React, { useState, useEffect } from 'react'
import {
  ArrowLeft,
  Award,
  CheckCircle2,
  Printer,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sprout,
} from 'lucide-react'
import { dairyApi } from '../api/client'
import { OfficialCertificateSheet } from '../components/MilkYieldCertificateModal'

export default function VerifyCertificatePage({
  initialCertNumber = '',
  onBackToApp,
}) {
  const [certInput, setCertInput] = useState(initialCertNumber || '')
  const [activeCertNumber, setActiveCertNumber] = useState(initialCertNumber || '')
  const [loading, setLoading] = useState(Boolean(initialCertNumber))
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [showPrintSheet, setShowPrintSheet] = useState(false)

  useEffect(() => {
    setCertInput(initialCertNumber || '')
    setActiveCertNumber(initialCertNumber || '')
  }, [initialCertNumber])

  useEffect(() => {
    const trimmed = (activeCertNumber || '').trim()
    if (!trimmed) {
      setResult(null)
      setError('')
      setLoading(false)
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setError('')
    dairyApi
      .verifyCertificate(trimmed, controller.signal)
      .then((res) => {
        setResult(res.data)
        setLoading(false)
      })
      .catch((err) => {
        if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return
        setResult(null)
        setError(
          err?.response?.data?.detail ||
            `No certificate found matching "${trimmed}". Please check the MYC-... certificate ID.`
        )
        setLoading(false)
      })
    return () => controller.abort()
  }, [activeCertNumber])

  const handleSubmit = (e) => {
    e.preventDefault()
    const cleaned = certInput.trim().toUpperCase()
    if (!cleaned) return
    setActiveCertNumber(cleaned)
    if (typeof window !== 'undefined') {
      window.history.replaceState({}, '', `/verify-certificate/${encodeURIComponent(cleaned)}`)
    }
  }

  const cert = result?.certificate
  const verification = result?.verification
  const societyAuth = result?.society_authorization
  const pours = result?.pours || []
  const isAuthentic = Boolean(verification?.sha256_verified)

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Public Top Bar */}
      <header className="no-print bg-white border-b border-gray-200 px-4 py-3 sticky top-0 z-30 shadow-2xs">
        <div className="max-w-4xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-700 text-white flex items-center justify-center shrink-0">
              <Sprout className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-sm sm:text-base font-bold text-gray-900">
                Farm Advisor · Cattle Milk Yield Certificate Verifier
              </h1>
              <p className="text-[11px] text-gray-500">
                Public Buyer Verification · SHA-256 AMCS IoT Ledger Audit
              </p>
            </div>
          </div>

          {onBackToApp && (
            <button
              type="button"
              onClick={onBackToApp}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-gray-200 bg-white hover:bg-gray-50 text-xs font-semibold text-gray-700 cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Farm Advisor</span>
            </button>
          )}
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-6 space-y-5">
        {/* Certificate Lookup Form */}
        <form
          onSubmit={handleSubmit}
          className="no-print bg-white border border-gray-200 rounded-2xl p-4 sm:p-5 shadow-xs space-y-3"
        >
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-800">
            <Award className="w-4 h-4 text-emerald-600" />
            <span>Enter Certificate Number to Verify Authenticity</span>
          </div>
          <div className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-gray-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={certInput}
                onChange={(e) => setCertInput(e.target.value)}
                placeholder="e.g. MYC-DCS101-2026-001"
                className="w-full pl-9 pr-3 py-2 rounded-xl border border-gray-200 text-sm font-mono bg-gray-50 focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
            </div>
            <button
              type="submit"
              disabled={loading || !certInput.trim()}
              className="px-5 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-xs sm:text-sm disabled:opacity-50 cursor-pointer whitespace-nowrap"
            >
              {loading ? 'Verifying...' : 'Verify Certificate'}
            </button>
          </div>
          <p className="text-[11px] text-gray-500">
            Cattle buyers can scan the QR code on a printed cooperative certificate or enter the{' '}
            <code className="font-mono bg-gray-100 px-1 rounded">MYC-...</code> ID above to inspect
            AMCS IoT-verified daily milk yields and SHA-256 pour digests.
          </p>
        </form>

        {loading && (
          <div className="bg-white border border-gray-200 rounded-2xl p-10 text-center text-xs text-gray-500">
            Verifying cryptographic SHA-256 ledger digest and locked AMCS pours...
          </div>
        )}

        {error && !loading && (
          <div className="bg-red-50 border border-red-200 rounded-2xl p-5 flex items-start gap-3 text-red-900">
            <ShieldAlert className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <h2 className="text-sm font-bold">Certificate Verification Failed</h2>
              <p className="text-xs">{error}</p>
            </div>
          </div>
        )}

        {cert && !loading && (
          <div className="space-y-5">
            {/* Authenticity Status Banner */}
            <div
              className={`no-print rounded-2xl border p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                isAuthentic
                  ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
                  : 'bg-red-50 border-red-300 text-red-950'
              }`}
            >
              <div className="flex items-start gap-3">
                {isAuthentic ? (
                  <ShieldCheck className="w-7 h-7 text-emerald-600 shrink-0 mt-0.5" />
                ) : (
                  <ShieldAlert className="w-7 h-7 text-red-600 shrink-0 mt-0.5" />
                )}
                <div>
                  <span
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-extrabold tracking-wide ${
                      isAuthentic
                        ? 'bg-emerald-700 text-white'
                        : 'bg-red-700 text-white'
                    }`}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {verification?.badge_label || 'AUTHENTIC • AMCS IOT VERIFIED'}
                  </span>
                  <p className="text-xs mt-1.5 text-gray-700">
                    Authorized by <strong>{societyAuth?.authorized_by}</strong> (Society{' '}
                    <strong className="font-mono">{societyAuth?.society_code}</strong>) ·{' '}
                    {verification?.pours_checked}/{verification?.expected_pours} locked AMCS pours
                    cryptographically matched.
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setShowPrintSheet((v) => !v)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-emerald-300 text-emerald-900 hover:bg-emerald-100 text-xs font-bold cursor-pointer self-start sm:self-center shrink-0"
              >
                <Printer className="w-3.5 h-3.5" />
                <span>{showPrintSheet ? 'Hide Printable Sheet' : 'Printable Certificate View'}</span>
              </button>
            </div>

            {showPrintSheet && (
              <OfficialCertificateSheet certificate={cert} />
            )}

            {/* Farmer & Cattle Details + Verified Yield Metrics */}
            <div className="no-print bg-white border border-gray-200 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-100 pb-3">
                <div>
                  <div className="text-[11px] font-bold uppercase tracking-wider text-gray-500">
                    Certificate Number
                  </div>
                  <div className="text-lg font-extrabold font-mono text-emerald-900">
                    {cert.cert_number}
                  </div>
                </div>
                <div className="text-right text-xs text-gray-500">
                  <div>
                    Period: <strong className="text-gray-900">{cert.period_days} Days</strong> (
                    {cert.start_date} to {cert.end_date})
                  </div>
                  <div>
                    Issued:{' '}
                    <strong className="text-gray-900">
                      {cert.issued_at ? new Date(cert.issued_at).toLocaleString() : '—'}
                    </strong>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
                  <div className="text-[10px] font-bold uppercase text-gray-500">Farmer Name</div>
                  <div className="font-bold text-gray-900 mt-0.5">{cert.member_name}</div>
                  <div className="text-[11px] font-mono text-amber-800">{cert.farmer_id}</div>
                </div>

                <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
                  <div className="text-[10px] font-bold uppercase text-gray-500">Village &amp; Society</div>
                  <div className="font-bold text-gray-900 mt-0.5">{cert.village || '—'}</div>
                  <div className="text-[11px] font-mono text-gray-600">{cert.society_code}</div>
                </div>

                <div className="bg-blue-50/70 border border-blue-200 rounded-xl p-3">
                  <div className="text-[10px] font-bold uppercase text-blue-800">Cattle &amp; Lactation</div>
                  <div className="font-bold text-blue-950 mt-0.5">{cert.cattle_breed}</div>
                  <div className="text-[11px] text-blue-800">{cert.lactation_info}</div>
                </div>

                <div className="bg-indigo-50/70 border border-indigo-200 rounded-xl p-3">
                  <div className="text-[10px] font-bold uppercase text-indigo-800">Pashu Aadhaar Tag</div>
                  <div className="font-bold font-mono text-indigo-950 mt-0.5">
                    {cert.pashu_aadhaar_tag || 'Not Provided'}
                  </div>
                  <div className="text-[11px] text-indigo-800">Auth: {cert.authorized_by}</div>
                </div>
              </div>

              {/* Verified Yield Metrics Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                <div className="bg-emerald-700 text-white rounded-xl p-3 text-center">
                  <div className="text-[10px] font-bold uppercase text-emerald-100">Avg Daily Yield</div>
                  <div className="text-xl font-extrabold mt-0.5">
                    {Number(cert.avg_daily_litres).toFixed(2)} L/d
                  </div>
                </div>
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 text-center">
                  <div className="text-[10px] font-bold uppercase text-emerald-800">Peak Daily Yield</div>
                  <div className="text-xl font-extrabold text-emerald-950 mt-0.5">
                    {Number(cert.peak_day_litres).toFixed(2)} L
                  </div>
                </div>
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-center">
                  <div className="text-[10px] font-bold uppercase text-amber-800">Avg Fat %</div>
                  <div className="text-xl font-extrabold text-amber-950 mt-0.5">
                    {Number(cert.avg_fat).toFixed(2)}%
                  </div>
                </div>
                <div className="bg-sky-50 border border-sky-200 rounded-xl p-3 text-center">
                  <div className="text-[10px] font-bold uppercase text-sky-800">Avg SNF %</div>
                  <div className="text-xl font-extrabold text-sky-950 mt-0.5">
                    {Number(cert.avg_snf).toFixed(2)}%
                  </div>
                </div>
                <div className="col-span-2 sm:col-span-1 bg-indigo-50 border border-indigo-200 rounded-xl p-3 text-center">
                  <div className="text-[10px] font-bold uppercase text-indigo-800">Total Verified</div>
                  <div className="text-xl font-extrabold text-indigo-950 mt-0.5">
                    {Number(cert.total_litres).toFixed(2)} L
                  </div>
                </div>
              </div>

              {/* SHA-256 Digest Comparison */}
              <div className="bg-gray-50 border border-gray-200 rounded-xl p-3 text-[11px] font-mono space-y-1">
                <div>
                  <span className="text-gray-500">Stored SHA-256 Ledger Digest: </span>
                  <span className="text-gray-900 break-all">{verification?.stored_digest_hash}</span>
                </div>
                <div>
                  <span className="text-gray-500">Live Recomputed Digest: </span>
                  <span className={isAuthentic ? 'text-emerald-800 font-bold break-all' : 'text-red-700 font-bold break-all'}>
                    {verification?.recomputed_digest_hash}
                  </span>
                </div>
              </div>
            </div>

            {/* Underlying Locked Pour Records */}
            <div className="no-print bg-white border border-gray-200 rounded-2xl overflow-hidden shadow-xs">
              <div className="px-4 py-3 bg-gray-50 border-b border-gray-200 flex items-center justify-between">
                <h3 className="text-xs sm:text-sm font-bold text-gray-800">
                  Underlying Locked AMCS Pour Records ({pours.length})
                </h3>
                <span className="text-[11px] text-emerald-700 font-semibold">
                  Read-Only Buyer Audit Trail
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200">
                    <tr>
                      <th className="py-2.5 px-3">Date</th>
                      <th className="py-2.5 px-3">Shift</th>
                      <th className="py-2.5 px-3 text-right">Litres</th>
                      <th className="py-2.5 px-3 text-right">Fat %</th>
                      <th className="py-2.5 px-3 text-right">SNF %</th>
                      <th className="py-2.5 px-3">Device</th>
                      <th className="py-2.5 px-3 text-center">SHA-256 Pour Seal</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {pours.map((p) => (
                      <tr key={p.id} className="hover:bg-gray-50">
                        <td className="py-2 px-3 font-medium text-gray-900">{p.collection_date}</td>
                        <td className="py-2 px-3">
                          <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-amber-100 text-amber-800">
                            {p.shift}
                          </span>
                        </td>
                        <td className="py-2 px-3 text-right font-semibold">{p.litres} L</td>
                        <td className="py-2 px-3 text-right">{p.fat_pct}%</td>
                        <td className="py-2 px-3 text-right">{p.snf_pct}%</td>
                        <td className="py-2 px-3 font-mono text-[11px] text-gray-600">
                          {p.source_device || 'AMCS-IOT-SCALE'}
                        </td>
                        <td className="py-2 px-3 text-center">
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                            <ShieldCheck className="w-3 h-3" />
                            #{String(p.integrity_hash || '').slice(0, 10)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
