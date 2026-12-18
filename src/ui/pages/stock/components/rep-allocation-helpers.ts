import type { EligibleUserOption } from '@/lib/crm/eligible-users'
import type { StockBalanceItem } from '@/lib/inventory/inventory-service'

export function canAllocateToRepRole(role?: string): boolean {
  return role === 'admin' || role === 'business_unit_manager' || role === 'first_line_manager'
}

export function filterEligibleRepRecipients(
  users: EligibleUserOption[],
): EligibleUserOption[] {
  return users.filter((u) => u.role === 'rep')
}

export function filterHealthyWarehouseBatches(
  balances: StockBalanceItem[],
  productId: string,
  warehouseId: string,
): StockBalanceItem[] {
  if (!productId || !warehouseId) return []
  const todayIso = new Date().toISOString().slice(0, 10)
  return balances
    .filter((b) => {
      if (!b.batch_id) return false
      if (b.product_id !== productId || b.warehouse_id !== warehouseId) return false
      if (Number(b.available_quantity ?? 0) <= 0) return false
      if (b.expiry_date && b.expiry_date <= todayIso) return false
      if (b.stock_status === 'expired' || b.stock_status === 'quarantined' || b.stock_status === 'damaged') {
        return false
      }
      return true
    })
    .sort((a, b) => (a.expiry_date || '').localeCompare(b.expiry_date || ''))
}

export function validateRepAllocationDraft(params: {
  repId: string
  warehouseId: string
  productId: string
  quantityInput: string
  reason: string
  availableLimit: number
}): { valid: boolean; quantity: number; error?: string } {
  if (!params.repId) return { valid: false, quantity: 0, error: 'Please select a recipient representative.' }
  if (!params.warehouseId) return { valid: false, quantity: 0, error: 'Please select a source warehouse.' }
  if (!params.productId) return { valid: false, quantity: 0, error: 'Please select a product.' }

  const trimmed = params.quantityInput.trim()
  const qty = Number(trimmed)
  if (!trimmed || !Number.isFinite(qty) || qty <= 0 || !Number.isInteger(qty)) {
    return { valid: false, quantity: 0, error: 'Allocation quantity must be a positive whole integer.' }
  }
  if (qty > params.availableLimit) {
    return {
      valid: false,
      quantity: qty,
      error: `Requested quantity (${qty}) exceeds available warehouse stock (${params.availableLimit}).`,
    }
  }
  if (!params.reason || params.reason.trim().length < 2) {
    return { valid: false, quantity: qty, error: 'Please enter an allocation reason (at least 2 characters).' }
  }
  return { valid: true, quantity: qty }
}
