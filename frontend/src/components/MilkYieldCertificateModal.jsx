import React, { useState, useEffect } from 'react'
import {
  Award,
  CheckCircle2,
  Copy,
  ExternalLink,
  Printer,
  QrCode,
  ShieldCheck,
  X,
} from 'lucide-react'
import { dairyApi } from '../api/client'

const BREED_PRESETS = [
  'HF Cross',
  'Jersey Cross',
  'Murrah Buffalo',
  'Malnad Gidda',
  'Hallikar',
  'Gir',
  'Mehsana Buffalo',
  'Sahiwal',
]

const LACTATION_PRESETS = [
  '1st Lactation',
  '2nd Lactation',
  '3rd Lactation',
  '4th+ Lactation',
  'Heifer / Early Lactation',
]

export function CertificateQrBlock({ verifyUrl, certNumber }) {
  const [imgFailed, setImgFailed] = useState(false)
  const qrSrc = `https://api.qrserver.com/v1/create-qr-code/?size=140x140&data=${encodeURIComponent(verifyUrl)}`

  if (imgFailed) {
    return (
      <div className="w-[116px] h-[116px] border-2 border-gray-800 rounded-lg bg-white p-2 flex flex-col items-center justify-center text-center gap-1">
        <QrCode className="w-10 h-10 text-gray-800" />
        <span className="text-[9px] font-mono font-bold text-gray-800 break-all leading-tight">
          {certNumber}
        </span>
      </div>
    )
  }

  return (
    <img
      src={qrSrc}
      alt={`QR verification code for ${certNumber}`}
      width={116}
      height={116}
      onError={() => setImgFailed(true)}
      className="w-[116px] h-[116px] rounded-lg border border-gray-300 bg-white p-1"
    />
  )
}

export function OfficialCertificateSheet({ certificate, onOpenVerifier }) {
  const [copied, setCopied] = useState(false)
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost:5173'
  const verifyPath = certificate.verification_path || `/verify-certificate/${certificate.cert_number}`
  const verifyUrl = `${origin}${verifyPath}`

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(verifyUrl)
      setCopied(true)
      setTimeout(() => setCopied(false), 2200)
    } catch {
      setCopied(false)
    }
  }

  const formattedIssueDate = certificate.issued_at
    ? new Date(certificate.issued_at).toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })
    : new Date().toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })

  return (
    <div className="space-y-4">
      {/* Action Bar (hidden during print) */}
      <div className="no-print flex flex-wrap items-center justify-between gap-2 bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5">
        <div className="flex items-center gap-2 text-xs font-bold text-emerald-900">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          <span>Certificate Authorized &amp; SHA-256 Sealed ({certificate.cert_number})</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleCopyLink}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-emerald-300 text-emerald-900 hover:bg-emerald-100 text-xs font-bold cursor-pointer"
          >
            <Copy className="w-3.5 h-3.5" />
            <span>{copied ? 'Copied!' : 'Copy Buyer Verification Link'}</span>
          </button>
          {onOpenVerifier && (
            <button
              type="button"
              onClick={() => onOpenVerifier(certificate.cert_number)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-blue-300 text-blue-900 hover:bg-blue-50 text-xs font-bold cursor-pointer"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              <span>Buyer View</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold shadow-xs cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>Print / Save Official PDF</span>
          </button>
        </div>
      </div>

      {/* Print-Ready Certificate Document */}
      <div className="print-certificate-sheet bg-white border-4 border-double border-emerald-800 rounded-2xl p-5 sm:p-6 space-y-5 text-gray-900 shadow-sm">
        {/* Society Letterhead */}
        <div className="border-b-2 border-emerald-800/30 pb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-12 h-12 rounded-xl bg-emerald-800 text-white flex items-center justify-center shrink-0">
              <Award className="w-7 h-7" />
            </div>
            <div>
              <div className="text-[11px] font-bold uppercase tracking-widest text-emerald-800">
                Authorized Milk Producer Cooperative Society · AMCS Verified
              </div>
              <h2 className="text-lg sm:text-xl font-extrabold text-gray-950 tracking-tight">
                OFFICIAL CATTLE MILK YIELD CERTIFICATE
              </h2>
              <div className="text-xs text-gray-600 font-medium">
                Society Code: <strong className="font-mono text-gray-900">{certificate.society_code}</strong> ·
                Issued: <strong>{formattedIssueDate}</strong>
              </div>
            </div>
          </div>

          <div className="bg-emerald-50 border border-emerald-300 rounded-xl px-3.5 py-2 text-left sm:text-right shrink-0">
            <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-800">
              Certificate ID
            </div>
            <div className="text-sm font-extrabold font-mono text-emerald-950">
              {certificate.cert_number}
            </div>
            <div className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-700 mt-0.5">
              <ShieldCheck className="w-3 h-3" />
              {certificate.status || 'AUTHORIZED'}
            </div>
          </div>
        </div>

        {/* Farmer & Cattle Identity Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
          <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
              Farmer Name
            </div>
            <div className="text-sm font-bold text-gray-900 mt-0.5">{certificate.member_name}</div>
          </div>

          <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-amber-800">
              Milk Union Member ID
            </div>
            <div className="text-sm font-bold font-mono text-amber-950 mt-0.5">
              {certificate.farmer_id}
            </div>
          </div>

          <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
              Village / Society Area
            </div>
            <div className="text-sm font-bold text-gray-900 mt-0.5">
              {certificate.village || 'Registered Society Member'}
            </div>
          </div>

          <div className="bg-blue-50/60 border border-blue-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-blue-800">
              Cattle Breed &amp; Lactation
            </div>
            <div className="text-sm font-bold text-blue-950 mt-0.5">
              {certificate.cattle_breed} · {certificate.lactation_info}
            </div>
          </div>

          <div className="bg-indigo-50/60 border border-indigo-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-indigo-800">
              12-Digit Pashu Aadhaar Tag
            </div>
            <div className="text-sm font-bold font-mono text-indigo-950 mt-0.5">
              {certificate.pashu_aadhaar_tag || 'Not Provided'}
            </div>
          </div>

          <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
              Verified Recording Window
            </div>
            <div className="text-xs font-bold text-gray-900 mt-0.5">
              {certificate.period_days} Days ({certificate.start_date} to {certificate.end_date})
            </div>
            <div className="text-[10px] text-gray-500">
              {certificate.total_pours} locked AMCS pours
            </div>
          </div>
        </div>

        {/* Highlighted Yield Metrics Grid */}
        <div className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-900">
            AMCS IoT-Verified Milk Yield Performance
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
            <div className="bg-emerald-700 text-white rounded-xl p-3 text-center">
              <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-100">
                Avg Daily Yield
              </div>
              <div className="text-xl font-extrabold mt-1">
                {Number(certificate.avg_daily_litres).toFixed(2)}
              </div>
              <div className="text-[10px] text-emerald-100">Litres / day</div>
            </div>

            <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 text-center">
              <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-800">
                Peak Daily Yield
              </div>
              <div className="text-xl font-extrabold text-emerald-950 mt-1">
                {Number(certificate.peak_day_litres).toFixed(2)}
              </div>
              <div className="text-[10px] text-emerald-700">Litres (Max Day)</div>
            </div>

            <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-center">
              <div className="text-[10px] font-bold uppercase tracking-wider text-amber-800">
                Avg Fat %
              </div>
              <div className="text-xl font-extrabold text-amber-950 mt-1">
                {Number(certificate.avg_fat).toFixed(2)}%
              </div>
              <div className="text-[10px] text-amber-700">Analyzer Verified</div>
            </div>

            <div className="bg-sky-50 border border-sky-200 rounded-xl p-3 text-center">
              <div className="text-[10px] font-bold uppercase tracking-wider text-sky-800">
                Avg SNF %
              </div>
              <div className="text-xl font-extrabold text-sky-950 mt-1">
                {Number(certificate.avg_snf).toFixed(2)}%
              </div>
              <div className="text-[10px] text-sky-700">Analyzer Verified</div>
            </div>

            <div className="col-span-2 sm:col-span-1 bg-indigo-50 border border-indigo-200 rounded-xl p-3 text-center">
              <div className="text-[10px] font-bold uppercase tracking-wider text-indigo-800">
                Total Verified Litres
              </div>
              <div className="text-xl font-extrabold text-indigo-950 mt-1">
                {Number(certificate.total_litres).toFixed(2)} L
              </div>
              <div className="text-[10px] text-indigo-700">{certificate.total_pours} pours</div>
            </div>
          </div>
        </div>

        {/* QR Code + SHA-256 Ledger Seal + Secretary Stamp */}
        <div className="border-t-2 border-dashed border-gray-300 pt-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <CertificateQrBlock verifyUrl={verifyUrl} certNumber={certificate.cert_number} />
            <div className="space-y-1 text-xs max-w-xs">
              <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
                Scan QR to Verify Authenticity
              </div>
              <div className="font-mono text-[10px] text-blue-800 break-all">{verifyUrl}</div>
              <div className="pt-1">
                <span className="text-[10px] font-bold uppercase text-gray-500 block">
                  SHA-256 Ledger Seal
                </span>
                <span
                  title={certificate.ledger_digest_hash}
                  className="inline-block font-mono text-[11px] font-bold bg-gray-100 border border-gray-300 px-2 py-0.5 rounded text-gray-900"
                >
                  #{String(certificate.ledger_digest_hash || '').slice(0, 16)}...
                </span>
              </div>
            </div>
          </div>

          <div className="border-2 border-emerald-700 rounded-xl px-4 py-3 bg-emerald-50/40 text-left sm:text-right min-w-[210px] self-stretch sm:self-auto flex flex-col justify-center">
            <div className="text-[10px] font-bold uppercase tracking-widest text-emerald-800">
              Authorized Society Secretary Stamp
            </div>
            <div className="text-sm font-extrabold text-gray-950 mt-1">
              {certificate.authorized_by}
            </div>
            <div className="text-[11px] text-emerald-800 font-semibold">
              Secretary / AMCS Officer · {certificate.society_code}
            </div>
            <div className="text-[10px] font-mono text-gray-500 mt-1">
              Digitally Signed · {formattedIssueDate}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function MilkYieldCertificateModal({
  isOpen,
  onClose,
  member,
  initialCertificate = null,
  defaultSecretary = 'Suresh Naik',
  defaultSocietyCode = 'DCS-KA-101',
  onIssued,
  onOpenVerifier,
}) {
  const [cattleBreed, setCattleBreed] = useState('HF Cross')
  const [lactationInfo, setLactationInfo] = useState('2nd Lactation')
  const [pashuTag, setPashuTag] = useState('')
  const [periodDays, setPeriodDays] = useState(30)
  const [authorizedBy, setAuthorizedBy] = useState(defaultSecretary || 'Suresh Naik')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [issuedCert, setIssuedCert] = useState(initialCertificate)

  useEffect(() => {
    setIssuedCert(initialCertificate || null)
    setError('')
    setPashuTag('')
    setCattleBreed('HF Cross')
    setLactationInfo('2nd Lactation')
    setPeriodDays(30)
    setAuthorizedBy(defaultSecretary || 'Suresh Naik')
  }, [isOpen, initialCertificate, member?.farmer_id, defaultSecretary])

  if (!isOpen) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    const cleanedTag = pashuTag.replace(/[\s-]+/g, '').trim()
    if (cleanedTag && !/^\d{12}$/.test(cleanedTag)) {
      setError('Pashu Aadhaar Ear-Tag ID must be exactly 12 digits (or leave blank).')
      return
    }
    if (!authorizedBy.trim()) {
      setError('Please enter the Authorizing Secretary Name.')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      const res = await dairyApi.issueCertificate({
        farmer_id: member.farmer_id,
        cattle_breed: cattleBreed.trim(),
        lactation_info: lactationInfo.trim(),
        ...(cleanedTag ? { pashu_aadhaar_tag: cleanedTag } : {}),
        period_days: periodDays,
        authorized_by: authorizedBy.trim(),
        society_code: defaultSocietyCode || 'DCS-KA-101',
      })
      const cert = res.data?.certificate || res.data
      setIssuedCert(cert)
      onIssued?.(cert)
    } catch (err) {
      setError(
        err?.response?.data?.detail ||
          'Failed to issue Cattle Milk Yield Certificate. Ensure this member has locked AMCS pours.'
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl border border-gray-200 shadow-2xl w-full max-w-3xl max-h-[92vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="no-print px-5 py-4 bg-gradient-to-r from-emerald-800 to-teal-700 text-white flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Award className="w-5 h-5 text-emerald-200 shrink-0" />
            <div>
              <h3 className="text-base font-bold">
                {issuedCert
                  ? 'Authorized Cattle Milk Yield Certificate'
                  : 'Authorize Cattle Milk Yield Certificate'}
              </h3>
              <p className="text-[11px] text-emerald-100">
                {member
                  ? `${member.name} (${member.farmer_id})${member.village ? ` · ${member.village}` : ''}`
                  : issuedCert
                    ? `${issuedCert.member_name} (${issuedCert.farmer_id})`
                    : ''}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-white cursor-pointer"
            aria-label="Close certificate modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-5 overflow-y-auto space-y-4">
          {issuedCert ? (
            <OfficialCertificateSheet
              certificate={issuedCert}
              onOpenVerifier={(certNum) => {
                onClose?.()
                onOpenVerifier?.(certNum)
              }}
            />
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 text-xs text-emerald-900">
                Computes verified yield metrics strictly from <strong>confirmed locked AMCS pours</strong>{' '}
                for <strong>{member?.name}</strong> ({member?.farmer_id}) and seals the certificate with a
                tamper-evident SHA-256 ledger digest.
              </div>

              {error && (
                <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-semibold px-3 py-2 rounded-lg">
                  {error}
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Cattle Breed <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={cattleBreed}
                    onChange={(e) => setCattleBreed(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs bg-white"
                  >
                    {BREED_PRESETS.map((b) => (
                      <option key={b} value={b}>
                        {b}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Lactation Stage <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={lactationInfo}
                    onChange={(e) => setLactationInfo(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs bg-white"
                  >
                    {LACTATION_PRESETS.map((l) => (
                      <option key={l} value={l}>
                        {l}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    12-Digit Pashu Aadhaar Ear-Tag ID{' '}
                    <span className="text-gray-400 font-normal">(Optional)</span>
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={14}
                    placeholder="e.g. 100456789012"
                    value={pashuTag}
                    onChange={(e) => setPashuTag(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs font-mono"
                  />
                </div>

                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">
                    Authorizing Secretary Name <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Suresh Naik"
                    value={authorizedBy}
                    onChange={(e) => setAuthorizedBy(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border border-gray-200 text-xs"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1.5">
                  Certification Period (Locked Pour Window)
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[30, 60, 90].map((days) => (
                    <button
                      key={days}
                      type="button"
                      onClick={() => setPeriodDays(days)}
                      className={`py-2 px-3 rounded-xl text-xs font-bold border transition-all cursor-pointer ${
                        periodDays === days
                          ? 'bg-emerald-700 text-white border-emerald-800 shadow-xs'
                          : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-emerald-50'
                      }`}
                    >
                      {days} Days
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-gray-100">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-3.5 py-2 rounded-lg border border-gray-200 text-xs font-semibold text-gray-700 hover:bg-gray-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-xs disabled:opacity-50 cursor-pointer"
                >
                  <Award className="w-3.5 h-3.5" />
                  <span>{submitting ? 'Authorizing & Sealing...' : 'Authorize & Issue Certificate'}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
