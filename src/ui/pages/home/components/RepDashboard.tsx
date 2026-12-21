'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  TrendingUp,
  Target,
  CalendarCheck,
  Package,
  AlertTriangle,
  CalendarClock,
  ClipboardList,
  MapPin,
  Box,
  RefreshCw,
  ArrowRight,
  CheckCircle2,
  Clock,
  XCircle,
  User as UserIcon,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrencyCompact } from '@/lib/format'
import { canAccessPage } from '@/lib/auth/permissions'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi } from '@/lib/reports/reports-service'
import type {
  SalesDistributionReport,
  VisitsMedicalReport,
  TargetsPerformanceReport,
} from '@/lib/reports/reports-service'
import { visitService, type VisitRecord } from '@/lib/visits/visit-service'
import { dailyReportsApi, type DailyReportItem } from '@/lib/daily-reports/daily-reports-service'
import { fetchBudgetsOverview, type ApiBudgetOverview } from '@/lib/budgets/budgets-service'
import { Wallet } from 'lucide-react'
import type { User } from '@/lib/auth/types'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import {
  DashboardHeader,
  MetricCard,
  AreaTrendChartCard,
  RecentActivityFeed,
} from './DashboardShared'
import {
  type RepDateRange,
  getRepPeriodDates,
  getTimeGreeting,
  computeRepVisitMetrics,
  computeRepTargetMetrics,
  buildRepSalesTrend,
  buildRepVisitsTrend,
  buildRepRecentActivities,
} from './rep-dashboard-helpers'

interface RepDashboardProps {
  user: User | null
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: any) => void
  onNavigateWithFilter?: (tab: string, params?: Record<string, string>) => void
}

export function RepDashboard({ user, setActive, onOpen }: RepDashboardProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<RepDateRange>('month')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)
  const [refreshTick, setRefreshTick] = useState(0)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [prevSalesReport, setPrevSalesReport] = useState<SalesDistributionReport | null>(null)
  const [visitsReport, setVisitsReport] = useState<VisitsMedicalReport | null>(null)
  const [targetsReport, setTargetsReport] = useState<TargetsPerformanceReport | null>(null)
  const [periodVisits, setPeriodVisits] = useState<VisitRecord[]>([])
  const [todayVisits, setTodayVisits] = useState<VisitRecord[]>([])
  const [dailyReports, setDailyReports] = useState<DailyReportItem[]>([])
  const [budgetOverview, setBudgetOverview] = useState<ApiBudgetOverview | null>(null)

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError(null)
    setUnauthorized(false)

    const { start_date, end_date, prev_start_date, prev_end_date, today } = getRepPeriodDates(dateRange)
    const params = { start_date, end_date }

    try {
      const [sales, prevSales, visitsRep, targets, visitsListRes, todayVisitsRes, dailyRepRes, budgetRes] = await Promise.all([
        reportsApi.getSalesDistribution(params),
        reportsApi.getSalesDistribution({ start_date: prev_start_date, end_date: prev_end_date }).catch(() => null),
        reportsApi.getVisitsMedical(params),
        reportsApi.getTargetsPerformance(params),
        visitService.fetchVisits({ date_from: start_date, date_to: end_date, page_size: 200 }).catch(() => ({
          items: [] as VisitRecord[],
          total: 0,
          page: 1,
          page_size: 200,
        })),
        visitService.fetchVisits({ date_from: today, date_to: today, page_size: 50 }).catch(() => ({
          items: [] as VisitRecord[],
          total: 0,
          page: 1,
          page_size: 50,
        })),
        dailyReportsApi.listReports({ start_date, end_date }).catch(() => ({
          items: [] as DailyReportItem[],
          total: 0,
        })),
        fetchBudgetsOverview().catch(() => null),
      ])

      setSalesReport(sales)
      setPrevSalesReport(prevSales)
      setVisitsReport(visitsRep)
      setTargetsReport(targets)
      setPeriodVisits(visitsListRes.items || [])
      setTodayVisits((todayVisitsRes.items || []).filter((v) => !v.is_unplanned || v.status === 'scheduled'))
      setDailyReports(dailyRepRes.items || [])
      setBudgetOverview(budgetRes)
    } catch (err: any) {
      if (err?.status === 403 || err?.statusCode === 403) {
        setUnauthorized(true)
      } else {
        setError(err instanceof Error ? err.message : 'Failed to load Rep dashboard data')
      }
    } finally {
      setLoading(false)
    }
  }, [dateRange])

  useEffect(() => {
    void loadDashboard()
  }, [loadDashboard, refreshTick])

  useLiveRefresh(
    ['dashboard', 'invoices', 'sell-in', 'visits', 'visit-plans', 'targets', 'budgets', 'stock'],
    () => {
      void loadDashboard()
    },
  )

  const greeting = getTimeGreeting(isAr ? 'ar' : 'en')
  const repDisplayName = user?.name || (isAr ? 'المندوب الطبي' : 'Medical Representative')

  const totalSales =
    Number(salesReport?.kpis.total_delivered_amount_egp ?? 0) +
    Number(salesReport?.standalone_invoiced_egp ?? 0)
  const prevTotalSales =
    Number(prevSalesReport?.kpis.total_delivered_amount_egp ?? 0) +
    Number(prevSalesReport?.standalone_invoiced_egp ?? 0)
  const salesDeltaPct =
    prevTotalSales > 0 ? Math.round(((totalSales - prevTotalSales) / prevTotalSales) * 100) : null

  const targetMetrics = useMemo(() => computeRepTargetMetrics(targetsReport), [targetsReport])
  const visitMetrics = useMemo(() => computeRepVisitMetrics(periodVisits), [periodVisits])
  const samplesDistributed = Number(visitsReport?.kpis.total_samples_distributed ?? 0)

  const salesTrend = useMemo(() => buildRepSalesTrend(salesReport), [salesReport])
  const visitsTrend = useMemo(() => buildRepVisitsTrend(periodVisits), [periodVisits])
  const recentActivities = useMemo(
    () => buildRepRecentActivities(periodVisits, dailyReports, isAr ? 'ar' : 'en'),
    [periodVisits, dailyReports, isAr],
  )

  const quickActions = useMemo(() => {
    const candidates = [
      {
        id: 'log-visit',
        page: 'Visits',
        label: isAr ? 'تسجيل زيارة' : 'Log Visit',
        sub: isAr ? 'زيارة طبية جديدة' : 'Record an HCP call',
        icon: CalendarCheck,
        onClick: () => {
          if (onOpen) {
            setActive('Visits')
          } else {
            setActive('Visits')
          }
        },
      },
      {
        id: 'daily-report',
        page: 'Daily Report',
        label: isAr ? 'التقرير اليومي' : 'Daily Report',
        sub: isAr ? 'إرسال تقرير اليوم' : 'Submit today’s summary',
        icon: ClipboardList,
        onClick: () => setActive('Daily Report'),
      },
      {
        id: 'visit-plan',
        page: 'Visit plan',
        label: isAr ? 'خطة الزيارات' : 'My Visit Plan',
        sub: isAr ? 'جدول الزيارات المخطط' : 'View planned schedule',
        icon: MapPin,
        onClick: () => setActive('Visit plan'),
      },
      {
        id: 'my-stock',
        page: 'Stock',
        label: isAr ? 'مخزون العينات' : 'My Stock',
        sub: isAr ? 'أرصدة العينات المخصصة' : 'Sample allocation balances',
        icon: Box,
        onClick: () => setActive('Stock'),
      },
    ]
    return candidates.filter((item) => canAccessPage(item.page, 'rep', user))
  }, [isAr, onOpen, setActive, user])

  if (loading) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <div className="panel" style={{ padding: '28px', textAlign: 'center', color: 'var(--muted-text)' }}>
          {isAr ? 'جاري تحميل مساحة العمل اليومية للمندوب…' : 'Loading your personal workspace…'}
        </div>
      </div>
    )
  }

  if (unauthorized) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        <AlertTriangle style={{ margin: '0 auto 8px', color: 'var(--amber, #d97706)' }} />
        <p style={{ margin: 0 }}>{isAr ? 'غير مصرح لك بعرض هذه البيانات.' : 'You are not authorized to view this dashboard.'}</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        <AlertTriangle style={{ margin: '0 auto 8px', color: 'var(--rose, #d9798b)' }} />
        <p style={{ color: 'var(--rose, #d9798b)', marginBottom: '14px' }}>{error}</p>
        <Button variant="secondary" onClick={() => setRefreshTick((t) => t + 1)}>
          <RefreshCw size={14} data-icon="inline-start" /> {isAr ? 'إعادة المحاولة' : 'Retry'}
        </Button>
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '22px' }}>
      {/* A. Welcome Header */}
      <DashboardHeader
        badgeLabel={isAr ? 'مساحة عمل المندوب الطبي' : 'Medical Representative Workspace'}
        badgeIcon={UserIcon}
        badgeTone="blue"
        contextLabel={user?.region || (isAr ? 'مندوب طبي' : 'Field Sales')}
        welcomeName={`${greeting}, ${repDisplayName}`}
        description={
          isAr
            ? 'تابع مبيعاتك المسلمة، خطة زيارات اليوم، تقدم الأهداف، وتوزيع العينات.'
            : 'Track your personal delivered sales, today’s scheduled calls, target attainment, and sample handovers.'
        }
        dateRange={dateRange}
        onDateRangeChange={(r) => setDateRange(r as RepDateRange)}
        lang={isAr ? 'ar' : 'en'}
        actions={
          <Button variant="secondary" onClick={() => setRefreshTick((t) => t + 1)}>
            <RefreshCw size={14} data-icon="inline-start" /> {isAr ? 'تحديث' : 'Refresh'}
          </Button>
        }
      />

      {/* B. Four Personal KPI Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
          gap: '16px',
        }}
      >
        <MetricCard
          title={isAr ? 'مبيعاتي المسلمة' : 'My Delivered Sales'}
          value={formatCurrencyCompact(totalSales, 'EGP', lang)}
          subtext={
            salesDeltaPct !== null
              ? isAr
                ? `مقارنة بالفترة السابقة (${formatCurrencyCompact(prevTotalSales, 'EGP', lang)})`
                : `vs previous period (${formatCurrencyCompact(prevTotalSales, 'EGP', lang)})`
              : isAr
                ? 'إجمالي المبيعات المسلمة خلال الفترة'
                : 'Total delivered sales in selected period'
          }
          trend={salesDeltaPct !== null ? `${salesDeltaPct >= 0 ? '+' : ''}${salesDeltaPct}%` : undefined}
          isPositive={salesDeltaPct === null || salesDeltaPct >= 0}
          icon={TrendingUp}
          variant="blue"
          sparkline={salesTrend.points.length > 1 ? salesTrend.points : undefined}
        />

        <MetricCard
          title={isAr ? 'تحقيق الهدف' : 'Target Attainment'}
          value={
            targetMetrics.hasTarget && targetMetrics.attainmentPct !== null
              ? `${targetMetrics.attainmentPct}%`
              : isAr
                ? 'لا يوجد هدف محدد'
                : 'No target set'
          }
          subtext={
            targetMetrics.hasTarget
              ? isAr
                ? `المحقق ${formatCurrencyCompact(targetMetrics.totalAchieved, 'EGP', lang)} من ${formatCurrencyCompact(targetMetrics.totalTarget, 'EGP', lang)} · المتبقي ${formatCurrencyCompact(targetMetrics.remaining, 'EGP', lang)}`
                : `${formatCurrencyCompact(targetMetrics.totalAchieved, 'EGP', lang)} of ${formatCurrencyCompact(targetMetrics.totalTarget, 'EGP', lang)} · Remaining ${formatCurrencyCompact(targetMetrics.remaining, 'EGP', lang)}`
              : isAr
                ? 'لم يتم تعيين هدف شخصي لهذه الفترة'
                : 'No personal target assigned for this period'
          }
          icon={Target}
          variant={targetMetrics.hasTarget ? 'green' : 'orange'}
          onClick={canAccessPage('Targets', 'rep', user) ? () => setActive('Targets') : undefined}
        />

        <MetricCard
          title={isAr ? 'إتمام الزيارات المخططة' : 'Visit Completion'}
          value={
            visitMetrics.completionRatePct !== null
              ? `${visitMetrics.completionRatePct}%`
              : isAr
                ? 'لا توجد زيارات مخططة'
                : 'No planned visits'
          }
          subtext={
            isAr
              ? `${visitMetrics.completedPlannedCount} مكتملة من ${visitMetrics.plannedCount} زيارة مخططة`
              : `${visitMetrics.completedPlannedCount} completed of ${visitMetrics.plannedCount} planned visits`
          }
          icon={CalendarCheck}
          variant="purple"
          sparkline={visitsTrend.points.length > 1 ? visitsTrend.points : undefined}
          onClick={canAccessPage('Visits', 'rep', user) ? () => setActive('Visits') : undefined}
        />

        <MetricCard
          title={isAr ? 'العينات الموزعة' : 'Samples Distributed'}
          value={samplesDistributed.toLocaleString()}
          subtext={isAr ? 'إجمالي العينات المسلمة خلال الفترة' : 'Actual samples handed over in period'}
          icon={Package}
          variant="teal"
          onClick={canAccessPage('Stock', 'rep', user) ? () => setActive('Stock') : undefined}
        />
      </div>

      {/* G. Quick Actions Bar */}
      {quickActions.length > 0 && (
        <div
          className="panel"
          style={{
            padding: '16px 20px',
            borderRadius: '18px',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
            gap: '12px',
          }}
        >
          {quickActions.map((qa) => {
            const Icon = qa.icon
            return (
              <button
                key={qa.id}
                type="button"
                onClick={qa.onClick}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '10px',
                  padding: '12px 14px',
                  borderRadius: '14px',
                  border: '1px solid var(--border-soft, #E2E8F0)',
                  background: 'var(--surface-raised, #F8FAFC)',
                  cursor: 'pointer',
                  textAlign: isAr ? 'right' : 'left',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                  <span
                    style={{
                      width: '34px',
                      height: '34px',
                      borderRadius: '10px',
                      background: 'rgba(37, 99, 235, 0.1)',
                      color: '#2563EB',
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      flexShrink: 0,
                    }}
                  >
                    <Icon size={17} />
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--heading-text)' }}>{qa.label}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--muted-text)' }}>{qa.sub}</div>
                  </div>
                </div>
                <ArrowRight size={15} style={{ color: 'var(--muted-text)', flexShrink: 0 }} />
              </button>
            )
          })}
        </div>
      )}

      {/* C. Today's Work + E. My Targets */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))',
          gap: '18px',
        }}
      >
        {/* C. Today's Work */}
        <div className="panel" style={{ padding: '22px', borderRadius: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <CalendarClock size={18} style={{ color: '#2563EB' }} />
                <h3 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800, color: 'var(--heading-text)' }}>
                  {isAr ? 'أعمال اليوم' : "Today's Work"}
                </h3>
              </div>
              <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: 'var(--muted-text)' }}>
                {isAr ? 'الزيارات المجدولة لليوم وحالة التنفيذ' : 'Scheduled HCP calls for today'}
              </p>
            </div>
            {canAccessPage('Visits', 'rep', user) && (
              <Button variant="secondary" onClick={() => setActive('Visits')} style={{ fontSize: '12px', padding: '6px 12px' }}>
                {isAr ? 'فتح الزيارات' : 'Open Visits'}
              </Button>
            )}
          </div>

          {todayVisits.length === 0 ? (
            <EmptyState
              message={
                isAr
                  ? 'لا توجد زيارات مجدولة لليوم. يمكنك مراجعة خطة الزيارات أو تسجيل زيارة مباشرة.'
                  : 'No visits scheduled for today. Check your visit plan or log an HCP call.'
              }
            />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {todayVisits.map((v) => {
                const hcpTitle = (isAr ? v.hcp_name_ar || v.hcp_name : v.hcp_name) || v.visit_code
                const isDone = v.status === 'completed'
                const isCancelled = v.status === 'cancelled'
                return (
                  <div
                    key={v.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '12px',
                      padding: '12px 14px',
                      borderRadius: '14px',
                      border: '1px solid var(--border-soft, #E2E8F0)',
                      background: 'var(--surface-raised, #F8FAFC)',
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--heading-text)' }}>
                        {hcpTitle}
                      </div>
                      <div style={{ fontSize: '0.76rem', color: 'var(--muted-text)', marginTop: '3px' }}>
                        {v.planned_date?.slice(0, 10)}
                        {v.hco_name ? ` · ${v.hco_name}` : ''}
                        {v.purpose ? ` · ${v.purpose}` : ''}
                      </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
                      <span
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '4px',
                          fontSize: '11px',
                          fontWeight: 700,
                          padding: '3px 9px',
                          borderRadius: '99px',
                          background: isDone
                            ? 'rgba(16, 185, 129, 0.14)'
                            : isCancelled
                              ? 'rgba(239, 68, 68, 0.12)'
                              : 'rgba(37, 99, 235, 0.12)',
                          color: isDone ? '#059669' : isCancelled ? '#DC2626' : '#2563EB',
                        }}
                      >
                        {isDone ? <CheckCircle2 size={12} /> : isCancelled ? <XCircle size={12} /> : <Clock size={12} />}
                        {v.status}
                      </span>
                      {!isDone && canAccessPage('Visits', 'rep', user) && (
                        <Button
                          variant="primary"
                          onClick={() => setActive('Visits')}
                          style={{ padding: '5px 10px', fontSize: '12px' }}
                        >
                          {isAr ? 'تسجيل' : 'Log'}
                        </Button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* E. My Targets */}
        <div className="panel" style={{ padding: '22px', borderRadius: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Target size={18} style={{ color: '#059669' }} />
                <h3 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800, color: 'var(--heading-text)' }}>
                  {isAr ? 'أهدافي الشخصية' : 'My Targets'}
                </h3>
              </div>
              <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: 'var(--muted-text)' }}>
                {isAr ? 'الأهداف المخصصة لك فقط خلال الفترة المحددة' : 'Your assigned personal targets for the selected period'}
              </p>
            </div>
            {canAccessPage('Targets', 'rep', user) && (
              <Button variant="secondary" onClick={() => setActive('Targets')} style={{ fontSize: '12px', padding: '6px 12px' }}>
                {isAr ? 'عرض الكل' : 'View Targets'}
              </Button>
            )}
          </div>

          {!targetMetrics.hasTarget ? (
            <EmptyState
              message={
                isAr
                  ? 'لا يوجد هدف محدد — لم يتم تخصيص أهداف شخصية لهذه الفترة بعد.'
                  : 'No target assigned — no personal targets have been assigned for this period.'
              }
            />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {targetMetrics.items.map((tItem) => {
                const targetVal = Number(tItem.target_value || 0)
                const achievedVal = Number(tItem.achieved_value || 0)
                const remVal = Math.max(0, targetVal - achievedVal)
                const pct = Math.min(100, Math.max(0, Math.round(Number(tItem.achievement_pct || 0))))
                return (
                  <div
                    key={tItem.id}
                    style={{
                      padding: '14px',
                      borderRadius: '14px',
                      border: '1px solid var(--border-soft, #E2E8F0)',
                      background: 'var(--surface-raised, #F8FAFC)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '8px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                      <strong style={{ fontSize: '0.9rem', color: 'var(--heading-text)' }}>{tItem.name}</strong>
                      <span style={{ fontSize: '0.85rem', fontWeight: 800, color: '#059669' }}>
                        {Math.round(Number(tItem.achievement_pct || 0))}%
                      </span>
                    </div>
                    <div style={{ height: '7px', borderRadius: '99px', background: 'rgba(148, 163, 184, 0.25)', overflow: 'hidden' }}>
                      <div
                        style={{
                          width: `${pct}%`,
                          height: '100%',
                          borderRadius: '99px',
                          background: 'linear-gradient(90deg, #10B981, #059669)',
                        }}
                      />
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', fontSize: '0.76rem', color: 'var(--muted-text)' }}>
                      <span>
                        {isAr ? 'الهدف:' : 'Target:'} {formatCurrencyCompact(targetVal, 'EGP', lang)}
                      </span>
                      <span>
                        {isAr ? 'المحقق:' : 'Achieved:'} {formatCurrencyCompact(achievedVal, 'EGP', lang)}
                      </span>
                      <span>
                        {isAr ? 'المتبقي:' : 'Remaining:'} {formatCurrencyCompact(remVal, 'EGP', lang)}
                      </span>
                      <span>
                        {tItem.period_start?.slice(0, 10)} → {tItem.period_end?.slice(0, 10)}
                      </span>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {/* E2. Target & Budget Alignment */}
      {(() => {
        const activeTarget = (targetsReport?.items ?? []).find((t) => t.status === 'active') ?? null
        const activeBudget = (budgetOverview?.budgets ?? []).find((b) => b.status === 'active') ?? null
        const periodsMatch = Boolean(
          activeTarget &&
          activeBudget &&
          activeTarget.period_start.slice(0, 10) <= activeBudget.period_end &&
          activeBudget.period_start <= activeTarget.period_end.slice(0, 10),
        )
        return (
          <div className="panel" style={{ padding: '20px', borderRadius: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Wallet size={18} style={{ color: '#2563eb' }} />
                <h3 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800, color: 'var(--heading-text)' }}>
                  {isAr ? 'الهدف والميزانية المساندة' : 'My Target & Expense Budget'}
                </h3>
                {activeTarget && activeBudget && (
                  <span style={{ fontSize: '11px', fontWeight: 600, padding: '2px 8px', borderRadius: '999px', background: periodsMatch ? 'rgba(16,185,129,0.12)' : 'rgba(245,158,11,0.12)', color: periodsMatch ? '#059669' : '#d97706' }}>
                    {periodsMatch
                      ? isAr ? 'فترة متطابقة' : 'Matched Period'
                      : isAr ? 'فترات مختلفة' : 'Separate Periods'}
                  </span>
                )}
              </div>
              {canAccessPage('Budgets', 'rep', user) && (
                <Button variant="secondary" onClick={() => setActive('Budgets')} style={{ fontSize: '12px', padding: '6px 12px' }}>
                  {isAr ? 'تسجيل نفقة / الميزانية' : 'Open Budgets'}
                </Button>
              )}
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '14px' }}>
              <div style={{ padding: '14px', borderRadius: '14px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-soft, #e2e8f0)' }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: '#2563eb', marginBottom: '8px' }}>
                  {isAr ? 'مسار الأداء (Target)' : 'Performance Target'}
                </div>
                {!activeTarget ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--muted-text)' }}>
                    {isAr ? 'غير معين' : 'Not assigned'}
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '0.84rem' }}>
                    <div>{isAr ? 'الهدف:' : 'Target:'} <strong>{formatCurrencyCompact(Number(activeTarget.target_value || 0), 'EGP', lang)}</strong></div>
                    <div>{isAr ? 'المحقق:' : 'Achieved:'} <strong>{formatCurrencyCompact(Number(activeTarget.achieved_value || 0), 'EGP', lang)}</strong> ({Number(activeTarget.achievement_pct || 0).toFixed(1)}%)</div>
                    <div>{isAr ? 'المتبقي:' : 'Remaining:'} <strong>{formatCurrencyCompact(Math.max(0, Number(activeTarget.target_value || 0) - Number(activeTarget.achieved_value || 0)), 'EGP', lang)}</strong></div>
                    <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{activeTarget.period_start.slice(0, 10)} → {activeTarget.period_end.slice(0, 10)}</div>
                  </div>
                )}
              </div>

              <div style={{ padding: '14px', borderRadius: '14px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-soft, #e2e8f0)' }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: '#059669', marginBottom: '8px' }}>
                  {isAr ? 'مسار الميزانية (Budget)' : 'Expense Budget'}
                </div>
                {!activeBudget ? (
                  <div style={{ fontSize: '0.84rem', color: 'var(--muted-text)' }}>
                    {isAr ? 'غير معين' : 'Not assigned'}
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '0.84rem' }}>
                    <div>{isAr ? 'المخصص:' : 'Allocated:'} <strong>{formatCurrencyCompact(Number(activeBudget.amount_allocated || 0), 'EGP', lang)}</strong></div>
                    <div>{isAr ? 'المنصرف:' : 'Spent:'} <strong>{formatCurrencyCompact(Number(activeBudget.spent_amount || 0), 'EGP', lang)}</strong></div>
                    <div>{isAr ? 'المتاح:' : 'Available:'} <strong style={{ color: '#059669' }}>{formatCurrencyCompact(Number(activeBudget.remaining_amount || 0), 'EGP', lang)}</strong></div>
                    <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{activeBudget.period_start} → {activeBudget.period_end}</div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )
      })()}

      {/* D. My Performance Charts */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))',
          gap: '18px',
        }}
      >
        <AreaTrendChartCard
          title={isAr ? 'تطور مبيعاتي المسلمة' : 'Delivered Sales Trend'}
          subtitle={isAr ? 'المبيعات المسلمة والمفوترة خلال الفترة' : 'Realized personal delivered sales over the period'}
          totalText={formatCurrencyCompact(totalSales, 'EGP', lang)}
          growthBadge={
            salesDeltaPct !== null ? `${salesDeltaPct >= 0 ? '+' : ''}${salesDeltaPct}%` : undefined
          }
          dataPoints={salesTrend.points}
          labels={salesTrend.labels}
          gradientId="repSalesGrad"
          strokeColor="#2563EB"
        />

        <AreaTrendChartCard
          title={isAr ? 'تطور الزيارات المكتملة' : 'Completed Visits Trend'}
          subtitle={isAr ? 'عدد الزيارات المكتملة يومياً خلال الفترة' : 'Daily completed HCP visits during the period'}
          totalText={`${visitMetrics.totalCompletedCount} ${isAr ? 'زيارة' : 'visits'}`}
          dataPoints={visitsTrend.points}
          labels={visitsTrend.labels}
          gradientId="repVisitsGrad"
          strokeColor="#7C3AED"
        />
      </div>

      {/* F. My Recent Activities */}
      <RecentActivityFeed
        title={isAr ? 'أنشطتي الأخيرة' : 'My Recent Activities'}
        subtitle={
          isAr
            ? 'آخر الزيارات المكتملة، تسليمات العينات، والتقارير اليومية المرسلة'
            : 'Your recent completed visits, sample handovers, and submitted daily reports'
        }
        items={recentActivities}
        lang={isAr ? 'ar' : 'en'}
      />
    </div>
  )
}
