/**
 * Navigen Distribution Suite — Sell-Out & Secondary Sales Client Services
 * Connects directly to PostgreSQL /api/v1/sell-out endpoints.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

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
        errorDetail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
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

export interface DistributorRecord {
  id: string
  code: string
  name: string
  name_ar?: string | null
  contact_name?: string | null
  phone?: string | null
  email?: string | null
  address?: string | null
  address_ar?: string | null
  governorate?: string | null
  governorate_ar?: string | null
  territory_id?: string | null
  is_active: boolean
  warehouses_count: number
  created_at: string
  updated_at: string
}

export interface DistributorWarehouseRecord {
  id: string
  distributor_id: string
  distributor_name?: string | null
  code: string
  name: string
  name_ar?: string | null
  address?: string | null
  address_ar?: string | null
  governorate?: string | null
  governorate_ar?: string | null
  territory_id?: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface SellOutLineRecord {
  id: string
  transaction_id: string
  product_id: string
  product_name?: string | null
  product_name_ar?: string | null
  packaging_id?: string | null
  package_type?: string | null
  package_quantity: number | string
  quantity: number | string
  base_unit: string
  unit_price?: number | string | null
  total_value_egp?: number | string | null
  original_line_id?: string | null
  returned_quantity: number | string
  remaining_returnable_quantity: number | string
  created_at: string
}

export interface SellOutTransactionRecord {
  id: string
  transaction_code: string
  distributor_id: string
  distributor_name?: string | null
  distributor_code?: string | null
  distributor_warehouse_id: string
  warehouse_name?: string | null
  warehouse_code?: string | null
  warehouse_governorate?: string | null
  rep_id: string
  rep_name?: string | null
  territory_id?: string | null
  territory_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  outlet_name?: string | null
  sale_date: string
  reporting_date: string
  reporting_month: string
  transaction_type: 'sale' | 'return'
  reference_number?: string | null
  notes?: string | null
  source_type: string
  lines: SellOutLineRecord[]
  total_quantity: number | string
  total_value_egp?: number | string | null
  created_at: string
  updated_at: string
}

export interface SellOutLineInput {
  product_id: string
  packaging_id?: string | null
  package_quantity: number | string
  unit_price?: number | string | null
  total_value_egp?: number | string | null
}

export interface SellOutTransactionCreatePayload {
  distributor_id: string
  distributor_warehouse_id: string
  rep_id?: string | null
  territory_id?: string | null
  hco_id?: string | null
  outlet_name?: string | null
  sale_date: string
  reference_number?: string | null
  notes?: string | null
  idempotency_key?: string | null
  lines: SellOutLineInput[]
}

export interface SellOutLineReturnInput {
  original_line_id: string
  package_quantity: number | string
  total_value_egp?: number | string | null
}

export interface SellOutReturnCreatePayload {
  reference_number?: string | null
  notes?: string | null
  idempotency_key?: string | null
  lines: SellOutLineReturnInput[]
}

export interface SellOutSummaryKPIs {
  total_gross_quantity: number | string
  total_returned_quantity: number | string
  total_net_quantity: number | string
  total_recorded_value_egp?: number | string | null
  has_unknown_values: boolean
  reporting_distributors_count: number
  reporting_warehouses_count: number
  reporting_reps_count: number
  products_sold_count: number
  transactions_count: number
}

export interface SellOutProductBreakdownItem {
  product_id: string
  product_name: string
  product_name_ar?: string | null
  gross_quantity: number | string
  returned_quantity: number | string
  net_quantity: number | string
  base_unit: string
  total_value_egp?: number | string | null
}

export interface SellOutDistributorBreakdownItem {
  distributor_id: string
  distributor_name: string
  distributor_code: string
  governorate?: string | null
  gross_quantity: number | string
  net_quantity: number | string
  total_value_egp?: number | string | null
  transactions_count: number
}

export interface SellOutWarehouseBreakdownItem {
  warehouse_id: string
  warehouse_name: string
  warehouse_code: string
  distributor_name: string
  governorate?: string | null
  gross_quantity: number | string
  net_quantity: number | string
  total_value_egp?: number | string | null
  transactions_count: number
}

export interface SellOutRepBreakdownItem {
  rep_id: string
  rep_name: string
  gross_quantity: number | string
  net_quantity: number | string
  total_value_egp?: number | string | null
  transactions_count: number
}

export interface SellOutTerritoryBreakdownItem {
  territory_id?: string | null
  territory_name: string
  gross_quantity: number | string
  net_quantity: number | string
  total_value_egp?: number | string | null
  transactions_count: number
}

// ─── API Client Methods ─────────────────────────────────────────────────────

export const sellOutApi = {
  // Distributors
  async listDistributors(params: {
    search?: string
    governorate?: string
    territory_id?: string
    is_active?: boolean
    page?: number
    page_size?: number
  } = {}): Promise<DistributorRecord[]> {
    const q = new URLSearchParams()
    if (params.search) q.set('search', params.search)
    if (params.governorate) q.set('governorate', params.governorate)
    if (params.territory_id) q.set('territory_id', params.territory_id)
    if (params.is_active !== undefined) q.set('is_active', String(params.is_active))
    if (params.page) q.set('page', String(params.page))
    if (params.page_size) q.set('page_size', String(params.page_size))
    return apiRequest<DistributorRecord[]>(`/sell-out/distributors?${q.toString()}`)
  },

  async createDistributor(payload: {
    code: string
    name: string
    name_ar?: string
    contact_name?: string
    phone?: string
    email?: string
    address?: string
    governorate?: string
    territory_id?: string
    is_active?: boolean
  }): Promise<DistributorRecord> {
    return apiRequest<DistributorRecord>('/sell-out/distributors', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async listDistributorWarehouses(distributorId?: string, params: {
    territory_id?: string
    search?: string
    is_active?: boolean
  } = {}): Promise<DistributorWarehouseRecord[]> {
    const q = new URLSearchParams()
    if (distributorId) q.set('distributor_id', distributorId)
    if (params.territory_id) q.set('territory_id', params.territory_id)
    if (params.search) q.set('search', params.search)
    if (params.is_active !== undefined) q.set('is_active', String(params.is_active))
    const endpoint = distributorId
      ? `/sell-out/distributors/${distributorId}/warehouses?${q.toString()}`
      : `/sell-out/warehouses?${q.toString()}`
    return apiRequest<DistributorWarehouseRecord[]>(endpoint)
  },

  async createDistributorWarehouse(
    distributorId: string,
    payload: {
      code: string
      name: string
      name_ar?: string
      address?: string
      governorate?: string
      territory_id?: string
      is_active?: boolean
    }
  ): Promise<DistributorWarehouseRecord> {
    return apiRequest<DistributorWarehouseRecord>(`/sell-out/distributors/${distributorId}/warehouses`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  // Transactions
  async listTransactions(params: {
    distributor_id?: string
    warehouse_id?: string
    product_id?: string
    rep_id?: string
    territory_id?: string
    start_date?: string
    end_date?: string
    reporting_month?: string
    transaction_type?: string
    search?: string
    page?: number
    page_size?: number
  } = {}): Promise<{ items: SellOutTransactionRecord[]; total: number; page: number; page_size: number }> {
    const q = new URLSearchParams()
    if (params.distributor_id) q.set('distributor_id', params.distributor_id)
    if (params.warehouse_id) q.set('warehouse_id', params.warehouse_id)
    if (params.product_id) q.set('product_id', params.product_id)
    if (params.rep_id) q.set('rep_id', params.rep_id)
    if (params.territory_id) q.set('territory_id', params.territory_id)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.transaction_type) q.set('transaction_type', params.transaction_type)
    if (params.search) q.set('search', params.search)
    if (params.page) q.set('page', String(params.page))
    if (params.page_size) q.set('page_size', String(params.page_size))
    return apiRequest<{ items: SellOutTransactionRecord[]; total: number; page: number; page_size: number }>(
      `/sell-out/transactions?${q.toString()}`
    )
  },

  async getTransaction(id: string): Promise<SellOutTransactionRecord> {
    return apiRequest<SellOutTransactionRecord>(`/sell-out/transactions/${id}`)
  },

  async createTransaction(payload: SellOutTransactionCreatePayload): Promise<SellOutTransactionRecord> {
    return apiRequest<SellOutTransactionRecord>('/sell-out/transactions', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async createReturn(
    transactionId: string,
    payload: SellOutReturnCreatePayload
  ): Promise<SellOutTransactionRecord> {
    return apiRequest<SellOutTransactionRecord>(`/sell-out/transactions/${transactionId}/return`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  // Analytics & KPIs
  async getSummaryKPIs(params: {
    distributor_id?: string
    warehouse_id?: string
    product_id?: string
    rep_id?: string
    territory_id?: string
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutSummaryKPIs> {
    const q = new URLSearchParams()
    if (params.distributor_id) q.set('distributor_id', params.distributor_id)
    if (params.warehouse_id) q.set('warehouse_id', params.warehouse_id)
    if (params.product_id) q.set('product_id', params.product_id)
    if (params.rep_id) q.set('rep_id', params.rep_id)
    if (params.territory_id) q.set('territory_id', params.territory_id)
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutSummaryKPIs>(`/sell-out/analytics/summary?${q.toString()}`)
  },

  async getBreakdownByProduct(params: {
    distributor_id?: string
    warehouse_id?: string
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutProductBreakdownItem[]> {
    const q = new URLSearchParams()
    if (params.distributor_id) q.set('distributor_id', params.distributor_id)
    if (params.warehouse_id) q.set('warehouse_id', params.warehouse_id)
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutProductBreakdownItem[]>(`/sell-out/analytics/by-product?${q.toString()}`)
  },

  async getBreakdownByDistributor(params: {
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutDistributorBreakdownItem[]> {
    const q = new URLSearchParams()
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutDistributorBreakdownItem[]>(`/sell-out/analytics/by-distributor?${q.toString()}`)
  },

  async getBreakdownByWarehouse(params: {
    distributor_id?: string
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutWarehouseBreakdownItem[]> {
    const q = new URLSearchParams()
    if (params.distributor_id) q.set('distributor_id', params.distributor_id)
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutWarehouseBreakdownItem[]>(`/sell-out/analytics/by-warehouse?${q.toString()}`)
  },

  async getBreakdownByRep(params: {
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutRepBreakdownItem[]> {
    const q = new URLSearchParams()
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutRepBreakdownItem[]>(`/sell-out/analytics/by-rep?${q.toString()}`)
  },

  async getBreakdownByTerritory(params: {
    reporting_month?: string
    start_date?: string
    end_date?: string
  } = {}): Promise<SellOutTerritoryBreakdownItem[]> {
    const q = new URLSearchParams()
    if (params.reporting_month) q.set('reporting_month', params.reporting_month)
    if (params.start_date) q.set('start_date', params.start_date)
    if (params.end_date) q.set('end_date', params.end_date)
    return apiRequest<SellOutTerritoryBreakdownItem[]>(`/sell-out/analytics/by-territory?${q.toString()}`)
  },
}
