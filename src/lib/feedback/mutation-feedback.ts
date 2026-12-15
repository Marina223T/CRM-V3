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

export function extractErrorMessage(err: unknown, fallback = 'Request failed'): string {
  if (!err) return fallback
  if (typeof err === 'string') return err
  if (err instanceof Error && err.message) return err.message
  if (typeof err === 'object' && 'detail' in err && typeof (err as { detail: unknown }).detail === 'string') {
    return (err as { detail: string }).detail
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
    if (changed.some((d) => target.has(d))) {
      handler()
    }
  }
  domainListeners.add(listener)
  return () => {
    domainListeners.delete(listener)
  }
}
