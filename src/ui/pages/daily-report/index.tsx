'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Clock,
  Edit3,
  FileCheck2,
  Lock,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Stethoscope,
  UserPlus,
  XCircle,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import {
  dailyReportsApi,
  type BusinessPlanConfig,
  type DailyReportItem,
  type DailyReportSummary,
} from '@/lib/daily-reports/daily-reports-service'
import { visitService, type VisitRecord } from '@/lib/visits/visit-service'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'

export interface DailyReportPageProps {
  onNewVisit?: () => void
  onAddDoctor?: () => void
}

function statusBadge(status: string, isAr: boolean) {
  if (status === 'approved') {
    return { bg: 'rgba(22, 163, 74, 0.12)', fg: '#15803d', label: isAr ? 'معتمد' : 'Approved' }
  }
  if (status === 'rejected') {
    return { bg: 'rgba(220, 38, 38, 0.12)', fg: '#b91c1c', label: isAr ? 'مرفوض' : 'Rejected' }
  }
  return { bg: 'rgba(37, 99, 235, 0.12)', fg: '#1d4ed8', label: isAr ? 'مرسل' : 'Submitted' }
}

export default function DailyReportPage({ onNewVisit, onAddDoctor }: DailyReportPageProps) {
  const { user, role } = useAuth()
  const { lang } = useT()
  const isAr = lang === 'ar'
  const isRep = role === 'rep'
  const isManager = role === 'first_line_manager' || role === 'business_unit_manager'
  const isAdmin = role === 'admin'

  const [plan, setPlan] = useState<BusinessPlanConfig | null>(null)
  const [summary, setSummary] = useState<DailyReportSummary | null>(null)
  const [reports, setReports] = useState<DailyReportItem[]>([])
  const [todayVisits, setTodayVisits] = useState<VisitRecord[]>([])

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [reportDate, setReportDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [summaryNotes, setSummaryNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [resubmitTarget, setResubmitTarget] = useState<DailyReportItem | null>(null)
  const [resubmitNotes, setResubmitNotes] = useState('')

  const [rejectTarget, setRejectTarget] = useState<DailyReportItem | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  const [correctTarget, setCorrectTarget] = useState<DailyReportItem | null>(null)
  const [correctReason, setCorrectReason] = useState('')
  const [correctNotes, setCorrectNotes] = useState('')
  const [correctStatus, setCorrectStatus] = useState<'submitted' | 'approved' | 'rejected'>('approved')
  const [actionBusy, setActionBusy] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [bp, sum, reps] = await Promise.all([
        dailyReportsApi.getBusinessPlan(),
        dailyReportsApi.getSummary(),
        dailyReportsApi.listReports(),
      ])
      setPlan(bp)
      setSummary(sum)
      setReports(reps.items)

      if (isRep && user?.id) {
        const vRes = await visitService.fetchVisits({ rep_id: user.id, page_size: 50 }).catch(() => ({ items: [] as VisitRecord[] }))
        const todayStr = new Date().toISOString().slice(0, 10)
        setTodayVisits(
          (vRes.items || []).filter(
            (v: VisitRecord) => v.status !== 'cancelled' && (v.visit_date === todayStr || v.planned_date.slice(0, 10) === todayStr),
          ),
        )
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Daily Reports')
    } finally {
      setLoading(false)
    }
  }, [isRep, user])

  useEffect(() => {
    void Promise.resolve().then(() => loadData())
  }, [loadData])

  useLiveRefresh(['visits', 'clients'], loadData)

  const todayStr = new Date().toISOString().slice(0, 10)
  const todayHoliday = (plan?.holidays || []).find((h) => h.holiday_date === todayStr)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    setNotice(null)
    try {
      const created = await dailyReportsApi.submitReport({
        report_date: reportDate,
        summary_notes: summaryNotes.trim() || undefined,
      })
      setSummaryNotes('')
      setNotice(
        created.is_late
          ? isAr ? 'تم إرسال التقرير اليومي (تأخير عن الموعد)' : 'Daily Report submitted (marked as Late Submission).'
          : isAr ? 'تم إرسال التقرير اليومي بنجاح' : 'Daily Report submitted successfully.',
      )
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit Daily Report')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResubmit = async () => {
    if (!resubmitTarget) return
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.resubmitReport(resubmitTarget.id, { summary_notes: resubmitNotes })
      setResubmitTarget(null)
      setNotice(isAr ? 'تمت إعادة إرسال التقرير بنجاح' : 'Daily Report resubmitted for review.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to resubmit Daily Report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleApprove = async (item: DailyReportItem) => {
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.approveReport(item.id)
      setNotice(isAr ? 'تم اعتماد التقرير اليومي' : `Approved report for ${item.rep_name || item.report_date}.`)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to approve Daily Report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleReject = async () => {
    if (!rejectTarget || !rejectReason.trim()) return
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.rejectReport(rejectTarget.id, rejectReason.trim())
      setRejectTarget(null)
      setRejectReason('')
      setNotice(isAr ? 'تم رفض التقرير اليومي وإعادته للمندوب' : 'Daily Report rejected.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject Daily Report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleAdminCorrect = async () => {
    if (!correctTarget || !correctReason.trim()) return
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.adminCorrectReport(correctTarget.id, {
        correction_reason: correctReason.trim(),
        summary_notes: correctNotes,
        status: correctStatus,
      })
      setCorrectTarget(null)
      setCorrectReason('')
      setNotice(isAr ? 'تم تطبيق التصحيح الإداري بنجاح' : 'Administrative correction applied.')
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply admin correction')
    } finally {
      setActionBusy(false)
    }
  }

  return (
    <section className="content">
      <div className="page-intro" style={{ marginBottom: '20px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <span className="eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <FileCheck2 style={{ width: '13px', height: '13px' }} />
            {isAr ? 'التقارير اليومية وخطة العمل' : 'DAILY REPORT & FIELD EXECUTION'}
          </span>
          <h1 style={{ marginTop: '6px', marginBottom: '4px' }}>
            {isAr ? 'التقرير اليومي للزيارات' : 'Daily Report'}
          </h1>
          {plan && (
            <p style={{ margin: 0, fontSize: '13px', color: 'var(--text-muted, #64748b)', display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <Clock style={{ width: '14px', height: '14px' }} />
              <span>
                {isAr ? 'الموعد النهائي:' : 'Deadline:'} <strong>{plan.daily_report_deadline_time}</strong> ({plan.timezone_name})
              </span>
              {todayHoliday && (
                <span style={{ padding: '2px 8px', borderRadius: '999px', background: 'rgba(217, 119, 6, 0.14)', color: '#b45309', fontWeight: 600 }}>
                  {isAr ? `إجازة اليوم: ${todayHoliday.name}` : `Holiday Today: ${todayHoliday.name}`}
                </span>
              )}
            </p>
          )}
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {isRep && onAddDoctor && (
            <Button variant="secondary" onClick={onAddDoctor}>
              <UserPlus style={{ width: '14px', height: '14px' }} />
              {isAr ? 'إضافة طبيب' : 'Add Doctor'}
            </Button>
          )}
          {isRep && onNewVisit && (
            <Button variant="primary" onClick={onNewVisit}>
              <Stethoscope style={{ width: '14px', height: '14px' }} />
              {isAr ? 'تسجيل زيارة' : 'Record Visit'}
            </Button>
          )}
          <Button variant="secondary" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw style={{ width: '14px', height: '14px' }} />
            {isAr ? 'تحديث' : 'Refresh'}
          </Button>
        </div>
      </div>

      {error && (
        <div style={{ marginBottom: '14px', padding: '12px 16px', borderRadius: '10px', background: 'rgba(220,38,38,0.08)', border: '1px solid rgba(220,38,38,0.25)', color: '#b91c1c', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <AlertTriangle style={{ width: '16px', height: '16px', flexShrink: 0 }} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div style={{ marginBottom: '14px', padding: '12px 16px', borderRadius: '10px', background: 'rgba(22,163,74,0.08)', border: '1px solid rgba(22,163,74,0.25)', color: '#15803d', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <CheckCircle2 style={{ width: '16px', height: '16px', flexShrink: 0 }} />
          <span>{notice}</span>
        </div>
      )}

      {summary && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '12px', marginBottom: '20px' }}>
          <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)' }}>
            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'معدل الزيارات (Call Rate)' : 'Call Rate'}</div>
            <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>{summary.call_rate}</div>
          </div>
          <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)' }}>
            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'زيارات مخططة' : 'Planned Visits'}</div>
            <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>{summary.planned_visits}</div>
          </div>
          <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)' }}>
            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'زيارات غير مخططة' : 'Unplanned Visits'}</div>
            <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>{summary.unplanned_visits}</div>
          </div>
          <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)' }}>
            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'تقارير متأخرة' : 'Late Reports'}</div>
            <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>{summary.late_reports}</div>
          </div>
          <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)' }}>
            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'تقارير مفقودة' : 'Missing Reports'}</div>
            <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px', color: summary.missing_reports_count > 0 ? '#b91c1c' : 'inherit' }}>
              {summary.missing_reports_count}
            </div>
          </div>
        </div>
      )}

      {isRep && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '16px', marginBottom: '24px' }}>
          <form
            onSubmit={(e) => void handleSubmit(e)}
            style={{ padding: '18px', borderRadius: '12px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)', display: 'grid', gap: '12px' }}
          >
            <h3 style={{ margin: 0, fontSize: '15px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Send style={{ width: '15px', height: '15px' }} />
              {isAr ? 'إرسال التقرير اليومي' : 'Submit Daily Report'}
            </h3>
            <label style={{ display: 'grid', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              {isAr ? 'تاريخ التقرير' : 'Report Date'}
              <input
                type="date"
                value={reportDate}
                max={todayStr}
                onChange={(e) => setReportDate(e.target.value)}
                style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
              />
            </label>
            <label style={{ display: 'grid', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              {isAr ? 'ملخص اليوم والملاحظات (مطلوب حتى لو عدد الزيارات صفر)' : 'End-of-Day Summary Notes (zero-visit reports allowed on working days)'}
              <textarea
                rows={3}
                value={summaryNotes}
                onChange={(e) => setSummaryNotes(e.target.value)}
                placeholder={isAr ? 'ملخص النشاط اليومي...' : 'Key highlights, clinic coverage, follow-ups...'}
                style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
              />
            </label>
            <Button type="submit" variant="primary" disabled={submitting}>
              <Plus style={{ width: '14px', height: '14px' }} />
              {submitting ? (isAr ? 'جاري الإرسال...' : 'Submitting...') : isAr ? 'إرسال التقرير' : 'Submit Daily Report'}
            </Button>
          </form>

          <div style={{ padding: '18px', borderRadius: '12px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--surface-card, #fff)', display: 'grid', gap: '10px', alignContent: 'start' }}>
            <h3 style={{ margin: 0, fontSize: '15px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <CalendarDays style={{ width: '15px', height: '15px' }} />
              {isAr ? 'زيارات اليوم' : "Today's Visits"} ({todayVisits.length})
            </h3>
            {todayVisits.length === 0 ? (
              <div style={{ fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>
                {isAr ? 'لا توجد زيارات مسجلة اليوم بعد.' : 'No visits recorded today yet.'}
              </div>
            ) : (
              <div style={{ display: 'grid', gap: '8px', maxHeight: '220px', overflowY: 'auto' }}>
                {todayVisits.map((v) => (
                  <div
                    key={v.id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      border: '1px solid var(--border-subtle, #e2e8f0)',
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 600, fontSize: '13px' }}>{v.hcp_name || v.visit_code}</div>
                      <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{v.status}</div>
                    </div>
                    <span
                      style={{
                        padding: '2px 8px',
                        borderRadius: '999px',
                        fontSize: '11px',
                        fontWeight: 600,
                        background: v.is_unplanned ? 'rgba(217,119,6,0.12)' : 'rgba(37,99,235,0.12)',
                        color: v.is_unplanned ? '#b45309' : '#1d4ed8',
                      }}
                    >
                      {v.is_unplanned ? (isAr ? 'غير مخططة' : 'Unplanned') : (isAr ? 'مخططة' : 'Planned')}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {(isManager || isAdmin) && summary && summary.missing_reports.length > 0 && (
        <div style={{ marginBottom: '24px', padding: '16px', borderRadius: '12px', border: '1px solid rgba(220,38,38,0.25)', background: 'rgba(220,38,38,0.03)' }}>
          <h3 style={{ margin: '0 0 10px', fontSize: '15px', color: '#b91c1c' }}>
            {isAr ? 'التقارير المفقودة (أيام عمل بدون تقرير)' : 'Missing Reports'} ({summary.missing_reports.length})
          </h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            {summary.missing_reports.map((m) => (
              <span
                key={`${m.rep_id}-${m.report_date}`}
                style={{
                  padding: '5px 10px',
                  borderRadius: '8px',
                  fontSize: '12px',
                  background: '#ffffff',
                  border: '1px solid rgba(220,38,38,0.25)',
                  color: '#991b1b',
                }}
              >
                {m.rep_name} · {m.report_date}
              </span>
            ))}
          </div>
        </div>
      )}

      <div style={{ display: 'grid', gap: '10px' }}>
        <h3 style={{ margin: 0, fontSize: '16px' }}>
          {isAr ? 'سجل التقارير اليومية' : 'Daily Reports'} ({reports.length})
        </h3>
        {loading ? (
          <div style={{ padding: '24px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'جاري التحميل...' : 'Loading reports...'}</div>
        ) : reports.length === 0 ? (
          <div style={{ padding: '28px', textAlign: 'center', border: '1px dashed var(--border-subtle, #cbd5e1)', borderRadius: '12px', color: 'var(--text-muted, #64748b)' }}>
            {isAr ? 'لا توجد تقارير يومية مسجلة.' : 'No Daily Reports found.'}
          </div>
        ) : (
          reports.map((r) => {
            const st = statusBadge(r.status, isAr)
            return (
              <div
                key={r.id}
                style={{
                  padding: '14px 16px',
                  borderRadius: '12px',
                  border: '1px solid var(--border-subtle, #e2e8f0)',
                  background: 'var(--surface-card, #fff)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'flex-start',
                  gap: '12px',
                  flexWrap: 'wrap',
                }}
              >
                <div style={{ display: 'grid', gap: '4px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <strong>{r.rep_name || r.rep_id}</strong>
                    <span style={{ fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>{r.report_date}</span>
                    <span style={{ padding: '2px 9px', borderRadius: '999px', fontSize: '12px', fontWeight: 600, background: st.bg, color: st.fg }}>
                      {st.label}
                    </span>
                    {r.is_late && (
                      <span style={{ padding: '2px 9px', borderRadius: '999px', fontSize: '12px', fontWeight: 600, background: 'rgba(217,119,6,0.14)', color: '#b45309' }}>
                        {isAr ? 'تسليم متأخر' : 'Late Submission'}
                      </span>
                    )}
                    {r.status === 'approved' && isRep && (
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '12px', color: '#15803d' }}>
                        <Lock size={12} /> {isAr ? 'مقفل' : 'Locked'}
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>
                    {isAr ? 'الزيارات:' : 'Visits:'} <strong>{r.total_visits_count}</strong> ({isAr ? 'مخططة' : 'Planned'}: {r.planned_visits_count}, {isAr ? 'غير مخططة' : 'Unplanned'}: {r.unplanned_visits_count})
                  </div>
                  {r.summary_notes && <div style={{ fontSize: '13px' }}>{r.summary_notes}</div>}
                  {r.rejection_reason && (
                    <div style={{ fontSize: '12px', color: '#b91c1c' }}>
                      {isAr ? 'سبب الرفض:' : 'Rejection reason:'} {r.rejection_reason}
                    </div>
                  )}
                  {r.admin_correction_reason && (
                    <div style={{ fontSize: '12px', color: '#6d28d9' }}>
                      {isAr ? 'تصحيح إداري:' : 'Admin correction:'} {r.admin_correction_reason}
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  {isRep && r.status === 'rejected' && (
                    <Button
                      variant="primary"
                      onClick={() => {
                        setResubmitTarget(r)
                        setResubmitNotes(r.summary_notes || '')
                      }}
                    >
                      <Edit3 size={14} /> {isAr ? 'تعديل وإعادة إرسال' : 'Edit & Resubmit'}
                    </Button>
                  )}

                  {(isManager || isAdmin) && r.status !== 'approved' && (
                    <>
                      <Button variant="primary" disabled={actionBusy} onClick={() => void handleApprove(r)}>
                        <CheckCircle2 size={14} /> {isAr ? 'اعتماد' : 'Approve'}
                      </Button>
                      <Button
                        variant="secondary"
                        disabled={actionBusy}
                        onClick={() => {
                          setRejectTarget(r)
                          setRejectReason('')
                        }}
                      >
                        <XCircle size={14} /> {isAr ? 'رفض' : 'Reject'}
                      </Button>
                    </>
                  )}

                  {isAdmin && (
                    <Button
                      variant="text"
                      onClick={() => {
                        setCorrectTarget(r)
                        setCorrectReason('')
                        setCorrectNotes(r.summary_notes || '')
                        setCorrectStatus(r.status)
                      }}
                    >
                      <ShieldAlert size={14} /> {isAr ? 'تصحيح إداري' : 'Admin Correct'}
                    </Button>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      {/* Resubmit Modal */}
      <StandardModal isOpen={Boolean(resubmitTarget)} onClose={() => setResubmitTarget(null)} title={isAr ? 'إعادة إرسال التقرير اليومي' : 'Edit & Resubmit Daily Report'}>
        <div style={{ display: 'grid', gap: '12px' }}>
          <textarea
            rows={4}
            value={resubmitNotes}
            onChange={(e) => setResubmitNotes(e.target.value)}
            style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <Button variant="secondary" onClick={() => setResubmitTarget(null)} disabled={actionBusy}>{isAr ? 'إلغاء' : 'Cancel'}</Button>
            <Button variant="primary" onClick={() => void handleResubmit()} disabled={actionBusy}>{isAr ? 'إعادة إرسال' : 'Resubmit'}</Button>
          </div>
        </div>
      </StandardModal>

      {/* Reject Modal */}
      <StandardModal isOpen={Boolean(rejectTarget)} onClose={() => setRejectTarget(null)} title={isAr ? 'رفض التقرير اليومي' : 'Reject Daily Report'}>
        <div style={{ display: 'grid', gap: '12px' }}>
          <label style={{ display: 'grid', gap: '6px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'سبب الرفض (إلزامي)' : 'Rejection Reason (mandatory)'}
            <textarea
              rows={3}
              required
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder={isAr ? 'اكتب سبب الرفض...' : 'Explain what needs to be updated...'}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <Button variant="secondary" onClick={() => setRejectTarget(null)} disabled={actionBusy}>{isAr ? 'إلغاء' : 'Cancel'}</Button>
            <Button variant="primary" onClick={() => void handleReject()} disabled={actionBusy || !rejectReason.trim()}>{isAr ? 'تأكيد الرفض' : 'Confirm Reject'}</Button>
          </div>
        </div>
      </StandardModal>

      {/* Admin Correction Modal */}
      <StandardModal isOpen={Boolean(correctTarget)} onClose={() => setCorrectTarget(null)} title={isAr ? 'تصحيح إداري للتقرير' : 'Administrative Report Correction'}>
        <div style={{ display: 'grid', gap: '12px' }}>
          <label style={{ display: 'grid', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'الحالة' : 'Status'}
            <select
              value={correctStatus}
              onChange={(e) => setCorrectStatus(e.target.value as any)}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            >
              <option value="submitted">submitted</option>
              <option value="approved">approved</option>
              <option value="rejected">rejected</option>
            </select>
          </label>
          <label style={{ display: 'grid', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'ملاحظات التقرير' : 'Summary Notes'}
            <textarea
              rows={3}
              value={correctNotes}
              onChange={(e) => setCorrectNotes(e.target.value)}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <label style={{ display: 'grid', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
            {isAr ? 'سبب التصحيح الإداري (إلزامي)' : 'Correction Reason (mandatory)'}
            <input
              type="text"
              value={correctReason}
              onChange={(e) => setCorrectReason(e.target.value)}
              placeholder={isAr ? 'سبب التصحيح...' : 'Audit reason for correction...'}
              style={{ padding: '9px 10px', borderRadius: '8px', border: '1px solid var(--border-subtle, #cbd5e1)' }}
            />
          </label>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <Button variant="secondary" onClick={() => setCorrectTarget(null)} disabled={actionBusy}>{isAr ? 'إلغاء' : 'Cancel'}</Button>
            <Button variant="primary" onClick={() => void handleAdminCorrect()} disabled={actionBusy || !correctReason.trim()}>{isAr ? 'تطبيق التصحيح' : 'Apply Correction'}</Button>
          </div>
        </div>
      </StandardModal>
    </section>
  )
}
