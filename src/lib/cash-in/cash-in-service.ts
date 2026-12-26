/**
 * Phase 2H — Cash In API Service Client
 *
 * Connects to real PostgreSQL-backed /api/v1/cash-in endpoints.
 * Zero mock data, zero fallback fabrication.
 */

import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const csrf = getCsrfToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string> | undefined),
  }
  if (csrf) headers['X-CSRF-Token'] = csrf

  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Types ───────────────────────────────────────────────────────────────────

export interface AllocationLineRequest {
  invoice_id: string
  allocated_amount: string  // Decimal string
}

export interface CashReceiptCreateRequest {
  distributor_id?: string
  hco_id?: string
  receipt_date: string       // ISO date "YYYY-MM-DD"
  amount: string             // Decimal string
  allocations?: AllocationLineRequest[]
  auto_allocate_fifo?: boolean
  notes?: string
  idempotency_key?: string
}

export interface AllocationLineResponse {
  id: string
  receipt_id: string
  invoice_id: string
  invoice_number?: string
  distributor_id?: string
  allocated_amount: string
  created_at: string
}

export interface CashReceiptRecord {
  id: string
  receipt_number: string
  distributor_id?: string | null
  distributor_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  receipt_date: string
  currency: string
  amount: string
  unallocated_amount: string
  status: 'confirmed' | 'voided'
  notes?: string
  created_by_id: string
  created_by_name?: string
  voided_by_id?: string
  voided_by_name?: string
  voided_at?: string
  void_reason?: string
  idempotency_key?: string
  allocations: AllocationLineResponse[]
  created_at: string
  updated_at: string
}

export interface CashReceiptListResponse {
  items: CashReceiptRecord[]
  total: number
  page: number
  page_size: number
}

export interface CashInKPIs {
  total_collected: string
  receipt_count: number
  outstanding_receivables: string
  credit_balance?: string
  net_receivables?: string
  overdue_receivables: string
  collection_rate: string
  period_start?: string
  period_end?: string
}

export interface CollectionTrendPoint {
  period_label: string
  total_collected: string
  receipt_count: number
}

export interface CollectionTrendResponse {
  granularity: string
  points: CollectionTrendPoint[]
}

export interface DistributorARSummary {
  distributor_id: string
  distributor_name: string
  counterparty_id?: string
  counterparty_type?: 'distributor' | 'hco'
  eligible_invoices_count?: number
  total_invoiced: string
  total_credited: string
  total_paid: string
  outstanding: string
  credit_balance?: string
  net_balance?: string
  overdue: string
  grace_period_days?: number | null
  receipt_count: number
}

export interface DistributorARListResponse {
  items: DistributorARSummary[]
  total: number
}

export interface ReceiptListFilters {
  distributor_id?: string
  status?: string
  date_from?: string
  date_to?: string
  invoice_number?: string
  page?: number
  page_size?: number
}

// ─── API Functions ────────────────────────────────────────────────────────────

export const cashInApi = {
  /** Record a confirmed cash receipt with invoice allocations */
  createReceipt: (payload: CashReceiptCreateRequest): Promise<CashReceiptRecord> =>
    apiFetch('/cash-in', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  /** List receipts with optional filters */
  listReceipts: (filters: ReceiptListFilters = {}): Promise<CashReceiptListResponse> => {
    const params = new URLSearchParams()
    if (filters.distributor_id) params.set('distributor_id', filters.distributor_id)
    if (filters.status) params.set('status', filters.status)
    if (filters.date_from) params.set('date_from', filters.date_from)
    if (filters.date_to) params.set('date_to', filters.date_to)
    if (filters.invoice_number) params.set('invoice_number', filters.invoice_number)
    if (filters.page) params.set('page', String(filters.page))
    if (filters.page_size) params.set('page_size', String(filters.page_size))
    const qs = params.toString()
    return apiFetch(`/cash-in${qs ? '?' + qs : ''}`)
  },

  /** Get a single receipt by ID */
  getReceipt: (receiptId: string): Promise<CashReceiptRecord> =>
    apiFetch(`/cash-in/${receiptId}`),

  /** Void an authorized receipt with a mandatory reason */
  voidReceipt: (receiptId: string, reason: string): Promise<CashReceiptRecord> =>
    apiFetch(`/cash-in/${receiptId}/void`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  /** Real database-backed dashboard KPIs */
  getKPIs: (params: { date_from?: string; date_to?: string } = {}): Promise<CashInKPIs> => {
    const qs = new URLSearchParams()
    if (params.date_from) qs.set('date_from', params.date_from)
    if (params.date_to) qs.set('date_to', params.date_to)
    return apiFetch(`/cash-in/kpis${qs.toString() ? '?' + qs.toString() : ''}`)
  },

  /** Collection trend (daily or monthly) */
  getTrend: (params: {
    granularity?: string
    date_from?: string
    date_to?: string
  } = {}): Promise<CollectionTrendResponse> => {
    const qs = new URLSearchParams()
    if (params.granularity) qs.set('granularity', params.granularity)
    if (params.date_from) qs.set('date_from', params.date_from)
    if (params.date_to) qs.set('date_to', params.date_to)
    return apiFetch(`/cash-in/trend${qs.toString() ? '?' + qs.toString() : ''}`)
  },

  /** Accounts receivable summary per distributor */
  getDistributorSummary: (): Promise<DistributorARListResponse> =>
    apiFetch('/cash-in/distributor-summary'),

  /** Audit financial invariants across all invoices and receipts (zero-clamping validation) */
  auditInvariants: (): Promise<{
    audit_passed: boolean
    invoice_violations: any[]
    receipt_violations: any[]
    summary: Record<string, any>
  }> => apiFetch('/cash-in/audit-invariants'),
}
