/**
 * Localized dictionary for Karnataka APMC market names, district names,
 * and live commodity variety names.
 *
 * Full coverage for Kannada (`kn`) and Hindi (`hi`).
 * Falls back cleanly to the original English string for English (`en`) or unmapped languages.
 */

const APMC_LABELS = {
  kn: 'ಎಪಿಎಂಸಿ',
  hi: 'एपीएमसी',
  te: 'ఏపీఎంసీ',
  ta: 'ஏபிஎம்சி',
  mr: 'एपीएमसी',
  ml: 'എപിഎംസി',
  bn: 'এপিএমসি',
  gu: 'એપીએમસી',
  pa: 'ਏਪੀਐਮਸੀ',
}

const MARKET_SUFFIX_TRANSLATIONS = {
  horticulture_market: {
    kn: 'ತೋಟಗಾರಿಕೆ ಮಾರುಕಟ್ಟೆ',
    hi: 'बागवानी बाजार',
  },
  grape_yard: {
    kn: 'ದ್ರಾಕ್ಷಿ ಮಾರುಕಟ್ಟೆ',
    hi: 'अंगूर मंडी',
  },
}

const PLACE_AND_DISTRICT_TRANSLATIONS = {
  Alamela: { kn: 'ಆಲಮೇಲ', hi: 'आलमेल' },
  Annigeri: { kn: 'ಅಣ್ಣಿಗೇರಿ', hi: 'अण्णिगेरी' },
  Arakalgud: { kn: 'ಅರಕಲಗೂಡು', hi: 'अरकलगुड' },
  Arasikere: { kn: 'ಅರಸೀಕೆರೆ', hi: 'अरसीकेरे' },
  Arsikere: { kn: 'ಅರಸೀಕೆರೆ', hi: 'अरसीकेरे' },
  Athani: { kn: 'ಅಥಣಿ', hi: 'अथणी' },
  Badami: { kn: 'ಬಾದಾಮಿ', hi: 'बादामी' },
  Bagalkot: { kn: 'ಬಾಗಲಕೋಟೆ', hi: 'बागलकोट' },
  Bagalkote: { kn: 'ಬಾಗಲಕೋಟೆ', hi: 'बागलकोट' },
  Bagepalli: { kn: 'ಬಾಗೇಪಲ್ಲಿ', hi: 'बागेपल्ली' },
  Bailahongal: { kn: 'ಬೈಲಹೊಂಗಲ', hi: 'बैलहोंगल' },
  Bailhongal: { kn: 'ಬೈಲಹೊಂಗಲ', hi: 'बैलहोंगल' },
  Ballari: { kn: 'ಬಳ್ಳಾರಿ', hi: 'बल्लारी' },
  Bellary: { kn: 'ಬಳ್ಳಾರಿ', hi: 'बल्लारी' },
  Bangarpet: { kn: 'ಬಂಗಾರಪೇಟೆ', hi: 'बंगारपेट' },
  Bantwala: { kn: 'ಬಂಟ್ವಾಳ', hi: 'बंटवाल' },
  Basavakalyana: { kn: 'ಬಸವಕಲ್ಯಾಣ', hi: 'बसवकल्याण' },
  Belagavi: { kn: 'ಬೆಳಗಾವಿ', hi: 'बेलगावी' },
  Belgaum: { kn: 'ಬೆಳಗಾವಿ', hi: 'बेलगावी' },
  Belthangadi: { kn: 'ಬೆಳ್ತಂಗಡಿ', hi: 'बेलतंगडी' },
  Belur: { kn: 'ಬೇಲೂರು', hi: 'बेलूर' },
  Bengaluru: { kn: 'ಬೆಂಗಳೂರು', hi: 'बेंगलुरु' },
  Bangalore: { kn: 'ಬೆಂಗಳೂರು', hi: 'बेंगलुरु' },
  'Bengaluru Urban': { kn: 'ಬೆಂಗಳೂರು ನಗರ', hi: 'बेंगलुरु शहरी' },
  'Bengaluru Rural': { kn: 'ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ', hi: 'बेंगलुरु ग्रामीण' },
  'Bengaluru South': { kn: 'ಬೆಂಗಳೂರು ದಕ್ಷಿಣ', hi: 'बेंगलुरु दक्षिण' },
  Bhadravathi: { kn: 'ಭದ್ರಾವತಿ', hi: 'भद्रावती' },
  Bhalki: { kn: 'ಭಾಲ್ಕಿ', hi: 'भालकी' },
  Bidar: { kn: 'ಬೀದರ್', hi: 'बीदर' },
  Bilagi: { kn: 'ಬೀಳಗಿ', hi: 'बीलगी' },
  'Binny Mill (F&V)': {
    kn: 'ಬಿನ್ನಿ ಮಿಲ್ (ಹಣ್ಣು ಮತ್ತು ತರಕಾರಿ)',
    hi: 'बिन्नी मिल (फल एवं सब्जी)',
  },
  'Binny Mill (FF&V) Bengaluru': {
    kn: 'ಬಿನ್ನಿ ಮಿಲ್ (ಹಣ್ಣು ಮತ್ತು ತರಕಾರಿ) ಬೆಂಗಳೂರು',
    hi: 'बिन्नी मिल (फल एवं सब्जी) बेंगलुरु',
  },
  Byadgi: { kn: 'ಬ್ಯಾಡಗಿ', hi: 'ब्याडगी' },
  'C.R.Nagar': { kn: 'ಚಾಮರಾಜನಗರ', hi: 'चामराजनगर' },
  Chamarajanagar: { kn: 'ಚಾಮರಾಜನಗರ', hi: 'चामराजनगर' },
  Chamarajanagara: { kn: 'ಚಾಮರಾಜನಗರ', hi: 'चामराजनगर' },
  'C.R.Patna': { kn: 'ಚನ್ನರಾಯಪಟ್ಟಣ', hi: 'चन्नरायपट्टण' },
  Channarayapatna: { kn: 'ಚನ್ನರಾಯಪಟ್ಟಣ', hi: 'चन्नरायपट्टण' },
  Challakere: { kn: 'ಚಳ್ಳಕೆರೆ', hi: 'चल्लकेरे' },
  Channagiri: { kn: 'ಚನ್ನಗಿರಿ', hi: 'चन्नगिरी' },
  Channapatna: { kn: 'ಚನ್ನಪಟ್ಟಣ', hi: 'चन्नपट्टण' },
  Chikkaballapur: { kn: 'ಚಿಕ್ಕಬಳ್ಳಾಪುರ', hi: 'चिक्कबल्लापुर' },
  Chikkaballapura: { kn: 'ಚಿಕ್ಕಬಳ್ಳಾಪುರ', hi: 'चिक्कबल्लापुर' },
  Chikkamagaluru: { kn: 'ಚಿಕ್ಕಮಗಳೂರು', hi: 'चिक्कमगलूरु' },
  Chikmagalur: { kn: 'ಚಿಕ್ಕಮಗಳೂರು', hi: 'चिक्कमगलूरु' },
  Chincoli: { kn: 'ಚಿಂಚೋಳಿ', hi: 'चिंचोली' },
  Chintamani: { kn: 'ಚಿಂತಾಮಣಿ', hi: 'चिंतामणि' },
  Chitradurga: { kn: 'ಚಿತ್ರದುರ್ಗ', hi: 'चित्रदुर्ग' },
  Chittapura: { kn: 'ಚಿತ್ತಾಪುರ', hi: 'चित्तापुर' },
  'Dakshina Kannada': { kn: 'ದಕ್ಷಿಣ ಕನ್ನಡ', hi: 'दक्षिण कन्नड़' },
  Davanagere: { kn: 'ದಾವಣಗೆರೆ', hi: 'दावणगेरे' },
  Davangere: { kn: 'ದಾವಣಗೆರೆ', hi: 'दावणगेरे' },
  Devdurga: { kn: 'ದೇವದುರ್ಗ', hi: 'देवदुर्ग' },
  Dharwad: { kn: 'ಧಾರವಾಡ', hi: 'धारवाड़' },
  Dharwar: { kn: 'ಧಾರವಾಡ', hi: 'धारवाड़' },
  Doddaballapur: { kn: 'ದೊಡ್ಡಬಳ್ಳಾಪುರ', hi: 'डोड्डबल्लापुर' },
  Endi: { kn: 'ಇಂಡಿ', hi: 'इंडी' },
  Indi: { kn: 'ಇಂಡಿ', hi: 'इंडी' },
  Gadag: { kn: 'ಗದಗ', hi: 'गदग' },
  Gangavathi: { kn: 'ಗಂಗಾವತಿ', hi: 'गंगावती' },
  Gangavati: { kn: 'ಗಂಗಾವತಿ', hi: 'गंगावती' },
  Gauribidanur: { kn: 'ಗೌರಿಬಿದನೂರು', hi: 'गौरीबिदनूर' },
  Gowribidnur: { kn: 'ಗೌರಿಬಿದನೂರು', hi: 'गौरीबिदनूर' },
  Gokak: { kn: 'ಗೋಕಾಕ', hi: 'गोकाक' },
  Gonikoppal: { kn: 'ಗೋಣಿಕೊಪ್ಪಲು', hi: 'गोणीकोप्पल' },
  Gubbi: { kn: 'ಗುಬ್ಬಿ', hi: 'गुब्बी' },
  Gundlupet: { kn: 'ಗುಂಡ್ಲುಪೇಟೆ', hi: 'गुंडलूपेट' },
  'H.B. Halli': { kn: 'ಹಗರಿಬೊಮ್ಮನಹಳ್ಳಿ', hi: 'हगरीबोम्मनहल्ली' },
  'Hagari Bommana Halli': { kn: 'ಹಗರಿಬೊಮ್ಮನಹಳ್ಳಿ', hi: 'हगरीबोम्मनहल्ली' },
  Haliyala: { kn: 'ಹಳಿಯಾಳ', hi: 'हलियाल' },
  Hangal: { kn: 'ಹಾನಗಲ್', hi: 'हानगल' },
  Hanur: { kn: 'ಹನೂರು', hi: 'हनूर' },
  Harapanahalli: { kn: 'ಹರಪನಹಳ್ಳಿ', hi: 'हरपनहल्ली' },
  Harappanahalli: { kn: 'ಹರಪನಹಳ್ಳಿ', hi: 'हरपनहल्ली' },
  Harihara: { kn: 'ಹರಿಹರ', hi: 'हरिहर' },
  Hassan: { kn: 'ಹಾಸನ', hi: 'हासन' },
  Haveri: { kn: 'ಹಾವೇರಿ', hi: 'हावेरी' },
  Hirekerur: { kn: 'ಹಿರೇಕೆರೂರು', hi: 'हिरेकेरूर' },
  Hiriyur: { kn: 'ಹಿರಿಯೂರು', hi: 'हिरियूर' },
  Holalkere: { kn: 'ಹೊಳಲ್ಕೆರೆ', hi: 'होलल्केरे' },
  Holenarasipur: { kn: 'ಹೊಳೆನರಸೀಪುರ', hi: 'होलेनरसीपुर' },
  Honnali: { kn: 'ಹೊನ್ನಾಳಿ', hi: 'होन्नाली' },
  Honnavar: { kn: 'ಹೊನ್ನಾವರ', hi: 'होन्नावर' },
  Hoovinahadagali: { kn: 'ಹೂವಿನಹಡಗಲಿ', hi: 'हूविनहडगली' },
  Hosadurga: { kn: 'ಹೊಸದುರ್ಗ', hi: 'होसदुर्ग' },
  Hosanagar: { kn: 'ಹೊಸನಗರ', hi: 'होसनगर' },
  Hosapete: { kn: 'ಹೊಸಪೇಟೆ', hi: 'होसपेटे' },
  Hospet: { kn: 'ಹೊಸಪೇಟೆ', hi: 'होसपेटे' },
  Hoskote: { kn: 'ಹೊಸಕೋಟೆ', hi: 'होसकोटे' },
  Hubballi: { kn: 'ಹುಬ್ಬಳ್ಳಿ', hi: 'हुब्बल्ली' },
  Huliyar: { kn: 'ಹುಳಿಯಾರು', hi: 'हुलियार' },
  Humnabad: { kn: 'ಹುಮನಾಬಾದ್', hi: 'हुमनाबाद' },
  Hungund: { kn: 'ಹುನಗುಂದ', hi: 'हुनगुंद' },
  Hunsur: { kn: 'ಹುಣಸೂರು', hi: 'हुणसूर' },
  Jagalur: { kn: 'ಜಗಳೂರು', hi: 'जगलूर' },
  Jamkandi: { kn: 'ಜಮಖಂಡಿ', hi: 'जमखंडी' },
  Jevargi: { kn: 'ಜೇವರ್ಗಿ', hi: 'जेवर्गी' },
  'K.R. Nagar': { kn: 'ಕೆ.ಆರ್. ನಗರ', hi: 'के.आर. नगर' },
  'K.R.Nagar': { kn: 'ಕೆ.ಆರ್. ನಗರ', hi: 'के.आर. नगर' },
  'K.R.Pet': { kn: 'ಕೆ.ಆರ್. ಪೇಟೆ', hi: 'के.आर. पेटे' },
  Kadur: { kn: 'ಕಡೂರು', hi: 'कडूर' },
  Kalaburagi: { kn: 'ಕಲಬುರಗಿ', hi: 'कलबुरगी' },
  Gulbarga: { kn: 'ಕಲಬುರಗಿ', hi: 'कलबुरगी' },
  Kalghatgi: { kn: 'ಕಲಘಟಗಿ', hi: 'कलघटगी' },
  Kampli: { kn: 'ಕಂಪ್ಲಿ', hi: 'कंप्ली' },
  Kanakagiri: { kn: 'ಕನಕಗಿರಿ', hi: 'कनकगिरी' },
  Kanakapura: { kn: 'ಕನಕಪುರ', hi: 'कनकपुर' },
  Karatagi: { kn: 'ಕಾರಟಗಿ', hi: 'कारटगी' },
  Kartagi: { kn: 'ಕಾರಟಗಿ', hi: 'कारटगी' },
  Karkala: { kn: 'ಕಾರ್ಕಳ', hi: 'कारकल' },
  Karwar: { kn: 'ಕಾರವಾರ', hi: 'कारवार' },
  Kodagu: { kn: 'ಕೊಡಗು', hi: 'कोडागु' },
  Kolar: { kn: 'ಕೋಲಾರ', hi: 'कोलार' },
  Kollegal: { kn: 'ಕೊಳ್ಳೇಗಾಲ', hi: 'कोल्लेगाल' },
  Koppa: { kn: 'ಕೊಪ್ಪ', hi: 'कोप्पा' },
  Koppal: { kn: 'ಕೊಪ್ಪಳ', hi: 'कोप्पल' },
  Kottur: { kn: 'ಕೊಟ್ಟೂರು', hi: 'कोट्टूर' },
  Kudchi: { kn: 'ಕುಡಚಿ', hi: 'कुडची' },
  Kudligi: { kn: 'ಕೂಡ್ಲಿಗಿ', hi: 'कूडलिगी' },
  Kumta: { kn: 'ಕುಮಟಾ', hi: 'कुमटा' },
  Kundapur: { kn: 'ಕುಂದಾಪುರ', hi: 'कुंदापुर' },
  Kundgol: { kn: 'ಕುಂದಗೋಳ', hi: 'कुंदगोल' },
  Kunigal: { kn: 'ಕುಣಿಗಲ್', hi: 'कुणिगल' },
  Kustagi: { kn: 'ಕುಷ್ಟಗಿ', hi: 'कुष्टगी' },
  Laxmeshwar: { kn: 'ಲಕ್ಷ್ಮೇಶ್ವರ', hi: 'लक्ष्मेश्वर' },
  Lingasargur: { kn: 'ಲಿಂಗಸುಗೂರು', hi: 'लिंगसुगूर' },
  Lingasugur: { kn: 'ಲಿಂಗಸುಗೂರು', hi: 'लिंगसुगूर' },
  Maddur: { kn: 'ಮದ್ದೂರು', hi: 'मद्दूर' },
  Madhugiri: { kn: 'ಮಧುಗಿರಿ', hi: 'मधुगिरी' },
  Madikeri: { kn: 'ಮಡಿಕೇರಿ', hi: 'मडिकेरी' },
  Malavalli: { kn: 'ಮಳವಳ್ಳಿ', hi: 'मलवल्ली' },
  Malur: { kn: 'ಮಾಲೂರು', hi: 'मालूर' },
  Mandya: { kn: 'ಮಂಡ್ಯ', hi: 'मंड्या' },
  Mangaluru: { kn: 'ಮಂಗಳೂರು', hi: 'मंगलुरु' },
  Mangalore: { kn: 'ಮಂಗಳೂರು', hi: 'मंगलुरु' },
  Manvi: { kn: 'ಮಾನ್ವಿ', hi: 'मानवी' },
  Maski: { kn: 'ಮಸ್ಕಿ', hi: 'मस्की' },
  Mudhol: { kn: 'ಮುಧೋಳ', hi: 'मुधोल' },
  Mudigere: { kn: 'ಮೂಡಿಗೆರೆ', hi: 'मुदिगेरे' },
  Mulbagal: { kn: 'ಮುಳಬಾಗಿಲು', hi: 'मुलबागल' },
  Mundagod: { kn: 'ಮುಂಡಗೋಡ', hi: 'मुंडगोड' },
  Mundargi: { kn: 'ಮುಂಡರಗಿ', hi: 'मुंडरगी' },
  Mysuru: { kn: 'ಮೈಸೂರು', hi: 'मैसूरु' },
  Mysore: { kn: 'ಮೈಸೂರು', hi: 'मैसूरु' },
  'Mysuru Bandipalya': { kn: 'ಮೈಸೂರು ಬಂಡಿಪಾಳ್ಯ', hi: 'मैसूरु बंडीपाल्य' },
  Nagamangala: { kn: 'ನಾಗಮಂಗಲ', hi: 'नागमंगला' },
  Nandagad: { kn: 'ನಂದಗಡ', hi: 'नंदगड' },
  Nanjangud: { kn: 'ನಂಜನಗೂಡು', hi: 'नंजनगुड' },
  Nargund: { kn: 'ನರಗುಂದ', hi: 'नरगुंद' },
  Pandavapura: { kn: 'ಪಾಂಡವಪುರ', hi: 'पांडवपुर' },
  Periyapatna: { kn: 'ಪಿರಿಯಾಪಟ್ಟಣ', hi: 'पेरियापट्टण' },
  Puttur: { kn: 'ಪುತ್ತೂರು', hi: 'पुत्तूर' },
  Raichur: { kn: 'ರಾಯಚೂರು', hi: 'रायचूर' },
  Ramanagara: { kn: 'ರಾಮನಗರ', hi: 'रामनगर' },
  Ramdurga: { kn: 'ರಾಮದುರ್ಗ', hi: 'रामदुर्ग' },
  Ranebennur: { kn: 'ರಾಣೇಬೆನ್ನೂರು', hi: 'राणेबेन्नूर' },
  Ranibennur: { kn: 'ರಾಣೇಬೆನ್ನೂರು', hi: 'राणेबेन्नूर' },
  Rona: { kn: 'ರೋಣ', hi: 'रोण' },
  Sagar: { kn: 'ಸಾಗರ', hi: 'सागर' },
  Sagara: { kn: 'ಸಾಗರ', hi: 'सागर' },
  Sakleshpur: { kn: 'ಸಕಲೇಶಪುರ', hi: 'सकलेशपुर' },
  Sankeshwar: { kn: 'ಸಂಕೇಶ್ವರ', hi: 'संकेश्वर' },
  Santhesargur: { kn: 'ಸಂತೆಸರಗೂರು', hi: 'संतेसरगूर' },
  Savadatti: { kn: 'ಸವದತ್ತಿ', hi: 'सवदत्ती' },
  Savanur: { kn: 'ಸವಣೂರು', hi: 'सवणूर' },
  Sedam: { kn: 'ಸೇಡಂ', hi: 'सेडम' },
  Shahapur: { kn: 'ಶಹಾಪುರ', hi: 'शहापुर' },
  Shiggaon: { kn: 'ಶಿಗ್ಗಾಂವ್', hi: 'शिग्गांव' },
  Shikaripur: { kn: 'ಶಿಕಾರಿಪುರ', hi: 'शिकारीपुर' },
  Shikaripura: { kn: 'ಶಿಕಾರಿಪುರ', hi: 'शिकारीपुर' },
  Shivamogga: { kn: 'ಶಿವಮೊಗ್ಗ', hi: 'शिवमोग्गा' },
  Shimoga: { kn: 'ಶಿವಮೊಗ್ಗ', hi: 'शिवमोग्गा' },
  Shorapur: { kn: 'ಸುರಪುರ', hi: 'शोरापुर' },
  Siddapura: { kn: 'ಸಿದ್ದಾಪುರ', hi: 'सिद्धापुर' },
  Sindagi: { kn: 'ಸಿಂಧಗಿ', hi: 'सिंदगी' },
  Sindhanur: { kn: 'ಸಿಂಧನೂರು', hi: 'सिंधनूर' },
  Sira: { kn: 'ಶಿರಾ', hi: 'सिरा' },
  Siraguppa: { kn: 'ಸಿರುಗುಪ್ಪ', hi: 'सिरगुप्पा' },
  Sirsi: { kn: 'ಸಿರಸಿ', hi: 'सिरसी' },
  Somwarpet: { kn: 'ಸೋಮವಾರಪೇಟೆ', hi: 'सोमवारपेट' },
  Sorabha: { kn: 'ಸೊರಬ', hi: 'सोरब' },
  Srinivaspur: { kn: 'ಶ್ರೀನಿವಾಸಪುರ', hi: 'श्रीनिवासपुर' },
  Srirangapatna: { kn: 'ಶ್ರೀರಂಗಪಟ್ಟಣ', hi: 'श्रीरंगपट्टण' },
  Srirangapattana: { kn: 'ಶ್ರೀರಂಗಪಟ್ಟಣ', hi: 'श्रीरंगपट्टण' },
  Sulya: { kn: 'ಸುಳ್ಯ', hi: 'सुल्या' },
  'T.Narsipur': { kn: 'ಟಿ. ನರಸೀಪುರ', hi: 'टी. नरसीपुर' },
  Talikote: { kn: 'ತಾಳಿಕೋಟೆ', hi: 'तालीकोटे' },
  Tarikere: { kn: 'ತರೀಕೆರೆ', hi: 'तरीकेरे' },
  Tiptur: { kn: 'ತಿಪಟೂರು', hi: 'तिपटूर' },
  Tirthahalli: { kn: 'ತೀರ್ಥಹಳ್ಳಿ', hi: 'तीर्थहल्ली' },
  Thirthahalli: { kn: 'ತೀರ್ಥಹಳ್ಳಿ', hi: 'तीर्थहल्ली' },
  Tumakuru: { kn: 'ತುಮಕೂರು', hi: 'तुमकुरु' },
  Tumkur: { kn: 'ತುಮಕೂರು', hi: 'तुमकुरु' },
  Turuvekere: { kn: 'ತುರುವೇಕೆರೆ', hi: 'तुरुवेकेरे' },
  Udipi: { kn: 'ಉಡುಪಿ', hi: 'उडुपी' },
  Udupi: { kn: 'ಉಡುಪಿ', hi: 'उडुपी' },
  'Uttara Kannada': { kn: 'ಉತ್ತರ ಕನ್ನಡ', hi: 'उत्तर कन्नड़' },
  Vijayanagara: { kn: 'ವಿಜಯನಗರ', hi: 'विजयनगर' },
  Vijayapura: { kn: 'ವಿಜಯಪುರ', hi: 'विजयपुरा' },
  Bijapur: { kn: 'ವಿಜಯಪುರ', hi: 'विजयपुरा' },
  Yadgir: { kn: 'ಯಾದಗಿರಿ', hi: 'यादगीर' },
  Yarahalli: { kn: 'ಯರಹಳ್ಳಿ', hi: 'यरहल्ली' },
  Yelburga: { kn: 'ಯಲಬುರ್ಗಾ', hi: 'येलबुर्गा' },
  Yellapur: { kn: 'ಯಲ್ಲಾಪುರ', hi: 'येल्लापुर' },
  Yellapura: { kn: 'ಯಲ್ಲಾಪುರ', hi: 'येल्लापुर' },
}

const VARIETY_TRANSLATIONS = {
  // Areca Nut varieties
  Saraku: { kn: 'ಸರಕು', hi: 'सरकु' },
  Handbette: { kn: 'ಹಂಡ್ ಬೆಟ್ಟೆ', hi: 'हंड बेट्टे' },
  Rashi: { kn: 'ರಾಶಿ', hi: 'राशि' },
  'Rashi Idi': { kn: 'ರಾಶಿ ಇಡಿ', hi: 'राशि इडी' },
  Gorabalu: { kn: 'ಗೊರಬಲು', hi: 'गोरबलु' },
  Sippegotu: { kn: 'ಸಿಪ್ಪೆಗೋಟು', hi: 'सिप्पेगोटु' },
  SIPPETU: { kn: 'ಸಿಪ್ಪೆಟು', hi: 'सिप्पेटु' },
  Chali: { kn: 'ಚಾಲಿ', hi: 'चाली' },
  'Hale Chali': { kn: 'ಹಳೆ ಚಾಲಿ', hi: 'पुरानी चाली' },
  'Hosa Chali': { kn: 'ಹೊಸ ಚಾಲಿ', hi: 'नई चाली' },
  'Old Variety': { kn: 'ಹಳೆಯ ತಳಿ', hi: 'पुरानी किस्म' },
  'New Variety': { kn: 'ಹೊಸ ತಳಿ', hi: 'नई किस्म' },
  Bette: { kn: 'ಬೆಟ್ಟೆ', hi: 'बेट्टे' },
  'B.Gotu': { kn: 'ಬಿ. ಗೋಟು', hi: 'बी. गोटु' },
  Kempgotu: { kn: 'ಕೆಂಪುಗೋಟು', hi: 'केम्पुगोटु' },
  Koka: { kn: 'ಕೋಕ', hi: 'कोका' },
  COCA: { kn: 'ಕೋಕ', hi: 'कोका' },
  Api: { kn: 'ಅಪಿ', hi: 'अपी' },
  Churu: { kn: 'ಚೂರು', hi: 'चूरु' },
  CHIPPU: { kn: 'ಚಿಪ್ಪು', hi: 'चिप्पु' },
  EDI: { kn: 'ಇಡಿ', hi: 'इडी' },
  KOLE: { kn: 'ಕೊಳೆ', hi: 'कोले' },
  PUDI: { kn: 'ಪುಡಿ', hi: 'पुडी' },
  Red: { kn: 'ಕೆಂಪು', hi: 'लाल' },
  Tattibettee: { kn: 'ತಟ್ಟಿಬೆಟ್ಟೆ', hi: 'तट्टिबेट्टे' },
  HANNADIKE: { kn: 'ಹಣ್ಣಡಿಕೆ', hi: 'हण्णडिके' },
  'ARECANUT-HUSK': { kn: 'ಅಡಿಕೆ ಸಿಪ್ಪೆ', hi: 'सुपारी छिलका' },
  FACTORY: { kn: 'ಫ್ಯಾಕ್ಟರಿ', hi: 'फैक्टरी' },

  // Paddy / Rice / Grains
  'Common Paddy': { kn: 'ಸಾಮಾನ್ಯ ಭತ್ತ', hi: 'सामान्य धान' },
  Fine: { kn: 'ಸಣ್ಣ ತಳಿ', hi: 'बारीक' },
  'Paddy Fine Variety': { kn: 'ಸಣ್ಣ ತಳಿ ಭತ್ತ', hi: 'बारीक धान किस्म' },
  'Paddy Medium': { kn: 'ಮಧ್ಯಮ ಭತ್ತ', hi: 'मध्यम धान' },
  'Paddy Medium Variety': { kn: 'ಮಧ್ಯಮ ತಳಿ ಭತ್ತ', hi: 'मध्यम धान किस्म' },
  'Paddy Coarse Variety': { kn: 'ದಪ್ಪ ತಳಿ ಭತ್ತ', hi: 'मोटा धान किस्म' },
  'Paddy Dappa': { kn: 'ದಪ್ಪ ಭತ್ತ', hi: 'दप्पा धान' },
  'Paddy Jyoti': { kn: 'ಜ್ಯೋತಿ ಭತ್ತ', hi: 'ज्योति धान' },
  'Paddy Kaddi': { kn: 'ಕಡ್ಡಿ ಭತ್ತ', hi: 'कड्डी धान' },
  'Paddy Sirla': { kn: 'ಸಿರ್ಲಾ ಭತ್ತ', hi: 'सिर्ला धान' },
  'Paddy Sona': { kn: 'ಸೋನಾ ಭತ್ತ', hi: 'सोना धान' },
  'Paddy 1001': { kn: 'ಭತ್ತ 1001', hi: 'धान 1001' },
  'RNR Paddy': { kn: 'ಆರ್‌ಎನ್‌ಆರ್ ಭತ್ತ', hi: 'आरएनआर धान' },
  'RNR Paddy (Old)': { kn: 'ಆರ್‌ಎನ್‌ಆರ್ ಭತ್ತ (ಹಳೆಯದು)', hi: 'आरएनआर धान (पुराना)' },
  Sona: { kn: 'ಸೋನಾ', hi: 'सोना' },
  'Sona Masuri': { kn: 'ಸೋನಾ ಮಸೂರಿ', hi: 'सोना मसूरी' },
  'Sona Masuri (New)': { kn: 'ಸೋನಾ ಮಸೂರಿ (ಹೊಸದು)', hi: 'सोना मसूरी (नया)' },
  'Sona Masuri Old': { kn: 'ಸೋನಾ ಮಸೂರಿ (ಹಳೆಯದು)', hi: 'सोना मसूरी (पुराना)' },
  'Sanna Bhatta': { kn: 'ಸಣ್ಣ ಭತ್ತ', hi: 'सण्ण भट्टा' },
  'Kaveri Sona': { kn: 'ಕಾವೇರಿ ಸೋನಾ', hi: 'कावेरी सोना' },
  'Nellore Sanna': { kn: 'ನೆಲ್ಲೂರು ಸಣ್ಣ', hi: 'नेल्लोर सण्ण' },
  'IR-64': { kn: 'ಐಆರ್-64', hi: 'आईआर-64' },
  Jaya: { kn: 'ಜಯ', hi: 'जया' },
  Rajahamsa: { kn: 'ರಾಜಹಂಸ', hi: 'राजहंस' },
  Hansa: { kn: 'ಹಂಸ', hi: 'हंस' },
  'Broken Rice': { kn: 'ನುಚ್ಚಕ್ಕಿ', hi: 'टुकड़ा चावल' },
  'Mill Wheat': { kn: 'ಮಿಲ್ ಗೋಧಿ', hi: 'मिल गेहूं' },
  Sharbati: { kn: 'ಶರ್ಬತಿ', hi: 'शरबती' },
  Mexican: { kn: 'ಮೆಕ್ಸಿಕನ್', hi: 'मैक्सिकन' },
  'Jowar (White)': { kn: 'ಜೋಳ (ಬಿಳಿ)', hi: 'ज्वार (सफेद)' },
  'Jowar Hybrid': { kn: 'ಹೈಬ್ರಿಡ್ ಜೋಳ', hi: 'हाइब्रिड ज्वार' },
  Popcorn: { kn: 'ಪಾಪ್‌ಕಾರ್ನ್', hi: 'पॉपकॉर्न' },
  'Sweet Corn (For Biscuits)': {
    kn: 'ಸಿಹಿ ಜೋಳ (ಬಿಸ್ಕತ್ತುಗಳಿಗೆ)',
    hi: 'स्वीट कॉर्न (बिस्कुट के लिए)',
  },

  // Chilli / Cotton / Pulses / Fruits / Veg / General
  Byadgi: { kn: 'ಬ್ಯಾಡಗಿ', hi: 'ब्याडगी' },
  Kaddi: { kn: 'ಕಡ್ಡಿ', hi: 'कड्डी' },
  Dabbi: { kn: 'ಡಬ್ಬಿ', hi: 'डब्बी' },
  Guntur: { kn: 'ಗುಂಟೂರು', hi: 'गुंटूर' },
  'Green Chilly': { kn: 'ಹಸಿ ಮೆಣಸಿನಕಾಯಿ', hi: 'हरी मिर्च' },
  'Green Ginger': { kn: 'ಹಸಿ ಶುಂಠಿ', hi: 'हरा अदरक' },
  'Turmeric Stick': { kn: 'ಅರಿಶಿನ ಕೊಂಬು', hi: 'हल्दी की गांठ' },
  'Black Pepper': { kn: 'ಕಾಳುಮೆಣಸು', hi: 'काली मिर्च' },
  Copra: { kn: 'ಕೊಬ್ಬರಿ', hi: 'कोपरा' },
  'Tender Coconut': { kn: 'ಎಳನೀರು', hi: 'कच्चा नारियल' },
  Ball: { kn: 'ಉಂಡೆ ಕೊಬ್ಬರಿ', hi: 'गोला कोपरा' },
  'Elakki Bale': { kn: 'ಏಲಕ್ಕಿ ಬಾಳೆ', hi: 'इलायची केला' },
  'Nendra Bale': { kn: 'ನೇಂದ್ರ ಬಾಳೆ', hi: 'नेंद्रा केला' },
  'Pachha Bale': { kn: 'ಪಚ್ಚ ಬಾಳೆ', hi: 'पच्छा केला' },
  'Nauti Bale': { kn: 'ನಾಟಿ ಬಾಳೆ', hi: 'देसी केला' },
  'Banana - Green (Balekai)': { kn: 'ಬಾಳೆಕಾಯಿ (ಹಸಿರು)', hi: 'कच्चा केला (बालेकाई)' },
  'Bellary Red': { kn: 'ಬಳ್ಳಾರಿ ಕೆಂಪು', hi: 'बल्लारी लाल' },
  Puna: { kn: 'ಪುಣೆ', hi: 'पूना' },
  'Pusa-Red': { kn: 'ಪೂಸಾ-ಕೆಂಪು', hi: 'पूसा-लाल' },
  'Bangalore Small': { kn: 'ಬೆಂಗಳೂರು ಸಣ್ಣ', hi: 'बेंगलुरु छोटा' },
  Bijapur: { kn: 'ವಿಜಯಪುರ', hi: 'विजयपुरा' },
  Onion: { kn: 'ಈರುಳ್ಳಿ', hi: 'प्याज' },
  Tomato: { kn: 'ಟೊಮೆಟೊ', hi: 'टमाटर' },
  Potato: { kn: 'ಆಲೂಗಡ್ಡೆ', hi: 'आलू' },
  Brinjal: { kn: 'ಬದನೆಕಾಯಿ', hi: 'बैंगन' },
  Cabbage: { kn: 'ಎಲೆಕೋಸು', hi: 'पत्ता गोभी' },
  Cauliflower: { kn: 'ಹೂಕೋಸು', hi: 'फूल गोभी' },
  'Ladies Finger': { kn: 'ಬೆಂಡೆಕಾಯಿ', hi: 'भिंडी' },
  'Sweet Potato': { kn: 'ಗೆಣಸು', hi: 'शकरकंद' },
  Apple: { kn: 'ಸೇಬು', hi: 'सेब' },
  Kasmir: { kn: 'ಕಾಶ್ಮೀರ', hi: 'कश्मीर' },
  Mousambi: { kn: 'ಮೂಸಂಬಿ', hi: 'मौसंबी' },
  Nagpuri: { kn: 'ನಾಗಪುರಿ', hi: 'नागपुरी' },
  Papaya: { kn: 'ಪಪ್ಪಾಯಿ', hi: 'पपीता' },
  'Pine Apple': { kn: 'ಅನಾನಸ್', hi: 'अनानास' },
  Pomogranate: { kn: 'ದಾಳಿಂಬೆ', hi: 'अनार' },
  'Arhar (Whole)': { kn: 'ತೊಗರಿ (ಇಡಿ)', hi: 'अरहर (साबुत)' },
  'Arhar Dal(Tur)': { kn: 'ತೊಗರಿ ಬೇಳೆ', hi: 'अरहर दाल (तूर)' },
  Tur: { kn: 'ತೊಗರಿ', hi: 'तूर' },
  'Bengal Gram Dal': { kn: 'ಕಡಲೆ ಬೇಳೆ', hi: 'चना दाल' },
  Soyabeen: { kn: 'ಸೋಯಾಬೀನ್', hi: 'सोयाबीन' },
  'Narma BT Cotton': { kn: 'ನರ್ಮಾ ಬಿಟಿ ಹತ್ತಿ', hi: 'नरमा बीटी कपास' },
  'NH-44 Cotton': { kn: 'ಎನ್‌ಎಚ್-44 ಹತ್ತಿ', hi: 'एनएच-44 कपास' },
  Jayadhar: { kn: 'ಜಯಧರ್', hi: 'जयधर' },
  'Jayadhar (Ginned)': { kn: 'ಜಯಧರ್ (ಬಿಡಿಸಿದ ಹತ್ತಿ)', hi: 'जयधर (ओटा हुआ)' },
  Jaydhar: { kn: 'ಜಯಧರ್', hi: 'जयधर' },
  'D.C.H.': { kn: 'ಡಿ.ಸಿ.ಎಚ್.', hi: 'डी.सी.एच.' },
  Suyodhar: { kn: 'ಸುಯೋಧರ್', hi: 'सुयोधर' },
  Sujatha: { kn: 'ಸುಜಾತಾ', hi: 'सुजाता' },
  Banni: { kn: 'ಬನ್ನಿ', hi: 'बन्नी' },
  Jawari: { kn: 'ಜವಾರಿ / ನಾಟಿ', hi: 'जवारी / देसी' },
  'Jawari/Local': { kn: 'ಜವಾರಿ / ಸ್ಥಳೀಯ', hi: 'जवारी / स्थानीय' },
  Local: { kn: 'ಸ್ಥಳೀಯ', hi: 'स्थानीय' },
  Hybrid: { kn: 'ಹೈಬ್ರಿಡ್', hi: 'हाइब्रिड' },
  'Hybrid/Local': { kn: 'ಹೈಬ್ರಿಡ್ / ಸ್ಥಳೀಯ', hi: 'हाइब्रिड / स्थानीय' },
  'Average (Whole)': { kn: 'ಸರಾಸರಿ (ಇಡಿ)', hi: 'औसत (साबुत)' },
  'Average(Whole)': { kn: 'ಸರಾಸರಿ (ಇಡಿ)', hi: 'औसत (साबुत)' },
  'Ordinary (Split)': { kn: 'ಸಾಮಾನ್ಯ (ಬೇಳೆ/ಒಡೆದದ್ದು)', hi: 'साधारण (दाल/टुकड़ा)' },
  Other: { kn: 'ಇತರೆ', hi: 'अन्य' },
  Medium: { kn: 'ಮಧ್ಯಮ', hi: 'मध्यम' },
  Small: { kn: 'ಸಣ್ಣ', hi: 'छोटा' },
  'Big (With Shell)': { kn: 'ದೊಡ್ಡದು (ಸಿಪ್ಪೆ ಸಹಿತ)', hi: 'बड़ा (छिलके सहित)' },
  'Gungri (With Shell)': { kn: 'ಗುಂಗ್ರಿ (ಸಿಪ್ಪೆ ಸಹಿತ)', hi: 'गुंगरी (छिलके सहित)' },
  Black: { kn: 'ಕಪ್ಪು', hi: 'काला' },
  White: { kn: 'ಬಿಳಿ', hi: 'सफेद' },
  Yellow: { kn: 'ಹಳದಿ', hi: 'पीला' },
  Dry: { kn: 'ಒಣ', hi: 'सूखा' },
  Raw: { kn: 'ಹಸಿ / ಕಚ್ಚಾ', hi: 'कच्चा' },
  Round: { kn: 'ದುಂಡು', hi: 'गोल' },
  'Round/Long': { kn: 'ದುಂಡು / ಉದ್ದ', hi: 'गोल / लंबा' },
  Milling: { kn: 'ಮಿಲ್ಲಿಂಗ್', hi: 'मिलिंग' },
}

function normalizeKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/\s*\.\s*/g, '.')
    .replace(/\s*\(\s*/g, ' (')
    .replace(/\s*\)\s*/g, ')')
    .replace(/\s*\/\s*/g, '/')
    .replace(/\s*-\s*/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
}

function buildNormalizedLookup(dict) {
  const map = Object.create(null)
  for (const [key, translations] of Object.entries(dict)) {
    map[normalizeKey(key)] = translations
  }
  return map
}

const PLACE_LOOKUP = buildNormalizedLookup(PLACE_AND_DISTRICT_TRANSLATIONS)
const VARIETY_LOOKUP = buildNormalizedLookup(VARIETY_TRANSLATIONS)

export function translateDistrictName(raw, lang = 'en') {
  if (!raw || lang === 'en') return raw || ''
  const entry = PLACE_LOOKUP[normalizeKey(raw)]
  return (entry && entry[lang]) || raw
}

export function translateMarketName(raw, lang = 'en') {
  if (!raw || lang === 'en') return raw || ''
  const cleaned = String(raw).trim().replace(/\s+/g, ' ')
  const direct = PLACE_LOOKUP[normalizeKey(cleaned)]
  if (direct && direct[lang]) return direct[lang]

  let core = cleaned
  let hasApmcPrefix = false
  let hasApmcSuffix = false
  let suffixEntry = null

  if (/^apmc\s+/i.test(core)) {
    hasApmcPrefix = true
    core = core.replace(/^apmc\s+/i, '').trim()
  }
  if (/\s+apmc$/i.test(core)) {
    hasApmcSuffix = true
    core = core.replace(/\s+apmc$/i, '').trim()
  }
  if (/\s+horticulture\s+market$/i.test(core)) {
    suffixEntry = MARKET_SUFFIX_TRANSLATIONS.horticulture_market
    core = core.replace(/\s+horticulture\s+market$/i, '').trim()
  } else if (/\s+grape\s+yard$/i.test(core)) {
    suffixEntry = MARKET_SUFFIX_TRANSLATIONS.grape_yard
    core = core.replace(/\s+grape\s+yard$/i, '').trim()
  }

  const coreEntry = PLACE_LOOKUP[normalizeKey(core)]
  const translatedCore = coreEntry && coreEntry[lang]
  const translatedSuffix = suffixEntry && suffixEntry[lang]

  if (!translatedCore && !translatedSuffix) {
    return raw
  }

  const apmcLabel = APMC_LABELS[lang] || 'APMC'
  const parts = []
  if (hasApmcPrefix) parts.push(apmcLabel)
  parts.push(translatedCore || core)
  if (translatedSuffix) parts.push(translatedSuffix)
  if (hasApmcSuffix) parts.push(apmcLabel)
  return parts.join(' ')
}

export function translateVarietyName(raw, lang = 'en') {
  if (!raw || lang === 'en') return raw || ''
  const entry = VARIETY_LOOKUP[normalizeKey(raw)]
  return (entry && entry[lang]) || raw
}
