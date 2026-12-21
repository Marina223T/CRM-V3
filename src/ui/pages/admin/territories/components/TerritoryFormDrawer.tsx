'use client'

import { useState, useEffect, useMemo } from 'react'
import { Check, X, UserPlus, Trash2, AlertTriangle, MapPin, Shield } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { crmService, type TerritoryItem, type TerritoryLevel } from '@/lib/crm/crm-service'
import type { User } from '@/lib/auth/types'

export interface TerritoryFormDrawerProps {
  territory: TerritoryItem | null
  allTerritories: TerritoryItem[]
  managers: User[]
  reps: User[]
  defaultParentId?: string | null
  defaultLevel?: TerritoryLevel
  isOpen: boolean
  onClose: () => void
  onSaved: () => void
}

const VALID_PARENT_LEVELS: Record<TerritoryLevel, (TerritoryLevel | null)[]> = {
  country: [null],
  governorate: [null, 'country'],
  city: ['governorate'],
  district: ['city', 'district'],
  area: ['city', 'district', 'area'],
}

const sectionStyle: React.CSSProperties = {
  padding: '16px',
  borderRadius: '14px',
  background: 'var(--input-bg, #f8fafc)',
  border: '1px solid var(--border-subtle, #e2e8f0)',
  display: 'flex',
  flexDirection: 'column',
  gap: '12px',
}

const sectionHeaderStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: '7px',
  fontSize: '11.5px',
  fontWeight: 700,
  letterSpacing: '0.05em',
  textTransform: 'uppercase',
  color: 'var(--muted-text, #64748b)',
  margin: 0,
}

const labelStyle: React.CSSProperties = {
  display: 'block',
  fontSize: '12.5px',
  fontWeight: 600,
  color: 'var(--heading-text, #0f172a)',
  marginBottom: '6px',
}

const grid2ColStyle: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
  gap: '12px',
}

export function TerritoryFormDrawer({
  territory,
  allTerritories,
  managers,
  reps,
  defaultParentId = null,
  defaultLevel = 'governorate',
  isOpen,
  onClose,
  onSaved,
}: TerritoryFormDrawerProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const isEdit = Boolean(territory)

  const [name, setName] = useState('')
  const [nameAr, setNameAr] = useState('')
  const [level, setLevel] = useState<TerritoryLevel>('governorate')
  const [parentId, setParentId] = useState<string>('')
  const [primaryManagerId, setPrimaryManagerId] = useState<string>('')
  const [isActive, setIsActive] = useState(true)
  const [region, setRegion] = useState('')
  const [targetAmount, setTargetAmount] = useState<string>('100000')
  const [isSubmitting, setIsSubmitting] = useState(false)

  // Rep assignment state (in edit mode)
  const [selectedRepId, setSelectedRepId] = useState('')
  const [assigningRep, setAssigningRep] = useState(false)
  const [conflictPrompt, setConflictPrompt] = useState<{ userId: string; message: string } | null>(null)

  const [nameError, setNameError] = useState<string | null>(null)
  const [targetError, setTargetError] = useState<string | null>(null)
  const [genericError, setGenericError] = useState<string | null>(null)

  useEffect(() => {
    if (territory) {
      setName(territory.name)
      setNameAr(territory.name_ar || '')
      setLevel((territory.level as TerritoryLevel) || 'city')
      setParentId(territory.parent_id || '')
      setPrimaryManagerId(territory.primary_manager_id || '')
      setIsActive(territory.is_active)
      setRegion(territory.region || '')
      setTargetAmount(String(territory.target || '0'))
    } else {
      setName('')
      setNameAr('')
      setLevel(defaultLevel)
      setParentId(defaultParentId || '')
      setPrimaryManagerId('')
      setIsActive(true)
      setRegion('')
      setTargetAmount('100000')
    }
    setSelectedRepId('')
    setConflictPrompt(null)
    setNameError(null)
    setTargetError(null)
    setGenericError(null)
  }, [territory, defaultLevel, defaultParentId, isOpen])

  const validParents = useMemo(() => {
    const allowed = VALID_PARENT_LEVELS[level]
    return allTerritories.filter(
      (t) => t.id !== territory?.id && allowed.includes(t.level as TerritoryLevel)
    )
  }, [allTerritories, level, territory?.id])

  if (!isOpen) return null

  const handleSave = async () => {
    setNameError(null)
    setTargetError(null)
    setGenericError(null)

    const cleanName = name.trim()
    if (!cleanName) {
      setNameError(isAr ? 'اسم الموقع الجغرافي مطلوب' : 'Location name is required')
      return
    }

    const numTarget = Number(targetAmount.replace(/,/g, ''))
    if (isNaN(numTarget) || numTarget < 0) {
      setTargetError(isAr ? 'الهدف المالي غير صحيح' : 'Target amount must be non-negative')
      return
    }

    setIsSubmitting(true)
    try {
      if (isEdit && territory) {
        await crmService.updateTerritory(territory.id, {
          name: cleanName,
          name_ar: nameAr.trim() || undefined,
          level,
          parent_id: parentId || undefined,
          clear_parent: !parentId && Boolean(territory.parent_id),
          primary_manager_id: primaryManagerId || undefined,
          clear_primary_manager: !primaryManagerId && Boolean(territory.primary_manager_id),
          is_active: isActive,
          region: region.trim() || undefined,
          target: numTarget,
        })
      } else {
        await crmService.createTerritory({
          name: cleanName,
          name_ar: nameAr.trim() || undefined,
          level,
          parent_id: parentId || null,
          primary_manager_id: primaryManagerId || null,
          region: region.trim() || undefined,
          target: numTarget,
        })
      }
      onClose()
      onSaved()
    } catch (err: unknown) {
      setGenericError(err instanceof Error ? err.message : isAr ? 'فشل حفظ الموقع' : 'Failed to save territory')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleAssignRep = async (confirmConflict = false) => {
    if (!territory || !selectedRepId) return
    setAssigningRep(true)
    setGenericError(null)
    try {
      await crmService.assignUserToTerritory(territory.id, {
        user_id: selectedRepId,
        role_in_territory: 'assigned_rep',
        confirm_hierarchy_conflict: confirmConflict,
      })
      setSelectedRepId('')
      setConflictPrompt(null)
      onSaved()
    } catch (err: unknown) {
      const e = err as Error & { status?: number }
      if (e.status === 409 && !confirmConflict) {
        setConflictPrompt({ userId: selectedRepId, message: e.message })
      } else {
        setGenericError(e.message || (isAr ? 'فشل تعيين المندوب' : 'Failed to assign Rep'))
      }
    } finally {
      setAssigningRep(false)
    }
  }

  const handleUnassignRep = async (userId: string) => {
    if (!territory) return
    setAssigningRep(true)
    setGenericError(null)
    try {
      await crmService.unassignUserFromTerritory(territory.id, userId)
      onSaved()
    } catch (err: unknown) {
      setGenericError(err instanceof Error ? err.message : isAr ? 'فشل إزالة المندوب' : 'Failed to remove Rep')
    } finally {
      setAssigningRep(false)
    }
  }

  const title = isEdit
    ? isAr ? `تعديل الموقع: ${territory?.name}` : `Edit Location: ${territory?.name}`
    : isAr ? 'إضافة موقع جغرافي جديد' : 'Add Geographic Location'

  const assignedUsers = territory?.assigned_users ?? []
  const availableReps = reps.filter((r) => !assignedUsers.some((au) => au.id === r.id))

  return (
    <StandardModal
      isOpen={isOpen}
      title={title}
      kicker={isAr ? 'التسلسل الجغرافي والمسؤولية الإدارية' : 'GEOGRAPHIC HIERARCHY & OWNERSHIP'}
      onClose={onClose}
      size="md"
      closeDisabled={isSubmitting || assigningRep}
      error={genericError}
      footer={
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', width: '100%', flexWrap: 'wrap' }}>
          <Button variant="secondary" type="button" onClick={onClose} disabled={isSubmitting || assigningRep}>
            <X size={14} style={{ marginInlineEnd: '4px' }} />
            {isAr ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="button" onClick={handleSave} disabled={isSubmitting || assigningRep} loading={isSubmitting}>
            <Check size={14} style={{ marginInlineEnd: '4px' }} />
            {isSubmitting ? (isAr ? 'جاري الحفظ...' : 'Saving...') : isAr ? 'حفظ الموقع' : 'Save Location'}
          </Button>
        </div>
      }
    >
      <style>{`
        .geo-form-field {
          width: 100%;
          height: 40px;
          padding: 0 12px;
          border-radius: 10px;
          border: 1px solid var(--border-input, #cbd5e1);
          background: var(--card-bg, #ffffff);
          color: var(--heading-text, #0f172a);
          font-size: 13.5px;
          box-sizing: border-box;
          transition: border-color 0.15s ease, box-shadow 0.15s ease;
        }
        .geo-form-field::placeholder {
          color: var(--muted-text, #94a3b8);
          opacity: 0.85;
        }
        .geo-form-field:hover:not(:disabled) {
          border-color: #94a3b8;
        }
        .geo-form-field:focus {
          outline: none;
          border-color: var(--ocean, #0284c7);
          box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.14);
        }
        .geo-form-field:disabled {
          opacity: 0.6;
          cursor: not-allowed;
          background: var(--surface-raised, #f1f5f9);
        }
        select.geo-form-field {
          padding-inline-end: 30px;
          cursor: pointer;
        }
      `}</style>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text, #64748b)', lineHeight: 1.45 }}>
          {isAr
            ? 'حدد الموقع الجغرافي ومسؤولية إدارته.'
            : 'Define a geographic location and its ownership.'}
        </p>

        {/* Section A — Location Details */}
        <div style={sectionStyle}>
          <p style={sectionHeaderStyle}>
            <MapPin size={13} />
            <span>{isAr ? 'أ. تفاصيل الموقع' : 'Location Details'}</span>
          </p>

          <div style={grid2ColStyle}>
            <div>
              <label style={labelStyle}>
                {isAr ? 'المستوى الجغرافي' : 'Geographic Level'}{' '}
                <span style={{ color: '#e11d48' }}>*</span>
              </label>
              <select
                className="geo-form-field"
                value={level}
                onChange={(e) => {
                  setLevel(e.target.value as TerritoryLevel)
                  setParentId('')
                }}
              >
                <option value="country">{isAr ? 'دولة (مثل مصر)' : 'Country (e.g. Egypt)'}</option>
                <option value="governorate">{isAr ? 'محافظة' : 'Governorate'}</option>
                <option value="city">{isAr ? 'مدينة' : 'City'}</option>
                <option value="district">{isAr ? 'حي / مركز' : 'District'}</option>
                <option value="area">{isAr ? 'منطقة فرعية' : 'Smaller Area'}</option>
              </select>
            </div>

            <div>
              <label style={labelStyle}>
                {isAr ? 'الموقع الأب' : 'Parent Location'}
              </label>
              <select
                className="geo-form-field"
                value={parentId}
                onChange={(e) => setParentId(e.target.value)}
                disabled={level === 'country'}
              >
                <option value="">
                  {level === 'country'
                    ? isAr ? '— مستوى أعلى (دولة) —' : '— Root (Country) —'
                    : isAr ? '— اختر الموقع الأب —' : '— Select Parent —'}
                </option>
                {validParents.map((p) => (
                  <option key={p.id} value={p.id}>
                    {isAr ? (p.name_ar || p.name) : p.name} ({p.level})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label style={labelStyle}>
                {isAr ? 'الاسم (بالإنجليزية)' : 'Name (EN)'}{' '}
                <span style={{ color: '#e11d48' }}>*</span>
              </label>
              <input
                type="text"
                className="geo-form-field"
                value={name}
                onChange={(e) => {
                  setName(e.target.value)
                  setNameError(null)
                }}
                placeholder="e.g. Gharbia, Tanta, El Mahalla El Kubra"
              />
              {nameError && <FieldError message={nameError} />}
            </div>

            <div>
              <label style={labelStyle}>
                {isAr ? 'الاسم (بالعربية)' : 'Name (AR)'}
              </label>
              <input
                type="text"
                className="geo-form-field"
                value={nameAr}
                onChange={(e) => setNameAr(e.target.value)}
                placeholder="مثال: الغربية، طنطا"
                dir="rtl"
              />
            </div>
          </div>
        </div>

        {/* Section B — Ownership & Target */}
        <div style={sectionStyle}>
          <p style={sectionHeaderStyle}>
            <Shield size={13} />
            <span>{isAr ? 'ب. المسؤولية والمستهدف' : 'Ownership & Target'}</span>
          </p>

          <div style={grid2ColStyle}>
            <div>
              <label style={labelStyle}>
                {isAr ? 'المدير المسؤول (BUM / FLM)' : 'Primary Manager (BUM / FLM)'}
              </label>
              <select
                className="geo-form-field"
                value={primaryManagerId}
                onChange={(e) => setPrimaryManagerId(e.target.value)}
              >
                <option value="">
                  {territory?.is_inherited_manager && territory.inherited_from_name
                    ? isAr
                      ? `موروث من ${territory.inherited_from_name} (${territory.effective_manager_name})`
                      : `Inherited from ${territory.inherited_from_name} (${territory.effective_manager_name})`
                    : isAr
                    ? '— غير معين —'
                    : '— Unassigned —'}
                </option>
                {managers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.role === 'business_unit_manager' ? 'BUM' : 'FLM'})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label style={labelStyle}>
                {isAr ? 'المستهدف الشهري (EGP)' : 'Monthly Target (EGP)'}
              </label>
              <input
                type="text"
                className="geo-form-field"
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

          {isEdit && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)', cursor: 'pointer' }}>
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
              {isAr ? 'الموقع نشط' : 'Location Active'}
            </label>
          )}
        </div>

        {/* Assigned Reps Section (Edit mode) */}
        {isEdit && territory && (
          <div style={sectionStyle}>
            <p style={sectionHeaderStyle}>
              <span>{isAr ? 'المناديب المعينون في هذا الموقع' : 'Assigned Representatives'}</span>
            </p>

            {assignedUsers.length === 0 ? (
              <div style={{ fontSize: '12.5px', color: 'var(--muted-text)' }}>
                {isAr ? 'لا يوجد مناديب معينون في هذا الموقع بعد.' : 'No representatives assigned to this location yet.'}
              </div>
            ) : (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                {assignedUsers.map((au) => (
                  <span
                    key={au.id}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                      padding: '4px 10px',
                      borderRadius: '999px',
                      background: 'var(--card-bg, #ffffff)',
                      border: '1px solid var(--border-subtle, #e2e8f0)',
                      fontSize: '12px',
                      fontWeight: 600,
                    }}
                  >
                    {au.full_name}
                    <button
                      type="button"
                      onClick={() => handleUnassignRep(au.id)}
                      disabled={assigningRep}
                      style={{ border: 'none', background: 'transparent', cursor: 'pointer', color: '#e11d48', padding: 0, display: 'inline-flex' }}
                      title={isAr ? 'إزالة' : 'Remove'}
                    >
                      <Trash2 size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                className="geo-form-field"
                value={selectedRepId}
                onChange={(e) => {
                  setSelectedRepId(e.target.value)
                  setConflictPrompt(null)
                }}
                style={{ flex: '1 1 200px' }}
              >
                <option value="">{isAr ? '— اختر مندوباً للتعيين —' : '— Select Rep to assign —'}</option>
                {availableReps.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
              <Button
                type="button"
                variant="secondary"
                disabled={!selectedRepId || assigningRep}
                onClick={() => handleAssignRep(false)}
              >
                <UserPlus size={14} style={{ marginInlineEnd: '4px' }} />
                {isAr ? 'تعيين' : 'Assign'}
              </Button>
            </div>

            {conflictPrompt && (
              <div style={{ padding: '10px 12px', borderRadius: '10px', background: 'rgba(245,158,11,0.1)', border: '1px solid rgba(245,158,11,0.35)', fontSize: '12.5px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <div style={{ display: 'flex', alignItems: 'flex-start', gap: '8px', color: '#b45309', fontWeight: 600 }}>
                  <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: '2px' }} />
                  <span>{conflictPrompt.message}</span>
                </div>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  <Button type="button" variant="primary" disabled={assigningRep} onClick={() => handleAssignRep(true)} style={{ fontSize: '12px', padding: '4px 10px' }}>
                    {isAr ? 'تأكيد التعيين دون تغيير المدير المباشر' : 'Confirm Assignment (Keep Reporting Manager)'}
                  </Button>
                  <Button type="button" variant="secondary" onClick={() => setConflictPrompt(null)} style={{ fontSize: '12px', padding: '4px 10px' }}>
                    {isAr ? 'إلغاء' : 'Cancel'}
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </StandardModal>
  )
}
