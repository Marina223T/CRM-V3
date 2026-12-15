import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Plus, Search } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { emitDataChanged, onDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

function getCsrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {}
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? { 'X-CSRF-Token': decodeURIComponent(match[1]) } : {}
}

export interface ApiRegion {
  id: string
  name: string
  name_ar?: string | null
}

function normalizeRegion(s: string): string {
  return s.trim().replace(/\s+/g, ' ').toLowerCase()
}

export interface CreatableRegionComboboxProps {
  value: string
  onChange: (regionName: string) => void
  disabled?: boolean
  placeholder?: string
  testId?: string
}

export function CreatableRegionCombobox({
  value,
  onChange,
  disabled = false,
  placeholder,
  testId = 'region-combobox',
}: CreatableRegionComboboxProps) {
  const { lang } = useT()
  const [regions, setRegions] = useState<ApiRegion[]>([])
  const [loading, setLoading] = useState(false)
  const [creating, setCreating] = useState(false)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const containerRef = useRef<HTMLDivElement>(null)

  const loadRegions = async () => {
    try {
      const res = await fetch(`${API_BASE}/crm/regions`, { credentials: 'include' })
      if (res.ok) {
        const data = await res.json()
        setRegions(Array.isArray(data.items) ? data.items : [])
      }
    } catch {
      // keep existing list
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    fetch(`${API_BASE}/crm/regions`, { credentials: 'include' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data && Array.isArray(data.items)) {
          setRegions(data.items)
        }
      })
      .catch(() => {})
    const unsub = onDataChanged(['regions'], () => {
      void loadRegions()
    })
    return () => {
      active = false
      unsub()
    }
  }, [])

  useEffect(() => {
    if (!open) return
    const handleDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleDocClick)
    return () => document.removeEventListener('mousedown', handleDocClick)
  }, [open])

  const filtered = useMemo(() => {
    const q = normalizeRegion(query)
    if (!q) return regions
    return regions.filter(
      (r) =>
        normalizeRegion(r.name).includes(q) ||
        (r.name_ar ? normalizeRegion(r.name_ar).includes(q) : false),
    )
  }, [regions, query])

  const cleanedQuery = query.trim().replace(/\s+/g, ' ')
  const exactMatch = useMemo(() => {
    const q = normalizeRegion(cleanedQuery)
    if (!q) return true
    return regions.some((r) => normalizeRegion(r.name) === q)
  }, [regions, cleanedQuery])

  const handleSelect = (regionName: string) => {
    onChange(regionName)
    setQuery('')
    setOpen(false)
  }

  const handleCreate = async () => {
    if (!cleanedQuery || creating) return
    setCreating(true)
    try {
      const res = await fetch(`${API_BASE}/crm/regions`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
        body: JSON.stringify({ name: cleanedQuery }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Failed to add region')
      }
      const created: ApiRegion = await res.json()
      setRegions((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      onChange(created.name)
      emitDataChanged('regions')
      showSuccessToast(lang === 'ar' ? `تمت إضافة المنطقة "${created.name}"` : `Added region "${created.name}"`)
      setQuery('')
      setOpen(false)
    } catch (err) {
      showErrorToast(err, lang === 'ar' ? 'فشل إضافة المنطقة' : 'Failed to add region')
    } finally {
      setCreating(false)
    }
  }

  return (
    <div ref={containerRef} style={{ position: 'relative', width: '100%' }} data-testid={testId}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => !disabled && setOpen((o) => !o)}
        data-testid={`${testId}-trigger`}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '8px',
          padding: '8px 12px',
          borderRadius: '8px',
          border: '1px solid var(--border-soft)',
          background: 'var(--surface-raised)',
          color: value ? 'var(--heading-text)' : 'var(--muted-text)',
          fontSize: '13px',
          textAlign: 'start',
          cursor: disabled ? 'not-allowed' : 'pointer',
        }}
      >
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {value || placeholder || (lang === 'ar' ? 'اختر أو أضف منطقة...' : 'Select or add region...')}
        </span>
        <ChevronDown size={15} style={{ flexShrink: 0, opacity: 0.7 }} />
      </button>

      {open && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 4px)',
            left: 0,
            right: 0,
            zIndex: 80,
            background: 'var(--surface-raised, #fff)',
            border: '1px solid var(--border-soft)',
            borderRadius: '10px',
            boxShadow: '0 12px 28px rgba(15, 23, 42, 0.14)',
            padding: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '0 8px', border: '1px solid var(--border-soft)', borderRadius: '7px', marginBottom: '6px' }}>
            <Search size={14} style={{ opacity: 0.6, flexShrink: 0 }} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={lang === 'ar' ? 'ابحث أو اكتب منطقة جديدة...' : 'Search or type new region...'}
              data-testid={`${testId}-search`}
              autoFocus
              style={{
                border: 'none',
                outline: 'none',
                background: 'transparent',
                width: '100%',
                padding: '6px 0',
                fontSize: '13px',
                color: 'var(--heading-text)',
              }}
            />
          </div>

          <div style={{ maxHeight: '190px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px' }}>
            {loading && regions.length === 0 ? (
              <div style={{ padding: '8px 10px', fontSize: '12px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? 'جاري التحميل...' : 'Loading regions...'}
              </div>
            ) : (
              filtered.map((r) => {
                const selected = normalizeRegion(r.name) === normalizeRegion(value)
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => handleSelect(r.name)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      width: '100%',
                      padding: '7px 10px',
                      borderRadius: '6px',
                      border: 'none',
                      background: selected ? 'var(--tint-blue, rgba(37,99,235,0.08))' : 'transparent',
                      color: 'var(--heading-text)',
                      fontSize: '13px',
                      cursor: 'pointer',
                      textAlign: 'start',
                    }}
                  >
                    <span>{lang === 'ar' && r.name_ar ? `${r.name} (${r.name_ar})` : r.name}</span>
                    {selected && <Check size={14} />}
                  </button>
                )
              })
            )}

            {cleanedQuery && !exactMatch && (
              <button
                type="button"
                disabled={creating}
                onClick={handleCreate}
                data-testid={`${testId}-add-btn`}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: '6px',
                  border: '1px dashed var(--accent, #2563eb)',
                  background: 'rgba(37, 99, 235, 0.06)',
                  color: 'var(--accent, #2563eb)',
                  fontSize: '13px',
                  fontWeight: 600,
                  cursor: creating ? 'wait' : 'pointer',
                  marginTop: '4px',
                }}
              >
                <Plus size={14} />
                <span>
                  {creating
                    ? (lang === 'ar' ? 'جاري الإضافة...' : 'Adding...')
                    : (lang === 'ar' ? `إضافة "${cleanedQuery}"` : `Add "${cleanedQuery}"`)}
                </span>
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
