/**
 * Shared mobile-safe audio recording helpers for Android Chrome and iOS Safari.
 */

const AUDIO_MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg',
]

/**
 * Detect mobile/touch devices where simultaneous SpeechRecognition + MediaRecorder
 * locks or silently aborts the single hardware microphone stream.
 */
export function isMobileOrTouchDevice() {
  if (typeof navigator === 'undefined') return false
  return (
    navigator.maxTouchPoints > 0 ||
    /Android|iPhone|iPad/i.test(navigator.userAgent || '')
  )
}

/**
 * Pick the first MediaRecorder MIME type supported by the current browser.
 */
export function getSupportedAudioMimeType() {
  if (
    typeof MediaRecorder === 'undefined' ||
    typeof MediaRecorder.isTypeSupported !== 'function'
  ) {
    return ''
  }
  for (const mime of AUDIO_MIME_CANDIDATES) {
    try {
      if (MediaRecorder.isTypeSupported(mime)) {
        return mime
      }
    } catch {
      // Ignore browser quirks in isTypeSupported
    }
  }
  return ''
}

/**
 * Map a MediaRecorder / Blob MIME type to a matching upload file extension.
 */
export function getAudioFileExtension(mimeType) {
  const lower = (mimeType || '').toLowerCase()
  if (lower.includes('mp4') || lower.includes('aac') || lower.includes('m4a')) {
    return 'mp4'
  }
  if (lower.includes('ogg')) {
    return 'ogg'
  }
  return 'webm'
}

/**
 * Create a MediaRecorder configured with the best supported MIME type.
 */
export function createAudioMediaRecorder(stream) {
  const preferredMimeType = getSupportedAudioMimeType()
  if (preferredMimeType) {
    try {
      return {
        recorder: new MediaRecorder(stream, { mimeType: preferredMimeType }),
        preferredMimeType,
      }
    } catch {
      // Fallback to browser default if explicit mimeType constructor throws
    }
  }
  return {
    recorder: new MediaRecorder(stream),
    preferredMimeType: '',
  }
}

/**
 * Request microphone stream using simple constraints on mobile to prevent
 * Android Chrome / iOS Safari constraint rejections.
 */
export function requestMicrophoneStream(isMobile) {
  if (typeof window !== 'undefined' && window.isSecureContext === false) {
    throw new Error('Microphone requires HTTPS (secure context) on mobile browsers.')
  }
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone API (navigator.mediaDevices.getUserMedia) is unavailable in this browser.')
  }
  if (typeof MediaRecorder === 'undefined') {
    throw new Error('Audio recording (MediaRecorder) is not supported in this browser.')
  }
  const audioConstraints = isMobile
    ? true
    : {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      }
  return navigator.mediaDevices.getUserMedia({ audio: audioConstraints })
}

/**
 * Extract a clear, user-visible error message from getUserMedia, MediaRecorder, or /api/voice/stt failures.
 */
export function formatMicError(err, fallback = 'Microphone error occurred.') {
  if (!err) return fallback
  const apiDetail = err?.response?.data?.detail
  if (typeof apiDetail === 'string' && apiDetail.trim()) {
    return apiDetail.trim()
  }
  const name =
    err?.name && err.name !== 'Error' && err.name !== 'AxiosError'
      ? err.name
      : ''
  const message = typeof err?.message === 'string' ? err.message.trim() : ''
  if (name && message) return `${name}: ${message}`
  if (message) return message
  if (name) return name
  return fallback
}
