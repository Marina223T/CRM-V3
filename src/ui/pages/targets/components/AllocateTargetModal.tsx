'use client'

import { useEffect, useMemo, useState } from 'react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { targetsApi, type Target, type TargetScopeOptions } from '@/lib/targets/targets-service'
import { emitDataChanged, showSuccessToast } from '@/lib/feedback/mutation-feedback'

export interface AllocateTargetModalProps {
  isOpen: boolean
  parentTarget: Target | null
  role?: string
  onClose: () => void
  onAllocated: () => void
}

export function AllocateTargetModal({
  isOpen,
  parentTarget,
  role = 'admin',
  onClose,
  onAllocated,
}: AllocateTargetModalProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'

  const [scopeOptions, setScopeOptions] = useState<TargetScopeOptions | null>(null)
  const [recipientType, setRecipientType] = useState<'flm_team' | 'rep'>(
    role === 'first_line_manager' || role === 'business_unit_manager' ? 'rep' : 'flm_team',
  )
  const [recipientId, setRecipientId] = useState('')
  const [amount, setAmount] = useState('')
  const [notes, setNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    let active = true
    targetsApi
      .getScopeOptions()
      .then((opts) => {
        if (active) setScopeOptions(opts)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [isOpen])

  const assigned = Number(parentTarget?.target_value || 0)
  const alreadyAllocated = Number(parentTarget?.allocated_amount || 0)
  const available = Number(parentTarget?.unallocated_amount ?? Math.max(0, assigned - alreadyAllocated))
  const amountNum = parseFloat(amount) || 0
  const remainingAfter = Math.max(0, available - amountNum)

  const eligibleRecipients = useMemo(() => {
    if (!scopeOptions) return []
    if (recipientType === 'flm_team') return scopeOptions.flms
    return scopeOptions.reps
  }, [scopeOptions, recipientType])

  if (!isOpen || !parentTarget) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!recipientId) {
      setError(isAr ? 'يرجى اختيار الموظف المستلم' : 'Please select an eligible employee.')
      return
    }
    if (isNaN(amountNum) || amountNum <= 0) {
      setError(isAr ? 'المبلغ يجب أن يكون أكبر من صفر' : 'Allocation amount must be greater than zero.')
      return
    }
    if (amountNum > available) {
      setError(
        isAr
          ? `المبلغ المطلوب (${amountNum}) يتجاوز المتاح غير الموزع (${available}).`
          : `Allocation (${amountNum}) exceeds available unallocated target (${available}).`,
      )
      return
    }

    setSaving(true)
    try {
      await targetsApi.allocateTarget(parentTarget.id, {
        recipient_scope_type: recipientType,
        recipient_scope_id: recipientId,
        amount: amountNum,
        notes: notes.trim() || undefined,
      })
      showSuccessToast(isAr ? 'تم توزيع المستهدف بنجاح' : 'Target allocated successfully')
      emitDataChanged('targets', 'dashboard')
      onAllocated()
      onClose()
    } catch (err: any) {
      setError(err?.message || (isAr ? 'فشل توزيع المستهدف' : 'Failed to allocate target.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={isAr ? `توزيع المستهدف: ${parentTarget.name}` : `Allocate Target: ${parentTarget.name}`}
      kicker={isAr ? 'توزيع المستهدفات' : 'TARGET DISTRIBUTION'}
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
            {isAr ? 'توزيع المستهدف' : 'Confirm Allocation'}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            gap: '10px',
            padding: '12px',
            borderRadius: '10px',
            background: 'var(--surface-raised, #f8fafc)',
            border: '1px solid var(--border-soft, #e2e8f0)',
          }}
        >
          <div>
            <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'المعين' : 'Assigned'}</div>
            <strong style={{ fontSize: '14px' }}>{assigned.toLocaleString()}</strong>
          </div>
          <div>
            <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'الموزع' : 'Allocated'}</div>
            <strong style={{ fontSize: '14px' }}>{alreadyAllocated.toLocaleString()}</strong>
          </div>
          <div>
            <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{isAr ? 'غير موزع' : 'Unallocated'}</div>
            <strong style={{ fontSize: '14px', color: '#059669' }}>{available.toLocaleString()}</strong>
          </div>
        </div>

        {role !== 'first_line_manager' && role !== 'business_unit_manager' && (
          <div>
            <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '6px' }}>
              {isAr ? 'نوع المستلم' : 'Recipient Role'}
            </label>
            <select
              value={recipientType}
              onChange={(e) => {
                setRecipientType(e.target.value as 'flm_team' | 'rep')
                setRecipientId('')
              }}
              style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-input)' }}
            >
              <option value="flm_team">{isAr ? 'مشرف خط أول (FLM)' : 'First Line Manager (FLM)'}</option>
              <option value="rep">{isAr ? 'مندوب مبيعات (Rep)' : 'Medical Representative (Rep)'}</option>
            </select>
          </div>
        )}

        <div>
          <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '6px' }}>
            {role === 'business_unit_manager'
              ? isAr
                ? 'مندوب المبيعات التابع (Rep)'
                : 'Subordinate Medical Representative (Rep)'
              : isAr
                ? 'الموظف المستلم'
                : 'Eligible Employee'}
          </label>
          <select
            value={recipientId}
            onChange={(e) => setRecipientId(e.target.value)}
            style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-input)' }}
          >
            <option value="">{isAr ? '— اختر موظفاً —' : '— Select employee —'}</option>
            {eligibleRecipients.map((emp) => (
              <option key={emp.id} value={emp.id}>
                {emp.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '6px' }}>
            {isAr ? 'قيمة التخصيص' : 'Allocation Amount'}
          </label>
          <input
            type="number"
            step="any"
            min="0.01"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder={isAr ? `الحد الأقصى المتاح: ${available}` : `Max available: ${available}`}
            style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-input)' }}
          />
          <div style={{ fontSize: '11.5px', color: 'var(--muted-text)', marginTop: '4px' }}>
            {isAr
              ? `المتبقي غير الموزع بعد التخصيص: ${remainingAfter.toLocaleString()}`
              : `Remaining unallocated after this allocation: ${remainingAfter.toLocaleString()}`}
          </div>
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '6px' }}>
            {isAr ? 'ملاحظات (اختياري)' : 'Notes (optional)'}
          </label>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            style={{ width: '100%', padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-input)' }}
          />
        </div>

        {error && <FieldError message={error} />}
      </div>
    </StandardModal>
  )
}
