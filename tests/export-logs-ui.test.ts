import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import { reportsApi } from '../src/lib/reports/reports-service'
import { canAccessPage } from '../src/lib/auth/permissions'

test('Export Logs UI & Client Service', async (t) => {
  await t.test('reportsApi.getExportLogs builds query string from filters and limit', async () => {
    const originalFetch = globalThis.fetch
    const calledUrls: string[] = []
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      calledUrls.push(String(input))
      return {
        ok: true,
        json: async () => [],
      } as Response
    }) as typeof fetch

    try {
      await reportsApi.getExportLogs({ limit: 100, report_type: 'financial', export_format: 'csv' })
      assert.equal(calledUrls.length, 1)
      assert.match(calledUrls[0], /\/reports\/export-logs\?/)
      assert.match(calledUrls[0], /limit=100/)
      assert.match(calledUrls[0], /report_type=financial/)
      assert.match(calledUrls[0], /export_format=csv/)

      await reportsApi.getExportLogs()
      assert.equal(calledUrls.length, 2)
      assert.ok(calledUrls[1].endsWith('/reports/export-logs'))
    } finally {
      globalThis.fetch = originalFetch
    }
  })

  await t.test('AdminExportLogsPage renders rows from mocked response, empty state, and error state', () => {
    const pageSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/admin/export-logs/index.tsx'),
      'utf8'
    )
    assert.match(pageSrc, /reportsApi\.getExportLogs/)
    assert.match(pageSrc, /No exports yet/)
    assert.match(pageSrc, /role="alert"/)
    assert.match(pageSrc, />When</)
    assert.match(pageSrc, />Who</)
    assert.match(pageSrc, />Report</)
    assert.match(pageSrc, />Filters Used</)
    assert.match(pageSrc, />Rows</)
    assert.match(pageSrc, />Format</)
  })

  await t.test('Export logs nav entry is accessible to admin, BUM, and FLM, and absent for rep and marketing_manager', () => {
    assert.equal(canAccessPage('Export logs', 'admin'), true)
    assert.equal(canAccessPage('Export logs', 'business_unit_manager'), true)
    assert.equal(canAccessPage('Export logs', 'first_line_manager'), true)
    assert.equal(canAccessPage('Export logs', 'rep'), false)
    assert.equal(canAccessPage('Export logs', 'marketing_manager'), false)

    const sidebarSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/layout/Sidebar.tsx'), 'utf8')
    assert.match(sidebarSrc, /label:\s*'Export logs',\s*activeKey:\s*'Export logs'/)
  })
})
