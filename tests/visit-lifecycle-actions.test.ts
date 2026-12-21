import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import {
  canMarkNotVisited,
  canRescheduleVisit,
} from '../src/ui/pages/visits/visit-lifecycle-helpers'
import {
  computeTeamTargetTotals,
  isTargetRateConfigured,
} from '../src/ui/pages/visit-plan/components/monthly-target-helpers'

test('Visit lifecycle action permissions and status guards', async (t) => {
  await t.test('allows Mark Not Visited and Reschedule for planned scheduled visits owned by Rep or in-scope managers/Admin', () => {
    const plannedScheduled = { repId: 'rep-1', isUnplanned: false, rawStatus: 'scheduled', status: 'Scheduled' }
    assert.equal(canMarkNotVisited(plannedScheduled, 'rep', 'rep-1'), true)
    assert.equal(canRescheduleVisit(plannedScheduled, 'rep', 'rep-1'), true)
    assert.equal(canMarkNotVisited(plannedScheduled, 'first_line_manager', 'flm-1'), true)
    assert.equal(canRescheduleVisit(plannedScheduled, 'business_unit_manager', 'bum-1'), true)
    assert.equal(canMarkNotVisited(plannedScheduled, 'admin', 'admin-1'), true)
  })

  await t.test('hides/disables both actions for unplanned visits, terminal statuses, another Rep, and marketing_manager', () => {
    const unplanned = { repId: 'rep-1', isUnplanned: true, rawStatus: 'scheduled', status: 'Scheduled' }
    assert.equal(canMarkNotVisited(unplanned, 'rep', 'rep-1'), false)
    assert.equal(canRescheduleVisit(unplanned, 'rep', 'rep-1'), false)
    assert.equal(canMarkNotVisited(unplanned, 'admin', 'admin-1'), false)

    for (const st of ['completed', 'cancelled', 'rescheduled']) {
      const v = { repId: 'rep-1', isUnplanned: false, rawStatus: st, status: st }
      assert.equal(canMarkNotVisited(v, 'admin', 'admin-1'), false)
      assert.equal(canRescheduleVisit(v, 'admin', 'admin-1'), false)
    }

    const plannedScheduled = { repId: 'rep-1', isUnplanned: false, rawStatus: 'scheduled', status: 'Scheduled' }
    assert.equal(canMarkNotVisited(plannedScheduled, 'rep', 'rep-other'), false)
    assert.equal(canRescheduleVisit(plannedScheduled, 'rep', 'rep-other'), false)
    assert.equal(canMarkNotVisited(plannedScheduled, 'marketing_manager', 'mm-1'), false)
    assert.equal(canRescheduleVisit(plannedScheduled, 'marketing_manager', 'mm-1'), false)
  })

  await t.test('allows Reschedule but not Mark Not Visited when status is not_visited', () => {
    const nv = { repId: 'rep-1', isUnplanned: false, rawStatus: 'not_visited', status: 'Not Visited' }
    assert.equal(canMarkNotVisited(nv, 'rep', 'rep-1'), false)
    assert.equal(canRescheduleVisit(nv, 'rep', 'rep-1'), true)
  })

  await t.test('visit-service and VisitDetailDrawer wire real endpoints and live refresh', () => {
    const svc = fs.readFileSync(path.resolve('src/lib/visits/visit-service.ts'), 'utf8')
    const drawer = fs.readFileSync(path.resolve('src/ui/pages/visits/components/VisitDetailDrawer.tsx'), 'utf8')

    assert.ok(svc.includes('/visits/${visitId}/not-visited'))
    assert.ok(svc.includes('/visits/${visitId}/reschedule'))
    assert.ok(drawer.includes('visitService.markNotVisited'))
    assert.ok(drawer.includes('visitService.rescheduleVisit'))
    assert.ok(drawer.includes("emitDataChanged('visits')"))
  })

  await t.test('monthly target helpers exclude not_configured reps from team totals and VacationsAndTargetsPanel shows explicit state', () => {
    const items = [
      {
        user_id: 'u1',
        user_name: 'Rep Configured',
        year: 2026,
        month: 12,
        field_days_source: 'entered' as const,
        base_field_days: 20,
        leave_days: 0,
        effective_field_days: 20,
        effective_daily_rate: 5,
        rate_source: 'user_override' as const,
        required_visits: 100,
        done_visits: 25,
        remaining_visits: 75,
        gap_visits: 75,
        progress_pct: 25,
        below_target: true,
      },
      {
        user_id: 'u2',
        user_name: 'Rep Unconfigured',
        year: 2026,
        month: 12,
        field_days_source: 'derived' as const,
        base_field_days: 22,
        leave_days: 0,
        effective_field_days: 22,
        effective_daily_rate: null,
        rate_source: 'not_configured' as const,
        required_visits: null,
        done_visits: 8,
        remaining_visits: null,
        gap_visits: null,
        progress_pct: null,
        below_target: false,
      },
    ]

    assert.equal(isTargetRateConfigured(items[0]), true)
    assert.equal(isTargetRateConfigured(items[1]), false)

    const totals = computeTeamTargetTotals(items)
    assert.equal(totals.configuredCount, 1)
    assert.equal(totals.unconfiguredCount, 1)
    assert.equal(totals.totalRequired, 100)
    assert.equal(totals.totalDone, 25)
    assert.equal(totals.totalRemaining, 75)
    assert.equal(totals.progressPct, 25)

    const panel = fs.readFileSync(
      path.resolve('src/ui/pages/visit-plan/components/VacationsAndTargetsPanel.tsx'),
      'utf8',
    )
    assert.ok(panel.includes('Daily visit rate is not set.'))
    assert.ok(panel.includes('isTargetRateConfigured'))
    assert.ok(panel.includes('computeTeamTargetTotals'))
  })
})
