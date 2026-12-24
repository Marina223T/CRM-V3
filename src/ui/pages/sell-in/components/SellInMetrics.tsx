import { CheckCircle2, Clock, FileText, TrendingUp } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import type { SellInSummaryKPIs } from '@/lib/sell-in/sell-in-service'
import type { InvoiceRecord } from '@/lib/invoices/invoice-service'

const ELIGIBLE_STATUSES = new Set([
  'issued',
  'partially_credited',
  'fully_credited',
  'partially_paid',
  'fully_paid',
])

export function SellInMetrics({
  kpis,
  invoices = [],
}: {
  kpis?: SellInSummaryKPIs | null
  invoices?: InvoiceRecord[]
}) {
  const { lang } = useT()

  const revenueNum = Number(kpis?.total_revenue_egp ?? 0)
  const issuedValueNum = Number(kpis?.issued_invoices_value_egp ?? kpis?.total_revenue_egp ?? 0)
  const outstandingNum = Number(kpis?.outstanding_receivables_egp ?? 0)
  const collectedNum = Number(kpis?.cash_collected_egp ?? 0)
  const issuedInvoicesCount = kpis?.issued_invoices_count ?? 0

  const totalRev = kpis ? formatCurrency(revenueNum, 'EGP', lang) : '—'
  const issuedInvoicesValue = kpis ? formatCurrency(issuedValueNum, 'EGP', lang) : '—'
  const outstandingReceivables = kpis ? formatCurrency(outstandingNum, 'EGP', lang) : '—'
  const cashCollected = kpis ? formatCurrency(collectedNum, 'EGP', lang) : '—'

  const collectionPct =
    revenueNum > 0 ? Math.min(100, Math.max(0, Math.round((collectedNum / revenueNum) * 100))) : 0

  // Real revenue by date / customer from eligible issued invoices only
  const eligibleInvoices = invoices.filter((inv) => ELIGIBLE_STATUSES.has(inv.status))
  const byDateMap = new Map<string, number>()
  for (const inv of eligibleInvoices) {
    const dt = inv.issue_date || '—'
    const net = Math.max(0, Number(inv.total_amount || 0) - Number(inv.credited_amount || 0))
    byDateMap.set(dt, (byDateMap.get(dt) || 0) + net)
  }
  const dateSeries = Array.from(byDateMap.entries())
    .sort((a, b) => a[0].localeCompare(b[0]))
    .slice(-8)
  const maxDateValue = dateSeries.reduce((m, [, v]) => Math.max(m, v), 0)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', marginBottom: '24px' }}>
      {/* Main Revenue Overview */}
      <div
        className="panel"
        style={{
          padding: '24px',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'space-between',
            alignItems: 'flex-end',
            gap: '16px',
          }}
        >
          <div>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
                fontSize: '12px',
                fontWeight: 600,
                letterSpacing: '0.04em',
                textTransform: 'uppercase',
                color: 'var(--muted-text)',
              }}
            >
              <TrendingUp size={14} />
              {lang === 'ar' ? 'إجمالي إيرادات Sell-in' : 'Total Sell-in Revenue'}
            </span>
            <div
              style={{
                fontSize: 'clamp(28px, 3.6vw, 38px)',
                fontWeight: 700,
                color: 'var(--heading-text)',
                letterSpacing: '-0.02em',
                lineHeight: 1.15,
                marginTop: '6px',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {totalRev}
            </div>
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '20px',
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? 'الفواتير المصدرة' : 'Issued Invoices'}
              </div>
              <div style={{ fontSize: '18px', fontWeight: 700, color: 'var(--heading-text)', marginTop: '2px' }}>
                {issuedInvoicesCount}
              </div>
            </div>
            <div style={{ width: '1px', height: '28px', background: 'var(--border-soft)' }} />
            <div>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? 'نسبة التحصيل' : 'Collection Rate'}
              </div>
              <div style={{ fontSize: '18px', fontWeight: 700, color: 'var(--emerald, #10b981)', marginTop: '2px' }}>
                {kpis ? `${collectionPct}%` : '—'}
              </div>
            </div>
          </div>
        </div>

        {/* Collection vs Outstanding progress bar */}
        <div>
          <div
            style={{
              height: '8px',
              borderRadius: '999px',
              background: 'var(--surface-sunken, rgba(148, 163, 184, 0.16))',
              overflow: 'hidden',
            }}
            aria-label={lang === 'ar' ? 'نسبة التحصيل مقابل المديونية' : 'Collection progress'}
          >
            <div
              style={{
                width: `${collectionPct}%`,
                height: '100%',
                borderRadius: '999px',
                background: 'var(--emerald, #10b981)',
                transition: 'width 0.3s ease',
              }}
            />
          </div>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              fontSize: '12px',
              color: 'var(--muted-text)',
              marginTop: '6px',
            }}
          >
            <span>
              {lang === 'ar' ? `المحصل: ${cashCollected}` : `Collected: ${cashCollected}`}
            </span>
            <span>
              {lang === 'ar' ? `المتبقي: ${outstandingReceivables}` : `Outstanding: ${outstandingReceivables}`}
            </span>
          </div>
        </div>
      </div>

      {/* Three Supporting Financial KPI Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <div
          className="panel"
          style={{
            padding: '20px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--muted-text)',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
              }}
            >
              {lang === 'ar' ? 'الفواتير المصدرة' : 'Issued Invoices'}
            </span>
            <FileText size={16} style={{ color: 'var(--ocean, #3b82f6)' }} />
          </div>
          <strong
            style={{
              fontSize: '24px',
              fontWeight: 700,
              color: 'var(--heading-text)',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            {issuedInvoicesValue}
          </strong>
          <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
            {issuedInvoicesCount} {lang === 'ar' ? 'فاتورة رسمية' : 'official invoices'}
          </span>
        </div>

        <div
          className="panel"
          style={{
            padding: '20px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--muted-text)',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
              }}
            >
              {lang === 'ar' ? 'المديونيات المستحقة' : 'Outstanding Receivables'}
            </span>
            <Clock size={16} style={{ color: 'var(--amber-text, #f59e0b)' }} />
          </div>
          <strong
            style={{
              fontSize: '24px',
              fontWeight: 700,
              color: 'var(--amber-text, #f59e0b)',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            {outstandingReceivables}
          </strong>
          <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'أرصدة الفواتير غير المسددة' : 'Unpaid invoice balances'}
          </span>
        </div>

        <div
          className="panel"
          style={{
            padding: '20px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--muted-text)',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
              }}
            >
              {lang === 'ar' ? 'النقدية المحصلة' : 'Cash Collected'}
            </span>
            <CheckCircle2 size={16} style={{ color: 'var(--emerald, #10b981)' }} />
          </div>
          <strong
            style={{
              fontSize: '24px',
              fontWeight: 700,
              color: 'var(--emerald, #10b981)',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            {cashCollected}
          </strong>
          <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'التحصيلات النقدية المؤكدة' : 'Confirmed collections'}
          </span>
        </div>
      </div>

      {/* Real Issued-Invoice Revenue Trend (only rendered when real eligible invoice dates exist) */}
      {dateSeries.length > 0 && (
        <div className="panel" style={{ padding: '20px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: '14px',
              gap: '12px',
              flexWrap: 'wrap',
            }}
          >
            <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {lang === 'ar' ? 'توزيع الإيرادات حسب تاريخ الإصدار' : 'Issued Invoice Revenue by Date'}
            </h3>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `${eligibleInvoices.length} فاتورة مؤهلة`
                : `${eligibleInvoices.length} eligible issued invoices`}
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {dateSeries.map(([dt, val]) => {
              const widthPct = maxDateValue > 0 ? Math.max(4, Math.round((val / maxDateValue) * 100)) : 0
              return (
                <div
                  key={dt}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'minmax(95px, 110px) 1fr auto',
                    alignItems: 'center',
                    gap: '12px',
                  }}
                >
                  <span style={{ fontSize: '12.5px', color: 'var(--muted-text)', fontVariantNumeric: 'tabular-nums' }}>
                    {dt !== '—' ? formatDate(dt, lang) : '—'}
                  </span>
                  <div
                    style={{
                      height: '10px',
                      borderRadius: '999px',
                      background: 'var(--surface-sunken, rgba(148, 163, 184, 0.14))',
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${widthPct}%`,
                        height: '100%',
                        borderRadius: '999px',
                        background: 'var(--ocean, #3b82f6)',
                      }}
                    />
                  </div>
                  <span
                    style={{
                      fontSize: '13px',
                      fontWeight: 600,
                      color: 'var(--heading-text)',
                      fontVariantNumeric: 'tabular-nums',
                      minWidth: '105px',
                      textAlign: 'end',
                    }}
                  >
                    {formatCurrency(val, 'EGP', lang)}
                  </span>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
