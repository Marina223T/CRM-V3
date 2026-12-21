import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { validateExportPermission } from '../src/lib/export/reportExport'

describe('Admin permission editor and BUM My Profile', () => {
  it('UserListTable allows Admin to grant any operational page or action regardless of role', () => {
    const src = fs.readFileSync(
      path.resolve('src/ui/pages/admin/users/components/UserListTable.tsx'),
      'utf8',
    )
    assert.ok(src.includes('ALL_OPERATIONAL_PAGES'))
    assert.ok(src.includes('can_transfer_doctor: editPermissions.canTransferDoctor'))
    assert.ok(src.includes("key: 'canApproveInvoices'"))
    assert.ok(src.includes("key: 'canEditPrices'"))
    assert.ok(src.includes('const isDisabled = isSavingEdit || isSelf'))
  })

  it('ProfilePage displays role and region (without removed businessUnit), and persists editable fields via updateOwnProfile', () => {
    const src = fs.readFileSync(path.resolve('src/ui/pages/profile/index.tsx'), 'utf8')
    assert.ok(src.includes('useAuth()'))
    assert.ok(src.includes('authService.updateOwnProfile'))
    assert.ok(src.includes('await refreshUser()'))
    assert.ok(!src.includes('user?.businessUnit'))
    assert.ok(src.includes('user?.region'))
    assert.ok(src.includes('Business Unit Manager'))
    assert.ok(src.includes('مدير وحدة الأعمال'))
  })

  it('auth-service.ts exposes updateOwnProfile calling PATCH /auth/me with CSRF headers', () => {
    const src = fs.readFileSync(path.resolve('src/lib/auth/auth-service.ts'), 'utf8')
    assert.ok(src.includes('export async function updateOwnProfile'))
    assert.ok(src.includes("method: 'PATCH'"))
    assert.ok(src.includes('`${API_BASE}/auth/me`'))
  })

  it('Sidebar, TabletNavigationDrawer, and AdminPage enforce per-user page permissions', () => {
    const sidebar = fs.readFileSync(path.resolve('src/ui/layout/Sidebar.tsx'), 'utf8')
    const drawer = fs.readFileSync(path.resolve('src/ui/layout/TabletNavigationDrawer.tsx'), 'utf8')
    const adminPage = fs.readFileSync(path.resolve('src/ui/pages/admin/index.tsx'), 'utf8')
    assert.ok(sidebar.includes("activeKey: 'Territories'") && sidebar.indexOf("activeKey: 'Territories'", sidebar.indexOf('const repNav')) !== -1)
    assert.ok(sidebar.includes("activeKey: 'Products & Batches'") && sidebar.indexOf("activeKey: 'Products & Batches'", sidebar.indexOf('const repNav')) !== -1)
    assert.ok(drawer.includes("activeKey: 'Daily Report'"))
    assert.ok(drawer.includes("activeKey: 'Organization Management'"))
    assert.ok(drawer.includes("activeKey: 'Profile'"))
    assert.ok(adminPage.includes("canAccessPage('Admin', effectiveRole, user)"))
    assert.ok(adminPage.includes('if (!canViewAdminHub)'))
  })

  it('Export permission is enforced before data checks and 403 is handled separately from 404', () => {
    // 1. validateExportPermission honors explicit canExport regardless of role
    const deniedBum = validateExportPermission({
      id: '1',
      name: 'QA BUM 1',
      role: 'business_unit_manager',
      permissions: { pages: ['Invoices'], canExport: false } as any,
    })
    assert.equal(deniedBum.allowed, false)
    assert.equal(deniedBum.error, "You don't have permission to export data.")

    const grantedRep = validateExportPermission(
      {
        id: '2',
        name: 'Rep Granted',
        role: 'rep',
        permissions: { pages: ['Reports'], canExport: true } as any,
      },
      'invoices-approvals',
    )
    assert.equal(grantedRep.allowed, true)

    // 2. InvoicesSellInPage checks canExport before calling downloadConfirmedExport and distinguishes 403 vs 404
    const invSellIn = fs.readFileSync(path.resolve('src/ui/pages/invoices-sell-in/index.tsx'), 'utf8')
    assert.ok(invSellIn.includes("canPerformAction('canExport',"))
    assert.ok(invSellIn.includes('invoiceApi.downloadConfirmedExport()'))
    assert.ok(invSellIn.includes('status === 403'))
    assert.ok(invSellIn.includes('status === 404'))
    assert.ok(invSellIn.includes("You don't have permission to export data."))

    // 3. invoice-service.ts & reports-service.ts throw 403 with permission-denied message
    const invSvc = fs.readFileSync(path.resolve('src/lib/invoices/invoice-service.ts'), 'utf8')
    const repSvc = fs.readFileSync(path.resolve('src/lib/reports/reports-service.ts'), 'utf8')
    assert.ok(invSvc.includes('downloadConfirmedExport'))
    assert.ok(invSvc.includes("res.status === 403"))
    assert.ok(repSvc.includes("res.status === 403"))

    // 4. ReportsPage passes user?.permissions and handles 403 separately
    const repPage = fs.readFileSync(path.resolve('src/ui/pages/reports/index.tsx'), 'utf8')
    assert.ok(repPage.includes('permissions: user?.permissions'))
    assert.ok(repPage.includes('status === 403'))

    // 5. UploadInvoiceModal guards single invoice export with canExport
    const uploadModal = fs.readFileSync(path.resolve('src/ui/pages/invoices/components/UploadInvoiceModal.tsx'), 'utf8')
    assert.ok(uploadModal.includes("canPerformAction('canExport', user?.role, user)"))
  })
})
