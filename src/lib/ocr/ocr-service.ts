/**
 * Phase 2K — Production OCR Integration API Client
 * Real database records only. Zero mock data.
 */

import { API_BASE as ROOT_API_BASE } from '@/lib/api/base-url'

const API_BASE = ROOT_API_BASE + '/ocr'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function csrfFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const token = getCsrfToken()
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string>),
  }
  if (token) headers['X-CSRF-Token'] = token
  const credentials = init.credentials ?? 'include'
  return fetch(url, { ...init, headers, credentials })
}

export interface InvoiceDocumentLineRecord {
  id: string
  line_number: number
  description: string | null
  product_name?: string | null
  product_code: string | null
  matched_product_id: string | null
  matched_product_name: string | null
  match_confidence: number | null
  batch_number: string | null
  expiry_date: string | null
  location?: string | null
  quantity: number | null
  unit_of_measure: string | null
  unit_price: number | null
  discount: number | null
  discount_value?: number | null
  discount_type?: 'percentage' | 'fixed' | 'none' | string | null
  discount_percent?: number | null
  tax_rate: number | null
  tax_amount: number | null
  line_subtotal: number | null
  line_total: number | null
  line_confidence: number | null
  extra_fields?: Record<string, any>
  field_sources?: Record<string, 'read' | 'derived' | 'inferred' | string>
  is_manually_corrected: boolean
}

export interface OCRJobRecord {
  id: string
  job_status: string
  ocr_engine: string
  attempt_number: number
  error_message: string | null
  execution_time_ms: number | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface InvoiceReviewLogRecord {
  id: string
  action: string
  field_name: string | null
  previous_value: string | null
  new_value: string | null
  notes: string | null
  actor_id: string
  actor_name: string | null
  created_at: string
}

export type ApprovalValidationCategory =
  | 'customer_account'
  | 'inventory_availability'
  | 'financial_reconciliation'
  | 'document_extraction'

export interface ApprovalValidationBlocker {
  code: string
  category?: ApprovalValidationCategory
  severity?: 'error' | 'warning'
  requirement: string
  field: string
  line_number?: number | null
  reason: string
  mandatory: boolean
  blocking?: boolean
  resolution: string
  product_name?: string
  required_qty?: number
  available_qty?: number | null
  eligible_batches_count?: number
}

export interface BackendLineFinancialCalc {
  line_number: number | null
  gross: number | null
  discount_type: string | null
  discount_value: number | null
  discount_amount: number | null
  discount_ambiguous: boolean
  expected_net: number | null
  tax_amount: number | null
  expected_total: number | null
  extracted_total: number | null
  difference: number | null
}

export interface BackendFinancialSummary {
  sum_gross: number | null
  sum_line_discounts: number | null
  sum_expected_net: number | null
  sum_line_tax: number | null
  sum_extracted_lines: number | null
  header_discount: number | null
  total_discount: number | null
  header_tax: number | null
  effective_tax: number | null
  vat_inclusive_lines: boolean
  extracted_subtotal: number | null
  extracted_total: number | null
  expected_grand_from_lines: number | null
  line_calculations: BackendLineFinancialCalc[]
}

export interface ApprovalValidationResult {
  can_approve: boolean
  blockers: ApprovalValidationBlocker[]
  warnings: ApprovalValidationBlocker[]
  financial_summary?: BackendFinancialSummary | null
}

export interface RankedCustomerCandidate {
  id: string
  kind: 'distributor' | 'distributor_warehouse' | 'hco'
  exact_name: string
  name: string
  name_ar?: string | null
  distributor_id?: string | null
  distributor_name?: string | null
  warehouse_id?: string | null
  warehouse_name?: string | null
  hco_type?: string | null
  score: number
  explanation: string
}

export interface RankedProductCandidate {
  product_id: string
  code?: string | null
  name: string
  name_ar?: string | null
  dosage_form?: string | null
  strength?: string | null
  standard_pack?: string | null
  score: number
  exact_code_match?: boolean
  strength_conflict?: boolean
  package_size_conflict?: boolean
  dosage_form_conflict?: boolean
  explanation: string
}

export interface InvoiceDocumentRecord {
  id: string
  document_number: string
  original_filename: string
  file_size_bytes: number
  mime_type: string
  page_count: number
  source: 'website' | string
  status: 'uploaded' | 'queued' | 'processing' | 'extracted' | 'needs_review' | 'approved' | 'rejected' | 'failed' | string
  direction?: 'sale' | 'purchase' | null
  source_warehouse_id?: string | null
  posted_at?: string | null
  posted_by_id?: string | null
  posting_key?: string | null
  order_number?: string | null
  supplier_id?: string
  supplier_name?: string
  supply_date?: string | null
  employee_id?: string | null
  employee_name?: string | null
  whatsapp?: string | null
  hco_id?: string | null
  hco_name?: string | null
  distributor_warehouse_id?: string | null
  warehouse_name?: string | null
  customer_name?: string | null
  previous_account_balance?: number | null
  current_account_balance?: number | null
  extracted_invoice_number: string | null
  extracted_invoice_date: string | null
  extracted_due_date: string | null
  seller_name: string | null
  seller_tax_id: string | null
  buyer_name: string | null
  buyer_tax_id: string | null
  currency: string
  payment_terms: string | null
  purchase_order_ref: string | null
  subtotal: number | null
  discount_total: number | null
  taxable_amount: number | null
  tax_amount: number | null
  additional_charges: number | null
  total_amount: number | null
  amount_paid: number | null
  remaining_balance: number | null
  distributor_id: string | null
  distributor_name: string | null
  created_draft_invoice_id: string | null
  created_draft_invoice_status?: string | null
  overall_confidence: number | null
  validation_errors: string[]
  validation_warnings: string[]
  field_confidences: Record<string, number>
  extra_fields?: Record<string, any>
  field_sources?: Record<string, 'read' | 'derived' | 'inferred' | string>
  raw_text?: string | null
  rejection_reason: string | null
  submitted_by_id: string
  submitted_by_name: string | null
  reviewed_by_id: string | null
  reviewed_by_name: string | null
  reviewed_at: string | null
  created_at: string
  updated_at: string
  lines?: InvoiceDocumentLineRecord[]
  jobs?: OCRJobRecord[]
  review_logs?: InvoiceReviewLogRecord[]
  approval_validation?: ApprovalValidationResult | null
}

export class DuplicateDocumentError extends Error {
  existingDocumentId?: string
  existingDocumentNumber?: string
  existingStatus?: string

  constructor(
    message: string,
    info?: { existingDocumentId?: string; existingDocumentNumber?: string; existingStatus?: string }
  ) {
    super(message)
    this.name = 'DuplicateDocumentError'
    this.existingDocumentId = info?.existingDocumentId
    this.existingDocumentNumber = info?.existingDocumentNumber
    this.existingStatus = info?.existingStatus
  }
}

export const ocrApi = {
  /**
   * Upload an invoice photograph or PDF document for OCR intake.
   */
  async uploadDocument(file: File, autoProcess: boolean = true): Promise<InvoiceDocumentRecord> {
    const formData = new FormData()
    formData.append('file', file)

    const res = await csrfFetch(`${API_BASE}/upload?auto_process=${autoProcess}`, {
      method: 'POST',
      body: formData,
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to upload document.' }))
      if (res.status === 409 && err?.detail && typeof err.detail === 'object' && err.detail.code === 'DUPLICATE_DOCUMENT') {
        throw new DuplicateDocumentError(
          err.detail.message || 'Duplicate document detected.',
          {
            existingDocumentId: err.detail.existing_document_id,
            existingDocumentNumber: err.detail.existing_document_number,
            existingStatus: err.detail.existing_status,
          }
        )
      }
      const msg = typeof err?.detail === 'string' ? err.detail : err?.detail?.message || 'Upload failed'
      throw new Error(msg)
    }
    return res.json()
  },

  /**
   * List intake documents with optional filters.
   */
  async getDocuments(params?: {
    status?: string
    source?: string
    search?: string
    limit?: number
    offset?: number
  }): Promise<InvoiceDocumentRecord[]> {
    const query = new URLSearchParams()
    if (params?.status && params.status !== 'all') query.set('status', params.status)
    if (params?.source && params.source !== 'all') query.set('source', params.source)
    if (params?.search) query.set('search', params.search)
    if (params?.limit) query.set('limit', String(params.limit))
    if (params?.offset) query.set('offset', String(params.offset))

    const res = await csrfFetch(`${API_BASE}/documents?${query.toString()}`)
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to load documents.' }))
      throw new Error(err.detail || 'Failed to load documents')
    }
    return res.json()
  },

  /**
   * Get full details of an intake document including lines and logs.
   */
  async getDocumentDetails(documentId: string): Promise<InvoiceDocumentRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}`)
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to load document details.' }))
      throw new Error(err.detail || 'Failed to load document')
    }
    return res.json()
  },

  /**
   * File preview URL.
   */
  getDocumentFileUrl(documentId: string): string {
    return `${API_BASE}/documents/${documentId}/file`
  },

  /**
   * Human review action: approve, reject, correct, retry, reopen.
   */
  async reviewDocument(
    documentId: string,
    action: 'approve' | 'reject' | 'correct' | 'retry' | 'reopen',
    updates?: Record<string, any>,
    rejectionReason?: string
  ): Promise<InvoiceDocumentRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action,
        updates,
        rejection_reason: rejectionReason,
      }),
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Review action failed.' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Review action failed')
    }
    return res.json()
  },

  /**
   * Patch a single OCR document line (including manual product_id override).
   */
  async patchDocumentLine(
    documentId: string,
    lineId: string,
    updates: Record<string, any>
  ): Promise<InvoiceDocumentLineRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/lines/${lineId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(updates),
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Line update failed.' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Line update failed')
    }
    return res.json()
  },

  /**
   * Safely delete an unapproved/failed/rejected intake document.
   */
  async reprocessPaddleTest(
    documentId: string,
    lang: 'ar' | 'en' = 'ar'
  ): Promise<InvoiceDocumentRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/reprocess-paddle-test?lang=${lang}`, {
      method: 'POST',
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'PaddleOCR test failed.' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'PaddleOCR test failed')
    }
    return res.json()
  },

  async reprocessHybrid(
    documentId: string,
    confirmExternalAi: boolean
  ): Promise<InvoiceDocumentRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/reprocess-hybrid`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm_external_ai: confirmExternalAi }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Hybrid OCR failed.' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Hybrid OCR failed')
    }
    return res.json()
  },

  async deleteDocument(
    documentId: string,
    reason?: string
  ): Promise<{ status: string; id: string; document_number: string; file_removed: boolean; message: string }> {
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : ''
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}${qs}`, {
      method: 'DELETE',
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to delete document.' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to delete document')
    }
    return res.json()
  },

  /**
   * List active employees for matching الموظف.
   */
  async listEmployees(): Promise<Array<{ id: string; full_name: string; role: string; phone?: string | null }>> {
    const res = await csrfFetch(`${API_BASE}/employees`)
    if (!res.ok) return []
    return res.json()
  },

  /**
   * List active Distributors, Distributor Warehouses, and HCOs for customer matching.
   */
  async listCustomers(): Promise<{
    distributors: Array<{ id: string; name: string; name_ar?: string | null; code?: string | null }>
    warehouses: Array<{ id: string; distributor_id: string; warehouse_name: string; warehouse_code?: string | null }>
    hcos: Array<{ id: string; name: string; name_ar?: string | null }>
  }> {
    const res = await csrfFetch(`${API_BASE}/customers`)
    if (!res.ok) return { distributors: [], warehouses: [], hcos: [] }
    return res.json()
  },

  async getCustomerCandidates(
    documentId: string,
    query?: string
  ): Promise<{ raw_ocr_customer: string | null; candidates: RankedCustomerCandidate[] }> {
    const qs = query !== undefined ? `?query=${encodeURIComponent(query)}` : ''
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/customer-candidates${qs}`)
    if (!res.ok) return { raw_ocr_customer: null, candidates: [] }
    return res.json()
  },

  async getProductCandidates(
    documentId: string,
    lineId: string,
    query?: string
  ): Promise<{ raw_ocr_description: string | null; candidates: RankedProductCandidate[] }> {
    const qs = query !== undefined ? `?query=${encodeURIComponent(query)}` : ''
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/lines/${lineId}/product-candidates${qs}`)
    if (!res.ok) return { raw_ocr_description: null, candidates: [] }
    return res.json()
  },

  /**
   * Explicitly convert an approved OCR document to a Navigen Draft Invoice.
   */
  async createDraftInvoice(
    documentId: string,
    distributorId?: string | null,
    orderId?: string | null,
    hcoId?: string | null,
    distributorWarehouseId?: string | null
  ): Promise<{ status: string; draft_invoice_id: string; invoice_number: string; message: string }> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/create-draft-invoice`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        distributor_id: distributorId || null,
        order_id: orderId || null,
        hco_id: hcoId || null,
        distributor_warehouse_id: distributorWarehouseId || null,
      }),
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create draft invoice.' }))
      throw new Error(err.detail || 'Failed to create draft invoice')
    }
    return res.json()
  },

  /**
   * Confirm OCR review and create a commercial Invoice in 'draft' (Pending Approval) status.
   * Idempotent on repeated clicks; never silently approves/issues the invoice.
   */
  async confirmInvoice(
    documentId: string,
    updates?: Record<string, any>
  ): Promise<{
    status: string
    already_created: boolean
    invoice_id: string
    invoice_number: string
    invoice_status: string
    document_id: string
    document_status: string
    message: string
  }> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/confirm-invoice`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ updates: updates || null }),
    })

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to confirm OCR invoice.' }))
      throw new Error(err.detail || 'Failed to confirm OCR invoice')
    }
    return res.json()
  },

  async revalidateDocument(documentId: string): Promise<InvoiceDocumentRecord> {
    const res = await csrfFetch(`${API_BASE}/documents/${documentId}/revalidate`, {
      method: 'POST',
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to revalidate document.' }))
      throw new Error(err.detail || 'Failed to revalidate document')
    }
    return res.json()
  },
}

export function filterLiveOcrMessages(
  messages: string[],
  state: {
    hasTotal: boolean
    hasOrderNumber: boolean
    hasCustomer: boolean
    hasIncompleteLines: boolean
    hasLineMathMismatch?: boolean
    lineCount?: number
  }
): string[] {
  return (messages || []).filter((msg) => {
    const low = msg.toLowerCase()
    if (state.hasTotal && (low.includes('grand total amount is missing') || low.includes('grand total not found'))) {
      return false
    }
    if (low.includes('order number') && low.includes('not detected')) {
      return false
    }
    if (
      low.includes('closest recipe') ||
      low.includes('does not match lines') ||
      low.includes('does not match invoice total') ||
      low.includes('reconciliation discrepancy') ||
      low.includes('subtotal discrepancy') ||
      low.includes('net lines discrepancy') ||
      low.includes('header tax_amount') ||
      low.includes('not used to reconcile grand total')
    ) {
      return false
    }
    if (state.hasCustomer && low.includes('customer / account was not confidently matched')) {
      return false
    }
    if (!state.hasIncompleteLines && low.includes('incomplete numeric fields')) {
      return false
    }
    if (
      (state.hasLineMathMismatch === false || state.lineCount === 0) &&
      /^line\s+\d+:\s*qty\*price/i.test(low)
    ) {
      return false
    }
    return true
  })
}
