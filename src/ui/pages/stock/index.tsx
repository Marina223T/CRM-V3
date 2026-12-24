import { useState, useMemo, useEffect, useCallback } from 'react'
import {
  Package,
  ArrowDownLeft,
  Sliders,
  Send,
  RefreshCw,
  AlertCircle,
  Boxes,
  AlertTriangle,
  ShieldCheck,
  Clock,
  Layers,
  Plus,
  ShoppingBag,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Toast } from '@/ui/design-system/components/Toast'
import { StockToolbar, type StockFiltersState } from './components/StockToolbar'
import { StockActionModal, type StockActionType } from './components/StockActionModal'
import { RepAllocationModal } from './components/RepAllocationModal'
import { ReverseMovementModal } from './components/ReverseMovementModal'
import { StockReleaseModal, type StockReleaseMode } from './components/StockReleaseModal'
import { StockMovementsTable } from './components/StockMovementsTable'
import { canAllocateToRepRole } from './components/rep-allocation-helpers'
import { StockListItem } from './components/StockListItem'
import {
  inventoryClient,
  type BumStockBalanceItem,
  type ReconciliationReport,
  type RepStockAllocationItem,
  type RepStockBalanceItem,
  type StockBalanceItem,
  type StockMovementItem,
} from '@/lib/inventory/inventory-service'
import { productService, type ProductItem } from '@/lib/products/product-service'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { useT } from '@/lib/i18n'
import type { UserRole } from '@/lib/auth/types'
import type { StockProductRecord } from './mock-data'

export interface StockPageProps {
  onAdd?: () => void
  onItem?: () => void
  onSelectProduct?: (name: string) => void
  onRecordSellOut?: () => void
  filter?: string | null
  onClearFilter?: () => void
  role?: UserRole | string
  currentUserName?: string
}

export default function StockPage({
  onAdd,
  onItem,
  onSelectProduct,
  onRecordSellOut,
  filter,
  onClearFilter,
  role = 'admin',
  currentUserName = 'Alex Morgan',
}: StockPageProps) {
  const { t } = useT()

  const [viewMode, setViewMode] = useState<'list' | 'cards'>('cards')
  const [searchQuery, setSearchQuery] = useState('')
  const [activeFilters, setActiveFilters] = useState<StockFiltersState>({
    product: 'All products',
    expiryStatus: 'All expiry statuses',
    location: 'All locations',
  })

  const [showZeroBalances, setShowZeroBalances] = useState(false)
  const isAdmin = role === 'admin'
  const isBum = role === 'business_unit_manager'
  const isRep = role === 'rep'

  const {
    data: stockBundle,
    loading,
    error,
    reload: fetchBalances,
  } = useLiveResource(
    async () => {
      if (!isAdmin) {
        return { balances: [] as StockBalanceItem[], products: [] as ProductItem[] }
      }
      const [balRes, prodRes] = await Promise.all([
        inventoryClient.listBalances({
          search: searchQuery || undefined,
          stockStatus: activeFilters.expiryStatus !== 'All expiry statuses' ? activeFilters.expiryStatus : undefined,
          includeZero: showZeroBalances,
          pageSize: 100,
        }),
        productService.fetchProducts({
          activeOnly: true,
          search: searchQuery || undefined,
          pageSize: 200,
        }),
      ])
      return { balances: balRes.items, products: prodRes.items }
    },
    ['stock', 'warehouses', 'products', 'invoices', 'sell-in'],
    [isAdmin, searchQuery, activeFilters.expiryStatus, showZeroBalances],
    { errorFallback: 'Failed to load stock balances' },
  )

  const allProducts = useMemo(() => (isAdmin ? stockBundle?.products || [] : []), [isAdmin, stockBundle])

  // Action modal & Ledger Movements / Reconciliation / Rep Stock
  const [activeAction, setActiveAction] = useState<StockActionType | null>(null)
  const [repAllocOpen, setRepAllocOpen] = useState(false)
  const [releaseModalMode, setReleaseModalMode] = useState<StockReleaseMode | null>(null)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const {
    data: bumBalancesData,
    loading: bumBalancesLoading,
    error: bumBalancesError,
    reload: loadBumBalances,
  } = useLiveResource(
    async () => {
      if (role !== 'business_unit_manager') return []
      const res = await inventoryClient.listBumBalances({ pageSize: 100 })
      return res.items || []
    },
    ['stock', 'warehouses', 'products'],
    [role],
    { errorFallback: 'Failed to load BUM stock balance' },
  )
  const bumBalances = useMemo(() => bumBalancesData || [], [bumBalancesData])
  const [showMovements, setShowMovements] = useState(false)
  const [movements, setMovements] = useState<StockMovementItem[]>([])
  const [movementsLoading, setMovementsLoading] = useState(false)
  const [movementToReverse, setMovementToReverse] = useState<StockMovementItem | null>(null)
  const [reconcileReport, setReconcileReport] = useState<ReconciliationReport | null>(null)
  const [showRepStock, setShowRepStock] = useState(false)
  const [repBalances, setRepBalances] = useState<RepStockBalanceItem[]>([])
  const [repAllocations, setRepAllocations] = useState<RepStockAllocationItem[]>([])
  const [repStockLoading, setRepStockLoading] = useState(false)
  const [repStockError, setRepStockError] = useState<string | null>(null)

  const loadRepStock = useCallback(async () => {
    setRepStockLoading(true)
    setRepStockError(null)
    try {
      const [balRes, allocRes] = await Promise.all([
        inventoryClient.listRepBalances({ pageSize: 50 }),
        inventoryClient.listRepAllocations({ pageSize: 50 }),
      ])
      setRepBalances(balRes.items || [])
      setRepAllocations(allocRes.items || [])
    } catch (err: any) {
      setRepStockError(err?.message || 'Failed to load representative stock')
    } finally {
      setRepStockLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!isRep) return
    let cancelled = false
    void Promise.resolve().then(() => {
      if (!cancelled) void loadRepStock()
    })
    return () => {
      cancelled = true
    }
  }, [isRep, loadRepStock])

  const balances: StockBalanceItem[] = useMemo(() => {
    if (isAdmin) return stockBundle?.balances || []
    if (isBum) {
      return bumBalances
        .filter((bb) => Number(bb.quantity || 0) > 0 || Number(bb.available_quantity || 0) > 0)
        .map((bb) => ({
          id: bb.id,
          warehouse_id: bb.bum_id,
          warehouse_name: 'My BUM Stock',
          warehouse_code: 'BUM',
          product_id: bb.product_id,
          product_name: bb.product_name || 'Unknown Product',
          product_code: bb.product_code || '—',
          product_category: 'Pharmaceutical',
          batch_id: bb.batch_id,
          batch_number: bb.batch_number,
          expiry_date: bb.expiry_date,
          quantity: Number(bb.quantity || 0),
          reserved_quantity: Number(bb.reserved_quantity || 0),
          available_quantity: Number(bb.available_quantity || 0),
          base_unit: bb.base_unit || 'unit',
          min_threshold: 0,
          stock_status: (bb.expiry_date && new Date(bb.expiry_date) < new Date() ? 'expired' : 'healthy') as StockBalanceItem['stock_status'],
          updated_at: bb.updated_at || new Date().toISOString(),
        }))
    }
    return repBalances
      .filter((rb) => Number(rb.quantity || 0) > 0 || Number(rb.available_quantity || 0) > 0)
      .map((rb) => ({
        id: rb.id,
        warehouse_id: rb.rep_id,
        warehouse_name: rb.rep_name || 'My Rep Stock',
        warehouse_code: 'REP',
        product_id: rb.product_id,
        product_name: rb.product_name || 'Unknown Product',
        product_code: rb.product_code || '—',
        product_category: 'Pharmaceutical',
        batch_id: rb.batch_id,
        batch_number: rb.batch_number,
        expiry_date: rb.expiry_date,
        quantity: Number(rb.quantity || 0),
        reserved_quantity: Number(rb.reserved_quantity || 0),
        available_quantity: Number(rb.available_quantity || 0),
        base_unit: rb.base_unit || 'unit',
        min_threshold: 0,
        stock_status: (rb.expiry_date && new Date(rb.expiry_date) < new Date() ? 'expired' : 'healthy') as StockBalanceItem['stock_status'],
        updated_at: rb.updated_at || new Date().toISOString(),
      }))
  }, [isAdmin, isBum, stockBundle, bumBalances, repBalances])

  const loadMovements = useCallback(async () => {
    setMovementsLoading(true)
    try {
      const res = await inventoryClient.listMovements({ pageSize: 50 })
      setMovements(res.items || [])
    } catch (err: any) {
      showErrorToast(err?.message || 'Failed to load stock movements')
    } finally {
      setMovementsLoading(false)
    }
  }, [])

  useEffect(() => {
    if (showMovements) loadMovements()
  }, [showMovements, loadMovements])

  const handleReconcile = async () => {
    try {
      const res = await inventoryClient.getReconciliation()
      setReconcileReport(res)
      showSuccessToast(
        res.discrepancies_count === 0
          ? 'Inventory ledger is balanced'
          : `Found ${res.discrepancies_count} ledger discrepancies`
      )
    } catch (err: any) {
      showErrorToast(err?.message || 'Failed to reconcile ledger')
    }
  }

  const handleReverseSuccess = useCallback(() => {
    setMovementToReverse(null)
    showSuccessToast('Stock movement reversed')
    void loadMovements()
    void fetchBalances()
  }, [fetchBalances, loadMovements])

  const showToast = (msg: string) => {
    showSuccessToast(msg)
  }

  // Summary KPIs across current inventory balances
  const kpis = useMemo(() => {
    const totalAvailable = balances.reduce((sum, b) => sum + Number(b.available_quantity || 0), 0)
    const totalReserved = balances.reduce((sum, b) => sum + Number(b.reserved_quantity || 0), 0)
    const expiringSoon = balances
      .filter((b) => b.stock_status === 'expiring_soon')
      .reduce((sum, b) => sum + Number(b.available_quantity || 0), 0)
    const expired = balances
      .filter((b) => b.stock_status === 'expired')
      .reduce((sum, b) => sum + Number(b.available_quantity || 0), 0)
    const healthyBatches = balances.filter((b) => b.stock_status === 'healthy').length
    const totalBatches = balances.length

    return {
      totalAvailable,
      totalReserved,
      expiringSoon,
      expired,
      healthyBatches,
      totalBatches,
    }
  }, [balances])

  // Filtered stock based on location and product, including active catalog products with 0 stock
  const displayedStock = useMemo(() => {
    const filteredBalances = balances.filter((item) => {
      if (activeFilters.product !== 'All products' && item.product_name !== activeFilters.product) {
        return false
      }
      if (activeFilters.location !== 'All locations' && item.warehouse_name !== activeFilters.location) {
        return false
      }
      return true
    })

    if (activeFilters.location !== 'All locations' || activeFilters.expiryStatus !== 'All expiry statuses') {
      return filteredBalances
    }

    const presentProductIds = new Set(balances.map((b) => b.product_id))
    const zeroRows: StockBalanceItem[] = allProducts
      .filter((p: ProductItem) => {
        if (presentProductIds.has(p.id)) return false
        if (activeFilters.product !== 'All products' && p.name !== activeFilters.product) return false
        return true
      })
      .map((p: ProductItem) => ({
        id: `zero-${p.id}`,
        warehouse_id: '',
        warehouse_name: 'Unassigned',
        warehouse_code: '—',
        product_id: p.id,
        product_name: p.name,
        product_code: p.code || '—',
        product_category: p.category_name || 'Pharmaceutical',
        batch_id: null,
        batch_number: null,
        expiry_date: null,
        quantity: 0,
        reserved_quantity: 0,
        available_quantity: 0,
        base_unit: 'unit',
        min_threshold: 0,
        stock_status: 'out_of_stock' as const,
        updated_at: p.updated_at,
      }))

    return [...filteredBalances, ...zeroRows].sort((a, b) => {
      if (!a.expiry_date && !b.expiry_date) return 0
      if (!a.expiry_date) return 1
      if (!b.expiry_date) return -1
      return a.expiry_date.localeCompare(b.expiry_date)
    })
  }, [balances, allProducts, activeFilters])

  // Grouped products for Cards view mode
  const groupedProducts = useMemo(() => {
    const map = new Map<
      string,
      {
        product_name: string
        product_code: string
        product_category: string
        available: number
        reserved: number
        expiring: number
        expired: number
      }
    >()

    displayedStock.forEach((item) => {
      const key = item.product_name
      if (!map.has(key)) {
        map.set(key, {
          product_name: item.product_name,
          product_code: item.product_code,
          product_category: item.product_category || 'Pharmaceutical',
          available: 0,
          reserved: 0,
          expiring: 0,
          expired: 0,
        })
      }
      const entry = map.get(key)!
      entry.available += Number(item.available_quantity || 0)
      entry.reserved += Number(item.reserved_quantity || 0)
      if (item.stock_status === 'expiring_soon') {
        entry.expiring += Number(item.available_quantity || 0)
      } else if (item.stock_status === 'expired') {
        entry.expired += Number(item.available_quantity || 0)
      }
    })

    return Array.from(map.values()).map((p) => {
      const status = p.expired > 0 ? 'Expired' : p.expiring > 0 ? 'Low stock' : p.available === 0 ? 'Out of stock' : 'Healthy'
      const totalUnits = p.available + p.reserved
      const stockRecord: StockProductRecord = {
        name: p.product_name,
        category: p.product_category,
        meta: `${p.available.toLocaleString()} units in warehouse`,
        status,
        left: p.available.toLocaleString(),
        qty: totalUnits.toLocaleString(),
      }
      const derived = {
        product_name: p.product_name,
        received: totalUnits,
        sell_in: 0,
        sell_out: 0,
        in_warehouse: p.available,
        in_market: 0,
        sell_through_pct: 0,
        expiring_90d_qty: p.expiring,
        expired_qty: p.expired,
      }
      return { stockRecord, derived, product_name: p.product_name }
    })
  }, [displayedStock])

  const canMutate = role === 'admin' || role === 'business_unit_manager'

  const hasPrimaryGroup = canMutate || canAllocateToRepRole(role)

  return (
    <section className="content">
      <header className="stock-page-header">
        <span className="eyebrow">
          <Package /> {t('stock.eyebrow')}
        </span>
        <h1>{t('stock.title')}</h1>
        <p className="story">{t('stock.story')}</p>
      </header>

      {/* Action Toolbar */}
      <div className="stock-action-toolbar" role="toolbar" aria-label="Stock actions">
        {hasPrimaryGroup && (
          <div className="stock-action-group" role="group" aria-label="Primary stock actions">
            {canMutate && (
              <Button variant="primary" onClick={() => setActiveAction('receive')}>
                <ArrowDownLeft size={15} /> Receive stock
              </Button>
            )}
            {role === 'admin' && (
              <Button variant="secondary" onClick={() => setReleaseModalMode('warehouse_to_bum')} data-testid="release-to-bum-btn">
                <Send size={15} /> Release to BUM
              </Button>
            )}
            {role === 'business_unit_manager' && (
              <Button variant="primary" onClick={() => setReleaseModalMode('bum_to_rep')} data-testid="release-bum-to-rep-btn">
                <Send size={15} /> Release to rep
              </Button>
            )}
            {canAllocateToRepRole(role) && (
              <Button variant="secondary" onClick={() => setRepAllocOpen(true)} data-testid="transfer-to-rep-btn">
                <Send size={15} /> Transfer to rep
              </Button>
            )}
            {canMutate && (
              <Button variant="secondary" onClick={() => setActiveAction('transfer')} data-testid="warehouse-transfer-btn">
                <RefreshCw size={15} /> Warehouse transfer
              </Button>
            )}
          </div>
        )}

        <div className="stock-action-group" role="group" aria-label="Secondary stock actions">
          <Button
            variant="secondary"
            onClick={() => {
              setShowRepStock((v) => {
                const next = !v
                if (next) void loadRepStock()
                return next
              })
            }}
            data-testid="toggle-rep-stock-btn"
          >
            <Boxes size={15} /> {showRepStock ? 'Hide Rep Stock' : 'Rep Stock'}
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              if (onRecordSellOut) onRecordSellOut()
              else showToast('Navigate to Sell-out to record transactions')
            }}
          >
            <ShoppingBag size={15} /> Record sell-out
          </Button>
          {role === 'admin' && (
            <Button variant="secondary" onClick={() => setActiveAction('adjustment')}>
              <Sliders size={15} /> Adjustment
            </Button>
          )}
        </div>

        <div className="stock-action-group" role="group" aria-label="Ledger and catalog actions">
          <Button variant="secondary" onClick={() => setShowMovements((v) => !v)}>
            <Layers size={15} /> {showMovements ? 'Hide Movements' : 'Movements & Ledger'}
          </Button>
          <Button variant={showZeroBalances ? 'primary' : 'secondary'} onClick={() => setShowZeroBalances((v) => !v)}>
            {showZeroBalances ? 'Hide Zero Stock' : 'Include Zero Stock'}
          </Button>
          {role === 'admin' && (
            <Button variant="secondary" onClick={handleReconcile}>
              <ShieldCheck size={15} /> Reconcile Ledger
            </Button>
          )}
          {canMutate && (
            <Button variant="secondary" onClick={() => onAdd?.()}>
              <Plus size={15} /> Add product
            </Button>
          )}
          <Button
            variant="secondary"
            className="stock-refresh-btn"
            onClick={() => fetchBalances()}
            disabled={loading}
            title="Refresh balances"
            aria-label="Refresh balances"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </Button>
        </div>
      </div>

      {/* KPI Summary Strip */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
          gap: '16px',
          marginBottom: '20px',
        }}
      >
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Total Available Units
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>
                {kpis.totalAvailable.toLocaleString()}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(37, 99, 235, 0.10)',
                color: 'var(--ocean, #2563eb)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Boxes size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            Across all active warehouses
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Reserved in Orders
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>
                {kpis.totalReserved.toLocaleString()}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(13, 148, 136, 0.10)',
                color: '#0d9488',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Layers size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            Committed to approved orders
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Expiring Soon (&lt;90d)
              </span>
              <h3
                style={{
                  fontSize: '24px',
                  margin: '4px 0 0',
                  color: kpis.expiringSoon > 0 ? 'var(--amber-text, #d97706)' : 'var(--heading-text)',
                }}
              >
                {kpis.expiringSoon.toLocaleString()}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(217, 119, 6, 0.12)',
                color: 'var(--amber-text, #d97706)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Clock size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            Requires FEFO priority dispatch
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Expired Quarantine
              </span>
              <h3
                style={{
                  fontSize: '24px',
                  margin: '4px 0 0',
                  color: kpis.expired > 0 ? 'var(--rose-text, #ef4444)' : 'var(--heading-text)',
                }}
              >
                {kpis.expired.toLocaleString()}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(239, 68, 68, 0.12)',
                color: 'var(--rose-text, #ef4444)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <AlertTriangle size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            Restricted from commercial sale
          </div>
        </div>
      </div>

      {/* Search & Filters */}
      <StockToolbar
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        viewMode={viewMode}
        onToggleView={() => setViewMode(viewMode === 'list' ? 'cards' : 'list')}
        activeFilters={activeFilters}
        onApplyFilters={setActiveFilters}
        onClearFilters={() =>
          setActiveFilters({
            product: 'All products',
            expiryStatus: 'All expiry statuses',
            location: 'All locations',
          })
        }
      />

      {/* Dual Content View: Cards vs Table */}
      {loading ? (
        <div style={{ padding: '60px', textAlign: 'center', color: 'var(--muted-text)' }}>
          <RefreshCw size={24} className="animate-spin" style={{ margin: '0 auto 12px' }} />
          Loading stock balances from PostgreSQL...
        </div>
      ) : error ? (
        <EmptyState icon={AlertCircle} message={`Error: ${error}`} />
      ) : displayedStock.length === 0 ? (
        <EmptyState icon={Package} message="No stock items found in current inventory balances." />
      ) : viewMode === 'cards' ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {groupedProducts.map((p) => (
            <StockListItem
              key={p.product_name}
              item={p.stockRecord}
              derived={p.derived}
              onClick={() => {
                onSelectProduct?.(p.product_name)
                onItem?.()
              }}
            />
          ))}
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table" style={{ minWidth: '820px' }}>
            <thead>
              <tr>
                <th style={{ minWidth: '210px' }}>Product</th>
                <th style={{ minWidth: '185px' }}>Warehouse</th>
                <th style={{ whiteSpace: 'nowrap' }}>Batch</th>
                <th style={{ whiteSpace: 'nowrap' }}>Expiry</th>
                <th style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>Available Quantity</th>
                <th style={{ whiteSpace: 'nowrap' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {displayedStock.map((item) => {
                const statusLabel =
                  item.stock_status === 'expired'
                    ? 'Expired'
                    : item.stock_status === 'expiring_soon'
                    ? 'Expiring Soon'
                    : item.stock_status === 'low_stock'
                    ? 'Low Stock'
                    : 'Healthy'

                return (
                  <tr
                    key={item.id}
                    onClick={() => {
                      onSelectProduct?.(item.product_name)
                      onItem?.()
                    }}
                    style={{ cursor: 'pointer' }}
                  >
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, fontSize: '13.5px', color: 'var(--heading-text)' }}>
                          {item.product_name}
                        </span>
                        <span className="mono" style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                          {item.product_code} {item.product_category ? `· ${item.product_category}` : ''}
                        </span>
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 500, fontSize: '13px', color: 'var(--heading-text)' }}>
                          {item.warehouse_name}
                        </span>
                        <span className="mono" style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                          {item.warehouse_code}
                        </span>
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <span
                        className="mono"
                        style={{
                          display: 'inline-block',
                          padding: '3px 8px',
                          borderRadius: '6px',
                          fontSize: '12px',
                          fontWeight: 500,
                          background: 'var(--input-bg)',
                          border: '1px solid var(--border-subtle)',
                          color: 'var(--heading-text)',
                        }}
                      >
                        {item.batch_number || 'Standard'}
                      </span>
                    </td>
                    <td style={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      <span
                        style={{
                          fontSize: '13px',
                          color: item.expiry_date ? 'var(--heading-text)' : 'var(--muted-text)',
                        }}
                      >
                        {item.expiry_date || 'N/A'}
                      </span>
                    </td>
                    <td style={{ textAlign: 'end', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '2px' }}>
                        <strong style={{ fontSize: '13.5px', color: 'var(--heading-text)' }}>
                          {Number(item.available_quantity).toLocaleString()} {item.base_unit}s
                        </strong>
                        {item.reserved_quantity > 0 && (
                          <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                            ({Number(item.reserved_quantity).toLocaleString()} reserved)
                          </span>
                        )}
                        {Number(item.quarantine_quantity || 0) > 0 && (
                          <span style={{ fontSize: '11.5px', color: '#d97706' }}>
                            ({Number(item.quarantine_quantity).toLocaleString()} quarantine)
                          </span>
                        )}
                        {Number(item.damaged_quantity || 0) > 0 && (
                          <span style={{ fontSize: '11.5px', color: '#dc2626' }}>
                            ({Number(item.damaged_quantity).toLocaleString()} damaged)
                          </span>
                        )}
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <StatusPill status={statusLabel} />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Stock Action Modal */}
      {reconcileReport && (
        <div className="panel" style={{ marginTop: '16px', padding: '14px 18px', borderColor: reconcileReport.discrepancies_count === 0 ? 'var(--emerald)' : '#dc2626' }}>
          <strong>Ledger Reconciliation:</strong> Checked {reconcileReport.total_checked} rows ·{' '}
          {reconcileReport.discrepancies_count === 0 ? 'All balanced (0 discrepancies)' : `${reconcileReport.discrepancies_count} discrepancies found`}
        </div>
      )}

      {showMovements && (
        <StockMovementsTable
          movements={movements}
          loading={movementsLoading}
          role={role}
          onRefresh={() => void loadMovements()}
          onRequestReverse={(movement) => setMovementToReverse(movement)}
        />
      )}

      {showRepStock && (
        <div className="panel" style={{ marginTop: '16px', padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <strong>{role === 'rep' ? 'My Allocated Stock & History' : 'Representative Stock Balances & Allocations'}</strong>
            <Button variant="secondary" onClick={() => void loadRepStock()} disabled={repStockLoading}>
              <RefreshCw size={14} /> Refresh
            </Button>
          </div>
          {repStockError ? (
            <p style={{ color: '#dc2626', fontSize: '13px' }}>{repStockError}</p>
          ) : repStockLoading ? (
            <p style={{ color: 'var(--muted-text)' }}>Loading representative stock...</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              {repBalances.length === 0 ? (
                <p style={{ color: 'var(--muted-text)', fontSize: '13px' }}>No representative stock balances found.</p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table className="data-table" style={{ width: '100%', fontSize: '13px' }}>
                    <thead>
                      <tr>
                        <th>Representative</th>
                        <th>Product</th>
                        <th>Batch</th>
                        <th>Expiry</th>
                        <th>Allocated Qty</th>
                        <th>Available</th>
                      </tr>
                    </thead>
                    <tbody>
                      {repBalances.map((rb) => (
                        <tr key={rb.id}>
                          <td>{rb.rep_name || rb.rep_id}</td>
                          <td>{rb.product_code ? `${rb.product_code} — ${rb.product_name}` : rb.product_name}</td>
                          <td>{rb.batch_number || '—'}</td>
                          <td>{rb.expiry_date || '—'}</td>
                          <td>{Number(rb.quantity).toLocaleString()} {rb.base_unit}</td>
                          <td>{Number(rb.available_quantity).toLocaleString()} {rb.base_unit}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {repAllocations.length > 0 && (
                <div style={{ overflowX: 'auto' }}>
                  <strong style={{ display: 'block', fontSize: '13px', marginBottom: '8px' }}>Recent Rep Allocations</strong>
                  <table className="data-table" style={{ width: '100%', fontSize: '12px' }}>
                    <thead>
                      <tr>
                        <th>Ref</th>
                        <th>Rep</th>
                        <th>Source Warehouse</th>
                        <th>Product</th>
                        <th>Batch</th>
                        <th>Qty</th>
                        <th>Allocated By</th>
                        <th>Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {repAllocations.map((al) => (
                        <tr key={al.id}>
                          <td>{al.allocation_number}</td>
                          <td>{al.rep_name || al.rep_id}</td>
                          <td>{al.source_warehouse_name || al.source_warehouse_id}</td>
                          <td>{al.product_code ? `${al.product_code} — ${al.product_name}` : al.product_name}</td>
                          <td>{al.batch_number || '—'}</td>
                          <td>{Number(al.quantity).toLocaleString()} {al.base_unit}</td>
                          <td>{al.allocated_by_name || '—'}</td>
                          <td>{al.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {role === 'business_unit_manager' && (
        <div className="panel" style={{ marginTop: '16px', padding: '16px' }} data-testid="bum-own-balance-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <strong>My BUM Stock Balance</strong>
            <Button variant="secondary" onClick={() => void loadBumBalances()} disabled={bumBalancesLoading}>
              <RefreshCw size={14} /> Refresh
            </Button>
          </div>
          {bumBalancesError ? (
            <p style={{ color: '#dc2626', fontSize: '13px' }}>{bumBalancesError}</p>
          ) : bumBalancesLoading ? (
            <p style={{ color: 'var(--muted-text)' }}>Loading BUM stock balance...</p>
          ) : bumBalances.length === 0 ? (
            <p style={{ color: 'var(--muted-text)', fontSize: '13px' }}>No stock currently held in your BUM balance.</p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table" style={{ width: '100%', fontSize: '13px', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-soft, #e2e8f0)' }}>
                    <th style={{ textAlign: 'left', padding: '10px 12px' }}>Product</th>
                    <th style={{ textAlign: 'left', padding: '10px 12px' }}>Batch</th>
                    <th style={{ textAlign: 'left', padding: '10px 12px', whiteSpace: 'nowrap' }}>Expiry</th>
                    <th style={{ textAlign: 'right', padding: '10px 12px', whiteSpace: 'nowrap' }}>Quantity</th>
                    <th style={{ textAlign: 'right', padding: '10px 12px', whiteSpace: 'nowrap' }}>Available</th>
                  </tr>
                </thead>
                <tbody>
                  {bumBalances.map((bb) => (
                    <tr key={bb.id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                      <td style={{ padding: '10px 12px', fontWeight: 500 }}>
                        {bb.product_code ? `${bb.product_code} — ${bb.product_name}` : bb.product_name}
                      </td>
                      <td style={{ padding: '10px 12px' }}>{bb.batch_number || 'Unbatched'}</td>
                      <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{bb.expiry_date || '—'}</td>
                      <td style={{ padding: '10px 12px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                        {Number(bb.quantity).toLocaleString()} {bb.base_unit}
                      </td>
                      <td style={{ padding: '10px 12px', textAlign: 'right', whiteSpace: 'nowrap', fontWeight: 600 }}>
                        {Number(bb.available_quantity).toLocaleString()} {bb.base_unit}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <StockActionModal
        actionType={activeAction}
        onClose={() => setActiveAction(null)}
        onSuccess={(msg) => {
          showToast(msg)
        }}
        role={role as any}
        currentUserName={currentUserName}
      />

      <RepAllocationModal
        isOpen={repAllocOpen}
        role={role}
        onClose={() => setRepAllocOpen(false)}
        onSuccess={(msg) => {
          showToast(msg)
          void fetchBalances()
          if (showRepStock) void loadRepStock()
          if (showMovements) void loadMovements()
        }}
      />

      <StockReleaseModal
        isOpen={Boolean(releaseModalMode)}
        mode={releaseModalMode || 'warehouse_to_bum'}
        role={role}
        onClose={() => setReleaseModalMode(null)}
        onSuccess={(msg) => {
          showToast(msg)
          void fetchBalances()
          if (role === 'business_unit_manager') void loadBumBalances()
          if (showRepStock) void loadRepStock()
          if (showMovements) void loadMovements()
        }}
      />

      <ReverseMovementModal
        movement={movementToReverse}
        onClose={() => setMovementToReverse(null)}
        onSuccess={handleReverseSuccess}
      />

      {/* Toast Notification */}
      {toastMessage && (
        <Toast message={toastMessage} onUndo={() => setToastMessage(null)} />
      )}
    </section>
  )
}
