import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  getFlmPeriodDates,
  computeFlmKpis,
  buildAssignedRepsPerformance,
  buildFlmSalesTrend,
  buildFlmRecentActivities,
} from '@/ui/pages/home/components/flm-dashboard-helpers'

describe('FLM Dashboard helpers & integration', () => {
  it('computes period windows for month, quarter, and year', () => {
    const ref = new Date('2026-12-23T12:00:00Z')
    const m = getFlmPeriodDates('month', ref)
    assert.equal(m.start_date, '2026-12-01')
    assert.equal(m.end_date, '2026-12-23')

    const q = getFlmPeriodDates('quarter', ref)
    assert.equal(q.start_date, '2026-10-01')
    assert.equal(q.end_date, '2026-12-23')

    const y = getFlmPeriodDates('year', ref)
    assert.equal(y.start_date, '2026-01-01')
    assert.equal(y.end_date, '2026-12-23')
  })

  it('computes FLM KPIs using eligible issued invoices and excludes cancelled/rescheduled visits', () => {
    const kpis = computeFlmKpis({
      salesReport: {
        kpis: {
          total_ordered_amount_egp: '0',
          total_delivered_amount_egp: '0',
          total_ordered_qty: '0',
          total_delivered_qty: '0',
          total_shortage_qty: '0',
          total_damaged_qty: '0',
          fulfillment_rate_pct: null,
          sell_out_gross_qty: '0',
          sell_out_returned_qty: '0',
          sell_out_net_qty: '0',
        },
        invoiced_total_egp: '45000.00',
        invoiced_items: [],
        items: [],
        by_product: [],
        by_distributor: [],
        generated_at: '',
        filters_applied: {},
      },
      prevSalesReport: null,
      targetsReport: {
        kpis: {
          total_targets_count: 1,
          active_targets_count: 1,
          achieved_targets_count: 0,
          overall_attainment_pct: '75.0',
        },
        items: [
          {
            id: 't1',
            name: 'Team SV',
            target_type: 'sales_value',
            period_type: 'monthly',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            scope_type: 'flm_team',
            scope_name: 'Team A',
            target_value: '60000',
            achieved_value: '45000',
            achievement_pct: '75.0',
            status: 'active',
          },
        ],
        by_dimension: [],
        generated_at: '',
        filters_applied: {},
      },
      visitsReport: {
        kpis: {
          total_visits: 10,
          completed_visits: 6,
          scheduled_visits: 2,
          cancelled_visits: 2,
          completion_rate_pct: '75.0',
          hcp_coverage_count: 5,
          hco_coverage_count: 0,
          total_samples_distributed: '0',
        },
        items: [],
        by_rep: [],
        samples_by_product: [],
        quota_consumption: [],
        generated_at: '',
        filters_applied: {},
      },
      todayVisits: [
        { id: '1', status: 'completed' } as any,
        { id: '2', status: 'scheduled' } as any,
        { id: '3', status: 'cancelled' } as any,
        { id: '4', status: 'rescheduled' } as any,
      ],
    })

    assert.equal(kpis.teamDeliveredSales, 45000)
    assert.equal(kpis.teamTarget, 60000)
    assert.equal(kpis.targetAchievementPct, 75)
    assert.equal(kpis.todaysPlannedVisits, 2)
    assert.equal(kpis.todaysCompletedVisits, 1)
    assert.equal(kpis.completedVisits, 6)
    assert.equal(kpis.totalEligibleVisits, 8)
    assert.equal(kpis.visitCompletionRate, 75)
  })

  it('aggregates assigned reps performance and handles empty activity cleanly', () => {
    const emptyRows = buildAssignedRepsPerformance({
      visitsReport: null,
      salesReport: null,
      leaderboard: [],
    })
    assert.equal(emptyRows.length, 0)

    const rows = buildAssignedRepsPerformance({
      visitsReport: {
        kpis: {} as any,
        items: [],
        by_rep: [
          { rep_id: 'r1', rep_name: 'Rep Sara', total_visits: 10, completed_visits: 9, cancelled_visits: 1, samples_count: '0' },
        ],
        samples_by_product: [],
        quota_consumption: [],
        generated_at: '',
        filters_applied: {},
      },
      salesReport: {
        kpis: {} as any,
        items: [],
        by_product: [],
        by_distributor: [],
        invoiced_items: [
          {
            invoice_id: 'i1',
            invoice_number: 'INV-1',
            rep_id: 'r1',
            issue_date: '2026-12-10',
            counterparty_name: 'Dist',
            counterparty_type: 'distributor',
            quantity: '10',
            net_amount_egp: '25000',
            status: 'issued',
            is_order_linked: false,
          },
        ],
        generated_at: '',
        filters_applied: {},
      },
      leaderboard: [
        {
          rep_id: 'r1',
          rep_name: 'Rep Sara',
          total_target_value: '30000',
          total_achieved_value: '25000',
          attainment_pct: '83.3',
          target_count: 1,
        },
      ],
    })

    assert.equal(rows.length, 1)
    assert.equal(rows[0].repName, 'Rep Sara')
    assert.equal(rows[0].deliveredSales, 25000)
    assert.equal(rows[0].assignedTarget, 30000)
    assert.equal(rows[0].achievementPct, 83.3)
    assert.equal(rows[0].plannedVisits, 9)
    assert.equal(rows[0].completedVisits, 9)
    assert.equal(rows[0].visitCompletionRate, 100)
    assert.equal(rows[0].status, 'on_track')

    const trend = buildFlmSalesTrend(
      {
        kpis: {} as any,
        items: [],
        by_product: [],
        by_distributor: [],
        invoiced_items: [
          {
            invoice_id: 'i1',
            invoice_number: 'INV-1',
            rep_id: 'r1',
            issue_date: '2026-12-10',
            counterparty_name: 'Dist',
            counterparty_type: 'distributor',
            quantity: '10',
            net_amount_egp: '25000',
            status: 'issued',
            is_order_linked: false,
          },
        ],
        generated_at: '',
        filters_applied: {},
      },
      'en',
    )
    assert.deepEqual(trend.points, [25000])

    const emptyActivities = buildFlmRecentActivities({ periodVisits: [], dailyReports: [], isAr: false })
    assert.equal(emptyActivities.length, 0)

    const flmSrc = fs.readFileSync(path.resolve('src/ui/pages/home/components/FLMDashboard.tsx'), 'utf8')
    assert.ok(flmSrc.includes('DashboardHeader'))
    assert.ok(flmSrc.includes('ActionCenter'))
    assert.ok(flmSrc.includes('EmptyState'))
  })
})
