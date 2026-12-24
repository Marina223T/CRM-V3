import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('Auth logout & notification polling guards', () => {
  it('AuthProvider clears user state immediately in handleSignOut before awaiting logout API', () => {
    const src = fs.readFileSync(path.resolve('src/lib/auth/AuthProvider.tsx'), 'utf8')
    const idx = src.indexOf('const handleSignOut')
    assert.ok(idx !== -1)
    const block = src.slice(idx, idx + 160)
    const setNullIdx = block.indexOf('setUser(null)')
    const awaitLogoutIdx = block.indexOf('await authService.signOut()')
    assert.ok(setNullIdx !== -1 && awaitLogoutIdx !== -1)
    assert.ok(setNullIdx < awaitLogoutIdx, 'setUser(null) must run before await authService.signOut()')
  })

  it('App.tsx gates unread-count polling on user?.id and resets count on logout', () => {
    const src = fs.readFileSync(path.resolve('src/ui/App.tsx'), 'utf8')
    assert.ok(src.includes('enabled: Boolean(user?.id)'), 'unread-count useLiveResource must be gated by user?.id')
    assert.ok(src.includes("setUnreadCountRes({ unread_count: 0 })"), 'logout handler must clear stale unread count')
    assert.ok(src.includes('user?.id ? (unreadCountRes?.unread_count ?? 0) : 0'))
  })

  it('live-client.ts scopes mutations by domain without broadcasting wildcard *', () => {
    const src = fs.readFileSync(path.resolve('src/lib/api/live-client.ts'), 'utf8')
    assert.ok(!src.includes("'*' as DataDomain"), 'must not broadcast wildcard * on every mutation')
    assert.ok(src.includes("if (path.includes('/notifications')) return ['notifications']"))
    assert.ok(src.includes("if (path.includes('/daily-reports'))"))
    assert.ok(src.includes("if (path.includes('/returns'))"))
  })

  it('App.tsx pushState preserves search query and #page= hash on navigation and reload', () => {
    const src = fs.readFileSync(path.resolve('src/ui/App.tsx'), 'utf8')
    assert.ok(!src.includes("pushState({ page: active }, '', window.location.pathname)"), 'must not strip hash/search on pushState')
    assert.ok(src.includes('`${window.location.pathname}${window.location.search}${targetHash}`'))
  })

  it('StockActionModal resets qtyInput cleanly and ProductDetailModal closes category dropdown on outside click', () => {
    const stockSrc = fs.readFileSync(path.resolve('src/ui/pages/stock/components/StockActionModal.tsx'), 'utf8')
    assert.ok(stockSrc.includes('step="any"'), 'quantity input must allow natural/decimal input')
    assert.ok(stockSrc.includes("setQtyInput(actionType === 'adjustment' ? '0' : '100')"))
    const prodSrc = fs.readFileSync(path.resolve('src/ui/pages/admin/products/components/ProductDetailModal.tsx'), 'utf8')
    assert.ok(prodSrc.includes('categoryBoxRef'))
    assert.ok(prodSrc.includes("document.addEventListener('mousedown', handlePointerDown)"))
  })

  it('NewVisitWizard submits joint_rep_id and TerritoryFormDrawer keys reset on territory?.id', () => {
    const wizSrc = fs.readFileSync(path.resolve('src/ui/pages/visits/components/NewVisitWizard.tsx'), 'utf8')
    assert.ok(wizSrc.includes('joint_rep_id: isDoubleVisit && jointRepId ? jointRepId : null'))
    assert.ok(wizSrc.includes('fetchEligibleParticipants()'))
    const terrSrc = fs.readFileSync(path.resolve('src/ui/pages/admin/territories/components/TerritoryFormDrawer.tsx'), 'utf8')
    assert.ok(terrSrc.includes('[territory?.id, defaultLevel, defaultParentId, isOpen]'))
    const appSrc = fs.readFileSync(path.resolve('src/ui/App.tsx'), 'utf8')
    assert.ok(appSrc.includes("onNewVisit={() => open('new visit')}"), 'DailyReportPage Log Visit must open new visit wizard')
    assert.ok(appSrc.includes("onAddDoctor={() => open('add doctor')}"), 'DailyReportPage Add Doctor must open add doctor drawer')
  })
})
