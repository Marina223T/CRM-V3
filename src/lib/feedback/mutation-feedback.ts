export type DataDomain =
  | 'visit-plans'
  | 'budgets'
  | 'clients'
  | 'products'
  | 'users'
  | 'warehouses'
  | 'invoices'
  | 'sell-in'
  | 'sell-out'
  | 'cash-in'
  | 'targets'
  | 'visits'
  | 'stock'
  | 'territories'
  | 'reports'
  | 'dashboard'
  | 'regions'
  | 'notifications'
  | 'daily-reports'
  | 'returns'
  | 'samples'

export interface FeedbackToastItem {
  id: string
  kind: 'success' | 'error'
  message: string
}

type ToastListener = (toast: FeedbackToastItem) => void
type DomainListener = (domains: DataDomain[]) => void

const toastListeners = new Set<ToastListener>()
const domainListeners = new Set<DomainListener>()

export function subscribeToasts(listener: ToastListener): () => void {
  toastListeners.add(listener)
  return () => {
    toastListeners.delete(listener)
  }
}

let lastToastKey = ''
let lastToastAt = 0

function emitToast(kind: 'success' | 'error', message: string): void {
  const now = Date.now()
  const key = `${kind}:${message}`
  if (key === lastToastKey && now - lastToastAt < 600) return
  lastToastKey = key
  lastToastAt = now
  const item: FeedbackToastItem = {
    id: `${now}-${Math.random().toString(36).slice(2, 7)}`,
    kind,
    message,
  }
  toastListeners.forEach((fn) => fn(item))
}

export function showSuccessToast(message: string): void {
  emitToast('success', message)
}

export function createSubmissionKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export function formatValidationDetail(
  detail: unknown,
  fallback = 'Please check the entered fields and try again.',
): string {
  if (typeof detail === 'string' && detail.trim()) {
    const trimmed = detail.trim()
    if (trimmed.startsWith('[')) {
      try {
        const parsed = JSON.parse(trimmed)
        if (Array.isArray(parsed)) {
          return formatValidationDetail(parsed, fallback)
        }
      } catch {
        // Not valid JSON; return as plain text
      }
    }
    return trimmed
  }
  if (Array.isArray(detail) && detail.length > 0) {
    console.error('API validation error:', detail)
    const hasInternalIdempotency = detail.some(
      (item) =>
        item &&
        typeof item === 'object' &&
        Array.isArray((item as { loc?: unknown }).loc) &&
        (item as { loc: unknown[] }).loc.includes('idempotency_key'),
    )
    if (hasInternalIdempotency) {
      return 'Unable to submit the request right now. Please reopen the form and try again.'
    }
    const msgs = detail
      .map((item) => {
        if (!item || typeof item !== 'object') return ''
        const raw = typeof (item as { msg?: unknown }).msg === 'string' ? (item as { msg: string }).msg : ''
        return raw.replace(/^Value error,\s*/i, '').trim()
      })
      .filter(Boolean)
    return msgs.length > 0 ? msgs.join('; ') : fallback
  }
  if (detail && typeof detail === 'object') {
    console.error('API error detail:', detail)
    const msg = (detail as { message?: unknown; detail?: unknown }).message ?? (detail as { detail?: unknown }).detail
    if (typeof msg === 'string' && msg.trim()) return msg.trim()
  }
  return fallback
}

export function extractErrorMessage(err: unknown, fallback = 'Request failed'): string {
  if (!err) return fallback
  if (typeof err === 'string') return formatValidationDetail(err, fallback)
  if (err instanceof Error && err.message) return formatValidationDetail(err.message, fallback)
  if (typeof err === 'object' && 'detail' in err) {
    return formatValidationDetail((err as { detail: unknown }).detail, fallback)
  }
  return fallback
}

export function showErrorToast(err: unknown, fallback = 'Request failed'): string {
  const msg = extractErrorMessage(err, fallback)
  emitToast('error', msg)
  return msg
}

export function emitDataChanged(...domains: DataDomain[]): void {
  if (domains.length === 0) return
  domainListeners.forEach((fn) => fn(domains))
}

export function onDataChanged(domains: DataDomain[], handler: () => void): () => void {
  const target = new Set(domains)
  const listener: DomainListener = (changed) => {
    if (changed.includes('*' as DataDomain) || changed.some((d) => target.has(d))) {
      handler()
    }
  }
  domainListeners.add(listener)
  return () => {
    domainListeners.delete(listener)
  }
}
