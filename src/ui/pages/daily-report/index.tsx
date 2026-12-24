'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Clock,
  Edit3,
  FileCheck2,
  History,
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
  type DailyReportDetailsResponse,
  type DailyReportItem,
  type DailyReportSummary,
} from '@/lib/daily-reports/daily-reports-service'
import { visitService, type VisitRecord } from '@/lib/visits/visit-service'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'

export interface DailyReportPageProps {
  onNewVisit?: () => void
  onAddDoctor?: () => void
}

type ReportTab = 'my' | 'pending' | 'team' | 'all'

function statusBadge(status: string, isAr: boolean) {
  if (status === 'draft') {
    return { bg: 'var(--input-bg)', fg: 'var(--text-secondary)', label: isAr ? 'مسودة' : 'Draft' }
  }
  if (status === 'approved') {
    return { bg: 'var(--green-bg)', fg: 'var(--green-text)', label: isAr ? 'معتمد' : 'Approved' }
  }
  if (status === 'rejected') {
    return { bg: 'var(--rose-bg)', fg: 'var(--rose-text)', label: isAr ? 'مرفوض' : 'Rejected' }
  }
  return { bg: 'rgba(128, 170, 211, 0.16)', fg: 'var(--link-text)', label: isAr ? 'قيد المراجعة' : 'Pending Review' }
}

function roleLabel(role: string | null | undefined, isAr: boolean): string {
  if (role === 'business_unit_manager') return isAr ? 'مدير وحدة أعمال (BUM)' : 'BUM'
  if (role === 'business_unit_manager') return isAr ? 'مدير وحدة الأعمال (BUM)' : 'BUM'
  if (role === 'admin') return isAr ? 'مدير نظام' : 'Admin'
  return isAr ? 'مندوب' : 'Rep'
}

function getCairoDateStr(tzName = 'Africa/Cairo'): string {
  try {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: tzName,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(new Date())
  } catch {
    return new Date().toISOString().slice(0, 10)
  }
}

export default function DailyReportPage({ onNewVisit, onAddDoctor }: DailyReportPageProps) {
  const { user, role } = useAuth()
  const { lang } = useT()
  const isAr = lang === 'ar'
  const currentUserId = user?.id
  const isFieldSubmitter = role === 'rep' || role === 'business_unit_manager'
  const isManager = role === 'business_unit_manager'
  const isAdmin = role === 'admin'

  const [activeTab, setActiveTab] = useState<ReportTab>(() =>
    role === 'admin' ? 'pending' : role === 'business_unit_manager' ? 'pending' : 'my',
  )

  const [plan, setPlan] = useState<BusinessPlanConfig | null>(null)
  const [summary, setSummary] = useState<DailyReportSummary | null>(null)
  const [reports, setReports] = useState<DailyReportItem[]>([])
  const [dayVisits, setDayVisits] = useState<VisitRecord[]>([])

  const [loading, setLoading] = useState(true)
  const inFlightRef = useRef(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [reportDate, setReportDate] = useState(() => getCairoDateStr())
  const [summaryNotes, setSummaryNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // Structured Detail Modal state
  const [detailData, setDetailData] = useState<DailyReportDetailsResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailOpen, setDetailOpen] = useState(false)

  const [resubmitTarget, setResubmitTarget] = useState<DailyReportItem | null>(null)
  const [resubmitNotes, setResubmitNotes] = useState('')

  const [rejectTarget, setRejectTarget] = useState<DailyReportItem | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  const [correctTarget, setCorrectTarget] = useState<DailyReportItem | null>(null)
  const [correctReason, setCorrectReason] = useState('')
  const [correctNotes, setCorrectNotes] = useState('')
  const [correctStatus, setCorrectStatus] = useState<'draft' | 'submitted' | 'approved' | 'rejected'>('approved')
  const [actionBusy, setActionBusy] = useState(false)

  const loadData = useCallback(async () => {
    if (inFlightRef.current) return
    inFlightRef.current = true
    setLoading(true)
    setError(null)
    try {
      const [bp, sum, listRes] = await Promise.all([
        dailyReportsApi.getBusinessPlan(),
        dailyReportsApi.getSummary(),
        dailyReportsApi.listReports(),
      ])
      setPlan(bp)
      setSummary(sum)
      setReports(listRes.items || [])

      if (isFieldSubmitter && currentUserId) {
        const visitsRes = await visitService.fetchVisits({ rep_id: currentUserId, page_size: 100 }).catch(() => ({ items: [] as VisitRecord[] }))
        setDayVisits(visitsRes.items || [])
      } else {
        setDayVisits([])
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : isAr ? 'فشل تحميل التقارير اليومية' : 'Failed to load daily reports')
    } finally {
      inFlightRef.current = false
      setLoading(false)
    }
  }, [isFieldSubmitter, currentUserId, isAr])

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (active) void loadData()
    })
    return () => {
      active = false
    }
  }, [loadData])

  useLiveRefresh(['daily-reports', 'visits', 'clients'], loadData)

  const existingReportForDate = useMemo(() => {
    if (!currentUserId) return null
    return reports.find((r) => r.rep_id === currentUserId && r.report_date === reportDate) || null
  }, [reports, currentUserId, reportDate])

  const selectedDayCompletedVisits = useMemo(() => {
    return dayVisits.filter((v) => {
      if (v.status !== 'completed') return false
      const dStr = (v.actual_date || v.planned_date || '').slice(0, 10)
      return dStr === reportDate
    })
  }, [dayVisits, reportDate])

  const myReports = useMemo(() => (currentUserId ? reports.filter((r) => r.rep_id === currentUserId) : []), [reports, currentUserId])
  const pendingApprovalReports = useMemo(
    () => reports.filter((r) => r.status === 'submitted' && r.can_approve),
    [reports],
  )
  const teamReports = useMemo(
    () => (currentUserId ? reports.filter((r) => r.rep_id !== currentUserId) : reports),
    [reports, currentUserId],
  )

  const displayedReports = useMemo(() => {
    if (activeTab === 'my') return myReports
    if (activeTab === 'pending') return pendingApprovalReports
    if (activeTab === 'team') return teamReports
    return reports
  }, [activeTab, myReports, pendingApprovalReports, teamReports, reports])

  const openReportDetails = async (r: DailyReportItem) => {
    setDetailOpen(true)
    setDetailLoading(true)
    setDetailData(null)
    try {
      const details = await dailyReportsApi.getReportDetails(r.id)
      setDetailData(details)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load report details')
      setDetailOpen(false)
    } finally {
      setDetailLoading(false)
    }
  }

  const handleSubmit = async (saveAsDraft: boolean) => {
    setSubmitting(true)
    setError(null)
    setNotice(null)
    try {
      await dailyReportsApi.submitReport({
        report_date: reportDate,
        summary_notes: summaryNotes.trim() || undefined,
        save_as_draft: saveAsDraft,
      })
      setSummaryNotes('')
      setNotice(
        saveAsDraft
          ? isAr ? `تم حفظ مسودة تقرير ${reportDate}` : `Saved draft Daily Report for ${reportDate}`
          : isAr ? `تم إرسال التقرير اليومي بتاريخ ${reportDate}` : `Submitted Daily Report for ${reportDate}`,
      )
      emitDataChanged('daily-reports', 'visits', 'notifications', 'dashboard')
      await loadData()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to submit report')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResubmit = async (saveAsDraft = false) => {
    if (!resubmitTarget) return
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.resubmitReport(resubmitTarget.id, {
        summary_notes: resubmitNotes.trim() || undefined,
        save_as_draft: saveAsDraft,
      })
      setResubmitTarget(null)
      setNotice(isAr ? 'تم تحديث وإرسال التقرير للمراجعة' : 'Report updated and submitted for review')
      emitDataChanged('daily-reports', 'notifications', 'dashboard')
      await loadData()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to update report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleApprove = async (r: DailyReportItem) => {
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.approveReport(r.id)
      setNotice(isAr ? `تم اعتماد تقرير ${r.rep_name || ''}` : `Approved Daily Report for ${r.rep_name || r.report_date}`)
      emitDataChanged('daily-reports', 'notifications', 'dashboard')
      await loadData()
      if (detailOpen && detailData?.report.id === r.id) {
        const refreshed = await dailyReportsApi.getReportDetails(r.id)
        setDetailData(refreshed)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to approve report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleReject = async () => {
    if (!rejectTarget) return
    if (!rejectReason.trim()) {
      setError(isAr ? 'سبب الرفض مطلوب' : 'A rejection reason is mandatory.')
      return
    }
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.rejectReport(rejectTarget.id, rejectReason.trim())
      const rejectedId = rejectTarget.id
      setRejectTarget(null)
      setRejectReason('')
      setNotice(isAr ? 'تم رفض التقرير وإرسال إشعار للموظف' : 'Daily Report rejected and employee notified')
      emitDataChanged('daily-reports', 'notifications', 'dashboard')
      await loadData()
      if (detailOpen && detailData?.report.id === rejectedId) {
        const refreshed = await dailyReportsApi.getReportDetails(rejectedId)
        setDetailData(refreshed)
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to reject report')
    } finally {
      setActionBusy(false)
    }
  }

  const handleAdminCorrect = async () => {
    if (!correctTarget || !correctReason.trim()) {
      setError(isAr ? 'سبب التصحيح الإداري مطلوب' : 'Administrative correction reason is mandatory.')
      return
    }
    setActionBusy(true)
    setError(null)
    try {
      await dailyReportsApi.adminCorrectReport(correctTarget.id, {
        correction_reason: correctReason.trim(),
        summary_notes: correctNotes.trim() || undefined,
        status: correctStatus,
      })
      setCorrectTarget(null)
      setCorrectReason('')
      setNotice(isAr ? 'تم تطبيق التصحيح الإداري وحفظه في السجل' : 'Administrative correction saved to audit trail')
      emitDataChanged('daily-reports', 'notifications', 'dashboard')
      await loadData()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to apply correction')
    } finally {
      setActionBusy(false)
    }
  }

  const summaryCards = [
    {
      label: isAr ? 'إجمالي التقارير' : 'Total Reports',
      value: reports.length,
      tone: 'var(--heading-text)',
    },
    {
      label: isAr ? 'قيد الاعتماد' : 'Pending Approval',
      value: pendingApprovalReports.length,
      tone: '#0284c7',
    },
    {
      label: isAr ? 'معتمدة' : 'Approved',
      value: reports.filter((r) => r.status === 'approved').length,
      tone: 'var(--green-text)',
    },
    {
      label: isAr ? 'مرفوضة' : 'Rejected',
      value: reports.filter((r) => r.status === 'rejected').length,
      tone: 'var(--rose-text)',
    },
    {
      label: isAr ? 'الزيارات الفعلية' : 'Actual Visits',
      value: summary?.total_visits ?? 0,
      tone: 'var(--heading-text)',
    },
  ]

  const tabs: { key: ReportTab; label: string; count: number; visible: boolean }[] = [
    { key: 'my', label: isAr ? 'تقاريري' : 'My Reports', count: myReports.length, visible: isFieldSubmitter },
    {
      key: 'pending',
      label: isAr ? 'بانتظار موافقتي' : 'Pending My Approval',
      count: pendingApprovalReports.length,
      visible: isManager || isAdmin,
    },
    { key: 'team', label: isAr ? 'تقارير الفريق' : 'Team Reports', count: teamReports.length, visible: isManager },
    { key: 'all', label: isAr ? 'جميع التقارير' : 'All Reports', count: reports.length, visible: isAdmin },
  ]

  return (
    <section className="content" dir={isAr ? 'rtl' : 'ltr'} style={{ paddingBottom: '48px' }}>
      {/* Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '18px',
        }}
      >
        <div>
          <span className="eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <FileCheck2 size={14} /> {isAr ? 'متابعة العمل الميداني' : 'DAILY WORK & PERFORMANCE'}
          </span>
          <h1 style={{ fontSize: '26px', fontWeight: 800, margin: '4px 0 2px', color: 'var(--heading-text)' }}>
            {isAr ? 'تقارير العمل اليومية' : 'Daily Work Reports'}
          </h1>
          <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text)' }}>
            {isAdmin
              ? isAr
                ? 'مراقبة تقارير المندوبين والمشرفين ومديري وحدات الأعمال وسجل الاعتمادات.'
                : 'System-wide visibility over Rep, FLM, and BUM work reports and approval audit trail.'
              : isManager
              ? isAr
                ? 'تقديم تقريرك اليومي ومراجعة واعتماد تقارير فريقك المباشر.'
                : 'Submit your daily work report and review reports routed to you for approval.'
              : isAr
              ? 'توثيق زياراتك الفعلية ونتائجها وإرسال تقريرك اليومي لمديرك المباشر.'
              : 'Record daily field visits, outcomes, and follow-ups for direct manager review.'}
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <input
            type="date"
            className="input"
            value={reportDate}
            max={getCairoDateStr(plan?.timezone_name)}
            onChange={(e) => setReportDate(e.target.value)}
            style={{ height: '36px', fontSize: '13px' }}
          />
          {onNewVisit && (
            <Button variant="primary" onClick={onNewVisit}>
              <Plus size={14} /> {isAr ? 'تسجيل زيارة' : 'Log Visit'}
            </Button>
          )}
          {onAddDoctor && (
            <Button variant="secondary" onClick={onAddDoctor}>
              <UserPlus size={14} /> {isAr ? 'إضافة طبيب' : 'Add Doctor'}
            </Button>
          )}
          <Button variant="secondary" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> {isAr ? 'تحديث' : 'Refresh'}
          </Button>
        </div>
      </div>

      {error && (
        <div
          style={{
            marginBottom: '14px',
            padding: '10px 14px',
            borderRadius: '10px',
            background: 'rgba(239,68,68,0.08)',
            border: '1px solid rgba(239,68,68,0.25)',
            color: '#ef4444',
            fontSize: '13px',
            fontWeight: 600,
          }}
        >
          {error}
        </div>
      )}

      {notice && (
        <div
          style={{
            marginBottom: '14px',
            padding: '10px 14px',
            borderRadius: '10px',
            background: 'rgba(16,185,129,0.08)',
            border: '1px solid rgba(16,185,129,0.25)',
            color: '#059669',
            fontSize: '13px',
            fontWeight: 600,
          }}
        >
          {notice}
        </div>
      )}

      {/* Compact Summary Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
          gap: '10px',
          marginBottom: '18px',
        }}
      >
        {summaryCards.map((c) => (
          <div
            key={c.label}
            className="panel"
            style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '4px' }}
          >
            <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--muted-text)' }}>{c.label}</span>
            <strong style={{ fontSize: '20px', fontWeight: 800, color: c.tone }}>{c.value}</strong>
          </div>
        ))}
        {(summary?.missing_reports_count ?? 0) > 0 && (
          <div
            className="panel"
            style={{
              padding: '12px 14px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px',
              borderColor: 'rgba(245,158,11,0.35)',
            }}
          >
            <span style={{ fontSize: '11.5px', fontWeight: 600, color: '#b45309' }}>
              {isAr ? 'تقارير مفقودة (أيام عمل)' : 'Missing Reports'}
            </span>
            <strong style={{ fontSize: '20px', fontWeight: 800, color: '#b45309' }}>
              {summary?.missing_reports_count ?? 0}
            </strong>
          </div>
        )}
      </div>

      {/* Submit / Draft Form (Rep, FLM, BUM) */}
      {isFieldSubmitter && (
        <div className="panel" style={{ padding: '16px', marginBottom: '18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
            <div>
              <strong style={{ fontSize: '14.5px', color: 'var(--heading-text)' }}>
                {isAr ? `تقرير العمل ليوم ${reportDate}` : `Daily Work Entry — ${reportDate}`}
              </strong>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px' }}>
                {isAr
                  ? `الزيارات المكتملة المسجلة في هذا اليوم: ${selectedDayCompletedVisits.length}`
                  : `Completed visits recorded on ${reportDate}: ${selectedDayCompletedVisits.length}`}
              </div>
            </div>
            {existingReportForDate && (
              <span
                style={{
                  padding: '3px 10px',
                  borderRadius: '999px',
                  fontSize: '11.5px',
                  fontWeight: 700,
                  background: statusBadge(existingReportForDate.status, isAr).bg,
                  color: statusBadge(existingReportForDate.status, isAr).fg,
                }}
              >
                {statusBadge(existingReportForDate.status, isAr).label}
              </span>
            )}
          </div>

          {selectedDayCompletedVisits.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
              {selectedDayCompletedVisits.map((v) => (
                <span
                  key={v.id}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    padding: '4px 10px',
                    borderRadius: '8px',
                    background: 'var(--input-bg)',
                    fontSize: '12px',
                    color: 'var(--heading-text)',
                  }}
                >
                  <Stethoscope size={12} />
                  {isAr && v.hcp_name_ar ? v.hcp_name_ar : v.hcp_name}
                  {v.outcome ? ` · ${v.outcome}` : ''}
                </span>
              ))}
            </div>
          )}

          {!existingReportForDate || existingReportForDate.status === 'draft' ? (
            <>
              <textarea
                rows={3}
                className="input"
                value={summaryNotes}
                onChange={(e) => setSummaryNotes(e.target.value)}
                placeholder={
                  isAr
                    ? 'اكتب ملخص أنشطة اليوم، نتائج الزيارات، المتابعات المطلوبة، أو أي معوقات...'
                    : 'Describe completed visits, outcomes, customer follow-ups, and pending actions...'
                }
                style={{ width: '100%', padding: '10px 12px', fontSize: '13px', resize: 'vertical' }}
              />
              <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                <Button variant="secondary" disabled={submitting} onClick={() => void handleSubmit(true)}>
                  {isAr ? 'حفظ كمسودة' : 'Save Draft'}
                </Button>
                <Button variant="primary" disabled={submitting} onClick={() => void handleSubmit(false)}>
                  <Send size={14} /> {isAr ? 'إرسال للاعتماد' : 'Submit Report'}
                </Button>
              </div>
            </>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
              <span style={{ fontSize: '12.5px', color: 'var(--muted-text)' }}>
                {existingReportForDate.summary_notes || (isAr ? 'تم إرسال تقرير هذا اليوم.' : 'Report already submitted for this date.')}
              </span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setResubmitTarget(existingReportForDate)
                    setResubmitNotes(existingReportForDate.summary_notes || '')
                  }}
                >
                  <Edit3 size={14} /> {isAr ? 'تعديل وإعادة إرسال' : 'Edit & Resubmit'}
                </Button>
                <Button variant="secondary" onClick={() => void openReportDetails(existingReportForDate)}>
                  {isAr ? 'عرض التفاصيل' : 'View Details'}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Navigation Tabs */}
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '14px' }}>
        {tabs
          .filter((t) => t.visible)
          .map((tab) => {
            const active = activeTab === tab.key
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                style={{
                  padding: '8px 14px',
                  borderRadius: '10px',
                  border: active ? '1.5px solid var(--ocean, #0284c7)' : '1px solid var(--border-soft)',
                  background: active ? 'rgba(2, 132, 199, 0.08)' : 'var(--surface)',
                  color: active ? 'var(--ocean, #0284c7)' : 'var(--heading-text)',
                  fontSize: '13px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                <span>{tab.label}</span>
                <span
                  style={{
                    padding: '1px 7px',
                    borderRadius: '999px',
                    fontSize: '11px',
                    background: active ? 'var(--ocean, #0284c7)' : 'var(--input-bg)',
                    color: active ? '#fff' : 'var(--muted-text)',
                  }}
                >
                  {tab.count}
                </span>
              </button>
            )
          })}
      </div>

      {/* Report List */}
      <div className="panel" style={{ padding: '14px' }}>
        {displayedReports.length === 0 ? (
          <div style={{ padding: '28px 16px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
            {isAr ? 'لا توجد تقارير في هذا القسم.' : 'No reports in this section yet.'}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {displayedReports.map((r) => {
              const badge = statusBadge(r.status, isAr)
              return (
                <div
                  key={r.id}
                  onClick={() => void openReportDetails(r)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') void openReportDetails(r)
                  }}
                  style={{
                    padding: '12px 14px',
                    borderRadius: '12px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface)',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', minWidth: '220px', flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                        {r.rep_name || r.rep_id}
                      </strong>
                      <span
                        style={{
                          padding: '2px 8px',
                          borderRadius: '999px',
                          fontSize: '11px',
                          fontWeight: 600,
                          background: 'var(--input-bg)',
                          color: 'var(--muted-text)',
                        }}
                      >
                        {roleLabel(r.rep_role, isAr)}
                      </span>
                      <span
                        style={{
                          padding: '2px 9px',
                          borderRadius: '999px',
                          fontSize: '11px',
                          fontWeight: 700,
                          background: badge.bg,
                          color: badge.fg,
                        }}
                      >
                        {badge.label}
                      </span>
                      {r.is_late && (
                        <span style={{ fontSize: '11px', color: '#b45309', fontWeight: 600 }}>
                          · {isAr ? 'متأخر' : 'Late'}
                        </span>
                      )}
                    </div>

                    <div style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                        <CalendarDays size={12} /> {r.report_date}
                      </span>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                        <Clock size={12} /> {new Date(r.submitted_at).toLocaleString(isAr ? 'ar-EG' : 'en-US')}
                      </span>
                      <span>
                        {isAr ? `الزيارات الفعلية: ${r.total_visits_count}` : `Actual visits: ${r.total_visits_count}`}
                      </span>
                      {r.reviewed_by_name && (
                        <span>
                          {isAr ? `المراجع: ${r.reviewed_by_name}` : `Reviewer: ${r.reviewed_by_name}`}
                        </span>
                      )}
                    </div>

                    {r.summary_notes && (
                      <div style={{ fontSize: '12.5px', color: 'var(--card-text)' }}>
                        {r.summary_notes.length > 140 ? `${r.summary_notes.slice(0, 140)}…` : r.summary_notes}
                      </div>
                    )}
                    {r.rejection_reason && (
                      <div style={{ fontSize: '12px', color: 'var(--rose-text)', fontWeight: 600 }}>
                        {isAr ? `سبب الرفض: ${r.rejection_reason}` : `Rejection reason: ${r.rejection_reason}`}
                      </div>
                    )}
                  </div>

                  <div
                    style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}
                    onClick={(e) => e.stopPropagation()}
                  >
                    {r.status === 'submitted' && r.can_approve && (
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
                        variant="secondary"
                        onClick={() => {
                          setCorrectTarget(r)
                          setCorrectNotes(r.summary_notes || '')
                          setCorrectStatus(r.status)
                          setCorrectReason('')
                        }}
                      >
                        <ShieldAlert size={14} /> {isAr ? 'تصحيح' : 'Correct'}
                      </Button>
                    )}
                    <Button variant="secondary" onClick={() => void openReportDetails(r)}>
                      {isAr ? 'التفاصيل' : 'Details'}
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Missing Reports Section (shown ONLY when genuinely applicable) */}
      {(summary?.missing_reports?.length ?? 0) > 0 && (
        <div className="panel" style={{ padding: '14px', marginTop: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '10px' }}>
            <AlertTriangle size={15} style={{ color: '#b45309' }} />
            <strong style={{ fontSize: '13.5px', color: 'var(--heading-text)' }}>
              {isAr ? 'تقارير مفقودة لأيام عمل بها نشاط أو خطة معتمدة' : 'Missing Reports (Working Days with Assigned Work)'}
            </strong>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            {summary?.missing_reports.map((m) => (
              <span
                key={`${m.rep_id}-${m.report_date}`}
                style={{
                  padding: '5px 10px',
                  borderRadius: '8px',
                  background: 'rgba(245,158,11,0.1)',
                  color: '#b45309',
                  fontSize: '12px',
                  fontWeight: 600,
                }}
              >
                {m.rep_name} · {m.report_date}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Structured Report Detail Modal */}
      <StandardModal
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={isAr ? 'تفاصيل تقرير العمل اليومي' : 'Daily Work Report Details'}
      >
        {detailLoading || !detailData ? (
          <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
            {isAr ? 'جاري تحميل التفاصيل...' : 'Loading report details...'}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {/* Employee Info */}
            <div
              style={{
                padding: '12px',
                borderRadius: '10px',
                background: 'var(--input-bg)',
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
                gap: '8px',
                fontSize: '12.5px',
              }}
            >
              <div>
                <span style={{ color: 'var(--muted-text)' }}>{isAr ? 'الموظف: ' : 'Employee: '}</span>
                <strong>{detailData.report.rep_name}</strong> ({roleLabel(detailData.report.rep_role, isAr)})
              </div>
              <div>
                <span style={{ color: 'var(--muted-text)' }}>{isAr ? 'المدير المباشر: ' : 'Manager: '}</span>
                <strong>{detailData.report.manager_name || (isAr ? 'الإدارة' : 'Admin')}</strong>
              </div>
              <div>
                <span style={{ color: 'var(--muted-text)' }}>{isAr ? 'تاريخ التقرير: ' : 'Report Date: '}</span>
                <strong>{detailData.report.report_date}</strong>
              </div>
              <div>
                <span style={{ color: 'var(--muted-text)' }}>{isAr ? 'الحالة: ' : 'Status: '}</span>
                <strong>{statusBadge(detailData.report.status, isAr).label}</strong>
              </div>
            </div>

            {/* Daily Summary Strip */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(105px, 1fr))', gap: '8px' }}>
              {[
                { k: isAr ? 'الزيارات الفعلية' : 'Actual Visits', v: detailData.summary.total_actual_visits },
                { k: isAr ? 'مخططة مكتملة' : 'Planned Done', v: detailData.summary.planned_completed },
                { k: isAr ? 'غير مخططة' : 'Unplanned', v: detailData.summary.unplanned_completed },
                { k: isAr ? 'لم تتم' : 'Not Visited', v: detailData.summary.not_visited_count },
                { k: isAr ? 'متابعات' : 'Follow-ups', v: detailData.summary.follow_ups_count },
              ].map((s) => (
                <div
                  key={s.k}
                  style={{
                    padding: '8px 10px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    textAlign: 'center',
                  }}
                >
                  <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{s.k}</div>
                  <strong style={{ fontSize: '16px', color: 'var(--heading-text)' }}>{s.v}</strong>
                </div>
              ))}
            </div>

            {/* Summary Notes & Rejection Reason */}
            {detailData.report.summary_notes && (
              <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)', fontSize: '13px' }}>
                <strong style={{ display: 'block', marginBottom: '4px', fontSize: '12px', color: 'var(--muted-text)' }}>
                  {isAr ? 'ملخص الموظف' : 'Employee Summary'}
                </strong>
                {detailData.report.summary_notes}
              </div>
            )}
            {detailData.report.rejection_reason && (
              <div
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  background: 'rgba(239,68,68,0.08)',
                  color: 'var(--rose-text)',
                  fontSize: '12.5px',
                  fontWeight: 600,
                }}
              >
                {isAr ? `سبب الرفض: ${detailData.report.rejection_reason}` : `Rejection reason: ${detailData.report.rejection_reason}`}
              </div>
            )}

            {/* Actual Daily Activities */}
            <div>
              <strong style={{ display: 'block', fontSize: '12.5px', marginBottom: '8px', color: 'var(--heading-text)' }}>
                {isAr ? 'الأنشطة والزيارات الفعلية' : 'Daily Activities & Visits'}
              </strong>
              {detailData.activities.length === 0 ? (
                <div style={{ padding: '14px', borderRadius: '8px', background: 'var(--input-bg)', fontSize: '12.5px', color: 'var(--muted-text)' }}>
                  {isAr ? 'لا توجد زيارات مسجلة في هذا اليوم.' : 'No completed or not-visited activities recorded on this date.'}
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '220px', overflowY: 'auto' }}>
                  {detailData.activities.map((a) => (
                    <div
                      key={a.id}
                      style={{
                        padding: '10px 12px',
                        borderRadius: '8px',
                        border: '1px solid var(--border-soft)',
                        fontSize: '12.5px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                        <strong>
                          {isAr && a.hcp_name_ar ? a.hcp_name_ar : a.hcp_name}
                          {a.hco_name ? ` · ${a.hco_name}` : ''}
                        </strong>
                        <span style={{ fontSize: '11px', fontWeight: 700, color: a.visit_type === 'planned' ? '#0284c7' : '#7c3aed' }}>
                          {a.visit_type === 'planned' ? (isAr ? 'مخططة' : 'Planned') : isAr ? 'غير مخططة' : 'Unplanned'} · {a.status}
                        </span>
                      </div>
                      {a.outcome && <div style={{ color: 'var(--card-text)', marginTop: '3px' }}>{a.outcome}</div>}
                      {a.notes && <div style={{ color: 'var(--muted-text)', marginTop: '2px' }}>{a.notes}</div>}
                      {a.not_visited_reason && (
                        <div style={{ color: 'var(--rose-text)', marginTop: '2px' }}>
                          {isAr ? `سبب عدم الزيارة: ${a.not_visited_reason}` : `Not-visited reason: ${a.not_visited_reason}`}
                        </div>
                      )}
                      {a.next_visit_date && (
                        <div style={{ color: '#059669', marginTop: '2px', fontSize: '11.5px' }}>
                          {isAr ? `متابعة: ${a.next_visit_date.slice(0, 10)}` : `Follow-up: ${a.next_visit_date.slice(0, 10)}`}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Approval History */}
            <div>
              <strong style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', marginBottom: '6px' }}>
                <History size={13} /> {isAr ? 'سجل المراجعة والاعتماد' : 'Approval History'}
              </strong>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '140px', overflowY: 'auto' }}>
                {detailData.history.map((h) => (
                  <div key={h.id} style={{ fontSize: '12px', color: 'var(--muted-text)', borderBottom: '1px solid var(--border-soft)', paddingBottom: '4px' }}>
                    <strong style={{ color: 'var(--heading-text)' }}>v{h.version} · {h.event_type}</strong> — {h.actor_name || 'System'} ·{' '}
                    {new Date(h.created_at).toLocaleString(isAr ? 'ar-EG' : 'en-US')}
                    {h.rejection_reason ? ` (${h.rejection_reason})` : ''}
                    {h.correction_reason ? ` (${h.correction_reason})` : ''}
                  </div>
                ))}
              </div>
            </div>

            {/* Actions */}
            {detailData.report.status === 'submitted' && detailData.report.can_approve && (
              <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                <Button
                  variant="secondary"
                  disabled={actionBusy}
                  onClick={() => {
                    setRejectTarget(detailData.report)
                    setRejectReason('')
                  }}
                >
                  <XCircle size={14} /> {isAr ? 'رفض' : 'Reject'}
                </Button>
                <Button variant="primary" disabled={actionBusy} onClick={() => void handleApprove(detailData.report)}>
                  <CheckCircle2 size={14} /> {isAr ? 'اعتماد التقرير' : 'Approve Report'}
                </Button>
              </div>
            )}
          </div>
        )}
      </StandardModal>

      {/* Edit & Resubmit Modal */}
      <StandardModal
        isOpen={Boolean(resubmitTarget)}
        onClose={() => setResubmitTarget(null)}
        title={isAr ? 'تعديل وإعادة إرسال التقرير' : 'Edit & Resubmit Daily Report'}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <textarea
            rows={4}
            className="input"
            value={resubmitNotes}
            onChange={(e) => setResubmitNotes(e.target.value)}
            style={{ width: '100%', padding: '10px', fontSize: '13px' }}
          />
          <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setResubmitTarget(null)}>
              {isAr ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button variant="primary" disabled={actionBusy} onClick={() => void handleResubmit(false)}>
              {isAr ? 'إعادة إرسال للمراجعة' : 'Resubmit for Review'}
            </Button>
          </div>
        </div>
      </StandardModal>

      {/* Reject Modal */}
      <StandardModal
        isOpen={Boolean(rejectTarget)}
        onClose={() => setRejectTarget(null)}
        title={isAr ? 'رفض التقرير اليومي' : 'Reject Daily Report'}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <textarea
            rows={3}
            className="input"
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder={isAr ? 'اكتب سبب الرفض (إجباري)...' : 'Enter mandatory rejection reason...'}
            style={{ width: '100%', padding: '10px', fontSize: '13px' }}
          />
          <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setRejectTarget(null)}>
              {isAr ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button variant="primary" disabled={actionBusy || !rejectReason.trim()} onClick={() => void handleReject()}>
              {isAr ? 'تأكيد الرفض' : 'Confirm Rejection'}
            </Button>
          </div>
        </div>
      </StandardModal>

      {/* Admin Correction Modal */}
      <StandardModal
        isOpen={Boolean(correctTarget)}
        onClose={() => setCorrectTarget(null)}
        title={isAr ? 'تصحيح إداري للتقرير' : 'Administrative Report Correction'}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <select
            className="input"
            value={correctStatus}
            onChange={(e) => setCorrectStatus(e.target.value as 'draft' | 'submitted' | 'approved' | 'rejected')}
            style={{ height: '38px' }}
          >
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="submitted">Submitted</option>
            <option value="draft">Draft</option>
          </select>
          <textarea
            rows={3}
            className="input"
            value={correctNotes}
            onChange={(e) => setCorrectNotes(e.target.value)}
            placeholder={isAr ? 'ملاحظات التقرير...' : 'Updated summary notes...'}
            style={{ width: '100%', padding: '10px', fontSize: '13px' }}
          />
          <textarea
            rows={2}
            className="input"
            value={correctReason}
            onChange={(e) => setCorrectReason(e.target.value)}
            placeholder={isAr ? 'سبب التصحيح الإداري (إجباري)...' : 'Mandatory administrative correction reason...'}
            style={{ width: '100%', padding: '10px', fontSize: '13px' }}
          />
          <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setCorrectTarget(null)}>
              {isAr ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button variant="primary" disabled={actionBusy || !correctReason.trim()} onClick={() => void handleAdminCorrect()}>
              {isAr ? 'حفظ التصحيح' : 'Save Correction'}
            </Button>
          </div>
        </div>
      </StandardModal>
    </section>
  )
}
