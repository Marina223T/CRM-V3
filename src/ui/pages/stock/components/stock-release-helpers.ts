export function pluralizeUnit(unit: string, qty: number): string {
  const clean = unit.trim() || 'unit'
  if (qty === 1 || clean.endsWith('s')) return clean
  return `${clean}s`
}

export function formatPackagingConversion(
  enteredQty: number,
  enteredUnit: string,
  conversionFactor: number,
  baseUnit: string,
): string {
  if (!Number.isFinite(enteredQty) || enteredQty <= 0) {
    return `0 ${pluralizeUnit(enteredUnit, 0)} = 0 ${pluralizeUnit(baseUnit, 0)}`
  }
  const factor = Number.isFinite(conversionFactor) && conversionFactor > 0 ? conversionFactor : 1
  const baseQty = enteredQty * factor
  const enteredLabel = pluralizeUnit(enteredUnit, enteredQty)
  const baseLabel = pluralizeUnit(baseUnit, baseQty)
  return `${enteredQty} ${enteredLabel} = ${baseQty} ${baseLabel}`
}

export interface ReleaseDraftValidation {
  valid: boolean
  enteredQuantity: number
  baseQuantity: number
  error?: string
}

export function validateStockReleaseDraft(input: {
  mode: 'warehouse_to_bum' | 'bum_to_rep'
  targetUserId: string
  sourceWarehouseId?: string
  productId: string
  batchId: string
  quantityInput: string
  enteredUnit: string
  conversionFactor: number
  baseUnit: string
  availableBaseQuantity: number
  month: string
  reason: string
}): ReleaseDraftValidation {
  if (input.mode === 'warehouse_to_bum' && !input.sourceWarehouseId) {
    return { valid: false, enteredQuantity: 0, baseQuantity: 0, error: 'Source warehouse is required' }
  }
  if (!input.targetUserId) {
    return {
      valid: false,
      enteredQuantity: 0,
      baseQuantity: 0,
      error: input.mode === 'warehouse_to_bum' ? 'Target Business Unit Manager is required' : 'Target representative is required',
    }
  }
  if (!input.productId || !input.batchId) {
    return { valid: false, enteredQuantity: 0, baseQuantity: 0, error: 'Product and batch or unbatched stock are required' }
  }
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(input.month.trim())) {
    return { valid: false, enteredQuantity: 0, baseQuantity: 0, error: 'Month must be in YYYY-MM format' }
  }
  const enteredQuantity = Number(input.quantityInput)
  if (!Number.isFinite(enteredQuantity) || enteredQuantity <= 0) {
    return {
      valid: false,
      enteredQuantity: 0,
      baseQuantity: 0,
      error: `Quantity (${input.enteredUnit}) must be greater than zero`,
    }
  }
  const factor = Number.isFinite(input.conversionFactor) && input.conversionFactor > 0 ? input.conversionFactor : 1
  const baseQuantity = enteredQuantity * factor
  if (!Number.isInteger(baseQuantity)) {
    return {
      valid: false,
      enteredQuantity,
      baseQuantity,
      error: `Quantity in ${pluralizeUnit(input.enteredUnit, enteredQuantity)} must convert to a whole number of ${pluralizeUnit(input.baseUnit, 2)}`,
    }
  }
  const availInEnteredUnit = input.availableBaseQuantity / factor
  if (baseQuantity > input.availableBaseQuantity) {
    return {
      valid: false,
      enteredQuantity,
      baseQuantity,
      error: `Insufficient available stock: ${availInEnteredUnit} ${pluralizeUnit(input.enteredUnit, availInEnteredUnit)} available, requested ${enteredQuantity} ${pluralizeUnit(input.enteredUnit, enteredQuantity)}`,
    }
  }
  if (input.reason.trim().length < 2) {
    return { valid: false, enteredQuantity, baseQuantity, error: 'Reason must be at least 2 characters' }
  }
  return { valid: true, enteredQuantity, baseQuantity }
}
