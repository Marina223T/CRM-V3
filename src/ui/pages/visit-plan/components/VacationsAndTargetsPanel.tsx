'use client'

import { useCallback, useEffect, useState } from 'react'
import { CalendarOff, Plus, Save, Trash2, AlertTriangle, CheckCircle2, TrendingUp, Check, X } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import {
  fieldPlanningApi,
  type EmployeeFieldDaysItem,
  type EmployeeLeaveItem,
  type MonthlyVisitTargetItem,
} from '@/lib/field-planning/field-planning-service'
import { computeTeamTargetTotals, isTargetRateConfigured } from './monthly-target-helpers'

export interface VacationsAndTargetsPanelProps {
  canManage: boolean
  onNotify?: (msg: string) => void
}

export function VacationsAndTargetsPanel({ canManage, onNotify }: VacationsAndTargetsPanelProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'

  const now = new Date()
  const [year, setYear] = useState(now.getFullYear())
  const [month, setMonth] = useState(now.getMonth() + 1)

  const [leaves, setLeaves] = useState<EmployeeLeaveItem[]>([])
  const [fieldDays, setFieldDays] = useState<EmployeeFieldDaysItem[]>([])
  const [targets, setTargets] = useState<MonthlyVisitTargetItem[]>([])
  const [draftDays, setDraftDays] = useState<Record<string, string>>({})

  const [leaveUserId, setLeaveUserId] = useState('')
  const [leaveStart, setLeaveStart] = useState('')
  const [leaveEnd, setLeaveEnd] = useState('')
  const [leaveReason, setLeaveReason] = useState('')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [lvRes, fdRes, tgtRes] = await Promise.all([
        fieldPlanningApi.listLeaves(),
        fieldPlanningApi.getFieldDays(year, month),
        fieldPlanningApi.getMonthlyTargets(year, month),
      ])
      setLeaves(lvRes.items || [])
      setFieldDays(fdRes.items || [])
      setTargets(tgtRes.items || [])
      const nextDrafts: Record<string, string> = {}
      for (const row of fdRes.items || []) {
        nextDrafts[row.user_id] = row.entered_field_days !== null && row.entered_field_days !== undefined
          ? String(row.entered_field_days)
          : ''
      }
      setDraftDays(nextDrafts)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load vacations and field planning data')
    } finally {
      setLoading(false)
    }
  }, [year, month])

  useEffect(() => {
    void Promise.resolve().then(() => loadAll())
  }, [loadAll])

  const handleCreateLeave = async (e: React.FormEvent) => {
    e.preventDefault()
    if ((canManage && !leaveUserId) || !leaveStart || !leaveEnd) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await fieldPlanningApi.createLeave({
        ...(canManage ? { user_id: leaveUserId } : {}),
        start_date: leaveStart,
        end_date: leaveEnd,
        reason: leaveReason.trim() || undefined,
      })
      setLeaveStart('')
      setLeaveEnd('')
      setLeaveReason('')
      const msg = created.status === 'pending'
        ? (isAr ? 'تم إرسال طلب الإجازة للمدير للاعتماد' : 'Leave request submitted for manager approval')
        : (isAr ? 'تم تسجيل الإجازة بنجاح' : 'Employee leave recorded successfully')
      setNotice(msg)
      onNotify?.(msg)
      emitDataChanged('visit-plans')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create leave')
    } finally {
      setBusy(false)
    }
  }

  const handleDecideLeave = async (leaveId: string, decision: 'approved' | 'rejected') => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      if (decision === 'approved') {
        await fieldPlanningApi.approveLeave(leaveId)
      } else {
        await fieldPlanningApi.rejectLeave(leaveId)
      }
      const msg = decision === 'approved'
        ? (isAr ? 'تم اعتماد طلب الإجازة' : 'Leave request approved')
        : (isAr ? 'تم رفض طلب الإجازة' : 'Leave request rejected')
      setNotice(msg)
      onNotify?.(msg)
      emitDataChanged('visit-plans')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update leave request')
    } finally {
      setBusy(false)
    }
  }

  const handleCancelLeave = async (leaveId: string) => {
    setBusy(true)
    setError(null)
    try {
      await fieldPlanningApi.cancelLeave(leaveId)
      const msg = isAr ? 'تم إلغاء الإجازة' : 'Leave cancelled'
      setNotice(msg)
      onNotify?.(msg)
      emitDataChanged('visit-plans')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel leave')
    } finally {
      setBusy(false)
    }
  }

  const handleBulkSaveFieldDays = async () => {
    const items: Array<{ user_id: string; year: number; month: number; field_days: number }> = []
    for (const row of fieldDays) {
      const raw = (draftDays[row.user_id] || '').trim()
      if (!raw) continue
      const num = Number(raw)
      if (!Number.isInteger(num) || num < 0) {
        setError(isAr ? 'أيام العمل الميداني يجب أن تكون أعداداً صحيحة غير سالبة' : 'Field days must be non-negative whole numbers')
        return
      }
      items.push({ user_id: row.user_id, year, month, field_days: num })
    }
    if (items.length === 0) return

    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await fieldPlanningApi.bulkSetFieldDays(items)
      if (res.skipped && res.skipped.length > 0) {
        const names = res.skipped.map((s) => `${s.user_name || s.user_id} (${s.reason})`).join('; ')
        setError(
          isAr
            ? `تم حفظ أيام العمل للمندوبين، وتم تخطي المستخدمين غير المندوبين: ${names}`
            : `Saved field days for reps; skipped non-rep user(s): ${names}`
        )
      }
      const msg = isAr ? 'تم حفظ أيام العمل الميداني للشهر' : 'Monthly field days saved'
      setNotice(msg)
      onNotify?.(msg)
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save field days')
    } finally {
      setBusy(false)
    }
  }

  const inputStyle = {
    padding: '8px 10px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft, #cbd5e1)',
    background: 'var(--surface, #fff)',
    fontSize: '13px',
  }

  return (
    <div style={{ display: 'grid', gap: '20px', marginTop: '16px' }}>
      {/* Month selector */}
      <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
        <label style={{ fontSize: '13px', fontWeight: 600 }}>{isAr ? 'السنة:' : 'Year:'}</label>
        <input type="number" min={2020} max={2100} value={year} onChange={(e) => setYear(Number(e.target.value) || year)} style={{ ...inputStyle, width: '90px' }} />
        <label style={{ fontSize: '13px', fontWeight: 600 }}>{isAr ? 'الشهر:' : 'Month:'}</label>
        <select value={month} onChange={(e) => setMonth(Number(e.target.value))} style={inputStyle}>
          {Array.from({ length: 12 }, (_, idx) => idx + 1).map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
      </div>

      {error && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(220,38,38,0.08)', color: '#b91c1c', display: 'flex', gap: '8px', alignItems: 'center', fontSize: '13px' }}>
          <AlertTriangle size={16} /> <span>{error}</span>
        </div>
      )}
      {notice && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(22,163,74,0.08)', color: '#15803d', display: 'flex', gap: '8px', alignItems: 'center', fontSize: '13px' }}>
          <CheckCircle2 size={16} /> <span>{notice}</span>
        </div>
      )}

      {/* 1. Monthly Visit Targets */}
      <div style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--border-soft, #e2e8f0)', background: 'var(--surface, #fff)', display: 'grid', gap: '12px' }}>
        <h3 style={{ margin: 0, fontSize: '15px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <TrendingUp size={16} />
          {isAr ? `مستهدف الزيارات الشهري (${year}-${String(month).padStart(2, '0')})` : `Monthly Visit Targets (${year}-${String(month).padStart(2, '0')})`}
        </h3>
        {loading ? (
          <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{isAr ? 'جاري التحميل...' : 'Loading...'}</div>
        ) : targets.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{isAr ? 'لا توجد بيانات متاحة.' : 'No target records available.'}</div>
        ) : (
          <div style={{ display: 'grid', gap: '10px' }}>
            {canManage && targets.length > 0 && (() => {
              const team = computeTeamTargetTotals(targets)
              return (
                <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(37,99,235,0.05)', border: '1px solid rgba(37,99,235,0.2)', display: 'grid', gap: '4px', fontSize: '13px' }}>
                  <strong>{isAr ? 'إجمالي الفريق (للمندوبين ذوي المعدل المحدد فقط)' : 'Team Totals (configured reps only)'}</strong>
                  {team.configuredCount === 0 ? (
                    <span style={{ color: 'var(--muted-text)' }}>
                      {isAr ? 'معدل الزيارات اليومي غير محدد للفريق.' : 'Daily visit rate is not set for any team member.'}
                    </span>
                  ) : (
                    <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
                      <span>{isAr ? 'المطلوب:' : 'Required:'} <strong>{team.totalRequired}</strong></span>
                      <span>{isAr ? 'المنجز:' : 'Done:'} <strong>{team.totalDone}</strong></span>
                      <span>{isAr ? 'المتبقي:' : 'Remaining:'} <strong>{team.totalRemaining}</strong></span>
                      <span>{isAr ? 'الإنجاز:' : 'Progress:'} <strong>{team.progressPct !== null ? `${team.progressPct}%` : 'N/A'}</strong></span>
                    </div>
                  )}
                  {team.unconfiguredCount > 0 && (
                    <span style={{ fontSize: '12px', color: '#b45309' }}>
                      {isAr
                        ? `تم استبعاد ${team.unconfiguredCount} مندوب(ين) بدون معدل زيارات محدد من إجمالي الفريق.`
                        : `${team.unconfiguredCount} rep(s) without a configured daily rate are excluded from team totals.`}
                    </span>
                  )}
                </div>
              )
            })()}
            {targets.map((t) => {
              const configured = isTargetRateConfigured(t)
              return (
                <div key={t.user_id} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--border-soft, #e2e8f0)', display: 'grid', gap: '6px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                    <strong>{t.user_name}</strong>
                    {configured ? (
                      <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        {isAr ? 'أيام فعالة:' : 'Effective field days:'} <strong>{t.effective_field_days}</strong> × {t.effective_daily_rate}/{isAr ? 'يوم' : 'day'}
                      </span>
                    ) : (
                      <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        {isAr ? 'أيام فعالة:' : 'Effective field days:'} <strong>{t.effective_field_days}</strong>
                      </span>
                    )}
                  </div>
                  {configured ? (
                    <>
                      <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', fontSize: '13px' }}>
                        <span>{isAr ? 'المطلوب:' : 'Required:'} <strong>{t.required_visits}</strong></span>
                        <span>{isAr ? 'المنجز:' : 'Done:'} <strong>{t.done_visits}</strong></span>
                        <span>{isAr ? 'المتبقي:' : 'Remaining:'} <strong>{t.remaining_visits}</strong></span>
                        <span>{isAr ? 'الإنجاز:' : 'Progress:'} <strong>{t.progress_pct !== null ? `${t.progress_pct}%` : 'N/A'}</strong></span>
                      </div>
                      {t.progress_pct !== null && (
                        <div style={{ height: '6px', borderRadius: '999px', background: '#e2e8f0', overflow: 'hidden' }}>
                          <div style={{ width: `${Math.min(100, t.progress_pct)}%`, height: '100%', background: t.below_target ? '#d97706' : '#16a34a' }} />
                        </div>
                      )}
                      {t.below_target && (
                        <div style={{ fontSize: '12px', color: '#b45309' }}>
                          {isAr
                            ? `فجوة مستهدف الزيارات: متبقي ${t.gap_visits} زيارة لتحقيق المستهدف الشهري.`
                            : `Target gap: ${t.gap_visits} visit(s) remaining to reach monthly target.`}
                        </div>
                      )}
                    </>
                  ) : (
                    <div style={{ display: 'grid', gap: '4px', fontSize: '13px' }}>
                      <div>{isAr ? 'المنجز:' : 'Done:'} <strong>{t.done_visits}</strong></div>
                      <div style={{ color: '#b45309', fontSize: '12.5px', fontWeight: 600 }}>
                        {isAr ? 'معدل الزيارات اليومي غير محدد.' : 'Daily visit rate is not set.'}
                      </div>
                      <div style={{ color: 'var(--muted-text)', fontSize: '12px' }}>
                        {isAr
                          ? 'يمكن للمسؤول تحديده من: الإدارة ← الإعدادات ← حدود الزيارات ومعدل الزيارات اليومي.'
                          : 'An Administrator can set it in Admin → Settings → Visit Frequency & Monthly Targets.'}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* 2. Monthly Field Days */}
      <div style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--border-soft, #e2e8f0)', background: 'var(--surface, #fff)', display: 'grid', gap: '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <h3 style={{ margin: 0, fontSize: '15px' }}>{isAr ? 'أيام العمل الميداني الشهرية' : 'Monthly Field Days'}</h3>
          {canManage && fieldDays.length > 0 && (
            <Button variant="primary" onClick={() => void handleBulkSaveFieldDays()} disabled={busy}>
              <Save size={14} /> {isAr ? 'حفظ أيام العمل' : 'Save Field Days'}
            </Button>
          )}
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border-soft, #e2e8f0)' }}>
                <th style={{ padding: '8px' }}>{isAr ? 'الموظف' : 'Employee'}</th>
                <th style={{ padding: '8px' }}>{isAr ? 'المصدر' : 'Source'}</th>
                <th style={{ padding: '8px' }}>{isAr ? 'الأساسي' : 'Base Days'}</th>
                <th style={{ padding: '8px' }}>{isAr ? 'أيام الإجازة' : 'Leave Days'}</th>
                <th style={{ padding: '8px' }}>{isAr ? 'الأيام الفعالة' : 'Effective Days'}</th>
                {canManage && <th style={{ padding: '8px' }}>{isAr ? 'تعديل' : 'Set Field Days'}</th>}
              </tr>
            </thead>
            <tbody>
              {fieldDays.map((row) => (
                <tr key={row.user_id} style={{ borderBottom: '1px solid var(--border-soft, #f1f5f9)' }}>
                  <td style={{ padding: '8px', fontWeight: 600 }}>{row.user_name}</td>
                  <td style={{ padding: '8px' }}>
                    <span style={{ padding: '2px 8px', borderRadius: '999px', fontSize: '11px', background: row.source === 'entered' ? 'rgba(37,99,235,0.1)' : 'rgba(100,116,139,0.12)', color: row.source === 'entered' ? '#1d4ed8' : '#475569' }}>
                      {row.source === 'entered' ? (isAr ? 'مدخل' : 'Entered') : (isAr ? 'مشتق من خطة العمل' : 'Derived')}
                    </span>
                  </td>
                  <td style={{ padding: '8px' }}>{row.base_field_days}</td>
                  <td style={{ padding: '8px', color: row.leave_days > 0 ? '#7c3aed' : 'inherit' }}>{row.leave_days}</td>
                  <td style={{ padding: '8px', fontWeight: 700 }}>{row.effective_field_days}</td>
                  {canManage && (
                    <td style={{ padding: '8px' }}>
                      <input
                        type="number"
                        min={0}
                        max={31}
                        style={{ ...inputStyle, width: '90px' }}
                        placeholder={String(row.derived_field_days)}
                        value={draftDays[row.user_id] ?? ''}
                        onChange={(e) => setDraftDays((prev) => ({ ...prev, [row.user_id]: e.target.value }))}
                      />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 3. Employee Leaves (Vacations) */}
      <div style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--border-soft, #e2e8f0)', background: 'var(--surface, #fff)', display: 'grid', gap: '12px' }}>
        <h3 style={{ margin: 0, fontSize: '15px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <CalendarOff size={16} />
          {isAr ? 'إجازات الموظفين' : 'Employee Vacations / Leave'} ({leaves.length})
        </h3>

        <form onSubmit={(e) => void handleCreateLeave(e)} style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          {canManage && (
            <select value={leaveUserId} onChange={(e) => setLeaveUserId(e.target.value)} required style={{ ...inputStyle, minWidth: '180px' }}>
              <option value="">{isAr ? 'اختر الموظف...' : 'Select Employee...'}</option>
              {fieldDays.map((u) => (
                <option key={u.user_id} value={u.user_id}>{u.user_name}</option>
              ))}
            </select>
          )}
          <input type="date" value={leaveStart} onChange={(e) => setLeaveStart(e.target.value)} required style={inputStyle} />
          <input type="date" value={leaveEnd} onChange={(e) => setLeaveEnd(e.target.value)} required style={inputStyle} />
          <input type="text" value={leaveReason} onChange={(e) => setLeaveReason(e.target.value)} placeholder={isAr ? 'السبب (اختياري)' : 'Reason (optional)'} style={{ ...inputStyle, flex: '1 1 160px' }} />
          <Button type="submit" variant="primary" disabled={busy}>
            <Plus size={14} /> {canManage ? (isAr ? 'إضافة إجازة' : 'Add Leave') : (isAr ? 'طلب إجازة' : 'Request Leave')}
          </Button>
        </form>

        {leaves.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
            {isAr ? 'لا توجد إجازات مسجلة.' : 'No leave records found.'}
          </div>
        ) : (
          <div style={{ display: 'grid', gap: '8px' }}>
            {leaves.map((lv) => {
              const isPending = lv.status === 'pending'
              const isRejected = lv.status === 'rejected'
              const isApproved = lv.status === 'approved' || lv.status === 'active'
              const badgeStyle = isPending
                ? { background: 'rgba(245, 158, 11, 0.14)', color: '#b45309', border: '1px dashed rgba(217, 119, 6, 0.7)' }
                : isRejected
                  ? { background: 'rgba(220, 38, 38, 0.1)', color: '#b91c1c', border: '1px solid rgba(220, 38, 38, 0.3)' }
                  : isApproved
                    ? { background: 'rgba(22, 163, 74, 0.1)', color: '#15803d', border: '1px solid rgba(22, 163, 74, 0.3)' }
                    : { background: 'rgba(100, 116, 139, 0.12)', color: '#475569', border: '1px solid rgba(100, 116, 139, 0.3)' }
              const statusLabel = isPending
                ? (isAr ? 'قيد الانتظار' : 'Pending')
                : isRejected
                  ? (isAr ? 'مرفوض' : 'Rejected')
                  : isApproved
                    ? (isAr ? 'معتمد' : 'Approved')
                    : (isAr ? 'ملغي' : 'Cancelled')
              const canCancelRow = canManage
                ? (isPending || isApproved)
                : isPending
              return (
                <div
                  key={lv.id}
                  style={{
                    padding: '10px 12px',
                    borderRadius: '8px',
                    border: isPending ? '1px dashed rgba(217, 119, 6, 0.65)' : '1px solid var(--border-soft, #e2e8f0)',
                    background: isPending ? 'rgba(245, 158, 11, 0.04)' : 'transparent',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '8px',
                  }}
                >
                  <div style={{ fontSize: '13px', display: 'grid', gap: '3px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong>{lv.user_name || lv.user_id}</strong>
                      <span>· {lv.start_date} → {lv.end_date}</span>
                      <span style={{ padding: '1px 8px', borderRadius: '999px', fontSize: '11px', fontWeight: 600, ...badgeStyle }}>
                        {statusLabel}
                      </span>
                    </div>
                    {lv.reason && (
                      <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        {isAr ? 'السبب:' : 'Reason:'} {lv.reason}
                      </div>
                    )}
                    {(lv.decision_comment || lv.decided_by_name) && (isRejected || isApproved) && (
                      <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        {lv.decided_by_name ? `${isAr ? 'بواسطة:' : 'By:'} ${lv.decided_by_name}` : ''}
                        {lv.decision_comment ? ` · ${isAr ? 'ملاحظة:' : 'Comment:'} ${lv.decision_comment}` : ''}
                      </div>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {canManage && isPending && (
                      <>
                        <Button variant="primary" onClick={() => void handleDecideLeave(lv.id, 'approved')} disabled={busy} style={{ background: '#16a34a' }}>
                          <Check size={13} /> {isAr ? 'اعتماد' : 'Approve'}
                        </Button>
                        <Button variant="secondary" onClick={() => void handleDecideLeave(lv.id, 'rejected')} disabled={busy} style={{ color: '#b91c1c' }}>
                          <X size={13} /> {isAr ? 'رفض' : 'Reject'}
                        </Button>
                      </>
                    )}
                    {canCancelRow && (
                      <Button variant="secondary" onClick={() => void handleCancelLeave(lv.id)} disabled={busy}>
                        <Trash2 size={13} /> {isAr ? 'إلغاء' : 'Cancel'}
                      </Button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
