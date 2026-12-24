import { emitDataChanged, showErrorToast, type DataDomain } from '@/lib/feedback/mutation-feedback'

const MUTATION_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export function inferDomainsFromUrl(url: string): DataDomain[] {
  const path = url.toLowerCase()
  if (path.includes('/auth/')) return []
  if (path.includes('/notifications')) return ['notifications']
  if (path.includes('/daily-reports')) return ['daily-reports', 'visits', 'reports', 'dashboard']
  if (path.includes('/returns')) return ['returns', 'invoices', 'stock', 'cash-in', 'reports', 'dashboard']
  if (path.includes('/samples')) return ['samples', 'stock', 'visits', 'reports', 'dashboard']
  if (path.includes('/inventory')) return ['stock', 'warehouses', 'products', 'reports', 'dashboard']
  if (path.includes('/warehouses')) return ['warehouses', 'stock', 'dashboard']
  if (path.includes('/invoices') || path.includes('/credit-notes')) {
    return ['invoices', 'sell-in', 'stock', 'cash-in', 'targets', 'reports', 'dashboard']
  }
  if (path.includes('/sell-in')) return ['sell-in', 'invoices', 'stock', 'reports', 'dashboard']
  if (path.includes('/sell-out')) return ['sell-out', 'reports', 'dashboard']
  if (path.includes('/cash-in')) return ['cash-in', 'invoices', 'reports', 'dashboard']
  if (path.includes('/targets')) return ['targets', 'reports', 'dashboard']
  if (path.includes('/products')) return ['products', 'stock', 'invoices', 'dashboard']
  if (path.includes('/crm/territories')) return ['territories', 'clients', 'dashboard']
  if (path.includes('/crm/regions')) return ['regions', 'clients']
  if (path.includes('/crm/')) return ['clients', 'visits', 'visit-plans', 'dashboard']
  if (path.includes('/admin/users') || path.includes('/admin/registrations')) return ['users', 'dashboard']
  if (path.includes('/visit-plans')) return ['visit-plans', 'visits', 'reports', 'dashboard']
  if (path.includes('/visits')) return ['visits', 'visit-plans', 'reports', 'dashboard']
  if (path.includes('/budgets')) return ['budgets', 'dashboard']
  if (path.includes('/ocr')) return ['invoices', 'stock', 'dashboard']
  return ['dashboard']
}

function extractApiError(body: unknown, fallback: string): string {
  if (!body || typeof body !== 'object') return fallback
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d: { msg?: string }) => d?.msg || '').filter(Boolean).join('; ') || fallback
  }
  if (detail && typeof detail === 'object' && 'message' in detail && typeof (detail as { message: unknown }).message === 'string') {
    return (detail as { message: string }).message
  }
  if ('message' in body && typeof (body as { message: unknown }).message === 'string') {
    return (body as { message: string }).message
  }
  return fallback
}

let installed = false

/**
 * Installs a lightweight global fetch wrapper once so EVERY successful non-GET
 * API mutation (POST/PUT/PATCH/DELETE) automatically emits `emitDataChanged(...)`
 * for all related resource domains, and every failed mutation surfaces a
 * visible error toast with the API message.
 */
export function installGlobalFetchMutationNotifier(): void {
  if (installed || typeof window === 'undefined') return
  installed = true

  const origFetch = window.fetch.bind(window)
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
    const method = (init?.method || (input instanceof Request ? input.method : 'GET')).toUpperCase()
    const isApiCall = url.includes('/api/v1/')
    const isMutation = isApiCall && MUTATION_METHODS.has(method)

    try {
      const res = await origFetch(input, init)
      if (isMutation) {
        if (res.ok) {
          const domains = inferDomainsFromUrl(url)
          if (domains.length > 0) {
            emitDataChanged(...domains)
          }
        } else {
          // Clone response so callers can still read res.json() without stream errors
          const cloned = res.clone()
          void cloned
            .json()
            .then((errBody) => {
              const msg = extractApiError(errBody, `Request failed (${res.status})`)
              showErrorToast(msg)
            })
            .catch(() => {
              showErrorToast(`Request failed (${res.status})`)
            })
        }
      }
      return res
    } catch (err) {
      if (isMutation) {
        showErrorToast(err, 'Network request failed')
      }
      throw err
    }
  }
}
