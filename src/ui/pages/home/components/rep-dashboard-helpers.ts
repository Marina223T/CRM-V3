import type { SalesDistributionReport, TargetsPerformanceReport, TargetPerformanceItem } from '@/lib/reports/reports-service'
import type { VisitRecord } from '@/lib/visits/visit-service'
import type { DailyReportItem } from '@/lib/daily-reports/daily-reports-service'
import type { ActivityFeedItem } from './DashboardShared'

export type RepDateRange = 'month' | 'quarter' | 'year'

export function formatCairoDate(d: Date): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(d)
}

export function getRepPeriodDates(dateRange: RepDateRange, now: Date = new Date()): {
  start_date: string
  end_date: string
  prev_start_date: string
  prev_end_date: string
  today: string
} {
  const year = now.getFullYear()
  const month = now.getMonth()

  let start: Date
  let prevStart: Date
  let prevEnd: Date

  if (dateRange === 'year') {
    start = new Date(year, 0, 1)
    prevStart = new Date(year - 1, 0, 1)
    prevEnd = new Date(year - 1, month, now.getDate())
  } else if (dateRange === 'quarter') {
    const qStartMonth = Math.floor(month / 3) * 3
    start = new Date(year, qStartMonth, 1)
    prevStart = new Date(year, qStartMonth - 3, 1)
    prevEnd = new Date(year, qStartMonth, 0)
  } else {
    start = new Date(year, month, 1)
    prevStart = new Date(year, month - 1, 1)
    prevEnd = new Date(year, month, 0)
  }

  return {
    start_date: formatCairoDate(start),
    end_date: formatCairoDate(now),
    prev_start_date: formatCairoDate(prevStart),
    prev_end_date: formatCairoDate(prevEnd),
    today: formatCairoDate(now),
  }
}

export function getTimeGreeting(lang: 'en' | 'ar', now: Date = new Date()): string {
  const hourStr = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Africa/Cairo',
    hour: 'numeric',
    hour12: false,
  }).format(now)
  const hour = Number(hourStr) || now.getHours()
  if (lang === 'ar') {
    return hour < 12 ? 'صباح الخير' : 'مساء الخير'
  }
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export function computeRepVisitMetrics(visits: VisitRecord[]): {
  plannedCount: number
  completedPlannedCount: number
  totalCompletedCount: number
  completionRatePct: number | null
} {
  const planned = visits.filter((v) => !v.is_unplanned)
  const completedPlanned = planned.filter((v) => v.status === 'completed')
  const totalCompleted = visits.filter((v) => v.status === 'completed')
  const completionRatePct =
    planned.length > 0 ? Math.round((completedPlanned.length / planned.length) * 100) : null

  return {
    plannedCount: planned.length,
    completedPlannedCount: completedPlanned.length,
    totalCompletedCount: totalCompleted.length,
    completionRatePct,
  }
}

export function computeRepTargetMetrics(targetsReport: TargetsPerformanceReport | null): {
  hasTarget: boolean
  totalTarget: number
  totalAchieved: number
  remaining: number
  attainmentPct: number | null
  items: TargetPerformanceItem[]
} {
  const items = targetsReport?.items || []
  if (items.length === 0) {
    return {
      hasTarget: false,
      totalTarget: 0,
      totalAchieved: 0,
      remaining: 0,
      attainmentPct: null,
      items: [],
    }
  }

  let totalTarget = 0
  let totalAchieved = 0
  for (const item of items) {
    totalTarget += Number(item.target_value || 0)
    totalAchieved += Number(item.achieved_value || 0)
  }
  const remaining = Math.max(0, totalTarget - totalAchieved)
  const attainmentPct = totalTarget > 0 ? Math.round((totalAchieved / totalTarget) * 100) : null

  return {
    hasTarget: totalTarget > 0,
    totalTarget,
    totalAchieved,
    remaining,
    attainmentPct,
    items,
  }
}

export function buildRepSalesTrend(salesReport: SalesDistributionReport | null): {
  labels: string[]
  points: number[]
} {
  if (!salesReport) return { labels: [], points: [] }
  const byDate = new Map<string, number>()

  for (const line of salesReport.items || []) {
    if (!line.dispatch_date) continue
    const day = line.dispatch_date.slice(0, 10)
    byDate.set(day, (byDate.get(day) || 0) + Number(line.delivered_value_egp || 0))
  }
  for (const inv of salesReport.invoiced_items || []) {
    if (!inv.issue_date || inv.is_order_linked) continue
    const day = inv.issue_date.slice(0, 10)
    byDate.set(day, (byDate.get(day) || 0) + Number(inv.net_amount_egp || 0))
  }

  const sortedDates = Array.from(byDate.keys()).sort()
  return {
    labels: sortedDates.map((d) => d.slice(5)),
    points: sortedDates.map((d) => Math.round(byDate.get(d) || 0)),
  }
}

export function buildRepVisitsTrend(visits: VisitRecord[]): {
  labels: string[]
  points: number[]
} {
  const byDate = new Map<string, number>()
  for (const v of visits) {
    if (v.status !== 'completed') continue
    const dateKey = (v.actual_date || v.planned_date || '').slice(0, 10)
    if (!dateKey) continue
    byDate.set(dateKey, (byDate.get(dateKey) || 0) + 1)
  }

  const sortedDates = Array.from(byDate.keys()).sort()
  return {
    labels: sortedDates.map((d) => d.slice(5)),
    points: sortedDates.map((d) => byDate.get(d) || 0),
  }
}

export function buildRepRecentActivities(
  visits: VisitRecord[],
  dailyReports: DailyReportItem[],
  lang: 'en' | 'ar',
): ActivityFeedItem[] {
  const isAr = lang === 'ar'
  const raw: Array<ActivityFeedItem & { sortKey: string }> = []

  for (const v of visits) {
    if (v.status !== 'completed') continue
    const dateStr = (v.actual_date || v.planned_date || v.created_at || '').slice(0, 10)
    const hcpLabel = (isAr ? v.hcp_name_ar || v.hcp_name : v.hcp_name) || v.visit_code
    const samplesNote =
      v.samples_quantity > 0
        ? isAr
          ? ` · ${v.samples_quantity} عينة مسلمة`
          : ` · ${v.samples_quantity} sample(s) handed over`
        : ''
    raw.push({
      id: `visit-${v.id}`,
      sortKey: v.actual_date || v.planned_date || v.created_at || '',
      title: isAr ? `زيارة مكتملة: ${hcpLabel}` : `Completed visit: ${hcpLabel}`,
      detail: `${v.visit_code}${v.hco_name ? ` · ${v.hco_name}` : ''}${samplesNote}`,
      timestamp: dateStr,
      badgeText: isAr ? 'زيارة' : 'Visit',
      badgeVariant: 'green',
    })
  }

  for (const dr of dailyReports) {
    if (dr.status === 'rejected') continue
    const dateStr = (dr.report_date || dr.submitted_at || dr.created_at || '').slice(0, 10)
    raw.push({
      id: `dr-${dr.id}`,
      sortKey: dr.submitted_at || dr.report_date || dr.created_at || '',
      title: isAr ? `تقرير يومي (${dr.report_date})` : `Daily Report (${dr.report_date})`,
      detail: isAr
        ? `${dr.total_visits_count} زيارة · الحالة: ${dr.status}`
        : `${dr.total_visits_count} visit(s) · Status: ${dr.status}`,
      timestamp: dateStr,
      badgeText: isAr ? 'تقرير يومي' : 'Daily Report',
      badgeVariant: dr.status === 'approved' ? 'teal' : 'blue',
    })
  }

  return raw
    .sort((a, b) => b.sortKey.localeCompare(a.sortKey))
    .slice(0, 8)
    .map(({ sortKey: _s, ...item }) => item)
}
