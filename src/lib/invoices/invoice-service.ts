import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

export interface InvoiceLineItem {
  id: string
  order_line_id?: string | null
  product_id?: string | null
  product_name?: string | null
  product_code?: string | null
  packaging_id?: string | null
  package_type?: string | null
  invoiced_package_quantity: string
  invoiced_quantity: string
  base_unit: string
  unit_price: string
  line_subtotal: string
  line_discount: string
  discount_value?: string | null
  discount_type?: 'percentage' | 'fixed' | 'none' | string | null
  tax_amount: string
  line_total: string
  batch_number?: string | null
  expiry_date?: string | null
  location?: string | null
  credited_quantity: string
  credited_amount: string
  remaining_creditable_quantity: string
  remaining_creditable_amount: string
  created_at: string
}

export interface InvoiceRecord {
  id: string
  invoice_number: string
  supplier_invoice_number?: string | null
  order_number?: string | null
  supplier_id?: string
  supplier_name?: string
  supply_date?: string | null
  employee_id?: string | null
  employee_name?: string | null
  whatsapp?: string | null
  distributor_id: string
  distributor_name?: string | null
  distributor_name_ar?: string | null
  hco_id?: string | null
  hco_name?: string | null
  distributor_warehouse_id?: string | null
  warehouse_name?: string | null
  source_warehouse_id?: string | null
  source_warehouse_name?: string | null
  customer_name?: string | null
  previous_account_balance?: string | null
  current_account_balance?: string | null
  source_ocr_document_id?: string | null
  order_id?: string | null
  order_code?: string | null
  issue_date: string
  due_date?: string | null
  effective_due_date?: string | null
  currency: string
  status: string
  subtotal: string
  discount_amount: string
  taxable_amount: string
  tax_amount: string
  total_amount: string
  credited_amount: string
  remaining_receivable: string
  created_by_id: string
  created_by_name?: string
  issued_by_id?: string
  issued_by_name?: string
  issued_at?: string
  voided_by_id?: string
  voided_by_name?: string
  voided_at?: string
  void_reason?: string
  notes?: string
  idempotency_key?: string
  created_at: string
  updated_at: string
  lines: InvoiceLineItem[]
}

export interface UninvoicedDeliveryItem {
  dispatch_line_id: string
  dispatch_code: string
  dispatch_date: string
  order_id: string
  order_code: string
  order_line_id: string
  distributor_id: string
  distributor_name: string
  product_id: string
  product_name: string
  product_code: string
  packaging_id?: string
  package_type?: string
  delivered_quantity: string
  already_invoiced_quantity: string
  remaining_invoicable_quantity: string
  base_unit: string
  agreed_unit_price: string
}

export interface InvoiceSummaryKPIs {
  total_invoices_count: number
  draft_invoices_count: number
  issued_invoices_count: number
  partially_credited_count: number
  fully_credited_count: number
  voided_invoices_count: number
  total_invoiced_value_egp: string
  total_credited_value_egp: string
  net_receivable_egp: string
  overdue_receivable_egp: string
}

export interface DistributorReceivableSummary {
  distributor_id: string
  distributor_name: string
  distributor_code: string
  total_invoiced_egp: string
  total_credited_egp: string
  net_receivable_egp: string
  total_invoices_count: number
  outstanding_invoices_count: number
  overdue_invoices_count: number
  current_bucket_egp: string
  bucket_31_60_egp: string
  bucket_61_90_egp: string
  bucket_over_90_egp: string
}

export interface InvoiceAgingSummary {
  total_receivable_egp: string
  total_outstanding_invoices: number
  total_overdue_invoices: number
  aging_current_egp: string
  aging_31_60_egp: string
  aging_61_90_egp: string
  aging_over_90_egp: string
  distributors: DistributorReceivableSummary[]
}

export interface CreditNoteLineRecord {
  id: string
  invoice_line_id: string
  product_id: string
  product_name?: string | null
  product_code?: string | null
  credited_package_quantity: string
  credited_quantity: string
  base_unit: string
  unit_price: string
  line_subtotal: string
  tax_amount: string
  line_total: string
  reason?: string | null
  created_at: string
}

export interface CreditNoteRecord {
  id: string
  credit_note_number: string
  invoice_id: string
  invoice_number?: string | null
  distributor_id?: string | null
  distributor_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  customer_name?: string | null
  customer_type?: string | null
  issue_date: string
  currency: string
  status: string
  subtotal: string
  tax_amount: string
  total_amount: string
  reason: string
  notes?: string | null
  rejection_reason?: string | null
  created_by_id: string
  created_by_name?: string | null
  approved_by_id?: string | null
  approved_by_name?: string | null
  approved_at?: string | null
  idempotency_key?: string | null
  created_at: string
  updated_at: string
  lines: CreditNoteLineRecord[]
}

export interface CreditNoteListResponse {
  items: CreditNoteRecord[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface CreditNoteCreatePayload {
  invoice_id: string
  issue_date?: string
  reason: string
  notes?: string
  idempotency_key?: string
  lines: Array<{
    invoice_line_id: string
    credited_package_quantity: number
    reason?: string
  }>
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase()
  const headers = new Headers(options.headers || {})
  headers.set('Content-Type', 'application/json')

  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken()
    if (csrf) {
      headers.set('X-CSRF-Token', csrf)
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (!res.ok) {
    let detail = `Request failed: ${res.status}`
    try {
      const body = await res.json()
      if (body.detail) detail = body.detail
    } catch {}
    throw new Error(detail)
  }

  return res.json()
}

export const invoiceApi = {
  getInvoices: (params: Record<string, any> = {}) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v))
      }
    })
    const qs = sp.toString()
    return request<{ items: InvoiceRecord[]; total: number; page: number; total_pages: number }>(
      `/invoices${qs ? `?${qs}` : ''}`
    )
  },

  getInvoice: (id: string) => request<InvoiceRecord>(`/invoices/${id}`),

  getUninvoicedDeliveries: (orderId?: string, distributorId?: string) => {
    const sp = new URLSearchParams()
    if (orderId) sp.set('order_id', orderId)
    if (distributorId) sp.set('distributor_id', distributorId)
    const qs = sp.toString()
    return request<UninvoicedDeliveryItem[]>(`/invoices/uninvoiced-deliveries${qs ? `?${qs}` : ''}`)
  },

  createDraft: (payload: {
    order_id: string
    issue_date?: string
    due_date?: string
    notes?: string
    lines: Array<{
      order_line_id: string
      invoiced_package_quantity: number
      line_discount?: number
      tax_rate?: number
    }>
  }) =>
    request<InvoiceRecord>('/invoices', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateDraft: (
    id: string,
    payload: Partial<{
      invoice_number: string
      supplier_invoice_number: string
      order_number: string
      supply_date: string
      employee_id: string | null
      employee_name: string | null
      whatsapp: string | null
      customer_name: string | null
      previous_account_balance: number | string | null
      current_account_balance: number | string | null
      notes: string | null
      source_warehouse_id: string | null
    }>
  ) =>
    request<InvoiceRecord>(`/invoices/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  issueInvoice: (id: string, source_warehouse_id?: string | null) =>
    request<InvoiceRecord>(`/invoices/${id}/issue`, {
      method: 'POST',
      ...(source_warehouse_id ? { body: JSON.stringify({ source_warehouse_id }) } : {}),
    }),

  voidInvoice: (id: string, reason: string) =>
    request<InvoiceRecord>(`/invoices/${id}/void`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  deleteInvoice: (id: string, reason?: string) => {
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : ''
    return request<{ status: string; id: string; invoice_number: string; message: string }>(
      `/invoices/${id}${qs}`,
      { method: 'DELETE' }
    )
  },

  getCreditNotes: (params: Record<string, any> = {}) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v))
      }
    })
    const qs = sp.toString()
    return request<CreditNoteListResponse>(`/invoices/credit-notes${qs ? `?${qs}` : ''}`)
  },

  getCreditNotesSummary: () =>
    request<{
      total_count: number
      pending_count: number
      approved_count: number
      rejected_count: number
      voided_count: number
      total_credited_amount: string | number
    }>('/invoices/credit-notes/summary'),

  getCreditNote: (id: string) => request<CreditNoteRecord>(`/invoices/credit-notes/${id}`),

  createCreditNote: (payload: CreditNoteCreatePayload) =>
    request<CreditNoteRecord>('/invoices/credit-notes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  approveCreditNote: (id: string) =>
    request<CreditNoteRecord>(`/invoices/credit-notes/${id}/approve`, {
      method: 'POST',
    }),

  rejectCreditNote: (id: string, rejection_reason: string) =>
    request<CreditNoteRecord>(`/invoices/credit-notes/${id}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason }),
    }),

  getSummaryKPIs: (startDate?: string, endDate?: string) => {
    const sp = new URLSearchParams()
    if (startDate) sp.set('start_date', startDate)
    if (endDate) sp.set('end_date', endDate)
    const qs = sp.toString()
    return request<InvoiceSummaryKPIs>(`/invoices/analytics/summary${qs ? `?${qs}` : ''}`)
  },

  getReceivablesAging: () =>
    request<InvoiceAgingSummary>('/invoices/analytics/receivables'),

  downloadConfirmedExport: async (): Promise<{ count: number }> => {
    const csrf = getCsrfToken()
    const headers: Record<string, string> = {}
    if (csrf) headers['X-CSRF-Token'] = csrf

    const res = await fetch(`${API_BASE}/invoices/export`, {
      credentials: 'include',
      headers,
    })

    if (!res.ok) {
      let detail = ''
      try {
        const err = await res.json()
        if (err && typeof err.detail === 'string') {
          detail = err.detail
        }
      } catch {
        // Ignore JSON parse errors
      }
      const message =
        res.status === 403
          ? "You don't have permission to export data."
          : detail || `Export failed with HTTP ${res.status}`
      const error = new Error(message) as Error & { status?: number }
      error.status = res.status
      throw error
    }

    const exportedCount = Number(res.headers.get('X-Exported-Count') || '0')
    const blob = await res.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `Navigen_Confirmed_Invoices_${new Date().toISOString().slice(0, 10)}.xlsx`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    window.URL.revokeObjectURL(url)
    return { count: exportedCount }
  },
}
