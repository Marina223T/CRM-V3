'use client'

import { useState, useEffect } from 'react'
import {
  ArrowLeft,
  BarChart2,
  CalendarDays,
  Download,
  FileSpreadsheet,
  FileText,
  Printer,
  ShieldAlert,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Skeleton } from '@/ui/design-system/components/Skeleton'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { ErrorState } from '@/ui/design-system/components/ErrorState'
import { ReportHubGrid } from './components/ReportHubGrid'
import { ReportFilters, getCurrentReportMonthLabel, type ReportFiltersState } from './components/ReportFilters'
import { SalesPerformanceReport } from './components/SalesPerformanceReport'
import { SellInVsSellOutReport } from './components/SellInVsSellOutReport'
import { VisitCoverageReport } from './components/VisitCoverageReport'
import { StockExpiryReport } from './components/StockExpiryReport'
import { InvoicesApprovalsReport } from './components/InvoicesApprovalsReport'
import { RepScorecardReport } from './components/RepScorecardReport'
import { useBackHandler } from '@/lib/useBackHandler'
import { useT } from '@/lib/i18n'
import { isReportAuthorizedForRole, REPORT_CATALOG } from './reportCatalog'
import { exportReportToExcel, validateExportPermission } from '@/lib/export/reportExport'
import { reportsApi } from '@/lib/reports/reports-service'
import { useAuth } from '@/lib/auth'
import type { UserRole } from '@/lib/auth/types'

export interface ReportsPageProps {
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
  initialReportId?: string
  onClearFilter?: () => void
  onAction?: (msg: string) => void
}

export default function ReportsPage({
  role = 'admin',
  currentUserName = 'Alex Morgan',
  currentUserId,
  businessUnit,
  initialReportId,
  onClearFilter,
  onAction,
}: ReportsPageProps) {
  const { t, lang } = useT()
  const { user } = useAuth()

  // Determine authorized initial report ID
  const defaultReportId = role === 'rep'
    ? 'rep-scorecard'
    : (initialReportId && isReportAuthorizedForRole(initialReportId, role) ? initialReportId : null)

  const [selectedReportId, setSelectedReportId] = useState<string | null>(defaultReportId)

  // React to initialReportId changes (e.g. from Dashboard drilldown)
  useEffect(() => {
    if (initialReportId && isReportAuthorizedForRole(initialReportId, role)) {
      setSelectedReportId(initialReportId)
    }
  }, [initialReportId, role])

  const [filters, setFilters] = useState<ReportFiltersState>(() => ({
    month: getCurrentReportMonthLabel(),
    regions: [],
    reps: role === 'rep' ? [currentUserName] : [],
    products: [],
  }))

  // States for loading skeleton, empty state, and error handling
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [hasError, setHasError] = useState<boolean>(false)

  const handleFilterChange = (newFilters: ReportFiltersState) => {
    setIsLoading(true)
    setFilters(newFilters)
    setTimeout(() => {
      setIsLoading(false)
    }, 250)
  }

  const handleExport = async (type: 'Excel' | 'PDF') => {
    // 1. Validate export permission
    const currentUserObj = {
      id: currentUserId,
      name: currentUserName,
      role,
      businessUnit,
      permissions: user?.permissions,
    }
    const authCheck = validateExportPermission(currentUserObj, selectedReportId || undefined)

    if (!authCheck.allowed) {
      const msg = lang === 'ar'
        ? 'ليس لديك صلاحية تصدير البيانات.'
        : (authCheck.error || "You don't have permission to export data.")
      if (onAction) onAction(msg)
      else alert(msg)
      return
    }

    if (type === 'PDF') {
      window.print()
      return
    }

    if (!selectedReportId) return

    // Map UI report ID to backend report category
    const reportTypeMap: Record<string, 'sales_distribution' | 'visits_medical' | 'inventory' | 'financial' | 'targets_performance'> = {
      'sales-performance': 'sales_distribution',
      'sell-in-vs-sell-out': 'sales_distribution',
      'visit-coverage': 'visits_medical',
      'stock-expiry': 'inventory',
      'invoices-approvals': 'financial',
      'rep-scorecard': 'visits_medical',
    }

    const backendType = reportTypeMap[selectedReportId] || 'sales_distribution'

    try {
      await reportsApi.downloadExport(backendType, 'excel', {})
      const msg = lang === 'ar' ? `تم تصدير تقرير ${getReportTitle(selectedReportId)} بنجاح.` : `Exported ${getReportTitle(selectedReportId)} successfully.`
      if (onAction) onAction(msg)
    } catch (err: unknown) {
      const status = (err as { status?: number })?.status
      if (status === 403) {
        const deniedMsg = lang === 'ar' ? 'ليس لديك صلاحية تصدير البيانات.' : "You don't have permission to export data."
        if (onAction) onAction(deniedMsg)
        else alert(deniedMsg)
        return
      }
      const errDetail = err instanceof Error ? err.message : String(err)
      const errPrefix = lang === 'ar' ? 'فشل التصدير: ' : 'Export failed: '
      if (onAction) onAction(`${errPrefix}${errDetail}`)
      else alert(`${errPrefix}${errDetail}`)
    }
  }

  const handlePrint = () => {
    window.print()
  }

  const handleRetry = () => {
    setHasError(false)
    setIsLoading(true)
    setTimeout(() => {
      setIsLoading(false)
    }, 300)
  }

  // Check if current filter produces empty results
  const isEmptyPeriod = filters.month === 'Q2 2026 (Apr - Jun)' && filters.regions.length > 3

  // Register back handler: if a report is open and not rep, go back to hub
  useBackHandler(() => {
    if (selectedReportId && role !== 'rep') {
      setSelectedReportId(null)
      onClearFilter?.()
      return true
    }
    return false
  })

  const getReportTitle = (id: string | null) => {
    switch (id) {
      case 'sales-performance':
        return t('reports.titles.salesPerformance')
      case 'sell-in-vs-sell-out':
        return t('reports.titles.sellInSellOut')
      case 'visit-coverage':
        return t('reports.titles.visitCoverage')
      case 'stock-expiry':
        return t('reports.titles.stockExpiry')
      case 'invoices-approvals':
        return t('reports.titles.invoicesApprovals')
      case 'rep-scorecard':
        return role === 'rep' ? t('reports.titles.myScorecard') : t('reports.titles.repScorecard')
      default:
        return t('reports.titles.default')
    }
  }

  const activeReportMeta = REPORT_CATALOG.find((r) => r.id === selectedReportId)

  return (
    <section className="content" style={{ paddingBottom: '60px' }}>
      {/* Page Header */}
      <div className="page-intro" style={{ marginBottom: '24px' }}>
        <div>
          <span className="eyebrow">
            <BarChart2 /> {t('reports.eyebrow')}
          </span>
          <h1>{selectedReportId ? getReportTitle(selectedReportId) : t('reports.title')}</h1>
          <p className="story">
            {role === 'rep'
              ? t('reports.storyRep')
              : selectedReportId
              ? t('reports.storyDetail')
              : t('reports.storyHub')}
          </p>
        </div>

        {/* Header Right Actions */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          {selectedReportId && (
            <>
              {role !== 'rep' && (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setSelectedReportId(null)
                    onClearFilter?.()
                  }}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                >
                  <ArrowLeft style={{ width: '15px', height: '15px' }} />
                  {t('reports.allReports')}
                </Button>
              )}
              <Button
                variant="secondary"
                onClick={() => handleExport('Excel')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  opacity: role === 'rep' ? 0.6 : 1,
                  cursor: role === 'rep' ? 'not-allowed' : 'pointer',
                }}
                title={role === 'rep' ? (lang === 'ar' ? 'التصدير غير مصرح للمندوبين' : 'Export not permitted for Representatives') : t('reports.exportExcelTitle')}
              >
                <FileSpreadsheet style={{ width: '15px', height: '15px' }} />
                {t('reports.exportExcel')}
              </Button>
              <Button
                variant="secondary"
                onClick={() => handleExport('PDF')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  opacity: role === 'rep' ? 0.6 : 1,
                  cursor: role === 'rep' ? 'not-allowed' : 'pointer',
                }}
                title={role === 'rep' ? (lang === 'ar' ? 'التصدير غير مصرح للمندوبين' : 'Export not permitted for Representatives') : t('reports.exportPdfTitle')}
              >
                <Download style={{ width: '15px', height: '15px' }} />
                {t('reports.exportPdf')}
              </Button>
              <Button
                variant="secondary"
                onClick={handlePrint}
                style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                title={t('reports.printTitle')}
              >
                <Printer style={{ width: '15px', height: '15px' }} />
                {t('reports.print')}
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Error State Banner */}
      {hasError && (
        <ErrorState
          title={t('reports.errorTitle')}
          message={t('reports.errorMessage')}
          onRetry={handleRetry}
          className="mb-6"
        />
      )}

      {/* HUB VIEW: Scoped Grid of Report Cards for the Authenticated Role */}
      {!selectedReportId && (
        <div>
          {/* Hub Filters */}
          <ReportFilters
            filters={filters}
            onChangeFilters={handleFilterChange}
            role={role}
            currentUserName={currentUserName}
            currentUserId={currentUserId}
            businessUnit={businessUnit}
          />

          {isLoading ? (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
                gap: '20px',
                marginTop: '24px',
              }}
            >
              {[1, 2, 3, 4, 5, 6].map((idx) => (
                <div key={idx} className="panel" style={{ padding: '24px', borderRadius: '24px' }}>
                  <Skeleton width="52px" height="52px" radius="50%" />
                  <div style={{ marginTop: '16px' }}>
                    <Skeleton width="60%" height="22px" radius="6px" />
                    <div style={{ marginTop: '8px' }}>
                      <Skeleton width="100%" height="16px" radius="4px" />
                    </div>
                  </div>
                  <div style={{ marginTop: '24px', display: 'flex', justifyContent: 'space-between' }}>
                    <Skeleton width="40%" height="14px" radius="4px" />
                    <Skeleton width="70px" height="32px" radius="10px" />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <ReportHubGrid onOpenReport={(id) => setSelectedReportId(id)} role={role} />
          )}
        </div>
      )}

      {/* DETAIL REPORT VIEW: Filters + Stat Capsules + Main Chart + Table */}
      {selectedReportId && (
        <div>
          {/* Top Filter Chips */}
          <ReportFilters
            filters={filters}
            onChangeFilters={handleFilterChange}
            role={role}
            currentUserName={currentUserName}
            currentUserId={currentUserId}
            businessUnit={businessUnit}
            availableFilters={activeReportMeta?.availableFilters}
          />

          {/* Loading Skeleton during data reload */}
          {isLoading && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', marginTop: '16px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px' }}>
                <Skeleton height="90px" radius="20px" />
                <Skeleton height="90px" radius="20px" />
                <Skeleton height="90px" radius="20px" />
              </div>
              <Skeleton height="260px" radius="24px" />
              <Skeleton height="220px" radius="24px" />
            </div>
          )}

          {/* Empty State */}
          {!isLoading && isEmptyPeriod && (
            <div
              className="panel"
              style={{
                padding: '48px 32px',
                borderRadius: '24px',
                textAlign: 'center',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: '16px',
                marginTop: '16px',
              }}
            >
              <EmptyState message={t('reports.emptyStateMessage')} />
              <Button
                variant="secondary"
                onClick={() => setFilters({ month: 'October 2026', regions: [], reps: [], products: [] })}
              >
                {t('reports.resetFilters')}
              </Button>
            </div>
          )}

          {/* Render Selected Report Component */}
          {!isLoading && !isEmptyPeriod && (
            <div style={{ marginTop: '8px' }}>
              {selectedReportId === 'sales-performance' && (
                <SalesPerformanceReport filters={filters} />
              )}
              {selectedReportId === 'sell-in-vs-sell-out' && (
                <SellInVsSellOutReport filters={filters} />
              )}
              {selectedReportId === 'visit-coverage' && (
                <VisitCoverageReport filters={filters} />
              )}
              {selectedReportId === 'stock-expiry' && (
                <StockExpiryReport filters={filters} />
              )}
              {selectedReportId === 'invoices-approvals' && (
                <InvoicesApprovalsReport filters={filters} />
              )}
              {selectedReportId === 'rep-scorecard' && (
                <RepScorecardReport
                  filters={filters}
                  role={role}
                  currentUserName={currentUserName}
                  currentUserId={currentUserId}
                  businessUnit={businessUnit}
                />
              )}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
