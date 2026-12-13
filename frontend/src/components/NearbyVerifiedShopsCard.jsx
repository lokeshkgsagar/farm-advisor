import React, { useEffect, useState } from 'react'
import {
  Store,
  MapPin,
  Phone,
  MessageCircle,
  CheckCircle2,
  XCircle,
  ShieldCheck,
  Loader2,
} from 'lucide-react'
import { shopsApi } from '../api/client'

function extractRecommendedInputFromScan(scanData, effectiveMode) {
  if (!scanData || typeof scanData !== 'object') return ''
  const mode = String(effectiveMode || scanData.detected_mode || '').toLowerCase()

  if (mode === 'fertilizer') {
    if (scanData.product_name) return String(scanData.product_name)
    if (scanData.active_ingredient) return String(scanData.active_ingredient)
  }

  if (Array.isArray(scanData.chemical_treatments) && scanData.chemical_treatments.length > 0) {
    return String(scanData.chemical_treatments[0])
  }
  if (Array.isArray(scanData.recommended_pesticides) && scanData.recommended_pesticides.length > 0) {
    return String(scanData.recommended_pesticides[0])
  }
  if (Array.isArray(scanData.amendments_recommended) && scanData.amendments_recommended.length > 0) {
    return String(scanData.amendments_recommended[0])
  }
  if (Array.isArray(scanData.organic_treatments) && scanData.organic_treatments.length > 0) {
    return String(scanData.organic_treatments[0])
  }
  if (typeof scanData.recommended_fertilizers === 'string' && scanData.recommended_fertilizers.trim()) {
    return scanData.recommended_fertilizers.trim()
  }
  if (scanData.product_name) return String(scanData.product_name)
  if (scanData.active_ingredient) return String(scanData.active_ingredient)
  return ''
}

function buildWhatsAppInquiryUrl(shop, cropName) {
  const baseUrl = shop?.whatsapp_url || ''
  const digits = String(shop?.whatsapp_number || shop?.phone || '').replace(/\D/g, '')
  const normalizedDigits = digits.length === 10 ? `91${digits}` : digits
  const target = baseUrl.startsWith('https://wa.me/')
    ? baseUrl.split('?')[0]
    : normalizedDigits
      ? `https://wa.me/${normalizedDigits}`
      : ''
  if (!target) return ''

  const productLabel = shop?.item_name || 'agri input'
  const cropClause = cropName ? ` for my ${cropName} crop` : ''
  const message = `Namaskara, I found "${productLabel}" on Farm Advisor. Is it currently available at ${shop?.shop_name || 'your shop'}${cropClause}? Please confirm price and stock.`
  return `${target}?text=${encodeURIComponent(message)}`
}

export default function NearbyVerifiedShopsCard({
  scanData,
  effectiveMode,
  district,
}) {
  const [shops, setShops] = useState([])
  const [loading, setLoading] = useState(false)
  const [resolvedInput, setResolvedInput] = useState('')

  const normalizedMode = String(effectiveMode || scanData?.detected_mode || '').toLowerCase()
  const isSupportedMode = ['disease', 'fertilizer', 'soil'].includes(normalizedMode)
  const cropContext = scanData?.detected_crop || scanData?.crop || ''
  const recommendedInput = extractRecommendedInputFromScan(scanData, normalizedMode)

  useEffect(() => {
    if (!isSupportedMode || !recommendedInput) {
      setShops([])
      setResolvedInput('')
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setResolvedInput(recommendedInput)
    shopsApi
      .matchForScan(
        {
          district: district || undefined,
          recommended_input: recommendedInput,
          crop: cropContext || undefined,
          limit: 6,
        },
        controller.signal
      )
      .then((res) => {
        setShops(Array.isArray(res.data?.shops) ? res.data.shops : [])
        setLoading(false)
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setShops([])
          setLoading(false)
        }
      })
    return () => controller.abort()
  }, [isSupportedMode, recommendedInput, district, cropContext])

  if (!isSupportedMode || (!loading && shops.length === 0)) {
    return null
  }

  return (
    <div
      data-testid="nearby-verified-shops-card"
      className="w-full bg-white rounded-2xl border border-indigo-200 p-4 sm:p-5 space-y-3 shadow-sm text-left pb-6 sm:pb-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-indigo-100">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0">
            <Store className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <h4 className="text-xs sm:text-sm font-bold text-gray-900 leading-snug">
              Available at Nearby Verified Shops
            </h4>
            {resolvedInput && (
              <p className="text-[11px] text-gray-500 truncate">
                Matched for: <strong className="text-gray-700">{resolvedInput}</strong>
              </p>
            )}
          </div>
        </div>
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200 shrink-0">
          <ShieldCheck className="w-3 h-3" />
          Verified Dealers
        </span>
      </div>

      {loading ? (
        <div className="py-4 flex items-center justify-center gap-2 text-xs text-gray-500">
          <Loader2 className="w-4 h-4 animate-spin text-indigo-600" />
          <span>Checking nearby verified agri-shops…</span>
        </div>
      ) : (
        <div className="space-y-2.5">
          {shops.map((shop) => {
            const inStock = Boolean(shop.in_stock ?? shop.stock_status === 'in_stock')
            const price = shop.price_inr ?? shop.selling_price_inr
            const phoneHref = shop.phone || shop.phone_number ? `tel:${shop.phone || shop.phone_number}` : ''
            const waHref = buildWhatsAppInquiryUrl(shop, cropContext)
            const town = shop.location || shop.district || 'Karnataka'

            return (
              <div
                key={`${shop.shop_id}-${shop.item_id}`}
                className="rounded-xl border border-gray-200 bg-slate-50/60 p-3 space-y-2.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs sm:text-sm font-bold text-gray-900">
                        {shop.shop_name}
                      </span>
                      {shop.verified && (
                        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" title="Verified Agri-Shop" />
                      )}
                    </div>
                    <p className="text-[11px] text-gray-500 flex items-center gap-1 mt-0.5">
                      <MapPin className="w-3 h-3 text-indigo-500 shrink-0" />
                      <span className="truncate">{town}</span>
                    </p>
                    <p className="text-xs font-semibold text-gray-800 mt-1 break-words">
                      {shop.item_name}
                      {shop.brand_or_model ? (
                        <span className="text-[11px] font-normal text-gray-500"> · {shop.brand_or_model}</span>
                      ) : null}
                    </p>
                  </div>

                  <div className="flex flex-col items-end gap-1 shrink-0">
                    <span className="text-xs sm:text-sm font-extrabold text-indigo-900">
                      ₹{Number(price || 0).toLocaleString('en-IN')}
                      <span className="text-[10px] font-medium text-gray-500">/{shop.unit || 'unit'}</span>
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        inStock
                          ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
                          : 'bg-rose-100 text-rose-800 border-rose-200'
                      }`}
                    >
                      {inStock ? (
                        <>
                          <CheckCircle2 className="w-3 h-3" />
                          <span>In Stock ({shop.available_stock})</span>
                        </>
                      ) : (
                        <>
                          <XCircle className="w-3 h-3" />
                          <span>Out of Stock</span>
                        </>
                      )}
                    </span>
                  </div>
                </div>

                {/* Action buttons kept clear of floating mic FAB on mobile */}
                <div className="flex flex-wrap items-center gap-2 pr-14 sm:pr-0">
                  {phoneHref && (
                    <a
                      href={phoneHref}
                      className="flex-1 min-w-[110px] inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition-colors"
                    >
                      <Phone className="w-3.5 h-3.5 shrink-0" />
                      <span>Call</span>
                    </a>
                  )}
                  {waHref && (
                    <a
                      href={waHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex-1 min-w-[140px] inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition-colors"
                    >
                      <MessageCircle className="w-3.5 h-3.5 shrink-0" />
                      <span>WhatsApp Inquiry</span>
                    </a>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
