import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

export interface SellInOrderLine {
  id: string
  product_id: string
  product_name?: string
  product_code?: string
  packaging_id?: string
  package_type?: string
  ordered_package_quantity: string
  ordered_quantity: string
  base_unit: string
  unit_price: string
  line_total: string
  dispatched_quantity: string
  delivered_quantity: string
  cancelled_quantity: string
  remaining_dispatch_quantity: string
  created_at: string
}

export interface SellInOrder {
  id: string
  order_code: string
  distributor_id?: string | null
  distributor_name?: string | null
  distributor_name_ar?: string | null
  distributor_warehouse_id?: string | null
  distributor_warehouse_name?: string | null
  hco_id?: string | null
  hco_name?: string | null
  hco_name_ar?: string | null
  customer_name?: string | null
  source_warehouse_id?: string | null
  source_warehouse_name?: string | null
  created_by_id: string
  created_by_name?: string
  rep_id?: string
  rep_name?: string
  territory_id?: string
  territory_name?: string
  order_date: string
  requested_delivery_date?: string
  status: string
  currency: string
  subtotal: string
  discount_type: string
  discount_value?: string
  discount_amount: string
  total_amount: string
  notes?: string
  rejection_reason?: string
  cancellation_reason?: string
  approved_by_id?: string
  approved_by_name?: string
  approved_at?: string
  idempotency_key?: string
  created_at: string
  updated_at: string
  lines: SellInOrderLine[]
}

export interface SellInSummaryKPIs {
  total_orders_count: number
  pending_approvals_count: number
  approved_awaiting_dispatch_count: number
  partially_dispatched_count: number
  dispatched_count: number
  partially_delivered_count: number
  fulfilled_count: number
  cancelled_count: number
  total_revenue_egp: string
  issued_invoices_count?: number
  issued_invoices_value_egp?: string
  outstanding_receivables_egp?: string
  cash_collected_egp?: string
  total_units_ordered: string
  total_units_dispatched: string
  total_units_delivered: string
}

export interface SellInDispatchLine {
  id: string
  order_line_id: string
  product_id: string
  product_name?: string
  batch_id: string
  batch_number?: string
  expiry_date?: string
  packaging_id?: string
  package_type?: string
  package_quantity: string
  quantity: string
  base_unit: string
  delivered_quantity: string
  shortage_quantity: string
  damaged_quantity: string
  stock_movement_id?: string
  created_at: string
}

export interface SellInDispatch {
  id: string
  dispatch_code: string
  order_id: string
  order_code?: string
  source_warehouse_id: string
  source_warehouse_name?: string
  destination_distributor_warehouse_id: string
  destination_distributor_warehouse_name?: string
  distributor_name?: string
  dispatched_by_id: string
  dispatched_by_name?: string
  dispatch_date: string
  status: string
  notes?: string
  confirmed_by_id?: string
  confirmed_by_name?: string
  confirmed_at?: string
  delivery_notes?: string
  idempotency_key?: string
  created_at: string
  updated_at: string
  lines: SellInDispatchLine[]
}

export interface CreateOrderPayload {
  distributor_id?: string
  distributor_warehouse_id?: string
  hco_id?: string
  source_warehouse_id?: string
  rep_id?: string
  territory_id?: string
  order_date?: string
  requested_delivery_date?: string
  discount_type?: 'none' | 'percentage' | 'fixed'
  discount_value?: number
  notes?: string
  idempotency_key?: string
  lines: Array<{
    product_id: string
    packaging_id?: string
    ordered_package_quantity: number
    unit_price?: number
  }>
}

export interface DispatchStockPayload {
  source_warehouse_id: string
  notes?: string
  idempotency_key?: string
  lines: Array<{
    order_line_id: string
    batch_id: string
    package_quantity: number
  }>
}

export interface ConfirmDeliveryPayload {
  notes?: string
  lines: Array<{
    dispatch_line_id: string
    delivered_quantity: number
    shortage_quantity?: number
    damaged_quantity?: number
  }>
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase()
  const headers = new Headers(options.headers || {})
  headers.set('Content-Type', 'application/json')

  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken()
    if (csrf) {
      headers.set('X-CSRF-Token', csrf)
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (!res.ok) {
    let detail = `Request failed: ${res.status}`
    try {
      const body = await res.json()
      if (body.detail) detail = body.detail
    } catch {}
    throw new Error(detail)
  }

  return res.json()
}

export const sellInApi = {
  getOrders: (params: Record<string, any> = {}) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v))
      }
    })
    const qs = sp.toString()
    return request<{ items: SellInOrder[]; total: number; page: number; total_pages: number }>(
      `/sell-in/orders${qs ? `?${qs}` : ''}`
    )
  },

  getOrder: (id: string) => request<SellInOrder>(`/sell-in/orders/${id}`),

  createOrder: (payload: CreateOrderPayload) =>
    request<SellInOrder>('/sell-in/orders', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  approveOrder: (orderId: string, notes?: string) =>
    request<SellInOrder>(`/sell-in/orders/${orderId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),

  rejectOrder: (orderId: string, reason: string) =>
    request<SellInOrder>(`/sell-in/orders/${orderId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  cancelOrder: (orderId: string, reason: string) =>
    request<SellInOrder>(`/sell-in/orders/${orderId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  dispatchStock: (orderId: string, payload: DispatchStockPayload) =>
    request<SellInDispatch>(`/sell-in/orders/${orderId}/dispatch`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listDispatches: (params: Record<string, any> = {}) => {
    const sp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v))
      }
    })
    const qs = sp.toString()
    return request<{ items: SellInDispatch[]; total: number; page: number; total_pages: number }>(
      `/sell-in/dispatches${qs ? `?${qs}` : ''}`
    )
  },

  confirmDelivery: (dispatchId: string, payload: ConfirmDeliveryPayload) =>
    request<SellInDispatch>(`/sell-in/dispatches/${dispatchId}/confirm-delivery`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getSummaryKPIs: (startDate?: string, endDate?: string) => {
    const sp = new URLSearchParams()
    if (startDate) sp.set('start_date', startDate)
    if (endDate) sp.set('end_date', endDate)
    const qs = sp.toString()
    return request<SellInSummaryKPIs>(`/sell-in/analytics/summary${qs ? `?${qs}` : ''}`)
  },
}
