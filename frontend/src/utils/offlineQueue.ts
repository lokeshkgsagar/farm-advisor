/**
 * Offline-First IndexedDB Sync Queue for rural low-connectivity mutations.
 *
 * Uses native IndexedDB (zero external dependencies) with idempotency keys
 * (`X-Idempotency-Key` header + `client_mutation_id` in JSON body) so replays
 * are strictly deduplicated by the Sprint 3A backend.
 */

const DB_NAME = 'farm_advisor_offline_db'
const DB_VERSION = 1
const STORE_NAME = 'mutation_queue'
const QUEUE_EVENT = 'farmAdvisor:offlineQueueChanged'
const AUTH_TOKEN_STORAGE_KEY = 'farmAdvisor_auth_token'

export type OfflineMutationType = 'amcs_pour' | 'finance_entry'
export type OfflineMutationStatus = 'pending' | 'syncing' | 'failed'

export interface OfflineMutation {
  id: string
  client_mutation_id: string
  type: OfflineMutationType
  endpoint: string
  payload: Record<string, unknown>
  created_at: string
  status: OfflineMutationStatus
  retries: number
  last_error?: string
}

export interface EnqueueMutationInput {
  type: OfflineMutationType
  endpoint: string
  payload: Record<string, unknown>
  client_mutation_id?: string
}

export interface FlushResult {
  synced: number
  failed: number
  remaining: number
  syncedTypes: OfflineMutationType[]
}

let dbPromise: Promise<IDBDatabase> | null = null
let activeFlushPromise: Promise<FlushResult> | null = null
let onlineListenerBound = false

function getApiBaseUrl(): string {
  const raw =
    (typeof import.meta !== 'undefined' &&
      (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL) ||
    'http://127.0.0.1:8000'
  return String(raw).replace(/\/+$/, '')
}

function resolveEndpointUrl(endpoint: string): string {
  if (/^https?:\/\//i.test(endpoint)) {
    return endpoint
  }
  const base = getApiBaseUrl()
  const path = endpoint.startsWith('/') ? endpoint : `/${endpoint}`
  if (base.endsWith('/api') && path.startsWith('/api/')) {
    return `${base.slice(0, -4)}${path}`
  }
  return `${base}${path}`
}

export function generateClientMutationId(prefix = 'mut'): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`
  }
  const rand = Math.random().toString(36).slice(2, 10)
  return `${prefix}-${Date.now().toString(36)}-${rand}`
}

export function isNetworkError(err: unknown): boolean {
  if (typeof navigator !== 'undefined' && !navigator.onLine) {
    return true
  }
  if (!err || typeof err !== 'object') {
    return false
  }
  const e = err as {
    code?: string
    message?: string
    response?: unknown
    name?: string
  }
  // Axios error without HTTP response indicates network/offline/timeout failure
  if ('response' in e && e.response === undefined) {
    return true
  }
  if (e.code === 'ERR_NETWORK' || e.code === 'ECONNABORTED') {
    return true
  }
  const msg = String(e.message || '').toLowerCase()
  if (
    e.name === 'TypeError' &&
    (msg.includes('failed to fetch') ||
      msg.includes('networkerror') ||
      msg.includes('load failed') ||
      msg.includes('network request failed'))
  ) {
    return true
  }
  return msg.includes('network error') || msg.includes('failed to fetch')
}

function isIndexedDBAvailable(): boolean {
  return typeof window !== 'undefined' && typeof window.indexedDB !== 'undefined'
}

function openDB(): Promise<IDBDatabase> {
  if (!isIndexedDBAvailable()) {
    return Promise.reject(new Error('IndexedDB is unavailable in this environment'))
  }
  if (dbPromise) {
    return dbPromise
  }
  dbPromise = new Promise<IDBDatabase>((resolve, reject) => {
    const request = window.indexedDB.open(DB_NAME, DB_VERSION)

    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        const store = db.createObjectStore(STORE_NAME, { keyPath: 'id' })
        store.createIndex('status', 'status', { unique: false })
        store.createIndex('created_at', 'created_at', { unique: false })
        store.createIndex('client_mutation_id', 'client_mutation_id', { unique: true })
      }
    }

    request.onsuccess = () => {
      const db = request.result
      db.onversionchange = () => {
        db.close()
        dbPromise = null
      }
      resolve(db)
    }

    request.onerror = () => {
      dbPromise = null
      reject(request.error || new Error('Failed to open IndexedDB'))
    }
  })
  return dbPromise
}

function emitQueueChanged(detail?: { pendingCount?: number; syncedTypes?: OfflineMutationType[] }): void {
  if (typeof window === 'undefined') return
  try {
    window.dispatchEvent(new CustomEvent(QUEUE_EVENT, { detail: detail || {} }))
  } catch {
    // Ignore event dispatch errors
  }
}

export async function listMutations(): Promise<OfflineMutation[]> {
  if (!isIndexedDBAvailable()) return []
  try {
    const db = await openDB()
    return await new Promise<OfflineMutation[]>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, 'readonly')
      const store = tx.objectStore(STORE_NAME)
      const req = store.getAll()
      req.onsuccess = () => {
        const items = (Array.isArray(req.result) ? req.result : []) as OfflineMutation[]
        items.sort((a, b) => a.created_at.localeCompare(b.created_at))
        resolve(items)
      }
      req.onerror = () => reject(req.error)
    })
  } catch {
    return []
  }
}

export async function getPendingCount(): Promise<number> {
  const items = await listMutations()
  return items.length
}

export async function enqueueMutation(input: EnqueueMutationInput): Promise<OfflineMutation> {
  const clientMutationId = input.client_mutation_id || generateClientMutationId(input.type)
  const record: OfflineMutation = {
    id: clientMutationId,
    client_mutation_id: clientMutationId,
    type: input.type,
    endpoint: input.endpoint,
    payload: {
      ...input.payload,
      client_mutation_id: clientMutationId,
    },
    created_at: new Date().toISOString(),
    status: 'pending',
    retries: 0,
  }

  const db = await openDB()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)
    const req = store.put(record)
    req.onsuccess = () => resolve()
    req.onerror = () => reject(req.error)
  })

  const pendingCount = await getPendingCount()
  emitQueueChanged({ pendingCount })
  return record
}

export async function updateMutation(
  id: string,
  patch: Partial<Pick<OfflineMutation, 'status' | 'retries' | 'last_error'>>
): Promise<void> {
  const db = await openDB()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)
    const getReq = store.get(id)
    getReq.onsuccess = () => {
      const existing = getReq.result as OfflineMutation | undefined
      if (!existing) {
        resolve()
        return
      }
      const updated: OfflineMutation = { ...existing, ...patch }
      const putReq = store.put(updated)
      putReq.onsuccess = () => resolve()
      putReq.onerror = () => reject(putReq.error)
    }
    getReq.onerror = () => reject(getReq.error)
  })
}

export async function removeMutation(id: string): Promise<void> {
  const db = await openDB()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)
    const req = store.delete(id)
    req.onsuccess = () => resolve()
    req.onerror = () => reject(req.error)
  })
}

export async function flushOfflineQueue(): Promise<FlushResult> {
  if (activeFlushPromise) {
    return activeFlushPromise
  }

  activeFlushPromise = (async (): Promise<FlushResult> => {
    if (!isIndexedDBAvailable()) {
      return { synced: 0, failed: 0, remaining: 0, syncedTypes: [] }
    }
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      const remaining = await getPendingCount()
      return { synced: 0, failed: 0, remaining, syncedTypes: [] }
    }

    const items = await listMutations()
    if (items.length === 0) {
      return { synced: 0, failed: 0, remaining: 0, syncedTypes: [] }
    }

    let synced = 0
    let failed = 0
    const syncedTypeSet = new Set<OfflineMutationType>()
    const token =
      typeof window !== 'undefined' ? window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) : null

    for (const item of items) {
      if (typeof navigator !== 'undefined' && !navigator.onLine) {
        break
      }
      await updateMutation(item.id, { status: 'syncing' })
      emitQueueChanged()

      try {
        const headers: Record<string, string> = {
          'Content-Type': 'application/json',
          'X-Idempotency-Key': item.client_mutation_id,
        }
        if (token) {
          headers.Authorization = `Bearer ${token}`
        }

        const body = JSON.stringify({
          ...item.payload,
          client_mutation_id: item.client_mutation_id,
        })

        const response = await fetch(resolveEndpointUrl(item.endpoint), {
          method: 'POST',
          headers,
          body,
        })

        if (response.ok) {
          await removeMutation(item.id)
          synced += 1
          syncedTypeSet.add(item.type)
        } else {
          let errText = `HTTP ${response.status}`
          try {
            const errJson = (await response.json()) as { detail?: string }
            if (errJson?.detail) errText = String(errJson.detail)
          } catch {
            // ignore non-json error body
          }
          await updateMutation(item.id, {
            status: 'failed',
            retries: (item.retries || 0) + 1,
            last_error: errText,
          })
          failed += 1
        }
      } catch (err) {
        await updateMutation(item.id, {
          status: isNetworkError(err) ? 'pending' : 'failed',
          retries: (item.retries || 0) + 1,
          last_error: err instanceof Error ? err.message : 'Network error',
        })
        failed += 1
        if (isNetworkError(err)) {
          // Stop flushing if connectivity dropped mid-batch
          break
        }
      }
    }

    const remaining = await getPendingCount()
    const syncedTypes = Array.from(syncedTypeSet)
    emitQueueChanged({ pendingCount: remaining, syncedTypes })
    return { synced, failed, remaining, syncedTypes }
  })().finally(() => {
    activeFlushPromise = null
  })

  return activeFlushPromise
}

export function subscribeOfflineQueue(
  listener: (info: { pendingCount: number; syncedTypes?: OfflineMutationType[] }) => void
): () => void {
  if (typeof window === 'undefined') {
    return () => {}
  }

  let active = true
  const notify = async (syncedTypes?: OfflineMutationType[]) => {
    const pendingCount = await getPendingCount()
    if (active) {
      listener({ pendingCount, syncedTypes })
    }
  }

  const handleQueueEvent = (event: Event) => {
    const detail = (event as CustomEvent<{ pendingCount?: number; syncedTypes?: OfflineMutationType[] }>).detail
    if (typeof detail?.pendingCount === 'number') {
      if (active) {
        listener({ pendingCount: detail.pendingCount, syncedTypes: detail.syncedTypes })
      }
    } else {
      void notify(detail?.syncedTypes)
    }
  }

  const handleOnline = () => {
    void flushOfflineQueue()
  }

  if (!onlineListenerBound) {
    onlineListenerBound = true
    window.addEventListener('online', () => {
      void flushOfflineQueue()
    })
  }

  window.addEventListener(QUEUE_EVENT, handleQueueEvent)
  window.addEventListener('online', handleOnline)
  void notify()

  return () => {
    active = false
    window.removeEventListener(QUEUE_EVENT, handleQueueEvent)
    window.removeEventListener('online', handleOnline)
  }
}
