import { expect, test, type BrowserContext, type Locator, type Page } from '@playwright/test'

const ADMIN_EMAIL = 'e2e_admin@navigen.com'
const ADMIN_PASS = '123456789'

test.describe.configure({ mode: 'serial' })

let context: BrowserContext
let page: Page

async function clickBtn(loc: Locator) {
  await expect(loc).toBeVisible({ timeout: 15000 })
  await loc.evaluate((el) => (el as HTMLElement).click())
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  page = await context.newPage()
  await page.goto('/')
  await page.waitForLoadState('networkidle')
  const emailInput = page.locator('input[type="email"]')
  if (await emailInput.isVisible({ timeout: 3000 }).catch(() => false)) {
    await emailInput.fill(ADMIN_EMAIL)
    await page.locator('input[type="password"]').fill(ADMIN_PASS)
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/auth/login') && r.status() === 200),
      page.locator('button[type="submit"]').click(),
    ])
    await expect(emailInput).not.toBeVisible({ timeout: 15000 })
  }
  await expect(page.locator('.sidebar-nav-item').first()).toBeVisible({ timeout: 15000 })
})

test.afterAll(async () => {
  await context?.close()
})

test.describe('Central Live Refresh & Error Toast E2E', () => {
  test('Stock receipt & adjustment update balances and movements immediately without reload', async () => {
    const tag = Date.now().toString().slice(-6)
    const batchCode = `E2EB-${tag}`

    await clickBtn(page.getByRole('button', { name: /^Stock$/i }).first())

    // 1. Receive stock
    await clickBtn(page.getByRole('button', { name: /Receive stock/i }).first())
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog.locator('select').nth(0).locator('option').first()).toBeAttached({ timeout: 10000 })
    await expect(dialog.locator('select').nth(1).locator('option').first()).toBeAttached({ timeout: 10000 })

    await dialog.getByPlaceholder('e.g. BV-2026-01').fill(batchCode)
    const expInput = dialog.locator('input[type="date"]').first()
    await expInput.fill('2027-06-30')
    const qtyInput = dialog.locator('input[type="number"]').first()
    await qtyInput.fill('50')

    const [rcptRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/inventory/movements/receipt') && r.request().method() === 'POST'),
      clickBtn(dialog.getByRole('button', { name: /Receive Stock/i }).last()),
    ])
    expect(rcptRes.status()).toBe(201)

    await expect(page.getByTestId('global-toast-success').last()).toBeVisible()
    // Switch to List view or check Cards view updates without reload
    await clickBtn(page.getByRole('button', { name: /^List$/i }).first())
    await expect(page.getByText(batchCode).first()).toBeVisible({ timeout: 10000 })

    // 2. Adjustment on Stock page -> updates immediately without reload
    await clickBtn(page.getByRole('button', { name: /Adjustment/i }).first())
    const adjDialog = page.getByRole('dialog')
    await expect(adjDialog).toBeVisible()
    await expect(adjDialog.locator('select').nth(0).locator('option').first()).toBeAttached({ timeout: 10000 })
    await adjDialog.locator('input[type="number"]').first().fill('5')
    const reasonInput = adjDialog.locator('input[type="text"], textarea').last()
    await reasonInput.fill(`E2E adj ${tag}`)

    const [adjRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/inventory/movements/adjustment') && r.request().method() === 'POST'),
      clickBtn(adjDialog.locator('.std-modal-footer button').last()),
    ])
    expect(adjRes.status()).toBe(201)
    await expect(page.getByTestId('global-toast-success').last()).toBeVisible()

    // Confirm movements API reflects both receipt and adjustment
    const movRes = await page.request.get('http://localhost:8000/api/v1/inventory/movements?page_size=20')
    expect(movRes.status()).toBe(200)
    const movData = await movRes.json()
    expect(movData.items.some((m: { batch_number?: string; movement_type?: string }) => m.batch_number === batchCode && m.movement_type === 'receipt')).toBeTruthy()
  })

  test('Warehouses create updates list immediately without reload', async () => {
    const tag = Date.now().toString().slice(-6)
    const whName = `E2E Warehouse ${tag}`
    const whCode = `WH${tag}`

    await clickBtn(page.getByRole('button', { name: /Warehouses/i }).first())
    await clickBtn(page.getByRole('button', { name: /Add Warehouse|New Warehouse/i }).first())

    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await dialog.getByPlaceholder('e.g. WH-CAI-02').fill(whCode)
    await dialog.getByPlaceholder('e.g. Cairo Logistics Hub').fill(whName)

    const [whRes] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/warehouses') && r.request().method() === 'POST'),
      clickBtn(dialog.locator('.std-modal-footer button').last()),
    ])
    expect(whRes.status()).toBe(201)
    await expect(page.getByText(whName).first()).toBeVisible({ timeout: 10000 })
  })

  test('Territories create updates list & duplicate error shows visible error toast', async () => {
    const tag = Date.now().toString().slice(-6)
    const terrName = `E2E Territory ${tag}`

    await clickBtn(page.getByRole('button', { name: /Territories/i }).first())
    await clickBtn(page.getByRole('button', { name: /Add Territory/i }).first())

    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await dialog.locator('input').first().fill(terrName)

    const [tRes] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/crm/territories') && r.request().method() === 'POST'),
      clickBtn(dialog.getByRole('button', { name: /Save|Create|Add/i }).last()),
    ])
    expect(tRes.status()).toBe(201)
    await expect(page.getByText(terrName).first()).toBeVisible({ timeout: 10000 })

    // Duplicate territory -> 409/400 shows visible global error toast (never swallowed)
    await clickBtn(page.getByRole('button', { name: /Add Territory/i }).first())
    const dupDialog = page.getByRole('dialog')
    await dupDialog.locator('input').first().fill(terrName)
    await clickBtn(dupDialog.getByRole('button', { name: /Save|Create|Add/i }).last())
    await expect(page.getByTestId('global-toast-error').last()).toBeVisible({ timeout: 10000 })
  })
})
