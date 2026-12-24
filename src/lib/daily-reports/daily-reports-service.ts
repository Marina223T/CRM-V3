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

export interface BusinessPlanHolidayItem {
  id: string
  holiday_date: string
  name: string
  name_ar?: string | null
  notes?: string | null
  created_at: string
}

export interface BusinessPlanConfig {
  id: string
  working_days: number[]
  daily_report_deadline_time: string
  timezone_name: string
  holidays: BusinessPlanHolidayItem[]
}

export interface DailyReportItem {
  id: string
  rep_id: string
  rep_name?: string | null
  rep_role?: string | null
  manager_id?: string | null
  manager_name?: string | null
  can_approve?: boolean
  report_date: string
  status: 'draft' | 'submitted' | 'approved' | 'rejected'
  version?: number
  is_late: boolean
  submitted_at: string
  resubmitted_at?: string | null
  summary_notes?: string | null
  planned_visits_count: number
  unplanned_visits_count: number
  total_visits_count: number
  reviewed_by_id?: string | null
  reviewed_by_name?: string | null
  reviewed_at?: string | null
  rejection_reason?: string | null
  admin_corrected_by_id?: string | null
  admin_corrected_at?: string | null
  admin_correction_reason?: string | null
  created_at: string
  updated_at: string
}

export interface MissingReportItem {
  rep_id: string
  rep_name: string
  report_date: string
  status: string
}

export interface DailyReportHistoryItem {
  id: string
  report_id: string
  version: number
  event_type: string
  status_at_event: string
  actor_id?: string | null
  actor_name?: string | null
  summary_notes?: string | null
  planned_visits_count: number
  unplanned_visits_count: number
  total_visits_count: number
  rejection_reason?: string | null
  correction_reason?: string | null
  previous_status?: string | null
  previous_reviewed_by_id?: string | null
  previous_reviewed_by_name?: string | null
  previous_reviewed_at?: string | null
  details?: Record<string, unknown> | null
  created_at: string
}

export interface DailyReportActivityItem {
  id: string
  visit_code: string
  hcp_id: string
  hcp_name?: string | null
  hcp_name_ar?: string | null
  hco_name?: string | null
  visit_type: 'planned' | 'unplanned' | string
  status: string
  outcome?: string | null
  reaction?: string | null
  notes?: string | null
  next_visit_date?: string | null
  not_visited_reason?: string | null
  activity_time?: string | null
  samples_quantity: number
}

export interface DailyReportActivitySummary {
  total_actual_visits: number
  planned_completed: number
  unplanned_completed: number
  not_visited_count: number
  follow_ups_count: number
}

export interface DailyReportDetailsResponse {
  report: DailyReportItem
  activities: DailyReportActivityItem[]
  summary: DailyReportActivitySummary
  history: DailyReportHistoryItem[]
}

export interface DailyReportSummary {
  start_date: string
  end_date: string
  working_days_count: number
  planned_visits: number
  scheduled_planned_visits?: number
  not_visited_planned_visits?: number
  eligible_planned_visits?: number
  unplanned_visits: number
  total_visits: number
  call_rate: number | null
  draft_reports?: number
  submitted_reports: number
  approved_reports: number
  rejected_reports: number
  late_reports: number
  leave_days_count?: number
  missing_reports_count: number
  missing_reports: MissingReportItem[]
}

export const dailyReportsApi = {
  async getBusinessPlan(): Promise<BusinessPlanConfig> {
    const res = await fetch(`${API_BASE}/daily-reports/business-plan`, { credentials: 'include' })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to fetch Business Plan'))
    return res.json()
  },

  async updateBusinessPlan(payload: {
    working_days: number[]
    daily_report_deadline_time: string
    timezone_name: string
  }): Promise<BusinessPlanConfig> {
    const res = await fetch(`${API_BASE}/daily-reports/business-plan`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to update Business Plan'))
    return res.json()
  },

  async addHoliday(payload: {
    holiday_date: string
    name: string
    name_ar?: string
    notes?: string
  }): Promise<BusinessPlanHolidayItem> {
    const res = await fetch(`${API_BASE}/daily-reports/business-plan/holidays`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to add holiday'))
    return res.json()
  },

  async deleteHoliday(holidayId: string): Promise<void> {
    const res = await fetch(`${API_BASE}/daily-reports/business-plan/holidays/${encodeURIComponent(holidayId)}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...getCsrfHeaders() },
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to delete holiday'))
  },

  async listReports(params?: {
    rep_id?: string
    status?: string
    start_date?: string
    end_date?: string
  }): Promise<{ items: DailyReportItem[]; total: number }> {
    const sp = new URLSearchParams()
    if (params?.rep_id) sp.set('rep_id', params.rep_id)
    if (params?.status) sp.set('status', params.status)
    if (params?.start_date) sp.set('start_date', params.start_date)
    if (params?.end_date) sp.set('end_date', params.end_date)
    const qs = sp.toString()
    const res = await fetch(`${API_BASE}/daily-reports${qs ? `?${qs}` : ''}`, { credentials: 'include' })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load daily reports'))
    return res.json()
  },

  async getSummary(params?: {
    start_date?: string
    end_date?: string
    rep_id?: string
  }): Promise<DailyReportSummary> {
    const sp = new URLSearchParams()
    if (params?.start_date) sp.set('start_date', params.start_date)
    if (params?.end_date) sp.set('end_date', params.end_date)
    if (params?.rep_id) sp.set('rep_id', params.rep_id)
    const qs = sp.toString()
    const res = await fetch(`${API_BASE}/daily-reports/summary${qs ? `?${qs}` : ''}`, { credentials: 'include' })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load daily report summary'))
    return res.json()
  },

  async getReportDetails(reportId: string): Promise<DailyReportDetailsResponse> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}/details`, { credentials: 'include' })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load daily report details'))
    return res.json()
  },

  async submitReport(payload: { report_date?: string; summary_notes?: string; save_as_draft?: boolean }): Promise<DailyReportItem> {
    const res = await fetch(`${API_BASE}/daily-reports`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to submit daily report'))
    return res.json()
  },

  async resubmitReport(reportId: string, payload: { summary_notes?: string; save_as_draft?: boolean }): Promise<DailyReportItem> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to resubmit daily report'))
    return res.json()
  },

  async getReportHistory(reportId: string): Promise<{ items: DailyReportHistoryItem[]; total: number }> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}/history`, {
      credentials: 'include',
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to load daily report history'))
    return res.json()
  },

  async approveReport(reportId: string): Promise<DailyReportItem> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}/approve`, {
      method: 'POST',
      credentials: 'include',
      headers: { ...getCsrfHeaders() },
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to approve daily report'))
    return res.json()
  },

  async rejectReport(reportId: string, reason: string): Promise<DailyReportItem> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}/reject`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify({ reason }),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to reject daily report'))
    return res.json()
  },

  async adminCorrectReport(
    reportId: string,
    payload: { correction_reason: string; summary_notes?: string; status?: 'draft' | 'submitted' | 'approved' | 'rejected' },
  ): Promise<DailyReportItem> {
    const res = await fetch(`${API_BASE}/daily-reports/${encodeURIComponent(reportId)}/admin-correct`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(await parseError(res, 'Failed to apply admin correction'))
    return res.json()
  },
}
