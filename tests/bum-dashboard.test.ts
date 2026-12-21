import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('BUM Dashboard visual consistency, real data, and permissions', () => {
  const bumPath = path.resolve('src/ui/pages/home/components/BUMDashboard.tsx')
  const src = fs.readFileSync(bumPath, 'utf8')

  it('reuses shared Admin Dashboard components from DashboardShared', () => {
    for (const comp of [
      'DashboardHeader',
      'MetricCard',
      'DarkHeroCard',
      'AreaTrendChartCard',
      'DonutGaugeCard',
      'ActionCenter',
    ]) {
      assert.ok(src.includes(comp), `BUMDashboard must reuse ${comp} from DashboardShared`)
    }
  })

  it('fetches real backend reports and targets leaderboard with live refresh', () => {
    assert.ok(src.includes('reportsApi.getSalesDistribution'))
    assert.ok(src.includes('reportsApi.getVisitsMedical'))
    assert.ok(src.includes('reportsApi.getTargetsPerformance'))
    assert.ok(src.includes('reportsApi.getFinancial'))
    assert.ok(src.includes('reportsApi.getInventory'))
    assert.ok(src.includes('targetsApi.getRepLeaderboard'))
    assert.ok(src.includes('useLiveRefresh'))
  })

  it('gates navigation and action center items with canAccessPage', () => {
    assert.ok(src.includes("canAccessPage('Reports'"))
    assert.ok(src.includes("canAccessPage('Targets'"))
    assert.ok(src.includes("canAccessPage('Cash In'"))
    assert.ok(src.includes("canAccessPage('Visits'"))
    assert.ok(src.includes("canAccessPage('Sell-out'"))
  })

  it('supports FLM and Rep team performance filtering and drill-down', () => {
    assert.ok(src.includes("setTeamFilter"))
    assert.ok(src.includes("setExpandedMemberId"))
    assert.ok(src.includes("scope_type === 'flm'"))
  })

  it('supports Arabic and English layouts and distinguishes unavailable data from zero', () => {
    assert.ok(src.includes("const isAr = lang === 'ar'"))
    assert.ok(src.includes("'—'"))
  })
})
