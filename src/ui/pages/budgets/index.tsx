import { useState, useMemo, useEffect, useCallback } from 'react'
import {
  Wallet,
  Plus,
  Receipt,
  AlertTriangle,
  Check,
  X,
  FileText,
  TrendingUp,
  PieChart,
  BarChart2,
  Calendar,
  Building,
  User,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Modal } from '@/ui/design-system/components/Modal'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Toast } from '@/ui/design-system/components/Toast'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import {
  fetchBudgetsOverview,
  apiVoidBudgetExpense,
  apiReallocateBudget,
  type ApiBudgetOverview,
} from '@/lib/budgets/budgets-service'
import { targetsApi } from '@/lib/targets/targets-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { emitDataChanged, showErrorToast } from '@/lib/feedback/mutation-feedback'
import type { ExpenseRecord } from '@/types/domain'
import { CreateBudgetDrawer } from './components/CreateBudgetDrawer'
import { RecordExpenseDrawer } from './components/RecordExpenseDrawer'

export interface BudgetsPageProps {
  role?: import('@/lib/auth/types').UserRole | string
  currentUserName?: string
}

export default function BudgetsPage({
  role = 'admin',
  currentUserName = 'Alex Morgan',
}: BudgetsPageProps) {
  const { lang } = useT()
  const isManager = role === 'admin' || role === 'business_unit_manager' || role === 'first_line_manager'

  const [overview, setOverview] = useState<ApiBudgetOverview | null>(null)

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchBudgetsOverview()
      setOverview(data)
    } catch (err) {
      showErrorToast(err, lang === 'ar' ? 'تعذر تحميل الميزانيات' : 'Failed to load budgets')
    }
  }, [lang])

  useEffect(() => {
    let active = true
    fetchBudgetsOverview()
      .then((data) => {
        if (active) setOverview(data)
      })
      .catch((err) => {
        if (active) showErrorToast(err, lang === 'ar' ? 'تعذر تحميل الميزانيات' : 'Failed to load budgets')
      })
    return () => {
      active = false
    }
  }, [role, loadOverview, lang])

  useLiveRefresh(['budgets'], loadOverview)

  const budgets = useMemo(
    () =>
      (overview?.budgets || []).map((b) => ({
        id: b.id,
        name: b.name,
        category: b.category,
        type: (b.scope_type === 'rep' ? 'employee' : b.scope_type === 'territory' ? 'territory' : b.scope_type === 'bum' ? 'activity' : 'company') as 'employee' | 'territory' | 'activity' | 'company',
        targetEntity: b.scope_name || b.scope_id || 'Company',
        scopeId: b.scope_id || '',
        allocatedAmount: Number(b.amount_allocated),
        allocatedToChildren: Number(b.allocated_to_children || 0),
        unallocatedAmount: Number(b.unallocated_amount ?? b.remaining_amount),
        spent: Number(b.spent_amount),
        remaining: Number(b.remaining_amount),
        pctUsed: Number(b.pct_used),
        period: `${b.period_start} – ${b.period_end}`,
        notes: b.notes || undefined,
        parentBudgetId: b.parent_budget_id || undefined,
        status: b.status,
      })),
    [overview]
  )
  const expenses = useMemo(
    () =>
      (overview?.recent_expenses || []).map((e) => ({
        id: e.id,
        budgetId: e.budget_id,
        budgetName: e.budget_name || '',
        employeeName: e.created_by_name || 'User',
        territory: '',
        category: e.category,
        amount: Number(e.amount),
        date: e.expense_date,
        description: e.description,
        notes: e.void_reason || '',
        rejectionReason: e.void_reason || undefined,
        relatedVisitClient: e.reference_id || undefined,
        attachmentName: undefined as string | undefined,
        status: (e.status === 'voided' ? 'Rejected' : 'Approved') as 'Pending' | 'Approved' | 'Rejected',
      })),
    [overview]
  )

  const [activeTab, setActiveTab] = useState<'allocation' | 'expenses' | 'history' | 'reports'>('allocation')
  const [createBudgetOpen, setCreateBudgetOpen] = useState(false)
  const [recordExpenseOpen, setRecordExpenseOpen] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  // Reallocation modal state
  const [reallocSourceBudget, setReallocSourceBudget] = useState<(typeof budgets)[number] | null>(null)
  const [reallocRecipientId, setReallocRecipientId] = useState('')
  const [reallocAmount, setReallocAmount] = useState('')
  const [reallocNotes, setReallocNotes] = useState('')
  const [reallocError, setReallocError] = useState<string | null>(null)
  const [reallocSaving, setReallocSaving] = useState(false)
  const [eligibleRecipients, setEligibleRecipients] = useState<Array<{ id: string; name: string }>>([])

  const openReallocateModal = (b: (typeof budgets)[number]) => {
    setReallocSourceBudget(b)
    setReallocRecipientId('')
    setReallocAmount('')
    setReallocNotes('')
    setReallocError(null)
    targetsApi
      .getScopeOptions()
      .then((opts) => {
        const list = [...(opts.flms || []), ...(opts.reps || [])].filter((u) => u.id !== b.scopeId)
        setEligibleRecipients(list.map((u) => ({ id: u.id, name: u.name })))
      })
      .catch(() => {})
  }

  const handleConfirmReallocate = async () => {
    if (!reallocSourceBudget) return
    setReallocError(null)
    const amt = parseFloat(reallocAmount)
    if (!reallocRecipientId) {
      setReallocError(lang === 'ar' ? 'يرجى اختيار الموظف المستلم' : 'Please select a recipient employee.')
      return
    }
    if (isNaN(amt) || amt <= 0) {
      setReallocError(lang === 'ar' ? 'المبلغ يجب أن يكون أكبر من صفر' : 'Reallocation amount must be greater than zero.')
      return
    }
    if (amt > reallocSourceBudget.remaining) {
      setReallocError(
        lang === 'ar'
          ? `لا يمكن إعادة تخصيص ${amt}. المتاح غير المنصرف هو ${reallocSourceBudget.remaining} فقط.`
          : `Cannot reallocate ${amt}. Only ${reallocSourceBudget.remaining} is unspent and available.`,
      )
      return
    }
    setReallocSaving(true)
    try {
      await apiReallocateBudget({
        source_budget_id: reallocSourceBudget.id,
        recipient_user_id: reallocRecipientId,
        amount: amt,
        notes: reallocNotes.trim() || undefined,
      })
      await loadOverview()
      emitDataChanged('budgets', 'dashboard')
      setReallocSourceBudget(null)
      notify(lang === 'ar' ? 'تمت إعادة توزيع الرصيد المتاح بنجاح' : 'Available budget reallocated successfully')
    } catch (err) {
      setReallocError((err as Error).message)
    } finally {
      setReallocSaving(false)
    }
  }

  // Rejection modal state
  const [rejectExpenseId, setRejectExpenseId] = useState<string | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectError, setRejectError] = useState<string | null>(null)

  // Status filter for expenses
  const [expenseStatusFilter, setExpenseStatusFilter] = useState<'all' | 'Pending' | 'Approved' | 'Rejected'>('all')

  const notify = (msg: string) => {
    setToastMessage(msg)
    window.setTimeout(() => setToastMessage(null), 3000)
  }

  // Dashboard Aggregates
  const metrics = useMemo(
    () => ({
      totalAllocated: Number(overview?.total_assigned ?? overview?.total_allocated ?? 0),
      totalAllocatedToTeam: Number(overview?.total_allocated_to_team ?? 0),
      unallocatedAmount: Number(overview?.unallocated_amount ?? 0),
      totalSpent: Number(overview?.total_spent || 0),
      remainingBudget: Number(overview?.total_remaining || 0),
      utilizationPct: Number(overview?.pct_used || 0),
      pendingExpenses: 0,
    }),
    [overview]
  )
  const alerts = useMemo(
    () =>
      budgets
        .filter((b) => b.pctUsed >= 80)
        .map((b) => ({
          id: b.id,
          budgetId: b.id,
          severity: (b.pctUsed >= 100 ? 'critical' : 'warning') as 'critical' | 'warning',
          message: `${b.name}: ${b.pctUsed}% used`,
        })),
    [budgets]
  )

  // Filtered Expenses
  const displayedExpenses = useMemo(() => {
    let list = expenses
    if (role === 'rep') {
      list = list.filter((e) => e.employeeName.toLowerCase() === currentUserName.toLowerCase())
    }
    if (expenseStatusFilter !== 'all') {
      list = list.filter((e) => e.status === expenseStatusFilter)
    }
    return list
  }, [expenses, role, currentUserName, expenseStatusFilter])

  // Reports data
  const empSpending = useMemo(() => [] as { name: string; total: number }[], [])
  const catSpending = useMemo(() => [] as { category: string; spent: number }[], [])
  const terSpending = useMemo(() => [] as { territory: string; spent: number }[], [])

  const handleApproveExpense = (_id: string) => {
    notify(lang === 'ar' ? 'النفقات ترحّل مباشرة عند التسجيل' : 'Expenses are posted immediately on creation')
  }

  const handleConfirmReject = async () => {
    if (!rejectExpenseId) return
    if (!rejectReason.trim()) {
      setRejectError(lang === 'ar' ? 'سبب الإلغاء مطلوب' : 'Void reason is required')
      return
    }
    try {
      await apiVoidBudgetExpense(rejectExpenseId, rejectReason.trim())
      await loadOverview()
      setRejectExpenseId(null)
      setRejectReason('')
      setRejectError(null)
      notify(lang === 'ar' ? 'تم إلغاء النفقة وحفظ السبب' : 'Expense voided with reason')
    } catch (err) {
      setRejectError((err as Error).message)
    }
  }

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <Wallet /> {lang === 'ar' ? 'الميزانيات والنفقات' : 'BUDGET & EXPENSES'}
          </span>
          <h1>{lang === 'ar' ? 'إدارة الميزانية ومتابعة النفقات' : 'Budget & Expense Management'}</h1>
          <p className="story">
            {lang === 'ar'
              ? 'مراقبة الميزانيات التقديرية ومقارنتها بالإنفاق الفعلي ومراجعة مطالبات الموظفين.'
              : 'Monitor planned budgets versus actual expenditures, control limits, and review claims.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          {isManager && (
            <Button variant="secondary" onClick={() => setCreateBudgetOpen(true)}>
              <Plus data-icon="inline-start" /> {lang === 'ar' ? 'تخصيص ميزانية' : 'Allocate Budget'}
            </Button>
          )}
          <Button variant="primary" onClick={() => setRecordExpenseOpen(true)}>
            <Receipt data-icon="inline-start" /> {lang === 'ar' ? 'تسجيل نفقة' : 'Record Expense'}
          </Button>
        </div>
      </div>

      {/* KPI Capsules / Budget Dashboard */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '14px',
          marginTop: '24px',
        }}
      >
        <div className="panel" style={{ padding: '16px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
            {lang === 'ar' ? 'إجمالي الميزانية المخصصة' : 'Total Allocated Budget'}
          </span>
          <div style={{ fontSize: '22px', fontWeight: 700, margin: '6px 0 2px' }}>
            {formatCurrency(metrics.totalAllocated, 'EGP', lang)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {budgets.length} {lang === 'ar' ? 'ميزانيات معتمدة' : 'budgets'}
            {isManager && ` · ${lang === 'ar' ? 'موزع:' : 'Allocated:'} ${formatCurrency(metrics.totalAllocatedToTeam, 'EGP', lang)} · ${lang === 'ar' ? 'غير موزع:' : 'Unallocated:'} ${formatCurrency(metrics.unallocatedAmount, 'EGP', lang)}`}
          </span>
        </div>

        <div className="panel" style={{ padding: '16px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
            {lang === 'ar' ? 'إجمالي المنصرف الفعلي' : 'Total Actual Spent'}
          </span>
          <div style={{ fontSize: '22px', fontWeight: 700, color: 'var(--heading-text)', margin: '6px 0 2px' }}>
            {formatCurrency(metrics.totalSpent, 'EGP', lang)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {metrics.utilizationPct}% {lang === 'ar' ? 'نسبة الاستهلاك الإجمالية' : 'overall utilization'}
          </span>
        </div>

        <div className="panel" style={{ padding: '16px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
            {lang === 'ar' ? 'المتبقي من الميزانية' : 'Remaining Budget'}
          </span>
          <div
            style={{
              fontSize: '22px',
              fontWeight: 700,
              color: metrics.remainingBudget > 0 ? '#059669' : '#dc2626',
              margin: '6px 0 2px',
            }}
          >
            {formatCurrency(metrics.remainingBudget, 'EGP', lang)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'متاح حتى نهاية الفترة' : 'available through end of cycle'}
          </span>
        </div>

        <div className="panel" style={{ padding: '16px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
            {lang === 'ar' ? 'مطالبات قيد المراجعة' : 'Pending Expenses'}
          </span>
          <div style={{ fontSize: '22px', fontWeight: 700, color: 'var(--amber-text, #d97706)', margin: '6px 0 2px' }}>
            {formatCurrency(metrics.pendingExpenses, 'EGP', lang)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {expenses.filter((e) => e.status === 'Pending').length} {lang === 'ar' ? 'مطالبات تحتاج موافقة' : 'claims awaiting approval'}
          </span>
        </div>
      </div>

      {/* 5. Budget Alerts: Warning (>=80%) and Overspending (>100%) */}
      {alerts.length > 0 && (
        <div style={{ marginTop: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {alerts.map((alt) => (
            <div
              key={alt.budgetId}
              style={{
                padding: '12px 16px',
                borderRadius: '10px',
                background: alt.severity === 'critical' ? 'rgba(239, 68, 68, 0.1)' : 'rgba(245, 158, 11, 0.1)',
                border: `1px solid ${alt.severity === 'critical' ? 'rgba(239, 68, 68, 0.3)' : 'rgba(245, 158, 11, 0.3)'}`,
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
              }}
            >
              <AlertTriangle
                style={{
                  color: alt.severity === 'critical' ? 'var(--rose-text, #dc2626)' : 'var(--amber-text, #d97706)',
                  width: '20px',
                  height: '20px',
                  flexShrink: 0,
                }}
              />
              <div style={{ flex: 1 }}>
                <strong
                  style={{
                    fontSize: '13px',
                    color: alt.severity === 'critical' ? 'var(--rose-text, #dc2626)' : 'var(--amber-text, #b45309)',
                    display: 'block',
                  }}
                >
                  {alt.severity === 'critical'
                    ? (lang === 'ar' ? 'تنبيه تجاوز الميزانية (تجاوز 100%)' : 'Critical: Budget Exceeded')
                    : (lang === 'ar' ? 'تحذير: اقتراب استهلاك الميزانية (أكثر من 80%)' : 'Warning: Approaching Budget Limit')}
                </strong>
                <span style={{ fontSize: '12px', color: 'var(--heading-text)' }}>
                  {alt.message}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Navigation Sub-Tabs */}
      <div style={{ display: 'flex', gap: '8px', margin: '24px 0 16px' }}>
        <button
          type="button"
          onClick={() => setActiveTab('allocation')}
          style={{
            padding: '8px 16px',
            borderRadius: '20px',
            border: activeTab === 'allocation' ? '1px solid #2563eb' : '1px solid var(--border-soft)',
            background: activeTab === 'allocation' ? 'rgba(37, 99, 235, 0.1)' : 'var(--surface)',
            color: activeTab === 'allocation' ? '#2563eb' : 'var(--muted-text)',
            fontWeight: 600,
            fontSize: '13px',
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <Wallet size={15} />
          {lang === 'ar' ? 'تخصيص الميزانيات' : 'Budget Allocations'} ({budgets.length})
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('expenses')}
          style={{
            padding: '8px 16px',
            borderRadius: '20px',
            border: activeTab === 'expenses' ? '1px solid #059669' : '1px solid var(--border-soft)',
            background: activeTab === 'expenses' ? 'rgba(16, 185, 129, 0.1)' : 'var(--surface)',
            color: activeTab === 'expenses' ? '#059669' : 'var(--muted-text)',
            fontWeight: 600,
            fontSize: '13px',
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <Receipt size={15} />
          {lang === 'ar' ? 'مطالبات النفقات' : 'Expense Claims'} ({displayedExpenses.length})
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('history')}
          style={{
            padding: '8px 16px',
            borderRadius: '20px',
            border: activeTab === 'history' ? '1px solid #0284c7' : '1px solid var(--border-soft)',
            background: activeTab === 'history' ? 'rgba(2, 132, 199, 0.1)' : 'var(--surface)',
            color: activeTab === 'history' ? '#0284c7' : 'var(--muted-text)',
            fontWeight: 600,
            fontSize: '13px',
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <TrendingUp size={15} />
          {lang === 'ar' ? 'سجل التخصيصات' : 'Allocation History'} ({overview?.allocations_history?.length ?? 0})
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('reports')}
          style={{
            padding: '8px 16px',
            borderRadius: '20px',
            border: activeTab === 'reports' ? '1px solid #7c3aed' : '1px solid var(--border-soft)',
            background: activeTab === 'reports' ? 'rgba(147, 51, 234, 0.1)' : 'var(--surface)',
            color: activeTab === 'reports' ? '#7c3aed' : 'var(--muted-text)',
            fontWeight: 600,
            fontSize: '13px',
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <BarChart2 size={15} />
          {lang === 'ar' ? 'تقارير الإنفاق الفعلي والمخطط' : 'Expenditure Reports'}
        </button>
      </div>

      {/* TAB 1: BUDGET ALLOCATIONS */}
      {activeTab === 'allocation' && (
        <div style={{ marginTop: '16px' }}>
          {budgets.length === 0 ? (
            <EmptyState message={lang === 'ar' ? 'لا توجد ميزانيات مخصصة حالياً.' : 'No budgets allocated yet.'} />
          ) : (
            <div className="collection-list">
              {budgets.map((b) => {
              const spent = b.spent
              const pct = b.pctUsed
              const isOver = spent > b.allocatedAmount

              return (
                <div
                  key={b.id}
                  className="collection-card"
                  style={{
                    padding: '16px 20px',
                    borderRadius: '12px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '10px',
                    marginBottom: '12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                        <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--link-text, var(--ocean))' }}>
                          {b.id}
                        </span>
                        <strong style={{ fontSize: '15px' }}>{b.name}</strong>
                      </div>
                      <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        🎯 {b.type.toUpperCase()}: {b.targetEntity} · ⏱️ {b.period.toUpperCase()}
                      </span>
                    </div>

                    <div style={{ textAlign: 'end' }}>
                      <strong style={{ fontSize: '16px', display: 'block' }}>
                        {formatCurrency(b.allocatedAmount, 'EGP', lang)}
                      </strong>
                      <span style={{ fontSize: '12px', color: isOver ? 'var(--rose-text, #dc2626)' : 'var(--muted-text)', fontWeight: 600 }}>
                        {spent.toLocaleString()} EGP {lang === 'ar' ? 'منصرف' : 'spent'} ({pct}%)
                      </span>
                    </div>
                  </div>

                  {/* Progress Bar */}
                  <div
                    style={{
                      height: '6px',
                      borderRadius: '3px',
                      background: 'var(--surface-raised)',
                      overflow: 'hidden',
                      position: 'relative',
                    }}
                  >
                    <div
                      style={{
                        height: '100%',
                        width: `${Math.min(pct, 100)}%`,
                        background: isOver ? '#dc2626' : pct >= 80 ? '#d97706' : '#2563eb',
                        borderRadius: '3px',
                      }}
                    />
                  </div>

                  {b.notes && (
                    <div style={{ fontSize: '12px', color: 'var(--muted-text)', fontStyle: 'italic' }}>
                      &ldquo;{b.notes}&rdquo;
                    </div>
                  )}

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginTop: '4px' }}>
                    <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                      {lang === 'ar' ? 'المتاح:' : 'Available:'} <strong>{formatCurrency(b.remaining, 'EGP', lang)}</strong>
                      {b.type !== 'employee' && ` · ${lang === 'ar' ? 'غير موزع:' : 'Unallocated:'} ${formatCurrency(b.unallocatedAmount, 'EGP', lang)}`}
                    </span>
                    {isManager && b.type === 'employee' && b.remaining > 0 && (
                      <Button variant="secondary" onClick={() => openReallocateModal(b)} style={{ padding: '4px 10px', fontSize: '12px' }}>
                        {lang === 'ar' ? 'إعادة توزيع المتاح' : 'Reallocate Available'}
                      </Button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
          )}
        </div>
      )}

      {/* TAB 2: EXPENSE CLAIMS & APPROVAL WORKFLOW */}
      {activeTab === 'expenses' && (
        <div style={{ marginTop: '16px' }}>
          {/* Status filter chips */}
          <div style={{ display: 'flex', gap: '8px', marginBottom: '14px' }}>
            {(['all', 'Pending', 'Approved', 'Rejected'] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setExpenseStatusFilter(st)}
                style={{
                  padding: '4px 12px',
                  borderRadius: '16px',
                  border: expenseStatusFilter === st ? '1px solid var(--accent-primary, #2563eb)' : '1px solid var(--border-soft)',
                  background: expenseStatusFilter === st ? 'rgba(37, 99, 235, 0.1)' : 'var(--surface)',
                  color: expenseStatusFilter === st ? 'var(--accent-primary, #2563eb)' : 'var(--muted-text)',
                  fontSize: '12px',
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                {st === 'all' ? (lang === 'ar' ? 'الكل' : 'All') : st}
              </button>
            ))}
          </div>

          <div className="collection-list">
            {displayedExpenses.length > 0 ? (
              displayedExpenses.map((exp) => (
                <div
                  key={exp.id}
                  className="collection-item"
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '14px 18px',
                  }}
                >
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                      <strong>{exp.employeeName}</strong>
                      <span
                        style={{
                          fontSize: '11px',
                          padding: '1px 6px',
                          borderRadius: '4px',
                          background: 'var(--surface-raised)',
                          color: 'var(--muted-text)',
                          fontWeight: 600,
                        }}
                      >
                        {exp.category}
                      </span>
                      <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                        📍 {exp.territory}
                      </span>
                    </div>

                    <div style={{ fontSize: '12px', color: 'var(--heading-text)', marginBottom: '2px' }}>
                      {exp.description}
                    </div>

                    <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                      📅 {formatDate(exp.date, lang)}
                      {exp.relatedVisitClient && ` · 🏥 ${exp.relatedVisitClient}`}
                      {exp.attachmentName && ` · 📎 ${exp.attachmentName}`}
                    </div>

                    {exp.status === 'Rejected' && exp.rejectionReason && (
                      <div style={{ fontSize: '11px', color: 'var(--rose-text, #dc2626)', marginTop: '4px' }}>
                        {lang === 'ar' ? 'سبب الرفض: ' : 'Rejection Reason: '}{exp.rejectionReason}
                      </div>
                    )}
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
                    <strong style={{ fontSize: '15px' }}>
                      {formatCurrency(exp.amount, 'EGP', lang)}
                    </strong>

                    <StatusPill status={exp.status} />

                    {/* Manager Approval/Rejection buttons for Pending claims */}
                    {isManager && exp.status === 'Pending' && (
                      <div style={{ display: 'flex', gap: '6px' }}>
                        <Button
                          variant="secondary"
                          style={{ height: '28px', padding: '0 8px', fontSize: '12px' }}
                          onClick={() => {
                            setRejectExpenseId(exp.id)
                            setRejectReason('')
                            setRejectError(null)
                          }}
                        >
                          <X size={13} /> {lang === 'ar' ? 'رفض' : 'Reject'}
                        </Button>
                        <Button
                          variant="primary"
                          style={{ height: '28px', padding: '0 8px', fontSize: '12px' }}
                          onClick={() => handleApproveExpense(exp.id)}
                        >
                          <Check size={13} /> {lang === 'ar' ? 'موافقة' : 'Approve'}
                        </Button>
                      </div>
                    )}
                  </div>
                </div>
              ))
            ) : (
              <EmptyState message={lang === 'ar' ? 'لا توجد مطالبات نفقات مطابقة.' : 'No expense claims match this filter.'} />
            )}
          </div>
        </div>
      )}

      {/* TAB 3: ALLOCATION & REALLOCATION HISTORY */}
      {activeTab === 'history' && (
        <div style={{ marginTop: '16px' }}>
          {(overview?.allocations_history?.length ?? 0) === 0 ? (
            <EmptyState message={lang === 'ar' ? 'لا يوجد سجل تخصيصات حتى الآن.' : 'No allocation or reallocation history yet.'} />
          ) : (
            <div className="collection-list">
              {(overview?.allocations_history || []).map((a) => (
                <div key={a.id} className="collection-item" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <StatusPill status={a.action_type === 'reallocate' ? 'Reallocated' : 'Allocated'} />
                      <strong style={{ fontSize: '14px' }}>{formatCurrency(Number(a.amount), 'EGP', lang)}</strong>
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
                      {lang === 'ar' ? 'من:' : 'From:'} {a.source_user_name || a.source_budget_name || 'Parent Budget'} →{' '}
                      {lang === 'ar' ? 'إلى:' : 'To:'} {a.recipient_user_name || a.target_budget_name || 'Employee'}
                    </div>
                  </div>
                  <div style={{ textAlign: 'end', fontSize: '12px', color: 'var(--muted-text)' }}>
                    <div>{formatDate(a.created_at, lang)}</div>
                    {a.actor_name && <div>{lang === 'ar' ? 'بواسطة:' : 'By:'} {a.actor_name}</div>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 4: BUDGET REPORTS */}
      {activeTab === 'reports' && (
        <div style={{ marginTop: '16px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {/* Spending by Category & Territory Grids */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '16px' }}>
            {/* By Category */}
            <div className="panel" style={{ padding: '16px' }}>
              <h4 style={{ margin: '0 0 12px', fontSize: '14px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <PieChart size={16} /> {lang === 'ar' ? 'الإنفاق الفعلي حسب البند' : 'Spending by Category'}
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {catSpending.length > 0 ? (
                  (() => {
                    const totalCat = catSpending.reduce((s, x) => s + x.spent, 0)
                    return catSpending.map((c) => {
                      const pct = totalCat > 0 ? Math.round((c.spent / totalCat) * 100) : 0
                      return (
                        <div key={c.category} style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                            <span style={{ color: 'var(--muted-text)', fontWeight: 500 }}>{c.category}</span>
                            <span style={{ fontWeight: 600 }}>
                              {formatCurrency(c.spent, 'EGP', lang)}{' '}
                              <span style={{ fontSize: '11px', color: 'var(--muted-text)', fontWeight: 400 }}>({pct}%)</span>
                            </span>
                          </div>
                          <div style={{ height: '6px', borderRadius: '3px', background: 'var(--surface-raised)', overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${pct}%`, background: '#7c3aed', borderRadius: '3px' }} />
                          </div>
                        </div>
                      )
                    })
                  })()
                ) : (
                  <EmptyState message={lang === 'ar' ? 'لا توجد بيانات إنفاق' : 'No spending data'} />
                )}
              </div>
            </div>

            {/* By Territory */}
            <div className="panel" style={{ padding: '16px' }}>
              <h4 style={{ margin: '0 0 12px', fontSize: '14px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Building size={16} /> {lang === 'ar' ? 'الإنفاق الفعلي حسب المنطقة' : 'Spending by Territory'}
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {terSpending.length > 0 ? (
                  (() => {
                    const totalTer = terSpending.reduce((s, x) => s + x.spent, 0)
                    return terSpending.map((t) => {
                      const pct = totalTer > 0 ? Math.round((t.spent / totalTer) * 100) : 0
                      return (
                        <div key={t.territory} style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                            <span style={{ color: 'var(--muted-text)', fontWeight: 500 }}>{t.territory}</span>
                            <span style={{ fontWeight: 600 }}>
                              {formatCurrency(t.spent, 'EGP', lang)}{' '}
                              <span style={{ fontSize: '11px', color: 'var(--muted-text)', fontWeight: 400 }}>({pct}%)</span>
                            </span>
                          </div>
                          <div style={{ height: '6px', borderRadius: '3px', background: 'var(--surface-raised)', overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${pct}%`, background: '#0284c7', borderRadius: '3px' }} />
                          </div>
                        </div>
                      )
                    })
                  })()
                ) : (
                  <EmptyState message={lang === 'ar' ? 'لا توجد بيانات إنفاق' : 'No spending data'} />
                )}
              </div>
            </div>
          </div>

          {/* Planned vs Actual Table */}
          <div className="panel" style={{ padding: '16px' }}>
            <h4 style={{ margin: '0 0 12px', fontSize: '14px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <TrendingUp size={16} /> {lang === 'ar' ? 'مقارنة الميزانية المخططة مقابل الإنفاق الفعلي' : 'Planned vs Actual Expenditure Breakdown'}
            </h4>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'start' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-soft)', color: 'var(--muted-text)' }}>
                    <th style={{ padding: '8px 10px', textAlign: 'start' }}>Target Entity / Budget</th>
                    <th style={{ padding: '8px 10px', textAlign: 'start' }}>Type</th>
                    <th style={{ padding: '8px 10px', textAlign: 'end' }}>Planned (EGP)</th>
                    <th style={{ padding: '8px 10px', textAlign: 'end' }}>Actual Spent (EGP)</th>
                    <th style={{ padding: '8px 10px', textAlign: 'end' }}>Variance</th>
                    <th style={{ padding: '8px 10px', textAlign: 'end' }}>Utilization</th>
                  </tr>
                </thead>
                <tbody>
                  {budgets.map((b) => {
                    const spent = expenses
                      .filter((e) => {
                        if (e.status !== 'Approved') return false
                        if (b.type === 'employee') return e.employeeName.toLowerCase() === b.targetEntity.toLowerCase()
                        if (b.type === 'territory') return e.territory.toLowerCase() === b.targetEntity.toLowerCase()
                        if (b.type === 'activity') return e.category.toLowerCase().includes('promotional')
                        return true
                      })
                      .reduce((sum, e) => sum + e.amount, 0)

                    const variance = b.allocatedAmount - spent
                    const pct = b.allocatedAmount > 0 ? Math.round((spent / b.allocatedAmount) * 100) : 0

                    return (
                      <tr key={b.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                        <td style={{ padding: '10px' }}>
                          <strong>{b.name}</strong>
                          <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted-text)' }}>
                            {b.targetEntity}
                          </span>
                        </td>
                        <td style={{ padding: '10px', color: 'var(--muted-text)' }}>{b.type}</td>
                        <td style={{ padding: '10px', textAlign: 'end' }}>{b.allocatedAmount.toLocaleString()}</td>
                        <td style={{ padding: '10px', textAlign: 'end' }}>{spent.toLocaleString()}</td>
                        <td
                          style={{
                            padding: '10px',
                            textAlign: 'end',
                            fontWeight: 600,
                            color: variance >= 0 ? '#059669' : '#dc2626',
                          }}
                        >
                          {variance >= 0 ? `+${variance.toLocaleString()}` : variance.toLocaleString()}
                        </td>
                        <td style={{ padding: '10px', textAlign: 'end', fontWeight: 600 }}>{pct}%</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Create Budget Drawer */}
      <CreateBudgetDrawer
        isOpen={createBudgetOpen}
        onClose={() => setCreateBudgetOpen(false)}
        role={role}
        availableParentBudgets={overview?.budgets || []}
        onSaved={() => {
          void loadOverview()
        }}
      />

      {/* Record Expense Drawer */}
      <RecordExpenseDrawer
        isOpen={recordExpenseOpen}
        onClose={() => setRecordExpenseOpen(false)}
        budgets={overview?.budgets || []}
        onSaved={() => {
          void loadOverview()
        }}
        currentUserName={currentUserName}
      />

      {/* Reject Expense Notes Modal */}
      <Modal isOpen={Boolean(rejectExpenseId)} onClose={() => setRejectExpenseId(null)}>
        <div style={{ padding: '24px' }}>
          <h3 style={{ margin: '0 0 10px', fontSize: '16px' }}>
            {lang === 'ar' ? 'رفض مطالبة النفقة' : 'Reject Expense Claim'}
          </h3>
          {rejectError && <FieldError message={rejectError} />}
          <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', margin: '10px 0 6px' }}>
            {lang === 'ar' ? 'سبب الرفض والملاحظات الإدارية' : 'Rejection Reason / Notes'} *
          </label>
          <textarea
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '8px 12px',
              borderRadius: '8px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface-raised)',
              fontSize: '13px',
              color: 'var(--heading-text)',
              minHeight: '70px',
              resize: 'vertical',
            }}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder={lang === 'ar' ? 'أدخل ملاحظات الرفض الإداري...' : 'Provide notes detailing why this claim is rejected...'}
            autoFocus
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '16px' }}>
            <Button variant="secondary" onClick={() => setRejectExpenseId(null)}>
              {lang === 'ar' ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button variant="primary" onClick={handleConfirmReject}>
              {lang === 'ar' ? 'تأكيد الرفض' : 'Confirm Reject'}
            </Button>
          </div>
        </div>
      </Modal>

      {/* Reallocate Budget Modal */}
      <Modal isOpen={Boolean(reallocSourceBudget)} onClose={() => setReallocSourceBudget(null)}>
        <div style={{ padding: '24px' }}>
          <h3 style={{ margin: '0 0 10px', fontSize: '16px' }}>
            {lang === 'ar' ? 'إعادة توزيع الرصيد المتاح' : 'Reallocate Available Budget'}
          </h3>
          {reallocSourceBudget && (
            <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginBottom: '12px' }}>
              {lang === 'ar' ? 'المصدر:' : 'Source:'} <strong>{reallocSourceBudget.targetEntity}</strong> ·{' '}
              {lang === 'ar' ? 'المخصص:' : 'Allocated:'} {formatCurrency(reallocSourceBudget.allocatedAmount, 'EGP', lang)} ·{' '}
              {lang === 'ar' ? 'المنصرف:' : 'Spent:'} {formatCurrency(reallocSourceBudget.spent, 'EGP', lang)} ·{' '}
              {lang === 'ar' ? 'المتاح:' : 'Available:'} <strong>{formatCurrency(reallocSourceBudget.remaining, 'EGP', lang)}</strong>
            </div>
          )}
          {reallocError && <FieldError message={reallocError} />}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: '10px' }}>
            <select
              value={reallocRecipientId}
              onChange={(e) => setReallocRecipientId(e.target.value)}
              style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}
            >
              <option value="">{lang === 'ar' ? '— اختر الموظف المستلم —' : '— Select recipient employee —'}</option>
              {eligibleRecipients.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.name}
                </option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={reallocAmount}
              onChange={(e) => setReallocAmount(e.target.value)}
              placeholder={lang === 'ar' ? `المبلغ (الحد الأقصى ${reallocSourceBudget?.remaining ?? 0})` : `Amount (max ${reallocSourceBudget?.remaining ?? 0})`}
              style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}
            />
            <input
              type="text"
              value={reallocNotes}
              onChange={(e) => setReallocNotes(e.target.value)}
              placeholder={lang === 'ar' ? 'ملاحظات (اختياري)' : 'Notes (optional)'}
              style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '16px' }}>
            <Button variant="secondary" onClick={() => setReallocSourceBudget(null)} disabled={reallocSaving}>
              {lang === 'ar' ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button variant="primary" onClick={handleConfirmReallocate} loading={reallocSaving}>
              {lang === 'ar' ? 'تأكيد إعادة التوزيع' : 'Confirm Reallocation'}
            </Button>
          </div>
        </div>
      </Modal>

      {toastMessage && <Toast message={toastMessage} />}
    </section>
  )
}
