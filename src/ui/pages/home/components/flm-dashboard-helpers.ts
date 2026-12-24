import type {
  SalesDistributionReport,
  VisitsMedicalReport,
  TargetsPerformanceReport,
} from '@/lib/reports/reports-service'
import type { RepLeaderboardEntry } from '@/lib/targets/targets-service'
import type { VisitRecord } from '@/lib/visits/visit-service'
import type { DailyReportItem } from '@/lib/daily-reports/daily-reports-service'
import type { ActivityFeedItem } from './DashboardShared'

export type FlmDateRange = 'month' | 'quarter' | 'year'

export interface FlmPeriodDates {
  start_date: string
  end_date: string
  prev_start_date: string
  prev_end_date: string
  today: string
}

export function formatCairoDate(d: Date): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(d)
}

export function getFlmPeriodDates(range: FlmDateRange, now: Date = new Date()): FlmPeriodDates {
  const today = formatCairoDate(now)
  let start: Date
  let prevStart: Date
  let prevEnd: Date

  if (range === 'year') {
    start = new Date(now.getFullYear(), 0, 1)
    prevStart = new Date(now.getFullYear() - 1, 0, 1)
    prevEnd = new Date(now.getFullYear() - 1, 11, 31)
  } else if (range === 'quarter') {
    const qMonth = Math.floor(now.getMonth() / 3) * 3
    start = new Date(now.getFullYear(), qMonth, 1)
    prevStart = new Date(now.getFullYear(), qMonth - 3, 1)
    prevEnd = new Date(now.getFullYear(), qMonth, 0)
  } else {
    start = new Date(now.getFullYear(), now.getMonth(), 1)
    prevStart = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    prevEnd = new Date(now.getFullYear(), now.getMonth(), 0)
  }

  return {
    start_date: formatCairoDate(start),
    end_date: today,
    prev_start_date: formatCairoDate(prevStart),
    prev_end_date: formatCairoDate(prevEnd),
    today,
  }
}

export interface FlmKpis {
  teamDeliveredSales: number
  prevDeliveredSales: number
  salesGrowthPct: number | null
  teamTarget: number
  targetAchievementPct: number | null
  todaysPlannedVisits: number
  todaysCompletedVisits: number
  completedVisits: number
  totalEligibleVisits: number
  visitCompletionRate: number
}

export function computeFlmKpis(params: {
  salesReport: SalesDistributionReport | null
  prevSalesReport: SalesDistributionReport | null
  targetsReport: TargetsPerformanceReport | null
  visitsReport: VisitsMedicalReport | null
  todayVisits: VisitRecord[]
}): FlmKpis {
  const { salesReport, prevSalesReport, targetsReport, visitsReport, todayVisits } = params

  // Eligible issued invoices total (net of credits)
  const teamDeliveredSales = Number(salesReport?.invoiced_total_egp ?? 0)
  const prevDeliveredSales = Number(prevSalesReport?.invoiced_total_egp ?? 0)

  let salesGrowthPct: number | null = null
  if (prevDeliveredSales > 0) {
    salesGrowthPct = Math.round(((teamDeliveredSales - prevDeliveredSales) / prevDeliveredSales) * 1000) / 10
  } else if (teamDeliveredSales === 0) {
    salesGrowthPct = 0
  }

  // Team sales_value / overall target sum without double counting child allocations
  const targetItems = targetsReport?.items ?? []
  const salesTargets = targetItems.filter((t) => t.target_type === 'sales_value')
  const relevantTargets = salesTargets.length > 0 ? salesTargets : targetItems
  const teamTarget = relevantTargets.reduce((sum, t) => sum + Number(t.target_value || 0), 0)

  const targetAchievementPct =
    targetsReport?.kpis.overall_attainment_pct != null
      ? Math.round(Number(targetsReport.kpis.overall_attainment_pct) * 10) / 10
      : null

  // Today's planned visits (exclude cancelled and rescheduled)
  const eligibleToday = todayVisits.filter((v) => v.status !== 'cancelled' && v.status !== 'rescheduled')
  const todaysPlannedVisits = eligibleToday.length
  const todaysCompletedVisits = eligibleToday.filter((v) => v.status === 'completed').length

  const completedVisits = visitsReport?.kpis.completed_visits ?? 0
  const cancelledVisits = visitsReport?.kpis.cancelled_visits ?? 0
  const totalVisitsRaw = visitsReport?.kpis.total_visits ?? 0
  const totalEligibleVisits = Math.max(0, totalVisitsRaw - cancelledVisits)
  const visitCompletionRate =
    visitsReport?.kpis.completion_rate_pct != null
      ? Math.round(Number(visitsReport.kpis.completion_rate_pct) * 10) / 10
      : totalEligibleVisits > 0
        ? Math.round((completedVisits / totalEligibleVisits) * 1000) / 10
        : 0

  return {
    teamDeliveredSales,
    prevDeliveredSales,
    salesGrowthPct,
    teamTarget,
    targetAchievementPct,
    todaysPlannedVisits,
    todaysCompletedVisits,
    completedVisits,
    totalEligibleVisits,
    visitCompletionRate,
  }
}

export interface FlmRepPerformanceRow {
  repId: string
  repName: string
  deliveredSales: number
  assignedTarget: number | null
  achievementPct: number | null
  plannedVisits: number
  completedVisits: number
  visitCompletionRate: number
  status: 'on_track' | 'needs_attention' | 'at_risk' | 'no_target'
}

export function buildAssignedRepsPerformance(params: {
  visitsReport: VisitsMedicalReport | null
  salesReport: SalesDistributionReport | null
  leaderboard: RepLeaderboardEntry[]
}): FlmRepPerformanceRow[] {
  const { visitsReport, salesReport, leaderboard } = params

  const salesByRep = new Map<string, number>()
  const seenInvoicesByRep = new Map<string, Set<string>>()
  for (const inv of salesReport?.invoiced_items ?? []) {
    if (!inv.rep_id) continue
    let seen = seenInvoicesByRep.get(inv.rep_id)
    if (!seen) {
      seen = new Set<string>()
      seenInvoicesByRep.set(inv.rep_id, seen)
    }
    salesByRep.set(inv.rep_id, (salesByRep.get(inv.rep_id) ?? 0) + Number(inv.net_amount_egp || 0))
  }

  const lbByRep = new Map<string, RepLeaderboardEntry>()
  for (const entry of leaderboard) {
    lbByRep.set(entry.rep_id, entry)
  }

  const visitsByRep = new Map<string, { name: string; planned: number; completed: number }>()
  for (const v of visitsReport?.by_rep ?? []) {
    const eligible = Math.max(0, (v.total_visits || 0) - (v.cancelled_visits || 0))
    visitsByRep.set(v.rep_id, {
      name: v.rep_name,
      planned: eligible,
      completed: v.completed_visits || 0,
    })
  }

  const allRepIds = new Set<string>([
    ...Array.from(visitsByRep.keys()),
    ...Array.from(lbByRep.keys()),
    ...Array.from(salesByRep.keys()),
  ])

  const rows: FlmRepPerformanceRow[] = []
  for (const repId of allRepIds) {
    const lb = lbByRep.get(repId)
    const vInfo = visitsByRep.get(repId)
    const repName = lb?.rep_name || vInfo?.name || 'Representative'
    const deliveredSales = salesByRep.get(repId) ?? 0
    const assignedTarget = lb ? Number(lb.total_target_value || 0) : null
    const achievementPct =
      lb?.attainment_pct != null ? Math.round(Number(lb.attainment_pct) * 10) / 10 : null
    const plannedVisits = vInfo?.planned ?? 0
    const completedVisits = vInfo?.completed ?? 0
    const visitCompletionRate =
      plannedVisits > 0 ? Math.round((completedVisits / plannedVisits) * 1000) / 10 : 0

    let status: FlmRepPerformanceRow['status'] = 'no_target'
    if (achievementPct != null) {
      if (achievementPct >= 80) status = 'on_track'
      else if (achievementPct >= 50) status = 'needs_attention'
      else status = 'at_risk'
    } else if (plannedVisits > 0) {
      status = visitCompletionRate >= 80 ? 'on_track' : visitCompletionRate >= 50 ? 'needs_attention' : 'at_risk'
    }

    rows.push({
      repId,
      repName,
      deliveredSales,
      assignedTarget,
      achievementPct,
      plannedVisits,
      completedVisits,
      visitCompletionRate,
      status,
    })
  }

  return rows.sort((a, b) => b.deliveredSales - a.deliveredSales || b.completedVisits - a.completedVisits)
}

export function buildFlmSalesTrend(salesReport: SalesDistributionReport | null, lang: 'en' | 'ar') {
  const buckets = new Map<string, number>()
  for (const inv of salesReport?.invoiced_items ?? []) {
    if (!inv.issue_date) continue
    const key = inv.issue_date.slice(0, 7)
    buckets.set(key, (buckets.get(key) ?? 0) + Number(inv.net_amount_egp || 0))
  }
  const sortedKeys = Array.from(buckets.keys()).sort().slice(-6)
  const locale = lang === 'ar' ? 'ar-EG' : 'en-US'
  const labels = sortedKeys.map((k) => {
    const [yr, mo] = k.split('-').map(Number)
    return new Date(yr, (mo || 1) - 1, 1).toLocaleDateString(locale, { month: 'short', year: '2-digit' })
  })
  const points = sortedKeys.map((k) => buckets.get(k) ?? 0)
  return { points, labels }
}

export function buildFlmRecentActivities(params: {
  periodVisits: VisitRecord[]
  dailyReports: DailyReportItem[]
  isAr: boolean
}): ActivityFeedItem[] {
  const { periodVisits, dailyReports, isAr } = params
  const items: ActivityFeedItem[] = []

  for (const v of periodVisits.slice(0, 6)) {
    const badgeVariant: ActivityFeedItem['badgeVariant'] =
      v.status === 'completed'
        ? 'green'
        : v.status === 'not_visited'
          ? 'red'
          : v.status === 'scheduled'
            ? 'blue'
            : 'teal'
    const badgeText =
      v.status === 'completed'
        ? isAr ? 'مكتملة' : 'Completed'
        : v.status === 'not_visited'
          ? isAr ? 'لم تتم' : 'Not Visited'
          : v.status === 'scheduled'
            ? isAr ? 'مجدولة' : 'Scheduled'
            : v.status
    const ts = (v.actual_date || v.planned_date || '').slice(0, 10)
    items.push({
      id: `visit-${v.id}`,
      title: `${v.hcp_name || 'HCP'} — ${v.rep_name || ''}`.trim(),
      detail: ts,
      timestamp: ts,
      actor: v.rep_name || undefined,
      badgeText,
      badgeVariant,
    })
  }

  for (const dr of dailyReports.slice(0, 4)) {
    const badgeVariant: ActivityFeedItem['badgeVariant'] =
      dr.status === 'approved' ? 'green' : dr.status === 'submitted' ? 'orange' : dr.status === 'rejected' ? 'red' : 'blue'
    items.push({
      id: `dr-${dr.id}`,
      title: `${isAr ? 'تقرير يومي' : 'Daily Report'} — ${dr.rep_name || ''}`.trim(),
      detail: `${dr.report_date} · ${dr.total_visits_count ?? 0} ${isAr ? 'زيارة' : 'visits'}`,
      timestamp: dr.report_date,
      actor: dr.rep_name || undefined,
      badgeText: dr.status,
      badgeVariant,
    })
  }

  return items.slice(0, 8)
}
