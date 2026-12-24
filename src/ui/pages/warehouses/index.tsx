import { useState, useMemo, useEffect, useCallback } from 'react'
import {
  Warehouse as WarehouseIcon,
  Plus,
  Boxes,
  Thermometer,
  ShieldCheck,
  TrendingUp,
  MapPin,
  User,
  ChevronRight,
  Package,
  Layers,
  ArrowUpRight,
  RefreshCw,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Toast } from '@/ui/design-system/components/Toast'
import { WarehouseToolbar, type WarehouseFiltersState } from './components/WarehouseToolbar'
import { WarehouseDetailDrawer } from './components/WarehouseDetailDrawer'
import { WarehouseFormDrawer } from './components/WarehouseFormDrawer'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { showSuccessToast, emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { useT } from '@/lib/i18n'
import type { UserRole } from '@/lib/auth/types'
import type { Warehouse } from '@/types/domain'

export interface WarehousesPageProps {
  role?: UserRole | string
  currentUserName?: string
  onAction?: (msg: string) => void
}

export default function WarehousesPage({
  role = 'admin',
  currentUserName = 'Alex Morgan',
  onAction,
}: WarehousesPageProps) {
  const { t, lang } = useT()
  const [searchQuery, setSearchQuery] = useState('')
  const [viewMode, setViewMode] = useState<'list' | 'cards'>('cards')
  const [activeFilters, setActiveFilters] = useState<WarehouseFiltersState>({
    area: 'All areas',
    status: 'All statuses',
  })
  const [selectedWarehouseId, setSelectedWarehouseId] = useState<string | null>(null)
  const [isFormOpen, setIsFormOpen] = useState(false)
  const [editingWarehouse, setEditingWarehouse] = useState<Warehouse | null>(null)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const showToast = (msg: string) => {
    showSuccessToast(msg)
    onAction?.(msg)
  }

  const {
    data: warehousesData,
    loading,
    error,
    reload: fetchWarehouses,
  } = useLiveResource(
    async (): Promise<Warehouse[]> => {
      const res = await warehouseClient.list({
        search: searchQuery || undefined,
        area: activeFilters.area !== 'All areas' ? activeFilters.area : undefined,
        status: activeFilters.status !== 'All statuses' ? activeFilters.status : undefined,
      })
      return res.items.map((w: WarehouseItem) => ({
        id: w.id,
        code: w.code,
        name: w.name,
        name_ar: w.name_ar || w.name,
        area: w.area || 'General',
        area_ar: w.area_ar || w.area || 'عام',
        governorate: w.governorate || 'Governorate',
        governorate_ar: w.governorate_ar || w.governorate || 'محافظة',
        assignedRepName: w.manager_name || 'Unassigned',
        assignedRepName_ar: w.manager_name || 'غير محدد',
        assignedRepId: w.manager_id || undefined,
        status: (w.status === 'active' ? 'Active' : w.status === 'inactive' ? 'Inactive' : w.status === 'near_capacity' ? 'Near Capacity' : 'Maintenance') as any,
        warehouseType: w.warehouse_type === 'external_distributor_hub' ? 'external_distributor_hub' : 'internal',
        capacityUnits: w.capacity_units || 10000,
        currentStockUnits: Number(w.total_units_stored || 0),
        temperatureType: (w.temperature_type as any) || 'Ambient (15-25°C)',
        address: w.address || '',
        address_ar: w.address_ar || w.address || '',
        phone: w.phone || '',
        email: w.email || '',
        products: [],
        lastAuditDate: w.updated_at ? w.updated_at.split('T')[0] : new Date().toISOString().split('T')[0],
        updated_at: w.updated_at,
      }))
    },
    ['warehouses', 'stock'],
    [searchQuery, activeFilters],
    { errorFallback: 'Failed to load warehouses' },
  )

  const warehouses = useMemo(() => warehousesData || [], [warehousesData])

  const availableAreas = useMemo(() => {
    const set = new Set<string>()
    warehouses.forEach((w) => {
      set.add(lang === 'ar' ? w.area_ar : w.area)
    })
    return Array.from(set).sort()
  }, [warehouses, lang])

  const availableStatuses = useMemo(() => {
    const set = new Set<string>()
    warehouses.forEach((w) => set.add(w.status))
    return Array.from(set)
  }, [warehouses])

  const kpis = useMemo(() => {
    const totalHubs = warehouses.length
    const activeHubs = warehouses.filter((w) => w.status === 'Active').length
    const nearCapacityHubs = warehouses.filter((w) => w.status === 'Near Capacity').length
    const totalCapacity = warehouses.reduce((sum, w) => sum + w.capacityUnits, 0)
    const totalStoredUnits = warehouses.reduce((sum, w) => sum + w.currentStockUnits, 0)
    const utilizationRate = totalCapacity > 0 ? Math.round((totalStoredUnits / totalCapacity) * 100) : 0
    const coldChainCount = warehouses.filter((w) => w.temperatureType !== 'Ambient (15-25°C)').length

    return {
      totalHubs,
      activeHubs,
      nearCapacityHubs,
      totalCapacity,
      totalStoredUnits,
      utilizationRate,
      coldChainCount,
    }
  }, [warehouses])

  const selectedWarehouse = useMemo(() => {
    return warehouses.find((w) => w.id === selectedWarehouseId) || null
  }, [warehouses, selectedWarehouseId])

  const handleOpenAdd = () => {
    setEditingWarehouse(null)
    setIsFormOpen(true)
  }

  const handleOpenEdit = (wh: Warehouse) => {
    setSelectedWarehouseId(null)
    setEditingWarehouse(wh)
    setIsFormOpen(true)
  }

  const handleSaveWarehouse = async (
    data: Omit<Warehouse, 'id' | 'currentStockUnits' | 'products' | 'lastAuditDate' | 'updated_at'> & {
      id?: string
    }
  ) => {
    if (!canManage) {
      showToast('Not authorized')
      return
    }

    try {
      const payload: Partial<WarehouseItem> = {
        code: data.code,
        name: data.name,
        name_ar: data.name_ar,
        status: data.status.toLowerCase().replace(' ', '_'),
        warehouse_type: data.warehouseType || 'internal',
        area: data.area,
        area_ar: data.area_ar,
        governorate: data.governorate,
        governorate_ar: data.governorate_ar,
        address: data.address,
        address_ar: data.address_ar,
        capacity_units: data.capacityUnits,
        temperature_type: data.temperatureType,
        phone: data.phone,
        email: data.email,
        manager_id:
          data.assignedRepId && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(data.assignedRepId)
            ? data.assignedRepId
            : null,
      }

      if (data.id) {
        await warehouseClient.update(data.id, payload)
        showToast('Warehouse updated successfully')
      } else {
        await warehouseClient.create(payload)
        showToast('Warehouse added successfully')
      }
      setIsFormOpen(false)
      setEditingWarehouse(null)
      fetchWarehouses()
      emitDataChanged('warehouses', 'stock', 'dashboard')
    } catch (err: any) {
      showToast(err.message || 'Error saving warehouse')
    }
  }

  const canManage = role === 'admin'

  return (
    <section className="content" style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Page Introduction */}
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <WarehouseIcon size={16} /> {t('warehouses.eyebrow')}
          </span>
          <h1>{t('warehouses.title')}</h1>
          <p className="story">{t('warehouses.story')}</p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <Button variant="secondary" onClick={() => fetchWarehouses()} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> Refresh
          </Button>
          {canManage && (
            <Button variant="primary" onClick={handleOpenAdd}>
              <Plus data-icon="inline-start" /> {t('warehouses.addNew')}
            </Button>
          )}
        </div>
      </div>

      {/* KPI Summary Strip */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('warehouses.kpi.totalHubs')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>{kpis.totalHubs}</h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(27, 53, 84, 0.10)',
                color: 'var(--navy, #1B3554)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Boxes size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            {kpis.activeHubs} Active
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Total Capacity
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>
                {kpis.totalCapacity.toLocaleString()}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(2, 132, 199, 0.10)',
                color: 'var(--ocean, #0284c7)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Package size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            {kpis.totalStoredUnits.toLocaleString()} units stored
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('warehouses.kpi.utilization')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>{kpis.utilizationRate}%</h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background:
                  kpis.utilizationRate > 85
                    ? 'rgba(239, 68, 68, 0.10)'
                    : 'rgba(22, 163, 74, 0.10)',
                color:
                  kpis.utilizationRate > 85
                    ? 'var(--rose-text, #ef4444)'
                    : 'var(--green-text, #16a34a)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <TrendingUp size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            {kpis.nearCapacityHubs} near capacity
          </div>
        </div>

        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('warehouses.kpi.coldChain')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0', color: 'var(--heading-text)' }}>{kpis.coldChainCount}</h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(14, 165, 233, 0.12)',
                color: 'var(--ocean, #0284c7)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Thermometer size={20} />
            </div>
          </div>
          <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
            Temperature-controlled
          </div>
        </div>
      </div>

      {/* Toolbar */}
      <WarehouseToolbar
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        viewMode={viewMode}
        onToggleView={() => setViewMode(viewMode === 'list' ? 'cards' : 'list')}
        availableAreas={availableAreas}
        availableStatuses={availableStatuses}
        activeFilters={activeFilters}
        onApplyFilters={setActiveFilters}
        onClearFilters={() => setActiveFilters({ area: 'All areas', status: 'All statuses' })}
      />

      {/* Content Rendering */}
      {loading ? (
        <div style={{ padding: '60px', textAlign: 'center', color: 'var(--muted-text)' }}>
          <RefreshCw size={24} className="animate-spin" style={{ margin: '0 auto 12px' }} />
          Loading warehouse records...
        </div>
      ) : error ? (
        <EmptyState icon={ShieldCheck} message={`Error: ${error}`} />
      ) : warehouses.length === 0 ? (
        <EmptyState icon={WarehouseIcon} message="No warehouses found matching current filters." />
      ) : viewMode === 'list' ? (
        /* Table View */
        <div className="table-wrap">
          <table className="table" style={{ minWidth: '960px' }}>
            <thead>
              <tr>
                <th style={{ whiteSpace: 'nowrap' }}>{t('warehouses.table.code')}</th>
                <th style={{ minWidth: '175px' }}>Warehouse</th>
                <th style={{ minWidth: '125px' }}>{t('warehouses.table.area')}</th>
                <th style={{ minWidth: '140px' }}>{t('warehouses.table.rep')}</th>
                <th style={{ whiteSpace: 'nowrap' }}>Temperature</th>
                <th style={{ minWidth: '170px' }}>{t('warehouses.table.capacity')}</th>
                <th style={{ whiteSpace: 'nowrap' }}>Status</th>
                <th style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {warehouses.map((wh) => {
                const displayName = lang === 'ar' ? wh.name_ar : wh.name
                const displayArea = lang === 'ar' ? wh.area_ar : wh.area
                const displayGov = lang === 'ar' ? wh.governorate_ar : wh.governorate
                const displayRep =
                  lang === 'ar' && wh.assignedRepName_ar ? wh.assignedRepName_ar : wh.assignedRepName
                const util = Math.min(
                  100,
                  Math.round((wh.currentStockUnits / Math.max(1, wh.capacityUnits)) * 100)
                )

                return (
                  <tr
                    key={wh.id}
                    onClick={() => setSelectedWarehouseId(wh.id)}
                    style={{ cursor: 'pointer' }}
                  >
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <span
                        className="mono"
                        style={{
                          fontWeight: 600,
                          fontSize: '12.5px',
                          color: 'var(--heading-text)',
                        }}
                      >
                        {wh.code}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 600, fontSize: '13.5px', color: 'var(--heading-text)' }}>
                          {displayName}
                        </span>
                        {wh.address && (
                          <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                            {wh.address}
                          </span>
                        )}
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        <span style={{ fontWeight: 500, color: 'var(--heading-text)' }}>{displayArea}</span>
                        <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                          {displayGov}
                        </span>
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <User size={14} style={{ color: 'var(--muted-text)', flexShrink: 0 }} />
                        <span
                          style={{
                            color: displayRep === 'Unassigned' ? 'var(--muted-text)' : 'var(--heading-text)',
                            fontWeight: displayRep === 'Unassigned' ? 400 : 500,
                          }}
                        >
                          {displayRep}
                        </span>
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <span style={{ fontSize: '12.5px', color: 'var(--heading-text)' }}>
                        {wh.temperatureType}
                      </span>
                      <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted-text)' }}>
                        {wh.warehouseType === 'external_distributor_hub' ? 'External Distributor Hub' : 'Internal'}
                      </span>
                    </td>
                    <td style={{ minWidth: '170px' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                        <div
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'baseline',
                            gap: '8px',
                            fontSize: '12px',
                            fontVariantNumeric: 'tabular-nums',
                          }}
                        >
                          <span style={{ color: 'var(--heading-text)' }}>
                            <strong>{wh.currentStockUnits.toLocaleString()}</strong>{' '}
                            <span style={{ color: 'var(--muted-text)', fontSize: '11px' }}>
                              / {wh.capacityUnits.toLocaleString()}
                            </span>
                          </span>
                          <strong
                            style={{
                              fontSize: '11.5px',
                              color: util > 85 ? 'var(--rose-text, #ef4444)' : 'var(--muted-text)',
                            }}
                          >
                            {util}%
                          </strong>
                        </div>
                        <div
                          style={{
                            height: '6px',
                            background: 'rgba(128, 140, 160, 0.22)',
                            borderRadius: '99px',
                            overflow: 'hidden',
                          }}
                        >
                          <div
                            style={{
                              width: `${util}%`,
                              height: '100%',
                              borderRadius: '99px',
                              background:
                                util > 85 ? 'var(--rose, #ef4444)' : 'var(--ocean, #0284c7)',
                            }}
                          />
                        </div>
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <StatusPill status={wh.status} />
                    </td>
                    <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>
                      <div
                        style={{ display: 'inline-flex', justifyContent: 'flex-end', gap: '6px' }}
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button
                          variant="secondary"
                          onClick={() => setSelectedWarehouseId(wh.id)}
                          aria-label={`View ${displayName} details`}
                          title="View details"
                          style={{
                            width: '32px',
                            height: '32px',
                            padding: 0,
                            borderRadius: '10px',
                            justifyContent: 'center',
                          }}
                        >
                          <ChevronRight size={15} />
                        </Button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : (
        /* Cards View */
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
            gap: '16px',
          }}
        >
          {warehouses.map((wh) => {
            const displayName = lang === 'ar' ? wh.name_ar : wh.name
            const displayArea = lang === 'ar' ? wh.area_ar : wh.area
            const displayRep =
              lang === 'ar' && wh.assignedRepName_ar ? wh.assignedRepName_ar : wh.assignedRepName
            const util = Math.min(
              100,
              Math.round((wh.currentStockUnits / Math.max(1, wh.capacityUnits)) * 100)
            )

            return (
              <div
                key={wh.id}
                className="panel"
                style={{
                  padding: '16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '12px',
                  cursor: 'pointer',
                }}
                onClick={() => setSelectedWarehouseId(wh.id)}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div>
                    <span className="mono" style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                      {wh.code}
                    </span>
                    <h3 style={{ fontSize: '16px', margin: '2px 0 0', color: 'var(--heading-text)' }}>
                      {displayName}
                    </h3>
                  </div>
                  <StatusPill status={wh.status} />
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '13px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--muted-text)' }}>
                    <MapPin size={14} />
                    <span>{displayArea}</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--muted-text)' }}>
                    <User size={14} />
                    <span>{displayRep}</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--muted-text)' }}>
                    <Thermometer size={14} />
                    <span>{wh.temperatureType}</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--muted-text)' }}>
                    <Boxes size={14} />
                    <span>{wh.warehouseType === 'external_distributor_hub' ? 'External Distributor Hub' : 'Internal'}</span>
                  </div>
                </div>

                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: '8px',
                    padding: '8px 12px',
                    background: 'var(--surface-raised, rgba(0,0,0,0.04))',
                    borderRadius: '8px',
                    fontSize: '11px',
                  }}
                >
                  <div>
                    <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '10px' }}>Stored Units</span>
                    <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                      {wh.currentStockUnits.toLocaleString()}
                    </strong>
                  </div>
                  <div>
                    <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '10px' }}>Total Capacity</span>
                    <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                      {wh.capacityUnits.toLocaleString()}
                    </strong>
                  </div>
                </div>

                <div style={{ paddingTop: '8px', borderTop: '1px solid var(--border-soft)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', marginBottom: '4px' }}>
                    <span style={{ color: 'var(--muted-text)' }}>Capacity Utilization</span>
                    <strong style={{ color: util > 85 ? 'var(--rose-text, #ef4444)' : 'var(--heading-text)' }}>
                      {util}%
                    </strong>
                  </div>
                  <div style={{ height: '6px', background: 'rgba(128, 140, 160, 0.22)', borderRadius: '3px', overflow: 'hidden' }}>
                    <div
                      style={{
                        width: `${util}%`,
                        height: '100%',
                        background: util > 85 ? 'var(--rose, #ef4444)' : 'var(--ocean, #0284c7)',
                      }}
                    />
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Warehouse Detail Drawer */}
      <WarehouseDetailDrawer
        warehouse={selectedWarehouse}
        isOpen={Boolean(selectedWarehouseId)}
        onClose={() => setSelectedWarehouseId(null)}
        onEdit={(wh) => handleOpenEdit(wh)}
        canEdit={canManage}
      />

      {/* Warehouse Form Drawer */}
      <WarehouseFormDrawer
        isOpen={isFormOpen}
        warehouse={editingWarehouse}
        onClose={() => {
          setIsFormOpen(false)
          setEditingWarehouse(null)
        }}
        onSave={handleSaveWarehouse}
      />

      {/* Toast Notification */}
      {toastMessage && (
        <Toast message={toastMessage} onUndo={() => setToastMessage(null)} />
      )}
    </section>
  )
}
