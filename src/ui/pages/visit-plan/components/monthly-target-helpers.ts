import type { MonthlyVisitTargetItem } from '@/lib/field-planning/field-planning-service'

export interface TeamTargetTotalsSummary {
  configuredCount: number
  unconfiguredCount: number
  totalRequired: number | null
  totalDone: number | null
  totalRemaining: number | null
  progressPct: number | null
}

export function isTargetRateConfigured(item: Pick<MonthlyVisitTargetItem, 'rate_source' | 'required_visits'>): boolean {
  return item.rate_source !== 'not_configured' && item.required_visits !== null
}

export function computeTeamTargetTotals(items: MonthlyVisitTargetItem[]): TeamTargetTotalsSummary {
  const configured = items.filter((i) => isTargetRateConfigured(i))
  const unconfiguredCount = items.length - configured.length
  if (configured.length === 0) {
    return {
      configuredCount: 0,
      unconfiguredCount,
      totalRequired: null,
      totalDone: null,
      totalRemaining: null,
      progressPct: null,
    }
  }
  const totalRequired = configured.reduce((acc, i) => acc + (i.required_visits ?? 0), 0)
  const totalDone = configured.reduce((acc, i) => acc + i.done_visits, 0)
  const totalRemaining = Math.max(0, totalRequired - totalDone)
  const progressPct = totalRequired > 0 ? Math.round((totalDone / totalRequired) * 1000) / 10 : null
  return {
    configuredCount: configured.length,
    unconfiguredCount,
    totalRequired,
    totalDone,
    totalRemaining,
    progressPct,
  }
}
