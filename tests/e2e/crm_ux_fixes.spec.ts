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

test.describe('CRM UX Fixes & Live Mutations E2E', () => {
  test('Modal stays open on outside click and confirms discard when dirty', async () => {
    await clickBtn(page.getByRole('button', { name: /HCPs & HCOs/i }).first())
    await clickBtn(page.getByRole('button', { name: /Add Doctor/i }).first())

    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()

    // Type something to make the form dirty
    await dialog.locator('input').first().fill('Dr. Unsaved Test')

    // Click backdrop (outside dialog) -> modal must remain open!
    await page.getByTestId('modal-backdrop').click({ position: { x: 5, y: 5 }, force: true })
    await expect(dialog).toBeVisible()

    // Press Escape when dirty -> shows Discard changes? banner instead of closing
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('discard-changes-banner')).toBeVisible()

    // Keep editing -> banner disappears, modal stays open with input preserved
    await clickBtn(page.getByTestId('keep-editing-btn'))
    await expect(page.getByTestId('discard-changes-banner')).not.toBeVisible()
    await expect(dialog.locator('input').first()).toHaveValue('Dr. Unsaved Test')

    // Close via X -> Discard -> closes
    await clickBtn(dialog.getByRole('button', { name: /Close/i }))
    await expect(page.getByTestId('discard-changes-banner')).toBeVisible()
    await clickBtn(page.getByTestId('confirm-discard-btn'))
    await expect(dialog).not.toBeVisible()
  })

  test('Add Doctor with new creatable region persists and appears for second doctor', async () => {
    const tag = Date.now().toString().slice(-6)
    const newRegion = `New Valley ${tag}`
    const docName = `Dr. Region ${tag}`

    await clickBtn(page.getByRole('button', { name: /HCPs & HCOs/i }).first())
    await clickBtn(page.getByRole('button', { name: /Add Doctor/i }).first())

    const dialog = page.getByRole('dialog')
    await dialog.locator('input').first().fill(docName)

    // Open creatable region combobox, type new region, click Add "X"
    await clickBtn(page.getByTestId('add-doctor-region-combobox-trigger'))
    await page.getByTestId('add-doctor-region-combobox-search').fill(newRegion)

    const [regRes] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/crm/regions') && r.request().method() === 'POST'),
      clickBtn(page.getByTestId('add-doctor-region-combobox-add-btn')),
    ])
    expect(regRes.status()).toBe(201)

    // Save first doctor
    const [hcpRes] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/crm/hcps') && r.request().method() === 'POST'),
      clickBtn(dialog.getByRole('button', { name: /Save|Add Doctor|Create/i }).last()),
    ])
    expect(hcpRes.status()).toBe(201)
    await expect(page.getByText(docName).first()).toBeVisible({ timeout: 10000 })

    // Open Add Doctor again and confirm the new region appears in the combobox
    await clickBtn(page.getByRole('button', { name: /Add Doctor/i }).first())
    await clickBtn(page.getByTestId('add-doctor-region-combobox-trigger'))
    await page.getByTestId('add-doctor-region-combobox-search').fill(newRegion)
    await expect(page.getByTestId('add-doctor-region-combobox').getByRole('button', { name: newRegion, exact: true })).toBeVisible()
    await expect(page.getByTestId('add-doctor-region-combobox-add-btn')).not.toBeVisible()
    await clickBtn(dialog.getByRole('button', { name: /Close/i }))
  })

  test('Visit Plan create & submit updates list immediately without reload', async () => {
    const tag = Date.now().toString().slice(-6)
    const planTitle = `E2E Plan ${tag}`

    await clickBtn(page.getByRole('button', { name: /Visit plan/i }).first())
    await clickBtn(page.getByRole('button', { name: /New Plan|Create Plan/i }).first())

    await page.getByTestId('visit-plan-title-input').fill(planTitle)

    const hcpSelect = page.getByTestId('visit-plan-hcp-select-0')
    await expect(hcpSelect).toBeVisible()
    await expect(hcpSelect.locator('option').nth(1)).toBeAttached({ timeout: 10000 })
    const firstOpt = await hcpSelect.locator('option').nth(1).getAttribute('value')
    if (firstOpt) {
      await hcpSelect.selectOption(firstOpt)
    }

    const [createRes, submitRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/visit-plans') && r.request().method() === 'POST' && !r.url().includes('/submit')),
      page.waitForResponse((r) => r.url().includes('/api/v1/visit-plans/') && r.url().endsWith('/submit') && r.request().method() === 'POST'),
      clickBtn(page.getByTestId('submit-visit-plan-btn')),
    ])

    expect(createRes.status()).toBe(201)
    expect(submitRes.status()).toBe(200)

    await expect(page.getByTestId('global-toast-success').last()).toBeVisible()
    // Appears in list without page.reload() with Pending status
    await expect(page.getByText(planTitle).first()).toBeVisible({ timeout: 10000 })
    await expect(page.getByText(/Pending/i).first()).toBeVisible()
  })

  test('Budget create & expense record update list immediately without reload', async () => {
    const tag = Date.now().toString().slice(-6)
    const budgetName = `E2E Budget ${tag}`
    const expenseDesc = `E2E Travel ${tag}`

    await clickBtn(page.getByRole('button', { name: /Budgets/i }).first())

    // Create Budget
    await clickBtn(page.getByRole('button', { name: /Allocate Budget|New Budget|Create Budget/i }).first())
    await page.getByTestId('budget-name-input').fill(budgetName)
    await page.getByTestId('budget-amount-input').fill('25000')

    const [budgetRes] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/budgets') && r.request().method() === 'POST'),
      clickBtn(page.getByTestId('submit-budget-btn')),
    ])
    expect(budgetRes.status()).toBe(201)
    await expect(page.getByTestId('global-toast-success').last()).toBeVisible()
    await expect(page.getByText(budgetName).first()).toBeVisible({ timeout: 10000 })

    // Record Expense against that Budget
    await clickBtn(page.getByRole('button', { name: /Record Expense/i }).first())
    const createdJson = await budgetRes.json()
    await page.getByTestId('expense-budget-select').selectOption(createdJson.id)
    await page.getByTestId('expense-amount-input').fill('500')
    await page.getByTestId('expense-desc-input').fill(expenseDesc)

    const [expRes] = await Promise.all([
      page.waitForResponse((r) => r.url().includes(`/api/v1/budgets/${createdJson.id}/expenses`) && r.request().method() === 'POST'),
      clickBtn(page.getByTestId('submit-expense-btn')),
    ])
    expect(expRes.status()).toBe(201)
    await expect(page.getByTestId('global-toast-success').last()).toBeVisible()
    await expect(page.getByText(expenseDesc).first()).toBeVisible({ timeout: 10000 })
  })
})
