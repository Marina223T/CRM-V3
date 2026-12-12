'use client'

import { useState } from 'react'
import { AlertTriangle, Archive } from 'lucide-react'
import { Modal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { targetsApi } from '@/lib/targets/targets-service'
import type { Target } from '@/lib/targets/targets-service'

export interface TargetArchiveModalProps {
  isOpen: boolean
  target: Target | null
  onClose: () => void
  onArchived: () => void
}

export function TargetArchiveModal({ isOpen, target, onClose, onArchived }: TargetArchiveModalProps) {
  const { lang } = useT()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!target) return null

  const handleConfirm = async () => {
    setLoading(true)
    setError(null)
    try {
      await targetsApi.archiveTarget(target.id)
      onArchived()
      onClose()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Modal isOpen={isOpen} onClose={onClose}>
      <div style={{ padding: '24px', maxWidth: '440px', width: '100%' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '14px', marginBottom: '16px' }}>
          <div
            style={{
              width: '42px',
              height: '42px',
              borderRadius: '12px',
              background: 'rgba(245, 158, 11, 0.1)',
              color: 'var(--amber, #f59e0b)',
              display: 'grid',
              placeItems: 'center',
              flexShrink: 0,
            }}
          >
            <AlertTriangle size={22} />
          </div>
          <div>
            <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 800, color: 'var(--heading-text)' }}>
              {lang === 'ar' ? 'تأكيد أرشفة المستهدف' : 'Confirm Target Archive'}
            </h3>
            <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? 'سيتم أرشفة هذا المستهدف. لا يمكن التراجع عن هذا الإجراء.'
                : 'This target will be archived. Historical achievement data is preserved.'}
            </p>
          </div>
        </div>

        <div
          style={{
            padding: '12px 16px',
            borderRadius: '12px',
            background: 'var(--surface-raised, #f8fafc)',
            border: '1px solid var(--border-card, #e2e8f0)',
            marginBottom: '16px',
            fontSize: '13px',
          }}
        >
          <div style={{ fontWeight: 700, color: 'var(--heading-text)', marginBottom: '4px' }}>
            {lang === 'ar' && target.name_ar ? target.name_ar : target.name}
          </div>
          <div style={{ color: 'var(--muted-text)', fontSize: '12px' }}>
            {target.scope_name || target.scope_id} · {target.target_type}
          </div>
        </div>

        {error && (
          <div style={{ padding: '10px 14px', borderRadius: '10px', background: 'rgba(225,29,72,0.1)', border: '1px solid rgba(225,29,72,0.25)', color: 'var(--rose,#e11d48)', fontSize: '12.5px', marginBottom: '14px' }}>
            {error}
          </div>
        )}

        <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
          <Button variant="secondary" onClick={onClose} disabled={loading}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button
            variant="primary"
            onClick={handleConfirm}
            disabled={loading}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              background: 'var(--amber, #f59e0b)',
              borderColor: 'var(--amber, #f59e0b)',
              color: '#ffffff',
            }}
          >
            <Archive size={15} />
            <span>{loading ? '...' : (lang === 'ar' ? 'أرشفة المستهدف' : 'Archive Target')}</span>
          </Button>
        </div>
      </div>
    </Modal>
  )
}
