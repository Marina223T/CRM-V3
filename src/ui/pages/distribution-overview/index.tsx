import { useState } from 'react'
import {
  Boxes, FileText, Warehouse, Activity, TrendingUp, ArrowRight,
  CheckCircle2, Clock, AlertCircle, ArrowUpRight, BadgeDollarSign
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { sellInApi } from '@/lib/sell-in/sell-in-service'
import { warehouseClient } from '@/lib/inventory/inventory-service'
import { ocrApi } from '@/lib/ocr/ocr-service'
import { invoiceApi } from '@/lib/invoices/invoice-service'
import { sellOutApi } from '@/lib/sell-out/sell-out-service'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'

export interface DistributionOverviewProps {
  onNavigate: (page: string, options?: { filter?: string; overlay?: string }) => void
  role?: import('@/lib/auth/types').UserRole | string
  currentUserName?: string
}

export default function DistributionOverviewPage({
  onNavigate,
}: DistributionOverviewProps) {
  const { t, lang } = useT()

  const { data: overviewData } = useLiveResource(
    async () => {
      const [ordersRes, docsRes, whRes, soKpisRes, invRes] = await Promise.allSettled([
        sellInApi.getOrders({ page_size: 100 }),
        ocrApi.getDocuments({ limit: 200 }),
        warehouseClient.list({ activeOnly: true, pageSize: 100 }),
        sellOutApi.getSummaryKPIs({}),
        invoiceApi.getInvoices({ page_size: 100 }),
      ])
      const orders = ordersRes.status === 'fulfilled' ? (ordersRes.value.items || []) : []
      const docs = docsRes.status === 'fulfilled' ? (docsRes.value || []) : []
      const warehouses = whRes.status === 'fulfilled' ? (whRes.value.items || []) : []
      const warehousesTotal = whRes.status === 'fulfilled' ? (whRes.value.total ?? warehouses.length) : 0
      const sellOutKpis = soKpisRes.status === 'fulfilled' ? soKpisRes.value : null
      const invoices = invRes.status === 'fulfilled' ? (invRes.value.items || []) : []
      return { orders, docs, warehouses, warehousesTotal, sellOutKpis, invoices }
    },
    ['sell-in', 'invoices', 'warehouses', 'sell-out', 'stock'],
  )

  const salesOrders = overviewData?.orders || []
  const pendingInvoices = (overviewData?.docs || []).filter(
    (d) => d.status === 'needs_review' || d.status === 'extracted'
  )
  const activeWarehouses = (overviewData?.warehouses || []).filter((w) => w.is_active !== false)
  const warehousesCount = Math.max(activeWarehouses.length, overviewData?.warehousesTotal || 0)
  const issuedInvoices = (overviewData?.invoices || []).filter(
    (inv) => inv.status !== 'draft' && inv.status !== 'voided'
  )
  const issuedInvoicesRevenue = issuedInvoices.reduce(
    (sum, inv) => sum + Math.max(0, Number(inv.total_amount || 0) - Number(inv.credited_amount || 0)),
    0,
  )
  const sellOutCount = overviewData?.sellOutKpis?.transactions_count ?? 0
  const totalSellOutValue = Number(overviewData?.sellOutKpis?.total_recorded_value_egp || 0)

  const quickLinks = [
    {
      title: t('nav.invoicesSellIn'),
      desc: lang === 'ar' ? 'متابعة أوامر البيع ومطابقة الفواتير' : 'Track orders & reconcile partner invoices',
      page: 'Invoices & Sell-in',
      icon: FileText,
      badge: pendingInvoices.length > 0 ? `${pendingInvoices.length} pending` : undefined,
      color: 'var(--link-text, #35587F)',
    },
    {
      title: t('nav.warehouses'),
      desc: lang === 'ar' ? 'إدارة المخزون والمستودعات الإقليمية' : 'Fulfillment hubs, stock balance & batch tracking',
      page: 'Warehouses',
      icon: Warehouse,
      color: 'var(--green-text, #059669)',
    },
    {
      title: t('nav.sellOut'),
      desc: lang === 'ar' ? 'حركة المبيعات في الصيدليات ومعدل الدوران' : 'Pharmacy sell-out velocity & prescription demand',
      page: 'Sell-out',
      icon: Activity,
      color: 'var(--sky, #0284c7)',
    },
    {
      title: t('nav.performanceAnalytics'),
      desc: lang === 'ar' ? 'مقارنة المبيعات المباشرة بالاستهلاك الفعلي' : 'Sell-in vs Sell-out correlation & trend analytics',
      page: 'Performance Analytics',
      icon: TrendingUp,
      color: 'var(--purple-text, #7c3aed)',
    },
    {
      title: t('nav.cashIn'),
      desc: lang === 'ar' ? 'التحصيلات النقدية وتخصيص الفواتير وكشوف الحسابات' : 'Customer collections, invoice allocations & statement ledger',
      page: 'Cash In',
      icon: BadgeDollarSign,
      color: 'var(--sky, #0284c7)',
    },
  ]

  return (
    <section className="content" style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Page Intro */}
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <Boxes /> {t('distributionOverview.eyebrow')}
          </span>
          <h1>{t('distributionOverview.title')}</h1>
          <p className="story">{t('distributionOverview.story')}</p>
        </div>
      </div>

      {/* KPI Cards Grid */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <div
          style={{
            background: 'var(--card-bg, #ffffff)',
            borderRadius: '16px',
            padding: '20px',
            border: '1px solid var(--border-card, var(--border-soft))',
            boxShadow: 'var(--card-shadow)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
              {t('distributionOverview.totalSellIn')}
            </span>
            <div style={{ padding: '6px', borderRadius: '8px', background: 'rgba(59, 130, 246, 0.12)', color: 'var(--link-text, #2563eb)' }}>
              <ArrowUpRight size={16} />
            </div>
          </div>
          <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)' }}>
            {formatCurrency(issuedInvoicesRevenue)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {issuedInvoices.length} {lang === 'ar' ? 'فاتورة مصدرة' : 'issued invoices'} · {salesOrders.length}{' '}
            {lang === 'ar' ? 'أمر بيع' : 'sales orders in pipeline'}
          </span>
        </div>

        <div
          style={{
            background: 'var(--card-bg, #ffffff)',
            borderRadius: '16px',
            padding: '20px',
            border: '1px solid var(--border-card, var(--border-soft))',
            boxShadow: 'var(--card-shadow)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
              {t('distributionOverview.pendingInvoices')}
            </span>
            <div style={{ padding: '6px', borderRadius: '8px', background: 'var(--amber-bg, rgba(245, 158, 11, 0.15))', color: 'var(--amber-text, #b45309)' }}>
              <Clock size={16} />
            </div>
          </div>
          <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)' }}>
            {pendingInvoices.length}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--amber-text, #b45309)', fontWeight: 600 }}>
            {lang === 'ar' ? 'بانتظار التحقق والاعتماد' : 'Awaiting compliance review'}
          </span>
        </div>

        <div
          style={{
            background: 'var(--card-bg, #ffffff)',
            borderRadius: '16px',
            padding: '20px',
            border: '1px solid var(--border-card, var(--border-soft))',
            boxShadow: 'var(--card-shadow)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
              {t('distributionOverview.warehousesCount')}
            </span>
            <div style={{ padding: '6px', borderRadius: '8px', background: 'var(--green-bg, rgba(16, 185, 129, 0.12))', color: 'var(--green-text, #059669)' }}>
              <Warehouse size={16} />
            </div>
          </div>
          <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)' }}>
            {warehousesCount}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'مستودع مسجل' : 'registered warehouses'}
          </span>
        </div>

        <div
          style={{
            background: 'var(--card-bg, #ffffff)',
            borderRadius: '16px',
            padding: '20px',
            border: '1px solid var(--border-card, var(--border-soft))',
            boxShadow: 'var(--card-shadow)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontWeight: 600 }}>
              {t('distributionOverview.totalSellOut')}
            </span>
            <div style={{ padding: '6px', borderRadius: '8px', background: 'rgba(139, 92, 246, 0.14)', color: 'var(--purple-text, #7c3aed)' }}>
              <Activity size={16} />
            </div>
          </div>
          <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)' }}>
            {formatCurrency(totalSellOutValue)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', fontWeight: 600 }}>
            {sellOutCount} {lang === 'ar' ? 'حركة بيع مسجلة' : 'sell-out transactions'}
          </span>
        </div>
      </div>

      {/* Quick Access Section */}
      <div>
        <h2 style={{ fontSize: '16px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'وحدات إدارة التوزيع' : 'Distribution Workspaces'}
        </h2>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: '16px',
          }}
        >
          {quickLinks.map((link) => {
            const Icon = link.icon
            return (
              <button
                key={link.page}
                type="button"
                onClick={() => onNavigate(link.page)}
                style={{
                  background: 'var(--card-bg, #ffffff)',
                  border: '1px solid var(--border-card, var(--border-soft))',
                  boxShadow: 'var(--card-shadow)',
                  borderRadius: '16px',
                  padding: '20px',
                  textAlign: 'start',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '12px',
                  transition: 'transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <div
                    style={{
                      width: '40px',
                      height: '40px',
                      borderRadius: '10px',
                      background: 'var(--input-bg)',
                      display: 'grid',
                      placeItems: 'center',
                      color: link.color,
                    }}
                  >
                    <Icon size={20} />
                  </div>
                  {link.badge && (
                    <span
                      style={{
                        fontSize: '11px',
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: '99px',
                        background: 'var(--amber, #f59e0b)',
                        color: '#000F22',
                      }}
                    >
                      {link.badge}
                    </span>
                  )}
                </div>
                <div>
                  <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 4px', color: 'var(--heading-text)' }}>
                    {link.title}
                  </h3>
                  <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: 0, lineHeight: 1.4 }}>
                    {link.desc}
                  </p>
                </div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    fontSize: '12px',
                    fontWeight: 600,
                    color: 'var(--link-text)',
                    marginTop: 'auto',
                    paddingTop: '8px',
                  }}
                >
                  <span>{lang === 'ar' ? 'فتح الوحدة' : 'Open Workspace'}</span>
                  <ArrowRight size={14} />
                </div>
              </button>
            )
          })}
        </div>
      </div>
    </section>
  )
}
