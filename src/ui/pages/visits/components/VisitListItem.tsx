import { AlertTriangle, CheckCircle2, ChevronRight, HelpCircle, Users } from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import type { VisitRecord } from '../types'

export interface VisitListItemProps {
  item: VisitRecord
  onClick?: () => void
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'V'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function getVisitGpsBadge(item: VisitRecord, lang: string): {
  label: string
  color: string
  bg: string
  kind: 'verified' | 'flagged' | 'low_confidence' | 'unverifiable'
} {
  const accSuffix =
    item.capturedAccuracy != null && Number.isFinite(Number(item.capturedAccuracy))
      ? ` (±${Math.round(Number(item.capturedAccuracy))}m)`
      : ''

  if (item.gpsVerdict === 'verified' && item.gpsVerified) {
    const distSuffix =
      item.gpsDistanceM != null && Number.isFinite(Number(item.gpsDistanceM))
        ? ` · ${Math.round(Number(item.gpsDistanceM))}m`
        : ''
    return {
      kind: 'verified',
      label: `${lang === 'ar' ? 'GPS موثق' : 'Verified'}${distSuffix}${accSuffix}`,
      color: '#059669',
      bg: 'rgba(16, 185, 129, 0.12)',
    }
  }

  if (item.gpsVerdict === 'flagged') {
    const firstReason = item.gpsFlags?.[0]?.reason || (lang === 'ar' ? 'تحقق GPS مرفوض' : 'GPS check failed')
    return {
      kind: 'flagged',
      label: `${lang === 'ar' ? 'مُعلَّم' : 'Flagged'}: ${firstReason}${accSuffix}`,
      color: '#e11d48',
      bg: 'rgba(225, 29, 72, 0.12)',
    }
  }

  if (item.gpsVerdict === 'low_confidence') {
    const reason = item.gpsFlags?.[0]?.reason || (lang === 'ar' ? 'دقة GPS منخفضة' : 'Low-confidence GPS fix')
    return {
      kind: 'low_confidence',
      label: `${lang === 'ar' ? 'ثقة منخفضة' : 'Low confidence'}: ${reason}${accSuffix}`,
      color: '#d97706',
      bg: 'rgba(245, 158, 11, 0.12)',
    }
  }

  const unvReason = item.gpsFlags?.[0]?.reason
  return {
    kind: 'unverifiable',
    label: unvReason
      ? `${lang === 'ar' ? 'غير قابل للتحقق' : 'Unverifiable'}: ${unvReason}${accSuffix}`
      : `${lang === 'ar' ? 'غير قابل للتحقق' : 'Unverifiable'}${accSuffix}`,
    color: '#d97706',
    bg: 'rgba(245, 158, 11, 0.12)',
  }
}

export function VisitListItem({ item, onClick }: VisitListItemProps) {
  const { lang } = useT()
  const clientName = lang === 'ar' ? (item.clientName_ar || item.clientName) : item.clientName
  const repName = lang === 'ar' ? (item.repName_ar || item.repName) : item.repName
  const date = lang === 'ar' ? (item.date_ar || item.date) : item.date
  const outcomeText = item.outcome || (lang === 'ar' ? (item.detail_ar || item.detail) : item.detail)
  const entityLabel = item.hcoName ? (lang === 'ar' ? 'مؤسسة' : 'HCO') : (lang === 'ar' ? 'طبيب' : 'HCP')
  const gpsBadge = getVisitGpsBadge(item, lang)

  return (
    <button
      type="button"
      className="collection-item"
      onClick={onClick}
      style={{
        display: 'grid',
        gridTemplateColumns: '42px minmax(0, 1fr) auto auto',
        alignItems: 'center',
        gap: '14px',
        width: '100%',
        textAlign: 'start',
      }}
    >
      {/* Avatar */}
      <div
        style={{
          width: '42px',
          height: '42px',
          borderRadius: '12px',
          background: item.hcoName ? 'rgba(37, 99, 235, 0.12)' : 'rgba(5, 150, 105, 0.12)',
          color: item.hcoName ? '#2563eb' : '#059669',
          display: 'grid',
          placeItems: 'center',
          fontWeight: 700,
          fontSize: '13px',
          flexShrink: 0,
        }}
      >
        {getInitials(clientName)}
      </div>

      {/* Main Content */}
      <div style={{ minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <span
            style={{
              fontSize: '10.5px',
              fontWeight: 700,
              padding: '2px 7px',
              borderRadius: '6px',
              background: item.hcoName ? 'rgba(37, 99, 235, 0.1)' : 'rgba(5, 150, 105, 0.1)',
              color: item.hcoName ? '#2563eb' : '#059669',
            }}
          >
            {entityLabel}
          </span>
          <strong style={{ fontSize: '14.5px', color: 'var(--heading-text)' }}>
            {clientName}{item.hcoName ? ` · ${item.hcoName}` : ''}
          </strong>
          {item.isDoubleVisit && (
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '4px',
                fontSize: '10.5px',
                padding: '2px 7px',
                borderRadius: '6px',
                background: 'rgba(2, 132, 199, 0.1)',
                color: 'var(--ocean, #0284c7)',
                fontWeight: 600,
              }}
            >
              <Users size={11} />
              {lang === 'ar' ? 'زيارة مشتركة' : 'Double Visit'}
            </span>
          )}
        </div>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap',
            marginTop: '4px',
            fontSize: '12px',
            color: 'var(--muted-text)',
          }}
        >
          <span>{repName}{item.jointRepName ? ` + ${item.jointRepName}` : ''}</span>
          <span>·</span>
          <span>{date}{item.time ? ` (${item.time})` : ''}</span>
          {outcomeText && (
            <>
              <span>·</span>
              <span>{outcomeText}</span>
            </>
          )}
          <span>·</span>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
              padding: '1px 7px',
              borderRadius: '999px',
              background: gpsBadge.bg,
              color: gpsBadge.color,
              fontWeight: 600,
              fontSize: '11px',
            }}
          >
            {gpsBadge.kind === 'verified' ? (
              <CheckCircle2 size={11} />
            ) : gpsBadge.kind === 'flagged' ? (
              <AlertTriangle size={11} />
            ) : (
              <HelpCircle size={11} />
            )}
            {gpsBadge.label}
          </span>
        </div>
      </div>

      <StatusPill status={item.status} />
      <ChevronRight size={16} style={{ color: 'var(--muted-text)' }} />
    </button>
  )
}
