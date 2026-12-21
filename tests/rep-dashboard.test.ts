import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  getRepPeriodDates,
  computeRepVisitMetrics,
  computeRepTargetMetrics,
  buildRepSalesTrend,
  buildRepVisitsTrend,
  buildRepRecentActivities,
} from '../src/ui/pages/home/components/rep-dashboard-helpers'

describe('Medical Representative Dashboard (Personal Daily Workspace)', () => {
  it('computes empty states and excludes unplanned visits from planned visit completion', () => {
    const emptyTargets = computeRepTargetMetrics({
      kpis: { total_targets_count: 0, active_targets_count: 0, achieved_targets_count: 0, overall_attainment_pct: null },
      items: [],
      by_dimension: [],
      generated_at: '2026-12-21T00:00:00Z',
      filters_applied: {},
    })
    assert.equal(emptyTargets.hasTarget, false)
    assert.equal(emptyTargets.attainmentPct, null)

    const visitMetrics = computeRepVisitMetrics([
      {
        id: 'v1',
        visit_code: 'V-1',
        hcp_id: 'h1',
        rep_id: 'r1',
        planned_date: '2026-12-21',
        status: 'completed',
        is_unplanned: false,
        gps_verified: true,
        is_double_visit: false,
        samples_quantity: 2,
        created_at: '2026-12-21T10:00:00Z',
        updated_at: '2026-12-21T10:00:00Z',
        products: [],
      },
      {
        id: 'v2',
        visit_code: 'V-2',
        hcp_id: 'h2',
        rep_id: 'r1',
        planned_date: '2026-12-21',
        status: 'scheduled',
        is_unplanned: false,
        gps_verified: false,
        is_double_visit: false,
        samples_quantity: 0,
        created_at: '2026-12-21T10:00:00Z',
        updated_at: '2026-12-21T10:00:00Z',
        products: [],
      },
      {
        id: 'v3',
        visit_code: 'V-3',
        hcp_id: 'h3',
        rep_id: 'r1',
        planned_date: '2026-12-21',
        status: 'completed',
        is_unplanned: true,
        gps_verified: true,
        is_double_visit: false,
        samples_quantity: 1,
        created_at: '2026-12-21T11:00:00Z',
        updated_at: '2026-12-21T11:00:00Z',
        products: [],
      },
    ])
    // Unplanned visit v3 is NOT counted as a planned visit (2 planned, 1 completed planned -> 50%)
    assert.equal(visitMetrics.plannedCount, 2)
    assert.equal(visitMetrics.completedPlannedCount, 1)
    assert.equal(visitMetrics.totalCompletedCount, 2)
    assert.equal(visitMetrics.completionRatePct, 50)

    assert.deepEqual(buildRepSalesTrend(null), { labels: [], points: [] })
    assert.deepEqual(buildRepVisitsTrend([]), { labels: [], points: [] })
    assert.deepEqual(buildRepRecentActivities([], [], 'en'), [])
  })

  it('reporting-period selector produces distinct month/quarter/year ranges and updates all dashboard queries', () => {
    const ref = new Date('2026-12-21T12:00:00Z')
    const m = getRepPeriodDates('month', ref)
    const q = getRepPeriodDates('quarter', ref)
    const y = getRepPeriodDates('year', ref)
    assert.equal(m.start_date, '2026-12-01')
    assert.equal(q.start_date, '2026-10-01')
    assert.equal(y.start_date, '2026-01-01')
    assert.equal(m.end_date, '2026-12-21')

    const src = fs.readFileSync(path.resolve('src/ui/pages/home/components/RepDashboard.tsx'), 'utf8')
    assert.ok(src.includes('getRepPeriodDates(dateRange)'))
    assert.ok(src.includes('reportsApi.getSalesDistribution(params)'))
    assert.ok(src.includes('reportsApi.getVisitsMedical(params)'))
    assert.ok(src.includes('reportsApi.getTargetsPerformance(params)'))
    assert.ok(src.includes('visitService.fetchVisits({ date_from: start_date, date_to: end_date'))
    assert.ok(src.includes('dailyReportsApi.listReports({ start_date, end_date })'))
  })

  it('does not expose team, FLM, BUM, or other representatives leaderboard data', () => {
    const src = fs.readFileSync(path.resolve('src/ui/pages/home/components/RepDashboard.tsx'), 'utf8')
    assert.equal(src.includes('rep-leaderboard'), false)
    assert.equal(src.includes('getRepLeaderboard'), false)
    assert.equal(src.includes('Team Performance'), false)
    assert.ok(src.includes("canAccessPage(item.page, 'rep', user)"))
  })
})
