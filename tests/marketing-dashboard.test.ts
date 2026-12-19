import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

const DASHBOARD_PATH = path.resolve(
  process.cwd(),
  'src/ui/pages/home/components/MarketingDashboard.tsx',
)

describe('MarketingDashboard role scoping and section resilience', () => {
  it('1. does not request unauthorized visits-medical report or blank page on 403', () => {
    const src = fs.readFileSync(DASHBOARD_PATH, 'utf8')
    assert.equal(
      src.includes('getVisitsMedical'),
      false,
      'MarketingDashboard must not call getVisitsMedical (403 for marketing_manager)',
    )
    assert.equal(
      src.includes('setUnauthorized(true)'),
      false,
      'MarketingDashboard must not switch the whole page to unauthorized on a single section error',
    )
  })

  it('2. loads sales and inventory with real numbers and degrades a single failing section', async () => {
    const mod = await import('@/ui/pages/home/components/marketing-dashboard-helpers')
    assert.equal(typeof mod.loadMarketingDashboardData, 'function')

    const mockApi = {
      getSalesDistribution: async () => ({
        kpis: {
          total_delivered_amount_egp: '12500.50',
          sell_out_net_qty: '42',
        },
        by_product: [
          {
            product_id: 'p1',
            product_name: 'Prod A',
            delivered_qty: '10',
            delivered_value_egp: '12500.50',
          },
        ],
      }),
      getInventory: async () => ({
        kpis: {
          near_expiry_stock_base_units: '15',
        },
      }),
    }

    const ok = await mod.loadMarketingDashboardData(mockApi as any, {
      start_date: '2026-12-01',
      end_date: '2026-12-19',
    })
    assert.equal(ok.salesError, null)
    assert.equal(ok.inventoryError, null)
    assert.equal(ok.salesReport?.kpis.total_delivered_amount_egp, '12500.50')
    assert.equal(ok.inventoryReport?.kpis.near_expiry_stock_base_units, '15')

    const partialFailApi = {
      getSalesDistribution: mockApi.getSalesDistribution,
      getInventory: async () => {
        throw new Error('Inventory service unavailable')
      },
    }
    const partial = await mod.loadMarketingDashboardData(partialFailApi as any, {
      start_date: '2026-12-01',
      end_date: '2026-12-19',
    })
    assert.equal(partial.salesError, null)
    assert.equal(partial.salesReport?.kpis.total_delivered_amount_egp, '12500.50')
    assert.equal(partial.inventoryReport, null)
    assert.ok(partial.inventoryError)
  })
})
