import { formatCurrency } from '@/lib/format'
import type {
  DistributorSalesAgg,
  ProductSalesAgg,
  SalesDistributionReport,
} from '@/lib/reports/reports-service'
import type { SellOutSummaryKPIs } from '@/lib/sell-out/sell-out-service'

export type PerformanceDateRange = 'month' | 'quarter' | 'year'

export type PerformanceKpiTone = 'ocean' | 'emerald' | 'indigo' | 'amber'

export interface PerformanceKpiCard {
  id: 'sell_in_value' | 'sell_in_qty' | 'sell_out_qty' | 'sell_out_value'
  label: string
  formattedValue: string
  isUnavailable: boolean
  subtext: string
  tone: PerformanceKpiTone
}

export function getPerformancePeriodBounds(
  dateRange: PerformanceDateRange,
  now: Date = new Date()
): { start_date: string; end_date: string } {
  const start = new Date(
    dateRange === 'year'
      ? new Date(now.getFullYear(), 0, 1)
      : dateRange === 'quarter'
        ? new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1)
        : new Date(now.getFullYear(), now.getMonth(), 1)
  )
  const fmt = (d: Date) =>
    new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(d)

  return {
    start_date: fmt(start),
    end_date: fmt(now),
  }
}

export function parseNumericMetric(value: number | string | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null
  const num = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(num) ? num : null
}

export function formatCurrencyMetric(
  value: number | null,
  lang: 'en' | 'ar'
): string {
  if (value === null) return '—'
  return formatCurrency(value, 'EGP', lang)
}

export function formatUnitsMetric(
  value: number | null,
  lang: 'en' | 'ar'
): string {
  if (value === null) return '—'
  const formatted = value.toLocaleString(lang === 'ar' ? 'ar-EG-u-nu-latn' : 'en-US')
  return lang === 'ar' ? `${formatted} وحدة` : `${formatted} units`
}

export function buildPerformanceKpis(
  salesReport: SalesDistributionReport | null,
  sellOutSummary: SellOutSummaryKPIs | null,
  lang: 'en' | 'ar'
): PerformanceKpiCard[] {
  const isAr = lang === 'ar'

  const sellInValueNum = parseNumericMetric(salesReport?.kpis?.total_delivered_amount_egp)
  const sellInQtyNum = parseNumericMetric(salesReport?.kpis?.total_delivered_qty)
  const fulfillmentPct = parseNumericMetric(salesReport?.kpis?.fulfillment_rate_pct)
  const invoicedTotalNum = parseNumericMetric(salesReport?.invoiced_total_egp) ?? 0
  const invoicedCount = salesReport?.invoiced_count ?? 0

  const sellOutQtyNum = parseNumericMetric(sellOutSummary?.total_net_quantity)
  const sellOutValueNum = parseNumericMetric(sellOutSummary?.total_recorded_value_egp)
  const sellOutTxCount = sellOutSummary?.transactions_count ?? null

  return [
    {
      id: 'sell_in_value',
      label: isAr ? 'قيمة التسليمات المؤكدة (EGP)' : 'Confirmed Delivery Value (EGP)',
      formattedValue: formatCurrencyMetric(sellInValueNum, lang),
      isUnavailable: sellInValueNum === null,
      subtext:
        sellInValueNum === null
          ? isAr
            ? 'البيانات غير متوفرة'
            : 'Data unavailable for period'
          : sellInValueNum === 0 && invoicedTotalNum > 0
            ? isAr
              ? `فواتير مصدرة (غير مرتبطة بتسليم): ${formatCurrency(invoicedTotalNum, 'EGP', lang)}`
              : `Issued standalone invoices: ${formatCurrency(invoicedTotalNum, 'EGP', lang)} (${invoicedCount})`
            : fulfillmentPct !== null
              ? isAr
                ? `نسبة التنفيذ: ${fulfillmentPct.toFixed(1)}%`
                : `Fulfillment rate: ${fulfillmentPct.toFixed(1)}%`
              : isAr
                ? 'إجمالي قيمة أوامر البيع المُسلَّمة'
                : 'Confirmed Sell-In dispatch value',
      tone: 'ocean',
    },
    {
      id: 'sell_in_qty',
      label: isAr ? 'كمية التسليمات المؤكدة' : 'Confirmed Delivery Qty',
      formattedValue: formatUnitsMetric(sellInQtyNum, lang),
      isUnavailable: sellInQtyNum === null,
      subtext:
        sellInQtyNum === null
          ? isAr
            ? 'البيانات غير متوفرة'
            : 'Data unavailable for period'
          : isAr
            ? 'الوحدات المؤكد تسليمها من أوامر البيع'
            : 'Confirmed units delivered via Sell-In dispatches',
      tone: 'emerald',
    },
    {
      id: 'sell_out_qty',
      label: isAr ? 'صافي البيع الثانوي' : 'Net Sell-Out Qty',
      formattedValue: formatUnitsMetric(sellOutQtyNum, lang),
      isUnavailable: sellOutQtyNum === null,
      subtext:
        sellOutQtyNum === null
          ? isAr
            ? 'البيانات غير متوفرة'
            : 'Data unavailable for period'
          : sellOutTxCount !== null
            ? isAr
              ? `${sellOutTxCount.toLocaleString('ar-EG-u-nu-latn')} معاملة مسجلة`
              : `${sellOutTxCount.toLocaleString('en-US')} recorded transactions`
            : isAr
              ? 'صافي الكميات بعد المرتجعات'
              : 'Net dispensing after returns',
      tone: 'indigo',
    },
    {
      id: 'sell_out_value',
      label: isAr ? 'قيمة البيع الثانوي المسجلة' : 'Sell-Out Recorded Value',
      formattedValue:
        sellOutValueNum === null
          ? isAr
            ? 'غير مسجل'
            : 'Not recorded'
          : formatCurrencyMetric(sellOutValueNum, lang),
      isUnavailable: sellOutValueNum === null,
      subtext:
        sellOutValueNum === null
          ? isAr
            ? 'لم تُسجَّل قيم مالية لهذه الفترة'
            : 'No financial value recorded for period'
          : sellOutSummary?.has_unknown_values
            ? isAr
              ? 'قيمة جزئية (توجد بنود بدون سعر)'
              : 'Partial total (some lines unpriced)'
            : isAr
              ? 'إجمالي قيمة البيع الثانوي المسجلة'
              : 'Recorded dispensing revenue',
      tone: 'amber',
    },
  ]
}

export interface RankedProductRow extends ProductSalesAgg {
  deliveredQtyNum: number
  deliveredValueNum: number
  sellOutNetQtyNum: number
  sharePct: number
}

export function rankProductPerformance(rows: ProductSalesAgg[]): RankedProductRow[] {
  const parsed = rows.map((row) => ({
    ...row,
    deliveredQtyNum: parseNumericMetric(row.delivered_qty) ?? 0,
    deliveredValueNum: parseNumericMetric(row.delivered_value_egp) ?? 0,
    sellOutNetQtyNum: parseNumericMetric(row.sell_out_net_qty) ?? 0,
  }))
  const totalValue = parsed.reduce((sum, r) => sum + Math.max(0, r.deliveredValueNum), 0)

  return parsed
    .sort((a, b) => b.deliveredValueNum - a.deliveredValueNum)
    .map((r) => ({
      ...r,
      sharePct: totalValue > 0 ? Math.round((Math.max(0, r.deliveredValueNum) / totalValue) * 1000) / 10 : 0,
    }))
}

export interface RankedDistributorRow extends DistributorSalesAgg {
  deliveredQtyNum: number
  deliveredValueNum: number
  sharePct: number
}

export function rankDistributorPerformance(rows: DistributorSalesAgg[]): RankedDistributorRow[] {
  const parsed = rows.map((row) => ({
    ...row,
    deliveredQtyNum: parseNumericMetric(row.delivered_qty) ?? 0,
    deliveredValueNum: parseNumericMetric(row.delivered_value_egp) ?? 0,
  }))
  const totalValue = parsed.reduce((sum, r) => sum + Math.max(0, r.deliveredValueNum), 0)

  return parsed
    .sort((a, b) => b.deliveredValueNum - a.deliveredValueNum)
    .map((r) => ({
      ...r,
      sharePct: totalValue > 0 ? Math.round((Math.max(0, r.deliveredValueNum) / totalValue) * 1000) / 10 : 0,
    }))
}
