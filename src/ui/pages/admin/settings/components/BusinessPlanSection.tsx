'use client'

import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, CalendarDays, CheckCircle2, Plus, Save, Trash2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import {
  dailyReportsApi,
  type BusinessPlanConfig,
} from '@/lib/daily-reports/daily-reports-service'
import { useT } from '@/lib/i18n'

const WEEKDAYS = [
  { idx: 6, en: 'Sunday', ar: 'الأحد' },
  { idx: 0, en: 'Monday', ar: 'الإثنين' },
  { idx: 1, en: 'Tuesday', ar: 'الثلاثاء' },
  { idx: 2, en: 'Wednesday', ar: 'الأربعاء' },
  { idx: 3, en: 'Thursday', ar: 'الخميس' },
  { idx: 4, en: 'Friday', ar: 'الجمعة' },
  { idx: 5, en: 'Saturday', ar: 'السبت' },
]

export function BusinessPlanSection({ onAction }: { onAction?: (msg: string) => void }) {
  const { lang } = useT()
  const isAr = lang === 'ar'

  const [plan, setPlan] = useState<BusinessPlanConfig | null>(null)
  const [workingDays, setWorkingDays] = useState<number[]>([6, 0, 1, 2, 3])
  const [deadline, setDeadline] = useState('18:00')
  const [timezoneName, setTimezoneName] = useState('Africa/Cairo')

  const [holDate, setHolDate] = useState('')
  const [holName, setHolName] = useState('')
  const [holNotes, setHolNotes] = useState('')

  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [addingHol, setAddingHol] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const cfg = await dailyReportsApi.getBusinessPlan()
      setPlan(cfg)
      setWorkingDays(cfg.working_days)
      setDeadline(cfg.daily_report_deadline_time)
      setTimezoneName(cfg.timezone_name)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Business Plan')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void Promise.resolve().then(() => load())
  }, [load])

  const toggleDay = (idx: number) => {
    setWorkingDays((prev) => (prev.includes(idx) ? prev.filter((d) => d !== idx) : [...prev, idx]))
  }

  const handleSaveConfig = async () => {
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await dailyReportsApi.updateBusinessPlan({
        working_days: workingDays,
        daily_report_deadline_time: deadline,
        timezone_name: timezoneName,
      })
      setPlan(updated)
      const msg = isAr ? 'تم حفظ إعدادات خطة العمل' : 'Business Plan configuration saved'
      setNotice(msg)
      onAction?.(msg)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update Business Plan')
    } finally {
      setSaving(false)
    }
  }

  const handleAddHoliday = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!holDate || !holName.trim()) return
    setAddingHol(true)
    setError(null)
    setNotice(null)
    try {
      await dailyReportsApi.addHoliday({
        holiday_date: holDate,
        name: holName.trim(),
        notes: holNotes.trim() || undefined,
      })
      setHolDate('')
      setHolName('')
      setHolNotes('')
      await load()
      const msg = isAr ? 'تمت إضافة الإجازة الرسمية' : 'Holiday added to Business Plan'
      setNotice(msg)
      onAction?.(msg)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add holiday')
    } finally {
      setAddingHol(false)
    }
  }

  const handleDeleteHoliday = async (id: string) => {
    setError(null)
    setNotice(null)
    try {
      await dailyReportsApi.deleteHoliday(id)
      await load()
      setNotice(isAr ? 'تم حذف الإجازة' : 'Holiday removed')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove holiday')
    }
  }

  if (loading) {
    return <div style={{ padding: '24px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'جاري التحميل...' : 'Loading Business Plan...'}</div>
  }

  return (
    <div style={{ display: 'grid', gap: '20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        <CalendarDays style={{ width: '20px', height: '20px', color: '#0f766e' }} />
        <div>
          <h2 style={{ margin: 0, fontSize: '18px' }}>{isAr ? 'خطة العمل والإجازات الرسمية' : 'Business Plan & Holidays'}</h2>
          <p style={{ margin: '2px 0 0', fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>
            {isAr
              ? 'تحديد أيام العمل الرسمية وموعد إغلاق التقرير اليومي والإجازات الرسمية.'
              : 'Source of truth for working days, Daily Report submission deadline, timezone, and holidays.'}
          </p>
        </div>
      </div>

      {error && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(220,38,38,0.08)', color: '#b91c1c', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <AlertTriangle style={{ width: '16px', height: '16px' }} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(22,163,74,0.08)', color: '#15803d', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <CheckCircle2 style={{ width: '16px', height: '16px' }} />
          <span>{notice}</span>
        </div>
      )}

      <div style={{ padding: '18px', borderRadius: '12px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)', display: 'grid', gap: '16px' }}>
        <div>
          <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '8px' }}>
            {isAr ? 'أيام العمل الأسبوعية' : 'Working Days'}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            {WEEKDAYS.map((d) => {
              const active = workingDays.includes(d.idx)
              return (
                <button
                  key={d.idx}
                  type="button"
                  onClick={() => toggleDay(d.idx)}
                  style={{
                    padding: '6px 12px',
                    borderRadius: '999px',
                    fontSize: '13px',
                    cursor: 'pointer',
                    border: active ? '1px solid #0f766e' : '1px solid var(--border-subtle, #cbd5e1)',
                    background: active ? 'rgba(13, 148, 136, 0.12)' : 'transparent',
                    color: active ? '#0f766e' : 'inherit',
                  }}
                >
                  {isAr ? d.ar : d.en}
                </button>
              )
            })}
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
          <label style={{ display: 'grid', gap: '6px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'الموعد النهائي للتقرير اليومي (HH:MM)' : 'Daily Report Deadline (HH:MM)'}
            <input
              type="time"
              value={deadline}
              onChange={(e) => setDeadline(e.target.value)}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>

          <label style={{ display: 'grid', gap: '6px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'المنطقة الزمنية' : 'Timezone'}
            <input
              type="text"
              value={timezoneName}
              onChange={(e) => setTimezoneName(e.target.value)}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <Button variant="primary" onClick={() => void handleSaveConfig()} disabled={saving || workingDays.length === 0}>
            <Save style={{ width: '14px', height: '14px' }} />
            {saving ? (isAr ? 'جاري الحفظ...' : 'Saving...') : isAr ? 'حفظ الإعدادات' : 'Save Business Plan'}
          </Button>
        </div>
      </div>

      <div style={{ padding: '18px', borderRadius: '12px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)', display: 'grid', gap: '14px' }}>
        <h3 style={{ margin: 0, fontSize: '15px' }}>{isAr ? 'الإجازات الرسمية' : 'Configured Holidays'}</h3>

        <form onSubmit={(e) => void handleAddHoliday(e)} style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <label style={{ display: 'grid', gap: '4px', fontSize: '12px', fontWeight: 600 }}>
            {isAr ? 'التاريخ' : 'Date'}
            <input
              type="date"
              required
              value={holDate}
              onChange={(e) => setHolDate(e.target.value)}
              style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <label style={{ display: 'grid', gap: '4px', fontSize: '12px', fontWeight: 600, flex: '1 1 180px' }}>
            {isAr ? 'اسم الإجازة' : 'Holiday Name'}
            <input
              type="text"
              required
              placeholder={isAr ? 'مثال: عيد الفطر' : 'e.g. National Day'}
              value={holName}
              onChange={(e) => setHolName(e.target.value)}
              style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <label style={{ display: 'grid', gap: '4px', fontSize: '12px', fontWeight: 600, flex: '1 1 180px' }}>
            {isAr ? 'ملاحظات (اختياري)' : 'Notes (optional)'}
            <input
              type="text"
              value={holNotes}
              onChange={(e) => setHolNotes(e.target.value)}
              style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <Button type="submit" variant="primary" disabled={addingHol}>
            <Plus style={{ width: '14px', height: '14px' }} />
            {addingHol ? (isAr ? 'جاري الإضافة...' : 'Adding...') : isAr ? 'إضافة إجازة' : 'Add Holiday'}
          </Button>
        </form>

        {(plan?.holidays || []).length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>
            {isAr ? 'لا توجد إجازات مسجلة.' : 'No holidays configured yet.'}
          </div>
        ) : (
          <div style={{ display: 'grid', gap: '8px' }}>
            {(plan?.holidays || []).map((h) => (
              <div
                key={h.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '10px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-subtle, #e2e8f0)',
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: '14px' }}>
                    {h.holiday_date} — {h.name}
                  </div>
                  {h.notes && <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{h.notes}</div>}
                </div>
                <Button variant="text" onClick={() => void handleDeleteHoliday(h.id)}>
                  <Trash2 style={{ width: '14px', height: '14px' }} />
                  {isAr ? 'حذف' : 'Remove'}
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
