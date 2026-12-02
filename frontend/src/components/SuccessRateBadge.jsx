import React from 'react'
import { CheckCircle2, AlertTriangle, ShieldCheck } from 'lucide-react'

export default function SuccessRateBadge({
  rate,
  totalReviews = 0,
  complaintCount = 0,
  size = 'sm',
  showCounts = true,
}) {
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
      title={`${numericRate}% Weighted Success Rate (${totalReviews} reviews, ${complaintCount} complaints)`}
    >
      <Icon className={size === 'lg' ? 'w-4 h-4 shrink-0' : 'w-3 h-3 shrink-0'} />
      <span>{hasSignals ? `${Math.round(numericRate)}% Success Rate` : 'No Ratings Yet'}</span>
      {showCounts && hasSignals && (
        <span className="opacity-75 font-semibold">
          ({totalReviews})
        </span>
      )}
    </span>
  )
}
