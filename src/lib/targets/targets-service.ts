/**
 * Phase 2I — Targets & Performance Management API Service Client
 *
 * Connects to real PostgreSQL-backed /api/v1/targets endpoints.
 * Zero mock data, zero fallback fabrication.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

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
    if (process.env.NODE_ENV !== 'production') {
      console.error('[targetsApi] Network failure:', { url, method: init.method || 'GET', err })
    }
    throw new Error(
      'Unable to connect to the server. Please verify the backend service is running and try again.'
    )
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    const message = formatApiError(res.status, res.statusText, body)
    if (process.env.NODE_ENV !== 'production') {
      console.error('[targetsApi] HTTP error:', { url, method: init.method || 'GET', status: res.status, body })
    }
    throw new Error(message)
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
  | 'business_unit'
  | 'territory'
  | 'flm_team'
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
  achieved_value: string | null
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
  notes?: string
}

export interface TargetUpdateRequest {
  name?: string
  name_ar?: string
  target_value?: number
  scope_type?: ScopeType
  scope_id?: string
  product_id?: string
  period_type?: PeriodType
  period_start?: string
  period_end?: string
  status?: TargetStatus
  notes?: string
}

export interface TargetAchievementDetail {
  target_id: string
  target_type: TargetType
  target_value: string
  achieved_value: string
  achievement_pct: string
  formula: string
  source_table: string
  filters_applied: Record<string, unknown>
  period_start: string
  period_end: string
}

export interface TargetSummary {
  total_targets: number
  active_targets: number
  total_target_value: string
  total_achieved_value: string
  overall_attainment_pct: string | null
  by_type: Record<
    TargetType,
    {
      target_count: number
      target_value: string
      achieved_value: string
      attainment_pct: string | null
    }
  >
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
  reps: { id: string; name: string; email?: string; business_unit?: string | null }[]
  flms: { id: string; name: string; email?: string; business_unit?: string | null }[]
  territories: { id: string; name: string }[]
  distributors: { id: string; name: string }[]
  businessUnits: string[]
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

  /** Fetch live selectable entities for Target scope assignment. */
  async getScopeOptions(): Promise<TargetScopeOptions> {
    const [usersRes, terrRes, distRes] = await Promise.all([
      apiFetch<{ items: Array<{ id: string; full_name: string; email?: string; role: string; business_unit?: string | null }> }>(
        '/admin/users?is_active=true&page_size=100'
      ).catch(() => ({ items: [] })),
      apiFetch<{ items: Array<{ id: string; name: string }> }>(
        '/crm/territories?active_only=true'
      ).catch(() => ({ items: [] })),
      apiFetch<Array<{ id: string; name: string }>>(
        '/sell-out/distributors?is_active=true&page_size=200'
      ).catch(() => []),
    ])

    const users = usersRes.items || []
    const reps = users
      .filter((u) => u.role === 'rep')
      .map((u) => ({ id: u.id, name: u.full_name, email: u.email, business_unit: u.business_unit }))
    const flms = users
      .filter((u) => u.role === 'first_line_manager')
      .map((u) => ({ id: u.id, name: u.full_name, email: u.email, business_unit: u.business_unit }))
    const buSet = new Set<string>()
    users.forEach((u) => {
      if (u.business_unit && u.business_unit.trim()) buSet.add(u.business_unit.trim())
    })

    return {
      reps,
      flms,
      territories: (terrRes.items || []).map((t) => ({ id: t.id, name: t.name })),
      distributors: (Array.isArray(distRes) ? distRes : []).map((d) => ({ id: d.id, name: d.name })),
      businessUnits: Array.from(buSet).sort(),
    }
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

  /** Get aggregate KPI summary across all visible targets. */
  getSummary(): Promise<TargetSummary> {
    return apiFetch('/targets/summary')
  },

  /** Get rep performance leaderboard (admin/FLM/BUM only). */
  getRepLeaderboard(periodStart?: string, periodEnd?: string): Promise<RepLeaderboard> {
    const query = buildQuery({ period_start: periodStart, period_end: periodEnd })
    return apiFetch(`/targets/rep-leaderboard${query}`)
  },
}
