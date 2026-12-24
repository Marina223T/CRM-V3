/**
 * Navigen Distribution Suite — Visits & Doctor Samples Client Services
 * Connects directly to PostgreSQL /api/v1/visits and /api/v1/samples endpoints.
 */

import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function csrfHeaders(): Record<string, string> {
  const csrf = getCsrfToken()
  return csrf ? { 'X-CSRF-Token': csrf } : {}
}

async function apiRequest<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...csrfHeaders(),
      ...options.headers,
    },
  })

  if (!res.ok) {
    let errorDetail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data.detail) {
        errorDetail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      // Non-JSON response
    }
    throw new Error(errorDetail)
  }

  if (res.status === 204) {
    return {} as T
  }

  return res.json()
}

// ─── Interfaces ─────────────────────────────────────────────────────────────

export interface VisitProductItem {
  product_id: string
  product_name?: string | null
  product_name_ar?: string | null
  reaction?: string | null
}

export interface VisitRecord {
  id: string
  visit_code: string
  hcp_id: string
  hcp_name?: string | null
  hcp_name_ar?: string | null
  hco_id?: string | null
  hco_name?: string | null
  rep_id: string
  rep_name?: string | null
  planned_date: string
  visit_date?: string | null
  plan_item_id?: string | null
  is_unplanned?: boolean
  actual_date?: string | null
  next_visit_date?: string | null
  status: 'scheduled' | 'completed' | 'cancelled' | 'not_visited' | 'rescheduled' | string
  purpose?: string | null
  reaction?: string | null
  reaction_notes?: string | null
  notes?: string | null
  outcome?: string | null
  gps_verified: boolean
  captured_latitude?: number | null
  captured_longitude?: number | null
  captured_accuracy?: number | null
  gps_captured_at?: string | null
  server_received_at?: string | null
  gps_is_mock?: boolean | null
  gps_distance_m?: number | null
  gps_verdict?: 'verified' | 'flagged' | 'unverifiable' | string
  gps_flags?: Array<{ code: string; reason: string }>
  location_status?: string | null
  is_double_visit: boolean
  joint_rep_id?: string | null
  joint_rep_name?: string | null
  joint_visit_status?: string | null
  presentation_image_key?: string | null
  samples_quantity: number
  cancellation_reason?: string | null
  cancelled_at?: string | null
  not_visited_reason?: string | null
  not_visited_at?: string | null
  original_planned_date?: string | null
  rescheduled_to_date?: string | null
  rescheduled_at?: string | null
  reschedule_reason?: string | null
  reschedule_history?: Array<{
    from_date?: string | null
    to_date: string
    reason: string
    actor_id: string
    rescheduled_at: string
  }>
  cap_override_by_id?: string | null
  cap_override_by_name?: string | null
  cap_override_at?: string | null
  cap_override_reason?: string | null
  created_at: string
  updated_at: string
  products: VisitProductItem[]
}

export interface VisitCreatePayload {
  hcp_id: string
  hco_id?: string | null
  rep_id: string
  planned_date: string
  plan_item_id?: string | null
  purpose?: string | null
  notes?: string | null
  products?: { product_id: string; reaction?: string | null }[]
  next_visit_date?: string | null
  is_double_visit?: boolean
  joint_rep_id?: string | null
  cap_override_reason?: string | null
}

export interface VisitUpdatePayload {
  planned_date?: string
  purpose?: string | null
  notes?: string | null
  next_visit_date?: string | null
  hco_id?: string | null
  products?: { product_id: string; reaction?: string | null }[]
  is_double_visit?: boolean
  joint_rep_id?: string | null
  cap_override_reason?: string | null
}

export interface VisitCompletePayload {
  actual_date: string
  reaction?: string | null
  reaction_notes?: string | null
  notes?: string | null
  outcome?: string | null
  next_visit_date?: string | null
  gps_verified?: boolean
  captured_latitude?: number | null
  captured_longitude?: number | null
  captured_accuracy?: number | null
  gps_captured_at?: string | null
  location_status?: string | null
  presentation_image_key?: string | null
  joint_visit_status?: string | null
  cap_override_reason?: string | null
}

export interface SampleTransactionItem {
  id: string
  transaction_code: string
  hcp_id: string
  hcp_name?: string | null
  product_id: string
  product_name?: string | null
  product_name_ar?: string | null
  batch_id?: string | null
  batch_number?: string | null
  batch_expiry?: string | null
  warehouse_id: string
  warehouse_name?: string | null
  issued_by_id: string
  issued_by_name?: string | null
  visit_id?: string | null
  packaging_id?: string | null
  package_quantity: number
  quantity: number
  base_unit: string
  stock_movement_id?: string | null
  is_reversed: boolean
  reversal_transaction_id?: string | null
  reversed_transaction_id?: string | null
  quota_policy_id?: string | null
  notes?: string | null
  transaction_date: string
  created_at: string
}

export interface SampleDistributePayload {
  hcp_id: string
  product_id: string
  warehouse_id?: string | null
  rep_id?: string | null
  batch_id?: string | null
  packaging_id?: string | null
  package_quantity: number
  visit_id?: string | null
  notes?: string | null
  idempotency_key?: string | null
}

export interface QuotaStatus {
  hcp_id: string
  product_id: string
  has_policy: boolean
  allowed_quantity: number
  consumed_quantity: number
  remaining_quantity: number
  consumed_pct: number
  period_start?: string | null
  period_end?: string | null
  period_type?: string | null
}

export interface QuotaPolicyItem {
  id: string
  hcp_id: string
  hcp_name?: string | null
  product_id: string
  product_name?: string | null
  allowed_quantity: number
  base_unit: string
  period_type: string
  period_start: string
  period_end?: string | null
  status: string
  version: number
  notes?: string | null
  created_at: string
  updated_at: string
  consumed_quantity: number
  remaining_quantity: number
  consumed_pct: number
}

// ─── API Client Service ─────────────────────────────────────────────────────

export interface VisitStats {
  total_visits: number
  completed_count: number
  scheduled_count: number
  cancelled_count: number
  completed_this_month: number
  scheduled_ahead: number
  missing_gps_or_checkin: number
  gps_verified_count: number
}

export const visitService = {
  async fetchVisitStats(): Promise<VisitStats> {
    return apiRequest<VisitStats>('/visits/stats')
  },

  async fetchPendingJointInvites(): Promise<{ items: VisitRecord[]; total: number }> {
    return apiRequest('/visits/pending-joint-invites')
  },

  async fetchEligibleParticipants(): Promise<Array<{ id: string; full_name: string; role: string }>> {
    return apiRequest('/visits/eligible-participants')
  },

  async respondJointVisit(visitId: string, decision: 'Accepted' | 'Rejected', note?: string): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}/joint-respond`, {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    })
  },

  // Visits
  async fetchVisits(params?: {
    hcp_id?: string
    rep_id?: string
    status?: string
    search?: string
    date_from?: string
    date_to?: string
    page?: number
    page_size?: number
  }): Promise<{ items: VisitRecord[]; total: number; page: number; page_size: number }> {
    const sp = new URLSearchParams()
    if (params?.hcp_id) sp.set('hcp_id', params.hcp_id)
    if (params?.rep_id) sp.set('rep_id', params.rep_id)
    if (params?.status && params.status !== 'all') sp.set('status', params.status)
    if (params?.search) sp.set('search', params.search)
    if (params?.date_from) sp.set('date_from', params.date_from)
    if (params?.date_to) sp.set('date_to', params.date_to)
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    const qs = sp.toString() ? `?${sp.toString()}` : ''
    return apiRequest(`/visits${qs}`)
  },

  async fetchVisit(visitId: string): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}`)
  },

  async createVisit(data: VisitCreatePayload): Promise<VisitRecord> {
    return apiRequest('/visits', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async updateVisit(visitId: string, data: VisitUpdatePayload): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  async completeVisit(visitId: string, data: VisitCompletePayload): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}/complete`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async cancelVisit(visitId: string, cancellation_reason: string): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ cancellation_reason }),
    })
  },

  async markNotVisited(visitId: string, reason: string): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}/not-visited`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    })
  },

  async rescheduleVisit(visitId: string, new_planned_date: string, reason: string): Promise<VisitRecord> {
    return apiRequest(`/visits/${visitId}/reschedule`, {
      method: 'POST',
      body: JSON.stringify({ new_planned_date, reason }),
    })
  },

  // Samples
  async fetchSamples(params?: {
    hcp_id?: string
    product_id?: string
    warehouse_id?: string
    rep_id?: string
    visit_id?: string
    include_reversed?: boolean
    page?: number
    page_size?: number
  }): Promise<{ items: SampleTransactionItem[]; total: number; page: number; page_size: number }> {
    const sp = new URLSearchParams()
    if (params?.hcp_id) sp.set('hcp_id', params.hcp_id)
    if (params?.product_id) sp.set('product_id', params.product_id)
    if (params?.warehouse_id) sp.set('warehouse_id', params.warehouse_id)
    if (params?.rep_id) sp.set('rep_id', params.rep_id)
    if (params?.visit_id) sp.set('visit_id', params.visit_id)
    if (params?.include_reversed) sp.set('include_reversed', 'true')
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    const qs = sp.toString() ? `?${sp.toString()}` : ''
    return apiRequest(`/samples${qs}`)
  },

  async fetchSample(txnId: string): Promise<SampleTransactionItem> {
    return apiRequest(`/samples/${txnId}`)
  },

  async distributeSample(data: SampleDistributePayload): Promise<SampleTransactionItem> {
    return apiRequest('/samples', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async reverseSample(txnId: string, reason: string): Promise<SampleTransactionItem> {
    return apiRequest(`/samples/${txnId}/reverse`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    })
  },

  // Quotas
  async getQuotaStatus(hcp_id: string, product_id: string): Promise<QuotaStatus> {
    return apiRequest(`/samples/quotas/status?hcp_id=${hcp_id}&product_id=${product_id}`)
  },

  async fetchQuotaPolicies(params?: {
    hcp_id?: string
    product_id?: string
  }): Promise<{ items: QuotaPolicyItem[]; total: number }> {
    const sp = new URLSearchParams()
    if (params?.hcp_id) sp.set('hcp_id', params.hcp_id)
    if (params?.product_id) sp.set('product_id', params.product_id)
    const qs = sp.toString() ? `?${sp.toString()}` : ''
    return apiRequest(`/samples/quotas/policies${qs}`)
  },

  async createQuotaPolicy(data: {
    hcp_id: string
    product_id: string
    allowed_quantity: number
    base_unit?: string
    period_type?: string
    period_start: string
    period_end?: string | null
    notes?: string | null
  }): Promise<QuotaPolicyItem> {
    return apiRequest('/samples/quotas/policies', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async updateQuotaPolicy(
    policyId: string,
    data: {
      allowed_quantity?: number
      period_type?: string
      period_start?: string
      period_end?: string | null
      status?: string
      notes?: string | null
    }
  ): Promise<QuotaPolicyItem> {
    return apiRequest(`/samples/quotas/policies/${policyId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },
}
