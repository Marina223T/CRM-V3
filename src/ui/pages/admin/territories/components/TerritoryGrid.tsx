'use client'

import { useState, useMemo } from 'react'
import { MapPin, Pencil, AlertCircle, RefreshCw, ChevronDown, ChevronRight, Plus, Shield, Users } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Button } from '@/ui/design-system/components/Button'
import type { TerritoryItem, TerritoryLevel } from '@/lib/crm/crm-service'

export interface TerritoryGridProps {
  territories: TerritoryItem[]
  isLoading?: boolean
  error?: string | null
  isAdmin?: boolean
  onRetry?: () => void
  onEditTerritory?: (terr: TerritoryItem) => void
  onAddChildTerritory?: (parent: TerritoryItem, nextLevel: TerritoryLevel) => void
}

const LEVEL_BADGE: Record<string, { en: string; ar: string; bg: string; color: string }> = {
  country: { en: 'Country', ar: 'دولة', bg: 'rgba(15,23,42,0.08)', color: '#0f172a' },
  governorate: { en: 'Governorate', ar: 'محافظة', bg: 'rgba(37,99,235,0.1)', color: '#2563eb' },
  city: { en: 'City', ar: 'مدينة', bg: 'rgba(16,185,129,0.1)', color: '#059669' },
  district: { en: 'District', ar: 'حي / مركز', bg: 'rgba(124,58,237,0.1)', color: '#7c3aed' },
  area: { en: 'Area', ar: 'منطقة', bg: 'rgba(245,158,11,0.1)', color: '#d97706' },
}

const NEXT_CHILD_LEVEL: Record<string, TerritoryLevel | null> = {
  country: 'governorate',
  governorate: 'city',
  city: 'district',
  district: 'area',
  area: 'area',
}

export function TerritoryGrid({
  territories,
  isLoading = false,
  error = null,
  isAdmin = false,
  onRetry,
  onEditTerritory,
  onAddChildTerritory,
}: TerritoryGridProps) {
  const { t, lang } = useT()
  const isAr = lang === 'ar'
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})

  const { roots, childrenByParent } = useMemo(() => {
    const idSet = new Set(territories.map((item) => item.id))
    const map = new Map<string, TerritoryItem[]>()
    const rootList: TerritoryItem[] = []

    for (const item of territories) {
      if (item.parent_id && idSet.has(item.parent_id)) {
        const list = map.get(item.parent_id) ?? []
        list.push(item)
        map.set(item.parent_id, list)
      } else {
        rootList.push(item)
      }
    }
    return { roots: rootList, childrenByParent: map }
  }, [territories])

  if (isLoading) {
    return (
      <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted-text)' }}>
        <RefreshCw size={24} className="animate-spin" style={{ margin: '0 auto 12px' }} />
        <p>{isAr ? 'جاري تحميل الخريطة الجغرافية من قاعدة البيانات...' : 'Loading geographic hierarchy from database...'}</p>
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ padding: '32px', textAlign: 'center', background: 'rgba(239, 68, 68, 0.08)', borderRadius: '12px' }}>
        <AlertCircle size={24} style={{ color: '#ef4444', margin: '0 auto 8px' }} />
        <p style={{ color: '#ef4444', fontWeight: 600, margin: '0 0 12px' }}>{error}</p>
        {onRetry && (
          <Button variant="secondary" onClick={onRetry}>
            {isAr ? 'إعادة المحاولة' : 'Try Again'}
          </Button>
        )}
      </div>
    )
  }

  if (territories.length === 0) {
    return <EmptyState message={t('admin.territories.emptyState')} />
  }

  const toggleExpand = (id: string) => {
    setCollapsed((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  const renderNode = (terr: TerritoryItem, depth: number) => {
    const children = childrenByParent.get(terr.id) ?? []
    const isCollapsed = Boolean(collapsed[terr.id])
    const name = isAr ? (terr.name_ar || terr.name) : terr.name
    const badge = LEVEL_BADGE[terr.level] || LEVEL_BADGE.city
    const nextLevel = NEXT_CHILD_LEVEL[terr.level]
    const targetStr = `${terr.target_currency} ${Number(terr.target).toLocaleString()}`
    const assignedUsers = terr.assigned_users ?? []

    return (
      <div key={terr.id} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <div
          className="collection-item"
          style={{
            marginInlineStart: `${depth * 24}px`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '14px',
            flexWrap: 'wrap',
            opacity: terr.is_active ? 1 : 0.6,
            borderInlineStart: depth > 0 ? '3px solid var(--border-soft, #cbd5e1)' : undefined,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flex: '1 1 320px' }}>
            {children.length > 0 ? (
              <button
                type="button"
                onClick={() => toggleExpand(terr.id)}
                style={{ border: 'none', background: 'transparent', cursor: 'pointer', padding: '4px', color: 'var(--muted-text)', display: 'inline-flex' }}
                aria-label={isCollapsed ? 'Expand' : 'Collapse'}
              >
                {isCollapsed ? <ChevronRight size={16} /> : <ChevronDown size={16} />}
              </button>
            ) : (
              <span style={{ width: '24px', display: 'inline-block' }} />
            )}

            <div className="item-icon">
              <MapPin size={16} />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>{name}</strong>
                <span style={{ fontSize: '11px', fontWeight: 700, padding: '2px 8px', borderRadius: '999px', background: badge.bg, color: badge.color }}>
                  {isAr ? badge.ar : badge.en}
                </span>
                {!terr.is_active && (
                  <span style={{ fontSize: '11px', color: 'var(--muted-text)', background: 'var(--border-soft)', padding: '2px 6px', borderRadius: '4px' }}>
                    {isAr ? 'غير نشط' : 'Inactive'}
                  </span>
                )}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--muted-text)' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                  <Shield size={12} />
                  {terr.effective_manager_name ? (
                    <>
                      <strong style={{ color: 'var(--heading-text)' }}>{terr.effective_manager_name}</strong>
                      <span>({terr.effective_manager_role === 'business_unit_manager' ? 'BUM' : 'FLM'})</span>
                      {terr.is_inherited_manager && terr.inherited_from_name && (
                        <span style={{ fontSize: '11px', color: '#2563eb' }}>
                          · {isAr ? `موروث من ${terr.inherited_from_name}` : `Inherited from ${terr.inherited_from_name}`}
                        </span>
                      )}
                    </>
                  ) : (
                    <span style={{ color: '#d97706', fontWeight: 600 }}>
                      {isAr ? 'بدون مدير مسؤول' : 'Unassigned Manager'}
                    </span>
                  )}
                </span>

                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                  <Users size={12} />
                  {assignedUsers.length > 0
                    ? assignedUsers.map((u) => u.full_name).join(', ')
                    : isAr ? 'لا يوجد مناديب' : 'No Reps assigned'}
                </span>

                <span>· {terr.accounts_count} {isAr ? 'عميل' : 'accounts'}</span>
                {terr.region && !terr.parent_id && (
                  <span>· {isAr ? 'إقليم:' : 'Legacy region:'} {terr.region}</span>
                )}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            {Number(terr.target) > 0 && (
              <b style={{ color: 'var(--ocean)', fontSize: '13.5px', marginInlineEnd: '4px' }}>
                {targetStr}
              </b>
            )}

            {isAdmin && onAddChildTerritory && nextLevel && (
              <Button
                variant="secondary"
                onClick={() => onAddChildTerritory(terr, nextLevel)}
                style={{ height: '32px', padding: '0 10px', fontSize: '12px' }}
              >
                <Plus size={13} style={{ marginInlineEnd: '4px' }} />
                {isAr ? 'إضافة فرع' : 'Add Child'}
              </Button>
            )}

            {isAdmin && onEditTerritory && (
              <Button
                variant="secondary"
                onClick={() => onEditTerritory(terr)}
                style={{ height: '32px', padding: '0 10px', fontSize: '12px' }}
              >
                <Pencil size={13} style={{ marginInlineEnd: '4px' }} />
                {isAr ? 'تعديل' : 'Edit'}
              </Button>
            )}
          </div>
        </div>

        {!isCollapsed && children.map((child) => renderNode(child, depth + 1))}
      </div>
    )
  }

  return (
    <div className="collection-list" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
      {roots.map((root) => renderNode(root, 0))}
    </div>
  )
}
