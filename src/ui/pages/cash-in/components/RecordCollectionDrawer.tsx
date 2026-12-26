'use client'

import { useState, useEffect, useMemo } from 'react'
import { CheckCircle2, AlertTriangle, Calculator, FileText, Calendar, Building, User, Hash } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { cashInApi } from '@/lib/cash-in/cash-in-service'
import { createSubmissionKey } from '@/lib/feedback/mutation-feedback'
import type { CashReceiptRecord } from '@/lib/cash-in/cash-in-service'
import { invoiceApi } from '@/lib/invoices/invoice-service'
import type { InvoiceRecord } from '@/lib/invoices/invoice-service'
import { getDrawerInvoices, shouldShowAutoAllocate } from '../cash-in-helpers'

export interface RecordCollectionDrawerProps {
  isOpen: boolean
  onClose: () => void
  onReceiptCreated: (receipt: CashReceiptRecord) => void
  preselectedDistributorId?: string | null
  preselectedInvoiceId?: string | null
  lang?: 'en' | 'ar'
}

interface AllocationEntry {
  invoiceId: string
  invoiceNumber: string
  invoiceTotal: string
  remainingReceivable: string
  allocated: string  // user-entered amount string
}

export function RecordCollectionDrawer({
  isOpen,
  onClose,
  onReceiptCreated,
  preselectedDistributorId = null,
  preselectedInvoiceId = null,
  lang = 'en',
}: RecordCollectionDrawerProps) {
  const { t } = useT()

  // Form state
  const [distributorId, setDistributorId] = useState<string>(preselectedDistributorId || '')
  const [receiptDate, setReceiptDate] = useState<string>(new Date().toISOString().split('T')[0])
  const [amountReceived, setAmountReceived] = useState<string>('')
  const [notes, setNotes] = useState<string>('')

  // Data fetching state
  const [distributors, setDistributors] = useState<{ id: string; name: string; type: 'distributor' | 'hco' }[]>([])
  const [distributorsLoading, setDistributorsLoading] = useState(false)
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([])
  const [invoicesLoading, setInvoicesLoading] = useState(false)

  // Allocations: map of invoice_id -> amount string
  const [allocations, setAllocations] = useState<Record<string, string>>({})
  const [accountFifoMode, setAccountFifoMode] = useState<boolean>(!preselectedInvoiceId)

  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => createSubmissionKey())

  // Reset on open
  useEffect(() => {
    if (isOpen) {
      setIdempotencyKey(createSubmissionKey())
      setDistributorId(preselectedDistributorId || '')
      setReceiptDate(new Date().toISOString().split('T')[0])
      setAmountReceived('')
      setNotes('')
      setAllocations({})
      setAccountFifoMode(!preselectedInvoiceId)
      setErrorMessage(null)
    }
  }, [isOpen, preselectedDistributorId, preselectedInvoiceId])

  // Load distributors & HCOs on mount
  useEffect(() => {
    if (!isOpen) return
    setDistributorsLoading(true)
    cashInApi.getDistributorSummary()
      .then(data => {
        setDistributors(
          data.items.map(d => ({
            id: d.counterparty_id || d.distributor_id,
            name: d.distributor_name,
            type: d.counterparty_type === 'hco' ? 'hco' : 'distributor',
          }))
        )
      })
      .catch(() => {
        // Fallback: keep empty
      })
      .finally(() => setDistributorsLoading(false))
  }, [isOpen])

  const selectedCounterparty = useMemo(
    () => distributors.find(d => d.id === distributorId),
    [distributors, distributorId]
  )

  // Load outstanding invoices for selected distributor or HCO
  useEffect(() => {
    if (!distributorId || !isOpen) {
      setInvoices([])
      setAllocations({})
      return
    }
    setInvoicesLoading(true)
    const filterParam =
      selectedCounterparty?.type === 'hco'
        ? { hco_id: distributorId, page_size: 100 }
        : { distributor_id: distributorId, page_size: 100 }

    invoiceApi.getInvoices(filterParam)
      .then((data: { items: InvoiceRecord[] }) => {
        const outstanding = data.items
          .filter((inv: InvoiceRecord) =>
            ['issued', 'partially_credited', 'partially_paid'].includes(inv.status) &&
            Number(inv.remaining_receivable) > 0
          )
          .sort((a, b) => a.invoice_number.localeCompare(b.invoice_number))
        setInvoices(outstanding)
        if (preselectedInvoiceId) {
          const targetInv = outstanding.find((inv) => inv.id === preselectedInvoiceId)
          if (targetInv) {
            const remStr = Number(targetInv.remaining_receivable).toFixed(2)
            setAllocations({ [targetInv.id]: remStr })
            setAmountReceived(remStr)
            return
          }
        }
        setAllocations({})
      })
      .catch(() => setInvoices([]))
      .finally(() => setInvoicesLoading(false))
  }, [distributorId, isOpen, selectedCounterparty?.type, preselectedInvoiceId])

  const isInvoiceSpecificMode = Boolean(preselectedInvoiceId)
  const displayedInvoices = useMemo(
    () => getDrawerInvoices(invoices, preselectedInvoiceId),
    [invoices, preselectedInvoiceId]
  )
  const selectedInvoice = isInvoiceSpecificMode ? displayedInvoices[0] || null : null

  const totalAllocated = useMemo(() => {
    return Object.values(allocations).reduce((sum, val) => {
      const n = parseFloat(val)
      return isNaN(n) || n <= 0 ? sum : sum + n
    }, 0)
  }, [allocations])

  const targetAmount = parseFloat(amountReceived) || 0
  const unallocatedDifference = Math.round((targetAmount - totalAllocated) * 100) / 100
  const totalOutstandingForCustomer = useMemo(
    () => displayedInvoices.reduce((sum, inv) => sum + Number(inv.remaining_receivable || 0), 0),
    [displayedInvoices]
  )
  const fifoExcessCredit = Math.max(0, Math.round((targetAmount - totalOutstandingForCustomer) * 100) / 100)
  const isFifoAccountMode = !isInvoiceSpecificMode && accountFifoMode
  const isBalanced = isFifoAccountMode
    ? targetAmount > 0
    : targetAmount > 0 && Math.abs(unallocatedDifference) < 0.01
  const exceedsSelectedInvoice = Boolean(
    selectedInvoice && targetAmount > Number(selectedInvoice.remaining_receivable) + 0.001
  )

  const handleAmountChange = (val: string) => {
    setAmountReceived(val)
    setErrorMessage(null)
    if (isInvoiceSpecificMode && selectedInvoice) {
      setAllocations({ [selectedInvoice.id]: val })
    }
  }

  const handleAutoAllocate = () => {
    if (isInvoiceSpecificMode) return
    let remaining = targetAmount
    const newAllocations: Record<string, string> = {}
    for (const inv of displayedInvoices) {
      if (remaining <= 0) break
      const max = Math.min(remaining, Number(inv.remaining_receivable))
      if (max > 0) {
        newAllocations[inv.id] = max.toFixed(2)
        remaining -= max
      }
    }
    setAllocations(newAllocations)
  }

  const handleSubmit = async () => {
    setErrorMessage(null)
    if (!distributorId) { setErrorMessage(lang === 'ar' ? 'الرجاء اختيار الموزع' : 'Please select a distributor'); return }
    if (!receiptDate) { setErrorMessage(lang === 'ar' ? 'الرجاء تحديد التاريخ' : 'Please select a receipt date'); return }
    if (targetAmount <= 0) { setErrorMessage(lang === 'ar' ? 'المبلغ يجب أن يكون أكبر من صفر' : 'Amount must be greater than zero'); return }
    if (!isFifoAccountMode && !isBalanced) {
      setErrorMessage(
        lang === 'ar'
          ? `يجب أن يساوي إجمالي التوزيع مبلغ الإيصال (الفرق: ${unallocatedDifference.toFixed(2)} ج.م)`
          : `Total allocations must equal receipt amount (difference: ${unallocatedDifference.toFixed(2)} EGP)`
      )
      return
    }

    const allocationList = Object.entries(allocations)
      .filter(([, v]) => parseFloat(v) > 0)
      .map(([invoice_id, allocated_amount]) => ({
        invoice_id,
        allocated_amount: parseFloat(allocated_amount).toFixed(2),
      }))

    if (!isFifoAccountMode && allocationList.length === 0) {
      setErrorMessage(lang === 'ar' ? 'يجب توزيع المبلغ على فاتورة واحدة على الأقل' : 'Must allocate to at least one invoice')
      return
    }

    if (!isFifoAccountMode) {
      const hasOverAllocation = allocationList.some(al => {
        const inv = displayedInvoices.find(i => i.id === al.invoice_id)
        return inv ? parseFloat(al.allocated_amount) > Number(inv.remaining_receivable) : false
      })
      if (hasOverAllocation) {
        setErrorMessage(lang === 'ar' ? 'أحد المبالغ الموزعة يتجاوز الرصيد المتبقي للفاتورة' : 'Allocated amount cannot exceed remaining invoice balance')
        return
      }
    }

    setSubmitting(true)
    try {
      const isHco = selectedCounterparty?.type === 'hco'
      const receipt = await cashInApi.createReceipt({
        ...(isHco ? { hco_id: distributorId } : { distributor_id: distributorId }),
        receipt_date: receiptDate,
        amount: targetAmount.toFixed(2),
        ...(isFifoAccountMode
          ? { auto_allocate_fifo: true }
          : { allocations: allocationList, auto_allocate_fifo: false }),
        notes: notes.trim() || undefined,
        idempotency_key: idempotencyKey,
      })
      onReceiptCreated(receipt)
      onClose()
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'An error occurred'
      setErrorMessage(msg)
    } finally {
      setSubmitting(false)
    }
  }

  if (!isOpen) return null

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={lang === 'ar' ? 'تسجيل تحصيل نقدي' : 'Record Cash Collection'}
      description={lang === 'ar' ? 'نقد فقط — مدعوم من قاعدة البيانات' : 'Cash only — PostgreSQL backed'}
      size="md"
      closeDisabled={submitting}
      error={errorMessage}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={submitting}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            type="button"
            onClick={handleSubmit}
            disabled={submitting || !isBalanced || exceedsSelectedInvoice}
            style={{ opacity: (!isBalanced || exceedsSelectedInvoice || submitting) ? 0.6 : 1 }}
          >
            {submitting ? (lang === 'ar' ? 'جاري الحفظ...' : 'Saving...') : (lang === 'ar' ? 'تأكيد التحصيل' : 'Confirm Receipt')}
          </Button>
        </>
      }
    >
      <div>
          {/* Counterparty (Distributor or HCO) */}
          <div style={{ marginBottom: '16px' }}>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px', color: 'var(--heading-text)' }}>
              <Building size={13} style={{ display: 'inline', marginInlineEnd: '5px' }} />
              {lang === 'ar' ? 'العميل (الموزع / الصيدلية) *' : 'Customer (Distributor / HCO) *'}
            </label>
            <select
              value={distributorId}
              disabled={isInvoiceSpecificMode || submitting}
              onChange={e => setDistributorId(e.target.value)}
              style={{ width: '100%', height: '42px', padding: '0 12px', borderRadius: '10px', border: '1px solid var(--border-input,#cbd5e1)', background: 'var(--surface-raised,#f8fafc)', fontSize: '13.5px', color: 'var(--heading-text)', opacity: isInvoiceSpecificMode ? 0.85 : 1 }}
            >
              <option value="">{distributorsLoading ? (lang === 'ar' ? 'جاري التحميل...' : 'Loading...') : (lang === 'ar' ? 'اختر العميل...' : 'Select customer...')}</option>
              {distributors.map(d => (
                <option key={`${d.type}-${d.id}`} value={d.id}>
                  {d.name} [{d.type === 'hco' ? 'HCO' : 'Distributor'}]
                </option>
              ))}
            </select>
          </div>

          {/* Date */}
          <div style={{ marginBottom: '16px' }}>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px', color: 'var(--heading-text)' }}>
              <Calendar size={13} style={{ display: 'inline', marginInlineEnd: '5px' }} />
              {lang === 'ar' ? 'تاريخ التحصيل *' : 'Receipt Date *'}
            </label>
            <input type="date" value={receiptDate} onChange={e => setReceiptDate(e.target.value)} style={{ width: '100%', height: '42px', padding: '0 12px', borderRadius: '10px', border: '1px solid var(--border-input,#cbd5e1)', background: 'var(--surface-raised,#f8fafc)', fontSize: '13.5px', color: 'var(--heading-text)' }} />
          </div>

          {/* Amount */}
          <div style={{ marginBottom: '16px' }}>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px', color: 'var(--heading-text)' }}>
              <Hash size={13} style={{ display: 'inline', marginInlineEnd: '5px' }} />
              {lang === 'ar' ? 'المبلغ المُحصَّل (ج.م) *' : 'Amount Collected (EGP) *'}
            </label>
            <input
              type="number"
              min="0.01"
              max={selectedInvoice ? Number(selectedInvoice.remaining_receivable) : undefined}
              step="0.01"
              value={amountReceived}
              onChange={e => handleAmountChange(e.target.value)}
              placeholder="0.00"
              style={{ width: '100%', height: '42px', padding: '0 12px', borderRadius: '10px', border: `1px solid ${exceedsSelectedInvoice ? 'var(--rose,#e11d48)' : 'var(--border-input,#cbd5e1)'}`, background: 'var(--surface-raised,#f8fafc)', fontSize: '14px', fontWeight: 700, color: 'var(--heading-text)' }}
            />
            {exceedsSelectedInvoice && selectedInvoice && (
              <span style={{ fontSize: '11px', color: 'var(--rose,#e11d48)', marginTop: '4px', display: 'block' }}>
                {lang === 'ar'
                  ? `يتجاوز الرصيد المتبقي للفاتورة (${formatCurrency(Number(selectedInvoice.remaining_receivable), 'EGP', lang)})`
                  : `Exceeds remaining balance (${formatCurrency(Number(selectedInvoice.remaining_receivable), 'EGP', lang)})`}
              </span>
            )}
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px', display: 'block' }}>
              {lang === 'ar' ? 'وسيلة الدفع: نقد فقط' : 'Payment method: Cash only'}
            </span>
          </div>

          {/* Invoice Allocations */}
          {distributorId && (
            <div style={{ marginBottom: '16px' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px', gap: '8px', flexWrap: 'wrap' }}>
                <label style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--heading-text)' }}>
                  <FileText size={13} style={{ display: 'inline', marginInlineEnd: '5px' }} />
                  {isInvoiceSpecificMode && selectedInvoice
                    ? lang === 'ar'
                      ? `تحصيل للفاتورة #${selectedInvoice.invoice_number}`
                      : `Collecting for Invoice #${selectedInvoice.invoice_number}`
                    : lang === 'ar'
                    ? 'التوزيع على حساب العميل'
                    : 'Account Allocation'}
                </label>
                {!isInvoiceSpecificMode && (
                  <button
                    type="button"
                    onClick={() => setAccountFifoMode(v => !v)}
                    style={{
                      padding: '4px 10px',
                      borderRadius: '8px',
                      border: '1px solid var(--border-input, #cbd5e1)',
                      background: 'transparent',
                      color: 'var(--sky, #0284c7)',
                      fontSize: '11.5px',
                      cursor: 'pointer',
                      fontWeight: 600,
                    }}
                  >
                    {accountFifoMode
                      ? (lang === 'ar' ? 'التبديل للتوزيع اليدوي' : 'Switch to Manual')
                      : (lang === 'ar' ? 'التبديل للتوزيع التلقائي (FIFO)' : 'Switch to Auto FIFO')}
                  </button>
                )}
                {!isFifoAccountMode && shouldShowAutoAllocate(preselectedInvoiceId, targetAmount, displayedInvoices.length) && (
                  <button type="button" onClick={handleAutoAllocate} style={{ padding: '4px 10px', borderRadius: '8px', border: '1px solid var(--sky,#0284c7)', background: 'transparent', color: 'var(--sky,#0284c7)', fontSize: '11.5px', cursor: 'pointer', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <Calculator size={12} />
                    {lang === 'ar' ? 'توزيع تلقائي' : 'Auto-allocate'}
                  </button>
                )}
              </div>

              {isFifoAccountMode && (
                <div style={{ padding: '12px', borderRadius: '10px', background: 'rgba(2, 132, 199, 0.06)', border: '1px solid rgba(2, 132, 199, 0.25)', marginBottom: '10px', fontSize: '12.5px', color: 'var(--heading-text)' }}>
                  <div>
                    {lang === 'ar'
                      ? 'سيتم توزيع المبلغ تلقائياً على أقدم الفواتير المفتوحة (FIFO).'
                      : 'Amount will be automatically allocated to oldest open invoices (FIFO).'}
                  </div>
                  {fifoExcessCredit > 0 && (
                    <div style={{ marginTop: '6px', fontWeight: 700, color: 'var(--green-text, #059669)' }}>
                      {lang === 'ar'
                        ? `الزيادة (${formatCurrency(fifoExcessCredit, 'EGP', lang)}) ستُحفظ كرصيد دائن للعميل.`
                        : `Excess (${formatCurrency(fifoExcessCredit, 'EGP', lang)}) will be saved as customer credit balance.`}
                    </div>
                  )}
                </div>
              )}

              {invoicesLoading && <p style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{lang === 'ar' ? 'جاري تحميل الفواتير...' : 'Loading invoices...'}</p>}

              {!invoicesLoading && displayedInvoices.length === 0 && !isFifoAccountMode && (
                <p style={{ fontSize: '13px', color: 'var(--muted-text)', padding: '12px', border: '1px dashed var(--border-card,#e2e8f0)', borderRadius: '10px' }}>
                  {lang === 'ar' ? 'لا توجد فواتير مستحقة لهذا العميل' : 'No outstanding invoices for this customer'}
                </p>
              )}

              {!isFifoAccountMode && displayedInvoices.map(inv => {
                const orig = Number(inv.total_amount)
                const cred = Number(inv.credited_amount || 0)
                const max = Number(inv.remaining_receivable)
                const paid = Math.max(0, orig - cred - max)
                const val = allocations[inv.id] || ''
                const valNum = parseFloat(val)
                const isOver = !isNaN(valNum) && valNum > max

                const isPreselected = preselectedInvoiceId === inv.id

                return (
                  <div
                    key={inv.id}
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      border: `1.5px solid ${
                        isOver
                          ? 'rgba(225,29,72,0.5)'
                          : isPreselected
                          ? 'var(--sky, #0284c7)'
                          : 'var(--border-card,#e2e8f0)'
                      }`,
                      marginBottom: '10px',
                      background: isPreselected ? 'rgba(2,132,199,0.04)' : 'var(--surface-raised,#f8fafc)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px', fontSize: '12.5px' }}>
                      <span style={{ fontWeight: 700, color: 'var(--heading-text)' }}>{inv.invoice_number} <span style={{ fontWeight: 400, color: 'var(--muted-text)' }}>· {inv.issue_date}</span></span>
                      <span style={{ color: 'var(--muted-text)' }}>
                        {lang === 'ar' ? 'المتبقي:' : 'Remaining:'} <strong style={{ color: 'var(--heading-text)' }}>{formatCurrency(max, 'EGP', lang)}</strong>
                      </span>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: '11.5px', color: 'var(--muted-text)' }}>
                      <span>{lang === 'ar' ? 'الأصلي:' : 'Original:'} {formatCurrency(orig, 'EGP', lang)}</span>
                      <span>{lang === 'ar' ? 'المدفوع:' : 'Paid:'} {formatCurrency(paid, 'EGP', lang)}</span>
                    </div>
                    <input
                      type="number"
                      min="0"
                      max={max}
                      step="0.01"
                      value={val}
                      onChange={e => {
                        const nextVal = e.target.value
                        setAllocations(prev => ({ ...prev, [inv.id]: nextVal }))
                        if (isInvoiceSpecificMode) {
                          setAmountReceived(nextVal)
                        }
                      }}
                      placeholder="0.00"
                      style={{ width: '100%', height: '36px', padding: '0 10px', borderRadius: '8px', border: `1px solid ${isOver ? 'var(--rose,#e11d48)' : 'var(--border-input,#cbd5e1)'}`, fontSize: '13.5px', fontWeight: 600, background: 'var(--card-bg,#ffffff)', color: 'var(--heading-text)' }}
                    />
                    {isOver && <span style={{ fontSize: '11px', color: 'var(--rose,#e11d48)', marginTop: '3px', display: 'block' }}>{lang === 'ar' ? 'يتجاوز الرصيد المتبقي' : 'Exceeds remaining balance'}</span>}
                  </div>
                )
              })}

              {/* Balance summary */}
              {targetAmount > 0 && (
                <div style={{ padding: '10px 14px', borderRadius: '10px', background: isBalanced ? 'rgba(16,185,129,0.07)' : 'rgba(245,158,11,0.07)', border: `1px solid ${isBalanced ? 'rgba(16,185,129,0.3)' : 'rgba(245,158,11,0.3)'}`, fontSize: '12.5px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {isBalanced
                    ? <><CheckCircle2 size={14} style={{ color: 'var(--emerald,#10b981)' }} /><span style={{ color: 'var(--emerald,#10b981)', fontWeight: 600 }}>{lang === 'ar' ? 'الإيصال متوازن تماماً' : 'Receipt fully balanced'}</span></>
                    : <><AlertTriangle size={14} style={{ color: 'var(--amber,#f59e0b)' }} /><span style={{ color: 'var(--amber,#f59e0b)', fontWeight: 600 }}>{lang === 'ar' ? `متبقٍ غير موزّع: ${Math.abs(unallocatedDifference).toFixed(2)} ج.م` : `Unallocated: ${Math.abs(unallocatedDifference).toFixed(2)} EGP`}</span></>
                  }
                </div>
              )}
            </div>
          )}

          {/* Notes */}
          <div style={{ marginBottom: '8px' }}>
            <label style={{ display: 'block', fontSize: '12.5px', fontWeight: 600, marginBottom: '6px', color: 'var(--heading-text)' }}>
              <User size={13} style={{ display: 'inline', marginInlineEnd: '5px' }} />
              {lang === 'ar' ? 'ملاحظات' : 'Notes'}
            </label>
            <textarea
              value={notes}
              onChange={e => setNotes(e.target.value)}
              rows={2}
              placeholder={lang === 'ar' ? 'ملاحظات اختيارية...' : 'Optional notes...'}
              style={{ width: '100%', padding: '10px 12px', borderRadius: '10px', border: '1px solid var(--border-input,#cbd5e1)', background: 'var(--surface-raised,#f8fafc)', fontSize: '13.5px', resize: 'none', color: 'var(--heading-text)' }}
            />
          </div>
      </div>
    </StandardModal>
  )
}
