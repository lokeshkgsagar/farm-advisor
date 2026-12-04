import React, { useState, useEffect } from 'react'
import { WifiOff, X } from 'lucide-react'
import { useI18n } from '../context/I18nContext'

const OFFLINE_MESSAGES = {
  kn: 'ಆಫ್‌ಲೈನ್ ಮೋಡ್ — ಉಳಿಸಿದ ಮಾರುಕಟ್ಟೆ ದರಗಳು ಮತ್ತು ಇತ್ತೀಚಿನ ಸ್ಕ್ಯಾನ್‌ಗಳು ಕಾಣಿಸುತ್ತಿವೆ. ಲೈವ್ ಕ್ಯಾಮೆರಾ ಸ್ಕ್ಯಾನ್‌ಗೆ ಇಂಟರ್ನೆಟ್ ಬೇಕು.',
  hi: 'ऑफ़लाइन मोड — सहेजे गए मंडी भाव और हाल के स्कैन दिखाए जा रहे हैं। लाइव विज़न स्कैन के लिए इंटरनेट आवश्यक है।',
  te: 'ఆఫ్‌లైన్ మోడ్ — సేవ్ చేసిన మార్కెట్ ధరలు మరియు ఇటీవలి స్కాన్‌లు చూపబడుతున్నాయి. లైవ్ స్కాన్ కోసం ఇంటర్నెట్ అవసరం.',
  ta: 'ஆஃப்லைன் நிலை — சேமிக்கப்பட்ட சந்தை விலைகள் மற்றும் சமீபத்திய ஸ்கேன்கள் காட்டப்படுகின்றன. நேரலை ஸ்கேனுக்கு இணையம் தேவை.',
  mr: 'ऑफलाइन मोड — जतन केलेले बाजारभाव आणि अलीकडील स्कॅन दाखवले आहेत. थेट व्हिजन स्कॅनसाठी इंटरनेट आवश्यक आहे.',
  ml: 'ഓഫ്‌ലൈൻ മോഡ് — സംരക്ഷിച്ച വിപണി നിരക്കുകളും സമീപകാല സ്കാനുകളും കാണിക്കുന്നു. ലൈവ് സ്കാനിംഗിന് ഇന്റർനെറ്റ് ആവശ്യമാണ്.',
  bn: 'অফলাইন মোড — সংরক্ষিত বাজার দর ও সাম্প্রতিক স্ক্যান দেখানো হচ্ছে। লাইভ ভিশন স্ক্যানের জন্য ইন্টারনেট প্রয়োজন।',
  gu: 'ઑફલાઇન મોડ — સાચવેલા બજાર ભાવ અને તાજેતરના સ્કેન બતાવવામાં આવે છે. લાઇવ વિઝન સ્કેન માટે ઇન્ટરનેટ જરૂરી છે.',
  pa: 'ਆਫ਼ਲਾਈਨ ਮੋਡ — ਸੰਭਾਲੇ ਮੰਡੀ ਭਾਅ ਅਤੇ ਹਾਲੀਆ ਸਕੈਨ ਦਿਖਾਏ ਜਾ ਰਹੇ ਹਨ। ਲਾਈਵ ਵਿਜ਼ਨ ਸਕੈਨ ਲਈ ਇੰਟਰਨੈੱਟ ਲੋੜੀਂਦਾ ਹੈ।',
  en: 'Offline mode — showing cached mandi rates & recent scans. Live Vision scanning requires internet.',
}

export function useOnlineStatus() {
  const [isOnline, setIsOnline] = useState(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true
  )

  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const handleOnline = () => setIsOnline(true)
    const handleOffline = () => setIsOnline(false)
    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [])

  return isOnline
}

export default function OfflineBanner() {
  const isOnline = useOnlineStatus()
  const { lang } = useI18n()
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    if (!isOnline) {
      setDismissed(false)
    }
  }, [isOnline])

  if (isOnline || dismissed) return null

  const shortLang = (lang || 'en').split('-')[0].toLowerCase()
  const message = OFFLINE_MESSAGES[shortLang] || OFFLINE_MESSAGES.en

  return (
    <div
      role="status"
      aria-live="polite"
      className="w-full bg-amber-50 border-b border-amber-200 px-3 sm:px-4 py-1.5 text-amber-900"
    >
      <div className="max-w-5xl mx-auto flex items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          <WifiOff className="w-3.5 h-3.5 text-amber-700 shrink-0" />
          <span className="font-medium leading-snug break-words">{message}</span>
        </div>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="text-amber-700 hover:text-amber-900 p-0.5 rounded shrink-0"
          aria-label="Dismiss offline notice"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  )
}
