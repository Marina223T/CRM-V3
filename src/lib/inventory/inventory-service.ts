/**
 * Navigen Distribution Suite — Warehouse & Inventory Client Services
 * Connects directly to PostgreSQL /api/v1/warehouses and /api/v1/inventory endpoints.
 */

import { API_BASE } from '@/lib/api/base-url'
import { formatValidationDetail } from '@/lib/feedback/mutation-feedback'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function csrfHeaders(): Record<string, string> {
  const csrf = getCsrfToken()
  return csrf ? { 'X-CSRF-Token': csrf } : {}
}

async function apiRequest<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...csrfHeaders(),
      ...options.headers,
    },
  })

  if (!res.ok) {
    let errorDetail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data.detail) {
        errorDetail = formatValidationDetail(data.detail, errorDetail)
      }
    } catch {
      // Non-JSON response
    }
    throw new Error(errorDetail)
  }

  if (res.status === 204) {
    return {} as T
  }

  return res.json()
}

// ─── Interfaces ─────────────────────────────────────────────────────────────

export interface WarehouseItem {
  id: string
  code: string
  name: string
  name_ar?: string | null
  warehouse_type: string
  status: string
  area?: string | null
  area_ar?: string | null
  governorate?: string | null
  governorate_ar?: string | null
  address?: string | null
  address_ar?: string | null
  capacity_units: number
  temperature_type?: string | null
  phone?: string | null
  email?: string | null
  notes?: string | null
  manager_id?: string | null
  manager_name?: string | null
  is_active: boolean
  created_at: string
  updated_at: string
  total_products_count?: number
  total_units_stored?: number
}

export interface WarehouseUserAssignmentItem {
  id: string
  warehouse_id: string
  user_id: string
  user_name?: string | null
  user_email?: string | null
  user_role?: string | null
  role_in_warehouse: string
  assigned_at: string
}

export interface WarehouseDetail extends WarehouseItem {
  user_assignments: WarehouseUserAssignmentItem[]
}

export interface WarehouseListResponse {
  items: WarehouseItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface StockBalanceItem {
  id: string
  warehouse_id: string
  warehouse_name: string
  warehouse_code: string
  product_id: string
  product_name: string
  product_code: string
  product_category?: string | null
  batch_id?: string | null
  batch_number?: string | null
  expiry_date?: string | null
  quantity: number
  reserved_quantity: number
  quarantine_quantity?: number
  damaged_quantity?: number
  available_quantity: number
  base_unit: string
  min_threshold: number
  stock_status: string
  updated_at: string
}

export interface StockMovementItem {
  id: string
  movement_type: string
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id?: string | null
  batch_number?: string | null
  source_warehouse_id?: string | null
  source_warehouse_name?: string | null
  destination_warehouse_id?: string | null
  destination_warehouse_name?: string | null
  package_quantity: number
  quantity: number
  base_unit: string
  is_reversed: boolean
  reversal_movement_id?: string | null
  reversed_movement_id?: string | null
  reference_number?: string | null
  reason?: string | null
  notes?: string | null
  actor_id: string
  actor_name?: string | null
  created_at: string
}

export interface WarehouseTransferItem {
  id: string
  transfer_number: string
  source_warehouse_id: string
  source_warehouse_name: string
  destination_warehouse_id: string
  destination_warehouse_name: string
  product_id: string
  product_name: string
  product_code: string
  batch_id?: string | null
  batch_number?: string | null
  package_quantity: number
  quantity: number
  base_unit: string
  status: string
  reason?: string | null
  notes?: string | null
  created_by_id: string
  created_by_name?: string | null
  created_at: string
  posted_at?: string | null
}

export interface ProductStockSummary {
  product_id: string
  product_code: string
  product_name: string
  product_name_ar?: string | null
  category_name?: string | null
  total_stock: number
  base_unit: string
  warehouses_breakdown: Array<{
    warehouse_id: string
    warehouse_name: string
    warehouse_code: string
    quantity: number
    reserved_quantity: number
    available_quantity: number
    base_unit: string
  }>
}

export interface ReconciliationReport {
  total_checked: number
  discrepancies_count: number
  items: Array<{
    warehouse_id: string
    warehouse_name: string
    product_id: string
    product_name: string
    batch_id?: string | null
    batch_number?: string | null
    materialized_balance: number
    ledger_derived_balance: number
    discrepancy: number
    is_balanced: boolean
  }>
}

export interface RepStockBalanceItem {
  id: string
  rep_id: string
  rep_name?: string | null
  rep_email?: string | null
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id: string | null
  batch_number?: string | null
  expiry_date?: string | null
  quantity: number
  reserved_quantity: number
  available_quantity: number
  base_unit: string
  updated_at: string
}

export interface RepStockAllocationItem {
  id: string
  allocation_number: string
  rep_id: string
  rep_name?: string | null
  allocated_by_id: string
  allocated_by_name?: string | null
  source_warehouse_id: string
  source_warehouse_name?: string | null
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id: string | null
  batch_number?: string | null
  expiry_date?: string | null
  stock_movement_id: string
  quantity: number
  base_unit: string
  reason: string
  notes?: string | null
  created_at: string
}

// ─── Service Clients ────────────────────────────────────────────────────────

export const warehouseClient = {
  list: (params: { search?: string; area?: string; status?: string; activeOnly?: boolean; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.search) sp.set('search', params.search)
    if (params.area) sp.set('area', params.area)
    if (params.status) sp.set('status', params.status)
    if (params.activeOnly) sp.set('active_only', 'true')
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<WarehouseListResponse>(`/warehouses?${sp.toString()}`)
  },

  get: (id: string) => apiRequest<WarehouseDetail>(`/warehouses/${id}`),

  create: (data: Partial<WarehouseItem>) =>
    apiRequest<WarehouseItem>('/warehouses', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  update: (id: string, data: Partial<WarehouseItem>) =>
    apiRequest<WarehouseDetail>(`/warehouses/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  assignUser: (warehouseId: string, userId: string, roleInWarehouse = 'operator') =>
    apiRequest<WarehouseUserAssignmentItem>(`/warehouses/${warehouseId}/assignments`, {
      method: 'POST',
      body: JSON.stringify({ user_id: userId, role_in_warehouse: roleInWarehouse }),
    }),

  unassignUser: (warehouseId: string, userId: string) =>
    apiRequest<void>(`/warehouses/${warehouseId}/assignments/${userId}`, {
      method: 'DELETE',
    }),
}

export const inventoryClient = {
  listBalances: (params: { productId?: string; warehouseId?: string; search?: string; stockStatus?: string; includeZero?: boolean; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.productId) sp.set('product_id', params.productId)
    if (params.warehouseId) sp.set('warehouse_id', params.warehouseId)
    if (params.search) sp.set('search', params.search)
    if (params.stockStatus) sp.set('stock_status', params.stockStatus)
    if (params.includeZero) sp.set('include_zero', 'true')
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: StockBalanceItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/balances?${sp.toString()}`)
  },

  getProductStockSummary: (productId: string) =>
    apiRequest<ProductStockSummary>(`/inventory/products/${productId}/summary`),

  listMovements: (params: { productId?: string; warehouseId?: string; movementType?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.productId) sp.set('product_id', params.productId)
    if (params.warehouseId) sp.set('warehouse_id', params.warehouseId)
    if (params.movementType) sp.set('movement_type', params.movementType)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: StockMovementItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/movements?${sp.toString()}`)
  },

  receiveStock: (data: {
    productId: string
    destinationWarehouseId: string
    packagingId?: string
    quantity: number
    batchNumber?: string
    expiryDate?: string
    referenceNumber?: string
    reason?: string
    notes?: string
  }) =>
    apiRequest<StockMovementItem>('/inventory/movements/receipt', {
      method: 'POST',
      body: JSON.stringify({
        product_id: data.productId,
        destination_warehouse_id: data.destinationWarehouseId,
        packaging_id: data.packagingId,
        quantity: data.quantity,
        batch_number: data.batchNumber,
        expiry_date: data.expiryDate,
        reference_number: data.referenceNumber,
        reason: data.reason,
        notes: data.notes,
      }),
    }),

  issueStock: (data: {
    productId: string
    sourceWarehouseId: string
    batchId?: string
    packagingId?: string
    quantity: number
    referenceNumber?: string
    reason: string
    notes?: string
  }) =>
    apiRequest<StockMovementItem>('/inventory/movements/issue', {
      method: 'POST',
      body: JSON.stringify({
        product_id: data.productId,
        source_warehouse_id: data.sourceWarehouseId,
        batch_id: data.batchId,
        packaging_id: data.packagingId,
        quantity: data.quantity,
        reference_number: data.referenceNumber,
        reason: data.reason,
        notes: data.notes,
      }),
    }),

  adjustStock: (data: {
    productId: string
    warehouseId: string
    batchId?: string
    newQuantity: number
    reason: string
    notes?: string
  }) =>
    apiRequest<StockMovementItem>('/inventory/movements/adjustment', {
      method: 'POST',
      body: JSON.stringify({
        product_id: data.productId,
        warehouse_id: data.warehouseId,
        batch_id: data.batchId,
        new_quantity: data.newQuantity,
        reason: data.reason,
        notes: data.notes,
      }),
    }),

  reverseMovement: (movementId: string, reason: string) =>
    apiRequest<StockMovementItem>(`/inventory/movements/${movementId}/reverse?reason=${encodeURIComponent(reason)}`, {
      method: 'POST',
    }),

  listTransfers: (params: { warehouseId?: string; status?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.warehouseId) sp.set('warehouse_id', params.warehouseId)
    if (params.status) sp.set('status', params.status)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: WarehouseTransferItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/transfers?${sp.toString()}`)
  },

  createTransfer: (data: {
    sourceWarehouseId: string
    destinationWarehouseId: string
    productId: string
    batchId?: string
    packagingId?: string
    quantity: number
    reason?: string
    notes?: string
  }) =>
    apiRequest<WarehouseTransferItem>('/inventory/transfers', {
      method: 'POST',
      body: JSON.stringify({
        source_warehouse_id: data.sourceWarehouseId,
        destination_warehouse_id: data.destinationWarehouseId,
        product_id: data.productId,
        batch_id: data.batchId,
        packaging_id: data.packagingId,
        quantity: data.quantity,
        reason: data.reason,
        notes: data.notes,
      }),
    }),

  getReconciliation: (warehouseId?: string) => {
    const sp = warehouseId ? `?warehouse_id=${warehouseId}` : ''
    return apiRequest<ReconciliationReport>(`/inventory/reconciliation${sp}`)
  },

  listRepBalances: (params: { repId?: string; productId?: string; search?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.repId) sp.set('rep_id', params.repId)
    if (params.productId) sp.set('product_id', params.productId)
    if (params.search) sp.set('search', params.search)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: RepStockBalanceItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/rep-balances?${sp.toString()}`)
  },

  listRepAllocations: (params: { repId?: string; productId?: string; warehouseId?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.repId) sp.set('rep_id', params.repId)
    if (params.productId) sp.set('product_id', params.productId)
    if (params.warehouseId) sp.set('warehouse_id', params.warehouseId)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: RepStockAllocationItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/rep-allocations?${sp.toString()}`)
  },

  allocateToRep: (data: {
    repId: string
    sourceWarehouseId: string
    productId: string
    batchId?: string | null
    quantity: number
    reason: string
    notes?: string
    idempotencyKey?: string
  }) =>
    apiRequest<{ items: RepStockAllocationItem[]; total_quantity: number }>('/inventory/rep-allocations', {
      method: 'POST',
      body: JSON.stringify({
        rep_id: data.repId,
        source_warehouse_id: data.sourceWarehouseId,
        product_id: data.productId,
        batch_id: data.batchId || null,
        quantity: data.quantity,
        reason: data.reason,
        notes: data.notes,
        idempotency_key: data.idempotencyKey,
      }),
    }),

  listBumBalances: (params: { bumId?: string; productId?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.bumId) sp.set('bum_id', params.bumId)
    if (params.productId) sp.set('product_id', params.productId)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: BumStockBalanceItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/bum-balances?${sp.toString()}`)
  },

  listStockReleases: (params: { direction?: string; month?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.direction) sp.set('direction', params.direction)
    if (params.month) sp.set('month', params.month)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    return apiRequest<{ items: StockReleaseItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/inventory/stock-releases?${sp.toString()}`)
  },

  releaseToBum: (data: {
    bumId: string
    sourceWarehouseId: string
    productId: string
    batchId: string | null
    packagingId?: string | null
    quantity: number
    month: string
    reason: string
    notes?: string
    idempotencyKey?: string
  }) =>
    apiRequest<StockReleaseItem>('/inventory/bum-releases', {
      method: 'POST',
      body: JSON.stringify({
        bum_id: data.bumId,
        source_warehouse_id: data.sourceWarehouseId,
        product_id: data.productId,
        batch_id: data.batchId || null,
        packaging_id: data.packagingId || null,
        quantity: data.quantity,
        month: data.month,
        reason: data.reason,
        notes: data.notes,
        idempotency_key: data.idempotencyKey,
      }),
    }),

  releaseBumToRep: (data: {
    repId: string
    productId: string
    batchId: string | null
    packagingId?: string | null
    quantity: number
    month: string
    reason: string
    notes?: string
    idempotencyKey?: string
  }) =>
    apiRequest<StockReleaseItem>('/inventory/bum-rep-releases', {
      method: 'POST',
      body: JSON.stringify({
        rep_id: data.repId,
        product_id: data.productId,
        batch_id: data.batchId || null,
        packaging_id: data.packagingId || null,
        quantity: data.quantity,
        month: data.month,
        reason: data.reason,
        notes: data.notes,
        idempotency_key: data.idempotencyKey,
      }),
    }),
}

export interface BumStockBalanceItem {
  id: string
  bum_id: string
  bum_name?: string | null
  bum_email?: string | null
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id: string | null
  batch_number?: string | null
  expiry_date?: string | null
  quantity: number
  reserved_quantity: number
  available_quantity: number
  base_unit: string
  updated_at: string
}

export interface StockReleaseItem {
  id: string
  release_number: string
  direction: 'warehouse_to_bum' | 'bum_to_rep'
  actor_id: string
  actor_name?: string | null
  from_party_type: 'warehouse' | 'bum'
  from_party_id?: string | null
  from_party_name?: string | null
  to_party_type: 'bum' | 'rep'
  to_party_id: string
  to_party_name?: string | null
  product_id: string
  product_name?: string | null
  product_code?: string | null
  batch_id: string | null
  batch_number?: string | null
  expiry_date?: string | null
  packaging_id?: string | null
  entered_quantity: number
  entered_unit: string
  quantity: number
  base_unit: string
  month: string
  reference: string
  reason: string
  notes?: string | null
  stock_movement_id?: string | null
  created_at: string
}
