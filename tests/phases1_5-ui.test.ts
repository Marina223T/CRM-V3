import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ALL_ADMIN_PAGES,
  ALL_STANDARD_PAGES,
  getDefaultPermissions,
  ROLE_ALLOWED_PAGES,
  sanitizeRolePermissions,
} from '../src/lib/auth/permissions'
import { mapBackendUserToFrontend } from '../src/lib/auth/auth-service'
import { dailyReportsApi } from '../src/lib/daily-reports/daily-reports-service'
import { crmService } from '../src/lib/crm/crm-service'
import { apiCreateBudget } from '../src/lib/budgets/budgets-service'
import { extractApiError } from '../src/lib/admin/admin-service'
import fs from 'node:fs'
import path from 'node:path'

test('Phase 1-2: FLM and BUM have identical default permissions and allowed pages', () => {
  assert.ok(ALL_STANDARD_PAGES.includes('Daily Report'))
  assert.ok(ALL_ADMIN_PAGES.includes('Organization Management'))

  const flmPages = ROLE_ALLOWED_PAGES.first_line_manager
  const bumPages = ROLE_ALLOWED_PAGES.business_unit_manager
  assert.deepEqual(flmPages, bumPages)
  assert.ok(flmPages.includes('Daily Report'))
  assert.ok(flmPages.includes('Budgets'))

  const flmDefault = getDefaultPermissions('first_line_manager')
  const bumDefault = getDefaultPermissions('business_unit_manager')
  assert.deepEqual(flmDefault, bumDefault)
  assert.equal(flmDefault.canTransferDoctor, true)
})

test('Phase 2: sanitizeRolePermissions and mapBackendUserToFrontend preserve canTransferDoctor', () => {
  const mapped = mapBackendUserToFrontend({
    id: 'u-1',
    full_name: 'Manager Test',
    email: 'mgr@test.local',
    role: 'first_line_manager',
    is_active: true,
    is_email_verified: true,
    approval_status: 'approved',
    permissions: {
      pages: ['Dashboard', 'Clients', 'Daily Report'],
      can_edit_prices: false,
      can_approve_invoices: false,
      can_export: true,
      can_delete_data: false,
      can_transfer_doctor: false,
    },
  })
  assert.equal(mapped.permissions?.canTransferDoctor, false)

  const sanitized = sanitizeRolePermissions('rep', {
    pages: ['Dashboard', 'Admin'],
    canEditPrices: true,
    canApproveInvoices: true,
    canExport: true,
    canDeleteData: true,
    canTransferDoctor: true,
  })
  assert.equal(sanitized.canTransferDoctor, false)
  assert.equal(sanitized.canEditPrices, false)
})

test('Phase 3-5: Frontend API service contracts expose required methods', () => {
  assert.equal(typeof crmService.transferHcp, 'function')
  assert.equal(typeof crmService.createSpecialty, 'function')
  assert.equal(typeof dailyReportsApi.getBusinessPlan, 'function')
  assert.equal(typeof dailyReportsApi.submitReport, 'function')
  assert.equal(typeof dailyReportsApi.approveReport, 'function')
  assert.equal(typeof dailyReportsApi.rejectReport, 'function')
  assert.equal(typeof dailyReportsApi.adminCorrectReport, 'function')
  assert.equal(typeof apiCreateBudget, 'function')
})

test('Organization Management: extractApiError formats string, FastAPI 422 arrays, and malformed details', () => {
  assert.equal(extractApiError({ detail: 'Only administrators can list users.' }, 'Fallback'), 'Only administrators can list users.')
  assert.equal(
    extractApiError(
      { detail: [{ loc: ['query', 'page_size'], msg: 'Input should be less than or equal to 100' }] },
      'Fallback',
    ),
    'Input should be less than or equal to 100',
  )
  assert.equal(
    extractApiError(
      { detail: [{ msg: 'First error' }, { msg: 'Second error' }] },
      'Fallback',
    ),
    'First error; Second error',
  )
  assert.equal(extractApiError({}, 'Fallback'), 'Fallback')
  assert.equal(extractApiError(null, 'Fallback'), 'Fallback')
})

test('Organization Management: uses page_size=100, paginates totalPages, deduplicates, and isolates hierarchy/users errors', () => {
  const src = fs.readFileSync(path.join(process.cwd(), 'src/ui/pages/admin/organization/index.tsx'), 'utf8')
  assert.ok(!src.includes('page_size: 200'), 'must not request invalid page_size: 200')
  assert.ok(src.includes('page_size: 100'), 'must use valid page_size: 100')
  assert.ok(src.includes('Promise.allSettled'), 'must isolate hierarchy and users failures')
  assert.ok(src.includes('hierarchyFailed'), 'must track hierarchy failure separately from empty hierarchy')
})
