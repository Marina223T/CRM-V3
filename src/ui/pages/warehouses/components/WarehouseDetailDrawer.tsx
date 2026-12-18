import { useState, useEffect, useCallback } from 'react'
import {
  Warehouse as WarehouseIcon,
  MapPin,
  User,
  Phone,
  Mail,
  Calendar,
  Thermometer,
  ShieldCheck,
  Edit3,
  Package,
  Layers,
  ChevronDown,
  ChevronUp,
  UserPlus,
  Trash2,
  Users,
  AlertCircle,
} from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { fetchEligibleUsers, formatUserRoleLabel, type EligibleUserOption } from '@/lib/crm/eligible-users'
import { inventoryClient, warehouseClient, type WarehouseUserAssignmentItem } from '@/lib/inventory/inventory-service'
import type { Warehouse } from '@/types/domain'
import {
  groupWarehouseBalancesByProduct,
  type WarehouseProductSummary,
} from './warehouse-stock-helpers'

export interface WarehouseDetailDrawerProps {
  warehouse: Warehouse | null
  isOpen: boolean
  onClose: () => void
  onEdit?: (warehouse: Warehouse) => void
  canEdit?: boolean
}

export function WarehouseDetailDrawer({
  warehouse,
  isOpen,
  onClose,
  onEdit,
  canEdit = true,
}: WarehouseDetailDrawerProps) {
  const { t, lang } = useT()
  const [expandedProduct, setExpandedProduct] = useState<string | null>(null)
  const [assignments, setAssignments] = useState<WarehouseUserAssignmentItem[]>([])
  const [assignmentsLoading, setAssignmentsLoading] = useState(false)
  const [assignmentsError, setAssignmentsError] = useState<string | null>(null)
  const [eligibleUsers, setEligibleUsers] = useState<EligibleUserOption[]>([])
  const [usersLoading, setUsersLoading] = useState(false)
  const [selectedUserId, setSelectedUserId] = useState('')
  const [roleInWarehouse, setRoleInWarehouse] = useState<'operator' | 'manager' | 'viewer'>('operator')
  const [mutatingAssignment, setMutatingAssignment] = useState(false)
  const [assignmentActionError, setAssignmentActionError] = useState<string | null>(null)
  const [productStocks, setProductStocks] = useState<WarehouseProductSummary[]>([])
  const [stockLoading, setStockLoading] = useState(false)
  const [stockError, setStockError] = useState<string | null>(null)

  const warehouseId = warehouse?.id
  const loadAssignments = useCallback(async () => {
    if (!warehouseId) return
    setAssignmentsLoading(true)
    setAssignmentsError(null)
    try {
      const detail = await warehouseClient.get(warehouseId)
      setAssignments(detail.user_assignments || [])
    } catch (err: any) {
      setAssignmentsError(err?.message || 'Failed to load warehouse user assignments.')
    } finally {
      setAssignmentsLoading(false)
    }
  }, [warehouseId])

  useEffect(() => {
    if (!isOpen || !warehouseId) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setExpandedProduct(null)
      setStockLoading(true)
      setStockError(null)
      const [, stockResult] = await Promise.allSettled([
        loadAssignments(),
        inventoryClient.listBalances({ warehouseId, pageSize: 100 }),
      ])
      if (cancelled) return
      if (stockResult.status === 'fulfilled') {
        setProductStocks(groupWarehouseBalancesByProduct(stockResult.value.items || [], warehouseId))
      } else {
        const reason = stockResult.reason
        setStockError(reason instanceof Error ? reason.message : 'Failed to load warehouse stock balances.')
        setProductStocks([])
      }
      setStockLoading(false)
      if (!canEdit || cancelled) return
      setUsersLoading(true)
      try {
        const users = await fetchEligibleUsers('admin')
        if (!cancelled) setEligibleUsers(users)
      } catch {
        // Error surfaced on assign attempt if user list couldn't load
      } finally {
        if (!cancelled) setUsersLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, warehouseId, canEdit, loadAssignments])

  if (!warehouse) return null

  const availableUsersToAssign = eligibleUsers.filter(
    (u) => !assignments.some((a) => a.user_id === u.id)
  )

  const handleAssignUser = async () => {
    if (!selectedUserId) {
      setAssignmentActionError('Please select a user to assign.')
      return
    }
    if (assignments.some((a) => a.user_id === selectedUserId)) {
      setAssignmentActionError('This user is already assigned to this warehouse.')
      return
    }
    setMutatingAssignment(true)
    setAssignmentActionError(null)
    try {
      await warehouseClient.assignUser(warehouse.id, selectedUserId, roleInWarehouse)
      showSuccessToast('User assigned to warehouse')
      setSelectedUserId('')
      await loadAssignments()
    } catch (err: any) {
      const msg = err?.message || 'Failed to assign user.'
      setAssignmentActionError(msg)
      showErrorToast(msg)
    } finally {
      setMutatingAssignment(false)
    }
  }

  const handleUnassignUser = async (userId: string) => {
    setMutatingAssignment(true)
    setAssignmentActionError(null)
    try {
      await warehouseClient.unassignUser(warehouse.id, userId)
      showSuccessToast('User removed from warehouse')
      await loadAssignments()
    } catch (err: any) {
      const msg = err?.message || 'Failed to remove user assignment.'
      setAssignmentActionError(msg)
      showErrorToast(msg)
    } finally {
      setMutatingAssignment(false)
    }
  }

  const displayName = lang === 'ar' ? warehouse.name_ar : warehouse.name
  const displayArea = lang === 'ar' ? warehouse.area_ar : warehouse.area
  const displayGov = lang === 'ar' ? warehouse.governorate_ar : warehouse.governorate
  const displayAddress = lang === 'ar' ? warehouse.address_ar : warehouse.address
  const displayRep = lang === 'ar' && warehouse.assignedRepName_ar ? warehouse.assignedRepName_ar : warehouse.assignedRepName

  const utilizationPct = Math.min(
    100,
    Math.round((warehouse.currentStockUnits / Math.max(1, warehouse.capacityUnits)) * 100)
  )
  const availableUnits = Math.max(0, warehouse.capacityUnits - warehouse.currentStockUnits)

  const toggleProductExpand = (productName: string) => {
    setExpandedProduct(expandedProduct === productName ? null : productName)
  }

  return (
    <StandardModal
      title={displayName}
      kicker={`${warehouse.code} · ${t('warehouses.detail.eyebrow')}`}
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', padding: '0 4px' }}>
        {/* Top Header Card */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '16px',
            borderRadius: '16px',
            background: 'var(--surface-raised)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
            <div
              style={{
                width: '46px',
                height: '46px',
                borderRadius: '12px',
                background: 'rgba(27, 53, 84, 0.12)',
                color: 'var(--navy, #1B3554)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <WarehouseIcon size={24} />
            </div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <strong style={{ fontSize: '17px', color: 'var(--heading-text)' }}>
                  {displayName}
                </strong>
                <StatusPill status={warehouse.status} />
              </div>
              <span style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '2px', display: 'block' }}>
                {warehouse.code} · {displayArea} ({displayGov})
              </span>
            </div>
          </div>

          {canEdit && onEdit && (
            <Button variant="secondary" onClick={() => onEdit(warehouse)}>
              <Edit3 data-icon="inline-start" size={15} /> {t('common.edit')}
            </Button>
          )}
        </div>

        {/* Capacity Utilization Progress Panel */}
        <div
          style={{
            padding: '16px',
            borderRadius: '16px',
            background: 'var(--surface)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: '10px',
            }}
          >
            <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {t('warehouses.detail.capacityBreakdown')}
            </span>
            <span
              style={{
                fontSize: '13px',
                fontWeight: 700,
                color: utilizationPct > 90 ? 'var(--rose, #e11d48)' : 'var(--navy, #1B3554)',
              }}
            >
              {utilizationPct}% {t('warehouses.kpi.utilization')}
            </span>
          </div>

          {/* Progress Track */}
          <div
            style={{
              width: '100%',
              height: '10px',
              borderRadius: '99px',
              background: 'var(--border-soft)',
              overflow: 'hidden',
              marginBottom: '12px',
            }}
          >
            <div
              style={{
                width: `${utilizationPct}%`,
                height: '100%',
                borderRadius: '99px',
                background:
                  utilizationPct > 90
                    ? 'linear-gradient(90deg, #f59e0b, #e11d48)'
                    : 'linear-gradient(90deg, #059669, #1B3554)',
                transition: 'width 0.4s ease',
              }}
            />
          </div>

          {/* Metric Sub-values */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '12px', textAlign: 'center' }}>
            <div style={{ padding: '8px', background: 'var(--surface-raised)', borderRadius: '10px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {t('warehouses.detail.occupied')}
              </span>
              <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                {warehouse.currentStockUnits.toLocaleString()}
              </strong>
            </div>
            <div style={{ padding: '8px', background: 'var(--surface-raised)', borderRadius: '10px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {t('warehouses.detail.available')}
              </span>
              <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                {availableUnits.toLocaleString()}
              </strong>
            </div>
            <div style={{ padding: '8px', background: 'var(--surface-raised)', borderRadius: '10px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {t('warehouses.form.capacity')}
              </span>
              <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                {warehouse.capacityUnits.toLocaleString()}
              </strong>
            </div>
          </div>
        </div>

        {/* Facility Information & Compliance */}
        <div
          style={{
            padding: '16px',
            borderRadius: '16px',
            background: 'var(--surface)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <span
            style={{
              fontSize: '12px',
              fontWeight: 700,
              color: 'var(--muted-text)',
              textTransform: 'uppercase',
              letterSpacing: '0.04em',
              display: 'block',
              marginBottom: '12px',
            }}
          >
            {t('warehouses.detail.overviewTitle')}
          </span>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '14px' }}>
            {/* Storage Condition */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <Thermometer size={17} style={{ color: 'var(--sky, #0284c7)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.storageCompliance')}
                </span>
                <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                  {warehouse.temperatureType}
                </strong>
              </div>
            </div>

            {/* Assigned Rep */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <User size={17} style={{ color: 'var(--navy, #1B3554)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.assignedRep')}
                </span>
                <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                  {displayRep}
                </strong>
              </div>
            </div>

            {/* Physical Address */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <MapPin size={17} style={{ color: 'var(--steel, #64748b)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.address')}
                </span>
                <span style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                  {displayAddress}
                </span>
              </div>
            </div>

            {/* Telephone */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <Phone size={17} style={{ color: 'var(--steel, #64748b)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.phone')}
                </span>
                <span style={{ fontSize: '13px', color: 'var(--heading-text)', direction: 'ltr', display: 'inline-block' }}>
                  {warehouse.phone}
                </span>
              </div>
            </div>

            {/* Email */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <Mail size={17} style={{ color: 'var(--steel, #64748b)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.email')}
                </span>
                <span style={{ fontSize: '13px', color: 'var(--heading-text)', direction: 'ltr', display: 'inline-block' }}>
                  {warehouse.email}
                </span>
              </div>
            </div>

            {/* Last Audit */}
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
              <Calendar size={17} style={{ color: 'var(--steel, #64748b)', marginTop: '2px' }} />
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {t('warehouses.detail.lastAudit')}
                </span>
                <span style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                  {formatDate(warehouse.lastAuditDate, lang)}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Assigned Warehouse Users */}
        <div
          style={{
            padding: '16px',
            borderRadius: '16px',
            background: 'var(--surface)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '12px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Users size={18} style={{ color: 'var(--navy, #1B3554)' }} />
              <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>
                Assigned Users
              </strong>
            </div>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--muted-text)',
                padding: '2px 8px',
                borderRadius: '99px',
                background: 'var(--surface-raised)',
              }}
            >
              {assignments.length}
            </span>
          </div>

          {canEdit && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr auto auto',
                gap: '8px',
                marginBottom: '12px',
                alignItems: 'center',
              }}
            >
              <select
                value={selectedUserId}
                onChange={(e) => {
                  setSelectedUserId(e.target.value)
                  setAssignmentActionError(null)
                }}
                disabled={usersLoading || mutatingAssignment}
                aria-label="Select user to assign"
                style={{
                  padding: '8px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-input, var(--border-soft))',
                  background: 'var(--input-bg, var(--surface-raised))',
                  color: 'var(--input-text, var(--heading-text))',
                  fontSize: '13px',
                }}
              >
                <option value="">
                  {usersLoading
                    ? 'Loading eligible users...'
                    : availableUsersToAssign.length === 0
                      ? 'No unassigned eligible users'
                      : 'Select user to assign...'}
                </option>
                {availableUsersToAssign.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.roleLabel})
                  </option>
                ))}
              </select>

              <select
                value={roleInWarehouse}
                onChange={(e) => setRoleInWarehouse(e.target.value as 'operator' | 'manager' | 'viewer')}
                disabled={mutatingAssignment}
                aria-label="Role in warehouse"
                style={{
                  padding: '8px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-input, var(--border-soft))',
                  background: 'var(--input-bg, var(--surface-raised))',
                  color: 'var(--input-text, var(--heading-text))',
                  fontSize: '13px',
                }}
              >
                <option value="operator">Operator</option>
                <option value="manager">Manager</option>
                <option value="viewer">Viewer</option>
              </select>

              <Button
                variant="primary"
                type="button"
                onClick={handleAssignUser}
                disabled={mutatingAssignment || !selectedUserId}
              >
                <UserPlus data-icon="inline-start" size={14} />
                Assign
              </Button>
            </div>
          )}

          {assignmentActionError && (
            <div
              style={{
                padding: '8px 10px',
                marginBottom: '10px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.25)',
                color: '#ef4444',
                fontSize: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
              }}
            >
              <AlertCircle size={14} />
              <span>{assignmentActionError}</span>
            </div>
          )}

          {assignmentsLoading ? (
            <p style={{ color: 'var(--muted-text)', fontSize: '13px', textAlign: 'center', padding: '12px' }}>
              Loading assigned users...
            </p>
          ) : assignmentsError ? (
            <p style={{ color: '#ef4444', fontSize: '13px', textAlign: 'center', padding: '12px' }}>
              {assignmentsError}
            </p>
          ) : assignments.length === 0 ? (
            <p style={{ color: 'var(--muted-text)', fontSize: '13px', textAlign: 'center', padding: '12px' }}>
              No users assigned to this warehouse yet.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {assignments.map((a) => (
                <div
                  key={a.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '10px 12px',
                    borderRadius: '10px',
                    background: 'var(--surface-raised)',
                    border: '1px solid var(--border-soft)',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '13px', color: 'var(--heading-text)' }}>
                      {a.user_name || a.user_email || a.user_id}
                    </div>
                    <div style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                      {formatUserRoleLabel(a.user_role)} · Warehouse role: {a.role_in_warehouse}
                      {a.user_email ? ` · ${a.user_email}` : ''}
                    </div>
                  </div>
                  {canEdit && (
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={() => handleUnassignUser(a.user_id)}
                      disabled={mutatingAssignment}
                    >
                      <Trash2 size={14} />
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Stored Products & Quantities Breakdown */}
        <div
          style={{
            padding: '16px',
            borderRadius: '16px',
            background: 'var(--surface)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '14px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Package size={18} style={{ color: 'var(--navy, #1B3554)' }} />
              <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>
                {t('warehouses.detail.productsTitle')}
              </strong>
            </div>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--muted-text)',
                padding: '2px 8px',
                borderRadius: '99px',
                background: 'var(--surface-raised)',
              }}
            >
              {productStocks.reduce((sum, item) => sum + item.batches.length, 0)} {t('warehouses.detail.batchesCount')}
            </span>
          </div>

          {stockLoading ? (
            <p style={{ color: 'var(--muted-text)', fontSize: '13px', textAlign: 'center', padding: '16px' }}>
              {lang === 'ar' ? 'جاري تحميل أرصدة المخزون...' : 'Loading warehouse stock...'}
            </p>
          ) : stockError ? (
            <div
              role="alert"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '12px',
                borderRadius: '10px',
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.25)',
                color: 'var(--rose-text, #ef4444)',
                fontSize: '13px',
              }}
            >
              <AlertCircle size={16} />
              <span>{stockError}</span>
            </div>
          ) : productStocks.length === 0 ? (
            <p style={{ color: 'var(--muted-text)', fontSize: '13px', textAlign: 'center', padding: '16px' }}>
              {t('warehouses.detail.noProducts')}
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {productStocks.map((item) => {
                const isExpanded = expandedProduct === item.productId || productStocks.length === 1
                const prodTitle = item.productCode ? `${item.productCode} — ${item.productName}` : item.productName

                return (
                  <div
                    key={item.productId}
                    style={{
                      borderRadius: '12px',
                      border: '1px solid var(--border-soft)',
                      background: 'var(--surface-raised)',
                      overflow: 'hidden',
                      transition: 'all 0.15s ease',
                    }}
                  >
                    {/* Product Summary Row */}
                    <div
                      onClick={() => toggleProductExpand(item.productId)}
                      role="button"
                      tabIndex={0}
                      style={{
                        padding: '12px 14px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        cursor: 'pointer',
                        userSelect: 'none',
                      }}
                    >
                      <div>
                        <strong style={{ fontSize: '14px', color: 'var(--heading-text)', display: 'block' }}>
                          {prodTitle}
                        </strong>
                        <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                          {item.category} · {lang === 'ar' ? 'المتاح:' : 'Available:'} {item.totalAvailableQuantity.toLocaleString()} {t('salesOrders.units')} · {t('warehouses.detail.minThreshold')}: {item.minThreshold.toLocaleString()}
                        </span>
                      </div>

                      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                        <div style={{ textAlign: 'end' }}>
                          <strong style={{ fontSize: '14px', color: 'var(--heading-text)', display: 'block' }}>
                            {item.totalQuantity.toLocaleString()} {t('salesOrders.units')}
                          </strong>
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                            {item.batches.length} {t('warehouses.detail.batchesCount')}
                          </span>
                        </div>
                        <StatusPill status={item.status} />
                        {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                      </div>
                    </div>

                    {/* Expandable Batch Level Details */}
                    {isExpanded && item.batches.length > 0 && (
                      <div
                        style={{
                          borderTop: '1px solid var(--border-soft)',
                          background: 'var(--surface)',
                          padding: '10px 14px',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: '6px',
                        }}
                      >
                        <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted-text)' }}>
                          {t('warehouses.detail.batchesCount')} ({item.batches.length}):
                        </span>
                        {item.batches.map((batch) => (
                          <div
                            key={batch.batchId}
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'space-between',
                              flexWrap: 'wrap',
                              gap: '8px',
                              fontSize: '12px',
                              padding: '6px 8px',
                              borderRadius: '6px',
                              background: 'var(--surface-raised)',
                            }}
                          >
                            <span style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
                              {batch.batchNumber}
                            </span>
                            <span style={{ color: 'var(--muted-text)' }}>
                              {t('warehouses.detail.expiry')}: {batch.expiryDate ? formatDate(batch.expiryDate, lang) : '—'}
                            </span>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                              <strong style={{ color: 'var(--heading-text)' }}>
                                {batch.quantity.toLocaleString()} {t('salesOrders.units')}
                              </strong>
                              <span style={{ color: 'var(--muted-text)' }}>
                                ({lang === 'ar' ? 'متاح:' : 'Avail:'} {batch.availableQuantity.toLocaleString()})
                              </span>
                              <StatusPill status={batch.status} />
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </StandardModal>
  )
}
