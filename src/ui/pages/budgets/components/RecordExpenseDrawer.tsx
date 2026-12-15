import { useState } from 'react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import {
  apiCreateBudgetExpense,
  type ApiBudget,
  type ApiBudgetExpense,
} from '@/lib/budgets/budgets-service'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

export interface RecordExpenseDrawerProps {
  isOpen: boolean
  onClose: () => void
  onSaved: (expense: ApiBudgetExpense) => void
  budgets?: ApiBudget[]
  currentUserName?: string
}

export function RecordExpenseDrawer({
  isOpen,
  onClose,
  onSaved,
  budgets = [],
}: RecordExpenseDrawerProps) {
  const { lang } = useT()
  const activeBudgets = budgets.filter((b) => b.status === 'active')

  const [budgetId, setBudgetId] = useState('')
  const selectedBudgetId = budgetId || activeBudgets[0]?.id || ''
  const [category, setCategory] = useState('Transportation')
  const [amount, setAmount] = useState('')
  const [expenseDate, setExpenseDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [description, setDescription] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  if (!isOpen) return null

  const isDirty = Boolean(amount || description.trim())

  const handleSave = async () => {
    setError(null)
    const amountNum = parseFloat(amount)

    if (!selectedBudgetId) {
      setError(lang === 'ar' ? 'يرجى اختيار الميزانية' : 'Please select an active budget')
      return
    }
    if (isNaN(amountNum) || amountNum <= 0) {
      setError(lang === 'ar' ? 'المبلغ يجب أن يكون أكبر من صفر' : 'Amount must be greater than zero')
      return
    }
    if (!description.trim()) {
      setError(lang === 'ar' ? 'وصف النفقة مطلوب' : 'Expense description is required')
      return
    }

    setSaving(true)
    try {
      const created = await apiCreateBudgetExpense(selectedBudgetId, {
        amount: amountNum,
        expense_date: expenseDate,
        category,
        description: description.trim(),
      })
      showSuccessToast(
        lang === 'ar'
          ? `تم تسجيل النفقة (${created.amount} ج.م - ${created.status})`
          : `Expense recorded (${created.amount} EGP - ${created.status})`,
      )
      emitDataChanged('budgets', 'dashboard')
      onSaved(created)
      setAmount('')
      setDescription('')
      onClose()
    } catch (err) {
      const msg = showErrorToast(err, lang === 'ar' ? 'فشل تسجيل النفقة' : 'Failed to record expense')
      setError(msg)
    } finally {
      setSaving(false)
    }
  }

  const inputStyle = {
    padding: '8px 12px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft)',
    background: 'var(--surface-raised)',
    color: 'var(--heading-text)',
    fontSize: '13px',
    width: '100%',
    boxSizing: 'border-box' as const,
  }

  const labelStyle = {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '4px',
    fontSize: '12px',
    fontWeight: 600,
    color: 'var(--muted-text)',
  }

  return (
    <StandardModal
      isOpen={isOpen}
      isDirty={isDirty}
      title={lang === 'ar' ? 'تسجيل مطالبة نفقة جديدة' : 'Record Business Expense'}
      kicker="EXPENSE REIMBURSEMENT"
      onClose={onClose}
      size="md"
      closeDisabled={saving}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="button" onClick={handleSave} loading={saving} data-testid="submit-expense-btn">
            {lang === 'ar' ? 'تقديم المطالبة' : 'Submit Expense'}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        {error && <FieldError message={error} />}

        <label style={labelStyle}>
          {lang === 'ar' ? 'الميزانية' : 'Budget'} *
          <select
            style={inputStyle}
            value={selectedBudgetId}
            onChange={(e) => setBudgetId(e.target.value)}
            data-testid="expense-budget-select"
          >
            <option value="">{lang === 'ar' ? 'اختر ميزانية نشطة...' : 'Select active budget...'}</option>
            {activeBudgets.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} (Remaining: {b.remaining_amount} {b.currency})
              </option>
            ))}
          </select>
        </label>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'بند النفقة' : 'Expense Category'} *
            <select style={inputStyle} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="Transportation">{lang === 'ar' ? 'انتقالات وسفر' : 'Transportation'}</option>
              <option value="Business visits">{lang === 'ar' ? 'زيارات عمل وضيافة' : 'Business visits'}</option>
              <option value="Promotional activities">{lang === 'ar' ? 'أنشطة ترويجية' : 'Promotional activities'}</option>
              <option value="Operational expenses">{lang === 'ar' ? 'نفقات تشغيلية أخرى' : 'Operational expenses'}</option>
            </select>
          </label>

          <label style={labelStyle}>
            {lang === 'ar' ? 'المبلغ (ج.م)' : 'Amount (EGP)'} *
            <input
              type="number"
              min="1"
              style={inputStyle}
              data-testid="expense-amount-input"
              placeholder="1500"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </label>
        </div>

        <label style={labelStyle}>
          {lang === 'ar' ? 'تاريخ النفقة' : 'Expense Date'} *
          <input type="date" style={inputStyle} value={expenseDate} onChange={(e) => setExpenseDate(e.target.value)} />
        </label>

        <label style={labelStyle}>
          {lang === 'ar' ? 'الوصف وتفاصيل النشاط' : 'Description & Activity Purpose'} *
          <textarea
            style={{ ...inputStyle, minHeight: '60px', resize: 'vertical' }}
            data-testid="expense-desc-input"
            placeholder={lang === 'ar' ? 'أدخل الغرض وتفاصيل الفاتورة أو الانتقال...' : 'Provide travel purpose, attendees, or clinic meeting details...'}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
      </div>
    </StandardModal>
  )
}
