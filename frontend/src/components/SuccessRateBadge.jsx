import React from 'react'
import { CheckCircle2, AlertTriangle, ShieldCheck } from 'lucide-react'
import { useI18n } from '../context/I18nContext'

export default function SuccessRateBadge({
  rate,
  totalReviews = 0,
  complaintCount = 0,
  size = 'sm',
  showCounts = true,
}) {
  const { t } = useI18n()
  const numericRate = Number(rate || 0)
  const hasSignals = totalReviews > 0 || numericRate > 0

  let toneClasses = 'bg-slate-100 text-slate-700 border-slate-200'
  let Icon = ShieldCheck
  if (hasSignals) {
    if (numericRate >= 85) {
      toneClasses = 'bg-emerald-50 text-emerald-800 border-emerald-200'
      Icon = CheckCircle2
    } else if (numericRate >= 65) {
      toneClasses = 'bg-amber-50 text-amber-800 border-amber-200'
      Icon = ShieldCheck
    } else {
      toneClasses = 'bg-rose-50 text-rose-800 border-rose-200'
      Icon = AlertTriangle
    }
  }

  const paddingClass = size === 'lg' ? 'px-3 py-1.5 text-xs' : 'px-2.5 py-0.5 text-[11px]'

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-bold whitespace-nowrap ${toneClasses} ${paddingClass}`}
      title={t(
        'success_rate_tooltip',
        '{rate}% Weighted Success Rate ({reviews} reviews, {complaints} complaints)'
      )
        .replace('{rate}', numericRate)
        .replace('{reviews}', totalReviews)
        .replace('{complaints}', complaintCount)}
    >
      <Icon className={size === 'lg' ? 'w-4 h-4 shrink-0' : 'w-3 h-3 shrink-0'} />
      <span>
        {hasSignals
          ? t('success_rate_pct_label', '{rate}% Success Rate').replace(
              '{rate}',
              Math.round(numericRate)
            )
          : t('success_no_ratings_yet', 'No Ratings Yet')}
      </span>
      {showCounts && hasSignals && (
        <span className="opacity-75 font-semibold">
          ({totalReviews})
        </span>
      )}
    </span>
  )
}
