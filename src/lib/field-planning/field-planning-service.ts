import { API_BASE } from '@/lib/api/base-url'

function getCsrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {}
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? { 'X-CSRF-Token': decodeURIComponent(match[1]) } : {}
}

async function parseError(res: Response, fallback: string): Promise<string> {
  const err = await res.json().catch(() => ({}))
  if (typeof err?.detail === 'string') return err.detail
  if (Array.isArray(err?.detail) && err.detail.length > 0) {
    return err.detail.map((d: { msg?: string }) => d?.msg || '').filter(Boolean).join('; ') || fallback
  }
  return fallback
}

export interface EmployeeLeaveItem {
  id: string
  user_id: string
  user_name?: string | null
  start_date: string
  end_date: string
  reason?: string | null
  status: 'active' | 'approved' | 'pending' | 'rejected' | 'cancelled'
  created_by_id?: string | null
  created_by_name?: string | null
  created_at: string
  decided_by_id?: string | null
  decided_by_name?: string | null
  decided_at?: string | null
  decision_comment?: string | null
  cancelled_by_id?: string | null
  cancelled_at?: string | null
}

export interface EmployeeFieldDaysItem {
  user_id: string
  user_name: string
  role: string
  year: number
  month: number
  source: 'entered' | 'derived'
  entered_field_days?: number | null
  derived_field_days: number
  base_field_days: number
  leave_days: number
  effective_field_days: number
  set_by_id?: string | null
  set_by_name?: string | null
  set_at?: string | null
}

export interface VisitRateConfig {
  company_daily_rate: number | null
  overrides: Array<{
    user_id: string
    user_name?: string | null
    daily_rate: number
    updated_at: string
  }>
}

export interface MonthlyVisitTargetItem {
  user_id: string
  user_name: string
  year: number
  month: number
  field_days_source: 'entered' | 'derived'
  base_field_days: number
  leave_days: number
  effective_field_days: number
  effective_daily_rate: number | null
  rate_source: 'user_override' | 'company_default' | 'not_configured'
  required_visits: number | null
  done_visits: number
  remaining_visits: number | null
  gap_visits: number | null
  progress_pct: number | null
  below_target: boolean
}

export interface MonthlyVisitTeamTotals {
  configured_reps_count: number
  unconfigured_reps_count: number
  total_required_visits: number | null
  total_done_visits: number | null
  total_remaining_visits: number | null
  team_progress_pct: number | null
}

export interface DoctorVisitCapPolicy {
  id: string
  customer_class: string
  target_visits: number
  period_months: number
  updated_at: string
}

export const fieldPlanningApi = {
  async listLeaves(params?: {
    user_id?: string
    start_date?: string
    end_date?: string
    include_cancelled?: boolean
    status?: string
  }): Promise<{ items: EmployeeLeaveItem[]; total: number }> {
    const sp = new URLSearchParams()
    if (params?.user_id) sp.set('user_id', params.user_id)
    if (params?.start_date) sp.set('start_date', params.start_date)
    if (params?.end_date) sp.set('end_date', params.end_date)
    if (params?.include_cancelled) sp.set('include_cancelled', 'true')
    if (params?.status) sp.set('status', params.status)
    const qs = sp.toString()
    const res = await fetch(`${API_BASE}/field-planning/leaves${qs ? `?${qs}` : ''}`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load leaves'))
    return res.json()
  },

  async createLeave(payload: {
    user_id?: string
    start_date: string
    end_date: string
    reason?: string
  }): Promise<EmployeeLeaveItem> {
    const res = await fetch(`${API_BASE}/field-planning/leaves`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to create leave'))
    return res.json()
  },

  async approveLeave(leaveId: string, comment?: string): Promise<EmployeeLeaveItem> {
    const res = await fetch(`${API_BASE}/field-planning/leaves/${encodeURIComponent(leaveId)}/approve`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(comment ? { comment } : {}),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to approve leave'))
    return res.json()
  },

  async rejectLeave(leaveId: string, comment?: string): Promise<EmployeeLeaveItem> {
    const res = await fetch(`${API_BASE}/field-planning/leaves/${encodeURIComponent(leaveId)}/reject`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(comment ? { comment } : {}),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to reject leave'))
    return res.json()
  },

  async cancelLeave(leaveId: string): Promise<EmployeeLeaveItem> {
    const res = await fetch(`${API_BASE}/field-planning/leaves/${encodeURIComponent(leaveId)}/cancel`, {
      method: 'POST',
      credentials: 'include',
      headers: { ...getCsrfHeaders() },
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to cancel leave'))
    return res.json()
  },

  async getFieldDays(year: number, month: number, userId?: string): Promise<{ year: number; month: number; items: EmployeeFieldDaysItem[] }> {
    const sp = new URLSearchParams({ year: String(year), month: String(month) })
    if (userId) sp.set('user_id', userId)
    const res = await fetch(`${API_BASE}/field-planning/field-days?${sp.toString()}`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load field days'))
    return res.json()
  },

  async setFieldDays(payload: { user_id: string; year: number; month: number; field_days: number }): Promise<{ year: number; month: number; items: EmployeeFieldDaysItem[] }> {
    const res = await fetch(`${API_BASE}/field-planning/field-days`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to save field days'))
    return res.json()
  },

  async bulkSetFieldDays(items: Array<{ user_id: string; year: number; month: number; field_days: number }>): Promise<{
    year: number
    month: number
    items: EmployeeFieldDaysItem[]
    saved_user_ids: string[]
    skipped: Array<{ user_id: string; user_name?: string | null; role?: string | null; reason: string }>
  }> {
    const res = await fetch(`${API_BASE}/field-planning/field-days/bulk`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify({ items }),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to bulk save field days'))
    return res.json()
  },

  async getVisitRates(): Promise<VisitRateConfig> {
    const res = await fetch(`${API_BASE}/field-planning/visit-rates`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load visit rates'))
    return res.json()
  },

  async updateCompanyVisitRate(dailyRate: number): Promise<VisitRateConfig> {
    const res = await fetch(`${API_BASE}/field-planning/visit-rates/company`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify({ daily_rate: dailyRate }),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to update company visit rate'))
    return res.json()
  },

  async updateUserVisitRate(userId: string, dailyRate: number): Promise<VisitRateConfig> {
    const res = await fetch(`${API_BASE}/field-planning/visit-rates/user`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify({ user_id: userId, daily_rate: dailyRate }),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to update user visit rate'))
    return res.json()
  },

  async deleteUserVisitRate(userId: string): Promise<VisitRateConfig> {
    const res = await fetch(`${API_BASE}/field-planning/visit-rates/user/${encodeURIComponent(userId)}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...getCsrfHeaders() },
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to remove user visit rate override'))
    return res.json()
  },

  async getMonthlyTargets(year: number, month: number, userId?: string): Promise<{ year: number; month: number; items: MonthlyVisitTargetItem[]; team_totals?: MonthlyVisitTeamTotals | null }> {
    const sp = new URLSearchParams({ year: String(year), month: String(month) })
    if (userId) sp.set('user_id', userId)
    const res = await fetch(`${API_BASE}/field-planning/monthly-targets?${sp.toString()}`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load monthly visit targets'))
    return res.json()
  },

  async getDoctorCaps(): Promise<DoctorVisitCapPolicy[]> {
    const res = await fetch(`${API_BASE}/field-planning/doctor-caps`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load doctor visit cap policies'))
    return res.json()
  },

  async updateDoctorCaps(
    policies: Array<{ customer_class: string; target_visits: number; period_months: number }>,
  ): Promise<DoctorVisitCapPolicy[]> {
    const res = await fetch(`${API_BASE}/field-planning/doctor-caps`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify({ policies }),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to save doctor visit cap policies'))
    return res.json()
  },
}
