import React, { useState, useEffect } from 'react'
import { X, Star, ThumbsUp, MinusCircle, AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react'
import { successRatesApi } from '../api/client'
import { useLocationContext } from '../context/LocationContext'

const PRAISE_TAGS = [
  'Durable',
  'Fair Price',
  'Good After-Sales',
  'On-Time',
  'Low Voltage Friendly',
  'Fuel/Power Efficient',
  'Genuine Spares',
]

const COMPLAINT_TAGS = [
  'Frequent Breakdown',
  'High Repair Cost',
  'Delayed Service',
  'Poor Spare Availability',
  'Overpriced',
]

export default function RateReviewModal({
  isOpen,
  onClose,
  entity = null,
  initialEntityName = '',
  initialEntityType = 'product',
  initialEntityCategory = 'machinery',
  initialPhone = '',
  linkedExpenseId = null,
  reviewerRole = 'farmer',
  onSubmitted,
}) {
  const { location } = useLocationContext()
  const [outcomeStatus, setOutcomeStatus] = useState('success')
  const [ratingScore, setRatingScore] = useState(5)
  const [selectedTags, setSelectedTags] = useState(['Durable', 'Fair Price'])
  const [farmerName, setFarmerName] = useState('Karnataka Farmer')
  const [district, setDistrict] = useState(location?.district || location?.location_name || 'Shivamogga')
  const [commentText, setCommentText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  useEffect(() => {
    if (isOpen) {
      setOutcomeStatus('success')
      setRatingScore(5)
      setSelectedTags(['Durable', 'Fair Price'])
      setCommentText('')
      setErrorMsg('')
      setDistrict(location?.district || location?.location_name || entity?.district || 'Karnataka')
    }
  }, [isOpen, entity, location])

  if (!isOpen) return null

  const targetName = entity?.name || initialEntityName || 'Selected Product / Service'
  const availableTags = outcomeStatus === 'complaint' ? COMPLAINT_TAGS : PRAISE_TAGS

  const toggleTag = (tag) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    )
  }

  const handleOutcomeChange = (nextOutcome) => {
    setOutcomeStatus(nextOutcome)
    if (nextOutcome === 'success') {
      setRatingScore(5)
      setSelectedTags(['Durable', 'Fair Price'])
    } else if (nextOutcome === 'average') {
      setRatingScore(3)
      setSelectedTags(['Fair Price'])
    } else {
      setRatingScore(2)
      setSelectedTags(['Delayed Service'])
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!farmerName.trim()) {
      setErrorMsg('Please enter your name.')
      return
    }
    setSubmitting(true)
    setErrorMsg('')
    try {
      const payload = {
        entity_id: entity?.id || null,
        entity_name: entity ? null : targetName,
        entity_type: entity?.entity_type || initialEntityType,
        entity_category: entity?.category || initialEntityCategory,
        contact_phone: entity?.contact_phone || initialPhone || null,
        reviewer_role: reviewerRole,
        farmer_name: farmerName.trim(),
        district: district.trim() || 'Karnataka',
        linked_expense_id: linkedExpenseId || null,
        outcome_status: outcomeStatus,
        rating_score: ratingScore,
        tags: selectedTags,
        comment_text: commentText.trim(),
      }
      const res = await successRatesApi.submitReview(payload)
      if (onSubmitted) onSubmitted(res.data)
      onClose()
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || 'Failed to submit review. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
      <div className="bg-white rounded-2xl shadow-2xl border border-gray-200 w-full max-w-md overflow-hidden max-h-[92vh] flex flex-col">
        <div className="flex items-center justify-between px-5 py-3.5 bg-emerald-700 text-white">
          <div className="min-w-0">
            <h3 className="text-sm sm:text-base font-bold truncate">
              Rate Product / Service Success
            </h3>
            <p className="text-[11px] text-emerald-100 truncate">
              {targetName} {linkedExpenseId ? '· Expense-Verified (60% Weight)' : ''}
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1 text-white/80 hover:text-white rounded-lg"
            aria-label="Close review modal"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 overflow-y-auto text-xs">
          {errorMsg && (
            <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 font-medium">
              {errorMsg}
            </div>
          )}

          {/* Outcome Selector */}
          <div>
            <label className="font-bold text-gray-700 block mb-1.5">
              Field Performance Outcome *
            </label>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => handleOutcomeChange('success')}
                className={`p-2.5 rounded-xl border text-center font-bold flex flex-col items-center gap-1 transition-all ${
                  outcomeStatus === 'success'
                    ? 'bg-emerald-50 border-emerald-500 text-emerald-800 ring-2 ring-emerald-500/30'
                    : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-gray-100'
                }`}
              >
                <ThumbsUp className="w-4 h-4 text-emerald-600" />
                <span>Success</span>
              </button>
              <button
                type="button"
                onClick={() => handleOutcomeChange('average')}
                className={`p-2.5 rounded-xl border text-center font-bold flex flex-col items-center gap-1 transition-all ${
                  outcomeStatus === 'average'
                    ? 'bg-amber-50 border-amber-500 text-amber-800 ring-2 ring-amber-500/30'
                    : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-gray-100'
                }`}
              >
                <MinusCircle className="w-4 h-4 text-amber-600" />
                <span>Average</span>
              </button>
              <button
                type="button"
                onClick={() => handleOutcomeChange('complaint')}
                className={`p-2.5 rounded-xl border text-center font-bold flex flex-col items-center gap-1 transition-all ${
                  outcomeStatus === 'complaint'
                    ? 'bg-rose-50 border-rose-500 text-rose-800 ring-2 ring-rose-500/30'
                    : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-gray-100'
                }`}
              >
                <AlertTriangle className="w-4 h-4 text-rose-600" />
                <span>Complaint</span>
              </button>
            </div>
          </div>

          {/* Star Rating */}
          <div>
            <label className="font-bold text-gray-700 block mb-1.5">
              Star Score ({ratingScore} / 5)
            </label>
            <div className="flex items-center gap-2">
              {[1, 2, 3, 4, 5].map((star) => (
                <button
                  key={star}
                  type="button"
                  onClick={() => setRatingScore(star)}
                  className="p-1 transition-transform hover:scale-110"
                >
                  <Star
                    className={`w-6 h-6 ${
                      star <= ratingScore
                        ? 'fill-amber-400 text-amber-500'
                        : 'text-gray-300'
                    }`}
                  />
                </button>
              ))}
            </div>
          </div>

          {/* Quick Feedback Tags */}
          <div>
            <label className="font-bold text-gray-700 block mb-1.5">
              Highlight Tags (Select all that apply)
            </label>
            <div className="flex flex-wrap gap-1.5">
              {availableTags.map((tag) => {
                const active = selectedTags.includes(tag)
                return (
                  <button
                    key={tag}
                    type="button"
                    onClick={() => toggleTag(tag)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors ${
                      active
                        ? outcomeStatus === 'complaint'
                          ? 'bg-rose-600 text-white border-rose-700'
                          : 'bg-emerald-600 text-white border-emerald-700'
                        : 'bg-gray-50 text-gray-600 border-gray-200 hover:bg-gray-100'
                    }`}
                  >
                    {active && <CheckCircle2 className="w-3 h-3 inline mr-1" />}
                    {tag}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Reviewer Info */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="font-bold text-gray-700 block mb-1">Your Name *</label>
              <input
                type="text"
                required
                value={farmerName}
                onChange={(e) => setFarmerName(e.target.value)}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
            <div>
              <label className="font-bold text-gray-700 block mb-1">District</label>
              <input
                type="text"
                value={district}
                onChange={(e) => setDistrict(e.target.value)}
                className="w-full p-2 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
          </div>

          {/* Comment */}
          <div>
            <label className="font-bold text-gray-700 block mb-1">
              Field Feedback / Notes
            </label>
            <textarea
              rows={2}
              value={commentText}
              onChange={(e) => setCommentText(e.target.value)}
              placeholder="Share durability, fuel/power usage, after-sales support, or pricing feedback…"
              className="w-full p-2.5 bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-700 font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold inline-flex items-center gap-1.5 disabled:opacity-60"
            >
              {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>{submitting ? 'Submitting…' : 'Submit Verified Review'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
