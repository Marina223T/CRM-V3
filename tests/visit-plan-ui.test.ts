import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  buildStopDraftsFromApiPlan,
  canReviewVisitPlan,
  diffPlanStops,
  formatTodayCairoRouteLabel,
  getTodayCairoIso,
  toIsoDateInput,
  toTimeInput,
  type ApiVisitPlan,
} from '@/lib/visit-plans/visit-plans-service'
import { en } from '@/lib/i18n/en'
import { ar } from '@/lib/i18n/ar'

describe('VisitPlan Approval Queue, Title & Route Date Regression Tests', () => {
  it('allows Admin to review any pending plan including self-created plans, while blocking non-Admin self-approval', () => {
    const adminId = '52e91cf2-e001-4930-afbc-88d21f2c0c0d'
    assert.equal(canReviewVisitPlan('admin', adminId, adminId, 'marina', 'marina'), true)
    assert.equal(canReviewVisitPlan('admin', 'other-rep', adminId, 'Rep', 'marina'), true)

    assert.equal(canReviewVisitPlan('first_line_manager', 'flm-1', 'flm-1', 'FLM', 'FLM'), false)
    assert.equal(canReviewVisitPlan('first_line_manager', 'rep-1', 'flm-1', 'Rep', 'FLM'), true)
    assert.equal(canReviewVisitPlan('business_unit_manager', 'bum-1', 'bum-1', 'BUM', 'BUM'), false)
    assert.equal(canReviewVisitPlan('business_unit_manager', 'rep-1', 'bum-1', 'Rep', 'BUM'), true)
    assert.equal(canReviewVisitPlan('rep', 'rep-2', 'rep-1', 'Rep2', 'Rep1'), false)
  })

  it('uses dynamic Africa/Cairo date instead of hardcoded Tuesday, Oct 24', () => {
    assert.equal(en['visitPlan.todayRoute'], "Today's Scheduled Route")
    assert.equal(ar['visitPlan.todayRoute'], 'مسار اليوم المجدول')
    assert.ok(!en['visitPlan.todayRoute'].includes('Oct 24'))
    assert.ok(!ar['visitPlan.todayRoute'].includes('24 أكتوبر'))

    const sampleInstant = new Date('2026-12-17T22:30:00Z') // 2026-12-18 00:30 Africa/Cairo
    assert.equal(getTodayCairoIso(sampleInstant), '2026-12-18')
    const label = formatTodayCairoRouteLabel('en', sampleInstant)
    assert.ok(label.includes('Dec 18'), `Expected Dec 18 in Cairo timezone, got ${label}`)
  })

  it('does not render raw plan.id UUID in Visit Plans or Approval Queue title rows and uses PATCH for updates', () => {
    const pageSrc = fs.readFileSync(path.resolve('src/ui/pages/visit-plan/index.tsx'), 'utf8')
    assert.ok(!/>\s*\{plan\.id\}\s*</.test(pageSrc), 'plan.id UUID must not be rendered in JSX text')
    assert.ok(pageSrc.includes('<strong style={{ fontSize: \'15px\' }}>{plan.name}</strong>'))

    const svcSrc = fs.readFileSync(path.resolve('src/lib/visit-plans/visit-plans-service.ts'), 'utf8')
    assert.ok(svcSrc.includes("method: 'PATCH'"), 'apiUpdateVisitPlan must use PATCH to match FastAPI router')
  })

  it('hydrates edit form stops, dates, and notes from ApiVisitPlan and diffs add/update/remove cleanly', () => {
    const apiPlan: ApiVisitPlan = {
      id: '7d7ffd7d-51cf-401a-bcc8-4ac09e696f46',
      rep_id: '52e91cf2-e001-4930-afbc-88d21f2c0c0d',
      rep_name: 'marina',
      title: 'week1',
      period_start: '2026-12-17',
      period_end: '2026-12-23',
      status: 'pending',
      notes: 'Preserve this note',
      items: [
        {
          id: '208fb95c-2ce8-4cbe-af1f-a0470d54de20',
          plan_id: '7d7ffd7d-51cf-401a-bcc8-4ac09e696f46',
          hcp_id: '5395a926-a59e-4794-920b-3a892e534578',
          hcp_name: 'dr\\ahmed',
          planned_date: '2026-12-17',
          planned_time: '10:00:00',
          objective: 'Follow up',
          status: 'planned',
        },
      ],
    }

    assert.equal(toIsoDateInput(apiPlan.period_start), '2026-12-17')
    assert.equal(toIsoDateInput('2026-12-23T00:00:00Z'), '2026-12-23')
    assert.equal(toTimeInput('10:00:00'), '10:00')

    const initial = buildStopDraftsFromApiPlan(apiPlan)
    assert.equal(initial.length, 1)
    assert.equal(initial[0].hcpId, '5395a926-a59e-4794-920b-3a892e534578')
    assert.equal(initial[0].plannedDate, '2026-12-17')
    assert.equal(initial[0].plannedTime, '10:00')
    assert.equal(initial[0].objective, 'Follow up')

    // Unchanged stops produce empty diff
    const noChange = diffPlanStops(initial, [...initial])
    assert.deepEqual(noChange, { removedIds: [], updated: [], added: [] })

    // Editing stop + adding new stop produces exact diff
    const edited = [
      { ...initial[0], objective: 'Updated obj' },
      { id: 'new-1', isExisting: false, hcpId: 'hcp-2', plannedDate: '2026-12-18', plannedTime: '11:00', objective: 'New' },
    ]
    const withAddAndUpdate = diffPlanStops(initial, edited)
    assert.equal(withAddAndUpdate.removedIds.length, 0)
    assert.equal(withAddAndUpdate.updated.length, 1)
    assert.equal(withAddAndUpdate.added.length, 1)

    // Removing existing stop tracks removedIds
    const withRemove = diffPlanStops(initial, [edited[1]])
    assert.deepEqual(withRemove.removedIds, ['208fb95c-2ce8-4cbe-af1f-a0470d54de20'])

    // Planned Stops section is no longer gated by {isCreate && ...} and title/notes have distinct testids & names
    const drawerSrc = fs.readFileSync(path.resolve('src/ui/pages/visit-plan/components/EditVisitPlanDrawer.tsx'), 'utf8')
    assert.ok(!drawerSrc.includes('{isCreate && (\n') && !drawerSrc.includes('{isCreate && (\r\n'))
    assert.ok(drawerSrc.includes('apiGetVisitPlan(plan.id)'))
    assert.ok(drawerSrc.includes('data-testid="visit-plan-title-input"'))
    assert.ok(drawerSrc.includes('data-testid="visit-plan-notes-input"'))
    assert.ok(drawerSrc.includes('notes: notes.trim()'))
  })
})
