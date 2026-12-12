'use client'

import { useState, useEffect } from 'react'
import { Check, X } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { crmService, type TerritoryItem } from '@/lib/crm/crm-service'

export interface TerritoryFormDrawerProps {
  territory: TerritoryItem | null
  isOpen: boolean
  onClose: () => void
  onSaved: () => void
}

export function TerritoryFormDrawer({
  territory,
  isOpen,
  onClose,
  onSaved,
}: TerritoryFormDrawerProps) {
  const { lang } = useT()
  const isEdit = Boolean(territory)

  const [name, setName] = useState('')
  const [nameAr, setNameAr] = useState('')
  const [region, setRegion] = useState('')
  const [targetAmount, setTargetAmount] = useState<string>('100000')
  const [isSubmitting, setIsSubmitting] = useState(false)

  const [nameError, setNameError] = useState<string | null>(null)
  const [targetError, setTargetError] = useState<string | null>(null)
  const [genericError, setGenericError] = useState<string | null>(null)

  useEffect(() => {
    if (territory) {
      setName(territory.name)
      setNameAr(territory.name_ar || '')
      setRegion(territory.region || '')
      setTargetAmount(String(territory.target || '100000'))
    } else {
      setName('')
      setNameAr('')
      setRegion('')
      setTargetAmount('100000')
    }
    setNameError(null)
    setTargetError(null)
    setGenericError(null)
  }, [territory, isOpen])

  if (!isOpen) return null

  const handleSave = async () => {
    setNameError(null)
    setTargetError(null)
    setGenericError(null)

    const cleanName = name.trim()
    if (!cleanName) {
      setNameError(lang === 'ar' ? 'اسم المنطقة مطلوب' : 'Territory name is required')
      return
    }

    const numTarget = Number(targetAmount.replace(/,/g, ''))
    if (isNaN(numTarget) || numTarget < 0) {
      setTargetError(lang === 'ar' ? 'الهدف المالي غير صحيح' : 'Target amount must be a positive number')
      return
    }

    setIsSubmitting(true)
    try {
      if (isEdit && territory) {
        await crmService.updateTerritory(territory.id, {
          name: cleanName,
          name_ar: nameAr.trim() || undefined,
          region: region.trim() || undefined,
          target: numTarget,
        })
      } else {
        await crmService.createTerritory({
          name: cleanName,
          name_ar: nameAr.trim() || undefined,
          region: region.trim() || undefined,
          target: numTarget,
        })
      }
      onClose()
      onSaved()
    } catch (err: any) {
      setGenericError(err?.message || (lang === 'ar' ? 'فشل حفظ المنطقة' : 'Failed to save territory'))
    } finally {
      setIsSubmitting(false)
    }
  }

  const title = isEdit
    ? (lang === 'ar' ? 'تعديل المنطقة' : 'Edit Territory')
    : (lang === 'ar' ? 'إضافة منطقة جديدة' : 'Add New Territory')

  const kicker = lang === 'ar' ? 'إدارة المناطق وتعيينات المبيعات' : 'Territory & Sales Assignments'

  return (
    <StandardModal
      isOpen={isOpen}
      title={title}
      kicker={kicker}
      onClose={onClose}
      size="md"
      closeDisabled={isSubmitting}
      error={genericError}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={isSubmitting}>
            <X size={14} style={{ marginInlineEnd: '4px' }} />
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="button" onClick={handleSave} disabled={isSubmitting}>
            <Check size={14} style={{ marginInlineEnd: '4px' }} />
            {isSubmitting
              ? (lang === 'ar' ? 'جاري الحفظ...' : 'Saving...')
              : (lang === 'ar' ? 'حفظ المنطقة' : 'Save Territory')}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>

        {/* Territory Name (EN) */}
        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
            {lang === 'ar' ? 'اسم المنطقة (بالإنجليزية) *' : 'Territory Name (EN) *'}
          </label>
          <input
            type="text"
            className="input"
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              setNameError(null)
            }}
            placeholder={lang === 'ar' ? 'مثال: North region أو Alexandria' : 'e.g. North region or Alexandria'}
          />
          {nameError && <FieldError message={nameError} />}
        </div>

        {/* Territory Name (AR) */}
        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
            {lang === 'ar' ? 'اسم المنطقة (بالعربية)' : 'Territory Name (AR)'}
          </label>
          <input
            type="text"
            className="input"
            value={nameAr}
            onChange={(e) => setNameAr(e.target.value)}
            placeholder={lang === 'ar' ? 'مثال: المنطقة الشمالية أو الإسكندرية' : 'e.g. المنطقة الشمالية'}
            dir="rtl"
          />
        </div>

        {/* Region / Governorate */}
        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
            {lang === 'ar' ? 'المحافظة / الإقليم التابع' : 'Governorate / Region'}
          </label>
          <input
            type="text"
            className="input"
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            placeholder={lang === 'ar' ? 'مثال: الدلتا، القاهرة، الإسكندرية' : 'e.g. Delta, Cairo, Alexandria'}
          />
        </div>

        {/* Target Amount */}
        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
            {lang === 'ar' ? 'المستهدف الشهري (جنيه مصري) *' : 'Monthly Sales Target (EGP) *'}
          </label>
          <input
            type="text"
            className="input"
            value={targetAmount}
            onChange={(e) => {
              setTargetAmount(e.target.value)
              setTargetError(null)
            }}
            placeholder="100000"
          />
          {targetError && <FieldError message={targetError} />}
        </div>
      </div>
    </StandardModal>
  )
}
