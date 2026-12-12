import { MapPin, Pencil, AlertCircle, RefreshCw } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatRepName } from '@/lib/format'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Button } from '@/ui/design-system/components/Button'
import type { TerritoryItem } from '@/lib/crm/crm-service'

export interface TerritoryGridProps {
  territories: TerritoryItem[]
  isLoading?: boolean
  error?: string | null
  onRetry?: () => void
  onEditTerritory?: (terr: TerritoryItem) => void
}

export function TerritoryGrid({
  territories,
  isLoading = false,
  error = null,
  onRetry,
  onEditTerritory,
}: TerritoryGridProps) {
  const { t, lang } = useT()

  if (isLoading) {
    return (
      <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted-text)' }}>
        <RefreshCw size={24} className="animate-spin" style={{ margin: '0 auto 12px' }} />
        <p>{lang === 'ar' ? 'جاري تحميل المناطق من قاعدة البيانات...' : 'Loading territories from database...'}</p>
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
            {lang === 'ar' ? 'إعادة المحاولة' : 'Try Again'}
          </Button>
        )}
      </div>
    )
  }

  if (territories.length === 0) {
    return <EmptyState message={t('admin.territories.emptyState')} />
  }

  return (
    <div className="collection-list">
      {territories.map((terr) => {
        const name = lang === 'ar' ? (terr.name_ar || terr.name) : terr.name
        const lead = terr.lead_rep ? formatRepName(terr.lead_rep, lang) : (lang === 'ar' ? 'غير محدد' : 'Unassigned')
        const targetStr = `${terr.target_currency} ${Number(terr.target).toLocaleString()}`
        return (
          <div
            key={terr.id}
            className="collection-item"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '16px',
              opacity: terr.is_active ? 1 : 0.6,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '14px', flex: 1 }}>
              <div className="item-icon">
                <MapPin />
              </div>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>{name}</strong>
                  {!terr.is_active && (
                    <span style={{ fontSize: '11px', color: 'var(--muted-text)', background: 'var(--border-soft)', padding: '2px 6px', borderRadius: '4px' }}>
                      {lang === 'ar' ? 'مؤرشفة' : 'Archived'}
                    </span>
                  )}
                </div>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                  {t('admin.territories.leadAccounts', { lead, count: terr.accounts_count })}
                  {terr.region ? ` · ${terr.region}` : ''}
                </span>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <b style={{ color: 'var(--ocean)', fontSize: '14px' }}>
                {t('admin.territories.targetAmount', { target: targetStr })}
              </b>

              {onEditTerritory && (
                <Button
                  variant="secondary"
                  onClick={() => onEditTerritory(terr)}
                  style={{
                    height: '32px',
                    padding: '0 10px',
                    fontSize: '12px',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '4px',
                  }}
                >
                  <Pencil size={13} />
                  <span>{lang === 'ar' ? 'تعديل' : 'Edit'}</span>
                </Button>
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}
