import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import {
  buildPerformanceKpis,
  getPerformancePeriodBounds,
  rankDistributorPerformance,
  rankProductPerformance,
} from '../src/ui/pages/performance-analytics/components/performance-analytics-helpers'
import type { SalesDistributionReport } from '../src/lib/reports/reports-service'
import type { SellOutSummaryKPIs } from '../src/lib/sell-out/sell-out-service'

test('getPerformancePeriodBounds computes month, quarter, and year start/end dates', () => {
  const ref = new Date('2026-11-18T10:00:00Z')
  assert.deepEqual(getPerformancePeriodBounds('month', ref), {
    start_date: '2026-11-01',
    end_date: '2026-11-18',
  })
  assert.deepEqual(getPerformancePeriodBounds('quarter', ref), {
    start_date: '2026-10-01',
    end_date: '2026-11-18',
  })
  assert.deepEqual(getPerformancePeriodBounds('year', ref), {
    start_date: '2026-01-01',
    end_date: '2026-11-18',
  })
})

test('buildPerformanceKpis distinguishes zero from unavailable/null values', () => {
  const zeroSales: SalesDistributionReport = {
    kpis: {
      total_ordered_amount_egp: '0',
      total_delivered_amount_egp: '0',
      total_ordered_qty: '0',
      total_delivered_qty: '0',
      total_shortage_qty: '0',
      total_damaged_qty: '0',
      fulfillment_rate_pct: null,
      sell_out_gross_qty: '0',
      sell_out_returned_qty: '0',
      sell_out_net_qty: '0',
    },
    items: [],
    by_product: [],
    by_distributor: [],
    generated_at: '2026-12-17T00:00:00Z',
    filters_applied: {},
  }
  const nullSellOut: SellOutSummaryKPIs = {
    total_gross_quantity: 0,
    total_returned_quantity: 0,
    total_net_quantity: 0,
    total_recorded_value_egp: null,
    has_unknown_values: true,
    reporting_distributors_count: 0,
    reporting_warehouses_count: 0,
    reporting_reps_count: 0,
    products_sold_count: 0,
    transactions_count: 0,
  }

  const kpisZero = buildPerformanceKpis(zeroSales, nullSellOut, 'en')
  assert.equal(kpisZero[0].formattedValue, 'EGP 0')
  assert.equal(kpisZero[0].isUnavailable, false)
  assert.equal(kpisZero[1].formattedValue, '0 units')
  assert.equal(kpisZero[1].isUnavailable, false)
  assert.equal(kpisZero[2].formattedValue, '0 units')
  assert.equal(kpisZero[2].isUnavailable, false)
  assert.equal(kpisZero[3].formattedValue, 'Not recorded')
  assert.equal(kpisZero[3].isUnavailable, true)

  const kpisNull = buildPerformanceKpis(null, null, 'en')
  for (const kpi of kpisNull) {
    assert.equal(kpi.isUnavailable, true)
  }
  assert.equal(kpisNull[0].formattedValue, '—')
  assert.equal(kpisNull[1].formattedValue, '—')
  assert.equal(kpisNull[2].formattedValue, '—')
  assert.equal(kpisNull[3].formattedValue, 'Not recorded')
})

test('rankProductPerformance and rankDistributorPerformance sort descending and compute shares', () => {
  const products = rankProductPerformance([
    {
      product_id: 'p1',
      product_name: 'Product A',
      delivered_qty: '10',
      delivered_value_egp: '250',
      sell_out_net_qty: '4',
    },
    {
      product_id: 'p2',
      product_name: 'Product B',
      delivered_qty: '30',
      delivered_value_egp: '750',
      sell_out_net_qty: '12',
    },
  ])
  assert.equal(products[0].product_id, 'p2')
  assert.equal(products[0].sharePct, 75)
  assert.equal(products[1].sharePct, 25)

  const distributors = rankDistributorPerformance([
    {
      distributor_id: 'd1',
      distributor_name: 'Dist A',
      delivered_qty: '10',
      delivered_value_egp: '400',
    },
    {
      distributor_id: 'd2',
      distributor_name: 'Dist B',
      delivered_qty: '20',
      delivered_value_egp: '600',
    },
  ])
  assert.equal(distributors[0].distributor_id, 'd2')
  assert.equal(distributors[0].sharePct, 60)
  assert.equal(distributors[1].sharePct, 40)
})

test('PerformanceAnalyticsPage uses segmented control, EmptyState, and no mock data', () => {
  const source = fs.readFileSync(
    path.resolve('src/ui/pages/performance-analytics/index.tsx'),
    'utf8'
  )
  assert.equal(source.includes('home-range-segmented'), true)
  assert.equal(source.includes('EmptyState'), true)
  assert.equal(source.includes('btn-primary'), false)
  assert.equal(source.includes('mock-data'), false)
})
