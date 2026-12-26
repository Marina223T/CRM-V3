'use client'

import { useMemo } from 'react'
import { AlertCircle, Building, CreditCard, FileText } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import type { InvoiceRecord } from '@/lib/invoices/invoice-service'
import {
  filterOutstandingInvoices,
  getInvoiceCustomerName,
  getInvoicePaidAmount,
  getInvoicePaymentProgress,
  getInvoicePaymentStatus,
  type OutstandingStatusFilter,
} from '../cash-in-helpers'

export interface OutstandingInvoicesViewProps {
  invoices: InvoiceRecord[]
  loading?: boolean
  error?: string | null
  onRetry?: () => void
  onCollectInvoice: (invoice: InvoiceRecord) => void
  searchQuery: string
  statusFilter: OutstandingStatusFilter
  onStatusFilterChange: (status: OutstandingStatusFilter) => void
}

export function OutstandingInvoicesView({
  invoices,
  loading = false,
  error = null,
  onRetry,
  onCollectInvoice,
  searchQuery,
  statusFilter,
  onStatusFilterChange,
}: OutstandingInvoicesViewProps) {
  const { lang } = useT()

  const filteredInvoices = useMemo(
    () => filterOutstandingInvoices(invoices, searchQuery, statusFilter),
    [invoices, searchQuery, statusFilter]
  )

  const todayStr = useMemo(() => new Date().toISOString().slice(0, 10), [])

  if (error) {
    return (
      <div
        style={{
          padding: '16px 20px',
          borderRadius: '14px',
          background: 'rgba(225, 29, 72, 0.07)',
          border: '1px solid rgba(225, 29, 72, 0.25)',
          color: 'var(--rose-text, #e11d48)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13.5px' }}>
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
        {onRetry && (
          <Button type="button" variant="secondary" onClick={onRetry}>
            {lang === 'ar' ? 'إعادة المحاولة' : 'Retry'}
          </Button>
        )}
      </div>
    )
  }

  if (loading && invoices.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: '48px', color: 'var(--muted-text)' }}>
        {lang === 'ar' ? 'جاري تحميل الفواتير المستحقة...' : 'Loading outstanding invoices...'}
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
      {/* Status Filter */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
        {(
          [
            { key: 'all', label: lang === 'ar' ? 'الكل' : 'All Outstanding' },
            { key: 'unpaid', label: lang === 'ar' ? 'غير مدفوعة' : 'Unpaid' },
            { key: 'partially_paid', label: lang === 'ar' ? 'مدفوعة جزئياً' : 'Partially Paid' },
          ] as const
        ).map((opt) => {
          const active = statusFilter === opt.key
          return (
            <button
              key={opt.key}
              type="button"
              onClick={() => onStatusFilterChange(opt.key)}
              style={{
                padding: '6px 13px',
                borderRadius: '999px',
                border: active
                  ? '1px solid var(--sky, #0284c7)'
                  : '1px solid var(--border-card, #e2e8f0)',
                background: active ? 'rgba(2, 132, 199, 0.1)' : 'var(--card-bg, #ffffff)',
                color: active ? 'var(--sky, #0284c7)' : 'var(--muted-text)',
                fontSize: '12.5px',
                fontWeight: active ? 700 : 500,
                cursor: 'pointer',
              }}
            >
              {opt.label}
            </button>
          )
        })}
      </div>

      {filteredInvoices.length === 0 ? (
        <EmptyState
          message={
            searchQuery.trim() || statusFilter !== 'all'
              ? lang === 'ar'
                ? 'لا توجد فواتير مستحقة تطابق البحث.'
                : 'No outstanding invoices match your current filters.'
              : lang === 'ar'
              ? 'لا توجد فواتير مستحقة — جميع الفواتير مسددة بالكامل.'
              : 'No outstanding invoices — all issued invoices are fully settled.'
          }
        />
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
            gap: '14px',
          }}
        >
          {filteredInvoices.map((inv) => {
            const orig = Number(inv.total_amount || 0)
            const cred = Number(inv.credited_amount || 0)
            const paid = getInvoicePaidAmount(inv)
            const remaining = Number(inv.remaining_receivable || 0)
            const progress = getInvoicePaymentProgress(inv)
            const paymentStatus = getInvoicePaymentStatus(inv)
            const customerName = getInvoiceCustomerName(inv)
            const effDueDate = inv.effective_due_date || inv.due_date || null
            const isOverdue = Boolean(effDueDate && effDueDate < todayStr && remaining > 0)

            return (
              <div
                key={inv.id}
                data-testid={`outstanding-invoice-card-${inv.invoice_number}`}
                className="collection-item"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: '14px',
                  padding: '18px 20px',
                  borderRadius: '16px',
                  background: 'var(--card-bg, #ffffff)',
                  border: isOverdue
                    ? '1px solid rgba(225, 29, 72, 0.35)'
                    : '1px solid var(--border-card, #e2e8f0)',
                }}
              >
                {/* Header: Invoice # & Status */}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                    <div
                      style={{
                        width: '38px',
                        height: '38px',
                        borderRadius: '10px',
                        display: 'grid',
                        placeItems: 'center',
                        flexShrink: 0,
                        background: isOverdue ? 'rgba(225, 29, 72, 0.1)' : 'rgba(2, 132, 199, 0.08)',
                        color: isOverdue ? 'var(--rose-text, #e11d48)' : 'var(--sky, #0284c7)',
                      }}
                    >
                      <FileText size={18} />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <strong style={{ fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                        Invoice #{inv.invoice_number}
                      </strong>
                      <span
                        style={{
                          fontSize: '12.5px',
                          color: 'var(--muted-text)',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '4px',
                          marginTop: '2px',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                        title={customerName}
                      >
                        <Building size={12} style={{ flexShrink: 0 }} />
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{customerName}</span>
                      </span>
                    </div>
                  </div>

                  <span
                    style={{
                      padding: '4px 10px',
                      borderRadius: '999px',
                      fontSize: '11px',
                      fontWeight: 700,
                      whiteSpace: 'nowrap',
                      background:
                        paymentStatus === 'Partially Paid'
                          ? 'rgba(245, 158, 11, 0.14)'
                          : 'rgba(225, 29, 72, 0.1)',
                      color:
                        paymentStatus === 'Partially Paid'
                          ? 'var(--amber-text, #d97706)'
                          : 'var(--rose-text, #e11d48)',
                    }}
                  >
                    {paymentStatus === 'Partially Paid'
                      ? lang === 'ar'
                        ? 'مدفوعة جزئياً'
                        : 'Partially Paid'
                      : lang === 'ar'
                      ? 'غير مدفوعة'
                      : 'Unpaid'}
                  </span>
                </div>

                {/* Dates */}
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', color: 'var(--muted-text)' }}>
                  <span>
                    {lang === 'ar' ? 'تاريخ الإصدار:' : 'Issued:'} {formatDate(inv.issue_date)}
                  </span>
                  {effDueDate && (
                    <span style={{ color: isOverdue ? 'var(--rose-text, #e11d48)' : 'var(--muted-text)', fontWeight: isOverdue ? 600 : 400 }}>
                      {lang === 'ar' ? 'الاستحقاق:' : 'Due:'} {formatDate(effDueDate)}
                    </span>
                  )}
                </div>

                {/* Financial Breakdown */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                    gap: '8px',
                    padding: '10px 12px',
                    borderRadius: '10px',
                    background: 'var(--input-bg, #f8fafc)',
                    fontSize: '12px',
                  }}
                >
                  <div>
                    <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                      {lang === 'ar' ? 'الأصلي' : 'Original'}
                    </span>
                    <strong style={{ color: 'var(--heading-text)', fontWeight: 700 }}>
                      {formatCurrency(orig, 'EGP', lang)}
                    </strong>
                    {cred > 0 && (
                      <span style={{ display: 'block', fontSize: '10.5px', color: 'var(--amber-text, #d97706)' }}>
                        -{formatCurrency(cred, 'EGP', lang)} {lang === 'ar' ? 'خصم' : 'cr'}
                      </span>
                    )}
                  </div>
                  <div>
                    <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                      {lang === 'ar' ? 'المدفوع' : 'Paid'}
                    </span>
                    <strong style={{ color: 'var(--green-text, #10b981)', fontWeight: 700 }}>
                      {formatCurrency(paid, 'EGP', lang)}
                    </strong>
                  </div>
                  <div style={{ textAlign: 'end' }}>
                    <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                      {lang === 'ar' ? 'المتبقي' : 'Remaining'}
                    </span>
                    <strong style={{ color: isOverdue ? 'var(--rose-text, #e11d48)' : 'var(--heading-text)', fontWeight: 800 }}>
                      {formatCurrency(remaining, 'EGP', lang)}
                    </strong>
                  </div>
                </div>

                {/* Payment Progress Bar */}
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: 'var(--muted-text)', marginBottom: '5px' }}>
                    <span>{lang === 'ar' ? 'نسبة التحصيل' : 'Payment progress'}</span>
                    <span style={{ fontWeight: 700, color: 'var(--heading-text)' }}>{progress}%</span>
                  </div>
                  <div
                    style={{
                      width: '100%',
                      height: '6px',
                      borderRadius: '999px',
                      background: 'var(--border-card, #e2e8f0)',
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${progress}%`,
                        height: '100%',
                        borderRadius: '999px',
                        background: progress > 0 ? 'var(--green-text, #10b981)' : 'transparent',
                        transition: 'width 0.25s ease',
                      }}
                    />
                  </div>
                </div>

                {/* Action */}
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <Button
                    type="button"
                    variant="primary"
                    onClick={() => onCollectInvoice(inv)}
                    style={{
                      height: '36px',
                      padding: '0 14px',
                      fontSize: '12.5px',
                      fontWeight: 600,
                      width: '100%',
                      justifyContent: 'center',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                    }}
                  >
                    <CreditCard size={14} />
                    <span>{lang === 'ar' ? 'تحصيل نقد' : 'Collect Cash'}</span>
                  </Button>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
