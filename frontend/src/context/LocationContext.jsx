import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import { weatherApi } from '../api/client'

const LocationContext = createContext()

const STORAGE_KEY = 'farmAdvisor_live_location'

export const FALLBACK_DISTRICTS = [
  { id: 'bengaluru', name: 'Bengaluru', name_kannada: 'ಬೆಂಗಳೂರು', district: 'Bengaluru Urban', state: 'Karnataka', lat: 12.9716, lon: 77.5946 },
  { id: 'shivamogga', name: 'Shivamogga', name_kannada: 'ಶಿವಮೊಗ್ಗ', district: 'Shivamogga', state: 'Karnataka', lat: 13.9299, lon: 75.5681 },
  { id: 'davanagere', name: 'Davanagere', name_kannada: 'ದಾವಣಗೆರೆ', district: 'Davanagere', state: 'Karnataka', lat: 14.4644, lon: 75.9218 },
  { id: 'mysuru', name: 'Mysuru', name_kannada: 'ಮೈಸೂರು', district: 'Mysuru', state: 'Karnataka', lat: 12.2958, lon: 76.6394 },
  { id: 'hassan', name: 'Hassan', name_kannada: 'ಹಾಸನ', district: 'Hassan', state: 'Karnataka', lat: 13.0072, lon: 76.1031 },
  { id: 'belagavi', name: 'Belagavi', name_kannada: 'ಬೆಳಗಾವಿ', district: 'Belagavi', state: 'Karnataka', lat: 15.8497, lon: 74.4977 },
  { id: 'dharwad', name: 'Dharwad', name_kannada: 'ಧಾರವಾಡ', district: 'Dharwad', state: 'Karnataka', lat: 15.4589, lon: 75.0078 },
  { id: 'kalaburagi', name: 'Kalaburagi', name_kannada: 'ಕಲಬುರಗಿ', district: 'Kalaburagi', state: 'Karnataka', lat: 17.3297, lon: 76.8343 },
  { id: 'mangaluru', name: 'Mangaluru', name_kannada: 'ಮಂಗಳೂರು', district: 'Dakshina Kannada', state: 'Karnataka', lat: 12.9141, lon: 74.8560 },
  { id: 'tumakuru', name: 'Tumakuru', name_kannada: 'ತುಮಕೂರು', district: 'Tumakuru', state: 'Karnataka', lat: 13.3379, lon: 77.1173 },
  { id: 'mandya', name: 'Mandya', name_kannada: 'ಮಂಡ್ಯ', district: 'Mandya', state: 'Karnataka', lat: 12.5218, lon: 76.8951 },
  { id: 'chikkamagaluru', name: 'Chikkamagaluru', name_kannada: 'ಚಿಕ್ಕಮಗಳೂರು', district: 'Chikkamagaluru', state: 'Karnataka', lat: 13.3161, lon: 75.7720 },
  { id: 'uttara_kannada', name: 'Uttara Kannada', name_kannada: 'ಉತ್ತರ ಕನ್ನಡ', district: 'Uttara Kannada', state: 'Karnataka', lat: 14.7937, lon: 74.6869 },
  { id: 'ballari', name: 'Ballari', name_kannada: 'ಬಳ್ಳಾರಿ', district: 'Ballari', state: 'Karnataka', lat: 15.1394, lon: 76.9214 },
  { id: 'raichur', name: 'Raichur', name_kannada: 'ರಾಯಚೂರು', district: 'Raichur', state: 'Karnataka', lat: 16.2120, lon: 77.3439 },
  { id: 'kolar', name: 'Kolar', name_kannada: 'ಕೋಲಾರ', district: 'Kolar', state: 'Karnataka', lat: 13.1362, lon: 78.1291 },
  { id: 'udupi', name: 'Udupi', name_kannada: 'ಉಡುಪಿ', district: 'Udupi', state: 'Karnataka', lat: 13.3409, lon: 74.7421 },
  { id: 'pune', name: 'Pune', district: 'Pune', state: 'Maharashtra', lat: 18.5204, lon: 73.8567 },
  { id: 'nashik', name: 'Nashik', district: 'Nashik', state: 'Maharashtra', lat: 19.9975, lon: 73.7898 },
  { id: 'coimbatore', name: 'Coimbatore', district: 'Coimbatore', state: 'Tamil Nadu', lat: 11.0168, lon: 76.9558 },
  { id: 'hyderabad', name: 'Hyderabad', district: 'Rangareddy', state: 'Telangana', lat: 17.3850, lon: 78.4867 },
  { id: 'guntur', name: 'Guntur', district: 'Guntur', state: 'Andhra Pradesh', lat: 16.3067, lon: 80.4365 },
  { id: 'thrissur', name: 'Thrissur', district: 'Thrissur', state: 'Kerala', lat: 10.5276, lon: 76.2144 },
  { id: 'lucknow', name: 'Lucknow', district: 'Lucknow', state: 'Uttar Pradesh', lat: 26.8467, lon: 80.9462 },
  { id: 'ludhiana', name: 'Ludhiana', district: 'Ludhiana', state: 'Punjab', lat: 30.9010, lon: 75.8573 },
  { id: 'karnal', name: 'Karnal', district: 'Karnal', state: 'Haryana', lat: 29.6857, lon: 76.9905 },
  { id: 'indore', name: 'Indore', district: 'Indore', state: 'Madhya Pradesh', lat: 22.7196, lon: 75.8577 },
  { id: 'ahmedabad', name: 'Ahmedabad', district: 'Ahmedabad', state: 'Gujarat', lat: 23.0225, lon: 72.5714 },
  { id: 'kolkata', name: 'Kolkata / Hooghly', district: 'Hooghly', state: 'West Bengal', lat: 22.9000, lon: 88.3900 },
  { id: 'jaipur', name: 'Jaipur', district: 'Jaipur', state: 'Rajasthan', lat: 26.9124, lon: 75.7873 },
  { id: 'patna', name: 'Patna', district: 'Patna', state: 'Bihar', lat: 25.5941, lon: 85.1376 },
  { id: 'cuttack', name: 'Cuttack', district: 'Cuttack', state: 'Odisha', lat: 20.4625, lon: 85.8830 },
]

const KANNADA_LOCATION_NAMES = {
  bengaluru: 'ಬೆಂಗಳೂರು',
  bangalore: 'ಬೆಂಗಳೂರು',
  'bengaluru urban': 'ಬೆಂಗಳೂರು',
  'bengaluru rural': 'ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ',
  shivamogga: 'ಶಿವಮೊಗ್ಗ',
  shimoga: 'ಶಿವಮೊಗ್ಗ',
  davanagere: 'ದಾವಣಗೆರೆ',
  mysuru: 'ಮೈಸೂರು',
  mysore: 'ಮೈಸೂರು',
  hassan: 'ಹಾಸನ',
  belagavi: 'ಬೆಳಗಾವಿ',
  belgaum: 'ಬೆಳಗಾವಿ',
  dharwad: 'ಧಾರವಾಡ',
  hubballi: 'ಹುಬ್ಬಳ್ಳಿ',
  kalaburagi: 'ಕಲಬುರಗಿ',
  gulbarga: 'ಕಲಬುರಗಿ',
  mangaluru: 'ಮಂಗಳೂರು',
  mangalore: 'ಮಂಗಳೂರು',
  'dakshina kannada': 'ದಕ್ಷಿಣ ಕನ್ನಡ',
  'uttara kannada': 'ಉತ್ತರ ಕನ್ನಡ',
  karwar: 'ಕಾರವಾರ',
  tumakuru: 'ತುಮಕೂರು',
  tumkur: 'ತುಮಕೂರು',
  mandya: 'ಮಂಡ್ಯ',
  chikkamagaluru: 'ಚಿಕ್ಕಮಗಳೂರು',
  chikmagalur: 'ಚಿಕ್ಕಮಗಳೂರು',
  ballari: 'ಬಳ್ಳಾರಿ',
  bellary: 'ಬಳ್ಳಾರಿ',
  raichur: 'ರಾಯಚೂರು',
  kolar: 'ಕೋಲಾರ',
  udupi: 'ಉಡುಪಿ',
  kodagu: 'ಕೊಡಗು',
  madikeri: 'ಮಡಿಕೇರಿ',
  vijayapura: 'ವಿಜಯಪುರ',
  bijapur: 'ವಿಜಯಪುರ',
  bagalkot: 'ಬಾಗಲಕೋಟೆ',
  bagalkote: 'ಬಾಗಲಕೋಟೆ',
  bidar: 'ಬೀದರ್',
  chitradurga: 'ಚಿತ್ರದುರ್ಗ',
  gadag: 'ಗದಗ',
  haveri: 'ಹಾವೇರಿ',
  koppal: 'ಕೊಪ್ಪಳ',
  ramanagara: 'ರಾಮನಗರ',
  chikkaballapura: 'ಚಿಕ್ಕಬಳ್ಳಾಪುರ',
  chamarajanagara: 'ಚಾಮರಾಜನಗರ',
  yadgir: 'ಯಾದಗಿರಿ',
  vijayanagara: 'ವಿಜಯನಗರ',
  karnataka: 'ಕರ್ನಾಟಕ',
}

const KANNADA_TO_ENGLISH_NAMES = Object.entries(KANNADA_LOCATION_NAMES).reduce((acc, [enKey, knVal]) => {
  if (!acc[knVal]) {
    acc[knVal] = enKey.replace(/\b\w/g, (ch) => ch.toUpperCase())
  }
  return acc
}, {})

const KANNADA_SCRIPT_RE = /[\u0C80-\u0CFF]/
const LATIN_SCRIPT_RE = /[A-Za-z]/

function stripParentheticalAlias(str) {
  return String(str || '')
    .replace(/\s*\([^)]*\)\s*/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function extractLatinSegment(raw) {
  if (!raw) return ''
  const parts = String(raw)
    .split(/[,/|·]+/)
    .map((p) => stripParentheticalAlias(p).replace(/[\u0C80-\u0CFF]+/g, '').trim())
    .filter((p) => LATIN_SCRIPT_RE.test(p))
  return parts[0] || ''
}

function extractKannadaSegment(raw) {
  if (!raw) return ''
  const matches = String(raw).match(/[\u0C80-\u0CFF][\u0C80-\u0CFF\s\u200C\u200D-]*/g)
  if (!matches || !matches.length) return ''
  return matches[0].replace(/\s+/g, ' ').trim()
}

function findMatchingDistrict(location, districts = FALLBACK_DISTRICTS) {
  if (!location || !Array.isArray(districts)) return null
  const candidates = [
    location.district,
    location.taluk,
    extractLatinSegment(location.location_name),
    stripParentheticalAlias(location.location_name),
  ]
    .filter(Boolean)
    .map((s) => s.toLowerCase())

  return (
    districts.find((d) => {
      const dName = stripParentheticalAlias(d.name).toLowerCase()
      const dDist = String(d.district || '').toLowerCase()
      const dKn = String(d.name_kannada || '').trim()
      return (
        candidates.includes(dName) ||
        candidates.includes(dDist) ||
        (dKn && String(location.location_name || '').includes(dKn))
      )
    }) || null
  )
}

export function getDisplayLocationName(location, districts = FALLBACK_DISTRICTS, lang = 'en') {
  if (!location) return ''
  const shortLang = String(lang || 'en').split('-')[0].toLowerCase()
  const matchedDistrict = findMatchingDistrict(location, districts)
  const rawName = String(location.location_name || location.name || '').trim()

  if (shortLang === 'kn') {
    if (location.name_kannada && KANNADA_SCRIPT_RE.test(location.name_kannada)) {
      return location.name_kannada.trim()
    }
    if (matchedDistrict?.name_kannada) {
      return matchedDistrict.name_kannada.trim()
    }
    const lookupKeys = [
      location.taluk,
      location.district,
      extractLatinSegment(rawName),
      stripParentheticalAlias(rawName),
      matchedDistrict?.name ? stripParentheticalAlias(matchedDistrict.name) : '',
      matchedDistrict?.district,
    ]
      .filter(Boolean)
      .map((s) => s.toLowerCase().trim())

    for (const key of lookupKeys) {
      if (KANNADA_LOCATION_NAMES[key]) return KANNADA_LOCATION_NAMES[key]
    }
    const embeddedKn = extractKannadaSegment(rawName)
    if (embeddedKn) return embeddedKn
  }

  // Non-Kannada (e.g. English): return clean single-language name without combined scripts
  if (matchedDistrict?.name) {
    const cleanMatched = stripParentheticalAlias(matchedDistrict.name)
    if (cleanMatched) return cleanMatched
  }
  const latinPart = extractLatinSegment(rawName)
  if (latinPart) return latinPart

  if (location.district && LATIN_SCRIPT_RE.test(location.district)) {
    return stripParentheticalAlias(location.district)
  }
  if (location.taluk && LATIN_SCRIPT_RE.test(location.taluk)) {
    return stripParentheticalAlias(location.taluk)
  }

  const embeddedKn = extractKannadaSegment(rawName)
  if (embeddedKn && KANNADA_TO_ENGLISH_NAMES[embeddedKn]) {
    return KANNADA_TO_ENGLISH_NAMES[embeddedKn]
  }
  return stripParentheticalAlias(rawName)
}

async function reverseGeocodeCoords(lat, lon) {
  const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&zoom=10&addressdetails=1&accept-language=en`
  const resp = await fetch(url, { headers: { Accept: 'application/json' } })
  if (!resp.ok) throw new Error(`Nominatim HTTP ${resp.status}`)
  const data = await resp.json()
  const addr = data.address || {}
  const taluk = addr.suburb || addr.village || addr.town || addr.city || addr.county || ''
  const rawDistrict = addr.state_district || addr.county || addr.city || taluk || ''
  const district = rawDistrict.replace(/\s*District$/i, '').trim()
  const state = addr.state || 'Karnataka'
  const cleanTaluk = taluk.trim()
  const location_name =
    cleanTaluk && district && district.toLowerCase().startsWith(cleanTaluk.toLowerCase())
      ? cleanTaluk
      : cleanTaluk || district || state || `${lat.toFixed(4)}, ${lon.toFixed(4)}`
  return { taluk: cleanTaluk, district: district || cleanTaluk, state, location_name }
}

export function LocationProvider({ children }) {
  const [districts, setDistricts] = useState(FALLBACK_DISTRICTS)
  const [location, setLocation] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      const parsed = saved ? JSON.parse(saved) : null
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null
    } catch {
      return null
    }
  })
  const [gpsStatus, setGpsStatus] = useState('detecting') // 'detecting' | 'granted' | 'denied' | 'unsupported'
  const [needsManualPicker, setNeedsManualPicker] = useState(false)

  const persistLocation = useCallback((locObj) => {
    setLocation(locObj)
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(locObj))
    } catch {
      // ignore storage quota errors
    }
  }, [])

  const detectGpsLocation = useCallback(() => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      setGpsStatus('unsupported')
      setNeedsManualPicker(prev => prev || !location)
      return
    }

    setGpsStatus('detecting')
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = Number(pos.coords.latitude.toFixed(6))
        const lon = Number(pos.coords.longitude.toFixed(6))
        setGpsStatus('granted')
        setNeedsManualPicker(false)
        try {
          const geo = await reverseGeocodeCoords(lat, lon)
          persistLocation({
            lat,
            lon,
            taluk: geo.taluk,
            district: geo.district,
            state: geo.state,
            location_name: geo.location_name,
            source: 'gps',
          })
        } catch {
          persistLocation({
            lat,
            lon,
            taluk: '',
            district: '',
            state: '',
            location_name: `${lat.toFixed(3)}, ${lon.toFixed(3)}`,
            source: 'gps',
          })
        }
      },
      () => {
        setGpsStatus('denied')
        // Show manual district picker automatically if user hasn't picked a location yet
        setLocation(curr => {
          if (!curr) setNeedsManualPicker(true)
          return curr
        })
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 }
    )
  }, [location, persistLocation])

  // Fetch district list from backend & request browser GPS on app load
  useEffect(() => {
    weatherApi.getLocations()
      .then(res => {
        if (Array.isArray(res.data) && res.data.length > 0) {
          const seenIds = new Set(res.data.map(d => d.id))
          const merged = [
            ...res.data,
            ...FALLBACK_DISTRICTS.filter(d => !seenIds.has(d.id)),
          ]
          setDistricts(merged)
        }
      })
      .catch(() => {})

    detectGpsLocation()
    // Run once on initial mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const selectDistrict = useCallback((districtIdOrObj) => {
    const found = typeof districtIdOrObj === 'string'
      ? districts.find(d => d.id === districtIdOrObj || d.name === districtIdOrObj)
      : districtIdOrObj
    if (!found) return
    const distName = found.district || found.name
    const cleanEnglishName = stripParentheticalAlias(found.name || distName)
    const knName =
      found.name_kannada ||
      KANNADA_LOCATION_NAMES[cleanEnglishName.toLowerCase()] ||
      KANNADA_LOCATION_NAMES[String(distName).toLowerCase()] ||
      ''
    persistLocation({
      lat: found.lat,
      lon: found.lon,
      taluk: '',
      district: distName,
      state: found.state || 'Karnataka',
      location_name: cleanEnglishName || distName,
      ...(knName ? { name_kannada: knName } : {}),
      source: 'manual',
    })
    setNeedsManualPicker(false)
  }, [districts, persistLocation])

  return (
    <LocationContext.Provider
      value={{
        location,
        gpsStatus,
        districts,
        needsManualPicker,
        setNeedsManualPicker,
        detectGpsLocation,
        selectDistrict,
      }}
    >
      {children}
    </LocationContext.Provider>
  )
}

export function useLocationContext() {
  const ctx = useContext(LocationContext)
  if (!ctx) throw new Error('useLocationContext must be used inside LocationProvider')
  return ctx
}

export const useLocation = useLocationContext
