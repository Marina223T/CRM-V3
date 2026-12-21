'use client'

import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, CheckCircle2, Info, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { formatCurrency } from '@/lib/format'
import {
  returnApi,
  type EligibleReturnCustomer,
  type EligibleReturnProduct,
  type ReturnRequestRecord,
} from '@/lib/returns/return-service'
import './CreatePhysicalReturnModal.css'

const REASON_CATEGORIES = [
  'Expired / Near Expiry',
  'Damaged',
  'Wrong Product',
  'Excess Stock',
  'Other',
] as const

interface DraftProductLine {
  key: string
  productId: string
  batchNumber: string
  quantity: string
  lineReason: string
}

function makeLineKey(): string {
  return `line-${Math.random().toString(36).slice(2, 10)}`
}

function makeReturnIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `ret-${crypto.randomUUID()}`
  }
  return `ret-${Math.random().toString(36).slice(2, 12)}`
}

interface CreatePhysicalReturnModalProps {
  isOpen: boolean
  role?: string
  onClose: () => void
  onCreated: (ret: ReturnRequestRecord) => void
}

export function CreatePhysicalReturnModal({
  isOpen,
  onClose,
  onCreated,
}: CreatePhysicalReturnModalProps) {
  const [customers, setCustomers] = useState<EligibleReturnCustomer[]>([])
  const [customerSearch, setCustomerSearch] = useState('')
  const [loadingCustomers, setLoadingCustomers] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [selectedCustomerKey, setSelectedCustomerKey] = useState('')
  const [eligibleProducts, setEligibleProducts] = useState<EligibleReturnProduct[]>([])
  const [loadingProducts, setLoadingProducts] = useState(false)
  const [productsError, setProductsError] = useState<string | null>(null)

  const [reasonCategory, setReasonCategory] = useState<string>('')
  const [reasonDetail, setReasonDetail] = useState('')
  const [notes, setNotes] = useState('')
  const [draftLines, setDraftLines] = useState<DraftProductLine[]>([
    { key: makeLineKey(), productId: '', batchNumber: '', quantity: '', lineReason: '' },
  ])
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => makeReturnIdempotencyKey())
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [submittedReturn, setSubmittedReturn] = useState<ReturnRequestRecord | null>(null)

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setLoadingCustomers(true)
      setLoadError(null)
      setFormError(null)
      setCustomerSearch('')
      setReasonCategory('')
      setReasonDetail('')
      setNotes('')
      setSubmittedReturn(null)
      setIdempotencyKey(makeReturnIdempotencyKey())
      try {
        const custRes = await returnApi.getEligibleCustomers()
        if (cancelled) return
        const eligibleList = (custRes.items || []).filter((c) => c.has_eligible_sales)
        setCustomers(eligibleList)
        const firstEligible = eligibleList[0]
        setSelectedCustomerKey(firstEligible ? `${firstEligible.customer_type}:${firstEligible.customer_id}` : '')
      } catch (err: any) {
        if (!cancelled) setLoadError(err?.message || 'Failed to load eligible customers.')
      } finally {
        if (!cancelled) setLoadingCustomers(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen])

  const filteredCustomers = useMemo(() => {
    const q = customerSearch.trim().toLowerCase()
    if (!q) return customers
    return customers.filter(
      (c) =>
        c.customer_name.toLowerCase().includes(q) ||
        c.customer_type.toLowerCase().includes(q)
    )
  }, [customers, customerSearch])

  const handleCustomerSearchChange = (value: string) => {
    setCustomerSearch(value)
    const q = value.trim().toLowerCase()
    const matches = q
      ? customers.filter(
          (c) =>
            c.customer_name.toLowerCase().includes(q) ||
            c.customer_type.toLowerCase().includes(q)
        )
      : customers
    if (matches.length === 0) {
      setSelectedCustomerKey('')
    } else if (!matches.some((c) => `${c.customer_type}:${c.customer_id}` === selectedCustomerKey)) {
      setSelectedCustomerKey(`${matches[0].customer_type}:${matches[0].customer_id}`)
    }
  }

  const selectedCustomer = useMemo(() => {
    if (!selectedCustomerKey) return null
    const [ctype, cid] = selectedCustomerKey.split(':')
    return customers.find((c) => c.customer_type === ctype && c.customer_id === cid) || null
  }, [customers, selectedCustomerKey])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      if (!isOpen || !selectedCustomer) {
        setEligibleProducts([])
        setProductsError(null)
        setDraftLines([{ key: makeLineKey(), productId: '', batchNumber: '', quantity: '', lineReason: '' }])
        return
      }
      setLoadingProducts(true)
      setProductsError(null)
      setDraftLines([{ key: makeLineKey(), productId: '', batchNumber: '', quantity: '', lineReason: '' }])
      try {
        const res = await returnApi.getEligibleProducts(
          selectedCustomer.customer_type,
          selectedCustomer.customer_id
        )
        if (cancelled) return
        const prods = res.items || []
        setEligibleProducts(prods)
        if (prods.length > 0) {
          setDraftLines([
            {
              key: makeLineKey(),
              productId: prods[0].product_id,
              batchNumber: prods[0].batches.length === 1 ? prods[0].batches[0].batch_number : '',
              quantity: '',
              lineReason: '',
            },
          ])
        }
      } catch (err: any) {
        if (!cancelled) setProductsError(err?.message || 'Failed to load eligible products for this customer.')
      } finally {
        if (!cancelled) setLoadingProducts(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, selectedCustomer])

  const productMap = useMemo(() => {
    const map = new Map<string, EligibleReturnProduct>()
    for (const p of eligibleProducts) map.set(p.product_id, p)
    return map
  }, [eligibleProducts])

  const lineValidation = useMemo(() => {
    const errors = new Map<string, string>()
    const totalByProd = new Map<string, number>()
    const seenCombos = new Set<string>()

    for (const l of draftLines) {
      const prod = productMap.get(l.productId)
      if (!prod) continue

      const comboKey = `${l.productId}:${l.batchNumber || '__ALL__'}`
      if (seenCombos.has(comboKey)) {
        errors.set(l.key, 'Duplicate product and batch — combine quantities on a single row.')
        continue
      }
      seenCombos.add(comboKey)

      if (l.quantity === '') continue
      const qty = Number(l.quantity)
      if (!Number.isFinite(qty) || qty <= 0) {
        errors.set(l.key, 'Quantity must be greater than 0.')
        continue
      }
      const selectedBatch = prod.batches.find((b) => b.batch_number === l.batchNumber)
      const maxPkg = selectedBatch
        ? Number(selectedBatch.remaining_package_quantity || 0)
        : Number(prod.remaining_package_quantity || 0)
      if (qty > maxPkg + 1e-4) {
        errors.set(l.key, `Exceeds remaining returnable quantity (${maxPkg}).`)
        continue
      }
      const running = (totalByProd.get(prod.product_id) || 0) + qty
      if (running > Number(prod.remaining_package_quantity || 0) + 1e-4) {
        errors.set(l.key, `Combined lines exceed product remaining quantity (${prod.remaining_package_quantity}).`)
      }
      totalByProd.set(prod.product_id, running)
    }
    return errors
  }, [draftLines, productMap])

  const validLinesSummary = useMemo(() => {
    let count = 0
    let totalQty = 0
    let estimatedTotal = 0
    for (const l of draftLines) {
      const p = productMap.get(l.productId)
      const q = Number(l.quantity)
      if (!p || !Number.isFinite(q) || q <= 0 || lineValidation.has(l.key)) continue
      count += 1
      totalQty += q
      estimatedTotal += q * Number(p.unit_price || 0)
    }
    return { count, totalQty, estimatedTotal }
  }, [draftLines, productMap, lineValidation])

  const hasValidLines = useMemo(() => {
    if (draftLines.length === 0 || lineValidation.size > 0) return false
    return draftLines.every((l) => {
      const p = productMap.get(l.productId)
      const q = Number(l.quantity)
      return Boolean(p && Number.isFinite(q) && q > 0)
    })
  }, [draftLines, productMap, lineValidation])

  const isReasonValid = Boolean(reasonCategory) && (reasonCategory !== 'Other' || reasonDetail.trim().length >= 2)
  const canSubmit = Boolean(selectedCustomer && eligibleProducts.length > 0 && hasValidLines && isReasonValid && !submitting)
  const productsDisabled = !selectedCustomer || loadingProducts || eligibleProducts.length === 0 || submitting
  const hasUnsavedChanges = Boolean(
    !submittedReturn &&
      (reasonDetail.trim() ||
        notes.trim() ||
        draftLines.some((l) => l.quantity.trim() || l.lineReason.trim()))
  )

  const updateLine = (key: string, patch: Partial<DraftProductLine>) => {
    setDraftLines((prev) => prev.map((l) => (l.key === key ? { ...l, ...patch } : l)))
    setFormError(null)
  }

  const handleAddLine = () => {
    const firstProd = eligibleProducts[0]
    setDraftLines((prev) => [
      ...prev,
      {
        key: makeLineKey(),
        productId: firstProd?.product_id || '',
        batchNumber: firstProd && firstProd.batches.length === 1 ? firstProd.batches[0].batch_number : '',
        quantity: '',
        lineReason: '',
      },
    ])
  }

  const handleRemoveLine = (key: string) => {
    setDraftLines((prev) => (prev.length > 1 ? prev.filter((l) => l.key !== key) : prev))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedCustomer) {
      setFormError('Select an eligible customer.')
      return
    }
    if (lineValidation.size > 0) {
      setFormError(Array.from(lineValidation.values())[0])
      return
    }
    if (reasonCategory === 'Other' && reasonDetail.trim().length < 2) {
      setFormError('Enter a reason description (at least 2 characters).')
      return
    }

    const composedReason =
      reasonDetail.trim().length > 0
        ? reasonCategory === 'Other'
          ? reasonDetail.trim()
          : `${reasonCategory}: ${reasonDetail.trim()}`
        : reasonCategory

    const payloadLines: Array<{
      product_id: string
      batch_id?: string
      batch_number?: string
      requested_package_quantity: number
      reason?: string
    }> = []

    const totalByProd = new Map<string, number>()

    for (const l of draftLines) {
      if (!l.productId) {
        setFormError('Select a product on every line.')
        return
      }
      const prod = productMap.get(l.productId)
      if (!prod) {
        setFormError('Selected product is not eligible for this customer.')
        return
      }
      const qty = Number(l.quantity)
      if (!Number.isFinite(qty) || qty <= 0) {
        setFormError(`Enter a valid return quantity > 0 for ${prod.product_name}.`)
        return
      }

      let maxPkg = Number(prod.remaining_package_quantity || 0)
      let batchId: string | undefined
      if (l.batchNumber) {
        const b = prod.batches.find((item) => item.batch_number === l.batchNumber)
        if (b) {
          maxPkg = Number(b.remaining_package_quantity || 0)
          batchId = b.batch_id || undefined
        }
      }

      if (qty > maxPkg + 1e-4) {
        setFormError(`Requested quantity (${qty}) for ${prod.product_name} exceeds remaining returnable quantity (${maxPkg}).`)
        return
      }

      const running = (totalByProd.get(prod.product_id) || 0) + qty
      if (running > Number(prod.remaining_package_quantity || 0) + 1e-4) {
        setFormError(`Total requested quantity for ${prod.product_name} exceeds remaining returnable quantity (${prod.remaining_package_quantity}).`)
        return
      }
      totalByProd.set(prod.product_id, running)

      payloadLines.push({
        product_id: prod.product_id,
        batch_id: batchId,
        batch_number: l.batchNumber || undefined,
        requested_package_quantity: qty,
        reason: l.lineReason.trim() || undefined,
      })
    }

    if (payloadLines.length === 0) {
      setFormError('Add at least one eligible product to return.')
      return
    }

    setSubmitting(true)
    setFormError(null)
    try {
      const created = await returnApi.createReturn({
        customer_type: selectedCustomer.customer_type,
        customer_id: selectedCustomer.customer_id,
        reason: composedReason,
        notes: notes.trim() || undefined,
        idempotency_key: idempotencyKey,
        lines: payloadLines,
      })
      showSuccessToast(`Return request ${created.return_number} submitted (Pending Approval)`)
      setReasonDetail('')
      setNotes('')
      setDraftLines([{ key: makeLineKey(), productId: '', batchNumber: '', quantity: '', lineReason: '' }])
      setSubmittedReturn(created)
      onCreated(created)
    } catch (err: any) {
      const msg = err?.message || 'Failed to submit return request.'
      setFormError(msg)
      showErrorToast(msg)
    } finally {
      setSubmitting(false)
    }
  }

  const modalFooter = submittedReturn ? (
    <div className="pr-footer-actions">
      <Button type="button" onClick={onClose}>
        Done
      </Button>
    </div>
  ) : (
    <div className="pr-footer-actions">
      <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
        Cancel
      </Button>
      <Button type="submit" disabled={!canSubmit}>
        <RotateCcw size={14} />
        {submitting ? 'Submitting...' : 'Submit Return Request'}
      </Button>
    </div>
  )

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title="New Physical Return Request"
      description="Create a product-based physical return from eligible issued customer sales."
      size="xl"
      isForm={!submittedReturn}
      onSubmit={submittedReturn ? undefined : handleSubmit}
      error={formError}
      closeDisabled={submitting}
      isDirty={hasUnsavedChanges}
      footer={modalFooter}
    >
      {submittedReturn ? (
        <div className="pr-success-box">
          <CheckCircle2 size={20} style={{ color: 'var(--green-text, #10b981)', flexShrink: 0, marginTop: '2px' }} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <div style={{ fontWeight: 700, fontSize: '14px', color: 'var(--heading-text)' }}>
              Return Request Submitted: {submittedReturn.return_number}
            </div>
            <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>
              Status: <strong style={{ color: 'var(--heading-text)' }}>Pending Approval</strong> — No stock balances or credit notes were modified.
            </div>
          </div>
        </div>
      ) : (
        <div className="pr-form">
          {/* A. Customer Information */}
          <section className="pr-section" aria-labelledby="pr-customer-heading">
            <div className="pr-section-header">
              <div>
                <h3 id="pr-customer-heading" className="pr-section-title">
                  Customer Information <span className="pr-required">*</span>
                </h3>
                <p className="pr-section-desc">
                  Choose the distributor or healthcare organization returning goods.
                </p>
              </div>
            </div>

            <div className="pr-customer-grid">
              <div className="pr-field">
                <label htmlFor="pr-customer-search" className="pr-label">
                  Customer Search
                </label>
                <input
                  id="pr-customer-search"
                  type="search"
                  value={customerSearch}
                  disabled={loadingCustomers || customers.length === 0 || submitting}
                  onChange={(e) => handleCustomerSearchChange(e.target.value)}
                  placeholder="Filter by customer name..."
                  className="pr-control"
                />
              </div>

              <div className="pr-field">
                <label htmlFor="pr-customer-select" className="pr-label">
                  Eligible Customer <span className="pr-required">*</span>
                </label>
                <select
                  id="pr-customer-select"
                  value={selectedCustomerKey}
                  onChange={(e) => setSelectedCustomerKey(e.target.value)}
                  disabled={loadingCustomers || customers.length === 0 || submitting}
                  className="pr-control"
                >
                  {loadingCustomers ? (
                    <option value="">Loading eligible customers...</option>
                  ) : customers.length === 0 ? (
                    <option value="">No eligible customers available</option>
                  ) : filteredCustomers.length === 0 ? (
                    <option value="">No customers match your search</option>
                  ) : (
                    filteredCustomers.map((c) => (
                      <option key={`${c.customer_type}:${c.customer_id}`} value={`${c.customer_type}:${c.customer_id}`}>
                        [{c.customer_type === 'hco' ? 'HCO' : 'Distributor'}] {c.customer_name}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>

            {loadError && (
              <div className="pr-inline-error" role="alert">
                <AlertCircle size={15} />
                <span>{loadError}</span>
              </div>
            )}

            {!loadingCustomers && !loadError && customers.length === 0 && (
              <div className="pr-inline-notice">
                <Info size={15} style={{ flexShrink: 0 }} />
                <span>No customers currently have eligible issued sales with remaining returnable quantities.</span>
              </div>
            )}
          </section>

          {/* B. Returned Products */}
          <section className="pr-section" aria-labelledby="pr-products-heading">
            <div className="pr-section-header">
              <div>
                <h3 id="pr-products-heading" className="pr-section-title">
                  Returned Products <span className="pr-required">*</span>
                </h3>
                <p className="pr-section-desc">
                  Add one or more products previously sold to the selected customer via eligible issued invoices.
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={handleAddLine}
                disabled={productsDisabled}
                style={{ height: '34px', padding: '0 12px', fontSize: '12.5px' }}
              >
                <Plus size={14} />
                Add Product
              </Button>
            </div>

            {loadingProducts && (
              <div className="pr-inline-notice">
                Loading eligible products for {selectedCustomer?.customer_name}...
              </div>
            )}

            {productsError && (
              <div className="pr-inline-error" role="alert">
                <AlertCircle size={15} />
                <span>{productsError}</span>
              </div>
            )}

            {!loadingProducts && !productsError && !selectedCustomer && (
              <div className="pr-inline-notice">
                <Info size={15} style={{ flexShrink: 0 }} />
                <span>Product selection is disabled until an eligible customer is selected.</span>
              </div>
            )}

            {!loadingProducts && !productsError && selectedCustomer && eligibleProducts.length === 0 && (
              <div className="pr-inline-notice">
                <Info size={15} style={{ flexShrink: 0 }} />
                <span>No eligible issued products with remaining returnable quantities were found for this customer.</span>
              </div>
            )}

            {/* Desktop Table */}
            <div className="pr-table-wrap">
              <table className="pr-table">
                <thead>
                  <tr>
                    <th style={{ minWidth: '175px' }}>Product</th>
                    <th style={{ width: '95px' }}>SKU</th>
                    <th className="pr-num" style={{ width: '115px' }}>Remaining Qty</th>
                    <th className="pr-num" style={{ width: '115px' }}>Return Qty</th>
                    <th style={{ minWidth: '165px' }}>Batch</th>
                    <th style={{ width: '60px', textAlign: 'center' }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {draftLines.map((line) => {
                    const prod = productMap.get(line.productId)
                    const selectedBatch = prod?.batches.find((b) => b.batch_number === line.batchNumber)
                    const maxPkg = selectedBatch
                      ? Number(selectedBatch.remaining_package_quantity)
                      : Number(prod?.remaining_package_quantity || 0)
                    const lineErr = lineValidation.get(line.key)

                    return (
                      <tr key={line.key}>
                        <td>
                          <select
                            aria-label="Product"
                            value={line.productId}
                            disabled={productsDisabled}
                            onChange={(e) => {
                              const nextProd = productMap.get(e.target.value)
                              updateLine(line.key, {
                                productId: e.target.value,
                                batchNumber: nextProd && nextProd.batches.length === 1 ? nextProd.batches[0].batch_number : '',
                                quantity: '',
                              })
                            }}
                            className="pr-control"
                          >
                            <option value="">{productsDisabled ? 'No eligible products' : 'Select product...'}</option>
                            {eligibleProducts.map((p) => (
                              <option key={p.product_id} value={p.product_id}>
                                {p.product_name}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <span className="pr-sku">{prod?.product_code || '—'}</span>
                        </td>
                        <td className="pr-num">
                          <span className="pr-rem-qty">{prod ? `${maxPkg.toFixed(2)} pkg` : '—'}</span>
                        </td>
                        <td>
                          <input
                            aria-label="Return Qty"
                            type="number"
                            min="0"
                            max={prod ? maxPkg : undefined}
                            step="any"
                            disabled={!prod || productsDisabled}
                            value={line.quantity}
                            onChange={(e) => updateLine(line.key, { quantity: e.target.value })}
                            placeholder="0"
                            className="pr-control pr-control--num"
                          />
                          {lineErr && <div className="pr-inline-error" style={{ marginTop: '4px' }}>{lineErr}</div>}
                        </td>
                        <td>
                          {prod && prod.batches.length > 0 ? (
                            <select
                              aria-label="Batch"
                              value={line.batchNumber}
                              disabled={productsDisabled}
                              onChange={(e) => updateLine(line.key, { batchNumber: e.target.value })}
                              className="pr-control"
                            >
                              <option value="">Auto-allocate sold batches</option>
                              {prod.batches.map((b) => (
                                <option key={b.batch_number} value={b.batch_number}>
                                  {b.batch_number} ({Number(b.remaining_package_quantity).toFixed(2)})
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="pr-batch-muted">
                              {prod ? 'No traceable batch on source invoice' : '—'}
                            </span>
                          )}
                        </td>
                        <td style={{ textAlign: 'center' }}>
                          <Button
                            type="button"
                            variant="secondary"
                            disabled={productsDisabled || draftLines.length <= 1}
                            onClick={() => handleRemoveLine(line.key)}
                            style={{ height: '38px', width: '38px', padding: 0, justifyContent: 'center' }}
                            title="Remove product"
                            aria-label="Remove product"
                          >
                            <Trash2 size={14} />
                          </Button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile Stacked Cards */}
            <div className="pr-mobile-cards">
              {draftLines.map((line, idx) => {
                const prod = productMap.get(line.productId)
                const selectedBatch = prod?.batches.find((b) => b.batch_number === line.batchNumber)
                const maxPkg = selectedBatch
                  ? Number(selectedBatch.remaining_package_quantity)
                  : Number(prod?.remaining_package_quantity || 0)
                const lineErr = lineValidation.get(line.key)

                return (
                  <div key={line.key} className="pr-mobile-card">
                    <div className="pr-mobile-meta">
                      <span style={{ fontWeight: 700, color: 'var(--heading-text)' }}>Item #{idx + 1}</span>
                      {draftLines.length > 1 && (
                        <Button
                          type="button"
                          variant="secondary"
                          disabled={productsDisabled}
                          onClick={() => handleRemoveLine(line.key)}
                          style={{ height: '30px', padding: '0 8px', fontSize: '12px' }}
                        >
                          <Trash2 size={13} />
                          Remove
                        </Button>
                      )}
                    </div>

                    <div className="pr-field">
                      <label className="pr-label">
                        Product <span className="pr-required">*</span>
                      </label>
                      <select
                        value={line.productId}
                        disabled={productsDisabled}
                        onChange={(e) => {
                          const nextProd = productMap.get(e.target.value)
                          updateLine(line.key, {
                            productId: e.target.value,
                            batchNumber: nextProd && nextProd.batches.length === 1 ? nextProd.batches[0].batch_number : '',
                            quantity: '',
                          })
                        }}
                        className="pr-control"
                      >
                        <option value="">{productsDisabled ? 'No eligible products' : 'Select product...'}</option>
                        {eligibleProducts.map((p) => (
                          <option key={p.product_id} value={p.product_id}>
                            {p.product_name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="pr-mobile-meta">
                      <span>SKU: <span className="pr-sku" style={{ minHeight: 'auto' }}>{prod?.product_code || '—'}</span></span>
                      <span>Remaining: <strong style={{ color: 'var(--text-primary)' }}>{prod ? `${maxPkg.toFixed(2)} pkg` : '—'}</strong></span>
                    </div>

                    <div className="pr-field">
                      <label className="pr-label">
                        Return Qty <span className="pr-required">*</span>
                      </label>
                      <input
                        type="number"
                        min="0"
                        max={prod ? maxPkg : undefined}
                        step="any"
                        disabled={!prod || productsDisabled}
                        value={line.quantity}
                        onChange={(e) => updateLine(line.key, { quantity: e.target.value })}
                        placeholder="0"
                        className="pr-control pr-control--num"
                      />
                      {lineErr && <div className="pr-inline-error">{lineErr}</div>}
                    </div>

                    <div className="pr-field">
                      <label className="pr-label">Batch</label>
                      {prod && prod.batches.length > 0 ? (
                        <select
                          value={line.batchNumber}
                          disabled={productsDisabled}
                          onChange={(e) => updateLine(line.key, { batchNumber: e.target.value })}
                          className="pr-control"
                        >
                          <option value="">Auto-allocate sold batches</option>
                          {prod.batches.map((b) => (
                            <option key={b.batch_number} value={b.batch_number}>
                              {b.batch_number} ({Number(b.remaining_package_quantity).toFixed(2)} pkg)
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="pr-batch-muted">
                          {prod ? 'No traceable batch on source invoice' : '—'}
                        </span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </section>

          {/* C. Return Details */}
          <section className="pr-section" aria-labelledby="pr-details-heading">
            <div>
              <h3 id="pr-details-heading" className="pr-section-title">
                Return Details
              </h3>
              <p className="pr-section-desc">
                Specify the return reason category and any supporting context for approval.
              </p>
            </div>

            <div className="pr-details-grid">
              <div className="pr-field">
                <label htmlFor="pr-reason-category" className="pr-label">
                  Return Reason Category <span className="pr-required">*</span>
                </label>
                <select
                  id="pr-reason-category"
                  value={reasonCategory}
                  disabled={submitting}
                  onChange={(e) => setReasonCategory(e.target.value)}
                  className="pr-control"
                >
                  <option value="">Select return reason category...</option>
                  {REASON_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>

              <div className="pr-field">
                <label htmlFor="pr-reason-detail" className="pr-label">
                  Reason Details {reasonCategory === 'Other' ? <span className="pr-required">*</span> : '(Optional)'}
                </label>
                <input
                  id="pr-reason-detail"
                  type="text"
                  required={reasonCategory === 'Other'}
                  minLength={reasonCategory === 'Other' ? 2 : undefined}
                  disabled={submitting}
                  value={reasonDetail}
                  onChange={(e) => setReasonDetail(e.target.value)}
                  placeholder="Provide specific condition or discrepancy details"
                  className="pr-control"
                />
              </div>
            </div>

            <div className="pr-field">
              <label htmlFor="pr-notes" className="pr-label">
                Notes (Optional)
              </label>
              <input
                id="pr-notes"
                type="text"
                disabled={submitting}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Internal notes for reviewer or warehouse receiving team"
                className="pr-control"
              />
            </div>
          </section>

          {/* Request Summary */}
          <section className="pr-section pr-section--last" aria-label="Request Summary">
            <div className="pr-summary">
              <div className="pr-summary-items">
                <span>
                  <span className="pr-summary-label">Customer: </span>
                  <span className="pr-summary-value">
                    {selectedCustomer ? selectedCustomer.customer_name : 'None selected'}
                  </span>
                </span>
                {validLinesSummary.count > 0 && (
                  <>
                    <span>
                      <span className="pr-summary-label">Selected Products: </span>
                      <span className="pr-summary-value">{validLinesSummary.count}</span>
                    </span>
                    <span>
                      <span className="pr-summary-label">Total Quantity: </span>
                      <span className="pr-summary-value">{validLinesSummary.totalQty.toFixed(2)} pkg</span>
                    </span>
                    {validLinesSummary.estimatedTotal > 0 && (
                      <span>
                        <span className="pr-summary-label">Estimated Value: </span>
                        <span className="pr-summary-value">{formatCurrency(validLinesSummary.estimatedTotal)}</span>
                      </span>
                    )}
                  </>
                )}
              </div>
            </div>
          </section>
        </div>
      )}
    </StandardModal>
  )
}
