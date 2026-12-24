import type { User, UserRole, UserPermissions } from '@/lib/auth/types'
import { mapBackendUserToFrontend } from '@/lib/auth/auth-service'

import { API_BASE } from '@/lib/api/base-url'

/** Read the CSRF token from the non-HttpOnly cookie set by the backend at login. */
function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function csrfHeaders(): Record<string, string> {
  const csrf = getCsrfToken()
  return csrf ? { 'X-CSRF-Token': csrf } : {}
}

export function extractApiError(errData: { detail?: unknown } | null | undefined, fallback: string): string {
  const detail = errData?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const msgs = detail
      .map((item) => (item && typeof item === 'object' && 'msg' in item ? String((item as { msg?: unknown }).msg || '') : typeof item === 'string' ? item : ''))
      .filter(Boolean)
    if (msgs.length > 0) {
      return msgs.join('; ')
    }
  }
  return fallback
}

export interface UserListParams {
  search?: string
  role?: string
  is_active?: boolean
  approval_status?: string
  manager_id?: string
  page?: number
  page_size?: number
}

export interface UserListResult {
  items: User[]
  total: number
  page: number
  pageSize: number
  totalPages: number
}

export interface HierarchyNode {
  id: string
  full_name: string
  email: string
  role: string
  region?: string | null
  is_active: boolean
  manager_id?: string | null
  subordinates: HierarchyNode[]
}

export interface PermissionDefinitionItem {
  role: string
  defaults: {
    pages: string[]
    can_edit_prices: boolean
    can_approve_invoices: boolean
    can_export: boolean
    can_delete_data: boolean
    can_transfer_doctor?: boolean
  }
  ceilings: Record<string, boolean>
  allowed_pages: string[]
}

export interface RolePermissionConfigItem {
  role_key: string
  label: string
  pages: string[]
  can_edit_prices: boolean
  can_approve_invoices: boolean
  can_export: boolean
  can_delete_data: boolean
  can_transfer_doctor: boolean
  allowed_pages: string[]
  ceilings: Record<string, boolean>
}

export interface RolePermissionConfigListResult {
  all_pages: string[]
  configs: RolePermissionConfigItem[]
}

export interface PermissionDefinitionsResult {
  all_pages: string[]
  roles: PermissionDefinitionItem[]
}

export async function fetchUsersList(params?: UserListParams): Promise<UserListResult> {
  const query = new URLSearchParams()
  if (params?.search) query.set('search', params.search)
  if (params?.role && params.role !== 'all') query.set('role', params.role)
  if (params?.is_active !== undefined) query.set('is_active', String(params.is_active))
  if (params?.approval_status && params.approval_status !== 'all') query.set('approval_status', params.approval_status)
  if (params?.manager_id && params.manager_id !== 'all') query.set('manager_id', params.manager_id)
  if (params?.page) query.set('page', String(params.page))
  if (params?.page_size) query.set('page_size', String(params.page_size))

  const res = await fetch(`${API_BASE}/admin/users?${query.toString()}`, {
    method: 'GET',
    credentials: 'include',
  })

  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to fetch users'))
  }

  const data = await res.json()
  return {
    items: data.items.map(mapBackendUserToFrontend),
    total: data.total,
    page: data.page,
    pageSize: data.page_size,
    totalPages: data.total_pages,
  }
}

export async function fetchUserDetails(userId: string): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to fetch user details')
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function updateEmployee(
  userId: string,
  payload: {
    full_name?: string
    phone?: string
    role?: string
    manager_id?: string | null
    region?: string | null
  }
): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to update employee')
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function activateEmployee(userId: string): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/activate`, {
    method: 'POST',
    headers: { ...csrfHeaders() },
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to activate employee'))
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function deactivateEmployee(userId: string): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/deactivate`, {
    method: 'POST',
    headers: { ...csrfHeaders() },
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to deactivate employee'))
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function updateEmployeePermissions(
  userId: string,
  permissions: {
    pages?: string[]
    can_edit_prices?: boolean
    can_approve_invoices?: boolean
    can_export?: boolean
    can_delete_data?: boolean
    can_transfer_doctor?: boolean
  }
): Promise<void> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/permissions`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify(permissions),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to update permissions')
  }
}

export async function reassignManager(userId: string, managerId: string | null): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/manager`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify({ manager_id: managerId }),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to reassign manager'))
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function fetchHierarchy(): Promise<HierarchyNode[]> {
  const res = await fetch(`${API_BASE}/admin/hierarchy`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to fetch hierarchy'))
  }
  const data = await res.json()
  return data.nodes
}

export async function fetchPermissionDefinitions(): Promise<PermissionDefinitionsResult> {
  const res = await fetch(`${API_BASE}/admin/permissions/definitions`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to fetch permission definitions')
  }
  return await res.json()
}

export async function fetchRolePermissionConfigs(): Promise<RolePermissionConfigListResult> {
  const res = await fetch(`${API_BASE}/admin/role-permissions`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to fetch role permission configurations'))
  }
  return await res.json()
}

export async function updateRolePermissionConfig(
  roleKey: string,
  payload: {
    pages?: string[]
    can_edit_prices?: boolean
    can_approve_invoices?: boolean
    can_export?: boolean
    can_delete_data?: boolean
    can_transfer_doctor?: boolean
  }
): Promise<RolePermissionConfigItem> {
  const res = await fetch(`${API_BASE}/admin/role-permissions/${encodeURIComponent(roleKey)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to update role permission configuration'))
  }
  return await res.json()
}

export async function createEmployeeInvitation(payload: {
  email: string
  full_name: string
  role: string
  manager_id?: string | null
  region?: string | null
  pages?: string[]
  can_edit_prices?: boolean
  can_approve_invoices?: boolean
  can_export?: boolean
  can_delete_data?: boolean
}): Promise<any> {
  const res = await fetch(`${API_BASE}/admin/invitations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to create employee invitation')
  }
  return await res.json()
}

export async function resendUserInvitation(userId: string): Promise<{
  id: string
  user_id: string
  email: string
  invitation_status: string
  delivery_status: string
  delivery_error?: string | null
  expires_at: string
}> {
  const res = await fetch(`${API_BASE}/admin/users/${userId}/resend-invitation`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(extractApiError(errData, 'Failed to resend employee invitation'))
  }
  return await res.json()
}

export async function fetchPendingRegistrations(): Promise<any[]> {
  const res = await fetch(`${API_BASE}/admin/registrations/pending`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to fetch pending registrations')
  }
  return await res.json()
}

export async function approveRegistration(
  userId: string,
  payload: {
    manager_id?: string | null
    region?: string | null
  }
): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/registrations/${userId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to approve registration')
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

export async function rejectRegistration(userId: string, reason: string): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/registrations/${userId}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
    credentials: 'include',
    body: JSON.stringify({ reason }),
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to reject registration')
  }
  const data = await res.json()
  return mapBackendUserToFrontend(data)
}

// ─────────────────────────────────────────────────────────────────────────────
// Admin Dashboard Types & API Client (Phase 2L / Business Logic Updates)
// ─────────────────────────────────────────────────────────────────────────────

export interface AdminDashboardRevenueKPI {
  net_revenue_egp: number
  gross_invoiced_egp: number
  credited_amount_egp: number
  eligible_invoices_count: number
  previous_period_net_revenue_egp: number
  growth_pct: number | null
  currency: string
  calculation_policy: string
}

export interface AdminDashboardSellOutKPI {
  net_sell_out_egp: number
  gross_sell_out_egp: number
  returned_sell_out_egp: number
  net_sold_quantity: number
  gross_sold_quantity: number
  returned_quantity: number
  previous_period_net_sell_out_egp: number
  growth_pct: number | null
  currency: string
}

export interface DoctorVisitFrequencyBucket {
  bucket_label: string
  bucket_label_ar: string
  doctor_count: number
  percentage: number
}

export interface AdminDashboardDoctorFrequency {
  total_completed_doctor_visits: number
  distinct_doctors_visited: number
  average_visits_per_doctor: number
  buckets: DoctorVisitFrequencyBucket[]
}

export interface AdminDashboardProductPerformance {
  product_id: string
  product_code: string
  product_name: string
  product_name_ar: string | null
  business_unit: string
  business_unit_ar: string | null
  dosage_form: string | null
  strength: string | null
  sell_in_quantity: number
  sell_in_value_egp: number
  sell_out_quantity: number
  sell_out_value_egp: number
  net_invoice_revenue_egp: number
  target_value: number | null
  target_type: string | null
  achievement_pct: number | null
}

export interface AdminDashboardTopRep {
  id: string
  name: string
  achievement_pct: number
  sales_egp: number
}

export interface AdminDashboardActionCenter {
  pending_users_count: number
  pending_plans_count: number
  expiring_batches_count: number
}

export interface AdminDashboardCashCollectionKPI {
  total_collected_egp: number
  total_overdue_egp: number
  previous_period_collected_egp: number
  growth_pct: number | null
}

export interface AdminDashboardPacingTrendPoint {
  label: string
  revenue_egp: number
}

export interface AdminDashboardRecentActivity {
  id: string
  entity_id?: string | null
  activity_type: string
  title: string
  title_ar: string
  timestamp: string
  actor: string
  badge_text: string
  badge_variant: string
  detail: string | null
}

export interface AdminDashboardData {
  date_range_type: string
  period_start: string
  period_end: string
  previous_period_start: string
  previous_period_end: string
  revenue: AdminDashboardRevenueKPI
  sell_out: AdminDashboardSellOutKPI
  cash_collection: AdminDashboardCashCollectionKPI
  enterprise_quota: {
    target_amount_egp: number | null
    achieved_amount_egp?: number
    achievement_pct: number | null
    target_configured?: boolean
    active_reps_count: number
    is_on_track: boolean | null
  }
  doctor_frequency: AdminDashboardDoctorFrequency
  product_performance: AdminDashboardProductPerformance[]
  top_reps: AdminDashboardTopRep[]
  action_center: AdminDashboardActionCenter
  pacing_trend: AdminDashboardPacingTrendPoint[]
  recent_activities: AdminDashboardRecentActivity[]
}

export async function fetchAdminDashboardData(
  dateRange: string = 'month',
  startDate?: string,
  endDate?: string
): Promise<AdminDashboardData> {
  const params = new URLSearchParams()
  if (dateRange) params.append('date_range', dateRange)
  if (startDate) params.append('start_date', startDate)
  if (endDate) params.append('end_date', endDate)

  const res = await fetch(`${API_BASE}/admin/dashboard?${params.toString()}`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}))
    throw new Error(errData.detail || 'Failed to fetch admin dashboard metrics')
  }
  return await res.json()
}


export interface BackendAuditLogItem {
  id: number
  actor_id: string | null
  actor_name: string
  actor_email: string | null
  actor_role: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  ip_address: string | null
  created_at: string | null
}

export interface AuditLogsListResult {
  items: BackendAuditLogItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface AuditLogsQueryParams {
  actor_id?: string
  action?: string
  entity_type?: string
  start_date?: string
  end_date?: string
  search?: string
  sort_by?: 'created_at' | 'action' | 'entity_type'
  sort_dir?: 'asc' | 'desc'
  page?: number
  page_size?: number
}

export async function fetchAuditLogs(params?: AuditLogsQueryParams): Promise<AuditLogsListResult> {
  const q = new URLSearchParams()
  if (params?.actor_id) q.set('actor_id', params.actor_id)
  if (params?.action) q.set('action', params.action)
  if (params?.entity_type) q.set('entity_type', params.entity_type)
  if (params?.start_date) q.set('start_date', params.start_date)
  if (params?.end_date) q.set('end_date', params.end_date)
  if (params?.search) q.set('search', params.search)
  if (params?.sort_by) q.set('sort_by', params.sort_by)
  if (params?.sort_dir) q.set('sort_dir', params.sort_dir)
  if (params?.page) q.set('page', String(params.page))
  if (params?.page_size) q.set('page_size', String(params.page_size))

  const res = await fetch(`${API_BASE}/admin/audit-logs?${q.toString()}`, {
    method: 'GET',
    credentials: 'include',
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to fetch audit logs')
  }
  return res.json()
}

export function getAuditLogsExportUrl(params?: AuditLogsQueryParams): string {
  const q = new URLSearchParams()
  if (params?.actor_id) q.set('actor_id', params.actor_id)
  if (params?.action) q.set('action', params.action)
  if (params?.entity_type) q.set('entity_type', params.entity_type)
  if (params?.start_date) q.set('start_date', params.start_date)
  if (params?.end_date) q.set('end_date', params.end_date)
  if (params?.search) q.set('search', params.search)
  return `${API_BASE}/admin/audit-logs/export?${q.toString()}`
}
