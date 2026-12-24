/**
 * Phase 2J — Reports & Analytics API Service Client
 *
 * Connects to real PostgreSQL-backed /api/v1/reports endpoints.
 * Zero mock data, zero synthetic fabrication.
 */

import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const csrf = getCsrfToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string> | undefined),
  }
  if (csrf) headers['X-CSRF-Token'] = csrf

  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
  return parts.length ? `?${parts.join('&')}` : ''
}

// ─── Query Parameters ────────────────────────────────────────────────────────

export interface ReportQueryParams {
  start_date?: string
  end_date?: string
  territory_id?: string
  flm_id?: string
  rep_id?: string
  distributor_id?: string
  hcp_id?: string
  hco_id?: string
  product_id?: string
  warehouse_id?: string
  status?: string
}

// ─── Types: Sales & Distribution ─────────────────────────────────────────────

export interface SalesDistributionLineItem {
  order_code: string
  dispatch_code: string | null
  distributor_name: string
  rep_name: string | null
  territory_name: string | null
  product_name: string
  ordered_qty: string
  delivered_qty: string
  shortage_qty: string
  damaged_qty: string
  unit_price: string
  delivered_value_egp: string
  status: string
  dispatch_date: string | null
}

export interface ProductSalesAgg {
  product_id: string
  product_name: string
  delivered_qty: string
  delivered_value_egp: string
  sell_out_net_qty: string
}

export interface DistributorSalesAgg {
  distributor_id: string
  distributor_name: string
  delivered_qty: string
  delivered_value_egp: string
}

export interface InvoicedSalesItem {
  invoice_id: string
  invoice_number: string
  rep_id?: string | null
  issue_date: string
  counterparty_name: string
  counterparty_type: string
  product_name?: string | null
  quantity: string
  net_amount_egp: string
  status: string
  is_order_linked: boolean
}

export interface SalesDistributionReport {
  kpis: {
    total_ordered_amount_egp: string
    total_delivered_amount_egp: string
    total_ordered_qty: string
    total_delivered_qty: string
    total_shortage_qty: string
    total_damaged_qty: string
    fulfillment_rate_pct: string | null
    sell_out_gross_qty: string
    sell_out_returned_qty: string
    sell_out_net_qty: string
  }
  items: SalesDistributionLineItem[]
  by_product: ProductSalesAgg[]
  by_distributor: DistributorSalesAgg[]
  invoiced_total_egp?: string
  invoiced_qty?: string
  invoiced_count?: number
  standalone_invoiced_egp?: string
  invoiced_items?: InvoicedSalesItem[]
  generated_at: string
  filters_applied: Record<string, unknown>
}

// ─── Types: Visits & Medical ──────────────────────────────────────────────────

export interface VisitReportItem {
  visit_code: string
  rep_name: string
  hcp_name: string
  hco_name: string | null
  planned_date: string
  actual_date: string | null
  status: string
  samples_quantity: string
}

export interface RepVisitAgg {
  rep_id: string
  rep_name: string
  total_visits: number
  completed_visits: number
  cancelled_visits: number
  samples_count: string
}

export interface ProductSampleAgg {
  product_id: string
  product_name: string
  total_samples_distributed: string
}

export interface QuotaConsumptionItem {
  hcp_id: string
  hcp_name: string
  product_name: string
  allowed_quantity: string
  consumed_quantity: string
  remaining_quantity: string
}

export interface VisitsMedicalReport {
  kpis: {
    total_visits: number
    completed_visits: number
    scheduled_visits: number
    cancelled_visits: number
    completion_rate_pct: string | null
    hcp_coverage_count: number
    hco_coverage_count: number
    total_samples_distributed: string
  }
  items: VisitReportItem[]
  by_rep: RepVisitAgg[]
  samples_by_product: ProductSampleAgg[]
  quota_consumption: QuotaConsumptionItem[]
  generated_at: string
  filters_applied: Record<string, unknown>
}

// ─── Types: Inventory ─────────────────────────────────────────────────────────

export interface StockBalanceItem {
  level?: 'warehouse' | 'bum' | 'rep' | string
  owner_name?: string | null
  warehouse_name: string
  product_name: string
  batch_number: string | null
  expiry_date: string | null
  quantity: string
  base_unit: string
  expiry_status: 'healthy' | 'near_expiry' | 'expired'
}

export interface StockMovementItem {
  movement_code: string
  movement_type: string
  warehouse_name: string
  product_name: string
  batch_number: string | null
  quantity: string
  direction: string
  created_at: string
  reason: string | null
}

export interface InventoryReport {
  kpis: {
    total_stock_base_units: string
    healthy_stock_base_units: string
    near_expiry_stock_base_units: string
    expired_stock_base_units: string
    total_batches_count: number
    active_warehouses_count: number
  }
  stock_balances: StockBalanceItem[]
  recent_movements: StockMovementItem[]
  generated_at: string
  filters_applied: Record<string, unknown>
}

// ─── Types: Financial & AR ────────────────────────────────────────────────────

export interface InvoiceReportItem {
  id: string
  invoice_number: string
  distributor_name: string
  issue_date: string
  due_date: string
  total_amount: string
  credited_amount: string
  paid_amount: string
  remaining_receivable: string
  status: string
  days_overdue: number
}

export interface DistributorARAgg {
  distributor_id: string
  distributor_name: string
  total_invoiced: string
  total_credited: string
  total_paid: string
  remaining_receivable: string
  overdue_balance: string
}

export interface FinancialReport {
  kpis: {
    total_invoiced_egp: string
    total_credited_egp: string
    total_collected_egp: string
    total_remaining_receivable_egp: string
    overall_collection_rate_pct: string | null
  }
  aging: {
    current_0_30: string
    bucket_31_60: string
    bucket_61_90: string
    bucket_90_plus: string
  }
  invoices: InvoiceReportItem[]
  distributor_ar: DistributorARAgg[]
  generated_at: string
  filters_applied: Record<string, unknown>
}

// ─── Types: Targets & Performance ─────────────────────────────────────────────

export interface TargetPerformanceItem {
  id: string
  name: string
  target_type: string
  scope_type: string
  scope_name: string | null
  period_type: string
  period_start: string
  period_end: string
  target_value: string
  achieved_value: string
  achievement_pct: string
  status: string
}

export interface DimensionPerformanceAgg {
  target_type: string
  target_count: number
  total_target_value: string
  total_achieved_value: string
  attainment_pct: string | null
}

export interface TargetsPerformanceReport {
  kpis: {
    total_targets_count: number
    active_targets_count: number
    achieved_targets_count: number
    overall_attainment_pct: string | null
  }
  items: TargetPerformanceItem[]
  by_dimension: DimensionPerformanceAgg[]
  generated_at: string
  filters_applied: Record<string, unknown>
}

export interface ReportExportLogItem {
  id: string
  report_type: string
  export_format: string
  row_count: number
  filters_applied: Record<string, unknown>
  exported_by_id: string | null
  exported_by_name: string | null
  created_at: string
}

export interface ExportLogsQueryParams {
  limit?: number
  report_type?: string
  export_format?: string
}

// ─── API Client Methods ───────────────────────────────────────────────────────

export const reportsApi = {
  getSalesDistribution(params: ReportQueryParams = {}): Promise<SalesDistributionReport> {
    return apiFetch(`/reports/sales-distribution${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  getVisitsMedical(params: ReportQueryParams = {}): Promise<VisitsMedicalReport> {
    return apiFetch(`/reports/visits-medical${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  getInventory(params: ReportQueryParams = {}): Promise<InventoryReport> {
    return apiFetch(`/reports/inventory${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  getFinancial(params: ReportQueryParams = {}): Promise<FinancialReport> {
    return apiFetch(`/reports/financial${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  getTargetsPerformance(params: ReportQueryParams = {}): Promise<TargetsPerformanceReport> {
    return apiFetch(`/reports/targets-performance${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  getExportLogs(params: ExportLogsQueryParams = {}): Promise<ReportExportLogItem[]> {
    return apiFetch(`/reports/export-logs${buildQuery(params as Record<string, string | number | undefined | null>)}`)
  },

  /**
   * Downloads a report as CSV or XLSX directly in the browser.
   */
  async downloadExport(
    reportType: 'sales_distribution' | 'visits_medical' | 'inventory' | 'financial' | 'targets_performance',
    format: 'csv' | 'excel',
    params: ReportQueryParams = {}
  ): Promise<void> {
    const query = buildQuery({
      report_type: reportType,
      export_format: format,
      ...params,
    })
    const csrf = getCsrfToken()
    const headers: Record<string, string> = {}
    if (csrf) headers['X-CSRF-Token'] = csrf

    const res = await fetch(`${API_BASE}/reports/export${query}`, {
      credentials: 'include',
      headers,
    })

    if (!res.ok) {
      let detail = ''
      try {
        const err = await res.json()
        if (err && typeof err.detail === 'string') {
          detail = err.detail
        }
      } catch {
        // Ignore JSON parse errors
      }
      const message =
        res.status === 403
          ? "You don't have permission to export data."
          : detail || `Export failed with HTTP ${res.status}`
      const error = new Error(message) as Error & { status?: number }
      error.status = res.status
      throw error
    }

    const blob = await res.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${reportType}_${new Date().toISOString().slice(0, 10)}.${format === 'excel' ? 'xlsx' : 'csv'}`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    window.URL.revokeObjectURL(url)
  },
}
