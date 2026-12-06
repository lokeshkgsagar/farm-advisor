import React, { useState, useRef, useEffect } from 'react'
import { Search, Mic, Square, X, Loader2 } from 'lucide-react'
import { voiceApi } from '../api/client'
import { useI18n } from '../context/I18nContext'
import {
  isMobileOrTouchDevice,
  getAudioFileExtension,
  createAudioMediaRecorder,
  requestMicrophoneStream,
  formatMicError,
} from '../utils/audioCapture'

const LANG_BCP47 = {
  kn: 'kn-IN',
  hi: 'hi-IN',
  ta: 'ta-IN',
  te: 'te-IN',
  mr: 'mr-IN',
  ml: 'ml-IN',
  bn: 'bn-IN',
  gu: 'gu-IN',
  pa: 'pa-IN',
  en: 'en-IN',
}

const MAX_SEARCH_RECORD_SECONDS = 15

function isAbortError(err) {
  return Boolean(
    err &&
      (err.name === 'CanceledError' ||
        err.name === 'AbortError' ||
        err.code === 'ERR_CANCELED')
  )
}

function cleanSearchTranscript(raw) {
  if (!raw) return ''
  return String(raw)
    .replace(/^[\s"'`.,!?;:।|…\-–—]+/, '')
    .replace(/[\s"'`.,!?;:।|…\-–—]+$/, '')
    .replace(/\s+/g, ' ')
    .trim()
}

export default function VoiceSearchInput({
  value = '',
  onChange,
  placeholder = 'Search…',
  className = '',
  inputClassName = '',
  onFocus,
  onBlur,
  ariaLabel,
  disabled = false,
}) {
  const { lang } = useI18n()
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const mediaRecorderRef = useRef(null)
  const mediaStreamRef = useRef(null)
  const chunksRef = useRef([])
  const wantRecordingRef = useRef(false)
  const cancelledRef = useRef(false)
  const abortControllerRef = useRef(null)
  const speechRecognitionRef = useRef(null)
  const browserTranscriptRef = useRef('')
  const recordingStartRef = useRef(0)
  const autoStopTimerRef = useRef(null)

  const bcpLang = LANG_BCP47[lang] || (lang && lang.includes('-') ? lang : 'en-IN')

  const cleanupRecordingHandles = () => {
    if (autoStopTimerRef.current) {
      clearTimeout(autoStopTimerRef.current)
      autoStopTimerRef.current = null
    }
    try {
      speechRecognitionRef.current?.abort?.() || speechRecognitionRef.current?.stop?.()
    } catch {
      // ignore
    }
    speechRecognitionRef.current = null
    if (mediaStreamRef.current) {
      try {
        mediaStreamRef.current.getTracks().forEach((t) => t.stop())
      } catch {
        // ignore
      }
      mediaStreamRef.current = null
    }
  }

  useEffect(() => {
    return () => {
      cancelledRef.current = true
      wantRecordingRef.current = false
      if (abortControllerRef.current) {
        try {
          abortControllerRef.current.abort()
        } catch {
          // ignore
        }
        abortControllerRef.current = null
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        try {
          mediaRecorderRef.current.stop()
        } catch {
          // ignore
        }
      }
      cleanupRecordingHandles()
    }
  }, [])

  const startSpeechRecognitionFallback = () => {
    const SpeechRecognition =
      typeof window !== 'undefined' &&
      (window.SpeechRecognition || window.webkitSpeechRecognition)
    if (!SpeechRecognition) return null
    try {
      const recognition = new SpeechRecognition()
      recognition.continuous = true
      recognition.interimResults = true
      recognition.maxAlternatives = 1
      recognition.lang = bcpLang
      recognition.onresult = (e) => {
        let combined = ''
        for (let i = 0; i < e.results.length; i++) {
          combined += e.results[i][0].transcript
        }
        browserTranscriptRef.current = combined.trim()
      }
      recognition.onerror = () => {}
      recognition.start()
      return recognition
    } catch {
      return null
    }
  }

  const transcribeAudioBlob = async (blob, browserTranscript = '') => {
    if (abortControllerRef.current) {
      try {
        abortControllerRef.current.abort()
      } catch {
        // ignore
      }
    }
    const controller = new AbortController()
    abortControllerRef.current = controller
    setIsTranscribing(true)
    setErrorMsg('')

    const ext = getAudioFileExtension(blob.type)
    const fd = new FormData()
    fd.append('audio', blob, `search.${ext}`)
    fd.append('language', bcpLang)
    if (browserTranscript) {
      fd.append('browser_transcript', browserTranscript)
    }

    try {
      const res = await voiceApi.stt(fd, controller.signal)
      if (controller.signal.aborted) return
      const rawTranscript =
        res?.data?.transcript || res?.data?.transcription || browserTranscript || ''
      const cleaned = cleanSearchTranscript(rawTranscript)
      if (cleaned) {
        onChange?.(cleaned)
      } else {
        setErrorMsg('Could not hear clear speech. Please try again.')
      }
    } catch (err) {
      if (isAbortError(err) || controller.signal.aborted) {
        return
      }
      const cleanedFallback = cleanSearchTranscript(browserTranscript)
      if (cleanedFallback) {
        onChange?.(cleanedFallback)
      } else {
        setErrorMsg(formatMicError(err, 'Voice search transcription failed.'))
      }
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
      setIsTranscribing(false)
    }
  }

  const stopRecording = () => {
    if (!wantRecordingRef.current) return
    cancelledRef.current = false
    wantRecordingRef.current = false
    setIsRecording(false)

    if (autoStopTimerRef.current) {
      clearTimeout(autoStopTimerRef.current)
      autoStopTimerRef.current = null
    }
    try {
      speechRecognitionRef.current?.stop?.()
    } catch {
      // ignore
    }
    speechRecognitionRef.current = null

    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    } else {
      cleanupRecordingHandles()
    }
  }

  const cancelRecording = () => {
    cancelledRef.current = true
    wantRecordingRef.current = false
    setIsRecording(false)
    setErrorMsg('')
    chunksRef.current = []
    browserTranscriptRef.current = ''
    recordingStartRef.current = 0

    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
    mediaRecorderRef.current = null
    cleanupRecordingHandles()
  }

  const cancelTranscribing = () => {
    if (abortControllerRef.current) {
      try {
        abortControllerRef.current.abort()
      } catch {
        // ignore
      }
      abortControllerRef.current = null
    }
    setIsTranscribing(false)
    setErrorMsg('')
  }

  const startRecording = async () => {
    if (disabled || isRecording || isTranscribing) return
    setErrorMsg('')
    cancelledRef.current = false
    wantRecordingRef.current = true
    setIsRecording(true)
    chunksRef.current = []
    browserTranscriptRef.current = ''
    recordingStartRef.current = 0

    const isMobile = isMobileOrTouchDevice()
    if (!isMobile) {
      speechRecognitionRef.current = startSpeechRecognitionFallback()
    } else {
      speechRecognitionRef.current = null
    }

    try {
      const stream = await requestMicrophoneStream(isMobile)
      if (!wantRecordingRef.current || cancelledRef.current) {
        stream.getTracks().forEach((t) => t.stop())
        return
      }
      mediaStreamRef.current = stream
      const { recorder, preferredMimeType } = createAudioMediaRecorder(stream)
      mediaRecorderRef.current = recorder

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0 && !cancelledRef.current) {
          chunksRef.current.push(e.data)
        }
      }

      recorder.onerror = (ev) => {
        stream.getTracks().forEach((t) => t.stop())
        if (mediaStreamRef.current === stream) mediaStreamRef.current = null
        if (mediaRecorderRef.current === recorder) mediaRecorderRef.current = null
        wantRecordingRef.current = false
        setIsRecording(false)
        if (autoStopTimerRef.current) {
          clearTimeout(autoStopTimerRef.current)
          autoStopTimerRef.current = null
        }
        if (!cancelledRef.current) {
          setErrorMsg(formatMicError(ev?.error, 'Microphone recording error.'))
        }
      }

      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        if (mediaStreamRef.current === stream) mediaStreamRef.current = null
        if (mediaRecorderRef.current === recorder) mediaRecorderRef.current = null

        if (cancelledRef.current) {
          chunksRef.current = []
          browserTranscriptRef.current = ''
          return
        }

        const durationMs =
          recordingStartRef.current > 0 ? Date.now() - recordingStartRef.current : 0
        const capturedBrowserTranscript = browserTranscriptRef.current.trim()
        const actualMime =
          recorder.mimeType ||
          preferredMimeType ||
          chunksRef.current[0]?.type ||
          'audio/webm'
        const blob = new Blob(chunksRef.current, { type: actualMime })

        if (durationMs < 500 && !capturedBrowserTranscript) {
          setErrorMsg('Speak slightly longer, then tap Stop.')
          return
        }

        if (blob.size > 0) {
          await transcribeAudioBlob(blob, capturedBrowserTranscript)
        } else if (capturedBrowserTranscript) {
          const cleaned = cleanSearchTranscript(capturedBrowserTranscript)
          if (cleaned) onChange?.(cleaned)
        }
      }

      recorder.start()
      recordingStartRef.current = Date.now()
      autoStopTimerRef.current = setTimeout(() => {
        if (wantRecordingRef.current) {
          stopRecording()
        }
      }, MAX_SEARCH_RECORD_SECONDS * 1000)
    } catch (err) {
      if (cancelledRef.current) return
      if (!isMobile && speechRecognitionRef.current) {
        recordingStartRef.current = Date.now()
        return
      }
      wantRecordingRef.current = false
      setIsRecording(false)
      cleanupRecordingHandles()
      setErrorMsg(formatMicError(err, 'Microphone access unavailable.'))
    }
  }

  const rightPadClass = isTranscribing
    ? 'pr-28'
    : isRecording
    ? 'pr-20'
    : value
    ? 'pr-16'
    : 'pr-9'

  return (
    <div className={`min-w-0 ${className || 'w-full'}`}>
      <div className="relative flex items-center w-full">
        <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none shrink-0" />
        <input
          type="text"
          value={value}
          onChange={(e) => {
            if (errorMsg) setErrorMsg('')
            onChange?.(e.target.value)
          }}
          onFocus={onFocus}
          onBlur={onBlur}
          disabled={disabled || isRecording || isTranscribing}
          placeholder={
            isRecording
              ? 'Listening…'
              : isTranscribing
              ? 'Transcribing…'
              : placeholder
          }
          aria-label={ariaLabel || placeholder}
          className={`w-full min-w-0 pl-9 ${rightPadClass} py-2 text-xs sm:text-sm bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500 disabled:opacity-80 ${inputClassName}`}
        />

        <div className="absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center gap-1">
          {isRecording ? (
            <>
              <button
                type="button"
                onClick={stopRecording}
                title="Stop & transcribe"
                aria-label="Stop recording"
                className="w-6 h-6 rounded-full bg-red-600 hover:bg-red-700 text-white flex items-center justify-center animate-pulse shadow-2xs transition-colors"
              >
                <Square className="w-2.5 h-2.5 fill-current" />
              </button>
              <button
                type="button"
                onClick={cancelRecording}
                title="Cancel recording"
                aria-label="Cancel recording"
                className="w-6 h-6 rounded-full bg-gray-100 hover:bg-gray-200 text-gray-700 border border-gray-300 flex items-center justify-center transition-colors"
              >
                <X className="w-3 h-3" />
              </button>
            </>
          ) : isTranscribing ? (
            <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[10px] font-semibold text-emerald-700">
              <Loader2 className="w-3 h-3 animate-spin shrink-0" />
              <span className="truncate max-w-[70px]">Transcribing...</span>
              <button
                type="button"
                onClick={cancelTranscribing}
                title="Cancel transcription"
                aria-label="Cancel transcription"
                className="ml-0.5 w-4 h-4 rounded-full hover:bg-emerald-200/70 text-emerald-800 flex items-center justify-center"
              >
                <X className="w-2.5 h-2.5" />
              </button>
            </div>
          ) : (
            <>
              {Boolean(value) && (
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg('')
                    onChange?.('')
                  }}
                  title="Clear search"
                  aria-label="Clear search"
                  className="w-6 h-6 rounded-full text-gray-400 hover:text-gray-700 hover:bg-gray-200/60 flex items-center justify-center transition-colors"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                type="button"
                onClick={startRecording}
                disabled={disabled}
                title="Speak to search"
                aria-label="Voice search"
                className="w-7 h-7 rounded-full text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 flex items-center justify-center transition-colors disabled:opacity-50"
              >
                <Mic className="w-3.5 h-3.5" />
              </button>
            </>
          )}
        </div>
      </div>
      {errorMsg && (
        <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-red-600 px-1">
          <span className="truncate">{errorMsg}</span>
          <button
            type="button"
            onClick={() => setErrorMsg('')}
            className="text-red-500 hover:text-red-700 font-bold shrink-0"
            aria-label="Dismiss voice search error"
          >
            ×
          </button>
        </div>
      )}
    </div>
  )
}
