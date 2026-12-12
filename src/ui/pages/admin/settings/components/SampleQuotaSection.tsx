'use client'

import { useState, useEffect, useCallback } from 'react'
import {
  Boxes,
  ShieldAlert,
  Plus,
  CheckCircle2,
  AlertTriangle,
  Search,
  RefreshCw,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useAuth } from '@/lib/auth/AuthProvider'
import { visitService, type QuotaPolicyItem } from '@/lib/visits/visit-service'
import { crmService, type ClientUnifiedItem } from '@/lib/crm/crm-service'
import { productService, type ProductItem } from '@/lib/products/product-service'

export function SampleQuotaSection() {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [policies, setPolicies] = useState<QuotaPolicyItem[]>([])
  const [doctors, setDoctors] = useState<ClientUnifiedItem[]>([])
  const [products, setProducts] = useState<ProductItem[]>([])
  const [loading, setLoading] = useState(true)

  const [activeTab, setActiveTab] = useState<'policies' | 'overrides'>('policies')
  const [searchTerm, setSearchTerm] = useState('')
  const [isAddOpen, setIsAddOpen] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  // Add policy form state
  const [selectedDoctorId, setSelectedDoctorId] = useState('')
  const [selectedProductId, setSelectedProductId] = useState('')
  const [allowedQty, setAllowedQty] = useState(20)
  const [periodType, setPeriodType] = useState<'monthly' | 'quarterly' | 'semiannual'>('monthly')

  const loadData = useCallback(async () => {
    try {
      setLoading(true)
      setErrorMsg(null)
      const [policiesRes, docsRes, prodsRes] = await Promise.all([
        visitService.fetchQuotaPolicies(),
        crmService.fetchUnifiedClients({ category: 'hcp' }),
        productService.fetchProducts({ activeOnly: true }),
      ])
      setPolicies(policiesRes.items || [])
      setDoctors(docsRes.items || [])
      setProducts(prodsRes.items || [])

      if (docsRes.items && docsRes.items.length > 0 && !selectedDoctorId) {
        setSelectedDoctorId(docsRes.items[0].id)
      }
      if (prodsRes.items && prodsRes.items.length > 0 && !selectedProductId) {
        setSelectedProductId(prodsRes.items[0].id)
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to load doctor quotas from database.')
    } finally {
      setLoading(false)
    }
  }, [selectedDoctorId, selectedProductId])

  useEffect(() => {
    loadData()
  }, [loadData])

  const handleAddPolicy = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setSuccessMsg(null)

    if (!selectedDoctorId || !selectedProductId) {
      setErrorMsg(isAr ? 'يرجى اختيار الطبيب والصنف' : 'Please select both doctor and product.')
      return
    }

    try {
      setIsSubmitting(true)
      await visitService.createQuotaPolicy({
        hcp_id: selectedDoctorId,
        product_id: selectedProductId,
        allowed_quantity: Number(allowedQty),
        period_type: periodType,
        period_start: new Date().toISOString(),
      })
      setSuccessMsg(isAr ? 'تم حفظ حصة الطبيب بنجاح في قاعدة البيانات' : 'Doctor quota policy saved successfully in PostgreSQL.')
      setIsAddOpen(false)
      await loadData()
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to create quota policy.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const filteredPolicies = policies.filter((p) => {
    if (!searchTerm) return true
    const term = searchTerm.toLowerCase()
    return (
      (p.hcp_name || p.hcp_id).toLowerCase().includes(term) ||
      (p.product_name || p.product_id).toLowerCase().includes(term)
    )
  })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Sub Tabs */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button
            type="button"
            onClick={() => setActiveTab('policies')}
            style={{
              padding: '8px 16px',
              borderRadius: '20px',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              border: activeTab === 'policies' ? 'none' : '1px solid var(--border-soft)',
              background: activeTab === 'policies' ? 'var(--navy-primary, #0284c7)' : 'var(--surface-raised)',
              color: activeTab === 'policies' ? '#fff' : 'var(--body-text)',
            }}
          >
            {isAr ? 'حصص الأطباء المعتمدة' : 'Doctor Quota Policies'} ({policies.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('overrides')}
            style={{
              padding: '8px 16px',
              borderRadius: '20px',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              border: activeTab === 'overrides' ? 'none' : '1px solid var(--border-soft)',
              background: activeTab === 'overrides' ? 'var(--navy-primary, #0284c7)' : 'var(--surface-raised)',
              color: activeTab === 'overrides' ? '#fff' : 'var(--body-text)',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            {isAr ? 'طلبات التجاوز الاستثنائية' : 'Quota Overrides'}
          </button>
        </div>

        {activeTab === 'policies' && isAdmin && (
          <button
            type="button"
            onClick={() => setIsAddOpen(!isAddOpen)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '8px 16px',
              borderRadius: '8px',
              background: 'var(--navy-primary, #0284c7)',
              color: '#fff',
              fontSize: '13px',
              fontWeight: 600,
              border: 'none',
              cursor: 'pointer',
            }}
          >
            <Plus size={16} />
            {isAr ? 'إضافة حصة طبيب جديدة' : 'Add Doctor Quota'}
          </button>
        )}
      </div>

      {/* Alerts */}
      {errorMsg && (
        <div style={{ padding: '12px 16px', borderRadius: '8px', background: '#fee2e2', color: '#991b1b', fontSize: '13px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle size={16} />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={loadData}
            style={{ background: 'transparent', border: 'none', color: '#991b1b', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px', fontSize: '12px' }}
          >
            <RefreshCw size={12} /> {isAr ? 'إعادة المحاولة' : 'Retry'}
          </button>
        </div>
      )}
      {successMsg && (
        <div style={{ padding: '12px 16px', borderRadius: '8px', background: '#dcfce7', color: '#166534', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <CheckCircle2 size={16} />
          {successMsg}
        </div>
      )}

      {/* Add Policy Form Drawer / Panel */}
      {isAddOpen && (
        <form
          onSubmit={handleAddPolicy}
          style={{
            background: 'var(--surface-raised)',
            padding: '20px',
            borderRadius: '12px',
            border: '1px solid var(--border-soft)',
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
          }}
        >
          <h4 style={{ margin: 0, fontSize: '15px', fontWeight: 600, color: 'var(--heading-text)' }}>
            {isAr ? 'تحديد حصة عينات للطبيب حسب الصنف' : 'Configure Product Quota for Doctor'}
          </h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
            <div>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                {isAr ? 'الطبيب' : 'Doctor'}
              </label>
              <select
                value={selectedDoctorId}
                onChange={(e) => setSelectedDoctorId(e.target.value)}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface)' }}
                required
              >
                {doctors.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} {c.specialty ? `(${c.specialty})` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                {isAr ? 'الصنف الدوائي' : 'Product'}
              </label>
              <select
                value={selectedProductId}
                onChange={(e) => setSelectedProductId(e.target.value)}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface)' }}
                required
              >
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                {isAr ? 'الكمية المسموحة' : 'Allowed Units'}
              </label>
              <input
                type="number"
                min="1"
                value={allowedQty}
                onChange={(e) => setAllowedQty(Number(e.target.value))}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface)' }}
                required
              />
            </div>
            <div>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                {isAr ? 'فترة الحصة' : 'Quota Period'}
              </label>
              <select
                value={periodType}
                onChange={(e) => setPeriodType(e.target.value as any)}
                style={{ width: '100%', padding: '8px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface)' }}
              >
                <option value="monthly">{isAr ? 'شهرياً' : 'Monthly'}</option>
                <option value="quarterly">{isAr ? 'كل 3 أشهر (ربع سنوي)' : 'Quarterly'}</option>
                <option value="semiannual">{isAr ? 'كل 6 أشهر (نصف سنوي)' : 'Semi-annual'}</option>
              </select>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', marginTop: '8px' }}>
            <button
              type="button"
              onClick={() => setIsAddOpen(false)}
              style={{ padding: '8px 16px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'transparent', cursor: 'pointer' }}
            >
              {isAr ? 'إلغاء' : 'Cancel'}
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              style={{ padding: '8px 16px', borderRadius: '6px', border: 'none', background: 'var(--navy-primary, #0284c7)', color: '#fff', fontWeight: 600, cursor: 'pointer' }}
            >
              {isSubmitting ? (isAr ? 'جارٍ الحفظ...' : 'Saving...') : (isAr ? 'حفظ الحصة' : 'Save Quota')}
            </button>
          </div>
        </form>
      )}

      {/* Policies View */}
      {activeTab === 'policies' && (
        <div style={{ background: 'var(--surface-raised)', borderRadius: '12px', border: '1px solid var(--border-soft)', overflow: 'hidden' }}>
          <div style={{ padding: '16px', borderBottom: '1px solid var(--border-soft)', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Search size={16} color="var(--muted-text)" />
            <input
              type="text"
              placeholder={isAr ? 'البحث عن طبيب أو صنف...' : 'Filter by doctor or product...'}
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              style={{ border: 'none', background: 'transparent', outline: 'none', width: '100%', fontSize: '13px' }}
            />
          </div>
          {loading ? (
            <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
              {isAr ? 'جارٍ تحميل الحصص من قاعدة البيانات...' : 'Loading doctor quota policies from database...'}
            </div>
          ) : filteredPolicies.length === 0 ? (
            <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
              {isAr ? 'لا توجد حصص محددة حالياً' : 'No doctor quota policies found.'}
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
                <thead>
                  <tr style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border-soft)', textAlign: isAr ? 'right' : 'left' }}>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'الطبيب' : 'Doctor'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'الصنف' : 'Product'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'الحصة المسموحة' : 'Allowed Quota'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'المستهلك' : 'Consumed'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'المتبقي' : 'Remaining'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'الفترة' : 'Period'}</th>
                    <th style={{ padding: '12px 16px', color: 'var(--muted-text)', fontWeight: 600 }}>{isAr ? 'الحالة' : 'Status'}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPolicies.map((p) => (
                    <tr key={p.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                      <td style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--heading-text)' }}>
                        {p.hcp_name || p.hcp_id}
                      </td>
                      <td style={{ padding: '12px 16px' }}>{p.product_name || p.product_id}</td>
                      <td style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--heading-text)' }}>
                        {p.allowed_quantity} {p.base_unit || (isAr ? 'وحدة' : 'units')}
                      </td>
                      <td style={{ padding: '12px 16px', color: 'var(--ocean, #0284c7)', fontWeight: 600 }}>
                        {p.consumed_quantity} ({p.consumed_pct}%)
                      </td>
                      <td style={{ padding: '12px 16px', fontWeight: 600, color: p.remaining_quantity <= 5 ? '#ef4444' : '#16a34a' }}>
                        {p.remaining_quantity}
                      </td>
                      <td style={{ padding: '12px 16px', textTransform: 'capitalize' }}>{p.period_type}</td>
                      <td style={{ padding: '12px 16px' }}>
                        <span
                          style={{
                            display: 'inline-block',
                            padding: '2px 8px',
                            borderRadius: '12px',
                            fontSize: '11px',
                            fontWeight: 600,
                            background: p.status === 'active' ? 'rgba(16, 185, 129, 0.15)' : 'var(--surface-raised)',
                            color: p.status === 'active' ? '#16a34a' : 'var(--muted-text)',
                          }}
                        >
                          {p.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Overrides View */}
      {activeTab === 'overrides' && (
        <div style={{ background: 'var(--surface-raised)', borderRadius: '12px', border: '1px solid var(--border-soft)', overflow: 'hidden' }}>
          <div style={{ padding: '16px', borderBottom: '1px solid var(--border-soft)' }}>
            <h4 style={{ margin: 0, fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {isAr ? 'سجل طلبات تجاوز الحصة الإدارية' : 'Administrative Quota Overrides Queue'}
            </h4>
          </div>
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
            {isAr ? 'لا توجد طلبات تجاوز معلقة حالياً' : 'No pending quota override requests in PostgreSQL.'}
          </div>
        </div>
      )}
    </div>
  )
}
