import { API_BASE } from '@/lib/api/base-url'
import { fetchUsersList } from '@/lib/admin/admin-service'

export interface EligibleUserOption {
  id: string
  name: string
  role: string
  roleLabel: string
  region?: string
  businessUnit?: string
  email?: string
}

const ROLE_LABELS: Record<string, string> = {
  admin: 'Administrator',
  business_unit_manager: 'Business Unit Manager',
  first_line_manager: 'First-Line Manager',
  marketing_manager: 'Marketing Manager',
  rep: 'Medical Rep',
}

export function formatUserRoleLabel(role?: string | null): string {
  if (!role) return 'User'
  return ROLE_LABELS[role] || role
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isValidUuid(value?: string | null): boolean {
  return Boolean(value && UUID_RE.test(value.trim()))
}

/**
 * Fetches active, approved users from the existing backend endpoints:
 * - Admin: GET /api/v1/admin/users?is_active=true&approval_status=approved&page_size=100
 * - Non-Admin: GET /api/v1/ocr/employees (active, approved, scoped by business_unit)
 */
export async function fetchEligibleUsers(role?: string): Promise<EligibleUserOption[]> {
  if (role === 'admin') {
    const res = await fetchUsersList({
      is_active: true,
      approval_status: 'approved',
      page_size: 100,
    })
    return (res.items || [])
      .filter((u) => u.status === 'active')
      .map((u) => ({
        id: u.id,
        name: u.name,
        role: u.role,
        roleLabel: formatUserRoleLabel(u.role),
        region: u.region || undefined,
        businessUnit: u.businessUnit || undefined,
        email: u.email,
      }))
  }

  const res = await fetch(`${API_BASE}/ocr/employees`, {
    credentials: 'include',
  })
  if (!res.ok) {
    let detail = `Failed to load eligible users (${res.status})`
    try {
      const err = await res.json()
      if (err?.detail) detail = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail)
    } catch {
      // ignore non-JSON
    }
    throw new Error(detail)
  }

  const rows: Array<{
    id: string
    full_name: string
    role: string
    phone?: string | null
    business_unit?: string | null
  }> = await res.json()

  return (rows || []).map((u) => ({
    id: u.id,
    name: u.full_name,
    role: u.role,
    roleLabel: formatUserRoleLabel(u.role),
    businessUnit: u.business_unit || undefined,
  }))
}
