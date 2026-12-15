import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'

export interface DrawerProps {
  title: string
  kicker: string
  isOpen?: boolean
  onClose: () => void
  children: ReactNode
  className?: string
  isDirty?: boolean
}

function DrawerInner({
  title,
  kicker,
  onClose,
  children,
  className = '',
  isDirty,
}: Omit<DrawerProps, 'isOpen'>) {
  const [autoDirty, setAutoDirty] = useState(false)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const effectiveDirty = isDirty !== undefined ? isDirty : autoDirty

  const requestClose = useCallback(() => {
    if (effectiveDirty) {
      setConfirmDiscard(true)
      return
    }
    onClose()
  }, [effectiveDirty, onClose])

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (effectiveDirty) {
          e.preventDefault()
          setConfirmDiscard(true)
        } else {
          onClose()
        }
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [effectiveDirty, onClose])

  return (
    <div className="modal-backdrop" data-testid="drawer-backdrop">
      <aside
        className={`side-sheet ${className}`}
        onClick={(e) => e.stopPropagation()}
        onInputCapture={() => setAutoDirty(true)}
        onChangeCapture={() => setAutoDirty(true)}
      >
        {confirmDiscard && (
          <div
            role="alertdialog"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '10px',
              padding: '10px 14px',
              background: 'rgba(245, 158, 11, 0.14)',
              borderBottom: '1px solid rgba(245, 158, 11, 0.4)',
              fontSize: '13px',
              fontWeight: 600,
            }}
          >
            <span>Discard unsaved changes?</span>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button type="button" onClick={() => setConfirmDiscard(false)} style={{ padding: '4px 10px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)', fontSize: '12px', cursor: 'pointer' }}>
                Keep editing
              </button>
              <button type="button" onClick={() => { setConfirmDiscard(false); setAutoDirty(false); onClose() }} style={{ padding: '4px 10px', borderRadius: '6px', border: 'none', background: '#dc2626', color: '#fff', fontSize: '12px', cursor: 'pointer' }}>
                Discard
              </button>
            </div>
          </div>
        )}
        <div className="sheet-head">
          <div>
            <span className="eyebrow">{kicker}</span>
            <h2>{title}</h2>
          </div>
          <button type="button" className="icon-button" onClick={requestClose} aria-label="Close">
            <X />
          </button>
        </div>
        {children}
      </aside>
    </div>
  )
}

export function Drawer({ isOpen = true, ...rest }: DrawerProps) {
  if (!isOpen) return null
  return <DrawerInner {...rest} />
}
