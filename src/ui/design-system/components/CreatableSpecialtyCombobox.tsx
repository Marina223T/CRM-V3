'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Plus, Search } from 'lucide-react'
import { crmService, type SpecialtyItem } from '@/lib/crm/crm-service'
import { useT } from '@/lib/i18n'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

function normalizeSpecialty(s: string): string {
  return s.trim().replace(/\s+/g, ' ').toLowerCase()
}

export interface CreatableSpecialtyComboboxProps {
  value: string
  onChange: (specialtyName: string, specialtyId?: string) => void
  disabled?: boolean
  placeholder?: string
}

export function CreatableSpecialtyCombobox({
  value,
  onChange,
  disabled = false,
  placeholder,
}: CreatableSpecialtyComboboxProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [specialties, setSpecialties] = useState<SpecialtyItem[]>([])
  const [loading, setLoading] = useState(false)
  const [creating, setCreating] = useState(false)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const containerRef = useRef<HTMLDivElement>(null)

  const loadSpecialties = async () => {
    setLoading(true)
    try {
      const items = await crmService.fetchSpecialties(true)
      setSpecialties(items)
    } catch {
      // keep existing list
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void Promise.resolve().then(() => loadSpecialties())
  }, [])

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  const filtered = useMemo(() => {
    const q = normalizeSpecialty(query)
    if (!q) return specialties
    return specialties.filter(
      (s) =>
        normalizeSpecialty(s.name).includes(q) ||
        (s.name_ar && normalizeSpecialty(s.name_ar).includes(q)),
    )
  }, [specialties, query])

  const exactMatch = useMemo(() => {
    const q = normalizeSpecialty(query)
    if (!q) return true
    return specialties.some((s) => normalizeSpecialty(s.name) === q)
  }, [specialties, query])

  const handleSelect = (item: SpecialtyItem) => {
    onChange(item.name, item.id)
    setOpen(false)
    setQuery('')
  }

  const handleCreate = async () => {
    const clean = query.trim().replace(/\s+/g, ' ')
    if (!clean || creating) return
    setCreating(true)
    try {
      const created = await crmService.createSpecialty({ name: clean })
      setSpecialties((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      onChange(created.name, created.id)
      setOpen(false)
      setQuery('')
      showSuccessToast(isAr ? `تمت إضافة التخصص "${created.name}"` : `Added specialty "${created.name}"`)
    } catch (err) {
      showErrorToast(err instanceof Error ? err.message : 'Failed to create specialty')
    } finally {
      setCreating(false)
    }
  }

  return (
    <div ref={containerRef} style={{ position: 'relative', width: '100%' }}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => !disabled && setOpen((v) => !v)}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '8px 10px',
          borderRadius: '8px',
          border: '1px solid var(--border-subtle, #cbd5e1)',
          background: disabled ? 'var(--surface-muted, #f1f5f9)' : 'var(--surface-card, #ffffff)',
          fontSize: '14px',
          textAlign: isAr ? 'right' : 'left',
          cursor: disabled ? 'not-allowed' : 'pointer',
        }}
      >
        <span>{value || placeholder || (isAr ? 'اختر التخصص...' : 'Select specialty...')}</span>
        <ChevronDown size={14} />
      </button>

      {open && !disabled && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 4px)',
            left: 0,
            right: 0,
            zIndex: 60,
            background: 'var(--surface-card, #ffffff)',
            border: '1px solid var(--border-subtle, #cbd5e1)',
            borderRadius: '10px',
            boxShadow: '0 10px 25px rgba(15, 23, 42, 0.14)',
            padding: '8px',
            display: 'grid',
            gap: '6px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '4px 8px', borderRadius: '6px', border: '1px solid var(--border-subtle, #e2e8f0)' }}>
            <Search size={14} />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={isAr ? 'ابحث أو أضف تخصصاً جديداً...' : 'Search or type new specialty...'}
              style={{ border: 'none', outline: 'none', width: '100%', fontSize: '13px', background: 'transparent' }}
            />
          </div>

          <div style={{ maxHeight: '190px', overflowY: 'auto', display: 'grid', gap: '2px' }}>
            {loading && specialties.length === 0 ? (
              <div style={{ padding: '8px', fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>
                {isAr ? 'جاري التحميل...' : 'Loading...'}
              </div>
            ) : (
              filtered.map((s) => {
                const selected = normalizeSpecialty(s.name) === normalizeSpecialty(value)
                return (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => handleSelect(s)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '7px 8px',
                      borderRadius: '6px',
                      border: 'none',
                      background: selected ? 'rgba(37, 99, 235, 0.1)' : 'transparent',
                      cursor: 'pointer',
                      fontSize: '13px',
                      textAlign: isAr ? 'right' : 'left',
                    }}
                  >
                    <span>{isAr && s.name_ar ? s.name_ar : s.name}</span>
                    {selected && <Check size={14} color="#2563eb" />}
                  </button>
                )
              })
            )}

            {!exactMatch && query.trim().length > 0 && (
              <button
                type="button"
                onClick={() => void handleCreate()}
                disabled={creating}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '8px',
                  borderRadius: '6px',
                  border: '1px dashed #2563eb',
                  background: 'rgba(37, 99, 235, 0.06)',
                  color: '#1d4ed8',
                  cursor: 'pointer',
                  fontSize: '13px',
                  fontWeight: 600,
                }}
              >
                <Plus size={14} />
                {creating
                  ? isAr ? 'جاري الإضافة...' : 'Adding...'
                  : isAr ? `إضافة تخصص "${query.trim()}"` : `Add "${query.trim()}"`}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
