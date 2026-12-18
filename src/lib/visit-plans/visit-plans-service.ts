import { API_BASE } from '@/lib/api/base-url'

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

export async function apiGetVisitPlan(planId: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}`, { credentials: 'include' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to fetch visit plan details'))
  }
  return res.json()
}

export async function apiUpdateVisitPlan(
  planId: string,
  payload: { title?: string | null; period_start?: string; period_end?: string; notes?: string | null },
): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}`, {
    method: 'PATCH',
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

export async function apiAddVisitPlanItem(
  planId: string,
  payload: CreateVisitPlanItemPayload,
): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/items`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to add planned stop'))
  }
  return res.json()
}

export async function apiUpdateVisitPlanItem(
  planId: string,
  itemId: string,
  payload: Partial<CreateVisitPlanItemPayload>,
): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/items/${itemId}`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to update planned stop'))
  }
  return res.json()
}

export async function apiDeleteVisitPlanItem(planId: string, itemId: string): Promise<ApiVisitPlan> {
  const res = await fetch(`${API_BASE}/visit-plans/${planId}/items/${itemId}`, {
    method: 'DELETE',
    credentials: 'include',
    headers: getCsrfHeaders(),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to remove planned stop'))
  }
  return res.json()
}

export interface PlanStopDraft {
  id: string
  isExisting?: boolean
  hcpId: string
  plannedDate: string
  plannedTime: string
  objective: string
}

export function toIsoDateInput(val?: string | null): string {
  if (!val) return ''
  const trimmed = String(val).trim()
  return /^\d{4}-\d{2}-\d{2}/.test(trimmed) ? trimmed.slice(0, 10) : trimmed
}

export function toTimeInput(val?: string | null): string {
  if (!val) return ''
  const trimmed = String(val).trim()
  return /^\d{2}:\d{2}/.test(trimmed) ? trimmed.slice(0, 5) : trimmed
}

export function buildStopDraftsFromApiPlan(plan: ApiVisitPlan): PlanStopDraft[] {
  return (plan.items || []).map((it) => ({
    id: it.id,
    isExisting: true,
    hcpId: it.hcp_id,
    plannedDate: toIsoDateInput(it.planned_date),
    plannedTime: toTimeInput(it.planned_time),
    objective: it.objective || '',
  }))
}

export function diffPlanStops(initialStops: PlanStopDraft[], currentStops: PlanStopDraft[]) {
  const initialMap = new Map(initialStops.filter((s) => s.isExisting).map((s) => [s.id, s]))
  const currentExistingIds = new Set(currentStops.filter((s) => s.isExisting).map((s) => s.id))

  const removedIds = Array.from(initialMap.keys()).filter((id) => !currentExistingIds.has(id))
  const updated = currentStops.filter((s) => {
    if (!s.isExisting) return false
    const orig = initialMap.get(s.id)
    if (!orig) return false
    return (
      orig.hcpId !== s.hcpId ||
      orig.plannedDate !== s.plannedDate ||
      orig.plannedTime !== s.plannedTime ||
      orig.objective !== s.objective
    )
  })
  const added = currentStops.filter((s) => !s.isExisting && s.hcpId)
  return { removedIds, updated, added }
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

export function canReviewVisitPlan(
  role: string | undefined,
  planRepId: string | undefined,
  currentUserId: string | undefined,
  planRepName?: string,
  currentUserName?: string,
): boolean {
  if (role === 'admin') return true
  const isManager = role === 'first_line_manager' || role === 'business_unit_manager'
  if (!isManager) return false
  if (currentUserId && planRepId) {
    return planRepId !== currentUserId
  }
  if (planRepName && currentUserName) {
    return planRepName.toLowerCase() !== currentUserName.toLowerCase()
  }
  return true
}

export function getTodayCairoIso(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(now)
}

export function formatTodayCairoRouteLabel(lang: 'en' | 'ar', now: Date = new Date()): string {
  return new Intl.DateTimeFormat(lang === 'ar' ? 'ar-EG' : 'en-US', {
    timeZone: 'Africa/Cairo',
    weekday: 'long',
    month: 'short',
    day: 'numeric',
  }).format(now)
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
