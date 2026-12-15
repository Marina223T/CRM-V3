'use client'

import { useState, useEffect, useCallback } from 'react'
import { MapPin, Plus, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { useT } from '@/lib/i18n'
import { TerritoryGrid } from './components/TerritoryGrid'
import { TerritoryFormDrawer } from './components/TerritoryFormDrawer'
import { crmService, type TerritoryItem } from '@/lib/crm/crm-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { showSuccessToast } from '@/lib/feedback/mutation-feedback'

export default function AdminTerritoriesPage() {
  const { t, lang } = useT()
  const [territories, setTerritories] = useState<TerritoryItem[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedTerritory, setSelectedTerritory] = useState<TerritoryItem | null>(null)
  const [isDrawerOpen, setIsDrawerOpen] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const showToast = (msg: string) => {
    showSuccessToast(msg)
  }

  const loadTerritories = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const items = await crmService.fetchTerritories(false)
      setTerritories(items)
    } catch (err: any) {
      setError(err?.message || (lang === 'ar' ? 'فشل تحميل المناطق' : 'Failed to load territories'))
    } finally {
      setIsLoading(false)
    }
  }, [lang])

  useEffect(() => {
    loadTerritories()
  }, [loadTerritories])

  useLiveRefresh(['territories'], loadTerritories)

  const handleOpenAdd = () => {
    setSelectedTerritory(null)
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
            <span style={{ marginInlineStart: '6px' }}>{lang === 'ar' ? 'تحديث' : 'Refresh'}</span>
          </Button>
          <Button variant="primary" onClick={handleOpenAdd}>
            <Plus data-icon="inline-start" /> {lang === 'ar' ? 'إضافة منطقة' : 'Add Territory'}
          </Button>
        </div>
      </div>

      <div style={{ marginTop: '36px' }}>
        <TerritoryGrid
          territories={territories}
          isLoading={isLoading}
          error={error}
          onRetry={loadTerritories}
          onEditTerritory={handleOpenEdit}
        />
      </div>

      <TerritoryFormDrawer
        territory={selectedTerritory}
        isOpen={isDrawerOpen}
        onClose={() => {
          setIsDrawerOpen(false)
          setSelectedTerritory(null)
        }}
        onSaved={() => {
          loadTerritories()
          showToast(lang === 'ar' ? 'تم حفظ المنطقة بنجاح في قاعدة البيانات' : 'Territory saved successfully to database')
        }}
      />

      {toastMessage && <Toast message={toastMessage} />}
    </section>
  )
}
