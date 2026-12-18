import { useState, useEffect, useMemo } from 'react'
import { Check, Trash2, Search, Lock, UserCheck, AlertCircle } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { CreatableRegionCombobox } from '@/ui/design-system/components/CreatableRegionCombobox'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { fetchEligibleUsers, isValidUuid, type EligibleUserOption } from '@/lib/crm/eligible-users'
import type { Customer } from '@/types/domain'
import { crmService } from '@/lib/crm/crm-service'
import { useT } from '@/lib/i18n'
import { CLIENT_REGION_AR } from '../mock-data'
import { EGYPT_REGIONS } from '@/data/regions'

export interface EditCustomerDrawerProps {
  customer: Customer | null
  isOpen: boolean
  onClose: () => void
  onSave?: (updated: Customer, previous: Customer) => void
  onDelete?: (customer: Customer) => void
  role?: import('@/lib/auth/types').UserRole | string
  currentUserName?: string
}

export function EditCustomerDrawer(props: EditCustomerDrawerProps) {
  // Hooks-free guard: the form's hooks below assume an open drawer with a
  // selected customer. Mounting the form only then keeps hook order stable on
  // every render (the previous early-return-before-useState violated the
  // Rules of Hooks). Keying by customer resets form state when the record
  // changes, matching the previous unmount-on-close behaviour.
  if (!props.isOpen || !props.customer) return null
  return <EditCustomerDrawerInner {...props} customer={props.customer} key={props.customer.id ?? props.customer.name} />
}

function EditCustomerDrawerInner({
  customer,
  onClose,
  onSave,
  onDelete,
  role = 'admin',
  currentUserName = 'Alex Morgan',
}: EditCustomerDrawerProps & { customer: Customer }) {
  // Role permissions
  const isRep = role === 'rep'
  const isOwnCustomer = !isRep || (
    (customer.repName && customer.repName.toLowerCase() === currentUserName.toLowerCase()) ||
    (customer.rep_id && currentUserName && customer.rep_id.toLowerCase().includes(currentUserName.toLowerCase().split(' ')[0]))
  )

  // Form states
  const [name, setName] = useState(customer.name || '')
  const [nameAr, setNameAr] = useState(customer.name_ar || '')
  const [clientCategory, setClientCategory] = useState<'hcp' | 'hco'>(
    customer.clientCategory || (customer.type === 'pharmacy' ? 'hco' : 'hcp')
  )
  const [hcpType, setHcpType] = useState<'doctor' | 'pharmacist' | 'other'>(
    customer.hcpType || (customer.type === 'pharmacy' ? 'pharmacist' : 'doctor')
  )
  const [hcoType, setHcoType] = useState<'hospital' | 'clinic' | 'medical_center' | 'pharmacy' | 'other'>(
    customer.hcoType || (customer.type === 'pharmacy' ? 'pharmacy' : 'clinic')
  )
  const [relationshipStatus, setRelationshipStatus] = useState(
    customer.relationshipStatus || 'Regular'
  )
  const [statusVal, setStatusVal] = useState(customer.status || 'Active')
  const initialCategory = customer.clientCategory || (customer.type === 'pharmacy' ? 'hco' : 'hcp')
  const [specialty, setSpecialty] = useState(initialCategory === 'hco' ? '' : (customer.specialty || 'General Medicine'))
  const [classification, setClassification] = useState(
    customer.classification?.startsWith('Class') ? customer.classification : `Class ${customer.classification || 'A'}`
  )
  const [region, setRegion] = useState(customer.region || 'North region')
  const [phone, setPhone] = useState(customer.phone || '01012345678')
  const [address, setAddress] = useState(customer.address || 'Cairo, Egypt')
  const [assignedRepName, setAssignedRepName] = useState(customer.repName || '')
  const [assignedRepId, setAssignedRepId] = useState(customer.rep_id || '')
  const [notes, setNotes] = useState(customer.notes || '')
  const [active, setActive] = useState(customer.active !== false && customer.status !== 'Inactive')

  // Rep search dropdown state
  const [eligibleReps, setEligibleReps] = useState<EligibleUserOption[]>([])
  const [repsLoading, setRepsLoading] = useState(false)
  const [repsError, setRepsError] = useState<string | null>(null)
  const [repSearch, setRepSearch] = useState('')
  const [isRepDropdownOpen, setIsRepDropdownOpen] = useState(false)

  useEffect(() => {
    if (isRep) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setRepsLoading(true)
      setRepsError(null)
      try {
        const users = await fetchEligibleUsers(role)
        if (!cancelled) setEligibleReps(users)
      } catch (err: any) {
        if (!cancelled) setRepsError(err?.message || 'Failed to load representatives.')
      } finally {
        if (!cancelled) setRepsLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isRep, role])

  // Validation
  const [errors, setErrors] = useState<{ name?: string; phone?: string }>({})

  // Track dirty changes
  const isDirty = useMemo(() => {
    return (
      name !== (customer.name || '') ||
      nameAr !== (customer.name_ar || '') ||
      specialty !== (customer.specialty || '') ||
      (clientCategory === 'hcp' && classification !== (customer.classification || '')) ||
      region !== (customer.region || '') ||
      phone !== (customer.phone || '01012345678') ||
      address !== (customer.address || 'Cairo, Egypt') ||
      assignedRepName !== (customer.repName || '') ||
      notes !== (customer.notes || '') ||
      active !== (customer.active !== false && customer.status !== 'Inactive')
    )
  }, [customer, clientCategory, name, nameAr, specialty, classification, region, phone, address, assignedRepName, notes, active])

  const filteredReps = useMemo(() => {
    if (!repSearch.trim()) return eligibleReps
    const q = repSearch.toLowerCase()
    return eligibleReps.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        r.roleLabel.toLowerCase().includes(q) ||
        (r.region || '').toLowerCase().includes(q) ||
        (r.businessUnit || '').toLowerCase().includes(q)
    )
  }, [repSearch, eligibleReps])

  const { t, lang } = useT()

  const handleClose = () => {
    if (isDirty) {
      const confirmDiscard = window.confirm(
        t('clients.edit.discardChanges')
      )
      if (!confirmDiscard) return
    }
    onClose()
  }

  const validate = () => {
    const nextErrors: { name?: string; phone?: string } = {}
    if (!name.trim()) {
      nextErrors.name = t('clients.edit.nameRequired')
    }

    const cleanPhone = phone.replace(/[^0-9]/g, '')
    if (phone.trim() && cleanPhone.length < 8) {
      nextErrors.phone = t('clients.edit.phoneInvalid')
    }

    setErrors(nextErrors)
    return Object.keys(nextErrors).length === 0
  }

  const handleSave = async () => {
    if (!validate()) return

    const previous = { ...customer }
    const updated: Customer = {
      ...customer,
      name: name.trim(),
      name_ar: nameAr.trim() || undefined,
      clientCategory,
      hcpType: clientCategory === 'hcp' ? hcpType : undefined,
      hcoType: clientCategory === 'hco' ? hcoType : undefined,
      relationshipStatus: clientCategory === 'hcp' ? relationshipStatus : undefined,
      status: statusVal,
      specialty: clientCategory === 'hcp' ? specialty : '',
      classification: clientCategory === 'hcp' ? classification : undefined,
      region,
      phone: phone.trim(),
      address: address.trim(),
      repName: assignedRepName,
      rep_id: assignedRepId,
      notes: notes.trim(),
      active: statusVal !== 'Inactive',
      meta: clientCategory === 'hcp' ? `${specialty} · ${region} · ${classification}` : `${hcoType} · ${region}`,
    }

    const isHco = customer.clientCategory === 'hco' || customer.type === 'pharmacy'

    if (customer.id) {
      try {
        if (isHco) {
          await crmService.updateHco(customer.id, {
            name: name.trim(),
            name_ar: nameAr.trim() || undefined,
            hco_type: hcoType,
            region,
            phone: phone.trim() || undefined,
            address: address.trim() || undefined,
            assigned_rep_id: !isRep && isValidUuid(assignedRepId) ? assignedRepId : undefined,
            notes: notes.trim() || undefined,
            is_active: statusVal !== 'Inactive',
          })
        } else {
          await crmService.updateHcp(customer.id, {
            full_name: name.trim(),
            full_name_ar: nameAr.trim() || undefined,
            classification,
            region,
            phone: phone.trim() || undefined,
            address: address.trim() || undefined,
            assigned_rep_id: !isRep && isValidUuid(assignedRepId) ? assignedRepId : undefined,
            relationship_status: relationshipStatus as any,
            notes: notes.trim() || undefined,
            is_active: statusVal !== 'Inactive',
          })
        }
      } catch (err) {
        showErrorToast(err, lang === 'ar' ? 'فشل حفظ بيانات العميل' : 'Failed to save customer')
        return
      }
    }

    emitDataChanged('clients', 'dashboard')
    onSave?.(updated, previous)
    onClose()
  }

  const handleDelete = async () => {
    if (!customer.id) return
    const confirmed = window.confirm(
      t('clients.edit.confirmDelete', { name: customer.name })
    )
    if (!confirmed) return

    const isHco = customer.clientCategory === 'hco' || customer.type === 'pharmacy'
    try {
      if (isHco) {
        await crmService.archiveHco(customer.id)
      } else {
        await crmService.archiveHcp(customer.id)
      }
    } catch (err) {
      console.warn('Backend archive sync error:', err)
    }

    onDelete?.(customer)
    onClose()
  }

  return (
    <StandardModal
      isOpen
      isDirty={isDirty}
      onClose={handleClose}
      kicker={(customer.clientCategory === 'hco' || customer.type === 'pharmacy') ? t('clients.edit.editPharmacy') : t('clients.edit.editDoctor')}
      title={customer.name}
      size="md"
      footer={
        <>
          <Button variant="secondary" type="button" onClick={handleClose}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="primary"
            type="button"
            onClick={handleSave}
            disabled={!isOwnCustomer}
          >
            <Check size={16} data-icon="inline-start" />
            {t('clients.edit.saveChanges')}
          </Button>
        </>
      }
    >
      <div>
          {!isOwnCustomer && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '12px 16px',
                margin: '16px 0',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.1)',
                color: 'var(--rose-text, #ef4444)',
                fontSize: '13px',
              }}
            >
              <AlertCircle size={18} />
              <span>{t('clients.edit.cannotEdit')}</span>
            </div>
          )}

          <div className="form-grid" style={{ marginTop: '16px' }}>
            {/* Name */}
            <label className="full">
              {t('clients.edit.fullName')}
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t('clients.edit.fullNamePlaceholder')}
                disabled={!isOwnCustomer}
                style={errors.name ? { borderColor: 'var(--rose-text, #ef4444)' } : undefined}
              />
              {errors.name && (
                <span style={{ fontSize: '12px', color: 'var(--rose-text, #ef4444)', marginTop: '4px' }}>
                  {errors.name}
                </span>
              )}
            </label>

            {/* Arabic Name */}
            <label className="full">
              {t('clients.edit.nameArabic')}
              <input
                value={nameAr}
                onChange={(e) => setNameAr(e.target.value)}
                placeholder={t('clients.edit.nameArabicPlaceholder')}
                dir="rtl"
                disabled={!isOwnCustomer}
              />
            </label>

            {/* Client Category: HCP vs HCO */}
            <label>
              {lang === 'ar' ? 'فئة العميل' : 'Client Category'}
              <select
                value={clientCategory}
                onChange={(e) => {
                  const next = e.target.value as 'hcp' | 'hco'
                  setClientCategory(next)
                  if (next === 'hco') {
                    setSpecialty('')
                  } else if (!specialty) {
                    setSpecialty('General Medicine')
                  }
                }}
                disabled={!isOwnCustomer}
              >
                <option value="hcp">{lang === 'ar' ? 'مهني صحي (HCP)' : 'Healthcare Professional (HCP)'}</option>
                <option value="hco">{lang === 'ar' ? 'مؤسسة صحية (HCO)' : 'Healthcare Organization (HCO)'}</option>
              </select>
            </label>

            {/* Sub-type depending on HCP or HCO */}
            {clientCategory === 'hcp' ? (
              <label>
                {lang === 'ar' ? 'نوع المهني' : 'HCP Professional Type'}
                <select
                  value={hcpType}
                  onChange={(e) => setHcpType(e.target.value as 'doctor' | 'pharmacist' | 'other')}
                  disabled={!isOwnCustomer}
                >
                  <option value="doctor">{lang === 'ar' ? 'طبيب' : 'Doctor'}</option>
                  <option value="pharmacist">{lang === 'ar' ? 'صيدلي' : 'Pharmacist'}</option>
                  <option value="other">{lang === 'ar' ? 'أخصائي رعاية صحية آخر' : 'Other Healthcare Professional'}</option>
                </select>
              </label>
            ) : (
              <label>
                {lang === 'ar' ? 'نوع المؤسسة' : 'HCO Organization Type'}
                <select
                  value={hcoType}
                  onChange={(e) => setHcoType(e.target.value as 'hospital' | 'clinic' | 'medical_center' | 'pharmacy' | 'other')}
                  disabled={!isOwnCustomer}
                >
                  <option value="hospital">{lang === 'ar' ? 'مستشفى' : 'Hospital'}</option>
                  <option value="clinic">{lang === 'ar' ? 'عيادة' : 'Clinic'}</option>
                  <option value="medical_center">{lang === 'ar' ? 'مركز طبي' : 'Medical Center'}</option>
                  <option value="pharmacy">{lang === 'ar' ? 'صيدلية' : 'Pharmacy'}</option>
                  <option value="other">{lang === 'ar' ? 'مؤسسة أخرى' : 'Other Institution'}</option>
                </select>
              </label>
            )}

            {/* Relationship Status for HCPs */}
            {clientCategory === 'hcp' && (
              <label>
                {lang === 'ar' ? 'حالة العلاقة' : 'Relationship Status'}
                <select
                  value={relationshipStatus}
                  onChange={(e) => setRelationshipStatus(e.target.value)}
                  disabled={!isOwnCustomer}
                >
                  <option value="Key Opinion Leader">{lang === 'ar' ? 'قائد رأي رئيسي (KOL)' : 'Key Opinion Leader (KOL)'}</option>
                  <option value="Regular">{lang === 'ar' ? 'عميل منتظم' : 'Regular'}</option>
                  <option value="Advocate">{lang === 'ar' ? 'مناصر وداعم' : 'Advocate'}</option>
                  <option value="Prospect">{lang === 'ar' ? 'عميل محتمل' : 'Prospect'}</option>
                </select>
              </label>
            )}

            {/* Account Status */}
            <label>
              {lang === 'ar' ? 'حالة الحساب' : 'Account Status'}
              <select
                value={statusVal}
                onChange={(e) => setStatusVal(e.target.value)}
                disabled={!isOwnCustomer}
              >
                <option value="Active">{lang === 'ar' ? 'نشط (Active)' : 'Active'}</option>
                <option value="Inactive">{lang === 'ar' ? 'غير نشط (Inactive)' : 'Inactive'}</option>
                <option value="Pending">{lang === 'ar' ? 'قيد الانتظار (Pending)' : 'Pending'}</option>
                <option value="Overdue">{lang === 'ar' ? 'متأخر للزيارة (Overdue)' : 'Overdue'}</option>
              </select>
            </label>

            {/* Specialty (HCPs only) */}
            {clientCategory === 'hcp' && (
              <label>
                {t('clients.edit.specialty')}
                <select
                  value={specialty || 'General Medicine'}
                  onChange={(e) => setSpecialty(e.target.value)}
                  disabled={!isOwnCustomer}
                >
                  <option value="Cardiology">Cardiology</option>
                  <option value="Pediatrics">Pediatrics</option>
                  <option value="General Medicine">General Medicine</option>
                  <option value="Pharmacy">Pharmacy</option>
                  <option value="Dermatology">Dermatology</option>
                  <option value="Orthopedics">Orthopedics</option>
                  <option value="Neurology">Neurology</option>
                </select>
              </label>
            )}

            {/* Classification (HCPs only) */}
            {clientCategory === 'hcp' && (
              <label>
                {t('clients.edit.class')}
                <select
                  value={classification}
                  onChange={(e) => setClassification(e.target.value)}
                  disabled={!isOwnCustomer}
                >
                  <option value="Class A">{t('clients.edit.classAHigh')}</option>
                  <option value="Class B">{t('clients.edit.classBMedium')}</option>
                  <option value="Class C">{t('clients.edit.classCStandard')}</option>
                </select>
              </label>
            )}

            {/* Region */}
            <label>
              {t('clients.edit.region')}
              <CreatableRegionCombobox
                value={region}
                onChange={setRegion}
                disabled={!isOwnCustomer}
                testId="customer-region-combobox"
              />
            </label>

            {/* Phone */}
            <label>
              {t('clients.edit.phone')}
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="01012345678"
                disabled={!isOwnCustomer}
                style={errors.phone ? { borderColor: 'var(--rose-text, #ef4444)' } : undefined}
              />
              {errors.phone && (
                <span style={{ fontSize: '12px', color: 'var(--rose-text, #ef4444)', marginTop: '4px' }}>
                  {errors.phone}
                </span>
              )}
            </label>

            {/* Address */}
            <label className="full">
              {t('clients.edit.address')}
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder={t('clients.edit.addressPlaceholder')}
                disabled={!isOwnCustomer}
              />
            </label>

            {/* Assigned Rep Section */}
            <div className="full" style={{ position: 'relative' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span style={{ fontSize: '13px', fontWeight: 600 }}>{t('clients.edit.assignedRep')}</span>
                {isRep ? (
                  <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <Lock size={12} /> {t('clients.edit.repLocked')}
                  </span>
                ) : (
                  <Button
                    variant="text"
                    type="button"
                    style={{ fontSize: '12px', padding: 0, height: 'auto', color: 'var(--ocean)' }}
                    onClick={() => setIsRepDropdownOpen(!isRepDropdownOpen)}
                  >
                    {t('clients.edit.reassignRep')}
                  </Button>
                )}
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '10px 14px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised, rgba(0,0,0,0.02))',
                }}
              >
                <UserCheck size={18} style={{ color: 'var(--ocean)' }} />
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: '14px' }}>{assignedRepName || (lang === 'ar' ? 'غير معين' : 'Unassigned')}</div>
                  <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                    {assignedRepId ? t('clients.edit.idLabel', { id: assignedRepId }) : (lang === 'ar' ? 'لم يتم اختيار ممثل' : 'No representative selected')}
                  </div>
                </div>
              </div>

              {/* Rep Dropdown (Admin only) */}
              {!isRep && isRepDropdownOpen && (
                <div
                  style={{
                    position: 'absolute',
                    top: '100%',
                    left: 0,
                    right: 0,
                    zIndex: 50,
                    marginTop: '6px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface, #ffffff)',
                    boxShadow: '0 8px 24px rgba(0,0,0,0.15)',
                    padding: '8px',
                  }}
                >
                  <div style={{ position: 'relative', marginBottom: '8px' }}>
                    <Search
                      size={14}
                      style={{ position: 'absolute', insetInlineStart: '10px', top: '10px', color: 'var(--muted-text)' }}
                    />
                    <input
                      value={repSearch}
                      onChange={(e) => setRepSearch(e.target.value)}
                      placeholder={t('clients.edit.searchReps')}
                      style={{ width: '100%', paddingInlineStart: '32px', height: '34px', fontSize: '13px' }}
                      autoFocus
                    />
                  </div>
                  <div style={{ maxHeight: '180px', overflowY: 'auto' }}>
                    {repsLoading ? (
                      <div style={{ padding: '10px', fontSize: '12px', color: 'var(--muted-text)', textAlign: 'center' }}>
                        Loading representatives...
                      </div>
                    ) : repsError ? (
                      <div style={{ padding: '10px', fontSize: '12px', color: '#dc2626', textAlign: 'center' }}>
                        {repsError}
                      </div>
                    ) : filteredReps.length === 0 ? (
                      <div style={{ padding: '10px', fontSize: '12px', color: 'var(--muted-text)', textAlign: 'center' }}>
                        No eligible representatives found
                      </div>
                    ) : (
                      filteredReps.map((rep) => (
                        <div
                          key={rep.id}
                          onClick={() => {
                            setAssignedRepName(rep.name)
                            setAssignedRepId(rep.id)
                            setIsRepDropdownOpen(false)
                          }}
                          style={{
                            padding: '8px 12px',
                            borderRadius: '6px',
                            cursor: 'pointer',
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            fontSize: '13px',
                            background: assignedRepId === rep.id ? 'var(--ocean-light, rgba(2, 132, 199, 0.1))' : 'transparent',
                          }}
                        >
                          <div>
                            <strong>{rep.name}</strong>
                            <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginInlineStart: '8px' }}>
                              {rep.roleLabel}{rep.region || rep.businessUnit ? ` · ${rep.region || rep.businessUnit}` : ''}
                            </span>
                          </div>
                          {assignedRepId === rep.id && <Check size={14} style={{ color: 'var(--ocean)' }} />}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Notes */}
            <label className="full">
              {t('clients.edit.notes')}
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder={t('clients.edit.notesPlaceholder')}
                rows={3}
                disabled={!isOwnCustomer}
              />
            </label>

            {/* Active Toggle */}
            <div
              className="full"
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '12px 14px',
                borderRadius: '8px',
                background: 'var(--surface-raised, rgba(0,0,0,0.02))',
                border: '1px solid var(--border-soft)',
              }}
            >
              <div>
                <strong style={{ fontSize: '14px', display: 'block' }}>{t('clients.edit.activeStatus')}</strong>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                  {t('clients.edit.activeHelp')}
                </span>
              </div>
              <label style={{ display: 'inline-flex', alignItems: 'center', cursor: isOwnCustomer ? 'pointer' : 'default', margin: 0 }}>
                <input
                  type="checkbox"
                  checked={active}
                  onChange={(e) => setActive(e.target.checked)}
                  disabled={!isOwnCustomer}
                  style={{ width: '18px', height: '18px', accentColor: 'var(--ocean)' }}
                />
                <span style={{ marginInlineStart: '8px', fontSize: '13px', fontWeight: 600 }}>
                  {active ? t('clients.edit.active') : t('clients.edit.inactive')}
                </span>
              </label>
            </div>

            {/* Delete Customer Action */}
            <div
              className="full"
              style={{
                marginTop: '12px',
                paddingTop: '16px',
                borderTop: '1px solid var(--border-soft)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}
            >
              <div>
                <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--rose-text, #ef4444)' }}>
                  {t('clients.edit.deleteCustomer')}
                </span>
                <span style={{ display: 'block', fontSize: '12px', color: 'var(--muted-text)' }}>
                  {t('clients.edit.deleteHelp')}
                </span>
              </div>
              <Button
                variant="secondary"
                type="button"
                onClick={handleDelete}
                disabled={!isOwnCustomer}
                style={{
                  color: 'var(--rose-text, #ef4444)',
                  borderColor: 'var(--rose-text, #ef4444)',
                  padding: '6px 14px',
                  fontSize: '13px',
                }}
              >
                <Trash2 size={14} style={{ marginInlineEnd: '6px' }} />
                {t('common.delete')}
              </Button>
            </div>
          </div>
      </div>
    </StandardModal>
  )
}
