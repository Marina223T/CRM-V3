'use client'

import { useState, useEffect, useMemo, useCallback } from 'react'
import { Download, ChevronLeft, ChevronRight, RefreshCw, AlertCircle } from 'lucide-react'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatDate } from '@/lib/format'
import { reportsApi, type ReportExportLogItem } from '@/lib/reports/reports-service'

const ITEMS_PER_PAGE = 25

const REPORT_TYPE_LABELS: Record<string, string> = {
  sales_distribution: 'Sales & Distribution',
  visits_medical: 'Visits & Medical',
  inventory: 'Inventory',
  financial: 'Financial',
  targets_performance: 'Targets & Performance',
}

function formatFiltersUsed(filters: Record<string, unknown> | null | undefined): string {
  if (!filters || typeof filters !== 'object') return 'None'
  const entries = Object.entries(filters).filter(([, v]) => v !== null && v !== undefined && v !== '')
  if (entries.length === 0) return 'None'
  return entries
    .map(([k, v]) => `${k}: ${typeof v === 'string' || typeof v === 'number' ? String(v) : JSON.stringify(v)}`)
    .join(', ')
}

export default function AdminExportLogsPage() {
  const [logs, setLogs] = useState<ReportExportLogItem[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [reportTypeFilter, setReportTypeFilter] = useState('')
  const [formatFilter, setFormatFilter] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [limit, setLimit] = useState<number>(50)
  const [currentPage, setCurrentPage] = useState(1)

  const fetchLogs = useCallback(
    async (opts?: { showLoading?: boolean }) => {
      if (opts?.showLoading) {
        setLoading(true)
      }
      setLoadError(null)
      try {
        const items = await reportsApi.getExportLogs({
          limit,
          report_type: reportTypeFilter || undefined,
          export_format: formatFilter || undefined,
        })
        setLogs(Array.isArray(items) ? items : [])
      } catch (err: unknown) {
        setLoadError(err instanceof Error ? err.message : 'Failed to load export logs.')
        setLogs([])
      } finally {
        setLoading(false)
      }
    },
    [limit, reportTypeFilter, formatFilter]
  )

  useEffect(() => {
    let active = true
    reportsApi
      .getExportLogs({
        limit,
        report_type: reportTypeFilter || undefined,
        export_format: formatFilter || undefined,
      })
      .then((items) => {
        if (!active) return
        setLoadError(null)
        setLogs(Array.isArray(items) ? items : [])
      })
      .catch((err: unknown) => {
        if (!active) return
        setLoadError(err instanceof Error ? err.message : 'Failed to load export logs.')
        setLogs([])
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [limit, reportTypeFilter, formatFilter])

  const filteredLogs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return logs.filter((item) => {
      if (reportTypeFilter && item.report_type !== reportTypeFilter) return false
      if (formatFilter && item.export_format.toLowerCase() !== formatFilter.toLowerCase()) return false
      if (q) {
        const actor = (item.exported_by_name || '').toLowerCase()
        const reportLabel = (REPORT_TYPE_LABELS[item.report_type] || item.report_type).toLowerCase()
        const filtersStr = formatFiltersUsed(item.filters_applied).toLowerCase()
        if (!actor.includes(q) && !reportLabel.includes(q) && !filtersStr.includes(q)) {
          return false
        }
      }
      return true
    })
  }, [logs, reportTypeFilter, formatFilter, searchQuery])

  const totalPages = Math.max(1, Math.ceil(filteredLogs.length / ITEMS_PER_PAGE))
  const safePage = Math.min(currentPage, totalPages)
  const pageItems = filteredLogs.slice((safePage - 1) * ITEMS_PER_PAGE, safePage * ITEMS_PER_PAGE)

  return (
    <div style={{ padding: '24px 32px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div
            style={{
              width: '40px',
              height: '40px',
              borderRadius: '12px',
              background: 'rgba(37, 99, 235, 0.1)',
              color: '#2563eb',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Download size={20} />
          </div>
          <div>
            <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 700, color: 'var(--heading-text, #0f172a)' }}>
              Export Logs
            </h1>
            <p style={{ margin: '2px 0 0', fontSize: '13px', color: 'var(--muted-text, #64748b)' }}>
              History of generated CSV and Excel report exports, filters applied, and row counts.
            </p>
          </div>
        </div>

        <Button variant="secondary" type="button" onClick={() => void fetchLogs({ showLoading: true })} disabled={loading}>
          <RefreshCw size={14} />
          <span>Refresh</span>
        </Button>
      </div>

      {/* Filters */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '12px',
          alignItems: 'center',
          padding: '14px 16px',
          borderRadius: '14px',
          border: '1px solid var(--border-card, #e2e8f0)',
          background: 'var(--card-bg, #ffffff)',
        }}
      >
        <input
          type="text"
          aria-label="Search export logs"
          placeholder="Search by user, report, or filter..."
          value={searchQuery}
          onChange={(e) => {
            setSearchQuery(e.target.value)
            setCurrentPage(1)
          }}
          style={{
            flex: '1 1 220px',
            minWidth: '180px',
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-subtle, #cbd5e1)',
            fontSize: '13px',
          }}
        />

        <select
          aria-label="Filter by report type"
          value={reportTypeFilter}
          onChange={(e) => {
            setReportTypeFilter(e.target.value)
            setCurrentPage(1)
          }}
          style={{
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-subtle, #cbd5e1)',
            fontSize: '13px',
          }}
        >
          <option value="">All Reports</option>
          <option value="sales_distribution">Sales &amp; Distribution</option>
          <option value="visits_medical">Visits &amp; Medical</option>
          <option value="inventory">Inventory</option>
          <option value="financial">Financial</option>
          <option value="targets_performance">Targets &amp; Performance</option>
        </select>

        <select
          aria-label="Filter by format"
          value={formatFilter}
          onChange={(e) => {
            setFormatFilter(e.target.value)
            setCurrentPage(1)
          }}
          style={{
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-subtle, #cbd5e1)',
            fontSize: '13px',
          }}
        >
          <option value="">All Formats</option>
          <option value="csv">CSV</option>
          <option value="excel">Excel</option>
        </select>

        <select
          aria-label="Results limit"
          value={limit}
          onChange={(e) => {
            setLimit(Number(e.target.value))
            setCurrentPage(1)
          }}
          style={{
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-subtle, #cbd5e1)',
            fontSize: '13px',
          }}
        >
          <option value={50}>Last 50</option>
          <option value={100}>Last 100</option>
          <option value={200}>Last 200</option>
        </select>

        {(reportTypeFilter || formatFilter || searchQuery) && (
          <Button
            variant="text"
            type="button"
            onClick={() => {
              setReportTypeFilter('')
              setFormatFilter('')
              setSearchQuery('')
              setCurrentPage(1)
            }}
          >
            Clear filters
          </Button>
        )}
      </div>

      {/* Content */}
      {loading ? (
        <div
          style={{
            padding: '48px',
            textAlign: 'center',
            borderRadius: '16px',
            border: '1px solid var(--border-card, #e2e8f0)',
            background: 'var(--card-bg, #ffffff)',
            color: 'var(--muted-text, #64748b)',
            fontSize: '13px',
          }}
        >
          Loading export logs...
        </div>
      ) : loadError ? (
        <div
          role="alert"
          style={{
            padding: '24px',
            borderRadius: '16px',
            border: '1px solid rgba(239, 68, 68, 0.3)',
            background: 'rgba(239, 68, 68, 0.06)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: '#dc2626', fontSize: '13px' }}>
            <AlertCircle size={18} />
            <span>{loadError}</span>
          </div>
          <Button variant="secondary" type="button" onClick={() => void fetchLogs({ showLoading: true })}>
            Retry
          </Button>
        </div>
      ) : filteredLogs.length === 0 ? (
        <EmptyState message="No exports yet" />
      ) : (
        <div
          style={{
            borderRadius: '16px',
            border: '1px solid var(--border-card, #e2e8f0)',
            background: 'var(--card-bg, #ffffff)',
            overflow: 'hidden',
            boxShadow: 'var(--card-shadow)',
          }}
        >
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', minWidth: '720px', borderCollapse: 'collapse', textAlign: 'start', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-card, #e2e8f0)', background: 'var(--surface-raised, #f8fafc)' }}>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)' }}>When</th>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)' }}>Who</th>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)' }}>Report</th>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)' }}>Filters Used</th>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)', textAlign: 'end' }}>Rows</th>
                  <th style={{ padding: '12px 18px', fontWeight: 600, color: 'var(--muted-text)' }}>Format</th>
                </tr>
              </thead>
              <tbody>
                {pageItems.map((item) => (
                  <tr key={item.id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '12px 18px', whiteSpace: 'nowrap', color: 'var(--heading-text)' }}>
                      {formatDate(item.created_at)}
                    </td>
                    <td style={{ padding: '12px 18px', color: 'var(--heading-text)' }}>
                      <div style={{ fontWeight: 600 }}>{item.exported_by_name || 'Unknown'}</div>
                    </td>
                    <td style={{ padding: '12px 18px', color: 'var(--heading-text)', fontWeight: 500 }}>
                      {REPORT_TYPE_LABELS[item.report_type] || item.report_type}
                    </td>
                    <td style={{ padding: '12px 18px', color: 'var(--muted-text)', maxWidth: '280px', wordBreak: 'break-word' }}>
                      {formatFiltersUsed(item.filters_applied)}
                    </td>
                    <td style={{ padding: '12px 18px', textAlign: 'end', fontVariantNumeric: 'tabular-nums', color: 'var(--heading-text)' }}>
                      {item.row_count}
                    </td>
                    <td style={{ padding: '12px 18px' }}>
                      <StatusPill status={item.export_format.toUpperCase()} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination Footer */}
          <div
            style={{
              padding: '12px 18px',
              borderTop: '1px solid var(--border-card, #e2e8f0)',
              background: 'var(--surface-raised, #f8fafc)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
              Showing {(safePage - 1) * ITEMS_PER_PAGE + 1} to {Math.min(safePage * ITEMS_PER_PAGE, filteredLogs.length)} of {filteredLogs.length} entries
            </span>

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Button
                variant="secondary"
                type="button"
                disabled={safePage <= 1}
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                style={{ height: '32px', padding: '0 10px', fontSize: '12px' }}
              >
                <ChevronLeft size={14} />
                <span>Prev</span>
              </Button>

              <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--heading-text)', padding: '0 6px' }}>
                {safePage} / {totalPages}
              </span>

              <Button
                variant="secondary"
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                style={{ height: '32px', padding: '0 10px', fontSize: '12px' }}
              >
                <span>Next</span>
                <ChevronRight size={14} />
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
