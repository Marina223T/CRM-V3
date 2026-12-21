import { test, expect } from '@playwright/test'

const ADMIN_EMAIL = 'admin_e2e@navigen.com'
const ADMIN_PASS = 'AdminPassword123!'
const BUM_EMAIL = 'qabum_e2e@navigen.com'
const BUM_PASS = 'BumPassword123!'

test.describe('Live Browser: Admin Permission Editor & BUM My Profile', () => {
  test('Admin can edit and save BUM Territories permission, and BUM can open and update My Profile', async ({ page }) => {
    const pageErrors: string[] = []
    page.on('pageerror', (err) => {
      pageErrors.push(err.message)
    })

    // 1. Log in as Admin
    await page.goto(process.env.E2E_BASE_URL || '/')
    await page.locator('input[type="email"]').fill(ADMIN_EMAIL)
    await page.locator('input[type="password"]').fill(ADMIN_PASS)
    await page.locator('button[type="submit"]').click()

    // 2. Navigate to Admin -> Users
    const usersNavBtn = page.getByRole('button', { name: /Users/i }).first()
    await expect(usersNavBtn).toBeVisible({ timeout: 15000 })
    await usersNavBtn.click()
    await expect(page.getByText('QA BUM E2E')).toBeVisible({ timeout: 15000 })

    // 3. Open Edit & Permissions for QA BUM E2E
    const userRow = page.locator('div', { hasText: 'qabum_e2e@navigen.com' }).filter({ hasText: 'Edit & Permissions' }).last()
    await userRow.getByRole('button', { name: /Edit & Permissions/i }).click()

    const modal = page.getByRole('dialog')
    await expect(modal).toBeVisible()

    // 4. Verify Territories, Invoices, and Approve & issue invoices are all enabled for Admin to grant to BUM
    const territoriesLabel = modal.locator('label', { hasText: 'Territories' })
    const territoriesCheckbox = territoriesLabel.locator('input[type="checkbox"]')
    const invoicesCheckbox = modal.locator('label', { hasText: /^Invoices$/ }).locator('input[type="checkbox"]')
    const approveInvoicesCheckbox = modal.locator('label', { hasText: 'Approve & issue invoices' }).locator('input[type="checkbox"]')

    await expect(territoriesCheckbox).toBeEnabled()
    await expect(invoicesCheckbox).toBeEnabled()
    await expect(approveInvoicesCheckbox).toBeEnabled()

    const wasChecked = await territoriesCheckbox.isChecked()
    await territoriesCheckbox.click()
    expect(await territoriesCheckbox.isChecked()).toBe(!wasChecked)

    // Grant Invoices + Approve & issue invoices beyond BUM default role
    if (!(await invoicesCheckbox.isChecked())) await invoicesCheckbox.click()
    if (!(await approveInvoicesCheckbox.isChecked())) await approveInvoicesCheckbox.click()

    // 5. Save changes, verify PUT /api/v1/admin/users/{id}/permissions succeeds, and reopen modal to verify persistence
    const [permResp] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/permissions') && r.request().method() === 'PUT'),
      modal.getByRole('button', { name: /Save/i }).click(),
    ])
    expect(permResp.status()).toBe(200)
    await expect(modal).toBeHidden({ timeout: 10000 })

    await userRow.getByRole('button', { name: /Edit & Permissions/i }).click()
    await expect(modal).toBeVisible()
    expect(await modal.locator('label', { hasText: 'Territories' }).locator('input[type="checkbox"]').isChecked()).toBe(!wasChecked)
    expect(await modal.locator('label', { hasText: /^Invoices$/ }).locator('input[type="checkbox"]').isChecked()).toBe(true)
    expect(await modal.locator('label', { hasText: 'Approve & issue invoices' }).locator('input[type="checkbox"]').isChecked()).toBe(true)
    await modal.getByRole('button', { name: /Cancel/i }).click()

    // 6. Log out Admin
    await page.getByRole('button', { name: /Log out|Sign out/i }).first().click()
    const confirmLogout = page.getByRole('dialog').getByRole('button', { name: /Log out|Sign out/i })
    if (await confirmLogout.isVisible().catch(() => false)) {
      await confirmLogout.click()
    }

    // 7. Log in as QA BUM E2E
    await expect(page.locator('input[type="email"]')).toBeVisible({ timeout: 10000 })
    await page.locator('input[type="email"]').fill(BUM_EMAIL)
    await page.locator('input[type="password"]').fill(BUM_PASS)
    await page.locator('button[type="submit"]').click()

    // 8. Verify Sidebar reflects granted vs denied pages
    await expect(page.getByRole('button', { name: /^Invoices & Sell-in$/i }).first()).toBeVisible({ timeout: 15000 })
    const territoriesNavBtn = page.getByRole('button', { name: /^Territories$/i }).first()
    if (!wasChecked) {
      await expect(territoriesNavBtn).toBeVisible()
      await territoriesNavBtn.click()
      await expect(page.getByRole('button', { name: /Back to Admin/i })).toHaveCount(0)
    } else {
      await expect(territoriesNavBtn).toHaveCount(0)
    }
    await expect(page.getByRole('button', { name: /^Users$/i })).toHaveCount(0)
    await expect(page.getByRole('button', { name: /^Audit Log$/i })).toHaveCount(0)

    // 8b. Verify direct URL to Admin-only route does not expose Users management, then return to app root
    const baseUrl = process.env.E2E_BASE_URL || 'http://localhost:3001'
    await page.goto(`${baseUrl}/admin/users`)
    await expect(page.getByText('Add Employee')).toHaveCount(0)
    await page.goto(baseUrl)

    // 9. Open My profile from Sidebar
    const myProfileBtn = page.getByRole('button', { name: /My profile/i })
    await expect(myProfileBtn).toBeVisible({ timeout: 15000 })
    await myProfileBtn.click()

    // 9. Verify ProfilePage opened and displays BUM info
    await expect(page.locator('#profile-role')).toHaveValue('Business Unit Manager', { timeout: 10000 })
    await expect(page.locator('#profile-bu')).toHaveValue('Cardio-Metabolic')
    await expect(page.locator('#profile-region')).toHaveValue('Central')
    await expect(page.locator('#profile-work-email')).toHaveValue(BUM_EMAIL)

    // 10. Update phone and full name, save, reload, and verify persistence
    await page.locator('#profile-full-name').fill('QA BUM E2E Updated')
    await page.locator('#profile-phone').fill('+201009998887')
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/auth/me') && r.request().method() === 'PATCH' && r.status() === 200),
      page.getByRole('button', { name: /Save Changes/i }).click(),
    ])

    await page.reload()
    await page.getByRole('button', { name: /My profile/i }).click({ timeout: 15000 })
    await expect(page.locator('#profile-full-name')).toHaveValue('QA BUM E2E Updated', { timeout: 10000 })
    await expect(page.locator('#profile-phone')).toHaveValue('+201009998887')

    expect(pageErrors).toEqual([])
  })
})
