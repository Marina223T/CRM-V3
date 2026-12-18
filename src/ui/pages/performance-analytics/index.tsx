'use client'

import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  BarChart3,
  Boxes,
  Building2,
  Calendar,
  DollarSign,
  Package,
  TrendingUp,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { formatCurrency } from '@/lib/format'
import { reportsApi, type SalesDistributionReport } from '@/lib/reports/reports-service'
import { sellOutApi, type SellOutSummaryKPIs } from '@/lib/sell-out/sell-out-service'
import { sellInApi } from '@/lib/sell-in/sell-in-service'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { ErrorState } from '@/ui/design-system/components/ErrorState'
import { Skeleton } from '@/ui/design-system/components/Skeleton'
import {
  buildPerformanceKpis,
  getPerformancePeriodBounds,
  rankDistributorPerformance,
  rankProductPerformance,
  type PerformanceDateRange,
  type PerformanceKpiCard,
  type PerformanceKpiTone,
} from './components/performance-analytics-helpers'

export interface PerformanceAnalyticsPageProps {
  role?: string
  currentUserName?: string
  onAction?: (message: string) => void
}

const KPI_ACCENTS: Record<
  PerformanceKpiTone,
  { iconBg: string; iconColor: string; barColor: string }
> = {
  ocean: {
    iconBg: 'rgba(59, 130, 246, 0.12)',
    iconColor: 'var(--ocean, #3f6593)',
    barColor: 'var(--ocean, #3f6593)',
  },
  emerald: {
    iconBg: 'rgba(16, 185, 129, 0.12)',
    iconColor: 'var(--emerald, #059669)',
    barColor: 'var(--emerald, #059669)',
  },
  indigo: {
    iconBg: 'rgba(99, 102, 241, 0.12)',
    iconColor: '#4f46e5',
    barColor: '#4f46e5',
  },
  amber: {
    iconBg: 'rgba(245, 158, 11, 0.14)',
    iconColor: '#d97706',
    barColor: '#d97706',
  },
}

const KPI_ICONS: Record<PerformanceKpiCard['id'], typeof DollarSign> = {
  sell_in_value: DollarSign,
  sell_in_qty: Package,
  sell_out_qty: Boxes,
  sell_out_value: TrendingUp,
}

const PERIOD_LABELS: Record<PerformanceDateRange, { en: string; ar: string }> = {
  month: { en: 'Month', ar: 'شهر' },
  quarter: { en: 'Quarter', ar: 'ربع سنة' },
  year: { en: 'Year', ar: 'سنة' },
}

const TH_STYLE: React.CSSProperties = {
  padding: '10px 12px',
  fontSize: '11px',
  fontWeight: 700,
  textTransform: 'uppercase',
  letterSpacing: '0.05em',
  color: 'var(--muted-text)',
  borderBottom: '1px solid var(--border-card)',
  background: 'var(--surface-raised)',
  whiteSpace: 'nowrap',
}

const TD_STYLE: React.CSSProperties = {
  padding: '12px',
  fontSize: '13px',
  color: 'var(--heading-text)',
  borderBottom: '1px solid var(--border-subtle)',
  verticalAlign: 'middle',
}

export function PerformanceAnalyticsPage(_props: PerformanceAnalyticsPageProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<PerformanceDateRange>('month')
  const [reloadTick, setReloadTick] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [sellOutSummary, setSellOutSummary] = useState<SellOutSummaryKPIs | null>(null)

  const periodBounds = useMemo(() => getPerformancePeriodBounds(dateRange), [dateRange])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    setUnauthorized(false)

    Promise.all([
      reportsApi.getSalesDistribution({
        start_date: `${periodBounds.start_date}T00:00:00`,
        end_date: `${periodBounds.end_date}T23:59:59`,
      }),
      sellOutApi.getSummaryKPIs(periodBounds),
      sellInApi.getSummaryKPIs(),
    ])
      .then(([sales, sellOut]) => {
        if (!active) return
        setSalesReport(sales)
        setSellOutSummary(sellOut)
      })
      .catch((err: unknown) => {
        if (!active) return
        const status =
          typeof err === 'object' && err !== null
            ? ((err as { status?: number; statusCode?: number }).status ??
              (err as { status?: number; statusCode?: number }).statusCode)
            : undefined
        if (status === 403) {
          setUnauthorized(true)
        } else {
          setError(err instanceof Error ? err.message : 'Failed to load performance analytics')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [periodBounds, reloadTick])

  useLiveRefresh(['invoices', 'sell-in', 'sell-out', 'reports'], () => {
    setReloadTick((t) => t + 1)
  })

  const kpiCards = useMemo(
    () => buildPerformanceKpis(salesReport, sellOutSummary, lang),
    [salesReport, sellOutSummary, lang]
  )

  const productRows = useMemo(
    () => rankProductPerformance(salesReport?.by_product ?? []),
    [salesReport?.by_product]
  )

  const distributorRows = useMemo(
    () => rankDistributorPerformance(salesReport?.by_distributor ?? []),
    [salesReport?.by_distributor]
  )

  const headerSection = (
    <header
      className="panel"
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: '16px',
        flexWrap: 'wrap',
        padding: '18px 22px',
        borderRadius: '14px',
        border: '1px solid var(--border-card)',
        background: 'var(--surface)',
      }}
    >
      <div style={{ minWidth: '220px', flex: '1 1 320px' }}>
        <span className="eyebrow" style={{ display: 'block', marginBottom: '4px' }}>
          {isAr ? 'التحليلات التجارية' : 'Commercial Analytics'}
        </span>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <h2 style={{ margin: 0, fontSize: '1.35rem', fontWeight: 700, color: 'var(--heading-text)' }}>
            {isAr ? 'تحليلات الأداء' : 'Performance Analytics'}
          </h2>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              padding: '3px 10px',
              borderRadius: '999px',
              fontSize: '11.5px',
              fontWeight: 600,
              color: 'var(--muted-text)',
              background: 'var(--surface-raised)',
              border: '1px solid var(--border-soft)',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            <Calendar size={12} aria-hidden="true" />
            {periodBounds.start_date} → {periodBounds.end_date}
          </span>
        </div>
        <p style={{ margin: '6px 0 0', fontSize: '13px', color: 'var(--muted-text)' }}>
          {isAr
            ? 'مقارنة إيرادات البيع الأساسي مع صافي البيع الثانوي عبر المنتجات والموزعين.'
            : 'Commercial Sell-In deliveries compared against field Sell-Out dispensing across products and distributors.'}
        </p>
      </div>

      <div
        role="group"
        aria-label={isAr ? 'فترة التقرير' : 'Reporting period'}
        className="home-range-segmented date-range-segmented-box"
        style={{ marginInlineStart: 0 }}
      >
        {(['month', 'quarter', 'year'] as const).map((range) => {
          const isActive = dateRange === range
          return (
            <button
              key={range}
              type="button"
              aria-pressed={isActive}
              className={isActive ? 'active' : undefined}
              onClick={() => setDateRange(range)}
            >
              {isAr ? PERIOD_LABELS[range].ar : PERIOD_LABELS[range].en}
            </button>
          )
        })}
      </div>
    </header>
  )

  if (loading) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }} aria-busy="true">
        {headerSection}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
            gap: '16px',
          }}
        >
          {[0, 1, 2, 3].map((idx) => (
            <div
              key={idx}
              className="panel"
              style={{
                padding: '18px 20px',
                borderRadius: '14px',
                border: '1px solid var(--border-card)',
                background: 'var(--surface)',
                display: 'flex',
                flexDirection: 'column',
                gap: '12px',
                minHeight: '132px',
              }}
            >
              <Skeleton width="60%" height="14px" />
              <Skeleton width="75%" height="28px" />
              <Skeleton width="85%" height="12px" />
            </div>
          ))}
        </div>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',
            gap: '20px',
          }}
        >
          {[0, 1].map((idx) => (
            <div
              key={idx}
              className="panel"
              style={{
                padding: '20px',
                borderRadius: '14px',
                border: '1px solid var(--border-card)',
                background: 'var(--surface)',
                display: 'flex',
                flexDirection: 'column',
                gap: '12px',
                minHeight: '220px',
              }}
            >
              <Skeleton width="45%" height="18px" />
              <Skeleton width="100%" height="36px" />
              <Skeleton width="100%" height="36px" />
              <Skeleton width="100%" height="36px" />
            </div>
          ))}
        </div>
      </div>
    )
  }

  if (unauthorized) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        {headerSection}
        <div
          className="panel"
          style={{
            padding: '36px 24px',
            borderRadius: '14px',
            border: '1px solid var(--border-card)',
            background: 'var(--surface)',
            textAlign: 'center',
          }}
        >
          <EmptyState
            icon={AlertTriangle}
            message={
              isAr
                ? 'غير مصرح لك بعرض تحليلات الأداء.'
                : 'You are not authorized to view performance analytics.'
            }
          />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        {headerSection}
        <ErrorState
          title={isAr ? 'تعذر تحميل تحليلات الأداء' : 'Unable to load performance analytics'}
          message={error}
          onRetry={() => setReloadTick((prev) => prev + 1)}
        />
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {headerSection}

      {/* KPI Grid */}
      <section
        aria-label={isAr ? 'مؤشرات الأداء الرئيسية' : 'Key performance indicators'}
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
          gap: '16px',
        }}
      >
        {kpiCards.map((card) => {
          const Icon = KPI_ICONS[card.id]
          const accent = KPI_ACCENTS[card.tone]
          return (
            <article
              key={card.id}
              className="panel"
              style={{
                padding: '18px 20px',
                borderRadius: '14px',
                border: '1px solid var(--border-card)',
                background: 'var(--surface)',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                gap: '12px',
                minHeight: '132px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px' }}>
                <span
                  style={{
                    fontSize: '12px',
                    fontWeight: 600,
                    color: 'var(--muted-text)',
                    lineHeight: 1.35,
                  }}
                >
                  {card.label}
                </span>
                <span
                  aria-hidden="true"
                  style={{
                    width: '32px',
                    height: '32px',
                    borderRadius: '9px',
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    background: accent.iconBg,
                    color: accent.iconColor,
                    flexShrink: 0,
                  }}
                >
                  <Icon size={16} />
                </span>
              </div>

              <div>
                <div
                  style={{
                    fontSize: '1.55rem',
                    fontWeight: 700,
                    lineHeight: 1.2,
                    fontVariantNumeric: 'tabular-nums',
                    color: card.isUnavailable ? 'var(--muted-text)' : 'var(--heading-text)',
                  }}
                >
                  {card.formattedValue}
                </div>
                <div
                  style={{
                    marginTop: '6px',
                    fontSize: '12px',
                    color: 'var(--muted-text)',
                    lineHeight: 1.35,
                  }}
                >
                  {card.subtext}
                </div>
              </div>
            </article>
          )
        })}
      </section>

      {/* Product & Distributor Performance */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',
          gap: '20px',
          alignItems: 'stretch',
        }}
      >
        {/* Product Performance */}
        <section
          className="panel"
          aria-label={isAr ? 'أداء المنتجات' : 'Product Performance'}
          style={{
            padding: '20px',
            borderRadius: '14px',
            border: '1px solid var(--border-card)',
            background: 'var(--surface)',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
            <div>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                {isAr ? 'أداء المنتجات' : 'Product Performance'}
              </h3>
              <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--muted-text)' }}>
                {isAr
                  ? 'تفصيل الكميات المسلّمة وصافي البيع الثانوي لكل منتج.'
                  : 'Delivered Sell-In volume, value, and net Sell-Out by product.'}
              </p>
            </div>
            <span
              style={{
                fontSize: '11.5px',
                fontWeight: 600,
                padding: '3px 9px',
                borderRadius: '999px',
                background: 'var(--surface-raised)',
                border: '1px solid var(--border-soft)',
                color: 'var(--muted-text)',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {productRows.length}
            </span>
          </div>

          {productRows.length === 0 ? (
            <div
              style={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                padding: '28px 16px',
                borderRadius: '12px',
                border: '1px dashed var(--border-soft)',
                background: 'var(--surface-raised)',
              }}
            >
              <EmptyState
                icon={BarChart3}
                message={
                  isAr
                    ? 'لا توجد بيانات أداء للمنتجات في الفترة المحددة.'
                    : 'No product deliveries or sell-out activity recorded for the selected period.'
                }
              />
            </div>
          ) : (
            <div
              style={{
                overflowX: 'auto',
                borderRadius: '12px',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <table className="data-table" style={{ width: '100%', borderCollapse: 'separate', borderSpacing: 0 }}>
                <thead>
                  <tr>
                    <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>
                      {isAr ? 'المنتج' : 'Product'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'البيع الأساسي' : 'Delivered Qty'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'صافي الثانوي' : 'Sell-Out Net'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'القيمة' : 'Delivered Value'}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {productRows.map((p) => (
                    <tr key={p.product_id} className="stock-ledger-row">
                      <td style={TD_STYLE}>
                        <div style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
                          {p.product_name}
                        </div>
                        <div
                          style={{
                            marginTop: '6px',
                            height: '4px',
                            borderRadius: '999px',
                            background: 'var(--border-subtle)',
                            overflow: 'hidden',
                            maxWidth: '160px',
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.min(100, Math.max(0, p.sharePct))}%`,
                              height: '100%',
                              background: 'var(--ocean, #3f6593)',
                              borderRadius: '999px',
                            }}
                          />
                        </div>
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
                        {p.deliveredQtyNum.toLocaleString(isAr ? 'ar-EG-u-nu-latn' : 'en-US')}
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', color: 'var(--muted-text)' }}>
                        {p.sellOutNetQtyNum.toLocaleString(isAr ? 'ar-EG-u-nu-latn' : 'en-US')}
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', fontWeight: 700 }}>
                        {formatCurrency(p.deliveredValueNum, 'EGP', lang)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Distributor Performance */}
        <section
          className="panel"
          aria-label={isAr ? 'أداء الموزعين' : 'Distributor Performance'}
          style={{
            padding: '20px',
            borderRadius: '14px',
            border: '1px solid var(--border-card)',
            background: 'var(--surface)',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
            <div>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                {isAr ? 'أداء الموزعين' : 'Distributor Performance'}
              </h3>
              <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--muted-text)' }}>
                {isAr
                  ? 'حجم وقيمة التسليمات التجارية حسب الموزع.'
                  : 'Commercial delivery volume and invoice value by distributor.'}
              </p>
            </div>
            <span
              style={{
                fontSize: '11.5px',
                fontWeight: 600,
                padding: '3px 9px',
                borderRadius: '999px',
                background: 'var(--surface-raised)',
                border: '1px solid var(--border-soft)',
                color: 'var(--muted-text)',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {distributorRows.length}
            </span>
          </div>

          {distributorRows.length === 0 ? (
            <div
              style={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                padding: '28px 16px',
                borderRadius: '12px',
                border: '1px dashed var(--border-soft)',
                background: 'var(--surface-raised)',
              }}
            >
              <EmptyState
                icon={Building2}
                message={
                  isAr
                    ? 'لا توجد بيانات أداء للموزعين في الفترة المحددة.'
                    : 'No distributor delivery records found for the selected period.'
                }
              />
            </div>
          ) : (
            <div
              style={{
                overflowX: 'auto',
                borderRadius: '12px',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <table className="data-table" style={{ width: '100%', borderCollapse: 'separate', borderSpacing: 0 }}>
                <thead>
                  <tr>
                    <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>
                      {isAr ? 'الموزع' : 'Distributor'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'الكمية المسلّمة' : 'Delivered Qty'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'الحصة' : 'Share'}
                    </th>
                    <th style={{ ...TH_STYLE, textAlign: 'right' }}>
                      {isAr ? 'القيمة' : 'Delivered Value'}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {distributorRows.map((d) => (
                    <tr key={d.distributor_id} className="stock-ledger-row">
                      <td style={TD_STYLE}>
                        <div style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
                          {d.distributor_name}
                        </div>
                        <div
                          style={{
                            marginTop: '6px',
                            height: '4px',
                            borderRadius: '999px',
                            background: 'var(--border-subtle)',
                            overflow: 'hidden',
                            maxWidth: '160px',
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.min(100, Math.max(0, d.sharePct))}%`,
                              height: '100%',
                              background: 'var(--emerald, #059669)',
                              borderRadius: '999px',
                            }}
                          />
                        </div>
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
                        {d.deliveredQtyNum.toLocaleString(isAr ? 'ar-EG-u-nu-latn' : 'en-US')}
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', color: 'var(--muted-text)' }}>
                        {d.sharePct.toFixed(1)}%
                      </td>
                      <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', fontWeight: 700 }}>
                        {formatCurrency(d.deliveredValueNum, 'EGP', lang)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Issued Commercial Invoices (Distributor & HCO / Standalone OCR) */}
      <section
        className="panel"
        aria-label={isAr ? 'الفواتير التجارية المصدرة' : 'Issued Commercial Invoices'}
        style={{
          padding: '20px',
          borderRadius: '14px',
          border: '1px solid var(--border-card)',
          background: 'var(--surface)',
          display: 'flex',
          flexDirection: 'column',
          gap: '14px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
              {isAr ? 'الفواتير التجارية المُصدرة (موزعين وصيدليات)' : 'Issued Commercial Invoices (Distributor & HCO)'}
            </h3>
            <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--muted-text)' }}>
              {isAr
                ? 'تشمل الفواتير المصدرة والمعتمدة في الفترة المحددة (منفصلة عن تأكيدات التسليم الميداني).'
                : 'Issued commercial invoices in the selected period (distinct from confirmed Sell-In warehouse dispatches).'}
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <span style={{ fontSize: '12.5px', fontWeight: 700, color: 'var(--ocean, #3f6593)' }}>
              {formatCurrency(Number(salesReport?.invoiced_total_egp || 0), 'EGP', lang)}
            </span>
            <span
              style={{
                fontSize: '11.5px',
                fontWeight: 600,
                padding: '3px 9px',
                borderRadius: '999px',
                background: 'var(--surface-raised)',
                border: '1px solid var(--border-soft)',
                color: 'var(--muted-text)',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {salesReport?.invoiced_count ?? 0}
            </span>
          </div>
        </div>

        {(salesReport?.invoiced_items?.length ?? 0) === 0 ? (
          <div
            style={{
              padding: '24px 16px',
              borderRadius: '12px',
              border: '1px dashed var(--border-soft)',
              background: 'var(--surface-raised)',
            }}
          >
            <EmptyState
              icon={BarChart3}
              message={
                isAr
                  ? 'لا توجد فواتير مصدرة في الفترة المحددة.'
                  : 'No issued commercial invoices found for the selected period.'
              }
            />
          </div>
        ) : (
          <div style={{ overflowX: 'auto', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
            <table className="data-table" style={{ width: '100%', borderCollapse: 'separate', borderSpacing: 0 }}>
              <thead>
                <tr>
                  <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>{isAr ? 'رقم الفاتورة' : 'Invoice #'}</th>
                  <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>{isAr ? 'تاريخ الإصدار' : 'Issue Date'}</th>
                  <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>{isAr ? 'العميل' : 'Customer'}</th>
                  <th style={{ ...TH_STYLE, textAlign: isAr ? 'right' : 'left' }}>{isAr ? 'المنتج' : 'Product'}</th>
                  <th style={{ ...TH_STYLE, textAlign: 'right' }}>{isAr ? 'الكمية' : 'Qty'}</th>
                  <th style={{ ...TH_STYLE, textAlign: 'right' }}>{isAr ? 'الصافي' : 'Net Value'}</th>
                </tr>
              </thead>
              <tbody>
                {salesReport?.invoiced_items?.map((item, idx) => (
                  <tr key={`${item.invoice_id}-${idx}`} className="stock-ledger-row">
                    <td style={{ ...TD_STYLE, fontWeight: 700 }}>{item.invoice_number}</td>
                    <td style={{ ...TD_STYLE, color: 'var(--muted-text)' }}>{item.issue_date}</td>
                    <td style={TD_STYLE}>
                      {item.counterparty_name}{' '}
                      <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                        [{item.counterparty_type.toUpperCase()}]
                      </span>
                    </td>
                    <td style={TD_STYLE}>{item.product_name || '—'}</td>
                    <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                      {Number(item.quantity).toLocaleString(isAr ? 'ar-EG-u-nu-latn' : 'en-US')}
                    </td>
                    <td style={{ ...TD_STYLE, textAlign: 'right', fontVariantNumeric: 'tabular-nums', fontWeight: 700 }}>
                      {formatCurrency(Number(item.net_amount_egp), 'EGP', lang)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export default PerformanceAnalyticsPage
