import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase()
  const headers = new Headers(options.headers || {})
  headers.set('Content-Type', 'application/json')

  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken()
    if (csrf) headers.set('X-CSRF-Token', csrf)
  }

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      credentials: 'include',
    })
  } catch (err) {
    const rawMsg = err instanceof Error ? err.message : ''
    if (rawMsg && rawMsg !== 'Failed to fetch') {
      throw new Error(rawMsg)
    }
    throw new Error('Network error: unable to reach the server. Please check your connection and try again.')
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (body?.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
      }
    } catch {
      // ignore
    }
    throw new Error(detail)
  }

  return res.json()
}

export interface ReturnReceiptLineRecord {
  id: string
  return_request_line_id: string
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id?: string | null
  batch_number?: string | null
  expiry_date?: string | null
  received_package_quantity: string
  received_quantity: string
  base_unit: string
  inspection_status: string
  saleable_quantity: string
  quarantine_quantity: string
  damaged_quantity: string
  inspected_by_id?: string | null
  inspected_by_name?: string | null
  inspected_at?: string | null
  inspection_notes?: string | null
  receipt_movement_id?: string | null
  disposition_movement_id?: string | null
  created_at: string
}

export interface ReturnReceiptRecord {
  id: string
  receipt_number: string
  return_request_id: string
  warehouse_id: string
  warehouse_name?: string | null
  received_date: string
  received_by_id: string
  received_by_name?: string | null
  notes?: string | null
  created_at: string
  lines: ReturnReceiptLineRecord[]
}

export interface ReturnRequestLineRecord {
  id: string
  invoice_line_id: string
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id?: string | null
  original_batch_number?: string | null
  requested_package_quantity: string
  requested_quantity: string
  base_unit: string
  unit_price: string
  received_quantity: string
  saleable_quantity: string
  quarantine_quantity: string
  damaged_quantity: string
  credited_quantity: string
  reason?: string | null
}

export interface ReturnRequestRecord {
  id: string
  return_number: string
  invoice_id: string | null
  invoice_number?: string | null
  distributor_id?: string | null
  distributor_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  customer_type?: 'distributor' | 'hco' | string | null
  customer_id?: string | null
  customer_name?: string | null
  receiving_warehouse_id?: string | null
  receiving_warehouse_name?: string | null
  credit_note_id?: string | null
  credit_note_number?: string | null
  status: string
  request_status: string
  receiving_status: string
  inspection_status: string
  financial_status: string
  reason: string
  notes?: string | null
  rejection_reason?: string | null
  requested_by_id: string
  requested_by_name?: string | null
  approved_by_id?: string | null
  approved_by_name?: string | null
  approved_at?: string | null
  created_at: string
  updated_at: string
  lines: ReturnRequestLineRecord[]
  receipts: ReturnReceiptRecord[]
}

export interface ReturnSummaryRecord {
  total_count: number
  open_count: number
  expired_returns_count: number
}

export interface EligibleReturnCustomer {
  customer_type: 'distributor' | 'hco'
  customer_id: string
  customer_name: string
  has_eligible_sales: boolean
}

export interface EligibleReturnBatch {
  batch_id?: string | null
  batch_number: string
  expiry_date?: string | null
  remaining_package_quantity: string | number
  remaining_quantity: string | number
}

export interface EligibleReturnProduct {
  product_id: string
  product_name: string
  product_code?: string | null
  base_unit: string
  remaining_package_quantity: string | number
  remaining_quantity: string | number
  unit_price: string | number
  batches: EligibleReturnBatch[]
}

export const returnApi = {
  listReturns: (params: Record<string, any> = {}) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') sp.set(k, String(v))
    })
    const qs = sp.toString()
    return request<{
      items: ReturnRequestRecord[]
      total: number
      page: number
      page_size: number
      total_pages: number
    }>(`/returns${qs ? `?${qs}` : ''}`)
  },

  getReturn: (id: string) => request<ReturnRequestRecord>(`/returns/${id}`),

  createReturn: (payload: {
    invoice_id?: string
    customer_type?: 'distributor' | 'hco'
    customer_id?: string
    receiving_warehouse_id?: string
    reason: string
    notes?: string
    idempotency_key?: string
    lines: Array<{
      invoice_line_id?: string
      product_id?: string
      batch_id?: string
      batch_number?: string
      requested_package_quantity: number
      reason?: string
    }>
  }) =>
    request<ReturnRequestRecord>('/returns', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  receiveGoods: (
    returnId: string,
    payload: {
      warehouse_id: string
      received_date?: string
      notes?: string
      idempotency_key?: string
      lines: Array<{
        return_request_line_id: string
        received_package_quantity: number
        batch_id?: string
        batch_number?: string
        expiry_date?: string
        notes?: string
      }>
    }
  ) =>
    request<ReturnRequestRecord>(`/returns/${returnId}/receive`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  inspectGoods: (
    returnId: string,
    payload: {
      lines: Array<{
        receipt_line_id: string
        saleable_quantity: number
        damaged_quantity: number
        inspection_notes?: string
      }>
    }
  ) =>
    request<ReturnRequestRecord>(`/returns/${returnId}/inspect`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  approveCredit: (
    returnId: string,
    payload: { issue_date?: string; notes?: string; idempotency_key?: string } = {}
  ) =>
    request<ReturnRequestRecord>(`/returns/${returnId}/approve-credit`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  rejectReturn: (returnId: string, rejection_reason: string) =>
    request<ReturnRequestRecord>(`/returns/${returnId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason }),
    }),

  getExpiredReturnsCount: () =>
    request<{ expired_returns_count: number }>('/returns/expired-count'),

  getSummary: () =>
    request<ReturnSummaryRecord>('/returns/summary'),

  getEligibleCustomers: () =>
    request<{ items: EligibleReturnCustomer[] }>('/returns/eligible-customers'),

  getEligibleProducts: (customerType: 'distributor' | 'hco', customerId: string) =>
    request<{ items: EligibleReturnProduct[] }>(
      `/returns/eligible-products?customer_type=${encodeURIComponent(customerType)}&customer_id=${encodeURIComponent(customerId)}`
    ),
}
