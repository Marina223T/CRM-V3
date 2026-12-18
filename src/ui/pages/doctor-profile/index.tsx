import { useState, useRef } from 'react'
import { Plus, Building2, Stethoscope, Phone, Mail, MapPin, Calendar, Clock, UserCheck, FileText } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Toast } from '@/ui/design-system/components/Toast'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { DoctorHero } from './components/DoctorHero'
import { DoctorTimeline } from './components/DoctorTimeline'
import { EditCustomerDrawer } from '@/ui/pages/clients/components/EditCustomerDrawer'
import type { Customer, StoredVisit } from '@/types/domain'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { crmService } from '@/lib/crm/crm-service'
import { visitService } from '@/lib/visits/visit-service'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'
import { useT } from '@/lib/i18n'
import { formatDate, formatCurrency } from '@/lib/format'

export interface DoctorProfilePageProps {
  customerId?: string | null
  onClose: () => void
  onNewVisit: () => void
  onSave?: () => void
  role?: import('@/lib/auth/types').UserRole | string
  currentUserName?: string
}

export default function DoctorProfilePage({
  customerId,
  onClose,
  onNewVisit,
  onSave,
  role = 'admin',
  currentUserName = '',
}: DoctorProfilePageProps) {
  const { t, lang } = useT()
  const [isEditing, setIsEditing] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const [toastUndo, setToastUndo] = useState<(() => void) | null>(null)
  const toastTimeoutRef = useRef<number | null>(null)

  const { data: profileData, reload: loadData } = useLiveResource(
    async () => {
      const [clientsRes, visitsRes] = await Promise.allSettled([
        crmService.fetchUnifiedClients({ limit: 200 }),
        visitService.fetchVisits({ page_size: 100 }),
      ])
      const mappedCustomers: Customer[] =
        clientsRes.status === 'fulfilled'
          ? (clientsRes.value.items || []).map((c) => ({
              id: c.id,
              name: c.name,
              name_ar: c.name_ar || undefined,
              meta: `${c.specialty || c.client_category || ''} · ${c.region || ''} · ${c.classification || ''}`,
              status: c.active ? 'Active' : 'Inactive',
              clientCategory: c.client_category,
              type: c.client_category === 'hco' ? 'pharmacy' : 'doctor',
              specialty: c.specialty || '',
              classification: c.classification || '',
              region: c.region || '',
              phone: c.phone || undefined,
              address: c.address || undefined,
              repName: c.rep_name || '',
              active: c.active,
            }))
          : []
      const mappedVisits: StoredVisit[] =
        visitsRes.status === 'fulfilled'
          ? (visitsRes.value.items || []).map((v) => ({
              id: v.id,
              clientName: v.hcp_name || v.hco_name || '',
              repName: v.rep_name || '',
              date: (v.actual_date || v.planned_date || '').slice(0, 10),
              time: '',
              detail: v.purpose || v.outcome || '',
              status: v.status,
              outcome: v.outcome || '',
              notes: v.notes || '',
              productsPresented: [],
              samplesQuantity: 0,
              reactionEmoji: '',
              reactionLabel: '',
              nextVisitDate: '',
              gpsVerified: Boolean(v.gps_verified),
              doctorId: v.hcp_id || v.hco_id || undefined,
              clientId: v.hcp_id || v.hco_id || undefined,
              repId: v.rep_id,
            }))
          : []
      return { allCustomers: mappedCustomers, allVisits: mappedVisits }
    },
    ['clients', 'visits'],
    [customerId],
  )

  const allCustomers = profileData?.allCustomers || []
  const allVisits = profileData?.allVisits || []

  // Quick Follow-up Note state
  const [newNote, setNewNote] = useState('')
  const [isAddingNote, setIsAddingNote] = useState(false)

  // Quick Relationship Linking state
  const [selectedHcoToLink, setSelectedHcoToLink] = useState('')
  const [selectedHcpToLink, setSelectedHcpToLink] = useState('')

  const showUndoToast = (msg: string, undoCb: () => void) => {
    if (toastTimeoutRef.current) clearTimeout(toastTimeoutRef.current)
    setToastMessage(msg)
    setToastUndo(() => undoCb)
    toastTimeoutRef.current = window.setTimeout(() => {
      setToastMessage(null)
      setToastUndo(null)
    }, 8000)
  }

  // Find customer by id or fallback to first non-deleted
  const customer =
    (customerId ? allCustomers.find((c) => c.id === customerId) : null) ||
    allCustomers.find((c) => !c.deleted_at) ||
    allCustomers[0]

  const isHco = customer?.clientCategory === 'hco' || customer?.type === 'pharmacy'
  const canViewFinancials = role !== 'marketing_manager'
  const activeCustomerId = customer?.id

  const { data: hcoInvoicesRes, loading: hcoInvoicesLoading } = useLiveResource(
    async () => {
      if (!activeCustomerId || !isHco || !canViewFinancials) return [] as InvoiceRecord[]
      const res = await invoiceApi.getInvoices({ hco_id: activeCustomerId, page_size: 20 })
      return (res.items || []).filter((inv) => inv.status !== 'voided')
    },
    ['invoices', 'cash-in'],
    [activeCustomerId, isHco, canViewFinancials],
  )
  const hcoInvoices = hcoInvoicesRes || []

  if (!customer) {
    return (
      <StandardModal isOpen title="Customer Profile" kicker={t('doctor.profileKicker')} onClose={onClose} size="lg">
        <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
          {t('doctor.notFound')}
        </div>
      </StandardModal>
    )
  }

  // Derive initials
  const cleanName = customer.name.replace(/^(Dr\.|Pharm\.|Doctor)\s*/i, '').trim()
  const initials = cleanName
    .split(' ')
    .filter(Boolean)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase() || (isHco ? 'HCO' : 'HCP')

  // Available HCOs (organizations) to link
  const availableHcos = allCustomers.filter(
    (c) =>
      !c.deleted_at &&
      (c.clientCategory === 'hco' || c.type === 'pharmacy') &&
      c.id !== customer.id &&
      !(customer.associatedHcoNames || []).includes(c.name)
  )

  // Available HCPs (professionals) to link
  const availableHcps = allCustomers.filter(
    (c) =>
      !c.deleted_at &&
      c.clientCategory !== 'hco' &&
      c.type !== 'pharmacy' &&
      c.id !== customer.id &&
      !(customer.associatedHcpNames || []).includes(c.name)
  )

  // Dynamic timeline combining visits
  const customerVisits = allVisits.filter(
    (v) => v.clientName === customer.name || v.doctorId === customer.id
  )
  const timelineEvents = customerVisits.slice(0, 5).map((v) => ({
    date: v.date.split(',')[0],
    detail: t('doctor.visitCompleted', { products: (v.productsPresented || []).join(', ') || v.outcome || '—' }),
  }))

  const handleAddFollowUpNote = async () => {
    if (!newNote.trim() || !customer.id) return
    try {
      if (isHco) {
        await crmService.updateHco(customer.id, { notes: newNote.trim() })
      } else {
        await crmService.updateHcp(customer.id, { notes: newNote.trim() })
      }
      setNewNote('')
      setIsAddingNote(false)
      await loadData()
      showUndoToast(lang === 'ar' ? 'تمت إضافة ملاحظة المتابعة' : 'Follow-up note added', () => {})
    } catch {
      // error toast handled globally
    }
  }

  const handleLinkHco = async () => {
    if (!selectedHcoToLink || !customer.id) return
    const targetHco = allCustomers.find((c) => c.id === selectedHcoToLink)
    if (!targetHco) return

    try {
      await crmService.createAffiliation({
        hcp_id: customer.id,
        hco_id: targetHco.id || selectedHcoToLink,
      })
      await loadData()
    } catch (err) {
      console.warn('Backend affiliation link sync error:', err)
    }

    setSelectedHcoToLink('')
    showUndoToast(lang === 'ar' ? 'تم ربط المؤسسة بنجاح' : 'Organization linked successfully', () => {})
  }

  const handleLinkHcp = async () => {
    if (!selectedHcpToLink || !customer.id) return
    const targetHcp = allCustomers.find((c) => c.id === selectedHcpToLink)
    if (!targetHcp) return

    try {
      await crmService.createAffiliation({
        hcp_id: targetHcp.id || selectedHcpToLink,
        hco_id: customer.id,
      })
      await loadData()
    } catch (err) {
      console.warn('Backend affiliation link sync error:', err)
    }

    setSelectedHcpToLink('')
    showUndoToast(lang === 'ar' ? 'تم ربط الطبيب / الصيدلي بنجاح' : 'Healthcare professional linked', () => {})
  }

  const kickerText = isHco
    ? `HCO · ${(customer.hcoType || 'HOSPITAL').toUpperCase()} · ${(customer.region || 'REGION').toUpperCase()}`
    : `HCP · ${(customer.hcpType || 'DOCTOR').toUpperCase()} · ${(customer.specialty || 'GENERAL').toUpperCase()} · ${(customer.classification || 'CLASS A').toUpperCase()}`

  return (
    <>
      <StandardModal
        isOpen
        title={customer.name}
        kicker={kickerText}
        onClose={onClose}
        size="lg"
        footer={
          <>
            <Button variant="secondary" type="button" onClick={onNewVisit}>
              {t('doctor.newVisit')}
            </Button>
            <Button
              variant="primary"
              type="button"
              onClick={() => {
                setIsEditing(true)
              }}
            >
              {isHco ? (lang === 'ar' ? 'تعديل المؤسسة' : 'Edit Organization') : t('doctor.editDoctor')}
            </Button>
          </>
        }
      >
        <DoctorHero
          initials={initials}
          region={customer.region || 'North region'}
          assignedRep={t('doctor.assignedRep', { name: customer.repName || 'Alex Morgan' })}
        />

        {/* Status & Relationship Badges */}
        <div style={{ padding: '0 24px 14px', display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <StatusPill status={customer.status} />
          {customer.relationshipStatus && (
            <span
              style={{
                fontSize: '11px',
                fontWeight: 600,
                padding: '2px 8px',
                borderRadius: '6px',
                background: 'rgba(37, 99, 235, 0.1)',
                color: '#2563eb',
              }}
            >
              {customer.relationshipStatus}
            </span>
          )}
          {customer.active === false && (
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', fontStyle: 'italic' }}>
              ({lang === 'ar' ? 'حساب غير نشط' : 'Inactive account'})
            </span>
          )}
        </div>

        {/* Contact & Territory Information */}
        <div style={{ padding: '0 24px 16px', borderBottom: '1px solid var(--border-soft)' }}>
          <div style={{ fontSize: '13px', color: 'var(--muted-text)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Phone size={14} /> <strong>{t('doctor.phone')}</strong> {customer.phone || '01012345678'}
          </div>
          {customer.email && (
            <div style={{ fontSize: '13px', color: 'var(--muted-text)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Mail size={14} /> <strong>{lang === 'ar' ? 'البريد الإلكتروني:' : 'Email:'}</strong> {customer.email}
            </div>
          )}
          <div style={{ fontSize: '13px', color: 'var(--muted-text)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <MapPin size={14} /> <strong>{t('doctor.address')}</strong> {customer.address || 'Cairo Medical Plaza'}
          </div>
          {customer.notes && (
            <div style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '8px', fontStyle: 'italic' }}>
              &ldquo;{customer.notes}&rdquo;
            </div>
          )}
        </div>

        {/* Client Relationships: Linked HCOs for HCP, or Linked HCPs for HCO */}
        <div style={{ padding: '16px 24px', borderBottom: '1px solid var(--border-soft)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
            <strong style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              {isHco ? <Stethoscope size={15} /> : <Building2 size={15} />}
              {isHco
                ? (lang === 'ar' ? 'المهنيون الصحيون المرتبطون (HCPs)' : 'Associated Healthcare Professionals')
                : (lang === 'ar' ? 'المؤسسات الصحية المرتبطة (HCOs)' : 'Associated Healthcare Organizations')}
            </strong>
          </div>

          {/* List of Linked Organizations/Professionals */}
          {(!isHco && customer.associatedHcoNames && customer.associatedHcoNames.length > 0) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginBottom: '10px' }}>
              {customer.associatedHcoNames.map((hcoName, i) => (
                <div
                  key={i}
                  style={{
                    padding: '8px 12px',
                    borderRadius: '8px',
                    background: 'var(--surface-raised)',
                    border: '1px solid var(--border-soft)',
                    fontSize: '13px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                  }}
                >
                  <Building2 size={14} style={{ color: '#2563eb' }} />
                  <strong>{hcoName}</strong>
                </div>
              ))}
            </div>
          )}

          {(isHco && customer.associatedHcpNames && customer.associatedHcpNames.length > 0) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginBottom: '10px' }}>
              {customer.associatedHcpNames.map((hcpName, i) => (
                <div
                  key={i}
                  style={{
                    padding: '8px 12px',
                    borderRadius: '8px',
                    background: 'var(--surface-raised)',
                    border: '1px solid var(--border-soft)',
                    fontSize: '13px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                  }}
                >
                  <Stethoscope size={14} style={{ color: '#059669' }} />
                  <strong>{hcpName}</strong>
                </div>
              ))}
            </div>
          )}

          {/* If no affiliations */}
          {((!isHco && (!customer.associatedHcoNames || customer.associatedHcoNames.length === 0)) ||
            (isHco && (!customer.associatedHcpNames || customer.associatedHcpNames.length === 0))) && (
            <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: '4px 0 10px' }}>
              {lang === 'ar' ? 'لا توجد ارتباطات مسجلة حالياً.' : 'No affiliations recorded yet.'}
            </p>
          )}

          {/* Link new affiliation selector */}
          {!isHco && availableHcos.length > 0 && (
            <div style={{ display: 'flex', gap: '8px', marginTop: '6px' }}>
              <select
                value={selectedHcoToLink}
                onChange={(e) => setSelectedHcoToLink(e.target.value)}
                style={{
                  flex: 1,
                  padding: '6px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised)',
                  fontSize: '12px',
                  color: 'var(--heading-text)',
                }}
              >
                <option value="">{lang === 'ar' ? '-- اختر مؤسسة للربط --' : '-- Link an organization --'}</option>
                {availableHcos.map((hco) => (
                  <option key={hco.id} value={hco.id}>{hco.name} ({hco.region})</option>
                ))}
              </select>
              <Button variant="secondary" style={{ padding: '4px 10px', fontSize: '12px' }} onClick={handleLinkHco} disabled={!selectedHcoToLink}>
                {lang === 'ar' ? 'ربط' : 'Link'}
              </Button>
            </div>
          )}

          {isHco && availableHcps.length > 0 && (
            <div style={{ display: 'flex', gap: '8px', marginTop: '6px' }}>
              <select
                value={selectedHcpToLink}
                onChange={(e) => setSelectedHcpToLink(e.target.value)}
                style={{
                  flex: 1,
                  padding: '6px 10px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised)',
                  fontSize: '12px',
                  color: 'var(--heading-text)',
                }}
              >
                <option value="">{lang === 'ar' ? '-- اختر طبيباً / صيدلياً للربط --' : '-- Link a professional --'}</option>
                {availableHcps.map((hcp) => (
                  <option key={hcp.id} value={hcp.id}>{hcp.name} ({hcp.specialty})</option>
                ))}
              </select>
              <Button variant="secondary" style={{ padding: '4px 10px', fontSize: '12px' }} onClick={handleLinkHcp} disabled={!selectedHcpToLink}>
                {lang === 'ar' ? 'ربط' : 'Link'}
              </Button>
            </div>
          )}
        </div>

        {/* Follow-up History */}
        <div style={{ padding: '16px 24px', borderBottom: '1px solid var(--border-soft)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
            <strong style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Clock size={15} />
              {lang === 'ar' ? 'سجل المتابعة والأنشطة' : 'Follow-up History & Activity'}
            </strong>
            <button
              onClick={() => setIsAddingNote(!isAddingNote)}
              style={{
                background: 'transparent',
                border: 'none',
                color: 'var(--accent-primary, #2563eb)',
                cursor: 'pointer',
                fontSize: '12px',
                fontWeight: 600,
              }}
            >
              {isAddingNote ? (lang === 'ar' ? 'إلغاء' : 'Cancel') : `+ ${lang === 'ar' ? 'إضافة ملاحظة' : 'Add Note'}`}
            </button>
          </div>

          {isAddingNote && (
            <div style={{ marginBottom: '12px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <textarea
                value={newNote}
                onChange={(e) => setNewNote(e.target.value)}
                placeholder={lang === 'ar' ? 'أدخل تفاصيل المتابعة أو النتيجة...' : 'Enter follow-up details or next steps...'}
                rows={2}
                style={{
                  width: '100%',
                  boxSizing: 'border-box',
                  padding: '8px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised)',
                  fontSize: '13px',
                  color: 'var(--heading-text)',
                  fontFamily: 'inherit',
                }}
                autoFocus
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                <Button variant="primary" style={{ padding: '4px 12px', fontSize: '12px' }} onClick={handleAddFollowUpNote} disabled={!newNote.trim()}>
                  {lang === 'ar' ? 'حفظ الملاحظة' : 'Save Note'}
                </Button>
              </div>
            </div>
          )}

          {customer.followUpHistory && customer.followUpHistory.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {customer.followUpHistory.map((fu, idx) => (
                <div
                  key={idx}
                  style={{
                    padding: '8px 12px',
                    borderRadius: '8px',
                    background: 'var(--surface-raised)',
                    fontSize: '12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--muted-text)', marginBottom: '2px' }}>
                    <span>{fu.repName || customer.repName}</span>
                    <span>{formatDate(fu.date, lang)}</span>
                  </div>
                  <div style={{ color: 'var(--heading-text)' }}>{fu.note}</div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: 0 }}>
              {lang === 'ar' ? 'لا توجد ملاحظات متابعة سابقة.' : 'No follow-up notes recorded yet.'}
            </p>
          )}
        </div>

        {/* HCO Account Invoices & Receivables (when authorized) */}
        {isHco && canViewFinancials && (
          <div style={{ padding: '14px 16px', borderRadius: '10px', backgroundColor: 'var(--surface-raised)', border: '1px solid var(--border-soft)', marginBottom: '16px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px', flexWrap: 'wrap', gap: '8px' }}>
              <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--heading-text)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <FileText size={15} />
                {lang === 'ar' ? 'فواتير وأرصدة المؤسسة' : 'Account Invoices & Receivables'}
              </span>
              <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--sky, #0284c7)' }}>
                {lang === 'ar' ? 'الرصيد المستحق:' : 'Outstanding:'}{' '}
                {formatCurrency(
                  hcoInvoices
                    .filter((i) => i.status !== 'draft')
                    .reduce((s, i) => s + Number(i.remaining_receivable || 0), 0),
                  'EGP',
                  lang
                )}
              </span>
            </div>
            {hcoInvoicesLoading ? (
              <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: 0 }}>Loading invoices...</p>
            ) : hcoInvoices.length === 0 ? (
              <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: 0 }}>
                {lang === 'ar' ? 'لا توجد فواتير مسجلة لهذا الحساب.' : 'No invoices recorded for this HCO account.'}
              </p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                {hcoInvoices.slice(0, 5).map((inv) => (
                  <div key={inv.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', padding: '6px 10px', borderRadius: '6px', backgroundColor: 'var(--surface-base)', border: '1px solid var(--border-subtle)' }}>
                    <div>
                      <strong>{inv.invoice_number}</strong> · <span style={{ color: 'var(--muted-text)' }}>{inv.issue_date}</span>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                      <StatusPill status={inv.status.charAt(0).toUpperCase() + inv.status.slice(1).replace('_', ' ')} />
                      <span style={{ fontWeight: 700 }}>{formatCurrency(Number(inv.total_amount || 0), 'EGP', lang)}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Visit History */}
        <DoctorTimeline events={timelineEvents} />
      </StandardModal>

      <EditCustomerDrawer
        customer={customer}
        isOpen={isEditing}
        onClose={() => setIsEditing(false)}
        role={role}
        currentUserName={currentUserName}
        onSave={(updated) => {
          loadData()
          showUndoToast(t('clients.savedChanges', { name: updated.name }), () => {})
        }}
        onDelete={(deleted) => {
          showUndoToast(t('clients.deleted', { name: deleted.name }), () => {})
          onClose()
        }}
      />

      {toastMessage && (
        <Toast message={toastMessage} onUndo={toastUndo ?? undefined} />
      )}
    </>
  )
}
