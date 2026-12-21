'use client'

import { useState } from 'react'
import { CheckCircle2, XCircle, Clock, FileText } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { targetsApi, type ManualAchievementEntry } from '@/lib/targets/targets-service'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

export interface PendingApprovalsSectionProps {
  entries: ManualAchievementEntry[]
  onDecided: () => void
}

export function PendingApprovalsSection({ entries, onDecided }: PendingApprovalsSectionProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [comments, setComments] = useState<Record<string, string>>({})
  const [busyId, setBusyId] = useState<string | null>(null)

  if (entries.length === 0) return null

  const handleDecision = async (entryId: string, decision: 'approved' | 'rejected') => {
    setBusyId(entryId)
    try {
      await targetsApi.decideManualAchievement(entryId, {
        decision,
        comment: comments[entryId]?.trim() || undefined,
      })
      showSuccessToast(
        decision === 'approved'
          ? isAr ? 'تم اعتماد التحقيق اليدوي' : 'Manual achievement approved'
          : isAr ? 'تم رفض التحقيق اليدوي' : 'Manual achievement rejected',
      )
      emitDataChanged('targets', 'dashboard')
      onDecided()
    } catch (err) {
      showErrorToast(err, isAr ? 'فشل تنفيذ القرار' : 'Failed to process decision')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div
      className="panel"
      style={{
        padding: '18px 20px',
        borderRadius: '18px',
        border: '1px solid rgba(245,158,11,0.35)',
        background: 'var(--card-bg)',
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <Clock size={18} style={{ color: '#d97706' }} />
        <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 800, color: 'var(--heading-text)' }}>
          {isAr ? 'طلبات اعتماد التحقيق المعلقة' : 'Pending Achievement Approvals'} ({entries.length})
        </h3>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {entries.map((e) => (
          <div
            key={e.id}
            style={{
              padding: '12px 14px',
              borderRadius: '12px',
              background: 'var(--input-bg, #f8fafc)',
              border: '1px solid var(--border-subtle, #e2e8f0)',
              display: 'flex',
              flexDirection: 'column',
              gap: '8px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
              <div>
                <strong style={{ fontSize: '13.5px', color: 'var(--heading-text)' }}>
                  {e.submitted_by_name}
                </strong>{' '}
                <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                  ({e.submitted_by_role}) · {e.target_name}
                </span>
              </div>
              <strong style={{ fontSize: '14px', color: '#2563eb' }}>
                {Number(e.amount).toLocaleString()}
              </strong>
            </div>

            <div style={{ fontSize: '12.5px', color: 'var(--text-secondary)' }}>
              {e.description}
              {e.evidence_filename && (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', marginInlineStart: '10px', color: 'var(--muted-text)', fontSize: '11.5px' }}>
                  <FileText size={12} /> {e.evidence_filename}
                </span>
              )}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', fontSize: '11.5px', color: 'var(--muted-text)' }}>
              <span>
                {isAr ? 'تاريخ التحقيق:' : 'Achievement Date:'} {e.achievement_date} · {isAr ? 'تاريخ التقديم:' : 'Submitted:'} {e.created_at.slice(0, 10)}
              </span>
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                <input
                  type="text"
                  placeholder={isAr ? 'تعليق (اختياري)...' : 'Comment (optional)...'}
                  value={comments[e.id] || ''}
                  onChange={(ev) => setComments((prev) => ({ ...prev, [e.id]: ev.target.value }))}
                  style={{ height: '32px', padding: '0 10px', borderRadius: '8px', border: '1px solid var(--border-input, #cbd5e1)', fontSize: '12px' }}
                />
                <Button
                  variant="primary"
                  type="button"
                  disabled={busyId === e.id}
                  onClick={() => handleDecision(e.id, 'approved')}
                  style={{ height: '32px', padding: '0 12px', fontSize: '12px' }}
                >
                  <CheckCircle2 size={13} style={{ marginInlineEnd: '4px' }} />
                  {isAr ? 'اعتماد' : 'Approve'}
                </Button>
                <Button
                  variant="secondary"
                  type="button"
                  disabled={busyId === e.id}
                  onClick={() => handleDecision(e.id, 'rejected')}
                  style={{ height: '32px', padding: '0 12px', fontSize: '12px', color: '#e11d48' }}
                >
                  <XCircle size={13} style={{ marginInlineEnd: '4px' }} />
                  {isAr ? 'رفض' : 'Reject'}
                </Button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
