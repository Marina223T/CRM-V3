'use client'

import { useCallback, useEffect, useState } from 'react'
import { Target, ShieldAlert, CheckCircle2, AlertCircle, Save, Trash2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { fieldPlanningApi, type VisitRateConfig } from '@/lib/field-planning/field-planning-service'

export type CustomerClass = 'A' | 'B' | 'C'

export interface VisitFrequencyRule {
  customerClass: CustomerClass
  targetVisits: number
  periodMonths: number
}

export type VisitFrequencyPolicy = Record<CustomerClass, VisitFrequencyRule>

export interface VisitFrequencySectionProps {
  role?: 'admin' | 'rep'
  currentUserName?: string
  onAction?: (msg: string) => void
}

const CLASS_META: Array<{ key: CustomerClass; backendClass: string; color: string; labelEn: string; labelAr: string }> = [
  { key: 'A', backendClass: 'Class A', color: '#2563eb', labelEn: 'Class A (High Priority)', labelAr: 'تصنيف A (أولوية قصوى)' },
  { key: 'B', backendClass: 'Class B', color: '#d97706', labelEn: 'Class B (Medium Priority)', labelAr: 'تصنيف B (أولوية متوسطة)' },
  { key: 'C', backendClass: 'Class C', color: '#059669', labelEn: 'Class C (Standard)', labelAr: 'تصنيف C (عادي)' },
]

export function VisitFrequencySection({
  role = 'admin',
  onAction,
}: VisitFrequencySectionProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const canEdit = role === 'admin'

  const [loading, setLoading] = useState(true)
  const [savingCaps, setSavingCaps] = useState(false)
  const [savingRate, setSavingRate] = useState(false)

  const [capInputs, setCapInputs] = useState<Record<CustomerClass, { visits: string; period: string }>>({
    A: { visits: '', period: '1' },
    B: { visits: '', period: '1' },
    C: { visits: '', period: '1' },
  })
  const [savedCaps, setSavedCaps] = useState<Partial<Record<CustomerClass, { targetVisits: number; periodMonths: number }>>>({})

  const [rateConfig, setRateConfig] = useState<VisitRateConfig>({ company_daily_rate: null, overrides: [] })
  const [companyRateInput, setCompanyRateInput] = useState('')
  const [overrideUserId, setOverrideUserId] = useState('')
  const [overrideRateInput, setOverrideRateInput] = useState('')
  const [repUsers, setRepUsers] = useState<Array<{ id: string; full_name: string }>>([])

  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErrorMsg(null)
    try {
      const now = new Date()
      const [caps, rates, fdRes] = await Promise.all([
        fieldPlanningApi.getDoctorCaps(),
        fieldPlanningApi.getVisitRates(),
        canEdit ? fieldPlanningApi.getFieldDays(now.getFullYear(), now.getMonth() + 1).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
      ])

      const nextInputs: Record<CustomerClass, { visits: string; period: string }> = {
        A: { visits: '', period: '1' },
        B: { visits: '', period: '1' },
        C: { visits: '', period: '1' },
      }
      const nextSaved: Partial<Record<CustomerClass, { targetVisits: number; periodMonths: number }>> = {}
      for (const c of caps) {
        const match = CLASS_META.find((m) => m.backendClass.toUpperCase() === c.customer_class.toUpperCase() || m.key === c.customer_class.toUpperCase())
        if (match) {
          nextInputs[match.key] = { visits: String(c.target_visits), period: String(c.period_months) }
          nextSaved[match.key] = { targetVisits: c.target_visits, periodMonths: c.period_months }
        }
      }
      setCapInputs(nextInputs)
      setSavedCaps(nextSaved)
      setRateConfig(rates)
      setCompanyRateInput(rates.company_daily_rate !== null && rates.company_daily_rate !== undefined ? String(rates.company_daily_rate) : '')
      setRepUsers((fdRes.items || []).map((r) => ({ id: r.user_id, full_name: r.user_name })))
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load settings')
    } finally {
      setLoading(false)
    }
  }, [canEdit])

  useEffect(() => {
    void Promise.resolve().then(() => loadAll())
  }, [loadAll])

  const handleSaveCaps = async () => {
    setErrorMsg(null)
    setSuccessMsg(null)
    if (!canEdit) return

    const policies: Array<{ customer_class: string; target_visits: number; period_months: number }> = []
    for (const meta of CLASS_META) {
      const rawVisits = capInputs[meta.key].visits.trim()
      const rawPeriod = capInputs[meta.key].period.trim()
      if (!rawVisits) continue
      const tv = Number(rawVisits)
      const pm = Number(rawPeriod)
      if (!Number.isInteger(tv) || tv <= 0 || !Number.isInteger(pm) || pm <= 0) {
        setErrorMsg(
          isAr
            ? `يجب أن يكون عدد الزيارات وفترة الأشهر أعداداً صحيحة موجبة لتصنيف ${meta.key}.`
            : `Target visits and period months must be positive whole numbers for Class ${meta.key}.`,
        )
        return
      }
      policies.push({ customer_class: meta.backendClass, target_visits: tv, period_months: pm })
    }

    setSavingCaps(true)
    try {
      await fieldPlanningApi.updateDoctorCaps(policies)
      const msg = isAr ? 'تم حفظ سياسة حدود زيارات الأطباء في قاعدة البيانات' : 'Doctor visit cap policies saved'
      setSuccessMsg(msg)
      onAction?.(msg)
      await loadAll()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save doctor visit caps')
    } finally {
      setSavingCaps(false)
    }
  }

  const handleSaveCompanyRate = async () => {
    setErrorMsg(null)
    setSuccessMsg(null)
    const val = Number(companyRateInput)
    if (!Number.isInteger(val) || val < 0) {
      setErrorMsg(isAr ? 'معدل الزيارات اليومي يجب أن يكون عدداً صحيحاً غير سالب.' : 'Daily visit rate must be a non-negative integer.')
      return
    }
    setSavingRate(true)
    try {
      const updated = await fieldPlanningApi.updateCompanyVisitRate(val)
      setRateConfig(updated)
      const msg = isAr ? 'تم حفظ المعدل اليومي الافتراضي للشركة' : 'Company daily visit rate saved'
      setSuccessMsg(msg)
      onAction?.(msg)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save daily visit rate')
    } finally {
      setSavingRate(false)
    }
  }

  const handleAddUserOverride = async () => {
    if (!overrideUserId) return
    setErrorMsg(null)
    setSuccessMsg(null)
    const val = Number(overrideRateInput)
    if (!Number.isInteger(val) || val < 0) {
      setErrorMsg(isAr ? 'معدل الزيارات اليومي للمندوب يجب أن يكون عدداً صحيحاً غير سالب.' : 'User daily visit rate must be a non-negative integer.')
      return
    }
    setSavingRate(true)
    try {
      const updated = await fieldPlanningApi.updateUserVisitRate(overrideUserId, val)
      setRateConfig(updated)
      setOverrideUserId('')
      setOverrideRateInput('')
      const msg = isAr ? 'تم حفظ المعدل المخصص للمندوب' : 'Per-user daily visit rate override saved'
      setSuccessMsg(msg)
      onAction?.(msg)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save user rate override')
    } finally {
      setSavingRate(false)
    }
  }

  const handleDeleteUserOverride = async (uid: string) => {
    setSavingRate(true)
    setErrorMsg(null)
    try {
      const updated = await fieldPlanningApi.deleteUserVisitRate(uid)
      setRateConfig(updated)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to remove override')
    } finally {
      setSavingRate(false)
    }
  }

  const periodOptions = [
    { value: 1, labelEn: 'Per calendar month (1 month)', labelAr: 'شهرياً (كل شهر تقويمي)' },
    { value: 2, labelEn: 'Every 2 calendar months', labelAr: 'كل شهرين تقويميين' },
    { value: 3, labelEn: 'Every 3 calendar months (Quarterly)', labelAr: 'كل 3 أشهر (ربع سنوي)' },
    { value: 6, labelEn: 'Every 6 calendar months (Semi-annually)', labelAr: 'كل 6 أشهر (نصف سنوي)' },
    { value: 12, labelEn: 'Every 12 calendar months (Annually)', labelAr: 'كل 12 شهراً (سنوي)' },
  ]

  const inputStyle = {
    padding: '8px 12px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft)',
    background: 'var(--surface)',
    color: 'var(--heading-text)',
    fontSize: '13px',
    width: '100%',
    boxSizing: 'border-box' as const,
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '860px' }}>
      <div>
        <h3 style={{ fontSize: '18px', fontWeight: 700, margin: '0 0 6px', color: 'var(--heading-text)' }}>
          {isAr ? 'حدود زيارات الأطباء ومعدل الزيارات اليومي' : 'Doctor Visit Caps & Daily Visit Rate'}
        </h3>
        <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: 0, lineHeight: 1.5 }}>
          {isAr
            ? 'يتم حفظ جميع الإعدادات في قاعدة البيانات وتطبيقها مباشرة عند تسجيل أو إتمام الزيارات وحساب المستهدف الشهري.'
            : 'All policies are persisted in the backend database and enforced on visit creation/completion and monthly target calculations.'}
        </p>
      </div>

      {!canEdit && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '12px 14px', borderRadius: '10px', background: 'rgba(217, 119, 6, 0.08)', border: '1px solid rgba(217, 119, 6, 0.2)', color: '#b45309', fontSize: '13px' }}>
          <ShieldAlert size={16} />
          <span>{isAr ? 'وضع القراءة فقط: المشرفون فقط يمكنهم تعديل هذه السياسات.' : 'Read-only: Only Administrators can modify these policies.'}</span>
        </div>
      )}

      {errorMsg && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '12px 14px', borderRadius: '10px', background: 'rgba(220, 38, 38, 0.08)', border: '1px solid rgba(220, 38, 38, 0.25)', color: '#dc2626', fontSize: '13px' }}>
          <AlertCircle size={16} />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '12px 14px', borderRadius: '10px', background: 'rgba(22, 163, 74, 0.08)', border: '1px solid rgba(22, 163, 74, 0.25)', color: '#16a34a', fontSize: '13px' }}>
          <CheckCircle2 size={16} />
          <span>{successMsg}</span>
        </div>
      )}

      {loading ? (
        <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{isAr ? 'جاري التحميل...' : 'Loading...'}</div>
      ) : (
        <>
          {/* Section 1: Daily Visit Rate Setting */}
          <div style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--border-soft)', background: 'var(--surface)', display: 'grid', gap: '14px' }}>
            <strong style={{ fontSize: '15px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Target size={16} />
              {isAr ? 'معدل الزيارات اليومي (للمستهدف الشهري)' : 'Daily Visit Rate (Monthly Target)'}
            </strong>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
              <div style={{ flex: '1 1 200px' }}>
                <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                  {isAr ? 'المعدل الافتراضي للشركة (زيارة / يوم عمل)' : 'Company Default Daily Rate (visits / field day)'}
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  disabled={!canEdit}
                  style={inputStyle}
                  placeholder={isAr ? 'أدخل المعدل...' : 'Enter rate...'}
                  value={companyRateInput}
                  onChange={(e) => setCompanyRateInput(e.target.value)}
                />
              </div>
              {canEdit && (
                <Button variant="primary" onClick={() => void handleSaveCompanyRate()} disabled={savingRate || !companyRateInput.trim()}>
                  <Save size={14} /> {isAr ? 'حفظ المعدل' : 'Save Rate'}
                </Button>
              )}
            </div>

            {canEdit && (
              <div style={{ display: 'grid', gap: '8px', borderTop: '1px solid var(--border-soft)', paddingTop: '12px' }}>
                <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>
                  {isAr ? 'استثناءات مخصصة لمندوب محدد (اختياري)' : 'Per-User Daily Rate Overrides (Optional)'}
                </div>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                  <select
                    style={{ ...inputStyle, flex: '1 1 220px' }}
                    value={overrideUserId}
                    onChange={(e) => setOverrideUserId(e.target.value)}
                  >
                    <option value="">{isAr ? 'اختر مندوباً...' : 'Select Rep...'}</option>
                    {repUsers.map((u) => (
                      <option key={u.id} value={u.id}>{u.full_name}</option>
                    ))}
                  </select>
                  <input
                    type="number"
                    min="0"
                    step="1"
                    style={{ ...inputStyle, width: '130px' }}
                    placeholder={isAr ? 'المعدل' : 'Rate'}
                    value={overrideRateInput}
                    onChange={(e) => setOverrideRateInput(e.target.value)}
                  />
                  <Button variant="secondary" onClick={() => void handleAddUserOverride()} disabled={savingRate || !overrideUserId || !overrideRateInput.trim()}>
                    {isAr ? 'إضافة استثناء' : 'Set Override'}
                  </Button>
                </div>
              </div>
            )}

            {rateConfig.overrides.length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                {rateConfig.overrides.map((ov) => (
                  <span key={ov.user_id} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '4px 10px', borderRadius: '999px', fontSize: '12px', background: 'rgba(37,99,235,0.08)', color: '#1d4ed8' }}>
                    <span>{ov.user_name || ov.user_id}: <strong>{ov.daily_rate}</strong>/{isAr ? 'يوم' : 'day'}</span>
                    {canEdit && (
                      <button type="button" onClick={() => void handleDeleteUserOverride(ov.user_id)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#dc2626', display: 'inline-flex' }} aria-label="Remove override">
                        <Trash2 size={12} />
                      </button>
                    )}
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* Section 2: Doctor Visit Cap Policies */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: '16px' }}>
            {CLASS_META.map((meta) => {
              const saved = savedCaps[meta.key]
              return (
                <div
                  key={meta.key}
                  style={{
                    padding: '16px',
                    borderRadius: '12px',
                    border: `1.5px solid ${meta.color}40`,
                    background: 'var(--surface)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: '15px', color: meta.color }}>
                      {isAr ? meta.labelAr : meta.labelEn}
                    </strong>
                    {saved && (
                      <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '8px', background: `${meta.color}18`, color: meta.color, fontWeight: 700 }}>
                        {saved.targetVisits} / {saved.periodMonths}m
                      </span>
                    )}
                  </div>

                  <div>
                    <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                      {isAr ? 'الحد الأقصى للزيارات' : 'Max Visits Cap'}
                    </label>
                    <input
                      type="number"
                      min="1"
                      step="1"
                      disabled={!canEdit}
                      style={inputStyle}
                      placeholder={isAr ? 'غير محدد' : 'Not set'}
                      value={capInputs[meta.key].visits}
                      onChange={(e) =>
                        setCapInputs((prev) => ({ ...prev, [meta.key]: { ...prev[meta.key], visits: e.target.value } }))
                      }
                    />
                  </div>

                  <div>
                    <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                      {isAr ? 'الفترة (بالأشهر)' : 'Period (Months)'}
                    </label>
                    <select
                      disabled={!canEdit}
                      style={inputStyle}
                      value={capInputs[meta.key].period}
                      onChange={(e) =>
                        setCapInputs((prev) => ({ ...prev, [meta.key]: { ...prev[meta.key], period: e.target.value } }))
                      }
                    >
                      {periodOptions.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {isAr ? opt.labelAr : opt.labelEn}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )
            })}
          </div>

          {canEdit && (
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <Button variant="primary" onClick={() => void handleSaveCaps()} disabled={savingCaps}>
                <Save size={14} /> {isAr ? 'حفظ حدود الزيارات' : 'Save Visit Cap Policies'}
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
