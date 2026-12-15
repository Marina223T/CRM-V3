const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

function getCsrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {}
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? { 'X-CSRF-Token': decodeURIComponent(match[1]) } : {}
}

export interface ApiVisitPlanItem {
  id: string
  plan_id: string
  hcp_id: string
  hcp_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  planned_date: string
  planned_time?: string | null
  objective?: string | null
  notes?: string | null
  status: 'planned' | 'completed' | 'cancelled'
  visit_id?: string | null
}

export interface ApiVisitPlan {
  id: string
  rep_id: string
  rep_name?: string | null
  title?: string | null
  period_start: string
  period_end: string
  status: 'draft' | 'pending' | 'approved' | 'rejected' | 'cancelled'
  notes?: string | null
  submitted_at?: string | null
  reviewed_by_id?: string | null
  reviewed_by_name?: string | null
  reviewed_at?: string | null
  rejection_reason?: string | null
  items: ApiVisitPlanItem[]
}

export async function fetchVisitPlans(): Promise<ApiVisitPlan[]> {
  const res = await fetch(`${API_BASE}/visit-plans?page=1&page_size=200`, { credentials: 'include' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to fetch visit plans')
  }
  const data = await res.json()
  return data.items || []
}

export async function fetchApprovalQueue(): Promise<ApiVisitPlan[]> {
  const res = await fetch(`${API_BASE}/visit-plans/approval-queue?page=1&page_size=200`, { credentials: 'include' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to fetch approval queue')
  }
  const data = await res.json()
  return data.items || []
}

export async function apiSubmitVisitPlan(planId: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/submit`, {
    method: 'POST',
    credentials: 'include',
    headers: getCsrfHeaders(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to submit visit plan')
  }
  return res.json()
}

export async function apiApproveVisitPlan(planId: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/approve`, {
    method: 'POST',
    credentials: 'include',
    headers: getCsrfHeaders(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to approve visit plan')
  }
  return res.json()
}

function extractDetail(err: { detail?: unknown }, fallback: string): string {
  if (typeof err?.detail === 'string') return err.detail
  if (Array.isArray(err?.detail) && err.detail.length > 0) {
    return err.detail.map((d: { msg?: string }) => d?.msg || '').filter(Boolean).join('; ') || fallback
  }
  return fallback
}

export interface CreateVisitPlanItemPayload {
  hcp_id: string
  hco_id?: string | null
  planned_date: string
  planned_time?: string | null
  objective?: string | null
  notes?: string | null
}

export interface CreateVisitPlanPayload {
  rep_id?: string | null
  title?: string | null
  period_start: string
  period_end: string
  notes?: string | null
  items: CreateVisitPlanItemPayload[]
}

export async function apiCreateVisitPlan(payload: CreateVisitPlanPayload): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to create visit plan'))
  }
  return res.json()
}

export async function apiUpdateVisitPlan(
  planId: string,
  payload: { title?: string | null; period_start?: string; period_end?: string; notes?: string | null },
): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}`, {
    method: 'PUT',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to update visit plan'))
  }
  return res.json()
}

export async function apiCancelVisitPlan(planId: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/cancel`, {
    method: 'POST',
    credentials: 'include',
    headers: getCsrfHeaders(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to cancel visit plan'))
  }
  return res.json()
}

export async function apiRejectVisitPlan(planId: string, reason: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/reject`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify({ reason }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to reject visit plan'))
  }
  return res.json()
}
