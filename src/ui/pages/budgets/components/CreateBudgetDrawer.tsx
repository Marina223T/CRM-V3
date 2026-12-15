import { useEffect, useState } from 'react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { apiCreateBudget, type ApiBudget } from '@/lib/budgets/budgets-service'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

export interface CreateBudgetDrawerProps {
  isOpen: boolean
  onClose: () => void
  onSaved: (budget: ApiBudget) => void
}

export function CreateBudgetDrawer({ isOpen, onClose, onSaved }: CreateBudgetDrawerProps) {
  const { lang } = useT()
  const today = new Date().toISOString().slice(0, 10)
  const monthEnd = new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0).toISOString().slice(0, 10)

  const [name, setName] = useState('')
  const [scopeType, setScopeType] = useState<'company' | 'business_unit' | 'territory' | 'rep'>('company')
  const [scopeId, setScopeId] = useState('')
  const [category, setCategory] = useState('Travel & Visits')
  const [status, setStatus] = useState<'draft' | 'active'>('active')
  const [periodStart, setPeriodStart] = useState(today)
  const [periodEnd, setPeriodEnd] = useState(monthEnd)
  const [allocatedAmount, setAllocatedAmount] = useState('')
  const [territories, setTerritories] = useState<Array<{ id: string; name: string }>>([])
  const [reps, setReps] = useState<Array<{ id: string; full_name: string }>>([])
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!isOpen) return
    void (async () => {
      try {
        const [tRes, uRes] = await Promise.all([
          fetch(`${API_BASE}/crm/territories?active_only=true`, { credentials: 'include' }),
          fetch(`${API_BASE}/admin/users?page=1&page_size=200`, { credentials: 'include' }),
        ])
        if (tRes.ok) {
          const td = await tRes.json()
          setTerritories(Array.isArray(td.items) ? td.items : [])
        }
        if (uRes.ok) {
          const ud = await uRes.json()
          const list = Array.isArray(ud.items) ? ud.items : Array.isArray(ud) ? ud : []
          setReps(list)
        }
      } catch {
        // non-blocking lookup
      }
    })()
  }, [isOpen])

  if (!isOpen) return null

  const isDirty = Boolean(name.trim() || allocatedAmount || scopeId.trim())

  const handleSave = async () => {
    setError(null)
    const amountNum = parseFloat(allocatedAmount)

    if (!name.trim()) {
      setError(lang === 'ar' ? 'اسم الميزانية مطلوب' : 'Budget name is required')
      return
    }
    if (isNaN(amountNum) || amountNum <= 0) {
      setError(lang === 'ar' ? 'المبلغ المخصص يجب أن يكون أكبر من صفر' : 'Allocated amount must be greater than zero')
      return
    }
    if (scopeType !== 'company' && !scopeId.trim()) {
      setError(lang === 'ar' ? 'يرجى تحديد الجهة المستهدفة' : `Target scope is required for ${scopeType}`)
      return
    }
    if (!periodStart || !periodEnd || periodEnd < periodStart) {
      setError(lang === 'ar' ? 'فترة الميزانية غير صالحة' : 'Period end must be on or after period start')
      return
    }

    setSaving(true)
    try {
      const created = await apiCreateBudget({
        name: name.trim(),
        scope_type: scopeType,
        scope_id: scopeType === 'company' ? null : scopeId.trim(),
        category: category.trim() || 'General',
        period_start: periodStart,
        period_end: periodEnd,
        amount_allocated: amountNum,
        currency: 'EGP',
        status,
      })
      showSuccessToast(
        lang === 'ar'
          ? `تم إنشاء الميزانية "${created.name}" (${created.status})`
          : `Budget "${created.name}" created (${created.status})`,
      )
      emitDataChanged('budgets', 'dashboard')
      onSaved(created)
      setName('')
      setAllocatedAmount('')
      setScopeId('')
      onClose()
    } catch (err) {
      const msg = showErrorToast(err, lang === 'ar' ? 'فشل إنشاء الميزانية' : 'Failed to create budget')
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
      title={lang === 'ar' ? 'إنشاء ميزانية جديدة' : 'Create New Budget'}
      kicker="BUDGET ALLOCATION"
      onClose={onClose}
      size="md"
      closeDisabled={saving}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="button" onClick={handleSave} loading={saving} data-testid="submit-budget-btn">
            {lang === 'ar' ? 'حفظ وتخصيص الميزانية' : 'Allocate Budget'}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        {error && <FieldError message={error} />}

        <label style={labelStyle}>
          {lang === 'ar' ? 'اسم الميزانية' : 'Budget Name'} *
          <input
            style={inputStyle}
            data-testid="budget-name-input"
            placeholder={lang === 'ar' ? 'مثال: ميزانية نفقات الربع الرابع' : 'e.g. Q4 Field Travel & Visits'}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'نطاق الميزانية' : 'Scope Type'}
            <select
              style={inputStyle}
              value={scopeType}
              onChange={(e) => {
                setScopeType(e.target.value as typeof scopeType)
                setScopeId('')
              }}
            >
              <option value="company">{lang === 'ar' ? 'الشركة بالكامل' : 'Company'}</option>
              <option value="business_unit">{lang === 'ar' ? 'وحدة الأعمال' : 'Business Unit'}</option>
              <option value="territory">{lang === 'ar' ? 'الإقليم' : 'Territory'}</option>
              <option value="rep">{lang === 'ar' ? 'مندوب' : 'Representative'}</option>
            </select>
          </label>

          <label style={labelStyle}>
            {lang === 'ar' ? 'الحالة' : 'Initial Status'}
            <select
              style={inputStyle}
              value={status}
              onChange={(e) => setStatus(e.target.value as 'draft' | 'active')}
              data-testid="budget-status-select"
            >
              <option value="active">{lang === 'ar' ? 'نشط' : 'Active'}</option>
              <option value="draft">{lang === 'ar' ? 'مسودة' : 'Draft'}</option>
            </select>
          </label>
        </div>

        {scopeType === 'territory' && (
          <label style={labelStyle}>
            {lang === 'ar' ? 'الإقليم' : 'Territory'} *
            <select style={inputStyle} value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
              <option value="">{lang === 'ar' ? 'اختر إقليماً...' : 'Select territory...'}</option>
              {territories.map((t) => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
          </label>
        )}

        {scopeType === 'rep' && (
          <label style={labelStyle}>
            {lang === 'ar' ? 'المندوب' : 'Representative'} *
            <select style={inputStyle} value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
              <option value="">{lang === 'ar' ? 'اختر مندوباً...' : 'Select representative...'}</option>
              {reps.map((r) => (
                <option key={r.id} value={r.id}>{r.full_name}</option>
              ))}
            </select>
          </label>
        )}

        {scopeType === 'business_unit' && (
          <label style={labelStyle}>
            {lang === 'ar' ? 'وحدة الأعمال' : 'Business Unit'} *
            <input
              style={inputStyle}
              value={scopeId}
              onChange={(e) => setScopeId(e.target.value)}
              placeholder="e.g. Pharma"
            />
          </label>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'البند / الفئة' : 'Category'} *
            <input
              style={inputStyle}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="Travel & Visits"
            />
          </label>

          <label style={labelStyle}>
            {lang === 'ar' ? 'المبلغ المخصص (ج.م)' : 'Allocated Amount (EGP)'} *
            <input
              type="number"
              min="1"
              style={inputStyle}
              data-testid="budget-amount-input"
              placeholder="50000"
              value={allocatedAmount}
              onChange={(e) => setAllocatedAmount(e.target.value)}
            />
          </label>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'تاريخ البداية' : 'Period Start'} *
            <input type="date" style={inputStyle} value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} />
          </label>
          <label style={labelStyle}>
            {lang === 'ar' ? 'تاريخ النهاية' : 'Period End'} *
            <input type="date" style={inputStyle} value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} />
          </label>
        </div>
      </div>
    </StandardModal>
  )
}
