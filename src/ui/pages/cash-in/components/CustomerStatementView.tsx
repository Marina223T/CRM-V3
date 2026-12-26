'use client'

import { useState, useMemo } from 'react'
import { Building, Printer } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import type { CashReceiptRecord, DistributorARSummary } from '@/lib/cash-in/cash-in-service'
import type { InvoiceRecord } from '@/lib/invoices/invoice-service'
import {
  getCustomerStatementInvoices,
  getInvoicePaidAmount,
  getInvoicePaymentStatus,
  summarizeCustomerStatementInvoices,
} from '../cash-in-helpers'

export interface CustomerStatementViewProps {
  receipts: CashReceiptRecord[]
  distributorSummary: DistributorARSummary[]
  invoices?: InvoiceRecord[]
  invoicesLoading?: boolean
  initialDistributorId?: string | null
  onCollectPayment?: (distributorId: string) => void
}

export function CustomerStatementView({
  receipts,
  distributorSummary,
  invoices = [],
  invoicesLoading = false,
  initialDistributorId = null,
  onCollectPayment,
}: CustomerStatementViewProps) {
  const { lang } = useT()
  const [selectedDistributorId, setSelectedDistributorId] = useState<string>(
    initialDistributorId || distributorSummary[0]?.distributor_id || '',
  )

  const currentDistributor = useMemo(() => {
    return distributorSummary.find((d) => d.distributor_id === selectedDistributorId)
  }, [distributorSummary, selectedDistributorId])

  const customerInvoices = useMemo(
    () => getCustomerStatementInvoices(invoices, selectedDistributorId),
    [invoices, selectedDistributorId]
  )

  const creditBalance = Number(currentDistributor?.credit_balance || 0)

  const statementTotals = useMemo(() => {
    if (customerInvoices.length > 0 || !currentDistributor) {
      const invTotals = summarizeCustomerStatementInvoices(customerInvoices)
      return {
        totalInvoiced: invTotals.totalInvoiced,
        totalCredited: invTotals.totalCredited,
        totalCollected: Number((invTotals.totalCollected + creditBalance).toFixed(2)),
        totalRemaining: Number((invTotals.totalRemaining - creditBalance).toFixed(2)),
      }
    }
    return {
      totalInvoiced: Number(currentDistributor.total_invoiced),
      totalCredited: Number(currentDistributor.total_credited),
      totalCollected: Number(currentDistributor.total_paid),
      totalRemaining: Number(currentDistributor.net_balance ?? currentDistributor.outstanding),
    }
  }, [customerInvoices, currentDistributor, creditBalance])

  const distributorReceipts = useMemo(() => {
    if (!selectedDistributorId) return []
    return receipts
      .filter((r) => r.distributor_id === selectedDistributorId || r.hco_id === selectedDistributorId)
      .sort((a, b) => new Date(b.receipt_date).getTime() - new Date(a.receipt_date).getTime())
  }, [receipts, selectedDistributorId])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Distributor Selector & Statement Actions */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '14px',
          padding: '16px 20px',
          borderRadius: '16px',
          background: 'var(--card-bg, #ffffff)',
          border: '1px solid var(--border-card, #e2e8f0)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flex: '1 1 280px' }}>
          <Building size={18} style={{ color: 'var(--sky, #0284c7)' }} />
          <div style={{ flex: 1 }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: 600, color: 'var(--muted-text)', marginBottom: '3px' }}>
              {lang === 'ar' ? 'اختر الموزع' : 'Select Distributor'}
            </label>
            <select
              value={selectedDistributorId}
              onChange={(e) => setSelectedDistributorId(e.target.value)}
              style={{
                width: '100%',
                height: '38px',
                padding: '0 12px',
                borderRadius: '10px',
                border: '1px solid var(--border-input, #cbd5e1)',
                background: 'var(--surface-raised, #ffffff)',
                color: 'var(--heading-text)',
                fontSize: '13.5px',
                fontWeight: 600,
              }}
            >
              {distributorSummary.map((d) => (
                <option key={d.distributor_id} value={d.distributor_id}>
                  {d.distributor_name} — ({formatCurrency(Number(d.outstanding), 'EGP', lang)})
                </option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Button
            type="button"
            variant="secondary"
            onClick={() => window.print()}
            style={{
              height: '38px',
              padding: '0 14px',
              fontSize: '12.5px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <Printer size={15} />
            <span>{lang === 'ar' ? 'طباعة كشف الحساب' : 'Print Statement'}</span>
          </Button>

          {onCollectPayment && selectedDistributorId && (
            <Button
              type="button"
              variant="primary"
              onClick={() => onCollectPayment(selectedDistributorId)}
              style={{
                height: '38px',
                padding: '0 16px',
                fontSize: '12.5px',
                fontWeight: 700,
              }}
            >
              {lang === 'ar' ? 'تحصيل نقد' : 'Collect Cash'}
            </Button>
          )}
        </div>
      </div>

      {/* Customer Financial Summary Card (Reconciled with Invoice Rows) */}
      {(currentDistributor || customerInvoices.length > 0) && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: '12px',
            padding: '20px',
            borderRadius: '16px',
            background: 'var(--card-bg, #ffffff)',
            border: '1px solid var(--border-card, #e2e8f0)',
          }}
        >
          <div>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'إجمالي المفوتر' : 'Total Invoiced'}
            </span>
            <strong style={{ fontSize: '18px', color: 'var(--heading-text)', display: 'block', marginTop: '2px' }}>
              {formatCurrency(statementTotals.totalInvoiced, 'EGP', lang)}
            </strong>
          </div>

          <div>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'إجمالي المردودات/الخصومات' : 'Total Credited'}
            </span>
            <strong style={{ fontSize: '18px', color: 'var(--amber-text, #d97706)', display: 'block', marginTop: '2px' }}>
              {formatCurrency(statementTotals.totalCredited, 'EGP', lang)}
            </strong>
          </div>

          <div>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'إجمالي المحصّل' : 'Total Collected'}
            </span>
            <strong style={{ fontSize: '18px', color: 'var(--green-text, #10b981)', display: 'block', marginTop: '2px' }}>
              {formatCurrency(statementTotals.totalCollected, 'EGP', lang)}
            </strong>
          </div>

          <div>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'صافي الرصيد المستحق' : 'Net Balance'}
            </span>
            <strong
              style={{
                fontSize: '18px',
                color: statementTotals.totalRemaining > 0 ? 'var(--heading-text)' : 'var(--green-text, #10b981)',
                display: 'block',
                marginTop: '2px',
              }}
            >
              {formatCurrency(statementTotals.totalRemaining, 'EGP', lang)}
            </strong>
          </div>

          {Number(currentDistributor?.credit_balance || 0) > 0 && (
            <div>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {lang === 'ar' ? 'رصيد دائن (زيادة تحصيل)' : 'Credit Balance'}
              </span>
              <strong style={{ fontSize: '18px', color: 'var(--green-text, #10b981)', display: 'block', marginTop: '2px' }}>
                {formatCurrency(Number(currentDistributor?.credit_balance || 0), 'EGP', lang)}
              </strong>
            </div>
          )}

          {currentDistributor?.grace_period_days != null && (
            <div>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {lang === 'ar' ? 'مدة السماح' : 'Grace Period'}
              </span>
              <strong style={{ fontSize: '18px', color: 'var(--heading-text)', display: 'block', marginTop: '2px' }}>
                {currentDistributor.grace_period_days} {lang === 'ar' ? 'يوم' : 'days'}
              </strong>
            </div>
          )}
        </div>
      )}

      {/* Invoice-Level Statement Table */}
      <div
        style={{
          borderRadius: '16px',
          background: 'var(--card-bg, #ffffff)',
          border: '1px solid var(--border-card, #e2e8f0)',
          overflow: 'hidden',
        }}
      >
        <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
          <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700 }}>
            {lang === 'ar' ? 'تفاصيل الفواتير' : 'Invoice-Level Statement'}
          </h3>
        </div>

        {invoicesLoading && customerInvoices.length === 0 ? (
          <div style={{ padding: '36px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13.5px' }}>
            {lang === 'ar' ? 'جاري تحميل الفواتير...' : 'Loading customer invoices...'}
          </div>
        ) : customerInvoices.length === 0 ? (
          <div style={{ padding: '36px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13.5px' }}>
            {lang === 'ar' ? 'لا توجد فواتير صادرة لهذا العميل.' : 'No issued invoices found for this customer.'}
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'start' }}>
              <thead>
                <tr style={{ background: 'var(--input-bg)', borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'رقم الفاتورة' : 'Invoice #'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'تاريخ الإصدار' : 'Issue Date'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'المبلغ الأصلي' : 'Original'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'المرتجع/الخصم' : 'Credited'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'المحصّل' : 'Collected'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'الرصيد المتبقي' : 'Remaining'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'حالة الدفع' : 'Payment Status'}</th>
                </tr>
              </thead>
              <tbody>
                {customerInvoices.map((inv) => {
                  const orig = Number(inv.total_amount || 0)
                  const credited = Number(inv.credited_amount || 0)
                  const collected = getInvoicePaidAmount(inv)
                  const remaining = Number(inv.remaining_receivable || 0)
                  const payStatus = getInvoicePaymentStatus(inv)
                  return (
                    <tr key={inv.id} style={{ borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
                      <td style={{ padding: '12px 16px', fontWeight: 700, color: 'var(--heading-text)' }}>
                        #{inv.invoice_number}
                      </td>
                      <td style={{ padding: '12px 16px', color: 'var(--muted-text)' }}>
                        {formatDate(inv.issue_date)}
                      </td>
                      <td style={{ padding: '12px 16px', fontWeight: 600 }}>
                        {formatCurrency(orig, 'EGP', lang)}
                      </td>
                      <td style={{ padding: '12px 16px', color: credited > 0 ? 'var(--amber-text, #d97706)' : 'var(--muted-text)' }}>
                        {formatCurrency(credited, 'EGP', lang)}
                      </td>
                      <td style={{ padding: '12px 16px', fontWeight: 600, color: collected > 0 ? 'var(--green-text, #10b981)' : 'var(--muted-text)' }}>
                        {formatCurrency(collected, 'EGP', lang)}
                      </td>
                      <td style={{ padding: '12px 16px', fontWeight: 700, color: remaining > 0 ? 'var(--heading-text)' : 'var(--green-text, #10b981)' }}>
                        {formatCurrency(remaining, 'EGP', lang)}
                      </td>
                      <td style={{ padding: '12px 16px' }}>
                        <span
                          style={{
                            padding: '3px 9px',
                            borderRadius: '999px',
                            fontSize: '11px',
                            fontWeight: 700,
                            background:
                              payStatus === 'Paid' || payStatus === 'Credited'
                                ? 'rgba(16, 185, 129, 0.12)'
                                : payStatus === 'Partially Paid'
                                ? 'rgba(245, 158, 11, 0.14)'
                                : 'rgba(225, 29, 72, 0.1)',
                            color:
                              payStatus === 'Paid' || payStatus === 'Credited'
                                ? 'var(--green-text, #10b981)'
                                : payStatus === 'Partially Paid'
                                ? 'var(--amber-text, #d97706)'
                                : 'var(--rose-text, #e11d48)',
                          }}
                        >
                          {payStatus}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Receipts Table */}
      <div
        style={{
          borderRadius: '16px',
          background: 'var(--card-bg, #ffffff)',
          border: '1px solid var(--border-card, #e2e8f0)',
          overflow: 'hidden',
        }}
      >
        <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
          <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700 }}>
            {lang === 'ar' ? 'سجل الإيصالات والتحصيلات النقدية' : 'Cash Receipts & Collections Ledger'}
          </h3>
        </div>

        {distributorReceipts.length === 0 ? (
          <div style={{ padding: '48px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13.5px' }}>
            {lang === 'ar' ? 'لا توجد إيصالات نقدية مسجلة لهذا الموزع.' : 'No cash receipts recorded for this distributor.'}
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'start' }}>
              <thead>
                <tr style={{ background: 'var(--input-bg)', borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'رقم الإيصال' : 'Receipt #'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'التاريخ' : 'Date'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'المبلغ' : 'Amount'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'الحالة' : 'Status'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'الفواتير المغطاة' : 'Allocated Invoices'}</th>
                  <th style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'ملاحظات' : 'Notes'}</th>
                </tr>
              </thead>
              <tbody>
                {distributorReceipts.map((r) => (
                  <tr key={r.id} style={{ borderBottom: '1px solid var(--border-card, #e2e8f0)' }}>
                    <td style={{ padding: '12px 16px', fontWeight: 700, color: 'var(--heading-text)' }}>{r.receipt_number}</td>
                    <td style={{ padding: '12px 16px', color: 'var(--muted-text)' }}>{r.receipt_date}</td>
                    <td style={{ padding: '12px 16px', fontWeight: 700, color: r.status === 'voided' ? 'var(--muted-text)' : 'var(--green-text, #10b981)', textDecoration: r.status === 'voided' ? 'line-through' : 'none' }}>
                      {formatCurrency(Number(r.amount), 'EGP', lang)}
                    </td>
                    <td style={{ padding: '12px 16px' }}>
                      <span
                        style={{
                          padding: '3px 8px',
                          borderRadius: '99px',
                          fontSize: '11px',
                          fontWeight: 700,
                          background: r.status === 'voided' ? 'rgba(100, 116, 139, 0.12)' : 'rgba(16, 185, 129, 0.12)',
                          color: r.status === 'voided' ? 'var(--muted-text)' : 'var(--green-text, #10b981)',
                        }}
                      >
                        {r.status === 'voided' ? (lang === 'ar' ? 'ملغى' : 'Voided') : (lang === 'ar' ? 'مؤكد' : 'Confirmed')}
                      </span>
                    </td>
                    <td style={{ padding: '12px 16px', fontSize: '12px', color: 'var(--muted-text)' }}>
                      {(r.allocations || []).map((a) => `${a.invoice_number || 'INV'} (${formatCurrency(Number(a.allocated_amount), 'EGP', lang)})`).join(', ') || '—'}
                    </td>
                    <td style={{ padding: '12px 16px', color: 'var(--muted-text)', fontSize: '12px' }}>
                      {r.status === 'voided' && r.void_reason ? `[Voided: ${r.void_reason}] ` : ''}{r.notes || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
