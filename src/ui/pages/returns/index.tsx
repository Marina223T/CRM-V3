'use client'

import { useMemo, useState } from 'react'
import { Plus, RotateCcw } from 'lucide-react'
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
import { canCreateCreditNoteRole, filterCreditNotes } from './returns-helpers'

export interface ReturnsPageProps {
  onAction?: (msg: string) => void
  role?: string
}

export default function ReturnsPage({ onAction, role = 'admin' }: ReturnsPageProps) {
  const { t } = useT()
  const [activeTab, setActiveTab] = useState<'physical' | 'credit-notes'>('physical')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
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
    () => returnApi.listReturns({ page_size: 100 }),
    ['invoices', 'stock'],
    [],
    { errorFallback: 'Failed to load physical return requests.' }
  )

  const {
    data: creditNotesResponse,
    loading,
    error,
    reload,
  } = useLiveResource(
    () => invoiceApi.getCreditNotes({ page_size: 100 }),
    ['invoices'],
    [],
    { errorFallback: 'Failed to load credit notes.' }
  )

  const physicalReturns: ReturnRequestRecord[] = physicalReturnsResponse?.items || []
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
    const approved = allItems.filter((item) => item.status === 'approved')
    const totalCredited = approved.reduce((sum, item) => sum + Number(item.total_amount || 0), 0)
    const pendingReturns = physicalReturns.filter((r) =>
      ['pending', 'partially_received', 'received', 'inspected'].includes(r.status)
    ).length
    return {
      totalCount: allItems.length,
      approvedCount: approved.length,
      totalCredited,
      pendingReturns,
    }
  }, [allItems, physicalReturns])

  const canCreate = canCreateCreditNoteRole(role)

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
            New Physical Return
          </Button>
          {canCreate && (
            <Button variant="secondary" onClick={() => setCreateOpen(true)}>
              <Plus size={16} />
              {t('returns.newRequest')}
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
      </div>

      <div style={{ display: 'flex', gap: '8px', marginTop: '20px' }}>
        <Button
          variant={activeTab === 'physical' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('physical')}
        >
          Physical Returns & Inspection ({physicalReturns.length})
        </Button>
        <Button
          variant={activeTab === 'credit-notes' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('credit-notes')}
        >
          Financial Credit Notes ({allItems.length})
        </Button>
      </div>

      <div style={{ marginTop: '16px' }}>
        {activeTab === 'physical' ? (
          physicalError ? (
            <div style={{ color: '#ef4444' }}>{physicalError}</div>
          ) : physicalLoading && physicalReturns.length === 0 ? (
            <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted)' }}>
              Loading physical return requests...
            </div>
          ) : physicalReturns.length === 0 ? (
            <EmptyState message="No physical return requests yet" />
          ) : (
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
                  {physicalReturns.map((ret) => (
                    <tr
                      key={ret.id}
                      onClick={() => setSelectedPhysicalId(ret.id)}
                      style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
                    >
                      <td style={{ padding: '12px 14px', fontWeight: 700 }}>{ret.return_number}</td>
                      <td style={{ padding: '12px 14px' }}>{ret.invoice_number || ret.invoice_id}</td>
                      <td style={{ padding: '12px 14px' }}>{ret.distributor_name || '—'}</td>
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
          )
        ) : (
          <ReturnsList
            items={filteredItems}
            loading={loading}
            error={error}
            search={search}
            statusFilter={statusFilter}
            onSearchChange={setSearch}
            onStatusFilterChange={setStatusFilter}
            onSelect={(id) => setSelectedId(id)}
            onRetry={reload}
          />
        )}
      </div>

      <CreatePhysicalReturnModal
        isOpen={createPhysicalOpen}
        role={role}
        onClose={() => setCreatePhysicalOpen(false)}
        onCreated={(ret) => {
          reloadPhysical()
          emitDataChanged('invoices', 'stock', 'dashboard', 'reports')
          onAction?.(`Return request ${ret.return_number} created`)
        }}
      />

      <PhysicalReturnDetailModal
        returnId={selectedPhysicalId}
        role={role}
        onClose={() => setSelectedPhysicalId(null)}
        onUpdated={() => {
          reloadPhysical()
          reload()
          emitDataChanged('invoices', 'cash-in', 'stock', 'dashboard', 'reports')
        }}
      />

      {canCreate && (
        <CreateCreditNoteModal
          isOpen={createOpen}
          onClose={() => setCreateOpen(false)}
          onCreated={(cn) => {
            reload()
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
          reload()
          emitDataChanged('invoices', 'cash-in', 'stock', 'dashboard', 'reports')
        }}
      />
    </section>
  )
}
