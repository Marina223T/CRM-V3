import { useEffect, useMemo, useState } from 'react'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { ISSUE_INVOICE_REFRESH_DOMAINS } from '@/lib/invoices/invoice-issue-helpers'
import { FileText, Plus, RefreshCw, AlertCircle, Trash2, Eye } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import { canPerformAction, useAuth } from '@/lib/auth'
import {
  invoiceApi,
  type InvoiceRecord,
  type InvoiceSummaryKPIs,
} from '@/lib/invoices/invoice-service'
import { CreateManualInvoiceModal } from './components/CreateManualInvoiceModal'

export interface InvoicesPageProps {
  onAdd?: () => void
  onItem?: (invoice: InvoiceRecord) => void
  filter?: string | null
  onClearFilter?: () => void
  role?: 'admin' | 'rep' | string
  currentUserName?: string
}

export default function InvoicesPage({
  filter,
  onClearFilter,
  role = 'admin',
}: InvoicesPageProps) {
  const { t, lang } = useT()
  const { user } = useAuth()
  const effectiveRole = user?.role || (role as import('@/lib/auth').UserRole) || 'rep'
  const canApproveInvoices = canPerformAction('canApproveInvoices', effectiveRole, user)
  const canDeleteDraft = effectiveRole !== 'rep' || canPerformAction('canDeleteData', effectiveRole, user)

  const {
    data: invoiceBundle,
    loading,
    error,
    reload: loadData,
  } = useLiveResource(
    async () => {
      const [invRes, kpiRes] = await Promise.all([
        invoiceApi.getInvoices({ page_size: 100 }),
        invoiceApi.getSummaryKPIs(),
      ])
      return { invoices: invRes.items || [], kpis: kpiRes }
    },
    ['invoices', 'cash-in', 'sell-in', 'stock'],
    [],
    { errorFallback: 'Failed to connect to invoice server.' },
  )

  const invoices = useMemo(() => invoiceBundle?.invoices || [], [invoiceBundle])
  const kpis = invoiceBundle?.kpis || null
  const isUuidFilter = Boolean(filter && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(filter))
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState(filter && !isUuidFilter ? filter : 'all')
  const [createModalOpen, setCreateModalOpen] = useState(false)
  const [selectedInvoice, setSelectedInvoice] = useState<InvoiceRecord | null>(null)

  useEffect(() => {
    if (!filter || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(filter)) return
    let cancelled = false
    void (async () => {
      try {
        const inv = await invoiceApi.getInvoice(filter)
        if (!cancelled) {
          setSelectedInvoice(inv)
          onClearFilter?.()
        }
      } catch (err: any) {
        if (!cancelled) {
          showErrorToast(err, 'Failed to load invoice details.')
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [filter, onClearFilter])
  const [issuingId, setIssuingId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<InvoiceRecord | null>(null)
  const [deleteReason, setDeleteReason] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [actionBanner, setActionBanner] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  const handleIssueInvoice = async (id: string) => {
    setIssuingId(id)
    setActionBanner(null)
    try {
      const target =
        invoices.find((inv) => inv.id === id) ||
        (selectedInvoice && selectedInvoice.id === id ? selectedInvoice : null)
      await invoiceApi.issueInvoice(id, target?.source_warehouse_id ?? undefined)
      await loadData()
      emitDataChanged('invoices', 'cash-in')
      if (selectedInvoice && selectedInvoice.id === id) {
        const updated = await invoiceApi.getInvoice(id)
        setSelectedInvoice(updated)
      }
      showSuccessToast('Invoice issued successfully.')
      setActionBanner({ kind: 'success', text: 'Invoice issued successfully.' })
    } catch (err: any) {
      const msg = showErrorToast(err, 'Failed to issue invoice.')
      setActionBanner({ kind: 'error', text: msg })
    } finally {
      setIssuingId(null)
    }
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    setActionBanner(null)
    try {
      const res = await invoiceApi.deleteInvoice(deleteTarget.id, deleteReason.trim() || undefined)
      if (selectedInvoice && selectedInvoice.id === deleteTarget.id) {
        setSelectedInvoice(null)
      }
      setDeleteTarget(null)
      setDeleteReason('')
      await loadData()
      emitDataChanged(...ISSUE_INVOICE_REFRESH_DOMAINS)
      setActionBanner({ kind: 'success', text: res.message || 'Draft invoice deleted.' })
    } catch (err: any) {
      setActionBanner({ kind: 'error', text: err.message || 'Failed to delete invoice.' })
    } finally {
      setDeleting(false)
    }
  }

  const filteredInvoices = invoices.filter((inv) => {
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase()
      const matchNum = inv.invoice_number.toLowerCase().includes(q)
      const matchDist = (inv.distributor_name || '').toLowerCase().includes(q)
      if (!matchNum && !matchDist) return false
    }
    if (statusFilter !== 'all' && inv.status.toLowerCase() !== statusFilter.toLowerCase()) {
      return false
    }
    return true
  })

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <FileText /> Commercial Sales Invoices
          </span>
          <h1>Invoices & Accounts Receivable</h1>
          <p className="story">
            Generate, issue, and manage commercial sales invoices backed strictly by confirmed Sell-in deliveries.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <Button variant="secondary" onClick={loadData} disabled={loading}>
            <RefreshCw size={16} data-icon="inline-start" /> Refresh
          </Button>
          <Button variant="primary" onClick={() => setCreateModalOpen(true)}>
            <Plus data-icon="inline-start" /> Create Invoice
          </Button>
        </div>
      </div>

      {/* KPI Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '16px',
          margin: '28px 0 24px',
        }}
      >
        <div className="panel" style={{ padding: '20px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase' }}>
            Total Invoiced
          </span>
          <strong style={{ display: 'block', fontSize: '24px', color: 'var(--heading-text)', marginTop: '4px' }}>
            {kpis ? formatCurrency(Number(kpis.total_invoiced_value_egp), 'EGP', lang) : '—'}
          </strong>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
            {kpis?.issued_invoices_count || 0} active issued invoices
          </span>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase' }}>
            Net Receivable
          </span>
          <strong style={{ display: 'block', fontSize: '24px', color: 'var(--green-text, #16a34a)', marginTop: '4px' }}>
            {kpis ? formatCurrency(Number(kpis.net_receivable_egp), 'EGP', lang) : '—'}
          </strong>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
            Total outstanding before payments
          </span>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase' }}>
            Total Credits
          </span>
          <strong style={{ display: 'block', fontSize: '24px', color: 'var(--blue-text, #3b82f6)', marginTop: '4px' }}>
            {kpis ? formatCurrency(Number(kpis.total_credited_value_egp), 'EGP', lang) : '—'}
          </strong>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
            Approved credit notes
          </span>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase' }}>
            Overdue Receivable
          </span>
          <strong style={{ display: 'block', fontSize: '24px', color: Number(kpis?.overdue_receivable_egp || 0) > 0 ? 'var(--rose-text, #ef4444)' : 'var(--heading-text)', marginTop: '4px' }}>
            {kpis ? formatCurrency(Number(kpis.overdue_receivable_egp), 'EGP', lang) : '—'}
          </strong>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
            Past due date
          </span>
        </div>
      </div>

      {/* Filter and Search Bar */}
      <div style={{ display: 'flex', gap: '12px', marginBottom: '16px' }}>
        <input
          type="search"
          placeholder="Search by invoice number or distributor..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          style={{
            flex: 1,
            padding: '10px 14px',
            borderRadius: '8px',
            border: '1px solid var(--border-soft)',
            background: 'var(--surface-raised)',
            color: 'var(--heading-text)',
            fontSize: '14px',
          }}
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          style={{
            padding: '10px 14px',
            borderRadius: '8px',
            border: '1px solid var(--border-soft)',
            background: 'var(--surface-raised)',
            color: 'var(--heading-text)',
            fontSize: '14px',
          }}
        >
          <option value="all">All Statuses</option>
          <option value="draft">Draft</option>
          <option value="issued">Issued</option>
          <option value="partially_credited">Partially Credited</option>
          <option value="fully_credited">Fully Credited</option>
          <option value="voided">Voided</option>
        </select>
      </div>

      {/* Action Banner */}
      {actionBanner && (
        <div
          style={{
            padding: '12px 16px',
            marginBottom: '16px',
            borderRadius: '10px',
            border: `1px solid ${actionBanner.kind === 'success' ? 'var(--emerald, #10b981)' : 'var(--rose-text, #ef4444)'}`,
            background: actionBanner.kind === 'success' ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.08)',
            color: actionBanner.kind === 'success' ? 'var(--emerald, #10b981)' : 'var(--rose-text, #ef4444)',
            fontSize: '14px',
            fontWeight: 600,
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <AlertCircle size={16} />
          <span>{actionBanner.text}</span>
        </div>
      )}

      {/* Main List */}
      {loading ? (
        <div style={{ textAlign: 'center', padding: '48px 0', color: 'var(--muted-text)' }}>
          Loading commercial invoices...
        </div>
      ) : error ? (
        <div style={{ textAlign: 'center', padding: '48px 0', color: 'var(--rose-text)' }}>
          <p>{error}</p>
          <Button variant="secondary" onClick={loadData} style={{ marginTop: '12px' }}>
            Retry
          </Button>
        </div>
      ) : filteredInvoices.length === 0 ? (
        <div style={{ marginTop: '32px' }}>
          <EmptyState message="No commercial invoices found." />
          <div style={{ display: 'flex', justifyContent: 'center', marginTop: '16px' }}>
            <Button variant="secondary" onClick={() => setCreateModalOpen(true)}>
              Create First Invoice
            </Button>
          </div>
        </div>
      ) : (
        <div className="collection-list">
          {filteredInvoices.map((inv) => (
            <div
              key={inv.id}
              className="collection-item"
              style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px' }}
            >
              <div>
                <strong style={{ fontSize: '15px' }}>
                  {inv.status !== 'draft'
                    ? `Invoice No. ${inv.invoice_number}`
                    : (inv.order_number || inv.invoice_number)} · {inv.customer_name || inv.distributor_name || 'Customer'}
                </strong>
                <div style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '4px' }}>
                  {inv.supplier_name || 'Navigen Pharm'}
                  {` · Supply: ${formatDate(inv.supply_date || inv.issue_date, lang)}`}
                  {inv.employee_name ? ` · Rep: ${inv.employee_name}` : ''}
                  {inv.order_code ? ` · Sell-In: ${inv.order_code}` : ''}
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
                <div style={{ textAlign: 'right' }}>
                  <b style={{ display: 'block', fontSize: '15px', color: 'var(--heading-text)' }}>
                    {formatCurrency(Number(inv.total_amount), 'EGP', lang)}
                  </b>
                  {Number(inv.credited_amount) > 0 && (
                    <small style={{ color: 'var(--blue-text, #3b82f6)' }}>
                      Credited: {formatCurrency(Number(inv.credited_amount), 'EGP', lang)}
                    </small>
                  )}
                </div>

                <StatusPill status={inv.status.charAt(0).toUpperCase() + inv.status.slice(1).replace('_', ' ')} />

                <Button
                  variant="secondary"
                  onClick={() => setSelectedInvoice(inv)}
                >
                  <Eye size={14} data-icon="inline-start" />
                  Details
                </Button>

                {inv.status === 'draft' && (canApproveInvoices || canDeleteDraft) && (
                  <>
                    {canApproveInvoices && (
                      <Button
                        variant="primary"
                        onClick={() => handleIssueInvoice(inv.id)}
                        loading={issuingId === inv.id}
                      >
                        Issue
                      </Button>
                    )}
                    {canDeleteDraft && (
                      <button
                        type="button"
                        onClick={() => { setDeleteTarget(inv); setDeleteReason('') }}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '4px',
                          padding: '8px 12px',
                          borderRadius: '8px',
                          border: '1px solid rgba(239,68,68,0.45)',
                          background: 'rgba(239,68,68,0.08)',
                          color: 'var(--rose-text, #ef4444)',
                          fontSize: '13px',
                          fontWeight: 600,
                          cursor: 'pointer',
                        }}
                      >
                        <Trash2 size={14} />
                        Delete
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Invoice Detail Modal */}
      <StandardModal
        isOpen={Boolean(selectedInvoice)}
        onClose={() => setSelectedInvoice(null)}
        title={selectedInvoice ? `${selectedInvoice.status !== 'draft' ? `Invoice No. ${selectedInvoice.invoice_number}` : selectedInvoice.invoice_number} — ${selectedInvoice.customer_name || selectedInvoice.distributor_name || 'Customer'}` : 'Invoice Details'}
        kicker="Commercial Invoice Details"
        size="lg"
        footer={
          selectedInvoice ? (
            <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', gap: '10px', flexWrap: 'wrap' }}>
              <div>
                {selectedInvoice.status === 'draft' && canDeleteDraft && (
                  <button
                    type="button"
                    onClick={() => { setDeleteTarget(selectedInvoice); setDeleteReason('') }}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                      padding: '8px 14px',
                      borderRadius: '8px',
                      border: '1px solid rgba(239,68,68,0.45)',
                      background: 'rgba(239,68,68,0.08)',
                      color: 'var(--rose-text, #ef4444)',
                      fontSize: '14px',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <Trash2 size={14} />
                    Delete Draft
                  </button>
                )}
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                {selectedInvoice.status === 'draft' && canApproveInvoices && (
                  <Button variant="primary" onClick={() => handleIssueInvoice(selectedInvoice.id)} loading={issuingId === selectedInvoice.id}>
                    Issue Invoice
                  </Button>
                )}
                <Button variant="secondary" onClick={() => setSelectedInvoice(null)}>
                  Close
                </Button>
              </div>
            </div>
          ) : undefined
        }
      >
        {selectedInvoice && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', fontSize: '14px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '12px' }}>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'رقم الفاتورة الرسمي' : 'Official Invoice No.'}</span>
                <strong style={{ fontSize: '15px' }}>
                  {selectedInvoice.status !== 'draft'
                    ? `Invoice No. ${selectedInvoice.invoice_number}`
                    : (lang === 'ar' ? 'معلق (مسودة)' : 'Pending (Draft)')}
                </strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'شركة التوريد' : 'Supplier'}</span>
                <strong style={{ fontSize: '15px' }}>{selectedInvoice.supplier_name || 'Navigen Pharm'}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'تاريخ التوريد' : 'Supply Date'}</span>
                <strong style={{ fontSize: '15px' }}>{formatDate(selectedInvoice.supply_date || selectedInvoice.issue_date, lang)}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'الموظف' : 'Employee'}</span>
                <strong style={{ fontSize: '15px' }}>{selectedInvoice.employee_name || '—'}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'واتس' : 'WhatsApp'}</span>
                <strong style={{ fontSize: '15px' }}>{selectedInvoice.whatsapp || '—'}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'العميل' : 'Customer'}</span>
                <strong style={{ fontSize: '15px' }}>{selectedInvoice.customer_name || selectedInvoice.distributor_name || '—'}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'الحالة' : 'Status'}</span>
                <strong style={{ fontSize: '15px' }}>{selectedInvoice.status.toUpperCase()}</strong>
              </div>
              <div className="panel" style={{ padding: '12px' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>{lang === 'ar' ? 'الإجمالي' : 'Grand Total'}</span>
                <strong style={{ fontSize: '15px' }}>{formatCurrency(Number(selectedInvoice.total_amount), selectedInvoice.currency || 'EGP', lang)}</strong>
              </div>
            </div>
            {(selectedInvoice.previous_account_balance != null || selectedInvoice.current_account_balance != null) && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', padding: '12px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)' }}>
                <div>
                  <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>
                    {lang === 'ar' ? 'الحساب السابق (دائن)' : 'Previous Account Balance (Credit)'}
                  </span>
                  <strong style={{ fontSize: '15px' }}>
                    {selectedInvoice.previous_account_balance != null ? formatCurrency(Number(selectedInvoice.previous_account_balance), selectedInvoice.currency || 'EGP', lang) : '—'}
                  </strong>
                </div>
                <div>
                  <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block' }}>
                    {lang === 'ar' ? 'الحساب الحالي' : 'Current Account Balance'}
                  </span>
                  <strong style={{ fontSize: '15px' }}>
                    {selectedInvoice.current_account_balance != null ? formatCurrency(Number(selectedInvoice.current_account_balance), selectedInvoice.currency || 'EGP', lang) : '—'}
                  </strong>
                </div>
              </div>
            )}
            {(selectedInvoice.lines || []).length > 0 && (
              <div style={{ overflowX: 'auto', border: '1px solid var(--border-soft)', borderRadius: '8px' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '14px' }}>
                  <thead>
                    <tr style={{ background: 'var(--input-bg)', borderBottom: '1px solid var(--border-soft)' }}>
                      <th style={{ padding: '10px 12px', textAlign: 'start' }}>{lang === 'ar' ? 'الصنف' : 'Item'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'center' }}>{lang === 'ar' ? 'الكمية' : 'Qty'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'right' }}>{lang === 'ar' ? 'السعر' : 'Price'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'right' }}>{lang === 'ar' ? 'الخصم' : 'Discount'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'right' }}>{lang === 'ar' ? 'الإجمالي' : 'Total'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'center' }}>{lang === 'ar' ? 'التشغيلية' : 'Batch'}</th>
                      <th style={{ padding: '10px 12px', textAlign: 'center' }}>{lang === 'ar' ? 'الصلاحية' : 'Expiry'}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedInvoice.lines.map((ln) => (
                      <tr key={ln.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                        <td style={{ padding: '10px 12px', fontWeight: 600 }}>
                          {ln.product_name || ln.product_code || ln.product_id || '—'}
                          {ln.location ? <span style={{ display: 'block', fontSize: '12px', color: 'var(--muted-text)' }}>Loc: {ln.location}</span> : null}
                        </td>
                        <td style={{ padding: '10px 12px', textAlign: 'center' }}>{ln.invoiced_package_quantity}</td>
                        <td style={{ padding: '10px 12px', textAlign: 'right' }}>{formatCurrency(Number(ln.unit_price), selectedInvoice.currency || 'EGP', lang)}</td>
                        <td style={{ padding: '10px 12px', textAlign: 'right' }}>
                          {ln.discount_type === 'percentage' && ln.discount_value != null
                            ? `${ln.discount_value}%`
                            : formatCurrency(Number(ln.discount_value ?? ln.line_discount ?? 0), selectedInvoice.currency || 'EGP', lang)}
                        </td>
                        <td style={{ padding: '10px 12px', textAlign: 'right', fontWeight: 700 }}>{formatCurrency(Number(ln.line_total), selectedInvoice.currency || 'EGP', lang)}</td>
                        <td style={{ padding: '10px 12px', textAlign: 'center', fontFamily: 'monospace' }}>{ln.batch_number || '—'}</td>
                        <td style={{ padding: '10px 12px', textAlign: 'center', fontFamily: 'monospace' }}>{ln.expiry_date || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </StandardModal>

      {/* Non-Dismissible Delete Confirmation Modal */}
      <StandardModal
        isOpen={Boolean(deleteTarget)}
        onClose={() => { if (!deleting) { setDeleteTarget(null); setDeleteReason('') } }}
        title="Confirm Draft Invoice Deletion"
        kicker={deleteTarget?.invoice_number || ''}
        size="sm"
        closeOnBackdrop={false}
        closeOnEscape={false}
        closeDisabled={deleting}
        footer={
          <>
            <Button variant="secondary" type="button" onClick={() => { setDeleteTarget(null); setDeleteReason('') }} disabled={deleting}>
              Cancel
            </Button>
            <Button variant="primary" type="button" onClick={handleConfirmDelete} loading={deleting} disabled={deleting}>
              <Trash2 size={14} data-icon="inline-start" />
              Confirm Delete
            </Button>
          </>
        }
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '14px' }}>
          <p style={{ margin: 0, lineHeight: 1.5 }}>
            Delete draft invoice <strong>{deleteTarget?.invoice_number}</strong> ({deleteTarget?.distributor_name || 'Distributor'})?
            Issued or financially referenced invoices cannot be deleted. Audit logs will record this deletion.
          </p>
          <input
            type="text"
            value={deleteReason}
            onChange={(e) => setDeleteReason(e.target.value)}
            placeholder="Deletion reason (optional)..."
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '10px 12px',
              borderRadius: '8px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface-raised)',
              color: 'var(--heading-text)',
              fontSize: '14px',
            }}
          />
        </div>
      </StandardModal>

      {/* Create Modal */}
      {createModalOpen && (
        <CreateManualInvoiceModal
          isOpen={createModalOpen}
          onClose={() => setCreateModalOpen(false)}
          onCreated={() => {
            setCreateModalOpen(false)
            emitDataChanged('invoices', 'sell-in', 'cash-in', 'dashboard', 'reports')
            loadData()
          }}
        />
      )}
    </section>
  )
}
