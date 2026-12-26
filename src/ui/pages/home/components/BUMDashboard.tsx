'use client'

import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import {
  TrendingUp,
  Award,
  CalendarCheck,
  Package,
  Users,
  DollarSign,
  AlertTriangle,
  Building2,
  RotateCcw,
  Search,
  Target,
  Sparkles,
  ArrowRight,
  Clock,
  ChevronDown,
  ChevronUp,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { canAccessPage } from '@/lib/auth'
import { formatCurrencyCompact } from '@/lib/format'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi } from '@/lib/reports/reports-service'
import type {
  SalesDistributionReport,
  VisitsMedicalReport,
  TargetsPerformanceReport,
  FinancialReport,
  InventoryReport,
} from '@/lib/reports/reports-service'
import { targetsApi, type RepLeaderboardEntry, type Target as TargetRecord } from '@/lib/targets/targets-service'
import type { AdminDashboardProductPerformance } from '@/lib/admin/admin-service'
import { ProductCommercialPerformanceMatrix } from './AdminDashboard'
import { fetchBudgetsOverview, type ApiBudgetOverview } from '@/lib/budgets/budgets-service'
import { Wallet } from 'lucide-react'
import type { User } from '@/lib/auth/types'
import {
  MetricCard,
  DarkHeroCard,
  AreaTrendChartCard,
  DashboardHeader,
  ActionCenter,
  DonutGaugeCard,
  type ActionCenterItem,
} from './DashboardShared'

interface BUMDashboardProps {
  user: User | null
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: string) => void
  onNavigateWithFilter?: (tab: string, options?: { filter?: string; overlay?: string }) => void
}

interface TeamPerformanceRow {
  id: string
  name: string
  roleLabel: string
  roleLabelAr: string
  kind: 'flm' | 'rep'
  targetValue: number | null
  achievedValue: number | null
  attainmentPct: number | null
  plannedVisits: number | null
  completedVisits: number | null
  missedVisits: number | null
  visitCompletionPct: number | null
  samplesCount: number | null
  targetCount: number
}

function getDateWindow(dateRange: 'month' | 'quarter' | 'year') {
  const now = new Date()
  const start =
    dateRange === 'year'
      ? new Date(now.getFullYear(), 0, 1)
      : dateRange === 'quarter'
        ? new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1)
        : new Date(now.getFullYear(), now.getMonth(), 1)
  const fmt = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(d)
  return { start_date: fmt(start), end_date: fmt(now) }
}

function formatTargetTypeLabel(type: string, isAr: boolean): string {
  const map: Record<string, { en: string; ar: string }> = {
    sales_value: { en: 'Sales Value', ar: 'قيمة المبيعات' },
    sales_quantity: { en: 'Sales Quantity', ar: 'كمية المبيعات' },
    sell_out_value: { en: 'Sell-Out Value', ar: 'قيمة البيع الميداني' },
    sell_out_quantity: { en: 'Sell-Out Quantity', ar: 'كمية البيع الميداني' },
    visits: { en: 'Medical Visits', ar: 'الزيارات الطبية' },
    collections: { en: 'Collections', ar: 'التحصيلات' },
  }
  const found = map[type]
  if (found) return isAr ? found.ar : found.en
  return type.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function BUMDashboard({ user, setActive, onNavigateWithFilter }: BUMDashboardProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const effectiveRole = user?.role || 'business_unit_manager'

  const [dateRange, setDateRange] = useState<'month' | 'quarter' | 'year'>('month')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [visitsReport, setVisitsReport] = useState<VisitsMedicalReport | null>(null)
  const [targetsReport, setTargetsReport] = useState<TargetsPerformanceReport | null>(null)
  const [financialReport, setFinancialReport] = useState<FinancialReport | null>(null)
  const [inventoryReport, setInventoryReport] = useState<InventoryReport | null>(null)
  const [repLeaderboard, setRepLeaderboard] = useState<RepLeaderboardEntry[]>([])
  const [bumTargets, setBumTargets] = useState<TargetRecord[]>([])
  const [bumProductMatrix, setBumProductMatrix] = useState<AdminDashboardProductPerformance[]>([])
  const [budgetOverview, setBudgetOverview] = useState<ApiBudgetOverview | null>(null)

  const [teamFilter, setTeamFilter] = useState<'all' | 'flm' | 'rep'>('all')
  const [teamSearch, setTeamSearch] = useState('')
  const [expandedMemberId, setExpandedMemberId] = useState<string | null>(null)

  const canViewReports = canAccessPage('Reports', effectiveRole, user)
  const canViewTargets = canAccessPage('Targets', effectiveRole, user)
  const canViewCashIn = canAccessPage('Cash In', effectiveRole, user)
  const canViewVisits = canAccessPage('Visits', effectiveRole, user)
  const canViewSellOut = canAccessPage('Sell-out', effectiveRole, user)

  const loadData = useCallback(async (range: 'month' | 'quarter' | 'year') => {
    setLoading(true)
    setError(null)
    setUnauthorized(false)

    const params = getDateWindow(range)

    try {
      const [sales, visits, targets, financial, inventory, leaderboard, bumTgtRes, budgetRes, matrixRes] = await Promise.all([
        reportsApi.getSalesDistribution(params),
        reportsApi.getVisitsMedical(params),
        reportsApi.getTargetsPerformance(params),
        reportsApi.getFinancial(params).catch(() => null),
        reportsApi.getInventory({}).catch(() => null),
        targetsApi.getRepLeaderboard(params.start_date, params.end_date).catch(() => ({ items: [], period_start: null, period_end: null })),
        targetsApi.listTargets({ scope_type: 'bum', status: 'active', page_size: 20 }).catch(() => ({ items: [], total: 0, page: 1, page_size: 20 })),
        fetchBudgetsOverview().catch(() => null),
        targetsApi.getBumProductMatrix(params.start_date, params.end_date).catch(() => []),
      ])
      setSalesReport(sales)
      setVisitsReport(visits)
      setTargetsReport(targets)
      setFinancialReport(financial)
      setInventoryReport(inventory)
      setRepLeaderboard(leaderboard?.items ?? [])
      setBumTargets(bumTgtRes?.items ?? [])
      setBudgetOverview(budgetRes)
      setBumProductMatrix(matrixRes ?? [])
    } catch (err: unknown) {
      const status = (err as { status?: number; statusCode?: number })?.status ??
        (err as { statusCode?: number })?.statusCode
      if (status === 403) {
        setUnauthorized(true)
      } else {
        setError(err instanceof Error ? err.message : 'Failed to load Business Unit dashboard data')
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadData(dateRange)
  }, [dateRange, loadData])

  useLiveRefresh(
    ['dashboard', 'invoices', 'cash-in', 'sell-in', 'sell-out', 'visits', 'visit-plans', 'targets', 'budgets', 'stock'],
    () => {
      void loadData(dateRange)
    },
  )

  // Build monthly sales trend from real delivered & invoiced items
  const { salesTrendPoints, salesTrendLabels } = useMemo(() => {
    const monthBuckets = new Map<string, number>()

    for (const item of salesReport?.items ?? []) {
      if (!item.dispatch_date) continue
      const key = item.dispatch_date.slice(0, 7)
      monthBuckets.set(key, (monthBuckets.get(key) ?? 0) + Number(item.delivered_value_egp || 0))
    }

    for (const inv of salesReport?.invoiced_items ?? []) {
      if (!inv.issue_date || inv.is_order_linked) continue
      const key = inv.issue_date.slice(0, 7)
      monthBuckets.set(key, (monthBuckets.get(key) ?? 0) + Number(inv.net_amount_egp || 0))
    }

    const sortedKeys = Array.from(monthBuckets.keys()).sort()
    const formatter = new Intl.DateTimeFormat(isAr ? 'ar-EG' : 'en-US', { month: 'short' })
    const labels = sortedKeys.map((ym) => {
      const [y, m] = ym.split('-').map(Number)
      return formatter.format(new Date(y, (m || 1) - 1, 1))
    })
    const points = sortedKeys.map((ym) => Math.round(monthBuckets.get(ym) ?? 0))
    return { salesTrendPoints: points, salesTrendLabels: labels }
  }, [salesReport, isAr])

  // Build unified Team Performance rows (FLMs from targets + Reps from leaderboard & visits)
  const teamRows: TeamPerformanceRow[] = useMemo(() => {
    const rows: TeamPerformanceRow[] = []

    // 1. FLM rows from scoped targets (scope_type === 'flm')
    const flmMap = new Map<string, { target: number; achieved: number; count: number }>()
    for (const item of targetsReport?.items ?? []) {
      if (item.scope_type === 'flm' && item.scope_name) {
        const prev = flmMap.get(item.scope_name) ?? { target: 0, achieved: 0, count: 0 }
        prev.target += Number(item.target_value || 0)
        prev.achieved += Number(item.achieved_value || 0)
        prev.count += 1
        flmMap.set(item.scope_name, prev)
      }
    }
    for (const [name, agg] of flmMap.entries()) {
      rows.push({
        id: `flm:${name}`,
        name,
        roleLabel: 'First-Line Manager',
        roleLabelAr: 'مشرف خط أول',
        kind: 'flm',
        targetValue: agg.target,
        achievedValue: agg.achieved,
        attainmentPct: agg.target > 0 ? Math.round((agg.achieved / agg.target) * 100) : null,
        plannedVisits: null,
        completedVisits: null,
        missedVisits: null,
        visitCompletionPct: null,
        samplesCount: null,
        targetCount: agg.count,
      })
    }

    // 2. Rep rows combining repLeaderboard + visitsReport.by_rep
    const repByNameOrId = new Map<string, TeamPerformanceRow>()
    for (const r of repLeaderboard) {
      const tVal = Number(r.total_target_value || 0)
      const aVal = Number(r.total_achieved_value || 0)
      repByNameOrId.set(r.rep_id, {
        id: r.rep_id,
        name: r.rep_name,
        roleLabel: 'Field Representative',
        roleLabelAr: 'مندوب مبيعات',
        kind: 'rep',
        targetValue: tVal,
        achievedValue: aVal,
        attainmentPct: r.attainment_pct != null ? Math.round(Number(r.attainment_pct)) : null,
        plannedVisits: null,
        completedVisits: null,
        missedVisits: null,
        visitCompletionPct: null,
        samplesCount: null,
        targetCount: r.target_count,
      })
    }

    for (const v of visitsReport?.by_rep ?? []) {
      const existing = repByNameOrId.get(v.rep_id)
      const totalV = v.total_visits ?? 0
      const compV = v.completed_visits ?? 0
      const missedV = v.cancelled_visits ?? 0
      const pct = totalV > 0 ? Math.round((compV / totalV) * 100) : null
      const samples = Number(v.samples_count || 0)

      if (existing) {
        existing.plannedVisits = totalV
        existing.completedVisits = compV
        existing.missedVisits = missedV
        existing.visitCompletionPct = pct
        existing.samplesCount = samples
      } else {
        repByNameOrId.set(v.rep_id, {
          id: v.rep_id,
          name: v.rep_name,
          roleLabel: 'Field Representative',
          roleLabelAr: 'مندوب مبيعات',
          kind: 'rep',
          targetValue: null,
          achievedValue: null,
          attainmentPct: null,
          plannedVisits: totalV,
          completedVisits: compV,
          missedVisits: missedV,
          visitCompletionPct: pct,
          samplesCount: samples,
          targetCount: 0,
        })
      }
    }

    rows.push(...repByNameOrId.values())
    return rows
  }, [targetsReport, repLeaderboard, visitsReport])

  const filteredTeamRows = useMemo(() => {
    const q = teamSearch.trim().toLowerCase()
    return teamRows.filter((row) => {
      if (teamFilter !== 'all' && row.kind !== teamFilter) return false
      if (q && !row.name.toLowerCase().includes(q)) return false
      return true
    })
  }, [teamRows, teamFilter, teamSearch])

  if (loading && !salesReport && !visitsReport) {
    return (
      <div
        className="dashboard-card-section"
        style={{
          background: 'var(--surface, #FFFFFF)',
          borderRadius: '20px',
          border: '1.5px solid var(--border-soft, #E2E8F0)',
          padding: '48px 24px',
          textAlign: 'center',
          color: 'var(--muted-text, #64748B)',
          fontSize: '0.92rem',
          fontWeight: 600,
        }}
      >
        {isAr ? 'جاري تحميل لوحة مدير وحدة الأعمال…' : 'Loading Business Unit dashboard…'}
      </div>
    )
  }

  if (unauthorized) {
    return (
      <div
        className="dashboard-card-section"
        style={{
          background: 'var(--surface, #FFFFFF)',
          borderRadius: '20px',
          border: '1.5px solid var(--border-soft, #E2E8F0)',
          padding: '48px 24px',
          textAlign: 'center',
        }}
      >
        <AlertTriangle style={{ width: '32px', height: '32px', color: '#D97706', margin: '0 auto 10px' }} />
        <p style={{ margin: 0, fontWeight: 600, color: 'var(--heading-text, #0F172A)' }}>
          {isAr ? 'غير مصرح لك بعرض هذه البيانات.' : 'You are not authorized to view this dashboard.'}
        </p>
      </div>
    )
  }

  const totalSales = Number(salesReport?.kpis.total_delivered_amount_egp ?? 0)
  const fulfillmentRate = salesReport?.kpis.fulfillment_rate_pct != null
    ? Math.round(Number(salesReport.kpis.fulfillment_rate_pct))
    : null
  const sellOutNetQty = Number(salesReport?.kpis.sell_out_net_qty ?? 0)
  const sellOutGrossQty = Number(salesReport?.kpis.sell_out_gross_qty ?? 0)
  const totalCashIn = financialReport ? Number(financialReport.kpis.total_collected_egp ?? 0) : null
  const outstandingReceivables = financialReport ? Number(financialReport.kpis.total_remaining_receivable_egp ?? 0) : null
  const collectionRate = financialReport?.kpis.overall_collection_rate_pct != null
    ? Math.round(Number(financialReport.kpis.overall_collection_rate_pct))
    : null

  const attainmentPct = targetsReport?.kpis.overall_attainment_pct != null
    ? Math.round(Number(targetsReport.kpis.overall_attainment_pct))
    : null
  const activeTargetsCount = targetsReport?.kpis.active_targets_count ?? 0
  const achievedTargetsCount = targetsReport?.kpis.achieved_targets_count ?? 0

  const totalVisits = visitsReport?.kpis.total_visits ?? 0
  const completedVisits = visitsReport?.kpis.completed_visits ?? 0
  const scheduledVisits = visitsReport?.kpis.scheduled_visits ?? 0
  const missedVisits = visitsReport?.kpis.cancelled_visits ?? 0
  const visitCompletionPct = visitsReport?.kpis.completion_rate_pct != null
    ? Math.round(Number(visitsReport.kpis.completion_rate_pct))
    : null
  const hcpCoverage = visitsReport?.kpis.hcp_coverage_count ?? 0
  const samplesDistributed = Number(visitsReport?.kpis.total_samples_distributed ?? 0)

  const nearExpiryStock = inventoryReport ? Number(inventoryReport.kpis.near_expiry_stock_base_units ?? 0) : null
  const expiredStock = inventoryReport ? Number(inventoryReport.kpis.expired_stock_base_units ?? 0) : null

  // Action Center items gated strictly by effective permissions
  const actionItems: ActionCenterItem[] = [
    ...(canViewCashIn && outstandingReceivables !== null
      ? [
          {
            id: 'outstanding-receivables',
            title: isAr ? 'مستحقات نقدية بحاجة لمتابعة' : 'Outstanding BU Receivables',
            count: formatCurrencyCompact(outstandingReceivables, 'EGP', lang),
            description: isAr
              ? 'مبالغ فواتير مستحقة التحصيل لدى عملاء الوحدة'
              : 'Customer account balances requiring collection follow-up',
            severity: (outstandingReceivables > 50000 ? 'critical' : 'info') as ActionCenterItem['severity'],
            icon: DollarSign,
            actionLabel: isAr ? 'التحصيلات' : 'View Cash In',
            onClick: () => setActive('Cash In'),
          },
        ]
      : []),
    ...(canViewReports && nearExpiryStock !== null
      ? [
          {
            id: 'expiring-batches-bu',
            title: isAr ? 'تشغيلات تقترب من الصلاحية' : 'BU Stock Near Expiry',
            count: nearExpiryStock.toLocaleString(),
            description: isAr
              ? 'وحدات تقترب من انتهاء الصلاحية تتطلب تنشيطاً تجارياً'
              : 'Base units approaching expiry requiring commercial push',
            severity: (nearExpiryStock > 0 ? 'warning' : 'success') as ActionCenterItem['severity'],
            icon: Package,
            actionLabel: isAr ? 'تقرير الصلاحية' : 'Expiry Report',
            onClick: () =>
              onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'stock-expiry' }) : setActive('Reports'),
          },
        ]
      : []),
    ...(canViewVisits && missedVisits > 0
      ? [
          {
            id: 'missed-visits-bu',
            title: isAr ? 'زيارات ملغاة أو فائتة' : 'Missed / Cancelled Visits',
            count: missedVisits,
            description: isAr
              ? 'زيارات لم تكتمل خلال الفترة المحددة وتحتاج لمتابعة'
              : 'Scheduled field calls not completed in the selected period',
            severity: 'warning' as ActionCenterItem['severity'],
            icon: CalendarCheck,
            actionLabel: isAr ? 'عرض الزيارات' : 'Review Visits',
            onClick: () => setActive('Visits'),
          },
        ]
      : []),
  ]

  const topProduct = (salesReport?.by_product ?? [])[0] ?? null
  const topRep = repLeaderboard[0] ?? null
  const dimensions = targetsReport?.by_dimension ?? []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* ── Section 1: Dashboard Header ──────────────────────────────── */}
      <DashboardHeader
        badgeLabel={isAr ? 'لوحة مدير وحدة الأعمال' : 'BUM Workspace'}
        badgeIcon={Building2}
        badgeTone="blue"
        contextLabel={
          user?.region
            ? `${isAr ? 'إقليم' : 'Region'}: ${user.region}`
            : isAr
            ? 'إدارة الفريق الميداني'
            : 'Field Team Management'
        }
        welcomeName={user?.name || (isAr ? 'مدير وحدة الأعمال' : 'Business Unit Manager')}
        description={
          isAr
            ? 'متابعة أداء المبيعات (Sell-in) وتحقيق الأهداف والتحصيل النقدي وأداء المشرفين والمناديب ضمن نطاقك'
            : 'Monitor sell-in velocity, target attainment, cash collection, and FLM/Rep field execution in your hierarchy.'
        }
        dateRange={dateRange}
        onDateRangeChange={(r) => setDateRange(r as 'month' | 'quarter' | 'year')}
        lang={lang}
        actions={
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <Button
              variant="secondary"
              onClick={() => void loadData(dateRange)}
              style={{ fontSize: '0.84rem', fontWeight: 600, borderRadius: '12px' }}
              title={isAr ? 'تحديث البيانات' : 'Refresh data'}
            >
              <RotateCcw style={{ width: '14px', height: '14px', marginInlineEnd: '6px' }} />
              {isAr ? 'تحديث' : 'Refresh'}
            </Button>
            {canViewReports && (
              <Button
                variant="secondary"
                onClick={() =>
                  onNavigateWithFilter
                    ? onNavigateWithFilter('Reports', { filter: 'sales-performance' })
                    : setActive('Reports')
                }
                style={{ fontSize: '0.84rem', fontWeight: 600, borderRadius: '12px' }}
              >
                {isAr ? 'التقارير' : 'Reports'}
              </Button>
            )}
            {canViewTargets && (
              <Button
                variant="primary"
                onClick={() => setActive('Targets')}
                style={{ fontSize: '0.84rem', fontWeight: 600, borderRadius: '12px' }}
              >
                {isAr ? 'الأهداف' : 'Targets'}
              </Button>
            )}
          </div>
        }
      />

      {error && (
        <div
          style={{
            padding: '14px 18px',
            borderRadius: '12px',
            background: '#FEF2F2',
            border: '1px solid #FECACA',
            color: '#B91C1C',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle style={{ width: '18px', height: '18px' }} />
            <span style={{ fontSize: '0.86rem', fontWeight: 600 }}>{error}</span>
          </div>
          <Button
            variant="secondary"
            onClick={() => void loadData(dateRange)}
            style={{ fontSize: '0.78rem', padding: '4px 10px' }}
          >
            <RotateCcw style={{ width: '12px', height: '12px', marginInlineEnd: '4px' }} />
            {isAr ? 'إعادة المحاولة' : 'Retry'}
          </Button>
        </div>
      )}

      {/* ── Section A: Business Unit Overview (5-Card KPI Grid) ──────── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <MetricCard
          title={isAr ? 'إجمالي المبيعات (Sell-In)' : 'Total Sell-In'}
          value={salesReport ? formatCurrencyCompact(totalSales, 'EGP', lang) : '—'}
          subtext={
            fulfillmentRate != null
              ? isAr
                ? `معدل التسليم ${fulfillmentRate}%`
                : `Fulfillment rate ${fulfillmentRate}%`
              : isAr
              ? 'إجمالي قيمة المبيعات المسلمة'
              : 'Delivered sell-in value'
          }
          variant="blue"
          icon={TrendingUp}
          sparkline={
            salesTrendPoints.length > 1 && salesTrendPoints.some((v) => v > 0)
              ? salesTrendPoints
              : undefined
          }
          onClick={
            canViewReports
              ? () =>
                  onNavigateWithFilter
                    ? onNavigateWithFilter('Reports', { filter: 'sales-distribution' })
                    : setActive('Reports')
              : undefined
          }
        />

        <MetricCard
          title={isAr ? 'المبيعات الميدانية (Sell-Out)' : 'Sell-Out Volume'}
          value={salesReport ? `${sellOutNetQty.toLocaleString()} ${isAr ? 'وحدة' : 'units'}` : '—'}
          subtext={
            isAr
              ? `الإجمالي: ${sellOutGrossQty.toLocaleString()} وحدة (صافي المرتجعات)`
              : `Gross: ${sellOutGrossQty.toLocaleString()} units (net of returns)`
          }
          variant="purple"
          icon={Package}
          onClick={canViewSellOut ? () => setActive('Sell-out') : undefined}
        />

        <MetricCard
          title={isAr ? 'التحصيلات النقدية' : 'Cash Collected'}
          value={totalCashIn !== null ? formatCurrencyCompact(totalCashIn, 'EGP', lang) : '—'}
          subtext={
            outstandingReceivables !== null
              ? isAr
                ? `المستحقات: ${formatCurrencyCompact(outstandingReceivables, 'EGP', lang)}`
                : `Outstanding: ${formatCurrencyCompact(outstandingReceivables, 'EGP', lang)}`
              : isAr
              ? 'بيانات التحصيل غير متاحة'
              : 'Financial data unavailable'
          }
          trend={collectionRate !== null ? `${collectionRate}%` : undefined}
          isPositive={(collectionRate ?? 0) >= 60}
          variant="green"
          icon={DollarSign}
          onClick={canViewCashIn ? () => setActive('Cash In') : undefined}
        />

        <MetricCard
          title={isAr ? 'إتمام الزيارات' : 'Visit Completion'}
          value={visitCompletionPct !== null ? `${visitCompletionPct}%` : '—'}
          subtext={
            isAr
              ? `${completedVisits} / ${totalVisits} زيارة · ${hcpCoverage} طبيب`
              : `${completedVisits} / ${totalVisits} calls · ${hcpCoverage} HCPs`
          }
          variant="teal"
          icon={CalendarCheck}
          onClick={canViewVisits ? () => setActive('Visits') : undefined}
        />

        <DarkHeroCard
          badge={isAr ? 'نسبة الهدف' : 'Target Attainment'}
          title={isAr ? 'تحقيق أهداف الوحدة' : 'BU Target Attainment'}
          amount={
            attainmentPct != null
              ? `${attainmentPct}%`
              : isAr
              ? 'لا يوجد هدف'
              : 'No target set'
          }
          subtitle={
            isAr
              ? `${achievedTargetsCount} من ${activeTargetsCount} هدف نشط محقق`
              : `${achievedTargetsCount} of ${activeTargetsCount} active targets achieved`
          }
          progressPct={attainmentPct ?? 0}
          footerLeft={isAr ? 'حالة الأداء' : 'BU Pace'}
          footerRight={
            attainmentPct == null
              ? isAr
                ? 'غير محدد'
                : 'Unconfigured'
              : attainmentPct >= 100
              ? isAr
                ? 'متجاوز للمستهدف'
                : 'Exceeding Quota'
              : attainmentPct >= 75
              ? isAr
                ? 'على المسار'
                : 'On Track'
              : isAr
              ? 'يحتاج متابعة'
              : 'Needs Focus'
          }
          onClick={canViewTargets ? () => setActive('Targets') : undefined}
        />
      </div>

      {/* ── Section A2: Connected Target & Budget Overview ─────────── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))',
          gap: '16px',
        }}
      >
        <div
          className="panel"
          style={{ padding: '20px', borderRadius: '18px', display: 'flex', flexDirection: 'column', gap: '12px' }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Target size={18} style={{ color: '#2563eb' }} />
              <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 800, color: 'var(--heading-text)' }}>
                {isAr ? 'ملخص المستهدفات (Target)' : 'Assigned Target Overview'}
              </h3>
            </div>
            {canViewTargets && (
              <Button variant="secondary" onClick={() => setActive('Targets')} style={{ fontSize: '12px', padding: '4px 10px' }}>
                {isAr ? 'إدارة المستهدفات' : 'Manage Targets'}
              </Button>
            )}
          </div>
          {bumTargets.length === 0 ? (
            <div style={{ fontSize: '0.86rem', color: 'var(--muted-text)' }}>
              {isAr ? 'لم يتم تعيين مستهدف مباشر بعد.' : 'Not assigned — no active BUM target assigned yet.'}
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '10px' }}>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'المستهدف المعين' : 'Assigned Target'}</div>
                <strong style={{ fontSize: '14px' }}>
                  {formatCurrencyCompact(bumTargets.reduce((s, t) => s + Number(t.target_value || 0), 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'تحقيق الفريق' : 'Team Achievement'}</div>
                <strong style={{ fontSize: '14px', color: '#2563eb' }}>
                  {attainmentPct != null ? `${attainmentPct}%` : '—'}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'الموزع للفريق' : 'Distributed'}</div>
                <strong style={{ fontSize: '14px' }}>
                  {formatCurrencyCompact(bumTargets.reduce((s, t) => s + Number(t.allocated_amount || 0), 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'غير موزع' : 'Unallocated'}</div>
                <strong style={{ fontSize: '14px', color: '#059669' }}>
                  {formatCurrencyCompact(bumTargets.reduce((s, t) => s + Number(t.unallocated_amount ?? t.target_value ?? 0), 0), 'EGP', lang)}
                </strong>
              </div>
            </div>
          )}
        </div>

        <div
          className="panel"
          style={{ padding: '20px', borderRadius: '18px', display: 'flex', flexDirection: 'column', gap: '12px' }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Wallet size={18} style={{ color: '#059669' }} />
              <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 800, color: 'var(--heading-text)' }}>
                {isAr ? 'ملخص الميزانية (Budget)' : 'Assigned Budget Overview'}
              </h3>
            </div>
            {canAccessPage('Budgets', effectiveRole, user) && (
              <Button variant="secondary" onClick={() => setActive('Budgets')} style={{ fontSize: '12px', padding: '4px 10px' }}>
                {isAr ? 'إدارة الميزانية' : 'Manage Budgets'}
              </Button>
            )}
          </div>
          {!budgetOverview || budgetOverview.budgets.length === 0 ? (
            <div style={{ fontSize: '0.86rem', color: 'var(--muted-text)' }}>
              {isAr ? 'لم يتم تعيين ميزانية بعد.' : 'Not assigned — no budget assigned yet.'}
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '10px' }}>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'الميزانية المعينة' : 'Assigned'}</div>
                <strong style={{ fontSize: '13.5px' }}>
                  {formatCurrencyCompact(Number(budgetOverview.total_assigned || 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'الموزع' : 'Distributed'}</div>
                <strong style={{ fontSize: '13.5px' }}>
                  {formatCurrencyCompact(Number(budgetOverview.total_allocated_to_team || 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'غير موزع' : 'Unallocated'}</div>
                <strong style={{ fontSize: '13.5px', color: '#059669' }}>
                  {formatCurrencyCompact(Number(budgetOverview.unallocated_amount || 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'مصروفات الفريق' : 'Team Expenses'}</div>
                <strong style={{ fontSize: '13.5px', color: '#e11d48' }}>
                  {formatCurrencyCompact(Number(budgetOverview.total_spent || 0), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ padding: '10px', borderRadius: '10px', background: 'var(--surface-raised, #f8fafc)', gridColumn: 'span 2' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'الرصيد المتاح المتبقي' : 'Remaining Available Budget'}</div>
                <strong style={{ fontSize: '13.5px', color: '#059669' }}>
                  {formatCurrencyCompact(Number(budgetOverview.total_remaining || 0), 'EGP', lang)}
                </strong>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ── Section B: Sales & Target Performance ────────────────────── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '20px',
          alignItems: 'stretch',
        }}
      >
        <div style={{ flex: '2 1 500px' }}>
          <AreaTrendChartCard
            title={isAr ? 'اتجاهات المبيعات الشهرية لوحدة الأعمال' : 'Monthly Sales & Revenue Trajectory'}
            subtitle={
              isAr
                ? 'مسار المبيعات المحققة (التسليمات والفواتير المستقلة) خلال الفترة'
                : 'Realized delivered sell-in and standalone invoiced value across the period'
            }
            totalText={salesReport ? formatCurrencyCompact(totalSales, 'EGP', lang) : '—'}
            growthBadge={
              fulfillmentRate != null
                ? `${fulfillmentRate}% ${isAr ? 'تسليم' : 'fulfilled'}`
                : undefined
            }
            dataPoints={salesTrendPoints}
            labels={salesTrendLabels}
            strokeColor="#2563EB"
            gradientId="bumSalesAreaGrad"
            onClick={
              canViewReports
                ? () =>
                    onNavigateWithFilter
                      ? onNavigateWithFilter('Reports', { filter: 'sales-performance' })
                      : setActive('Reports')
                : undefined
            }
          />
        </div>

        {/* Target vs Actual Breakdown by Dimension */}
        <div
          className="dashboard-card-section"
          style={{
            background: 'var(--surface, #FFFFFF)',
            borderRadius: '20px',
            border: '1.5px solid var(--border-soft, #E2E8F0)',
            padding: '24px',
            boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '14px', gap: '8px' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Target style={{ width: '18px', height: '18px', color: 'var(--ocean, #2563EB)' }} />
                  <h3 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                    {isAr ? 'الأداء مقابل الأهداف' : 'Actual vs Target Breakdown'}
                  </h3>
                </div>
                <p style={{ margin: '3px 0 0 0', fontSize: '0.8rem', color: 'var(--muted-text, #64748B)' }}>
                  {isAr ? 'نسبة التحقيق حسب نوع الهدف' : 'Attainment across configured target dimensions'}
                </p>
              </div>
              <span
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  background: 'var(--ocean-bg, rgba(59, 130, 246, 0.12))',
                  color: 'var(--link-text, #1D4ED8)',
                  fontSize: '0.74rem',
                  fontWeight: 700,
                }}
              >
                {activeTargetsCount} {isAr ? 'أهداف' : 'Active'}
              </span>
            </div>

            {dimensions.length === 0 ? (
              <div
                style={{
                  padding: '28px 16px',
                  textAlign: 'center',
                  color: 'var(--muted-text, #64748B)',
                  fontSize: '0.85rem',
                }}
              >
                <Clock style={{ width: '26px', height: '26px', color: '#94A3B8', margin: '0 auto 8px' }} />
                <div style={{ fontWeight: 600, color: 'var(--text-secondary, #334155)' }}>
                  {isAr ? 'لا توجد أهداف نشطة في هذه الفترة' : 'No active targets configured for this period'}
                </div>
                <div style={{ fontSize: '0.76rem', color: '#94A3B8', marginTop: '4px' }}>
                  {isAr
                    ? 'ستظهر نسب التحقيق هنا بمجرد إسناد أهداف لفريق الوحدة'
                    : 'Attainment bars will appear once targets are assigned to your unit'}
                </div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {dimensions.map((dim) => {
                  const pct = dim.attainment_pct != null ? Math.round(Number(dim.attainment_pct)) : null
                  const barColor = pct == null ? '#94A3B8' : pct >= 100 ? '#10B981' : pct >= 70 ? '#2563EB' : '#F59E0B'
                  return (
                    <div key={dim.target_type} style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', fontWeight: 600 }}>
                        <span style={{ color: 'var(--text-secondary, #334155)' }}>
                          {formatTargetTypeLabel(dim.target_type, isAr)} ({dim.target_count})
                        </span>
                        <span style={{ color: 'var(--heading-text, #0F172A)', fontWeight: 700 }}>
                          {pct != null ? `${pct}%` : '—'}
                        </span>
                      </div>
                      <div style={{ width: '100%', height: '7px', background: 'var(--border-subtle, #F1F5F9)', borderRadius: '4px', overflow: 'hidden' }}>
                        <div
                          style={{
                            width: `${Math.min(100, pct ?? 0)}%`,
                            height: '100%',
                            background: barColor,
                            borderRadius: '4px',
                            transition: 'width 0.4s ease',
                          }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          {canViewTargets && (
            <div style={{ marginTop: '16px', paddingTop: '12px', borderTop: '1px solid var(--border-subtle, #F1F5F9)', textAlign: isAr ? 'left' : 'right' }}>
              <button
                type="button"
                onClick={() => setActive('Targets')}
                style={{
                  background: 'none',
                  border: 'none',
                  color: '#2563EB',
                  fontSize: '0.8rem',
                  fontWeight: 700,
                  cursor: 'pointer',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '4px',
                }}
              >
                <span>{isAr ? 'إدارة ومتابعة الأهداف' : 'View All Targets'}</span>
                <ArrowRight style={{ width: '14px', height: '14px', transform: isAr ? 'scaleX(-1)' : 'none' }} />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* ── Section C: Team Performance (FLMs & Reps with Drill-down) ─── */}
      <div
        className="dashboard-card-section"
        style={{
          background: 'var(--surface, #FFFFFF)',
          borderRadius: '20px',
          border: '1.5px solid var(--border-soft, #E2E8F0)',
          padding: '24px',
          boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Users style={{ width: '18px', height: '18px', color: 'var(--ocean, #2563EB)' }} />
              <h3 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                {isAr ? 'أداء فريق وحدة الأعمال (المشرفون والمناديب)' : 'Team Performance — FLMs & Field Representatives'}
              </h3>
            </div>
            <p style={{ margin: '3px 0 0 0', fontSize: '0.8rem', color: 'var(--muted-text, #64748B)' }}>
              {isAr
                ? 'مقارنة تحقيق المبيعات والأهداف وإتمام الزيارات مع إمكانية استعراض التفاصيل'
                : 'Sales achievement, target attainment, and visit completion across your subordinate hierarchy'}
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', gap: '4px', background: 'var(--surface-raised, #F1F5F9)', padding: '3px', borderRadius: '10px' }}>
              {(['all', 'flm', 'rep'] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setTeamFilter(tab)}
                  style={{
                    border: 'none',
                    borderRadius: '8px',
                    padding: '5px 12px',
                    fontSize: '0.78rem',
                    fontWeight: 700,
                    cursor: 'pointer',
                    background: teamFilter === tab ? 'var(--surface, #FFFFFF)' : 'transparent',
                    color: teamFilter === tab ? 'var(--heading-text, #0F172A)' : 'var(--muted-text, #64748B)',
                    boxShadow: teamFilter === tab ? '0 1px 3px rgba(0,0,0,0.08)' : 'none',
                  }}
                >
                  {tab === 'all'
                    ? isAr ? 'الكل' : 'All'
                    : tab === 'flm'
                    ? isAr ? 'المشرفون' : 'FLMs'
                    : isAr ? 'المناديب' : 'Reps'}
                </button>
              ))}
            </div>

            <div style={{ position: 'relative' }}>
              <Search
                style={{
                  width: '14px',
                  height: '14px',
                  position: 'absolute',
                  insetInlineStart: '10px',
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: 'var(--muted-text, #94A3B8)',
                }}
              />
              <input
                type="text"
                value={teamSearch}
                onChange={(e) => setTeamSearch(e.target.value)}
                placeholder={isAr ? 'بحث بالاسم…' : 'Search member…'}
                style={{
                  paddingInlineStart: '30px',
                  paddingInlineEnd: '10px',
                  paddingTop: '6px',
                  paddingBottom: '6px',
                  borderRadius: '10px',
                  border: '1px solid var(--border-soft, #E2E8F0)',
                  fontSize: '0.8rem',
                  background: 'var(--surface-raised, #F8FAFC)',
                  color: 'var(--heading-text, #0F172A)',
                }}
              />
            </div>
          </div>
        </div>

        {filteredTeamRows.length === 0 ? (
          <div style={{ padding: '28px 16px', textAlign: 'center', color: 'var(--muted-text, #64748B)', fontSize: '0.86rem' }}>
            {isAr
              ? 'لا توجد بيانات أداء متاحة لأعضاء الفريق في هذه الفترة.'
              : 'No FLM or Representative performance records found for this filter and period.'}
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
              <thead>
                <tr style={{ borderBottom: '1.5px solid var(--border-soft, #E2E8F0)', textAlign: isAr ? 'right' : 'left', color: 'var(--muted-text, #64748B)', fontSize: '0.75rem', textTransform: 'uppercase' }}>
                  <th style={{ padding: '10px 12px' }}>{isAr ? 'العضو / الدور' : 'Member & Role'}</th>
                  <th style={{ padding: '10px 12px' }}>{isAr ? 'المستهدف' : 'Target'}</th>
                  <th style={{ padding: '10px 12px' }}>{isAr ? 'المحقق' : 'Achieved'}</th>
                  <th style={{ padding: '10px 12px' }}>{isAr ? 'تحقيق الهدف' : 'Attainment'}</th>
                  <th style={{ padding: '10px 12px' }}>{isAr ? 'إتمام الزيارات' : 'Visit Completion'}</th>
                  <th style={{ padding: '10px 12px', textAlign: 'center' }}>{isAr ? 'تفاصيل' : 'Drill-down'}</th>
                </tr>
              </thead>
              <tbody>
                {filteredTeamRows.map((row) => {
                  const isExpanded = expandedMemberId === row.id
                  const badgeColor =
                    row.attainmentPct == null
                      ? '#64748B'
                      : row.attainmentPct >= 100
                      ? '#059669'
                      : row.attainmentPct >= 75
                      ? '#2563EB'
                      : '#D97706'
                  return (
                    <Fragment key={row.id}>
                      <tr
                        style={{
                          borderBottom: '1px solid var(--border-subtle, #F1F5F9)',
                          cursor: 'pointer',
                        }}
                        onClick={() => setExpandedMemberId(isExpanded ? null : row.id)}
                      >
                        <td style={{ padding: '12px' }}>
                          <div style={{ fontWeight: 700, color: 'var(--heading-text, #0F172A)' }}>{row.name}</div>
                          <div style={{ fontSize: '0.74rem', color: 'var(--muted-text, #64748B)' }}>
                            {isAr ? row.roleLabelAr : row.roleLabel}
                          </div>
                        </td>
                        <td style={{ padding: '12px', fontWeight: 600 }}>
                          {row.targetValue != null ? formatCurrencyCompact(row.targetValue, 'EGP', lang) : '—'}
                        </td>
                        <td style={{ padding: '12px', fontWeight: 700, color: 'var(--heading-text, #0F172A)' }}>
                          {row.achievedValue != null ? formatCurrencyCompact(row.achievedValue, 'EGP', lang) : '—'}
                        </td>
                        <td style={{ padding: '12px' }}>
                          {row.attainmentPct != null ? (
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                              <div style={{ width: '64px', height: '6px', borderRadius: '4px', background: 'var(--border-subtle, #E2E8F0)', overflow: 'hidden' }}>
                                <div style={{ width: `${Math.min(100, row.attainmentPct)}%`, height: '100%', background: badgeColor }} />
                              </div>
                              <span style={{ fontWeight: 800, color: badgeColor }}>{row.attainmentPct}%</span>
                            </div>
                          ) : (
                            <span style={{ color: 'var(--muted-text, #94A3B8)' }}>—</span>
                          )}
                        </td>
                        <td style={{ padding: '12px' }}>
                          {row.visitCompletionPct != null ? (
                            <span>
                              <strong>{row.visitCompletionPct}%</strong>{' '}
                              <span style={{ fontSize: '0.75rem', color: 'var(--muted-text, #64748B)' }}>
                                ({row.completedVisits}/{row.plannedVisits})
                              </span>
                            </span>
                          ) : (
                            <span style={{ color: 'var(--muted-text, #94A3B8)' }}>—</span>
                          )}
                        </td>
                        <td style={{ padding: '12px', textAlign: 'center' }}>
                          {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                        </td>
                      </tr>
                      {isExpanded && (
                        <tr key={`${row.id}-detail`} style={{ background: 'var(--surface-raised, #F8FAFC)' }}>
                          <td colSpan={6} style={{ padding: '14px 16px' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', fontSize: '0.8rem' }}>
                              <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap' }}>
                                <span>
                                  {isAr ? 'عدد الأهداف' : 'Targets'}: <strong>{row.targetCount}</strong>
                                </span>
                                {row.plannedVisits != null && (
                                  <>
                                    <span>
                                      {isAr ? 'الزيارات المخططة' : 'Planned'}: <strong>{row.plannedVisits}</strong>
                                    </span>
                                    <span>
                                      {isAr ? 'المكتملة' : 'Completed'}: <strong>{row.completedVisits}</strong>
                                    </span>
                                    <span>
                                      {isAr ? 'الفائتة/الملغاة' : 'Missed'}: <strong>{row.missedVisits}</strong>
                                    </span>
                                    <span>
                                      {isAr ? 'العينات الموزعة' : 'Samples'}: <strong>{row.samplesCount ?? 0}</strong>
                                    </span>
                                  </>
                                )}
                              </div>
                              <div style={{ display: 'flex', gap: '8px' }}>
                                {canViewVisits && row.kind === 'rep' && (
                                  <Button
                                    variant="secondary"
                                    onClick={() =>
                                      onNavigateWithFilter
                                        ? onNavigateWithFilter('Visits', { filter: row.name })
                                        : setActive('Visits')
                                    }
                                    style={{ fontSize: '0.76rem', padding: '4px 10px' }}
                                  >
                                    {isAr ? 'سجل الزيارات' : 'View Visits'}
                                  </Button>
                                )}
                                {canViewTargets && (
                                  <Button
                                    variant="secondary"
                                    onClick={() => setActive('Targets')}
                                    style={{ fontSize: '0.76rem', padding: '4px 10px' }}
                                  >
                                    {isAr ? 'تفاصيل الأهداف' : 'View Targets'}
                                  </Button>
                                )}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* ── Section D & F: Visit Performance + Business Insights ───────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px' }}>
        <DonutGaugeCard
          title={isAr ? 'ملخص أداء الزيارات الميدانية' : 'Visit Performance Summary'}
          subtitle={
            isAr
              ? 'مقارنة الزيارات المخططة والمكتملة والفائتة على مستوى الوحدة'
              : 'Planned, completed, and missed field calls across the Business Unit'
          }
          percent={visitCompletionPct ?? 0}
          primaryLabel={isAr ? 'نسبة الإتمام' : 'Completion'}
          accentColor="#0D9488"
          segments={[
            { label: isAr ? 'المكتملة' : 'Completed', value: completedVisits, color: '#10B981' },
            { label: isAr ? 'المجدولة' : 'Scheduled', value: scheduledVisits, color: '#3B82F6' },
            { label: isAr ? 'الفائتة/الملغاة' : 'Missed', value: missedVisits, color: '#F59E0B' },
          ]}
          secondaryLabel={
            isAr
              ? `تغطية الأطباء: ${hcpCoverage} طبيب · العينات الموزعة: ${samplesDistributed.toLocaleString()}`
              : `HCP Coverage: ${hcpCoverage} doctors · Samples Distributed: ${samplesDistributed.toLocaleString()}`
          }
        />

        {/* Section F: Business Insights */}
        <div
          className="dashboard-card-section"
          style={{
            background: 'var(--surface, #FFFFFF)',
            borderRadius: '20px',
            border: '1.5px solid var(--border-soft, #E2E8F0)',
            padding: '24px',
            boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Sparkles style={{ width: '18px', height: '18px', color: 'var(--amber-text, #D97706)' }} />
            <h4 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
              {isAr ? 'رؤى ومؤشرات الأعمال' : 'Business Insights'}
            </h4>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {topProduct && (
              <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #F8FAFC)', border: '1px solid var(--border-soft, #E2E8F0)' }}>
                <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--muted-text, #64748B)' }}>
                  {isAr ? 'الصنف الأعلى مبيعاً' : 'Top Performing Product'}
                </div>
                <div style={{ fontSize: '0.92rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)', marginTop: '2px' }}>
                  {topProduct.product_name} — {formatCurrencyCompact(Number(topProduct.delivered_value_egp || 0), 'EGP', lang)}
                </div>
              </div>
            )}

            {topRep && (
              <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #F8FAFC)', border: '1px solid var(--border-soft, #E2E8F0)' }}>
                <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--muted-text, #64748B)' }}>
                  {isAr ? 'أعلى مندوب تحقيقاً للأهداف' : 'Leading Field Representative'}
                </div>
                <div style={{ fontSize: '0.92rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)', marginTop: '2px' }}>
                  {topRep.rep_name} — {topRep.attainment_pct != null ? `${Math.round(Number(topRep.attainment_pct))}%` : '—'}
                </div>
              </div>
            )}

            {financialReport && (
              <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #F8FAFC)', border: '1px solid var(--border-soft, #E2E8F0)' }}>
                <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--muted-text, #64748B)' }}>
                  {isAr ? 'معدل التحصيل وأعمار الديون' : 'Collection Efficiency & AR Aging'}
                </div>
                <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--heading-text, #0F172A)', marginTop: '2px' }}>
                  {collectionRate !== null ? `${collectionRate}%` : '—'}{' '}
                  <span style={{ fontWeight: 500, color: 'var(--muted-text, #64748B)', fontSize: '0.8rem' }}>
                    ({isAr ? 'متأخرات +90 يوم' : '90+ days'}: {formatCurrencyCompact(Number(financialReport.aging.bucket_90_plus || 0), 'EGP', lang)})
                  </span>
                </div>
              </div>
            )}

            {inventoryReport && (expiredStock !== null || nearExpiryStock !== null) && (
              <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #F8FAFC)', border: '1px solid var(--border-soft, #E2E8F0)' }}>
                <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--muted-text, #64748B)' }}>
                  {isAr ? 'مؤشر صلاحية المخزون' : 'Inventory Shelf-Life Health'}
                </div>
                <div style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--heading-text, #0F172A)', marginTop: '2px' }}>
                  {isAr
                    ? `قريب الانتهاء: ${(nearExpiryStock ?? 0).toLocaleString()} · منتهي: ${(expiredStock ?? 0).toLocaleString()}`
                    : `Near Expiry: ${(nearExpiryStock ?? 0).toLocaleString()} · Expired: ${(expiredStock ?? 0).toLocaleString()}`}
                </div>
              </div>
            )}

            {!topProduct && !topRep && !financialReport && !inventoryReport && (
              <div style={{ padding: '24px 12px', textAlign: 'center', color: 'var(--muted-text, #64748B)', fontSize: '0.85rem' }}>
                {isAr
                  ? 'لا توجد مؤشرات إضافية متاحة للفترة المحددة.'
                  : 'No additional business insights available for the selected period.'}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ── Section D2: Regional Product Commercial Performance Matrix ── */}
      {bumProductMatrix.length > 0 && (
        <ProductCommercialPerformanceMatrix
          products={bumProductMatrix}
          lang={lang}
          onNavigateReports={canViewReports ? () => setActive('Reports') : undefined}
        />
      )}

      {/* ── Section E: Action Center ─────────────────────────────────── */}
      <ActionCenter items={actionItems} lang={lang} />
    </div>
  )
}
