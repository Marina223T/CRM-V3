'use client'

import { useMemo, useState } from 'react'
import { AlertCircle, Plus, RefreshCw, RotateCcw, Search } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { formatCurrency, formatDate } from '@/lib/format'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { invoiceApi, type CreditNoteRecord } from '@/lib/invoices/invoice-service'
import { returnApi, type ReturnRequestRecord } from '@/lib/returns/return-service'
import { ReturnsList } from './components/ReturnsList'
import { CreateCreditNoteModal } from './components/CreateCreditNoteModal'
import { CreditNoteDetailModal } from './components/CreditNoteDetailModal'
import { CreatePhysicalReturnModal } from './components/CreatePhysicalReturnModal'
import { PhysicalReturnDetailModal } from './components/PhysicalReturnDetailModal'
import {
  canCreateCreditNoteRole,
  filterCreditNotes,
  filterPhysicalReturns,
  getExpiredReturnsCardState,
  getReturnCustomerDisplay,
  getReturnInvoiceDisplay,
} from './returns-helpers'

export interface ReturnsPageProps {
  onAction?: (msg: string) => void
  role?: string
}

export default function ReturnsPage({ onAction, role = 'admin' }: ReturnsPageProps) {
  const { t } = useT()
  const [activeTab, setActiveTab] = useState<'physical' | 'credit-notes'>('physical')
  const [physicalSearch, setPhysicalSearch] = useState('')
  const [physicalStatusFilter, setPhysicalStatusFilter] = useState('all')
  const [physicalPage, setPhysicalPage] = useState(1)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [cnPage, setCnPage] = useState(1)
  const [createOpen, setCreateOpen] = useState(false)
  const [createPhysicalOpen, setCreatePhysicalOpen] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selectedPhysicalId, setSelectedPhysicalId] = useState<string | null>(null)

  const {
    data: physicalReturnsResponse,
    loading: physicalLoading,
    error: physicalError,
    reload: reloadPhysical,
  } = useLiveResource(
    () =>
      returnApi.listReturns({
        page: physicalPage,
        page_size: 50,
        search: physicalSearch.trim() || undefined,
        status: physicalStatusFilter !== 'all' ? physicalStatusFilter : undefined,
      }),
    ['invoices', 'stock'],
    [physicalPage, physicalSearch, physicalStatusFilter],
    { errorFallback: 'Failed to load physical return requests.' }
  )

  const {
    data: returnSummaryResponse,
    loading: returnSummaryLoading,
    error: returnSummaryError,
    reload: reloadReturnSummary,
  } = useLiveResource(
    () => returnApi.getSummary(),
    ['invoices', 'stock'],
    [],
    { errorFallback: 'Failed to load expired returns count.' }
  )

  const {
    data: cnSummaryResponse,
    reload: reloadCnSummary,
  } = useLiveResource(
    () => invoiceApi.getCreditNotesSummary(),
    ['invoices'],
    [],
    { errorFallback: 'Failed to load credit notes summary.' }
  )

  const expiredCard = getExpiredReturnsCardState({
    loading: returnSummaryLoading,
    error: returnSummaryError,
    count: returnSummaryResponse?.expired_returns_count,
  })

  const {
    data: creditNotesResponse,
    loading,
    error,
    reload,
  } = useLiveResource(
    () =>
      invoiceApi.getCreditNotes({
        page: cnPage,
        page_size: 50,
        search: search.trim() || undefined,
        status: statusFilter !== 'all' ? statusFilter : undefined,
      }),
    ['invoices'],
    [cnPage, search, statusFilter],
    { errorFallback: 'Failed to load credit notes.' }
  )

  const physicalReturns: ReturnRequestRecord[] = physicalReturnsResponse?.items || []
  const filteredPhysicalReturns = useMemo(
    () => filterPhysicalReturns(physicalReturns, physicalSearch, physicalStatusFilter),
    [physicalReturns, physicalSearch, physicalStatusFilter]
  )
  const allItems: CreditNoteRecord[] = creditNotesResponse?.items || []
  const filteredItems = useMemo(
    () => filterCreditNotes(allItems, search, statusFilter),
    [allItems, search, statusFilter]
  )

  const selectedInitialRecord = useMemo(
    () => allItems.find((item) => item.id === selectedId) || null,
    [allItems, selectedId]
  )

  const summary = useMemo(() => {
    const openReturns =
      returnSummaryResponse?.open_count ??
      physicalReturns.filter((r) =>
        ['pending', 'partially_received', 'received', 'inspected'].includes(r.status)
      ).length
    const totalPhysical =
      returnSummaryResponse?.total_count ?? physicalReturnsResponse?.total ?? physicalReturns.length
    const totalCreditNotes =
      cnSummaryResponse?.total_count ?? creditNotesResponse?.total ?? allItems.length
    const totalCredited =
      cnSummaryResponse !== undefined && cnSummaryResponse !== null
        ? Number(cnSummaryResponse.total_credited_amount || 0)
        : allItems
            .filter((item) => item.status === 'approved')
            .reduce((sum, item) => sum + Number(item.total_amount || 0), 0)

    return {
      totalPhysical,
      totalCount: totalCreditNotes,
      totalCredited,
      pendingReturns: openReturns,
    }
  }, [
    returnSummaryResponse,
    physicalReturnsResponse,
    physicalReturns,
    cnSummaryResponse,
    creditNotesResponse,
    allItems,
  ])

  const canCreate = canCreateCreditNoteRole(role)
  const physicalTotalPages = physicalReturnsResponse?.total_pages ?? 1
  const cnTotalPages = creditNotesResponse?.total_pages ?? 1

  const refreshAll = () => {
    reloadPhysical()
    reloadReturnSummary()
    reload()
    reloadCnSummary()
  }

  return (
    <section className="content">
      <div className="page-intro" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: '16px', flexWrap: 'wrap' }}>
        <div>
          <span className="eyebrow">
            <RotateCcw /> {t('returns.eyebrow')}
          </span>
          <h1>{t('returns.title')}</h1>
          <p className="story">{t('returns.story')}</p>
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <Button onClick={() => setCreatePhysicalOpen(true)}>
            <Plus size={16} />
            New Physical Return Request
          </Button>
          {canCreate && (
            <Button variant="secondary" onClick={() => setCreateOpen(true)}>
              <Plus size={16} />
              New Credit Note
            </Button>
          )}
        </div>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
          gap: '12px',
          marginTop: '24px',
        }}
      >
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border)', background: 'var(--surface)' }}>
          <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Open Physical Returns</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, marginTop: '4px' }}>{summary.pendingReturns}</div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border)', background: 'var(--surface)' }}>
          <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Total Credit Notes</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, marginTop: '4px' }}>{summary.totalCount}</div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border)', background: 'var(--surface)' }}>
          <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Total Credited Value</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, marginTop: '4px', color: 'var(--accent)' }}>
            {formatCurrency(summary.totalCredited)}
          </div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border)', background: 'var(--surface)' }}>
          <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Expired Returns</div>
          <div style={{ fontSize: '1.35rem', fontWeight: 700, marginTop: '4px' }}>
            {expiredCard.valueText}
          </div>
          <div style={{ fontSize: '0.72rem', color: expiredCard.isError ? '#ef4444' : 'var(--muted)', marginTop: '4px' }}>
            {expiredCard.caption}
          </div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: '8px', marginTop: '20px', flexWrap: 'wrap' }}>
        <Button
          variant={activeTab === 'physical' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('physical')}
        >
          Physical Returns & Inspection ({summary.totalPhysical})
        </Button>
        <Button
          variant={activeTab === 'credit-notes' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('credit-notes')}
        >
          Financial Credit Notes ({summary.totalCount})
        </Button>
      </div>

      <div style={{ marginTop: '16px' }}>
        {activeTab === 'physical' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'center' }}>
              <div style={{ position: 'relative', flex: '1 1 260px', maxWidth: '420px' }}>
                <Search
                  size={15}
                  style={{
                    position: 'absolute',
                    left: '12px',
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: 'var(--muted)',
                    pointerEvents: 'none',
                  }}
                />
                <input
                  type="text"
                  value={physicalSearch}
                  onChange={(e) => {
                    setPhysicalSearch(e.target.value)
                    setPhysicalPage(1)
                  }}
                  placeholder="Search by return #, invoice #, customer, or reason..."
                  aria-label="Search physical returns"
                  style={{
                    width: '100%',
                    padding: '9px 12px 9px 36px',
                    borderRadius: '8px',
                    border: '1px solid var(--border)',
                    background: 'var(--surface)',
                    color: 'var(--text)',
                    fontSize: '0.88rem',
                  }}
                />
              </div>

              <select
                value={physicalStatusFilter}
                onChange={(e) => {
                  setPhysicalStatusFilter(e.target.value)
                  setPhysicalPage(1)
                }}
                aria-label="Filter physical returns by status"
                style={{
                  padding: '9px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border)',
                  background: 'var(--surface)',
                  color: 'var(--text)',
                  fontSize: '0.88rem',
                }}
              >
                <option value="all">All Statuses</option>
                <option value="pending">Pending</option>
                <option value="partially_received">Partially Received</option>
                <option value="received">Received</option>
                <option value="inspected">Inspected</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
                <option value="cancelled">Cancelled</option>
              </select>

              <Button
                variant="secondary"
                onClick={() => {
                  reloadPhysical()
                  reloadReturnSummary()
                }}
                disabled={physicalLoading}
              >
                <RefreshCw size={15} />
                Refresh
              </Button>
            </div>

            {physicalError ? (
              <div
                style={{
                  padding: '16px',
                  borderRadius: '10px',
                  border: '1px solid rgba(239, 68, 68, 0.3)',
                  background: 'rgba(239, 68, 68, 0.08)',
                  color: '#ef4444',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '12px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <AlertCircle size={18} />
                  <span>{physicalError}</span>
                </div>
                <Button variant="secondary" onClick={reloadPhysical}>
                  Retry
                </Button>
              </div>
            ) : physicalLoading && filteredPhysicalReturns.length === 0 ? (
              <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted)' }}>
                Loading physical return requests...
              </div>
            ) : filteredPhysicalReturns.length === 0 ? (
              <EmptyState
                message={
                  physicalSearch.trim() || physicalStatusFilter !== 'all'
                    ? 'No physical return requests match your filters'
                    : 'No physical return requests yet'
                }
              />
            ) : (
              <>
                <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '12px', background: 'var(--surface)' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.87rem' }}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                        <th style={{ padding: '12px 14px' }}>Return #</th>
                        <th style={{ padding: '12px 14px' }}>Invoice</th>
                        <th style={{ padding: '12px 14px' }}>Customer</th>
                        <th style={{ padding: '12px 14px' }}>Warehouse</th>
                        <th style={{ padding: '12px 14px' }}>Date</th>
                        <th style={{ padding: '12px 14px' }}>Request</th>
                        <th style={{ padding: '12px 14px' }}>Receiving</th>
                        <th style={{ padding: '12px 14px' }}>Inspection</th>
                        <th style={{ padding: '12px 14px' }}>Financial</th>
                        <th style={{ padding: '12px 14px' }}>Credit Note</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredPhysicalReturns.map((ret) => (
                        <tr
                          key={ret.id}
                          onClick={() => setSelectedPhysicalId(ret.id)}
                          style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
                        >
                          <td style={{ padding: '12px 14px', fontWeight: 700 }}>{ret.return_number}</td>
                          <td style={{ padding: '12px 14px' }}>{getReturnInvoiceDisplay(ret)}</td>
                          <td style={{ padding: '12px 14px' }}>{getReturnCustomerDisplay(ret)}</td>
                          <td style={{ padding: '12px 14px' }}>{ret.receiving_warehouse_name || 'Pending'}</td>
                          <td style={{ padding: '12px 14px' }}>{formatDate(ret.created_at)}</td>
                          <td style={{ padding: '12px 14px' }}><StatusPill status={ret.request_status || ret.status} /></td>
                          <td style={{ padding: '12px 14px' }}><StatusPill status={ret.receiving_status || 'not_received'} /></td>
                          <td style={{ padding: '12px 14px' }}><StatusPill status={ret.inspection_status || 'not_started'} /></td>
                          <td style={{ padding: '12px 14px' }}><StatusPill status={ret.financial_status || 'pending'} /></td>
                          <td style={{ padding: '12px 14px' }}>{ret.credit_note_number || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {physicalTotalPages > 1 && (
                  <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: '8px' }}>
                    <Button
                      variant="secondary"
                      disabled={physicalPage <= 1 || physicalLoading}
                      onClick={() => setPhysicalPage((p) => Math.max(1, p - 1))}
                    >
                      Previous
                    </Button>
                    <span style={{ fontSize: '0.82rem', color: 'var(--muted)' }}>
                      Page {physicalPage} of {physicalTotalPages}
                    </span>
                    <Button
                      variant="secondary"
                      disabled={physicalPage >= physicalTotalPages || physicalLoading}
                      onClick={() => setPhysicalPage((p) => Math.min(physicalTotalPages, p + 1))}
                    >
                      Next
                    </Button>
                  </div>
                )}
              </>
            )}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <ReturnsList
              items={filteredItems}
              loading={loading}
              error={error}
              search={search}
              statusFilter={statusFilter}
              onSearchChange={(val) => {
                setSearch(val)
                setCnPage(1)
              }}
              onStatusFilterChange={(val) => {
                setStatusFilter(val)
                setCnPage(1)
              }}
              onSelect={(id) => setSelectedId(id)}
              onRetry={() => {
                reload()
                reloadCnSummary()
              }}
            />
            {cnTotalPages > 1 && (
              <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: '8px' }}>
                <Button
                  variant="secondary"
                  disabled={cnPage <= 1 || loading}
                  onClick={() => setCnPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <span style={{ fontSize: '0.82rem', color: 'var(--muted)' }}>
                  Page {cnPage} of {cnTotalPages}
                </span>
                <Button
                  variant="secondary"
                  disabled={cnPage >= cnTotalPages || loading}
                  onClick={() => setCnPage((p) => Math.min(cnTotalPages, p + 1))}
                >
                  Next
                </Button>
              </div>
            )}
          </div>
        )}
      </div>

      <CreatePhysicalReturnModal
        isOpen={createPhysicalOpen}
        role={role}
        onClose={() => setCreatePhysicalOpen(false)}
        onCreated={(ret) => {
          refreshAll()
          emitDataChanged('invoices', 'stock', 'dashboard', 'reports')
          onAction?.(`Return request ${ret.return_number} created`)
        }}
      />

      <PhysicalReturnDetailModal
        returnId={selectedPhysicalId}
        role={role}
        onClose={() => setSelectedPhysicalId(null)}
        onUpdated={() => {
          refreshAll()
          emitDataChanged('invoices', 'cash-in', 'stock', 'dashboard', 'reports')
        }}
      />

      {canCreate && (
        <CreateCreditNoteModal
          isOpen={createOpen}
          onClose={() => setCreateOpen(false)}
          onCreated={(cn) => {
            refreshAll()
            emitDataChanged('invoices', 'cash-in', 'stock', 'dashboard', 'reports')
            onAction?.(`Credit note ${cn.credit_note_number} created`)
          }}
        />
      )}

      <CreditNoteDetailModal
        creditNoteId={selectedId}
        initialRecord={selectedInitialRecord}
        role={role}
        onClose={() => setSelectedId(null)}
        onUpdated={() => {
          refreshAll()
          emitDataChanged('invoices', 'cash-in', 'stock', 'dashboard', 'reports')
        }}
      />
    </section>
  )
}
