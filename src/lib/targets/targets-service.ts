/**
 * Phase 2I — Targets & Performance Management API Service Client
 *
 * Connects to real PostgreSQL-backed /api/v1/targets endpoints.
 * Zero mock data, zero fallback fabrication.
 */

import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function formatApiError(status: number, statusText: string, body: unknown): string {
  const rawDetail = (body as { detail?: unknown } | null)?.detail

  let detailText = ''
  if (typeof rawDetail === 'string') {
    detailText = rawDetail
  } else if (Array.isArray(rawDetail)) {
    detailText = rawDetail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const msg = (item as { msg?: string }).msg || 'Invalid value'
          const loc = Array.isArray((item as { loc?: unknown[] }).loc)
            ? (item as { loc: unknown[] }).loc.filter((p) => p !== 'body').join('.')
            : ''
          return loc ? `${loc}: ${msg}` : msg
        }
        return String(item)
      })
      .filter(Boolean)
      .join('; ')
  }

  if (status === 401) {
    return detailText || 'Your session has expired. Please sign in again.'
  }
  if (status === 403) {
    if (detailText.toLowerCase().includes('csrf')) {
      return 'Security verification failed. Please refresh the page and try again.'
    }
    return detailText || 'You do not have permission to perform this action.'
  }
  if (status === 409) {
    return detailText || 'A conflicting target already exists.'
  }
  if (status === 422) {
    return detailText || 'Please check the target fields and try again.'
  }
  if (status >= 500) {
    return detailText || 'Server error while processing the target request. Please try again.'
  }
  return detailText || statusText || `HTTP ${status}`
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const csrf = getCsrfToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string> | undefined),
  }
  if (csrf) headers['X-CSRF-Token'] = csrf

  const url = `${API_BASE}${path}`
  let res: Response
  try {
    res = await fetch(url, {
      credentials: 'include',
      ...init,
      headers,
    })
  } catch (err) {
    const errorInfo =
      err instanceof Error
        ? { name: err.name, message: err.message }
        : { raw: String(err) }
    if (process.env.NODE_ENV !== 'production') {
      console.error('[targetsApi] Network failure:', { url, method: init.method || 'GET', ...errorInfo })
    }
    throw new Error(
      'Unable to connect to the server. Please verify the backend service is running and try again.'
    )
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    const message = formatApiError(res.status, res.statusText, body)
    if (process.env.NODE_ENV !== 'production') {
      console.error(`[targetsApi] HTTP ${res.status} (${init.method || 'GET'} ${path}): ${message}`)
    }
    throw new Error(message)
  }
  if (res.status === 204) {
    return {} as T
  }
  return res.json()
}

// ─── Types ───────────────────────────────────────────────────────────────────

export type TargetType =
  | 'sales_value'
  | 'sales_quantity'
  | 'sellout_quantity'
  | 'visit_count'
  | 'sample_quantity'
  | 'collection_value'

export type ScopeType =
  | 'company'
  | 'bum'
  | 'territory'
  | 'rep'
  | 'distributor'

export type PeriodType = 'monthly' | 'quarterly' | 'yearly' | 'custom'
export type TargetStatus = 'active' | 'inactive' | 'archived'

export interface Target {
  id: string
  name: string
  name_ar: string | null
  target_type: TargetType
  scope_type: ScopeType
  scope_id: string | null
  scope_name: string | null
  product_id: string | null
  product_name: string | null
  period_type: PeriodType
  period_start: string
  period_end: string
  target_value: string
  unit_price?: string | null
  target_monetary_value?: string | null
  achieved_monetary_value?: string | null
  monetary_achievement_pct?: string | null
  parent_target_id?: string | null
  allocated_amount?: string
  unallocated_amount?: string
  achieved_value: string | null
  automatic_achieved?: string | null
  approved_manual_achieved?: string | null
  pending_manual_achieved?: string | null
  remaining_to_achieve?: string | null
  achievement_pct: string | null
  status: TargetStatus
  notes: string | null
  created_by_id: string | null
  created_by_name: string | null
  updated_by_id: string | null
  created_at: string
  updated_at: string
}

export interface TargetListResponse {
  items: Target[]
  total: number
  page: number
  page_size: number
}

export interface TargetCreateRequest {
  name: string
  name_ar?: string
  target_type: TargetType
  scope_type: ScopeType
  scope_id?: string
  product_id?: string
  period_type: PeriodType
  period_start: string
  period_end: string
  target_value: number
  unit_price?: number
  notes?: string
}

export interface TargetUpdateRequest {
  name?: string
  name_ar?: string
  target_value?: number
  unit_price?: number
  scope_type?: ScopeType
  scope_id?: string
  product_id?: string
  period_type?: PeriodType
  period_start?: string
  period_end?: string
  status?: TargetStatus
  notes?: string
}

export interface InvoiceAchievementSource {
  invoice_id: string
  invoice_number: string
  customer_name: string | null
  issue_date: string
  salesperson_name: string | null
  eligible_net_amount: string
  status: string
}

export interface ManualAchievementEntry {
  id: string
  target_id: string
  target_name?: string | null
  submitted_by_id: string
  submitted_by_name?: string | null
  submitted_by_role?: string | null
  amount: string
  achievement_date: string
  description: string
  invoice_reference?: string | null
  evidence_filename?: string | null
  status: 'pending' | 'approved' | 'rejected' | 'reversed'
  approved_by_id?: string | null
  approved_by_name?: string | null
  decision_comment?: string | null
  decided_at?: string | null
  created_at: string
}

export interface ManualAchievementCreateRequest {
  amount: number
  achievement_date: string
  description: string
  invoice_reference?: string
  evidence_filename?: string
}

export interface TargetAchievementDetail {
  target_id: string
  target_type: TargetType
  target_value: string
  unit_price?: string | null
  target_monetary_value?: string | null
  achieved_value: string
  achieved_monetary_value?: string | null
  monetary_achievement_pct?: string | null
  automatic_achieved: string
  approved_manual_achieved: string
  pending_manual_achieved: string
  remaining_target: string
  achievement_pct: string
  formula: string
  source_table: string
  filters_applied: Record<string, unknown>
  period_start: string
  period_end: string
  invoice_sources: InvoiceAchievementSource[]
  manual_entries: ManualAchievementEntry[]
}

export interface ProductTargetBreakdownItem {
  target_id: string
  product_id?: string | null
  product_name?: string | null
  target_type: TargetType
  units?: string | null
  unit_price?: string | null
  computed_value?: string | null
  achieved_units?: string | null
  achieved_value?: string | null
}

export interface ProductTargetGroupSummary {
  scope_type: ScopeType
  scope_id?: string | null
  scope_name?: string | null
  period_type: PeriodType
  period_start: string
  period_end: string
  total_computed_value?: string | null
  total_achieved_value?: string | null
  products: ProductTargetBreakdownItem[]
}

export interface TargetSummary {
  total_targets: number
  active_targets: number
  total_target_value: string
  total_achieved_value: string
  total_automatic_achieved?: string
  total_approved_manual_achieved?: string
  total_pending_manual_achieved?: string
  overall_attainment_pct: string | null
  by_type: Partial<Record<
    TargetType,
    {
      target_count: number
      target_value: string
      achieved_value: string
      attainment_pct: string | null
      target_monetary_value?: string | null
      achieved_monetary_value?: string | null
      monetary_attainment_pct?: string | null
    }
  >>
  product_groups?: ProductTargetGroupSummary[]
}

export interface RepLeaderboardEntry {
  rep_id: string
  rep_name: string
  target_count: number
  total_target_value: string
  total_achieved_value: string
  attainment_pct: string | null
}

export interface RepLeaderboard {
  items: RepLeaderboardEntry[]
  period_start: string | null
  period_end: string | null
}

export interface TargetListFilters {
  target_type?: TargetType
  scope_type?: ScopeType
  scope_id?: string
  product_id?: string
  period_type?: PeriodType
  status?: TargetStatus
  page?: number
  page_size?: number
}

// ─── API functions ────────────────────────────────────────────────────────────

function buildQuery(params: Record<string, string | number | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
  return parts.length ? `?${parts.join('&')}` : ''
}

export interface TargetScopeOptions {
  reps: { id: string; name: string; email?: string }[]
  flms: { id: string; name: string; email?: string }[]
  bums?: { id: string; name: string; email?: string }[]
  territories: { id: string; name: string }[]
  distributors: { id: string; name: string }[]
}

export const targetsApi = {
  /** Create a new target (admin only). */
  createTarget(payload: TargetCreateRequest, idempotencyKey?: string): Promise<Target> {
    return apiFetch('/targets', {
      method: 'POST',
      headers: idempotencyKey ? { 'X-Idempotency-Key': idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    })
  },

  /** Fetch live selectable entities for Target scope assignment (role-scoped on backend). */
  getScopeOptions(): Promise<TargetScopeOptions> {
    return apiFetch<TargetScopeOptions>('/targets/scope-options')
  },

  /** List targets scoped by the current user's role. */
  listTargets(filters: TargetListFilters = {}): Promise<TargetListResponse> {
    const query = buildQuery({
      target_type: filters.target_type,
      scope_type: filters.scope_type,
      scope_id: filters.scope_id,
      product_id: filters.product_id,
      period_type: filters.period_type,
      status: filters.status,
      page: filters.page ?? 1,
      page_size: filters.page_size ?? 20,
    })
    return apiFetch(`/targets${query}`)
  },

  /** Get a single target with live achievement calculation. */
  getTarget(targetId: string): Promise<Target> {
    return apiFetch(`/targets/${targetId}`)
  },

  /** Update a target (admin only). */
  updateTarget(targetId: string, payload: TargetUpdateRequest): Promise<Target> {
    return apiFetch(`/targets/${targetId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  /** Archive a target (admin only). No hard deletes. */
  archiveTarget(targetId: string): Promise<Target> {
    return apiFetch(`/targets/${targetId}`, { method: 'DELETE' })
  },

  /** Get detailed achievement breakdown with formula and source info. */
  getAchievement(targetId: string): Promise<TargetAchievementDetail> {
    return apiFetch(`/targets/${targetId}/achievement`)
  },

  /** Distribute part or all of a parent target to a subordinate Rep. */
  allocateTarget(
    parentTargetId: string,
    payload: {
      recipient_scope_type: 'rep'
      recipient_scope_id: string
      amount: number
      name?: string
      notes?: string
    },
  ): Promise<Target> {
    return apiFetch(`/targets/${parentTargetId}/allocate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  /** Get aggregate KPI summary across all visible targets. */
  getSummary(): Promise<TargetSummary> {
    return apiFetch('/targets/summary')
  },

  /** Get scoped Product Commercial Performance Matrix for Regional Managers (BUM). */
  getBumProductMatrix(startDate?: string, endDate?: string): Promise<import('@/lib/admin/admin-service').AdminDashboardProductPerformance[]> {
    const qs = new URLSearchParams()
    if (startDate) qs.set('start_date', startDate)
    if (endDate) qs.set('end_date', endDate)
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiFetch(`/targets/bum/product-matrix${suffix}`)
  },

  /** Get rep performance leaderboard (admin/FLM/BUM only). */
  getRepLeaderboard(periodStart?: string, periodEnd?: string): Promise<RepLeaderboard> {
    const query = buildQuery({ period_start: periodStart, period_end: periodEnd })
    return apiFetch(`/targets/rep-leaderboard${query}`)
  },

  /** Submit a manual target achievement entry (Rep / FLM / BUM). */
  submitManualAchievement(targetId: string, payload: ManualAchievementCreateRequest): Promise<ManualAchievementEntry> {
    return apiFetch(`/targets/${targetId}/manual-achievements`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  /** List pending manual achievement submissions authorized for the current approver. */
  listPendingManualAchievements(): Promise<ManualAchievementEntry[]> {
    return apiFetch('/targets/manual-achievements/pending')
  },

  /** Approve or reject a pending manual achievement submission. */
  decideManualAchievement(
    entryId: string,
    payload: { decision: 'approved' | 'rejected'; comment?: string },
  ): Promise<ManualAchievementEntry> {
    return apiFetch(`/targets/manual-achievements/${entryId}/decide`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
}
