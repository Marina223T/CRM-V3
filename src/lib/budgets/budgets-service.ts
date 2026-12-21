import { API_BASE } from '@/lib/api/base-url'

function getCsrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {}
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? { 'X-CSRF-Token': decodeURIComponent(match[1]) } : {}
}

export interface ApiBudget {
  id: string
  name: string
  period_start: string
  period_end: string
  scope_type: 'company' | 'bum' | 'territory' | 'rep'
  scope_id?: string | null
  scope_name?: string | null
  category: string
  amount_allocated: string
  allocated_to_children?: string
  unallocated_amount?: string
  spent_amount: string
  remaining_amount: string
  pct_used: string
  currency: string
  status: 'draft' | 'active' | 'closed'
  notes?: string | null
  parent_budget_id?: string | null
}

export interface ApiBudgetExpense {
  id: string
  budget_id: string
  budget_name?: string | null
  amount: string
  expense_date: string
  category: string
  description: string
  reference_type?: string | null
  reference_id?: string | null
  created_by_id: string
  created_by_name?: string | null
  status: 'posted' | 'voided'
  void_reason?: string | null
}

export interface ApiBudgetAllocationLog {
  id: string
  action_type: 'allocate' | 'reallocate'
  source_budget_id?: string | null
  source_budget_name?: string | null
  target_budget_id?: string | null
  target_budget_name?: string | null
  source_user_id?: string | null
  source_user_name?: string | null
  recipient_user_id?: string | null
  recipient_user_name?: string | null
  amount: string
  notes?: string | null
  actor_id?: string | null
  actor_name?: string | null
  created_at: string
}

export interface ApiBudgetOverview {
  total_allocated: string
  total_assigned?: string
  total_allocated_to_team?: string
  unallocated_amount?: string
  total_spent: string
  total_remaining: string
  pct_used: string
  active_budgets_count: number
  budgets: ApiBudget[]
  recent_expenses: ApiBudgetExpense[]
  allocations_history?: ApiBudgetAllocationLog[]
}

export async function fetchBudgetsOverview(): Promise<ApiBudgetOverview> {
  const res = await fetch(`${API_BASE}/budgets/overview`, { credentials: 'include' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || 'Failed to fetch budgets overview')
  }
  return res.json()
}

export async function apiVoidBudgetExpense(expenseId: string, reason: string): Promise<ApiBudgetExpense> {
  const res = await fetch(`${API_BASE}/budgets/expenses/${expenseId}/void`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify({ reason }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to void expense'))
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

export interface CreateBudgetPayload {
  name: string
  period_start: string
  period_end: string
  scope_type: 'company' | 'bum' | 'territory' | 'rep'
  scope_id?: string | null
  category: string
  amount_allocated: number
  currency?: string
  status?: 'draft' | 'active' | 'closed'
  notes?: string | null
  parent_budget_id?: string | null
}

export async function apiCreateBudget(payload: CreateBudgetPayload): Promise<ApiBudget> {
  const res = await fetch(`${API_BASE}/budgets`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to create budget'))
  }
  return res.json()
}

export interface CreateBudgetExpensePayload {
  amount: number
  expense_date: string
  category: string
  description: string
  reference_type?: 'visit' | 'sample' | 'other'
  reference_id?: string
  admin_override?: boolean
  override_reason?: string
}

export async function apiCreateBudgetExpense(
  budgetId: string,
  payload: CreateBudgetExpensePayload,
): Promise<ApiBudgetExpense> {
  const res = await fetch(`${API_BASE}/budgets/${budgetId}/expenses`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to record expense'))
  }
  return res.json()
}

export async function apiReallocateBudget(payload: {
  source_budget_id: string
  recipient_user_id: string
  amount: number
  notes?: string
}): Promise<ApiBudgetAllocationLog> {
  const res = await fetch(`${API_BASE}/budgets/reallocate`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(extractDetail(err, 'Failed to reallocate budget'))
  }
  return res.json()
}
