'use client'

import { useState, useEffect } from 'react'
import { Target, User, Calendar, X } from 'lucide-react'
import { Modal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import { getSystemNow } from '@/lib/dateUtils'
import { productService, type ProductItem } from '@/lib/products/product-service'
import { targetsApi } from '@/lib/targets/targets-service'
import type {
  Target as TargetRecord,
  TargetType,
  ScopeType,
  PeriodType,
  TargetCreateRequest,
  TargetUpdateRequest,
  TargetScopeOptions,
} from '@/lib/targets/targets-service'

const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const UUID_SCOPES: ScopeType[] = ['rep', 'bum', 'territory', 'distributor']

function createAttemptKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `tgt-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

// ─── Period preset helpers ────────────────────────────────────────────────────

function getCurrentMonthRange() {
  const now = getSystemNow()
  const y = now.getFullYear(), m = now.getMonth()
  const start = `${y}-${String(m + 1).padStart(2, '0')}-01`
  const lastDay = new Date(y, m + 1, 0).getDate()
  const end = `${y}-${String(m + 1).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`
  return { start, end }
}

function getCurrentQuarterRange() {
  const now = getSystemNow()
  const y = now.getFullYear(), q = Math.floor(now.getMonth() / 3)
  const sm = q * 3, em = sm + 2
  const start = `${y}-${String(sm + 1).padStart(2, '0')}-01`
  const lastDay = new Date(y, em + 1, 0).getDate()
  const end = `${y}-${String(em + 1).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`
  return { start, end }
}

// ─── Component ────────────────────────────────────────────────────────────────

export interface TargetFormModalProps {
  isOpen: boolean
  onClose: () => void
  onSaved: () => void
  targetToEdit?: TargetRecord | null
}

const TARGET_TYPES: { value: TargetType; labelEn: string; labelAr: string }[] = [
  { value: 'sales_value', labelEn: 'Sales Value (EGP)', labelAr: 'قيمة المبيعات (ج.م)' },
  { value: 'sales_quantity', labelEn: 'Sales Quantity (units)', labelAr: 'كمية المبيعات (وحدات)' },
  { value: 'sellout_quantity', labelEn: 'Sell-out Quantity (units)', labelAr: 'كمية بيع للعملاء (وحدات)' },
  { value: 'visit_count', labelEn: 'Doctor Visits (count)', labelAr: 'زيارات الأطباء (عدد)' },
  { value: 'sample_quantity', labelEn: 'Sample Distribution (units)', labelAr: 'توزيع العينات (وحدات)' },
  { value: 'collection_value', labelEn: 'Cash Collection (EGP)', labelAr: 'تحصيل نقدي (ج.م)' },
]

const SCOPE_TYPES: { value: ScopeType; labelEn: string; labelAr: string }[] = [
  { value: 'company', labelEn: 'Company-wide', labelAr: 'الشركة كاملة' },
  { value: 'bum', labelEn: 'Business Unit Manager (BUM)', labelAr: 'مدير وحدة الأعمال (BUM)' },
  { value: 'territory', labelEn: 'Territory', labelAr: 'المنطقة' },
  { value: 'rep', labelEn: 'Sales Rep', labelAr: 'مندوب مبيعات' },
  { value: 'distributor', labelEn: 'Distributor', labelAr: 'موزع' },
]

const PERIOD_TYPES: { value: PeriodType; labelEn: string; labelAr: string }[] = [
  { value: 'monthly', labelEn: 'Monthly', labelAr: 'شهري' },
  { value: 'quarterly', labelEn: 'Quarterly', labelAr: 'ربع سنوي' },
  { value: 'yearly', labelEn: 'Yearly', labelAr: 'سنوي' },
  { value: 'custom', labelEn: 'Custom', labelAr: 'مخصص' },
]

const inputStyle: React.CSSProperties = {
  width: '100%',
  height: '40px',
  padding: '0 12px',
  borderRadius: '10px',
  border: '1px solid var(--border-input, #cbd5e1)',
  background: 'var(--card-bg, #ffffff)',
  color: 'var(--heading-text)',
  fontSize: '13.5px',
  boxSizing: 'border-box',
}

const labelStyle: React.CSSProperties = {
  display: 'block',
  fontSize: '12.5px',
  fontWeight: 600,
  color: 'var(--heading-text)',
  marginBottom: '6px',
}

export function TargetFormModal({ isOpen, onClose, onSaved, targetToEdit, role = 'admin' }: TargetFormModalProps & { role?: string }) {
  const { lang } = useT()
  const isEditing = Boolean(targetToEdit)
  const isAdmin = role === 'admin'

  const [name, setName] = useState('')
  const [nameAr, setNameAr] = useState('')
  const [targetType, setTargetType] = useState<TargetType>('sales_value')
  const [scopeType, setScopeType] = useState<ScopeType>('rep')
  const [scopeId, setScopeId] = useState('')
  const [periodType, setPeriodType] = useState<PeriodType>('monthly')
  const curMonth = getCurrentMonthRange()
  const [startDate, setStartDate] = useState(curMonth.start)
  const [endDate, setEndDate] = useState(curMonth.end)
  const [targetValue, setTargetValue] = useState('100000')
  const [unitPrice, setUnitPrice] = useState('')
  const [productId, setProductId] = useState('')
  const [products, setProducts] = useState<ProductItem[]>([])
  const [notes, setNotes] = useState('')
  const [status, setStatus] = useState<'active' | 'inactive'>('active')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [scopeOptions, setScopeOptions] = useState<TargetScopeOptions | null>(null)
  const [loadingScopes, setLoadingScopes] = useState(false)
  const [attemptKey, setAttemptKey] = useState<string>(() => createAttemptKey())

  const isQuantityTarget =
    targetType === 'sales_quantity' ||
    targetType === 'sellout_quantity' ||
    targetType === 'sample_quantity'

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    setLoadingScopes(true)
    Promise.all([
      targetsApi.getScopeOptions(),
      productService.fetchProducts({ activeOnly: true, pageSize: 200 }).catch(() => ({ items: [] as ProductItem[] })),
    ])
      .then(([opts, prodRes]) => {
        if (!cancelled) {
          setScopeOptions(opts)
          setProducts(prodRes.items || [])
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingScopes(false)
      })
    return () => {
      cancelled = true
    }
  }, [isOpen])

  useEffect(() => {
    if (!isOpen) return
    setAttemptKey(createAttemptKey())
    if (targetToEdit) {
      setName(targetToEdit.name)
      setNameAr(targetToEdit.name_ar || '')
      setTargetType(targetToEdit.target_type)
      setScopeType(targetToEdit.scope_type)
      setScopeId(targetToEdit.scope_id || '')
      setPeriodType(targetToEdit.period_type)
      setStartDate(targetToEdit.period_start.slice(0, 10))
      setEndDate(targetToEdit.period_end.slice(0, 10))
      setTargetValue(targetToEdit.target_value)
      setUnitPrice(targetToEdit.unit_price || '')
      setProductId(targetToEdit.product_id || '')
      setNotes(targetToEdit.notes || '')
      setStatus(targetToEdit.status === 'inactive' ? 'inactive' : 'active')
    } else {
      const { start, end } = getCurrentMonthRange()
      setName('')
      setNameAr('')
      setTargetType('sales_value')
      setScopeType('rep')
      setScopeId('')
      setPeriodType('monthly')
      setStartDate(start)
      setEndDate(end)
      setTargetValue('100000')
      setUnitPrice('')
      setProductId('')
      setNotes('')
      setStatus('active')
    }
    setError(null)
  }, [isOpen, targetToEdit])

  // Auto-fill dates on period type change
  const handlePeriodTypeChange = (pt: PeriodType) => {
    setPeriodType(pt)
    if (pt === 'monthly') {
      const { start, end } = getCurrentMonthRange()
      setStartDate(start)
      setEndDate(end)
    } else if (pt === 'quarterly') {
      const { start, end } = getCurrentQuarterRange()
      setStartDate(start)
      setEndDate(end)
    } else if (pt === 'yearly') {
      const y = getSystemNow().getFullYear()
      setStartDate(`${y}-01-01`)
      setEndDate(`${y}-12-31`)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (saving) return
    setError(null)

    if (!name.trim()) {
      setError(lang === 'ar' ? 'يرجى إدخال اسم المستهدف' : 'Target name is required.')
      return
    }

    const val = parseFloat(targetValue)
    if (isNaN(val) || val <= 0) {
      setError(lang === 'ar' ? 'يرجى إدخال قيمة صالحة أكبر من صفر' : 'Target value must be greater than zero.')
      return
    }

    if (new Date(endDate) <= new Date(startDate)) {
      setError(lang === 'ar' ? 'تاريخ الانتهاء يجب أن يكون بعد تاريخ البدء' : 'End date must be after start date.')
      return
    }

    const effectiveScopeType = scopeType
    const effectiveScopeId = scopeId.trim()

    if (effectiveScopeType !== 'company' && !effectiveScopeId) {
      setError(lang === 'ar' ? 'يرجى اختيار أو إدخال النطاق المستهدف' : 'Please select or enter a scope target.')
      return
    }

    if (UUID_SCOPES.includes(effectiveScopeType) && !UUID_REGEX.test(effectiveScopeId)) {
      setError(
        lang === 'ar'
          ? 'معرف النطاق يجب أن يكون معرفاً صالحاً (UUID) من القائمة'
          : 'Please select a valid entity from the list (scope ID must be a valid UUID).'
      )
      return
    }

    const parsedUnitPrice = unitPrice.trim() ? parseFloat(unitPrice) : undefined
    if (isQuantityTarget && parsedUnitPrice !== undefined && (isNaN(parsedUnitPrice) || parsedUnitPrice <= 0)) {
      setError(lang === 'ar' ? 'سعر الوحدة يجب أن يكون أكبر من صفر' : 'Unit price must be greater than zero.')
      return
    }

    setSaving(true)
    try {
      if (isEditing && targetToEdit) {
        const payload: TargetUpdateRequest = {
          name: name.trim(),
          name_ar: nameAr.trim() || undefined,
          scope_type: effectiveScopeType,
          scope_id: effectiveScopeType !== 'company' ? effectiveScopeId : undefined,
          product_id: productId || undefined,
          period_type: periodType,
          period_start: new Date(startDate).toISOString(),
          period_end: new Date(endDate + 'T23:59:59').toISOString(),
          target_value: val,
          ...(isQuantityTarget && parsedUnitPrice !== undefined ? { unit_price: parsedUnitPrice } : {}),
          status,
          notes: notes.trim() || undefined,
        }
        await targetsApi.updateTarget(targetToEdit.id, payload)
      } else {
        const payload: TargetCreateRequest = {
          name: name.trim(),
          name_ar: nameAr.trim() || undefined,
          target_type: targetType,
          scope_type: effectiveScopeType,
          scope_id: effectiveScopeType !== 'company' ? effectiveScopeId : undefined,
          product_id: productId || undefined,
          period_type: periodType,
          period_start: new Date(startDate).toISOString(),
          period_end: new Date(endDate + 'T23:59:59').toISOString(),
          target_value: val,
          ...(isQuantityTarget && parsedUnitPrice !== undefined ? { unit_price: parsedUnitPrice } : {}),
          notes: notes.trim() || undefined,
        }
        await targetsApi.createTarget(payload, attemptKey)
      }
      onSaved()
      onClose()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  const currentScopeChoices: { id: string; label: string }[] = (() => {
    if (!scopeOptions) return []
    if (scopeType === 'rep') {
      return scopeOptions.reps.map((u) => ({
        id: u.id,
        label: u.email ? `${u.name} (${u.email})` : u.name,
      }))
    }
    if (scopeType === 'bum') {
      return (scopeOptions.bums ?? []).map((u) => ({
        id: u.id,
        label:
          lang === 'ar'
            ? `${u.name} — مدير وحدة الأعمال`
            : `${u.name} — Business Unit Manager`,
      }))
    }
    if (scopeType === 'territory') {
      return scopeOptions.territories.map((tr) => ({ id: tr.id, label: tr.name }))
    }
    if (scopeType === 'distributor') {
      return scopeOptions.distributors.map((d) => ({ id: d.id, label: d.name }))
    }
    return []
  })()

  const sectionStyle: React.CSSProperties = {
    padding: '14px 16px',
    borderRadius: '14px',
    background: 'var(--input-bg)',
    border: '1px solid var(--border-subtle)',
    display: 'flex',
    flexDirection: 'column',
    gap: '12px',
  }

  const sectionTitleStyle: React.CSSProperties = {
    fontSize: '11px',
    fontWeight: 700,
    letterSpacing: '0.05em',
    textTransform: 'uppercase',
    color: 'var(--muted-text)',
    margin: 0,
  }

  return (
    <Modal isOpen={isOpen} onClose={onClose}>
      <form
        onSubmit={handleSubmit}
        style={{
          display: 'flex',
          flexDirection: 'column',
          maxHeight: 'calc(100vh - 44px)',
          width: '100%',
        }}
      >
        {/* Fixed Header */}
        <div
          style={{
            padding: '20px 24px 16px',
            borderBottom: '1px solid var(--border-subtle)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            flexShrink: 0,
          }}
        >
          <div>
            <h2 style={{ fontSize: '18px', fontWeight: 800, margin: 0, color: 'var(--heading-text)' }}>
              {isEditing
                ? (lang === 'ar' ? 'تعديل المستهدف' : 'Edit Target')
                : (lang === 'ar' ? 'إضافة مستهدف جديد' : 'Add New Target')}
            </h2>
            <p style={{ fontSize: '12.5px', color: 'var(--muted-text)', margin: '4px 0 0' }}>
              {lang === 'ar'
                ? 'جميع البيانات محسوبة من سجلات PostgreSQL الفعلية'
                : 'All achievement data is calculated from real PostgreSQL records'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={lang === 'ar' ? 'إغلاق' : 'Close'}
            style={{
              border: 0,
              background: 'transparent',
              cursor: 'pointer',
              color: 'var(--muted-text)',
              padding: '4px',
              flexShrink: 0,
            }}
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable Body */}
        <div
          style={{
            padding: '18px 24px',
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
            flex: 1,
          }}
        >
          {error && (
            <div
              role="alert"
              style={{
                padding: '10px 14px',
                borderRadius: '10px',
                background: 'rgba(225,29,72,0.1)',
                border: '1px solid rgba(225,29,72,0.28)',
                color: 'var(--rose-text, #e11d48)',
                fontSize: '12.5px',
                fontWeight: 600,
              }}
            >
              {error}
            </div>
          )}

          {/* Section 1: Target Definition */}
          <div style={sectionStyle}>
            <p style={sectionTitleStyle}>
              {lang === 'ar' ? '١. تعريف المستهدف' : '1. Target Definition'}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'اسم المستهدف' : 'Target Name'} <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                </label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={e => setName(e.target.value)}
                  placeholder={lang === 'ar' ? 'مثال: مستهدف الربع الرابع' : 'e.g. Q4 Cardiology Target'}
                  style={inputStyle}
                />
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'الاسم بالعربية (اختياري)' : 'Arabic Name (optional)'}</label>
                <input
                  type="text"
                  value={nameAr}
                  onChange={e => setNameAr(e.target.value)}
                  placeholder="مثال: مستهدف مبيعات القسطرة"
                  style={inputStyle}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: isEditing ? '2fr 1fr' : '1fr', gap: '12px' }}>
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'نوع المستهدف' : 'Target Type'} <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                </label>
                <select
                  value={targetType}
                  onChange={e => setTargetType(e.target.value as TargetType)}
                  disabled={isEditing}
                  style={{ ...inputStyle, opacity: isEditing ? 0.7 : 1 }}
                >
                  {TARGET_TYPES.map(tt => (
                    <option key={tt.value} value={tt.value}>
                      {lang === 'ar' ? tt.labelAr : tt.labelEn}
                    </option>
                  ))}
                </select>
                {isEditing && (
                  <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px' }}>
                    {lang === 'ar' ? 'لا يمكن تغيير نوع المستهدف بعد الإنشاء' : 'Target type cannot be changed after creation'}
                  </span>
                )}
              </div>

              {isEditing && (
                <div>
                  <label style={labelStyle}>{lang === 'ar' ? 'الحالة' : 'Status'}</label>
                  <select
                    value={status}
                    onChange={e => setStatus(e.target.value as 'active' | 'inactive')}
                    style={inputStyle}
                  >
                    <option value="active">{lang === 'ar' ? 'نشط' : 'Active'}</option>
                    <option value="inactive">{lang === 'ar' ? 'غير نشط' : 'Inactive'}</option>
                  </select>
                </div>
              )}
            </div>
          </div>

          {/* Section 2: Scope Assignment */}
          <div style={sectionStyle}>
            <p style={sectionTitleStyle}>
              {lang === 'ar' ? '٢. نطاق المستهدف' : '2. Scope Assignment'}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'النطاق' : 'Scope'} <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                </label>
                <select
                  value={scopeType}
                  disabled={!isAdmin}
                  onChange={e => {
                    const nextScope = e.target.value as ScopeType
                    setScopeType(nextScope)
                    if (!isEditing || nextScope !== scopeType) {
                      setScopeId('')
                      setAttemptKey(createAttemptKey())
                    }
                  }}
                  style={inputStyle}
                >
                  {(isAdmin ? SCOPE_TYPES : SCOPE_TYPES.filter(st => st.value === 'rep')).map(st => (
                    <option key={st.value} value={st.value}>
                      {lang === 'ar' ? st.labelAr : st.labelEn}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label style={labelStyle}>
                  {scopeType === 'company'
                    ? (lang === 'ar' ? 'النطاق المحدد' : 'Scope Target')
                    : scopeType === 'bum'
                    ? (lang === 'ar' ? 'مدير وحدة الأعمال (BUM)' : 'Business Unit Manager (BUM)')
                    : (lang === 'ar' ? 'الجهة المستهدفة' : 'Target Entity')}
                  {scopeType === 'company' && (
                    <span style={{ color: 'var(--muted-text)', fontWeight: 400 }}>
                      {' '}({lang === 'ar' ? 'غير مطلوب' : 'not required'})
                    </span>
                  )}
                </label>
                {scopeType === 'company' ? (
                  <input
                    type="text"
                    value={lang === 'ar' ? 'على مستوى الشركة كاملة' : 'Company-wide'}
                    disabled
                    style={{ ...inputStyle, opacity: 0.65 }}
                  />
                ) : currentScopeChoices.length > 0 ? (
                  <select
                    value={scopeId}
                    onChange={e => {
                      setScopeId(e.target.value)
                      setAttemptKey(createAttemptKey())
                    }}
                    style={inputStyle}
                  >
                    <option value="">
                      {loadingScopes
                        ? (lang === 'ar' ? 'جاري التحميل...' : 'Loading...')
                        : (lang === 'ar' ? 'اختر من القائمة...' : 'Select from list...')}
                    </option>
                    {scopeId && !currentScopeChoices.some((c) => c.id === scopeId) && (
                      <option value={scopeId}>{scopeId}</option>
                    )}
                    {currentScopeChoices.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    value={scopeId}
                    onChange={e => {
                      setScopeId(e.target.value)
                      setAttemptKey(createAttemptKey())
                    }}
                    placeholder="paste valid UUID"
                    style={inputStyle}
                  />
                )}
              </div>
            </div>
          </div>

          {/* Section 3: Period & Target Value */}
          <div style={sectionStyle}>
            <p style={sectionTitleStyle}>
              {lang === 'ar' ? '٣. الفترة والقيمة المستهدفة' : '3. Period & Goal'}
            </p>
            <div>
              <label style={labelStyle}>{lang === 'ar' ? 'نوع الفترة' : 'Period Type'}</label>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                {PERIOD_TYPES.map(pt => (
                  <label
                    key={pt.value}
                    style={{
                      padding: '7px 14px',
                      borderRadius: '8px',
                      border: periodType === pt.value ? '1.5px solid var(--sky,#0284c7)' : '1px solid var(--border-card,#e2e8f0)',
                      background: periodType === pt.value ? 'rgba(2,132,199,0.10)' : 'var(--card-bg,#fff)',
                      cursor: 'pointer',
                      fontSize: '12.5px',
                      fontWeight: periodType === pt.value ? 700 : 500,
                      color: periodType === pt.value ? 'var(--sky,#0284c7)' : 'var(--heading-text)',
                    }}
                  >
                    <input
                      type="radio"
                      name="period_type"
                      checked={periodType === pt.value}
                      onChange={() => handlePeriodTypeChange(pt.value)}
                      style={{ display: 'none' }}
                    />
                    {lang === 'ar' ? pt.labelAr : pt.labelEn}
                  </label>
                ))}
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '12px' }}>
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'تاريخ البدء' : 'Start Date'} <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                  {startDate && (
                    <span style={{ marginInlineStart: '8px', fontWeight: 700, color: 'var(--sky, #0284c7)' }}>
                      ({formatDate(startDate, lang)})
                    </span>
                  )}
                </label>
                <input type="date" required value={startDate} onChange={e => setStartDate(e.target.value)} style={inputStyle} />
              </div>
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'تاريخ الانتهاء' : 'End Date'} <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                  {endDate && (
                    <span style={{ marginInlineStart: '8px', fontWeight: 700, color: 'var(--sky, #0284c7)' }}>
                      ({formatDate(endDate, lang)})
                    </span>
                  )}
                </label>
                <input type="date" required value={endDate} onChange={e => setEndDate(e.target.value)} style={inputStyle} />
              </div>
            </div>

            {isQuantityTarget && (
              <div>
                <label style={labelStyle}>
                  {lang === 'ar' ? 'المنتج (اختياري — يملأ سعر الوحدة تلقائياً)' : 'Product (optional — prefills unit price)'}
                </label>
                <select
                  value={productId}
                  onChange={(e) => {
                    const pid = e.target.value
                    setProductId(pid)
                    const prod = products.find((p) => p.id === pid)
                    if (prod && prod.current_price != null && Number(prod.current_price) > 0) {
                      setUnitPrice(String(prod.current_price))
                    }
                  }}
                  style={inputStyle}
                >
                  <option value="">{lang === 'ar' ? 'جميع المنتجات' : 'All products'}</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.code}) — EGP {Number(p.current_price).toLocaleString()}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: isQuantityTarget ? 'repeat(auto-fit, minmax(150px, 1fr))' : '1fr', gap: '12px' }}>
              <div>
                <label style={labelStyle}>
                  {isQuantityTarget
                    ? (lang === 'ar' ? 'الكمية المستهدفة (وحدات)' : 'Target Quantity (units)')
                    : (lang === 'ar' ? 'قيمة المستهدف' : 'Target Value')}
                  <span style={{ color: 'var(--muted-text)', fontWeight: 400 }}>
                    {' '}({targetType === 'sales_value' || targetType === 'collection_value' ? 'EGP' : targetType === 'visit_count' ? (lang === 'ar' ? 'زيارات' : 'visits') : (lang === 'ar' ? 'وحدات' : 'units')})
                  </span>
                  <span style={{ color: 'var(--rose-text, #e11d48)' }}>*</span>
                </label>
                <input
                  type="number"
                  min="1"
                  step="any"
                  required
                  value={targetValue}
                  onChange={e => setTargetValue(e.target.value)}
                  style={{ ...inputStyle, fontWeight: 700, border: '1.5px solid var(--sky,#0284c7)' }}
                />
              </div>

              {isQuantityTarget && (
                <div>
                  <label style={labelStyle}>
                    {lang === 'ar' ? 'سعر الوحدة (ج.م)' : 'Unit Price (EGP)'}
                  </label>
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={unitPrice}
                    onChange={e => setUnitPrice(e.target.value)}
                    placeholder={lang === 'ar' ? 'مثال: 50' : 'e.g. 50'}
                    style={inputStyle}
                  />
                </div>
              )}
            </div>

            {isQuantityTarget && (() => {
              const qtyNum = parseFloat(targetValue)
              const priceNum = parseFloat(unitPrice)
              const valid = !isNaN(qtyNum) && qtyNum > 0 && !isNaN(priceNum) && priceNum > 0
              const computed = valid ? qtyNum * priceNum : null
              return (
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: '10px',
                    background: 'rgba(2, 132, 199, 0.08)',
                    border: '1px solid rgba(2, 132, 199, 0.25)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    fontSize: '13px',
                  }}
                >
                  <span style={{ color: 'var(--muted-text)', fontWeight: 600 }}>
                    {lang === 'ar' ? 'القيمة المحسوبة (الوحدات × سعر الوحدة):' : 'Computed Target Value (Units × Unit Price):'}
                  </span>
                  <strong style={{ color: 'var(--sky, #0284c7)', fontSize: '14px' }}>
                    {computed !== null
                      ? new Intl.NumberFormat(lang === 'ar' ? 'ar-EG' : 'en-EG', {
                          style: 'currency',
                          currency: 'EGP',
                          maximumFractionDigits: 2,
                        }).format(computed)
                      : '—'}
                  </strong>
                </div>
              )
            })()}
          </div>

          {/* Section 4: Notes */}
          <div>
            <label style={labelStyle}>{lang === 'ar' ? 'ملاحظات (اختياري)' : 'Notes (optional)'}</label>
            <textarea
              value={notes}
              onChange={e => setNotes(e.target.value)}
              rows={2}
              placeholder={lang === 'ar' ? 'أضف أي ملاحظات إضافية...' : 'Optional notes about this target...'}
              style={{ ...inputStyle, height: 'auto', padding: '8px 12px', resize: 'vertical' }}
            />
          </div>
        </div>

        {/* Fixed Footer */}
        <div
          style={{
            padding: '14px 24px 18px',
            borderTop: '1px solid var(--border-subtle)',
            display: 'flex',
            gap: '10px',
            justifyContent: 'flex-end',
            flexWrap: 'wrap',
            flexShrink: 0,
            background: 'var(--card-bg)',
          }}
        >
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="submit" disabled={saving}>
            {saving
              ? (lang === 'ar' ? 'جارٍ الحفظ...' : 'Saving...')
              : isEditing
                ? (lang === 'ar' ? 'حفظ التعديلات' : 'Save Changes')
                : (lang === 'ar' ? 'إنشاء المستهدف' : 'Create Target')}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
