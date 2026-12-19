import type {
  InventoryReport,
  ReportQueryParams,
  SalesDistributionReport,
} from '@/lib/reports/reports-service'

export interface MarketingDashboardApi {
  getSalesDistribution: (params?: ReportQueryParams) => Promise<SalesDistributionReport>
  getInventory: (params?: ReportQueryParams) => Promise<InventoryReport>
}

export interface MarketingDashboardData {
  salesReport: SalesDistributionReport | null
  inventoryReport: InventoryReport | null
  salesError: string | null
  inventoryError: string | null
}

function toErrorMessage(reason: unknown, fallback: string): string {
  if (reason instanceof Error && reason.message) return reason.message
  return fallback
}

export async function loadMarketingDashboardData(
  api: MarketingDashboardApi,
  params: ReportQueryParams,
): Promise<MarketingDashboardData> {
  const [salesRes, inventoryRes] = await Promise.allSettled([
    api.getSalesDistribution(params),
    api.getInventory({}),
  ])

  return {
    salesReport: salesRes.status === 'fulfilled' ? salesRes.value : null,
    inventoryReport: inventoryRes.status === 'fulfilled' ? inventoryRes.value : null,
    salesError:
      salesRes.status === 'rejected'
        ? toErrorMessage(salesRes.reason, 'Failed to load sales distribution data')
        : null,
    inventoryError:
      inventoryRes.status === 'rejected'
        ? toErrorMessage(inventoryRes.reason, 'Failed to load inventory data')
        : null,
  }
}
