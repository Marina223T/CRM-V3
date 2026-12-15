const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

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
  scope_type: 'company' | 'business_unit' | 'territory' | 'rep'
  scope_id?: string | null
  category: string
  amount_allocated: string
  spent_amount: string
  remaining_amount: string
  pct_used: string
  currency: string
  status: 'draft' | 'active' | 'closed'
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

export interface ApiBudgetOverview {
  total_allocated: string
  total_spent: string
  total_remaining: string
  pct_used: string
  active_budgets_count: number
  budgets: ApiBudget[]
  recent_expenses: ApiBudgetExpense[]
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
  scope_type: 'company' | 'business_unit' | 'territory' | 'rep'
  scope_id?: string | null
  category: string
  amount_allocated: number
  currency?: string
  status?: 'draft' | 'active' | 'closed'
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
