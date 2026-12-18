import type { StockBalanceItem } from '@/lib/inventory/inventory-service'

export interface WarehouseBatchSummary {
  batchId: string
  batchNumber: string
  expiryDate: string | null
  quantity: number
  availableQuantity: number
  reservedQuantity: number
  status: 'Healthy' | 'Low stock' | 'Critical' | 'Expired'
}

export interface WarehouseProductSummary {
  productId: string
  productCode: string
  productName: string
  category: string
  totalQuantity: number
  totalAvailableQuantity: number
  minThreshold: number
  status: 'Healthy' | 'Low stock' | 'Critical' | 'Overstocked'
  batches: WarehouseBatchSummary[]
}

function mapStockStatus(raw: string): 'Healthy' | 'Low stock' | 'Critical' | 'Overstocked' {
  const s = (raw || '').toLowerCase()
  if (s === 'critical' || s === 'out_of_stock' || s === 'expired') return 'Critical'
  if (s === 'low' || s === 'low_stock') return 'Low stock'
  if (s === 'overstocked') return 'Overstocked'
  return 'Healthy'
}

function mapBatchStatus(raw: string): 'Healthy' | 'Low stock' | 'Critical' | 'Expired' {
  const s = (raw || '').toLowerCase()
  if (s === 'expired') return 'Expired'
  if (s === 'critical' || s === 'out_of_stock') return 'Critical'
  if (s === 'low' || s === 'low_stock') return 'Low stock'
  return 'Healthy'
}

export function groupWarehouseBalancesByProduct(
  items: StockBalanceItem[],
  warehouseId?: string,
): WarehouseProductSummary[] {
  const scoped = warehouseId ? items.filter((b) => b.warehouse_id === warehouseId) : items
  const byProduct = new Map<string, StockBalanceItem[]>()

  for (const row of scoped) {
    const key = row.product_id || row.product_code || row.product_name
    const arr = byProduct.get(key)
    if (arr) {
      arr.push(row)
    } else {
      byProduct.set(key, [row])
    }
  }

  const summaries: WarehouseProductSummary[] = []
  for (const [productId, rows] of byProduct.entries()) {
    const batchRows = rows.filter((r) => Boolean(r.batch_id))
    const authoritativeRows = batchRows.length > 0 ? batchRows : rows

    const first = authoritativeRows[0]
    let totalQuantity = 0
    let totalAvailableQuantity = 0
    let minThreshold = 0
    let worstStatus: WarehouseProductSummary['status'] = 'Healthy'
    const batches: WarehouseBatchSummary[] = []

    for (const r of authoritativeRows) {
      const qty = Number(r.quantity ?? 0)
      const avail = Number(r.available_quantity ?? 0)
      totalQuantity += qty
      totalAvailableQuantity += avail
      minThreshold = Math.max(minThreshold, Number(r.min_threshold ?? 0))

      const st = mapStockStatus(r.stock_status)
      if (st === 'Critical') worstStatus = 'Critical'
      else if (st === 'Low stock' && worstStatus !== 'Critical') worstStatus = 'Low stock'

      if (r.batch_id) {
        batches.push({
          batchId: r.batch_id,
          batchNumber: r.batch_number || r.batch_id,
          expiryDate: r.expiry_date ?? null,
          quantity: qty,
          availableQuantity: avail,
          reservedQuantity: Number(r.reserved_quantity ?? 0),
          status: mapBatchStatus(r.stock_status),
        })
      }
    }

    summaries.push({
      productId,
      productCode: first.product_code || '',
      productName: first.product_name || first.product_code || 'Unnamed Product',
      category: first.product_category || 'General',
      totalQuantity,
      totalAvailableQuantity,
      minThreshold,
      status: worstStatus,
      batches,
    })
  }

  return summaries
}
