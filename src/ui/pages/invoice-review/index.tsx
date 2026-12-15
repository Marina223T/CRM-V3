import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'

export interface InvoiceReviewPageProps {
  invoiceName?: string | null
  onClose: () => void
  onAction: (msg: string) => void
}

export default function InvoiceReviewPage({
  invoiceName,
  onClose,
}: InvoiceReviewPageProps) {
  const { lang } = useT()
  const { data: invoice, loading } = useLiveResource<InvoiceRecord | null>(
    async () => {
      const res = await invoiceApi.getInvoices({ page_size: 50 })
      const items = res.items || []
      const invNum = invoiceName ? invoiceName.split('·')[0].trim() : ''
      const found = invNum
        ? items.find((i) => i.invoice_number === invNum || i.id === invoiceName)
        : items[0]
      return found || null
    },
    ['invoices'],
    [invoiceName],
  )

  return (
    <StandardModal
      isOpen
      onClose={onClose}
      kicker={lang === 'ar' ? 'تفاصيل الفاتورة' : 'INVOICE DETAIL'}
      title={invoice?.invoice_number || invoiceName || (lang === 'ar' ? 'الفاتورة' : 'Invoice')}
      size="md"
    >
      {loading ? (
        <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted-text)' }}>
          {lang === 'ar' ? 'جاري التحميل...' : 'Loading invoice...'}
        </div>
      ) : !invoice ? (
        <EmptyState
          message={lang === 'ar' ? 'اختر فاتورة من القائمة لعرض تفاصيلها.' : 'Invoice not found. Select an invoice from the list to view its details.'}
        />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', fontSize: '13px' }}>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'العميل' : 'Customer'}
              </span>
              <strong>{invoice.customer_name || invoice.distributor_name || invoice.hco_name || '—'}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الحالة' : 'Status'}
              </span>
              <strong>{invoice.status}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'تاريخ الإصدار' : 'Issue Date'}
              </span>
              <strong>{formatDate(invoice.issue_date)}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الإجمالي' : 'Total'}
              </span>
              <strong>{formatCurrency(Number(invoice.total_amount || 0))}</strong>
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '8px' }}>
            <Button variant="secondary" type="button" onClick={onClose}>
              {lang === 'ar' ? 'إغلاق' : 'Close'}
            </Button>
          </div>
        </div>
      )}
    </StandardModal>
  )
}
