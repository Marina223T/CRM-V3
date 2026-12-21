'use client'

import { useState, useEffect, useCallback, useMemo } from 'react'
import { MapPin, Plus, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { useAuth, type User } from '@/lib/auth'
import { fetchUsersList } from '@/lib/admin/admin-service'
import { TerritoryGrid } from './components/TerritoryGrid'
import { TerritoryFormDrawer } from './components/TerritoryFormDrawer'
import { crmService, type TerritoryItem, type TerritoryLevel } from '@/lib/crm/crm-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { showSuccessToast } from '@/lib/feedback/mutation-feedback'

export default function AdminTerritoriesPage() {
  const { t, lang } = useT()
  const isAr = lang === 'ar'
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [allTerritories, setAllTerritories] = useState<TerritoryItem[]>([])
  const [filteredTerritories, setFilteredTerritories] = useState<TerritoryItem[]>([])
  const [managers, setManagers] = useState<User[]>([])
  const [reps, setReps] = useState<User[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Filters
  const [filterGovId, setFilterGovId] = useState('')
  const [filterCityId, setFilterCityId] = useState('')
  const [filterManagerId, setFilterManagerId] = useState('')
  const [filterStatus, setFilterStatus] = useState<'all' | 'active' | 'inactive'>('all')
  const [unassignedOnly, setUnassignedOnly] = useState(false)

  // Drawer state
  const [selectedTerritory, setSelectedTerritory] = useState<TerritoryItem | null>(null)
  const [defaultParentId, setDefaultParentId] = useState<string | null>(null)
  const [defaultLevel, setDefaultLevel] = useState<TerritoryLevel>('governorate')
  const [isDrawerOpen, setIsDrawerOpen] = useState(false)

  const loadTerritories = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const [allItems, filteredItems] = await Promise.all([
        crmService.fetchTerritories(false),
        crmService.fetchTerritories(filterStatus === 'active', {
          governorate_id: filterGovId || undefined,
          city_id: filterCityId || undefined,
          manager_id: filterManagerId || undefined,
          unassigned_only: unassignedOnly,
        }),
      ])
      setAllTerritories(allItems)
      setFilteredTerritories(
        filterStatus === 'inactive'
          ? filteredItems.filter((item) => !item.is_active)
          : filteredItems
      )
      setSelectedTerritory((prev) => (prev ? allItems.find((i) => i.id === prev.id) ?? null : null))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : isAr ? 'فشل تحميل المناطق' : 'Failed to load territories')
    } finally {
      setIsLoading(false)
    }
  }, [filterGovId, filterCityId, filterManagerId, filterStatus, unassignedOnly, isAr])

  useEffect(() => {
    void loadTerritories()
  }, [loadTerritories])

  useEffect(() => {
    if (!isAdmin) return
    let active = true
    fetchUsersList({ is_active: true, approval_status: 'approved', page_size: 100 })
      .then((res) => {
        if (!active) return
        const items = res.items || []
        setManagers(
          items.filter((u) => u.role === 'business_unit_manager' || u.role === 'first_line_manager')
        )
        setReps(items.filter((u) => u.role === 'rep'))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [isAdmin])

  useLiveRefresh(['territories'], loadTerritories)

  const governorates = useMemo(
    () => allTerritories.filter((item) => item.level === 'governorate'),
    [allTerritories]
  )
  const cities = useMemo(
    () =>
      allTerritories.filter(
        (item) => item.level === 'brick' && (!filterGovId || item.parent_id === filterGovId)
      ),
    [allTerritories, filterGovId]
  )

  const handleOpenAdd = () => {
    setSelectedTerritory(null)
    setDefaultParentId(null)
    setDefaultLevel('governorate')
    setIsDrawerOpen(true)
  }

  const handleOpenAddChild = (parent: TerritoryItem, nextLevel: TerritoryLevel) => {
    setSelectedTerritory(null)
    setDefaultParentId(parent.id)
    setDefaultLevel(nextLevel)
    setIsDrawerOpen(true)
  }

  const handleOpenEdit = (terr: TerritoryItem) => {
    setSelectedTerritory(terr)
    setIsDrawerOpen(true)
  }

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <MapPin /> {t('admin.territories.eyebrow')}
          </span>
          <h1>{t('admin.territories.title')}</h1>
          <p className="story">{t('admin.territories.story')}</p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <Button variant="secondary" onClick={loadTerritories} disabled={isLoading}>
            <RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} />
            <span style={{ marginInlineStart: '6px' }}>{isAr ? 'تحديث' : 'Refresh'}</span>
          </Button>
          {isAdmin && (
            <Button variant="primary" onClick={handleOpenAdd}>
              <Plus data-icon="inline-start" /> {isAr ? 'إضافة موقع جغرافي' : 'Add Location'}
            </Button>
          )}
        </div>
      </div>

      {/* Filter Bar */}
      <div
        className="panel"
        style={{
          marginTop: '20px',
          padding: '14px 16px',
          borderRadius: '14px',
          display: 'flex',
          flexWrap: 'wrap',
          gap: '10px',
          alignItems: 'center',
        }}
      >
        <select
          className="input"
          value={filterGovId}
          onChange={(e) => {
            setFilterGovId(e.target.value)
            setFilterCityId('')
          }}
          style={{ maxWidth: '200px' }}
        >
          <option value="">{isAr ? 'جميع المحافظات' : 'All Governorates'}</option>
          {governorates.map((g) => (
            <option key={g.id} value={g.id}>
              {isAr ? (g.name_ar || g.name) : g.name}
            </option>
          ))}
        </select>

        <select
          className="input"
          value={filterCityId}
          onChange={(e) => setFilterCityId(e.target.value)}
          style={{ maxWidth: '200px' }}
        >
          <option value="">{isAr ? 'جميع البريكات' : 'All Bricks'}</option>
          {cities.map((c) => (
            <option key={c.id} value={c.id}>
              {isAr ? (c.name_ar || c.name) : c.name}
            </option>
          ))}
        </select>

        {isAdmin && (
          <select
            className="input"
            value={filterManagerId}
            onChange={(e) => setFilterManagerId(e.target.value)}
            style={{ maxWidth: '220px' }}
          >
            <option value="">{isAr ? 'جميع المديرين' : 'All Managers'}</option>
            {managers.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name} ({m.role === 'business_unit_manager' ? 'BUM' : 'FLM'})
              </option>
            ))}
          </select>
        )}

        <select
          className="input"
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value as 'all' | 'active' | 'inactive')}
          style={{ maxWidth: '160px' }}
        >
          <option value="all">{isAr ? 'كل الحالات' : 'All Statuses'}</option>
          <option value="active">{isAr ? 'نشط فقط' : 'Active Only'}</option>
          <option value="inactive">{isAr ? 'غير نشط فقط' : 'Inactive Only'}</option>
        </select>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: 600 }}>
          <input
            type="checkbox"
            checked={unassignedOnly}
            onChange={(e) => setUnassignedOnly(e.target.checked)}
          />
          {isAr ? 'بدون مدير مسؤول فقط' : 'Unassigned Manager Only'}
        </label>
      </div>

      <div style={{ marginTop: '20px' }}>
        <TerritoryGrid
          territories={filteredTerritories}
          isLoading={isLoading}
          error={error}
          isAdmin={isAdmin}
          onRetry={loadTerritories}
          onEditTerritory={handleOpenEdit}
          onAddChildTerritory={handleOpenAddChild}
        />
      </div>

      {isAdmin && (
        <TerritoryFormDrawer
          territory={selectedTerritory}
          allTerritories={allTerritories}
          managers={managers}
          reps={reps}
          defaultParentId={defaultParentId}
          defaultLevel={defaultLevel}
          isOpen={isDrawerOpen}
          onClose={() => {
            setIsDrawerOpen(false)
            setSelectedTerritory(null)
          }}
          onSaved={() => {
            void loadTerritories()
            showSuccessToast(isAr ? 'تم تحديث البيانات الجغرافية بنجاح' : 'Geographic territory updated')
          }}
        />
      )}
    </section>
  )
}
