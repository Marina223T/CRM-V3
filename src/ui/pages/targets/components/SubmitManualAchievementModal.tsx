'use client'

import { useState } from 'react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import { targetsApi, type Target } from '@/lib/targets/targets-service'
import { emitDataChanged, showSuccessToast } from '@/lib/feedback/mutation-feedback'

export interface SubmitManualAchievementModalProps {
  isOpen: boolean
  targets: Target[]
  onClose: () => void
  onSubmitted: () => void
}

export function SubmitManualAchievementModal({
  isOpen,
  targets,
  onClose,
  onSubmitted,
}: SubmitManualAchievementModalProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const activeTargets = targets.filter((t) => t.status === 'active')

  const [targetId, setTargetId] = useState('')
  const selectedTargetId = targetId || activeTargets[0]?.id || ''
  const [amount, setAmount] = useState('')
  const [achievementDate, setAchievementDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [invoiceReference, setInvoiceReference] = useState('')
  const [evidenceFilename, setEvidenceFilename] = useState('')
  const [description, setDescription] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!isOpen) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    const amt = parseFloat(amount)
    if (!selectedTargetId) {
      setError(isAr ? 'يرجى اختيار المستهدف' : 'Please select an active target.')
      return
    }
    if (isNaN(amt) || amt <= 0) {
      setError(isAr ? 'القيمة يجب أن تكون أكبر من صفر' : 'Achievement amount must be greater than zero.')
      return
    }
    if (!description.trim() || description.trim().length < 3) {
      setError(isAr ? 'يرجى إدخال وصف أو مبرر واضح' : 'Please provide a clear description / business justification.')
      return
    }

    setSaving(true)
    try {
      await targetsApi.submitManualAchievement(selectedTargetId, {
        amount: amt,
        achievement_date: achievementDate,
        description: description.trim(),
        invoice_reference: invoiceReference.trim() || undefined,
        evidence_filename: evidenceFilename.trim() || undefined,
      })
      showSuccessToast(
        isAr
          ? 'تم إرسال طلب التحقيق اليدوي للمراجعة. لن يُحتسب قبل الاعتماد.'
          : 'Manual achievement submitted for approval. It will count once approved.',
      )
      emitDataChanged('targets', 'dashboard')
      setAmount('')
      setDescription('')
      setInvoiceReference('')
      setEvidenceFilename('')
      onSubmitted()
      onClose()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : isAr ? 'فشل إرسال الطلب' : 'Failed to submit manual achievement.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={isAr ? 'تقديم تحقيق يدوي للمستهدف' : 'Submit Manual Achievement'}
      kicker={isAr ? 'يتطلب اعتماد المدير' : 'MANAGER APPROVAL REQUIRED'}
      size="md"
      isForm
      onSubmit={handleSubmit}
      closeDisabled={saving}
      error={error}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            {isAr ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="submit" loading={saving}>
            {isAr ? 'إرسال للاعتماد' : 'Submit for Approval'}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div>
          <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
            {isAr ? 'المستهدف' : 'Target'} *
          </label>
          <select
            value={selectedTargetId}
            onChange={(e) => setTargetId(e.target.value)}
            style={{ width: '100%', height: '40px', padding: '0 10px', borderRadius: '10px', border: '1px solid var(--border-input, #cbd5e1)' }}
          >
            <option value="">{isAr ? '— اختر مستهدفاً نشطاً —' : '— Select active target —'}</option>
            {activeTargets.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({formatDate(t.period_start, lang)} → {formatDate(t.period_end, lang)})
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <div>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
              {isAr ? 'القيمة المحققة' : 'Achievement Amount'} *
            </label>
            <input
              type="number"
              step="any"
              min="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="15000"
              style={{ width: '100%', height: '40px', padding: '0 12px', borderRadius: '10px', border: '1px solid var(--border-input, #cbd5e1)' }}
            />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
              {isAr ? 'تاريخ التحقيق' : 'Achievement Date'} *
              {achievementDate && (
                <span style={{ marginInlineStart: '6px', fontWeight: 700, color: 'var(--sky, #0284c7)' }}>
                  ({formatDate(achievementDate, lang)})
                </span>
              )}
            </label>
            <input
              type="date"
              value={achievementDate}
              onChange={(e) => setAchievementDate(e.target.value)}
              style={{ width: '100%', height: '40px', padding: '0 12px', borderRadius: '10px', border: '1px solid var(--border-input, #cbd5e1)' }}
            />
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <div>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
              {isAr ? 'مرجع الفاتورة / النشاط (اختياري)' : 'Reference # (optional)'}
            </label>
            <input
              type="text"
              value={invoiceReference}
              onChange={(e) => setInvoiceReference(e.target.value)}
              placeholder="e.g. PO-2026-101"
              style={{ width: '100%', height: '40px', padding: '0 12px', borderRadius: '10px', border: '1px solid var(--border-input, #cbd5e1)' }}
            />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
              {isAr ? 'مرفق الدليل الداعم (اختياري)' : 'Supporting Evidence (optional)'}
            </label>
            <input
              type="file"
              onChange={(e) => setEvidenceFilename(e.target.files?.[0]?.name || '')}
              style={{ width: '100%', fontSize: '12px', paddingTop: '8px' }}
            />
          </div>
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px' }}>
            {isAr ? 'الوصف / المبرر التجاري' : 'Description / Business Justification'} *
          </label>
          <textarea
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder={isAr ? 'اشرح سبب التحقيق اليدوي...' : 'Explain the manual achievement details...'}
            style={{ width: '100%', padding: '10px 12px', borderRadius: '10px', border: '1px solid var(--border-input, #cbd5e1)' }}
          />
        </div>

        {error && <FieldError message={error} />}
      </div>
    </StandardModal>
  )
}
