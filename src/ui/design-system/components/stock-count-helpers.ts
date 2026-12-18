import type { StockBalanceItem } from '@/lib/inventory/inventory-service'

export interface StockCountBatchOption {
  batchId: string
  batchNumber: string
  expiryDate: string | null
  quantity: number
  availableQuantity: number
  reservedQuantity: number
}

export function extractStockCountBatches(
  balances: StockBalanceItem[],
  productId: string,
  warehouseId: string,
): StockCountBatchOption[] {
  if (!productId || !warehouseId) return []
  const seen = new Set<string>()
  const result: StockCountBatchOption[] = []

  for (const b of balances) {
    if (!b.batch_id || !b.batch_number) continue
    if (b.product_id !== productId || b.warehouse_id !== warehouseId) continue
    if (seen.has(b.batch_id)) continue
    seen.add(b.batch_id)
    result.push({
      batchId: b.batch_id,
      batchNumber: b.batch_number,
      expiryDate: b.expiry_date ?? null,
      quantity: Number(b.quantity ?? 0),
      availableQuantity: Number(b.available_quantity ?? 0),
      reservedQuantity: Number(b.reserved_quantity ?? 0),
    })
  }
  return result
}

export function resolveSystemBookQuantity(
  batches: StockCountBatchOption[],
  selectedBatchId: string,
): number {
  if (!selectedBatchId) return 0
  const found = batches.find((b) => b.batchId === selectedBatchId)
  return found ? found.quantity : 0
}

export function computeStockVariance(
  countedInput: string,
  systemQty: number,
): { valid: boolean; countedQty: number; variance: number } {
  const trimmed = countedInput.trim()
  if (trimmed === '') {
    return { valid: false, countedQty: 0, variance: -systemQty }
  }
  const num = Number(trimmed)
  if (!Number.isFinite(num) || num < 0) {
    return { valid: false, countedQty: 0, variance: -systemQty }
  }
  return {
    valid: true,
    countedQty: num,
    variance: num - systemQty,
  }
}
