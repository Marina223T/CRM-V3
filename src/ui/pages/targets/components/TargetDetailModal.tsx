'use client'

import { useEffect, useState } from 'react'
import {
  X,
  Edit2,
  Archive,
  Calendar,
  User,
  Database,
  Info,
  Package,
  RefreshCw,
} from 'lucide-react'
import { Modal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import {
  targetsApi,
  type Target,
  type TargetAchievementDetail,
} from '@/lib/targets/targets-service'

export interface TargetDetailModalProps {
  isOpen: boolean
  target: Target | null
  onClose: () => void
  onEdit: (target: Target) => void
  onArchive: (target: Target) => void
  canManage?: boolean
}

export function TargetDetailModal({
  isOpen,
  target,
  onClose,
  onEdit,
  onArchive,
  canManage = false,
}: TargetDetailModalProps) {
  const { lang } = useT()
  const [detail, setDetail] = useState<TargetAchievementDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen || !target) {
      setDetail(null)
      setDetailError(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setDetailError(null)
    targetsApi
      .getAchievement(target.id)
      .then((res) => {
        if (!cancelled) setDetail(res)
      })
      .catch((err) => {
        if (!cancelled) {
          setDetailError(err instanceof Error ? err.message : String(err))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [isOpen, target])

  if (!isOpen || !target) return null

  const displayName = lang === 'ar' && target.name_ar ? target.name_ar : target.name
  const isArchived = target.status === 'archived'
  const achievedPct = detail
    ? parseFloat(detail.achievement_pct)
    : target.achievement_pct
      ? parseFloat(target.achievement_pct)
      : 0

  return (
    <Modal isOpen={isOpen} onClose={onClose}>
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          maxHeight: 'calc(100vh - 44px)',
          width: '100%',
        }}
      >
        {/* Header */}
        <div
          style={{
            padding: '20px 24px 16px',
            borderBottom: '1px solid var(--border-subtle)',
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: '12px',
            flexShrink: 0,
          }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '6px' }}>
              <StatusPill status={target.status} />
              <span
                style={{
                  fontSize: '11px',
                  fontWeight: 700,
                  padding: '2px 8px',
                  borderRadius: '99px',
                  background: 'var(--input-bg)',
                  color: 'var(--text-secondary)',
                  textTransform: 'uppercase',
                }}
              >
                {target.target_type.replace('_', ' ')}
              </span>
            </div>
            <h2 style={{ fontSize: '18px', fontWeight: 800, margin: 0, color: 'var(--heading-text)', wordBreak: 'break-word' }}>
              {displayName}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={lang === 'ar' ? 'إغلاق' : 'Close'}
            style={{
              border: 0,
              background: 'transparent',
              cursor: 'pointer',
              color: 'var(--muted-text)',
              padding: '4px',
              flexShrink: 0,
            }}
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable Body */}
        <div
          style={{
            padding: '20px 24px',
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
            flex: 1,
          }}
        >
          {/* Key Metadata Grid */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
              gap: '10px',
            }}
          >
            <div
              style={{
                padding: '12px',
                borderRadius: '12px',
                background: 'var(--input-bg)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '5px', marginBottom: '4px' }}>
                <User size={12} /> {lang === 'ar' ? 'النطاق' : 'Scope'}
              </span>
              <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                {target.scope_name || target.scope_id || (lang === 'ar' ? 'الشركة كاملة' : 'Company-wide')}
              </strong>
              <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted-text)', marginTop: '2px' }}>
                {target.scope_type.replace('_', ' ')}
              </span>
            </div>

            <div
              style={{
                padding: '12px',
                borderRadius: '12px',
                background: 'var(--input-bg)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '5px', marginBottom: '4px' }}>
                <Calendar size={12} /> {lang === 'ar' ? 'الفترة' : 'Period'}
              </span>
              <strong style={{ fontSize: '13px', color: 'var(--heading-text)', display: 'block' }}>
                {formatDate(target.period_start, lang)} — {formatDate(target.period_end, lang)}
              </strong>
              <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted-text)', marginTop: '2px', textTransform: 'capitalize' }}>
                {target.period_type}
              </span>
            </div>

            {target.product_name && (
              <div
                style={{
                  padding: '12px',
                  borderRadius: '12px',
                  background: 'var(--input-bg)',
                  border: '1px solid var(--border-subtle)',
                }}
              >
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '5px', marginBottom: '4px' }}>
                  <Package size={12} /> {lang === 'ar' ? 'المنتج' : 'Product'}
                </span>
                <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                  {target.product_name}
                </strong>
              </div>
            )}
          </div>

          {/* Achievement Numbers & Formula */}
          <div
            style={{
              padding: '14px 16px',
              borderRadius: '14px',
              background: 'var(--input-bg)',
              border: '1px solid var(--border-subtle)',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
              <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--heading-text)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Database size={14} style={{ color: 'var(--sky, #0284c7)' }} />
                {lang === 'ar' ? 'تفاصيل الحساب الفعلي (PostgreSQL)' : 'Live PostgreSQL Achievement Breakdown'}
              </span>
              <strong style={{ fontSize: '14px', color: achievedPct >= 100 ? 'var(--green-text)' : 'var(--sky, #0284c7)' }}>
                {achievedPct.toFixed(1)}%
              </strong>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: '13px' }}>
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {lang === 'ar' ? 'المستهدف' : 'Target Goal'}
                </span>
                <strong style={{ color: 'var(--heading-text)' }}>
                  {Number(detail?.target_value ?? target.target_value).toLocaleString()}
                </strong>
              </div>
              <div>
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                  {lang === 'ar' ? 'المتحقق الفعلي' : 'Achieved Value'}
                </span>
                <strong style={{ color: 'var(--heading-text)' }}>
                  {loading
                    ? '...'
                    : Number(detail?.achieved_value ?? target.achieved_value ?? 0).toLocaleString()}
                </strong>
              </div>
            </div>

            {loading ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--muted-text)' }}>
                <RefreshCw size={12} className="animate-spin" />
                {lang === 'ar' ? 'جارٍ تحميل معادلة الحساب...' : 'Loading live calculation formula...'}
              </div>
            ) : detailError ? (
              <div style={{ fontSize: '12px', color: 'var(--rose-text)' }}>{detailError}</div>
            ) : detail ? (
              <div style={{ fontSize: '11.5px', color: 'var(--muted-text)', borderTop: '1px solid var(--border-subtle)', paddingTop: '8px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <div>
                  <strong style={{ color: 'var(--text-secondary)' }}>{lang === 'ar' ? 'المعادلة:' : 'Formula:'}</strong>{' '}
                  <span className="mono">{detail.formula}</span>
                </div>
                <div>
                  <strong style={{ color: 'var(--text-secondary)' }}>{lang === 'ar' ? 'المصدر:' : 'Source:'}</strong>{' '}
                  <span className="mono">{detail.source_table}</span>
                </div>
              </div>
            ) : null}
          </div>

          {target.notes && (
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '12px',
                background: 'var(--input-bg)',
                border: '1px solid var(--border-subtle)',
                fontSize: '12.5px',
                color: 'var(--card-text)',
              }}
            >
              <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                {lang === 'ar' ? 'ملاحظات' : 'Notes'}
              </span>
              {target.notes}
            </div>
          )}

          {/* Workflow & Authorization Notice (honest reflection of backend policy) */}
          <div
            style={{
              padding: '10px 14px',
              borderRadius: '10px',
              background: 'rgba(63, 101, 147, 0.08)',
              border: '1px solid var(--border-subtle)',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '8px',
              fontSize: '12px',
              color: 'var(--text-secondary)',
              lineHeight: 1.5,
            }}
          >
            <Info size={15} style={{ flexShrink: 0, marginTop: '2px', color: 'var(--sky, #0284c7)' }} />
            <span>
              {canManage
                ? (lang === 'ar'
                    ? 'تُدار المستهدفات مباشرة من قِبل مدير النظام (نشط / غير نشط / مؤرشف) ولا توجد مرحلة موافقة منفصلة في سير العمل.'
                    : 'Targets are managed directly by Administrators (Active / Inactive / Archived). There is no separate pending-approval step for targets.')
                : (lang === 'ar'
                    ? 'عرض للقراءة فقط حسب صلاحيات دورك. إنشاء أو تعديل أو أرشفة المستهدفات متاح لمدير النظام فقط.'
                    : 'Read-only view scoped to your role. Only Administrators can create, edit, or archive targets.')}
            </span>
          </div>
        </div>

        {/* Footer */}
        <div
          style={{
            padding: '14px 24px 18px',
            borderTop: '1px solid var(--border-subtle)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '10px',
            flexShrink: 0,
          }}
        >
          <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
            {target.created_by_name
              ? `${lang === 'ar' ? 'أنشئ بواسطة:' : 'Created by'} ${target.created_by_name}`
              : ''}
          </span>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginInlineStart: 'auto' }}>
            {canManage && !isArchived && (
              <>
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    onClose()
                    onArchive(target)
                  }}
                  style={{ color: 'var(--rose-text)', borderColor: 'rgba(225, 29, 72, 0.35)' }}
                >
                  <Archive size={14} />
                  {lang === 'ar' ? 'أرشفة' : 'Archive'}
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => {
                    onClose()
                    onEdit(target)
                  }}
                >
                  <Edit2 size={14} />
                  {lang === 'ar' ? 'تعديل المستهدف' : 'Edit Target'}
                </Button>
              </>
            )}
            <Button type="button" variant="secondary" onClick={onClose}>
              {lang === 'ar' ? 'إغلاق' : 'Close'}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  )
}
