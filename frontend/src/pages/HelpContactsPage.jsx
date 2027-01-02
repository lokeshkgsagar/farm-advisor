import React, { useState, useEffect } from 'react'
import {
  PhoneCall,
  MapPin,
  Plus,
  X,
  FileText,
  Tag,
  Star,
  ShieldCheck,
  GraduationCap,
  Sprout,
  Store,
  Package
} from 'lucide-react'
import { helpApi, successRatesApi, catalogOffersApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import { useAuth } from '../context/AuthContext'
import SuccessRateBadge from '../components/SuccessRateBadge'
import RateReviewModal from '../components/RateReviewModal'
import VoiceSearchInput from '../components/VoiceSearchInput'

export const HELP_CATEGORIES = [
  { value: 'Agronomist', key: 'cat_agronomist', fallback: 'Agronomists & Crop Specialists' },
  { value: 'Agriculture Product Merchants & Buyers', key: 'cat_merchants' },
  { value: 'Agricultural Machineries (Tractors, Harvesters, Tree Cutters)', key: 'cat_machineries' },
  { value: 'Pesticide Sprayermen', key: 'cat_sprayermen' },
  { value: 'Farm Work Contractors', key: 'cat_contractors' },
  { value: 'Tree Planting Sketchers', key: 'cat_sketchers' },
  { value: 'Machine & Pump Set Mechanics', key: 'cat_mechanics' },
  { value: 'Electricians', key: 'cat_electricians' },
  { value: 'Carpenters', key: 'cat_carpenters' },
  { value: 'Pipe Connections & Water Jet Mounters', key: 'cat_pipes' },
  { value: 'Agricultural Products Shop Owners', key: 'cat_shop_owners' },
]

const CATEGORY_META_MAP = Object.fromEntries(
  HELP_CATEGORIES.map((c) => [c.value, c])
)

export default function HelpContactsPage({ initialCategory = null, initialCategoryNonce = 0 }) {
  const { t, lang, getDistrictName } = useI18n()
  const shortLang = String(lang || 'en').split('-')[0].toLowerCase()
  const { role } = useAuth()
  const isAdmin = role === 'admin'
  const [contacts, setContacts] = useState([])
  const [loading, setLoading] = useState(true)
  const [shopOffers, setShopOffers] = useState([])
  const [offersLoading, setOffersLoading] = useState(false)
  const [selectedCategory, setSelectedCategory] = useState(initialCategory || 'All')
  const [searchQuery, setSearchQuery] = useState('')

  const [isModalOpen, setIsModalOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [successRatesList, setSuccessRatesList] = useState([])
  const [reviewTarget, setReviewTarget] = useState(null)
  const [formData, setFormData] = useState({
    name: '',
    category: HELP_CATEGORIES[0].value,
    phone: '',
    location: '',
    specialization: '',
    qualification_or_reg: '',
    notes: '',
  })

  useEffect(() => {
    if (initialCategory) {
      setSelectedCategory(initialCategory)
    }
  }, [initialCategory, initialCategoryNonce])

  const fetchSuccessRates = () => {
    successRatesApi
      .getSuccessRates({ limit: 150 })
      .then((res) => setSuccessRatesList(res.data?.items || []))
      .catch(() => {})
  }

  const fetchContacts = () => {
    if (selectedCategory === 'ShopOffers') {
      setContacts([])
      setLoading(false)
      return
    }
    setLoading(true)
    const catParam = selectedCategory === 'All' ? null : selectedCategory
    const searchParam = searchQuery.trim() || null
    helpApi
      .getContacts(catParam, searchParam, lang)
      .then((res) => {
        setContacts(res.data || [])
        setLoading(false)
      })
      .catch(() => setLoading(false))
  }

  const fetchShopOffers = () => {
    const shouldFetch = selectedCategory === 'ShopOffers' || searchQuery.trim().length > 0
    if (!shouldFetch) {
      setShopOffers([])
      setOffersLoading(false)
      return
    }
    setOffersLoading(true)
    catalogOffersApi
      .searchOffers({ q: searchQuery.trim() || undefined, language: lang })
      .then((res) => {
        setShopOffers(res.data?.offers || [])
        setOffersLoading(false)
      })
      .catch(() => setOffersLoading(false))
  }

  useEffect(() => {
    fetchContacts()
    fetchShopOffers()
    fetchSuccessRates()
  }, [selectedCategory, searchQuery, lang])

  const matchContactEntity = (contact) => {
    const cName = (contact.name || '').trim().toLowerCase()
    const cPhone = (contact.phone || '').replace(/\s+/g, '')
    return (
      successRatesList.find((e) => (e.name || '').trim().toLowerCase() === cName) ||
      successRatesList.find(
        (e) => cPhone && e.contact_phone && e.contact_phone.replace(/\s+/g, '') === cPhone
      ) ||
      null
    )
  }

  const mapHelpCategoryToEntityCategory = (helpCategory) => {
    const lower = (helpCategory || '').toLowerCase()
    if (lower.includes('agronomist')) return 'agronomist'
    if (lower.includes('mechanic')) return 'mechanic'
    if (lower.includes('electrician')) return 'electrician'
    if (lower.includes('borewell')) return 'borewell'
    return 'contract_service'
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!isAdmin) return
    setSaving(true)
    setErrorMsg('')
    helpApi
      .createContact({
        name: formData.name,
        category: formData.category,
        phone: formData.phone,
        location: formData.location,
        specialization: formData.specialization?.trim() || null,
        qualification_or_reg: formData.qualification_or_reg?.trim() || null,
        notes: formData.notes?.trim() || null,
      })
      .then(() => {
        setIsModalOpen(false)
        setFormData({
          name: '',
          category: HELP_CATEGORIES[0].value,
          phone: '',
          location: '',
          specialization: '',
          qualification_or_reg: '',
          notes: '',
        })
        fetchContacts()
      })
      .catch((err) => {
        setErrorMsg(err?.response?.data?.detail || 'Failed to save contact')
      })
      .finally(() => setSaving(false))
  }

  const getCategoryLabel = (catValue) => {
    const meta = CATEGORY_META_MAP[catValue]
    if (!meta) return catValue
    return t(meta.key, meta.fallback || catValue)
  }

  return (
    <div className="w-full max-w-4xl mx-auto px-3 sm:px-4 py-4 pb-24 space-y-4 min-w-0 overflow-x-hidden">
      {/* Header Card */}
      <div className="bg-white rounded-2xl border border-gray-200 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3 min-w-0">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-emerald-100 flex items-center justify-center text-emerald-700 shrink-0">
            <PhoneCall className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <h1 className="text-base sm:text-lg font-bold text-gray-800 break-words">
              {t('help_directory_title')}
            </h1>
            <p className="text-xs text-gray-500 break-words">
              {t('help_directory_sub')}
            </p>
          </div>
        </div>
        {isAdmin && (
          <button
            onClick={() => setIsModalOpen(true)}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-sm transition-colors shrink-0"
          >
            <Plus className="w-4 h-4" />
            <span>{t('add_contact').replace(/^\+\s*/, '')}</span>
          </button>
        )}
      </div>

      {/* Search & Category Pills */}
      <div className="bg-white rounded-2xl border border-gray-200 p-3 sm:p-4 shadow-sm space-y-3 min-w-0 max-w-full overflow-hidden">
        <VoiceSearchInput
          value={searchQuery}
          onChange={setSearchQuery}
          placeholder={t('search_contacts_placeholder')}
        />

        <div className="flex items-center gap-2 w-full max-w-full overflow-x-auto pb-1 no-scrollbar">
          <button
            onClick={() => setSelectedCategory('All')}
            className={`flex-shrink-0 px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-all ${
              selectedCategory === 'All'
                ? 'bg-emerald-600 text-white border-emerald-700 shadow-sm'
                : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-emerald-50'
            }`}
          >
            {t('all')}
          </button>
          <button
            onClick={() => setSelectedCategory('ShopOffers')}
            className={`flex-shrink-0 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-all ${
              selectedCategory === 'ShopOffers'
                ? 'bg-indigo-600 text-white border-indigo-700 shadow-sm'
                : 'bg-indigo-50 text-indigo-800 border-indigo-200 hover:bg-indigo-100'
            }`}
          >
            <Store className="w-3.5 h-3.5 shrink-0" />
            <span>{t('help_tools_machine_prices', 'Tools & Machine Prices')}</span>
          </button>
          {HELP_CATEGORIES.map((cat) => {
            const isActive = selectedCategory === cat.value
            const isAgronomistPill = cat.value === 'Agronomist'
            return (
              <button
                key={cat.value}
                onClick={() => setSelectedCategory(cat.value)}
                className={`flex-shrink-0 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-all ${
                  isActive
                    ? 'bg-emerald-600 text-white border-emerald-700 shadow-sm'
                    : isAgronomistPill
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-300 hover:bg-emerald-100'
                    : 'bg-gray-50 text-gray-700 border-gray-200 hover:bg-emerald-50'
                }`}
              >
                {isAgronomistPill && <Sprout className="w-3.5 h-3.5 shrink-0" />}
                <span>{t(cat.key, cat.fallback || cat.value)}</span>
              </button>
            )
          })}
        </div>
      </div>

      {/* Live Shop Machine / Tool Pricing & Stock Offers */}
      {(selectedCategory === 'ShopOffers' || searchQuery.trim().length > 0) && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <div className="flex items-center gap-2">
              <Store className="w-4 h-4 text-indigo-600" />
              <h2 className="text-sm font-bold text-gray-900">
                {t('help_live_shop_prices_title', 'Live Shop Tool, Pump & Machine Prices')}
              </h2>
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                {t('help_offers_count', '{count} offers').replace('{count}', shopOffers.length)}
              </span>
            </div>
          </div>

          {offersLoading ? (
            <div className="bg-white rounded-2xl border border-gray-200 p-8 text-center text-xs text-gray-400">
              {t('help_offers_loading', 'Checking live shop inventory & prices…')}
            </div>
          ) : shopOffers.length === 0 ? (
            selectedCategory === 'ShopOffers' && (
              <div className="bg-white rounded-2xl border border-gray-200 p-8 text-center text-xs text-gray-500">
                {t('help_offers_empty', 'No matching tools or machines found in registered shops.')}
              </div>
            )
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
              {shopOffers.map((offer) => {
                const isOos = offer.is_out_of_stock || offer.available_stock <= 0
                const displayUnit =
                  shortLang !== 'en'
                    ? offer.localized_unit || offer.unit
                    : `${offer.unit}${offer.available_stock === 1 ? '' : 's'}`
                return (
                  <div
                    key={`offer-${offer.id}`}
                    className={`bg-white rounded-2xl border p-4 shadow-sm flex flex-col justify-between gap-3 ${
                      isOos ? 'border-gray-200 opacity-85' : 'border-gray-200'
                    }`}
                  >
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {isOos ? (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-200">
                              {t('help_out_of_stock', 'Out of Stock')}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
                              <Package className="w-3 h-3 shrink-0" />
                              <span>
                                {t('help_in_stock_qty', '{count} {unit} in stock')
                                  .replace('{count}', offer.available_stock)
                                  .replace('{unit}', displayUnit)}
                              </span>
                            </span>
                          )}
                        </div>
                        <span
                          className={`text-[10px] font-bold ${
                            shortLang === 'en' ? 'uppercase ' : ''
                          }px-2 py-0.5 rounded-full bg-gray-100 text-gray-600`}
                        >
                          {shortLang !== 'en'
                            ? offer.localized_category || offer.category.replace('_', ' ')
                            : offer.category.replace('_', ' ')}
                        </span>
                      </div>

                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <h3 className="font-bold text-gray-900 text-sm sm:text-base leading-snug">
                            {shortLang !== 'en'
                              ? offer.localized_item_name || offer.item_name
                              : offer.item_name}
                          </h3>
                          {offer.brand_or_model && (
                            <p className="text-xs text-gray-500 mt-0.5">{offer.brand_or_model}</p>
                          )}
                        </div>
                        <div className="text-right shrink-0">
                          <div className="text-base sm:text-lg font-extrabold text-emerald-700">
                            ₹{Number(offer.selling_price_inr).toLocaleString('en-IN')}
                          </div>
                          {offer.mrp_inr && offer.mrp_inr > offer.selling_price_inr && (
                            <div className="text-[11px] text-gray-400 line-through">
                              ₹{Number(offer.mrp_inr).toLocaleString('en-IN')}
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-gray-600 bg-gray-50 rounded-xl px-3 py-2 border border-gray-100">
                        <span className="inline-flex items-center gap-1 font-semibold text-gray-800">
                          <Store className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                          <span>
                            {shortLang !== 'en'
                              ? offer.localized_shop_name || offer.shop_name
                              : offer.shop_name}
                          </span>
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                          <span>
                            {shortLang !== 'en'
                              ? offer.localized_district ||
                                (getDistrictName ? getDistrictName(offer.district) : offer.district) ||
                                offer.district
                              : offer.district}
                          </span>
                        </span>
                      </div>
                    </div>

                    <div className="pt-2.5 border-t border-gray-100 flex items-center justify-between gap-2">
                      <span className="text-sm font-bold text-gray-800 tracking-wide">
                        {offer.phone_number}
                      </span>
                      <a
                        href={`tel:${String(offer.phone_number || '').replace(/\s+/g, '')}`}
                        className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 text-white text-xs font-bold rounded-xl shadow-sm transition-colors ${
                          isOos
                            ? 'bg-gray-500 hover:bg-gray-600'
                            : 'bg-emerald-600 hover:bg-emerald-700'
                        }`}
                      >
                        <PhoneCall className="w-3.5 h-3.5" />
                        <span>{t('call_now')}</span>
                      </a>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}

      {/* Contacts Grid */}
      {selectedCategory !== 'ShopOffers' && (loading ? (
        <div className="p-10 text-center text-sm text-gray-400">{t('loading')}</div>
      ) : contacts.length === 0 ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-10 text-center text-sm text-gray-500">
          {t('no_contacts_found')}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {contacts.map((c) => {
            const matchedEntity = matchContactEntity(c)
            const isAgronomist = String(c.category || '').toLowerCase() === 'agronomist'
            const isVerified = c.verification_status === 'approved'
            return (
            <div
              key={c.id}
              className={`bg-white rounded-2xl border p-4 shadow-sm hover:shadow-md transition-shadow flex flex-col justify-between gap-3 ${
                isAgronomist ? 'border-emerald-200 ring-1 ring-emerald-100/80' : 'border-gray-200'
              }`}
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1 min-w-0">
                    <h3 className="font-bold text-gray-900 text-sm sm:text-base leading-snug">
                      {shortLang !== 'en' ? c.localized_name || c.name : c.name}
                    </h3>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {isVerified && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">
                          <ShieldCheck className="w-3 h-3 shrink-0" />
                          <span>{t('help_admin_verified', 'Admin Verified')}</span>
                        </span>
                      )}
                      {c.qualification_or_reg && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-50 text-sky-800 border border-sky-200">
                          <GraduationCap className="w-3 h-3 shrink-0" />
                          <span>
                            {shortLang !== 'en'
                              ? c.localized_qualification_or_reg || c.qualification_or_reg
                              : c.qualification_or_reg}
                          </span>
                        </span>
                      )}
                    </div>
                  </div>
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0 max-w-[48%] truncate">
                    <Tag className="w-3 h-3 shrink-0" />
                    <span className="truncate">{getCategoryLabel(c.category)}</span>
                  </span>
                </div>

                {c.specialization && (
                  <div className="flex items-start gap-1.5 text-xs text-emerald-950 bg-emerald-50/70 rounded-xl p-2.5 border border-emerald-100">
                    <Sprout className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                    <p className="leading-relaxed">
                      <span className="font-bold">{t('help_specialization_label', 'Specialization')}:</span>{' '}
                      {shortLang !== 'en'
                        ? c.localized_specialization || c.specialization
                        : c.specialization}
                    </p>
                  </div>
                )}

                {/* Live Success Rate Badge + Top Tags */}
                <div className="flex flex-wrap items-center gap-1.5">
                  <SuccessRateBadge
                    rate={matchedEntity?.success_rate_pct || 0}
                    totalReviews={matchedEntity?.total_reviews || 0}
                    complaintCount={matchedEntity?.complaint_count || 0}
                  />
                  {matchedEntity?.top_tags?.slice(0, 2).map((tag, idx) => (
                    <span
                      key={idx}
                      className="px-2 py-0.5 rounded-full bg-gray-100 text-gray-700 text-[10px] font-semibold"
                    >
                      {tag}
                    </span>
                  ))}
                </div>

                <div className="flex items-center gap-1.5 text-xs text-gray-600">
                  <MapPin className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                  <span>
                    {shortLang !== 'en'
                      ? c.localized_location ||
                        (getDistrictName ? getDistrictName(c.location) : c.location) ||
                        c.location
                      : c.location}
                  </span>
                </div>

                {c.notes && (
                  <div className="flex items-start gap-1.5 text-xs text-gray-600 bg-gray-50 rounded-xl p-2.5 border border-gray-100">
                    <FileText className="w-3.5 h-3.5 text-gray-400 shrink-0 mt-0.5" />
                    <p className="leading-relaxed">
                      {shortLang !== 'en' ? c.localized_notes || c.notes : c.notes}
                    </p>
                  </div>
                )}
              </div>

              <div className="pt-2.5 border-t border-gray-100 flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-gray-800 tracking-wide">
                  {c.phone}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      setReviewTarget({
                        entity: matchedEntity,
                        contact: c,
                      })
                    }
                    className="inline-flex items-center gap-1 px-3 py-1.5 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-300 text-xs font-bold rounded-xl transition-colors"
                  >
                    <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-500" />
                    <span>{t('help_rate_review_btn', 'Rate / Review')}</span>
                  </button>
                  <a
                    href={`tel:${c.phone.replace(/\s+/g, '')}`}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold rounded-xl shadow-sm transition-colors"
                  >
                    <PhoneCall className="w-3.5 h-3.5" />
                    <span>{t('call_now')}</span>
                  </a>
                </div>
              </div>
            </div>
            )
          })}
        </div>
      ))}

      {/* Add Contact Modal (Admin Only) */}
      {isAdmin && isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm">
          <div className="bg-white rounded-2xl shadow-2xl border border-gray-200 w-full max-w-md overflow-hidden">
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 bg-emerald-50/70">
              <h2 className="text-base font-bold text-gray-800">{t('add_contact_title')}</h2>
              <button
                onClick={() => setIsModalOpen(false)}
                className="p-1 text-gray-400 hover:text-gray-600 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="p-5 space-y-3.5">
              {errorMsg && (
                <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700">
                  {errorMsg}
                </div>
              )}

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1">{t('name')} *</label>
                <input
                  type="text"
                  required
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1">{t('category')} *</label>
                <select
                  value={formData.category}
                  onChange={(e) => setFormData({ ...formData, category: e.target.value })}
                  className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                >
                  {HELP_CATEGORIES.map((cat) => (
                    <option key={cat.value} value={cat.value}>
                      {t(cat.key, cat.fallback || cat.value)}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1">
                  {t('help_qual_field_label', 'Qualification / Registration No.')}
                </label>
                <input
                  type="text"
                  placeholder={t('help_qual_placeholder', 'e.g. M.Sc. Agronomy / KVK Reg. No.')}
                  value={formData.qualification_or_reg}
                  onChange={(e) => setFormData({ ...formData, qualification_or_reg: e.target.value })}
                  className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1">
                  {t('help_spec_field_label', 'Crop / Soil Specialization')}
                </label>
                <input
                  type="text"
                  placeholder={t('help_spec_placeholder', 'e.g. Paddy, Areca & Soil Nutrient Management')}
                  value={formData.specialization}
                  onChange={(e) => setFormData({ ...formData, specialization: e.target.value })}
                  className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">{t('phone')} *</label>
                  <input
                    type="text"
                    required
                    placeholder="+91 98450 00000"
                    value={formData.phone}
                    onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                    className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="text-xs font-bold text-gray-700 block mb-1">{t('location')} *</label>
                  <input
                    type="text"
                    required
                    placeholder="Shivamogga / Sagara"
                    value={formData.location}
                    onChange={(e) => setFormData({ ...formData, location: e.target.value })}
                    className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-bold text-gray-700 block mb-1">{t('notes')}</label>
                <textarea
                  rows={2}
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                  className="w-full text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold text-gray-600 bg-gray-100 hover:bg-gray-200 rounded-xl transition-colors"
                >
                  {t('cancel')}
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-4 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-xl shadow-sm transition-colors disabled:opacity-60"
                >
                  {saving ? t('saving') : t('submit')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Rate / Review Service Provider Modal */}
      <RateReviewModal
        isOpen={!!reviewTarget}
        onClose={() => setReviewTarget(null)}
        entity={reviewTarget?.entity || null}
        initialEntityName={reviewTarget?.contact?.name || ''}
        initialEntityType="service_provider"
        initialEntityCategory={mapHelpCategoryToEntityCategory(reviewTarget?.contact?.category)}
        initialPhone={reviewTarget?.contact?.phone || ''}
        reviewerRole="farmer"
        onSubmitted={() => {
          fetchSuccessRates()
        }}
      />
    </div>
  )
}
