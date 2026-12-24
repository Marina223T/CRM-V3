'use client'

import { AlertCircle, Eye, RefreshCw, Search } from 'lucide-react'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Button } from '@/ui/design-system/components/Button'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import type { CreditNoteRecord } from '@/lib/invoices/invoice-service'

interface ReturnsListProps {
  items: CreditNoteRecord[]
  loading: boolean
  error: string | null
  search: string
  statusFilter: string
  onSearchChange: (value: string) => void
  onStatusFilterChange: (value: string) => void
  onSelect: (id: string) => void
  onRetry: () => void
}

export function ReturnsList({
  items,
  loading,
  error,
  search,
  statusFilter,
  onSearchChange,
  onStatusFilterChange,
  onSelect,
  onRetry,
}: ReturnsListProps) {
  const { t } = useT()

  return (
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
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search by CN #, invoice #, customer, or reason..."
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
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value)}
          aria-label="Filter by status"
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
          <option value="pending">Pending Approval</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="voided">Voided</option>
        </select>

        <Button variant="secondary" onClick={onRetry} disabled={loading}>
          <RefreshCw size={15} />
          Refresh
        </Button>
      </div>

      {error ? (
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
            <span>{error}</span>
          </div>
          <Button variant="secondary" onClick={onRetry}>
            Retry
          </Button>
        </div>
      ) : loading && items.length === 0 ? (
        <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted)' }}>
          Loading credit notes…
        </div>
      ) : items.length === 0 ? (
        <EmptyState message={t('returns.emptyState')} />
      ) : (
        <div
          style={{
            overflowX: 'auto',
            border: '1px solid var(--border)',
            borderRadius: '12px',
            background: 'var(--surface)',
          }}
        >
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                <th style={{ padding: '12px 14px' }}>Credit Note #</th>
                <th style={{ padding: '12px 14px' }}>Original Invoice</th>
                <th style={{ padding: '12px 14px' }}>Customer / Distributor</th>
                <th style={{ padding: '12px 14px' }}>Issue Date</th>
                <th style={{ padding: '12px 14px' }}>Items</th>
                <th style={{ padding: '12px 14px' }}>Total Credit</th>
                <th style={{ padding: '12px 14px' }}>Status</th>
                <th style={{ padding: '12px 14px' }}>Reason</th>
                <th style={{ padding: '12px 14px', textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((cn) => (
                <tr
                  key={cn.id}
                  onClick={() => onSelect(cn.id)}
                  style={{
                    borderBottom: '1px solid var(--border)',
                    cursor: 'pointer',
                  }}
                >
                  <td style={{ padding: '12px 14px', fontWeight: 700 }}>{cn.credit_note_number}</td>
                  <td style={{ padding: '12px 14px' }}>{cn.invoice_number || cn.invoice_id}</td>
                  <td style={{ padding: '12px 14px' }}>{cn.customer_name || cn.hco_name || cn.distributor_name || '—'}</td>
                  <td style={{ padding: '12px 14px' }}>{formatDate(cn.issue_date)}</td>
                  <td style={{ padding: '12px 14px' }}>{cn.lines?.length ?? 0}</td>
                  <td style={{ padding: '12px 14px', fontWeight: 600 }}>
                    {formatCurrency(Number(cn.total_amount || 0))}
                  </td>
                  <td style={{ padding: '12px 14px' }}>
                    <StatusPill status={cn.status} />
                    {cn.status === 'pending' && (
                      <div style={{ fontSize: '0.72rem', color: 'var(--muted)', marginTop: '3px' }}>
                        Awaiting Admin approval
                      </div>
                    )}
                  </td>
                  <td
                    style={{
                      padding: '12px 14px',
                      maxWidth: '240px',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      color: 'var(--muted)',
                    }}
                    title={cn.reason}
                  >
                    {cn.reason}
                  </td>
                  <td style={{ padding: '12px 14px', textAlign: 'right' }}>
                    <Button
                      variant="secondary"
                      onClick={(e) => {
                        e.stopPropagation()
                        onSelect(cn.id)
                      }}
                    >
                      <Eye size={14} />
                      View
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
