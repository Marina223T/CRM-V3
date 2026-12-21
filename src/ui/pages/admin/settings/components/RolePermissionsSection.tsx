'use client'

import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, Lock, Save, ShieldCheck, AlertTriangle } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import {
  fetchRolePermissionConfigs,
  updateRolePermissionConfig,
  type RolePermissionConfigItem,
} from '@/lib/admin/admin-service'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'

export function RolePermissionsSection({ onAction }: { onAction?: (msg: string) => void }) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const { refreshUser } = useAuth()

  const [configs, setConfigs] = useState<RolePermissionConfigItem[]>([])
  const [loading, setLoading] = useState(true)
  const [savingKey, setSavingKey] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchRolePermissionConfigs()
      setConfigs(res.configs)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load role permissions')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void Promise.resolve().then(() => load())
  }, [load])

  const updateLocal = (roleKey: string, patch: Partial<RolePermissionConfigItem>) => {
    setConfigs((prev) => prev.map((c) => (c.role_key === roleKey ? { ...c, ...patch } : c)))
  }

  const togglePage = (roleKey: string, page: string) => {
    setConfigs((prev) =>
      prev.map((c) => {
        if (c.role_key !== roleKey) return c
        const exists = c.pages.includes(page)
        const nextPages = exists ? c.pages.filter((p) => p !== page) : [...c.pages, page]
        return { ...c, pages: nextPages }
      }),
    )
  }

  const handleSave = async (cfg: RolePermissionConfigItem) => {
    setSavingKey(cfg.role_key)
    setError(null)
    setNotice(null)
    try {
      const updated = await updateRolePermissionConfig(cfg.role_key, {
        pages: cfg.pages,
        can_edit_prices: cfg.can_edit_prices,
        can_approve_invoices: cfg.can_approve_invoices,
        can_export: cfg.can_export,
        can_delete_data: cfg.can_delete_data,
        can_transfer_doctor: cfg.can_transfer_doctor,
      })
      setConfigs((prev) => prev.map((c) => (c.role_key === updated.role_key ? updated : c)))
      await refreshUser()
      const msg = isAr
        ? `تم حفظ صلاحيات ${cfg.label} وتحديث الجلسات`
        : `Saved permissions for ${cfg.label} and refreshed active sessions`
      setNotice(msg)
      onAction?.(msg)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save role permissions')
    } finally {
      setSavingKey(null)
    }
  }

  if (loading) {
    return (
      <div style={{ padding: '24px', color: 'var(--text-muted, #64748b)' }}>
        {isAr ? 'جاري تحميل إعدادات الصلاحيات...' : 'Loading centralized role permissions...'}
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: '16px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        <ShieldCheck style={{ width: '20px', height: '20px', color: '#2563eb' }} />
        <div>
          <h2 style={{ margin: 0, fontSize: '18px' }}>
            {isAr ? 'إدارة الصلاحيات المركزية للأدوار' : 'Centralized Role & Manager Permissions'}
          </h2>
          <p style={{ margin: '2px 0 0', fontSize: '13px', color: 'var(--text-muted, #64748b)' }}>
            {isAr
              ? 'يتشارك مدير الخط الأول (FLM) ومدير وحدة الأعمال (BUM) في نفس الصلاحيات الوظيفية مع الحفاظ على نطاق البيانات لكل مدير.'
              : 'FLM and BUM share one unified functional permission configuration while keeping their organizational data scopes distinct.'}
          </p>
        </div>
      </div>

      {error && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(220,38,38,0.08)', color: '#b91c1c', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <AlertTriangle style={{ width: '16px', height: '16px' }} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div style={{ padding: '10px 14px', borderRadius: '8px', background: 'rgba(22,163,74,0.08)', color: '#15803d', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <CheckCircle2 style={{ width: '16px', height: '16px' }} />
          <span>{notice}</span>
        </div>
      )}

      {configs.map((cfg) => {
        const canTransferCeiling = cfg.ceilings.can_transfer_doctor !== false
        const canExportCeiling = cfg.ceilings.can_export !== false
        return (
          <div
            key={cfg.role_key}
            style={{
              padding: '18px',
              borderRadius: '12px',
              border: '1px solid var(--border-subtle, #e2e8f0)',
              background: 'var(--surface-card, #ffffff)',
              display: 'grid',
              gap: '14px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
              <div>
                <strong style={{ fontSize: '15px' }}>{cfg.label}</strong>
                <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>
                  role_key: <code>{cfg.role_key}</code>
                </div>
              </div>
              <Button
                variant="primary"
                onClick={() => void handleSave(cfg)}
                disabled={savingKey === cfg.role_key}
              >
                <Save style={{ width: '14px', height: '14px' }} />
                {savingKey === cfg.role_key ? (isAr ? 'جاري الحفظ...' : 'Saving...') : isAr ? 'حفظ الصلاحيات' : 'Save Role Permissions'}
              </Button>
            </div>

            <div style={{ display: 'flex', gap: '18px', flexWrap: 'wrap' }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', opacity: canTransferCeiling ? 1 : 0.55 }}>
                <input
                  type="checkbox"
                  checked={cfg.can_transfer_doctor}
                  disabled={!canTransferCeiling}
                  onChange={(e) => updateLocal(cfg.role_key, { can_transfer_doctor: e.target.checked })}
                />
                <span>{isAr ? 'نقل الأطباء (Transfer Doctor)' : 'Transfer Doctor'}</span>
                {!canTransferCeiling && <Lock style={{ width: '12px', height: '12px' }} />}
              </label>

              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '13px', opacity: canExportCeiling ? 1 : 0.55 }}>
                <input
                  type="checkbox"
                  checked={cfg.can_export}
                  disabled={!canExportCeiling}
                  onChange={(e) => updateLocal(cfg.role_key, { can_export: e.target.checked })}
                />
                <span>{isAr ? 'تصدير التقارير' : 'Export Data'}</span>
                {!canExportCeiling && <Lock style={{ width: '12px', height: '12px' }} />}
              </label>
            </div>

            <div>
              <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted, #64748b)', marginBottom: '8px' }}>
                {isAr ? 'الصفحات المسموح بها' : 'Allowed Pages'}
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                {cfg.allowed_pages.map((page) => {
                  const active = cfg.pages.includes(page)
                  return (
                    <button
                      key={page}
                      type="button"
                      onClick={() => togglePage(cfg.role_key, page)}
                      style={{
                        padding: '5px 10px',
                        borderRadius: '999px',
                        fontSize: '12px',
                        cursor: 'pointer',
                        border: active ? '1px solid #2563eb' : '1px solid var(--border-subtle, #cbd5e1)',
                        background: active ? 'rgba(37, 99, 235, 0.1)' : 'transparent',
                        color: active ? '#1d4ed8' : 'inherit',
                      }}
                    >
                      {page}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}
