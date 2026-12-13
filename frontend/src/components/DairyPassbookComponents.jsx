import React, { useState } from 'react'
import {
  History,
  ShieldCheck,
  UserCheck,
  Landmark,
  BadgeCheck,
  Users,
  AlertTriangle,
  ShieldAlert,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Volume2,
  PhoneCall,
  Stethoscope,
  Sparkles,
  Layers,
} from 'lucide-react'

const formatRs = (val) => {
  const num = Number(val || 0)
  return Number.isInteger(num) ? num.toLocaleString('en-IN') : num.toFixed(2)
}

/**
 * Ksheera Dhare Government Incentive Tracker (₹5/L · SNF >= 8.5%)
 * Displayed directly below the Month-to-Date Passbook summary card.
 */
export function KsheeraDhareIncentiveCard({ incentiveSummary, lang = 'en' }) {
  if (!incentiveSummary) return null

  const isKn = String(lang || 'en').split('-')[0].toLowerCase() === 'kn'
  const mtd = incentiveSummary.current_month || incentiveSummary
  const rate = Number(incentiveSummary.rate_per_litre_rs ?? 5)
  const threshold = Number(incentiveSummary.threshold_snf_pct ?? 8.5)

  const earnedRs = Number(mtd.earned_incentive_rs || 0)
  const eligibleLitres = Number(mtd.eligible_litres || 0)
  const missedRs = Number(mtd.missed_incentive_rs || 0)
  const lowSnfLitres = Number(mtd.low_snf_litres || 0)
  const lowSnfPourCount = Number(mtd.low_snf_pour_count || 0)
  const projectedLossRs = Number(
    incentiveSummary.projected_monthly_missed_rs ?? mtd.projected_monthly_missed_rs ?? 0
  )

  return (
    <div
      className={`rounded-2xl border p-4 shadow-xs space-y-3 ${
        missedRs > 0
          ? 'bg-amber-50/60 border-amber-200'
          : 'bg-emerald-50/50 border-emerald-200'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs sm:text-sm font-bold text-gray-900">
            Ksheera Dhare Incentive Tracker (₹{rate}/L · SNF ≥ {threshold}%)
          </h3>
          {isKn && (
            <p className="text-[11px] text-gray-600">
              ಕ್ಷೀರ ಧಾರೆ ಪ್ರೋತ್ಸಾಹಧನ ಟ್ರ್ಯಾಕರ್ (₹{rate}/ಲೀ · SNF ≥ {threshold}%)
            </p>
          )}
        </div>
        <span
          className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
            missedRs > 0
              ? 'bg-amber-100 text-amber-900 border-amber-300'
              : 'bg-emerald-100 text-emerald-800 border-emerald-200'
          }`}
        >
          {missedRs > 0 ? (
            <>
              <AlertTriangle className="w-3 h-3" />
              <span>{isKn ? `${lowSnfPourCount} ಕಡಿಮೆ SNF ಪೂರೈಕೆ` : `${lowSnfPourCount} Low-SNF Pour${lowSnfPourCount === 1 ? '' : 's'}`}</span>
            </>
          ) : (
            <>
              <CheckCircle2 className="w-3 h-3" />
              <span>{isKn ? 'ಪೂರ್ಣ ಪ್ರೋತ್ಸಾಹಧನ ಸುರಕ್ಷಿತ' : '100% SNF Eligible'}</span>
            </>
          )}
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="bg-white border border-emerald-200 rounded-xl px-3.5 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">
            {isKn ? 'ಗಳಿಸಿದ ಪ್ರೋತ್ಸಾಹಧನ (MTD)' : 'Earned Incentive (MTD)'}
          </div>
          <div className="text-lg font-extrabold text-emerald-700 mt-0.5">
            ₹{formatRs(earnedRs)}
          </div>
          <div className="text-[11px] text-gray-600 mt-0.5">
            {eligibleLitres.toFixed(1)} L @ ₹{rate}/L ({isKn ? 'SNF ≥ 8.5%' : 'SNF ≥ 8.5%'})
          </div>
        </div>

        <div
          className={`bg-white rounded-xl px-3.5 py-2.5 border ${
            missedRs > 0 ? 'border-rose-200' : 'border-gray-200'
          }`}
        >
          <div
            className={`text-[10px] font-bold uppercase tracking-wider ${
              missedRs > 0 ? 'text-rose-700' : 'text-gray-500'
            }`}
          >
            {isKn ? 'SNF < 8.5% ಕಾರಣ ನಷ್ಟ' : 'Missed Due to SNF < 8.5%'}
          </div>
          <div
            className={`text-lg font-extrabold mt-0.5 ${
              missedRs > 0 ? 'text-rose-700' : 'text-emerald-700'
            }`}
          >
            ₹{formatRs(missedRs)}
          </div>
          <div className="text-[11px] text-gray-600 mt-0.5">
            {lowSnfLitres.toFixed(1)} L · {lowSnfPourCount}{' '}
            {isKn ? 'ಬಾರಿ ಕಡಿಮೆ SNF' : `low-SNF pour${lowSnfPourCount === 1 ? '' : 's'}`}
          </div>
        </div>
      </div>

      {missedRs > 0 ? (
        <div className="bg-white/90 border border-amber-200 rounded-xl px-3.5 py-2.5 text-xs text-amber-950 leading-relaxed">
          <p className="font-semibold">
            You missed ₹{formatRs(missedRs)} this month because {lowSnfLitres.toFixed(1)} L had SNF below {threshold}%.
            At this pace, you could lose ~₹{formatRs(projectedLossRs)} over 30 days—improving protein &amp; mineral nutrition recovers this directly.
          </p>
          {isKn && (
            <p className="text-[11px] text-amber-900 mt-1">
              ಈ ತಿಂಗಳು {lowSnfLitres.toFixed(1)} ಲೀ ಹಾಲಿನಲ್ಲಿ SNF 8.5% ಕ್ಕಿಂತ ಕಡಿಮೆ ಇದ್ದುದರಿಂದ ₹{formatRs(missedRs)} ಪ್ರೋತ್ಸಾಹಧನ ನಷ್ಟವಾಗಿದೆ. ಇದೇ ರೀತಿ ಮುಂದುವರಿದರೆ 30 ದಿನಗಳಲ್ಲಿ ~₹{formatRs(projectedLossRs)} ನಷ್ಟವಾಗಬಹುದು — ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ ಮತ್ತು ಖನಿಜ ಮಿಶ್ರಣದಿಂದ ಇದನ್ನು ಮರಳಿ ಪಡೆಯಬಹುದು.
            </p>
          )}
        </div>
      ) : (
        <div className="bg-white/90 border border-emerald-200 rounded-xl px-3.5 py-2.5 text-xs font-semibold text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          <div>
            <div>All pours met SNF ≥ 8.5% — full ₹5/L Ksheera Dhare incentive secured</div>
            {isKn && (
              <div className="text-[11px] font-normal text-emerald-700 mt-0.5">
                ಎಲ್ಲಾ ಹಾಲಿನ ಪೂರೈಕೆಗಳು SNF ≥ 8.5% ಹೊಂದಿವೆ — ಪೂರ್ಣ ₹5/ಲೀ ಕ್ಷೀರ ಧಾರೆ ಪ್ರೋತ್ಸಾಹಧನ ಖಚಿತವಾಗಿದೆ.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * 3-4 Day Cattle Health & Supplement Recovery Alert Banner
 * Rendered at the top of the Passbook & SMS view when health_advisory.has_health_alert === true.
 */
export function CattleHealthAdvisoryBanner({
  healthAdvisory,
  incentiveSummary,
  lang = 'en',
  onAskVoiceAdvisor,
  onOpenVetDoctors,
  onOpenFeedNutrition,
}) {
  const [expanded, setExpanded] = useState(true)

  if (!healthAdvisory?.has_health_alert) return null

  const isKn = String(lang || 'en').split('-')[0].toLowerCase() === 'kn'
  const isCritical = healthAdvisory.severity === 'critical'
  const yDays = Number(healthAdvisory.yield_decline_days || 0)
  const sDays = Number(healthAdvisory.snf_decline_days || 0)
  const streakDays = Math.max(yDays, sDays)

  let headlineEn = `Cattle Health Alert: Milk Yield & SNF dropped for ${streakDays} consecutive days`
  let headlineKn = `ಪಶು ಆರೋಗ್ಯ ಎಚ್ಚರಿಕೆ: ಸತತ ${streakDays} ದಿನಗಳಿಂದ ಹಾಲಿನ ಇಳುವರಿ ಮತ್ತು SNF ಇಳಿದಿದೆ`
  if (healthAdvisory.alert_type === 'snf_drop') {
    headlineEn = `Cattle Health Alert: Milk SNF dropped for ${sDays} consecutive days`
    headlineKn = `ಪಶು ಆರೋಗ್ಯ ಎಚ್ಚರಿಕೆ: ಸತತ ${sDays} ದಿನಗಳಿಂದ ಹಾಲಿನ SNF ಇಳಿದಿದೆ`
  } else if (healthAdvisory.alert_type === 'yield_drop') {
    headlineEn = `Cattle Health Alert: Milk Yield dropped for ${yDays} consecutive days`
    headlineKn = `ಪಶು ಆರೋಗ್ಯ ಎಚ್ಚರಿಕೆ: ಸತತ ${yDays} ದಿನಗಳಿಂದ ಹಾಲಿನ ಇಳುವರಿ ಇಳಿದಿದೆ`
  }

  const causes = healthAdvisory.suspected_causes || []
  const checks = healthAdvisory.immediate_checks || []
  const supplements = healthAdvisory.supplement_recommendations || []

  const missedRs = Number(
    incentiveSummary?.current_month?.missed_incentive_rs ??
      incentiveSummary?.missed_incentive_rs ??
      0
  )

  return (
    <div
      className={`rounded-2xl border-2 p-4 shadow-sm space-y-3 ${
        isCritical
          ? 'bg-rose-50 border-rose-300 text-rose-950'
          : 'bg-amber-50 border-amber-300 text-amber-950'
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
              isCritical ? 'bg-rose-600 text-white' : 'bg-amber-500 text-white'
            }`}
          >
            {isCritical ? (
              <ShieldAlert className="w-5 h-5" />
            ) : (
              <AlertTriangle className="w-5 h-5" />
            )}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5 mb-1">
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase tracking-wider ${
                  isCritical
                    ? 'bg-rose-600 text-white'
                    : 'bg-amber-600 text-white'
                }`}
              >
                {isCritical
                  ? isKn
                    ? 'ತೀವ್ರ ಎಚ್ಚರಿಕೆ · CRITICAL'
                    : 'Critical · 4+ Day Decline'
                  : isKn
                  ? 'ಎಚ್ಚರಿಕೆ · WARNING'
                  : 'Warning · 3-Day Decline'}
              </span>
              {yDays > 0 && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/80 border border-current/20">
                  {isKn ? `ಇಳುವರಿ: ${yDays} ದಿನ` : `Yield: ${yDays}d drop`}
                </span>
              )}
              {sDays > 0 && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/80 border border-current/20">
                  {isKn ? `SNF: ${sDays} ದಿನ` : `SNF: ${sDays}d drop`}
                </span>
              )}
            </div>
            <h3 className="text-sm sm:text-base font-extrabold leading-snug break-words">
              {isKn ? headlineKn : headlineEn}
            </h3>
            <p className="text-xs opacity-90 mt-0.5 leading-relaxed break-words">
              {isKn
                ? healthAdvisory.summary_kn || healthAdvisory.summary_en
                : healthAdvisory.summary_en}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/80 hover:bg-white border border-black/10 text-[11px] font-bold shrink-0 cursor-pointer"
        >
          <span>{expanded ? (isKn ? 'ಮರೆಮಾಡಿ' : 'Hide') : isKn ? 'ವಿವರಗಳು' : 'Details'}</span>
          {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {expanded && (
        <div className="space-y-3 pt-1">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {/* Suspected Causes & Immediate Checks */}
            <div className="bg-white/90 border border-black/10 rounded-xl p-3 space-y-2">
              <div className="text-xs font-extrabold uppercase tracking-wider flex items-center gap-1.5 text-gray-900">
                <Stethoscope className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                <span>
                  {isKn
                    ? 'ಸಂಭಾವ್ಯ ಕಾರಣಗಳು ಮತ್ತು ತಕ್ಷಣದ ತಪಾಸಣೆ'
                    : 'Suspected Causes & Immediate Checks'}
                </span>
              </div>
              <ul className="space-y-1.5 text-xs text-gray-800 list-disc pl-4">
                {causes.map((c) => (
                  <li key={c.code || c.title}>
                    <span className="font-bold">{isKn && c.title_kn ? c.title_kn : c.title}</span>
                    {c.detail && <span className="text-gray-600"> — {c.detail}</span>}
                  </li>
                ))}
                {checks.map((chk) => (
                  <li key={chk.code || chk.title}>
                    <span className="font-semibold text-emerald-900">
                      {isKn && chk.title_kn ? chk.title_kn : chk.title}
                    </span>
                    {chk.detail && <span className="text-gray-600"> — {chk.detail}</span>}
                  </li>
                ))}
              </ul>
            </div>

            {/* Recommended Supplements & Protein Recovery Plan */}
            <div className="bg-white/90 border border-black/10 rounded-xl p-3 space-y-2">
              <div className="text-xs font-extrabold uppercase tracking-wider flex items-center gap-1.5 text-gray-900">
                <Sparkles className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                <span>
                  {isKn
                    ? 'ಶಿಫಾರಸು ಮಾಡಲಾದ ಪೂರಕಗಳು ಮತ್ತು ಪ್ರೋಟೀನ್ ಚಿಕಿತ್ಸೆ'
                    : 'Recommended Supplements & Protein Recovery Plan'}
                </span>
              </div>
              <div className="space-y-2">
                {supplements.map((s) => (
                  <div
                    key={s.code || s.title}
                    className="bg-emerald-50/70 border border-emerald-200 rounded-lg px-2.5 py-2 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1">
                      <span className="font-bold text-emerald-950">
                        {s.priority ? `${s.priority}. ` : ''}
                        {isKn && s.title_kn ? s.title_kn : s.title}
                      </span>
                      {s.dosage && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white text-emerald-800 border border-emerald-200">
                          {s.dosage}
                        </span>
                      )}
                    </div>
                    {s.benefit && (
                      <p className="text-[11px] text-gray-700 mt-0.5">{s.benefit}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Responsive 1-tap Action Row */}
          <div className="flex flex-col gap-2 sm:flex-row">
            <button
              type="button"
              onClick={() =>
                onAskVoiceAdvisor?.({
                  yieldDays: yDays,
                  snfDays: sDays,
                  latestSnf: healthAdvisory.latest_weighted_snf,
                  missedRs,
                })
              }
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold shadow-xs cursor-pointer"
            >
              <Volume2 className="w-4 h-4 shrink-0" />
              <span>{isKn ? 'ಧ್ವನಿ ಸಲಹೆಗಾರರನ್ನು ಕೇಳಿ' : 'Ask Voice Advisor'}</span>
            </button>

            <button
              type="button"
              onClick={() => onOpenVetDoctors?.()}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold shadow-xs cursor-pointer"
            >
              <PhoneCall className="w-4 h-4 shrink-0" />
              <span>{isKn ? 'ಪಶುವೈದ್ಯರಿಗೆ ಕರೆ / 1962' : 'Call Vet / 1962'}</span>
            </button>

            <button
              type="button"
              onClick={() => onOpenFeedNutrition?.()}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-white hover:bg-amber-100 text-amber-950 border border-amber-300 text-xs font-bold shadow-xs cursor-pointer"
            >
              <Layers className="w-4 h-4 shrink-0 text-amber-700" />
              <span>
                {isKn
                  ? 'ಮೇವು ಮತ್ತು ಪೂರಕಗಳನ್ನು ಪರಿಶೀಲಿಸಿ'
                  : 'Check Feed & Supplements Nearby'}
              </span>
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * Beneficiary & Milk Union Member Card displayed at the top of the farmer's
 * Milk Collection Passbook & History.
 */
export function BeneficiaryMemberCard({ member }) {
  const name = member?.name || 'Ramesh Gowda'
  const memberId = member?.farmer_id || 'DCS-101'
  const bankName = member?.bank_name || 'Karnataka Gramin Bank'
  const last3 = member?.bank_account_last3 || '482'

  return (
    <div className="bg-white border border-emerald-200 rounded-2xl p-4 shadow-xs">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0">
            <UserCheck className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-900">
              Beneficiary &amp; Milk Union Member
            </h3>
            <p className="text-[11px] text-gray-500">
              Verified DBT &amp; cooperative payout account
            </p>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
          <BadgeCheck className="w-3.5 h-3.5 text-emerald-600" />
          Active Member
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-gray-50 border border-gray-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
            Beneficiary Name
          </div>
          <div className="text-sm font-bold text-gray-900 mt-0.5">{name}</div>
        </div>

        <div className="bg-amber-50/70 border border-amber-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-amber-800">
            Milk Union Member ID
          </div>
          <div className="text-sm font-bold font-mono text-amber-900 mt-0.5">{memberId}</div>
        </div>

        <div className="bg-sky-50/70 border border-sky-200 rounded-xl px-3 py-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-sky-800 flex items-center gap-1">
            <Landmark className="w-3 h-3 text-sky-700" />
            Connected Bank Account
          </div>
          <div className="text-sm font-bold font-mono text-sky-950 mt-0.5">
            XXXXXX{last3}
          </div>
          <div className="text-[11px] text-sky-800 font-medium">{bankName}</div>
        </div>
      </div>
    </div>
  )
}

function classifySmsAlert(messageText = '') {
  const txt = String(messageText || '')
  if (txt.includes('HEALTH [') || (txt.includes('Bypass Protein') && txt.includes('drop:'))) {
    return 'health'
  }
  if (txt.includes('Missed Rs.') || txt.includes('SNF<8.5') || txt.includes('(<8.5)')) {
    return 'low_snf'
  }
  return 'regular'
}

/**
 * Operator-only recent dairy SMS alerts preview banner used inside
 * MilkCollectionCenterPortal (never rendered in Farmer View).
 */
export function SmsAlertsBanner({
  smsLogs = [],
  maxItems = 5,
  emptyMessage = 'No dairy SMS alerts sent yet.',
}) {
  return (
    <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-amber-900">
          SMS Dispatch Outbox Log (Operator View · Single-Line GSM-7)
        </h3>
        <span className="text-[11px] text-amber-700 font-semibold">
          {smsLogs.length} sent
        </span>
      </div>
      {smsLogs.length === 0 ? (
        <p className="text-xs text-amber-800/80">{emptyMessage}</p>
      ) : (
        <div className="space-y-1.5">
          {smsLogs.slice(0, maxItems).map((sms) => {
            const category = classifySmsAlert(sms.message_text)
            const rowClasses =
              category === 'health'
                ? 'bg-rose-50/60 border-rose-200'
                : category === 'low_snf'
                ? 'bg-amber-50/80 border-amber-300'
                : 'bg-white border-amber-100'
            return (
              <div
                key={sms.id}
                className={`border rounded-lg px-3 py-2 text-xs font-mono text-gray-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${rowClasses}`}
              >
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  {category === 'health' && (
                    <span className="inline-flex items-center gap-1 font-sans text-[10px] font-bold px-2 py-0.5 rounded-full bg-rose-100 text-rose-800 border border-rose-200 shrink-0">
                      <ShieldAlert className="w-3 h-3" />
                      Health Decline Alert
                    </span>
                  )}
                  {category === 'low_snf' && (
                    <span className="inline-flex items-center gap-1 font-sans text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-200 text-amber-950 border border-amber-300 shrink-0">
                      <AlertTriangle className="w-3 h-3" />
                      Low SNF · Missed Incentive
                    </span>
                  )}
                  <span className="break-all">{sms.message_text}</span>
                </div>
                <span
                  className={`text-[10px] font-sans font-semibold px-2 py-0.5 rounded shrink-0 self-start sm:self-center ${
                    sms.status?.startsWith('failed:')
                      ? 'bg-red-100 text-red-800'
                      : 'bg-amber-100 text-amber-800'
                  }`}
                >
                  {sms.recipient_phone} · {sms.char_count}/160 · {sms.status || sms.provider}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

/**
 * Shared immutable Milk Collection Passbook table (Milk Pour History).
 * Every confirmed pour displays the Member ID and a green "IoT Verified • Locked" badge
 * with truncated SHA-256 seal. Post-pour editing is permanently disabled.
 */
export function PassbookTable({
  logs = [],
  loading = false,
  fallbackMemberId = 'DCS-101',
  expandedAuditId = null,
  onToggleAudit,
  showMemberName = false,
  showFinanceSync = true,
  distinctMembersCount = null,
  memberNamesById = {},
  lang = 'en',
}) {
  const isKn = String(lang || 'en').split('-')[0].toLowerCase() === 'kn'
  const columnCount = 8 + (showMemberName ? 1 : 0) + (showFinanceSync ? 1 : 0)

  return (
    <div className="bg-white border border-gray-200 rounded-2xl overflow-hidden">
      <div className="px-4 py-3 bg-gray-50/70 border-b border-gray-200 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5">
          <h3 className="text-xs sm:text-sm font-bold text-gray-800">
            {isKn ? 'ಹಾಲು ಪೂರೈಕೆ ಇತಿಹಾಸ (Milk Pour History)' : 'Milk Pour History'}
          </h3>
          {distinctMembersCount !== null && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-indigo-100 text-indigo-900 border border-indigo-200">
              <Users className="w-3.5 h-3.5 text-indigo-700" />
              Total Members Poured: {distinctMembersCount}
            </span>
          )}
        </div>
        <span className="text-[11px] text-gray-500 font-medium">
          {logs.length} verified record{logs.length === 1 ? '' : 's'}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-left text-xs sm:text-sm">
          <thead className="bg-gray-50 text-gray-600 font-semibold border-b border-gray-200 whitespace-nowrap">
            <tr>
              <th className="py-2.5 px-3">Date</th>
              <th className="py-2.5 px-3">Member ID</th>
              {showMemberName && <th className="py-2.5 px-3">Member Name</th>}
              <th className="py-2.5 px-3">Shift</th>
              <th className="py-2.5 px-3 text-right">Litres</th>
              <th className="py-2.5 px-3 text-right">Fat %</th>
              <th className="py-2.5 px-3 text-right">SNF %</th>
              <th className="py-2.5 px-3 text-right">Amount</th>
              <th className="py-2.5 px-3 text-center">IoT Integrity</th>
              {showFinanceSync && <th className="py-2.5 px-3 text-center">Finance Sync</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {loading ? (
              <tr>
                <td colSpan={columnCount} className="py-6 text-center text-gray-400">
                  Loading passbook...
                </td>
              </tr>
            ) : logs.length === 0 ? (
              <tr>
                <td colSpan={columnCount} className="py-6 text-center text-gray-400">
                  No milk pours recorded yet.
                </td>
              </tr>
            ) : (
              logs.map((row) => {
                const shortSeal = row.integrity_hash ? row.integrity_hash.slice(0, 8) : ''
                const memberIdDisplay =
                  row.farmer_id && row.farmer_id.trim() && row.farmer_id.trim() !== '-'
                    ? row.farmer_id
                    : fallbackMemberId
                const memberNameDisplay =
                  row.member_name ||
                  memberNamesById[memberIdDisplay.trim().toUpperCase()] ||
                  '—'
                const snfVal = Number(row.snf_pct || 0)
                const isLowSnf = row.incentive_eligible === false || snfVal < 8.5
                const missedAmt =
                  row.missed_incentive_rs != null
                    ? Number(row.missed_incentive_rs)
                    : isLowSnf
                    ? Number(row.litres || 0) * 5
                    : 0

                return (
                  <React.Fragment key={row.id}>
                    <tr
                      className={
                        isLowSnf
                          ? 'bg-amber-50/45 hover:bg-amber-50/80'
                          : 'hover:bg-gray-50'
                      }
                    >
                      <td className="py-2.5 px-3 font-medium text-gray-900">
                        <div>{row.collection_date}</div>
                        {row.is_corrected && (
                          <button
                            type="button"
                            title={row.last_correction_reason || 'Legacy correction audit — click to view'}
                            onClick={() => onToggleAudit?.(row.id)}
                            className="mt-0.5 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-indigo-100 text-indigo-800 border border-indigo-200 hover:bg-indigo-200"
                          >
                            <History className="w-2.5 h-2.5" />
                            Corrected ({row.audits?.length || 1})
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-xs font-bold font-mono text-amber-800 whitespace-nowrap">
                        {memberIdDisplay}
                      </td>
                      {showMemberName && (
                        <td className="py-2.5 px-3 font-medium text-gray-900 whitespace-nowrap">
                          {memberNameDisplay}
                        </td>
                      )}
                      <td className="py-2.5 px-3">
                        <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-amber-100 text-amber-800">
                          {row.shift}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">{row.litres} L</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">{row.fat_pct}%</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        {isLowSnf ? (
                          <div className="inline-flex flex-col items-end gap-0.5">
                            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-rose-100 text-rose-800 border border-rose-200">
                              {row.snf_pct}%
                            </span>
                            <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
                              -₹{missedAmt.toFixed(2)} Ksheera Dhare
                            </span>
                          </div>
                        ) : (
                          <span>{row.snf_pct}%</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right font-bold text-gray-900 whitespace-nowrap">
                        Rs.{Number(row.total_amount).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <span
                          title={`Device: ${row.source_device || 'AMCS-IOT-SCALE'} · SHA-256: ${row.integrity_hash || 'locked'}`}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200 whitespace-nowrap"
                        >
                          <ShieldCheck className="w-3 h-3 text-emerald-700 shrink-0" />
                          <span>IoT Verified • Locked</span>
                          {shortSeal && (
                            <span className="font-mono text-[9px] text-emerald-700">
                              #{shortSeal}
                            </span>
                          )}
                        </span>
                      </td>
                      {showFinanceSync && (
                        <td className="py-2.5 px-3 text-center">
                          {row.settled_to_finance ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                              Synced
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-gray-100 text-gray-600">
                              Pending Month-End
                            </span>
                          )}
                        </td>
                      )}
                    </tr>
                    {row.is_corrected && expandedAuditId === row.id && (
                      <tr className="bg-indigo-50/50">
                        <td colSpan={columnCount} className="px-4 py-3 text-xs">
                          <div className="font-bold text-indigo-900 mb-1.5">
                            Before vs After Correction Audit Trail
                          </div>
                          {(row.audits || []).length === 0 ? (
                            <p className="text-gray-600">Reason: {row.last_correction_reason}</p>
                          ) : (
                            <div className="space-y-1.5">
                              {row.audits.map((a) => (
                                <div
                                  key={a.id}
                                  className="bg-white border border-indigo-100 rounded-lg p-2 flex flex-wrap items-center justify-between gap-2"
                                >
                                  <div className="space-x-3 font-mono text-[11px] text-gray-800">
                                    <span>
                                      Litres: {a.old_litres}L -&gt; <strong>{a.new_litres}L</strong>
                                    </span>
                                    <span>
                                      Fat: {a.old_fat}% -&gt; <strong>{a.new_fat}%</strong>
                                    </span>
                                    <span>
                                      SNF: {a.old_snf}% -&gt; <strong>{a.new_snf}%</strong>
                                    </span>
                                    <span>
                                      Amt: Rs.{a.old_amount} -&gt; <strong>Rs.{a.new_amount}</strong>
                                    </span>
                                  </div>
                                  <div className="text-[11px] text-indigo-900">
                                    <strong>Reason:</strong> {a.reason} ·{' '}
                                    <span className="text-gray-500">by {a.edited_by}</span>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
