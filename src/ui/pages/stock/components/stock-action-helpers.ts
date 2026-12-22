export interface TransferValidationResult {
  valid: boolean
  error?: string
}

export function validateTransferWarehouses(
  sourceWarehouseId: string,
  destinationWarehouseId: string,
): TransferValidationResult {
  if (!sourceWarehouseId || !destinationWarehouseId) {
    return {
      valid: false,
      error: 'Both source and destination warehouses are required',
    }
  }
  if (sourceWarehouseId === destinationWarehouseId) {
    return {
      valid: false,
      error: 'Source and destination warehouses cannot be the same',
    }
  }
  return { valid: true }
}

export function resolveDefaultTransferWarehouses(
  warehouses: Array<{ id: string }>,
): { sourceWarehouseId: string; destinationWarehouseId: string } {
  const sourceWarehouseId = warehouses[0]?.id || ''
  const destinationWarehouseId =
    warehouses.find((w) => w.id !== sourceWarehouseId)?.id || ''
  return { sourceWarehouseId, destinationWarehouseId }
}
