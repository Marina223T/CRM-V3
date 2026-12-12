import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { useT } from '@/lib/i18n'

export type ModalSize = 'sm' | 'md' | 'lg' | 'xl'

export interface ModalProps {
  isOpen?: boolean
  onClose: () => void
  children: ReactNode
  className?: string
  size?: ModalSize
  closeOnBackdrop?: boolean
  closeOnEscape?: boolean
}

export function Modal({
  isOpen = true,
  onClose,
  children,
  className = '',
  size = 'md',
  closeOnBackdrop = true,
  closeOnEscape = true,
}: ModalProps) {
  useEffect(() => {
    if (!isOpen || !closeOnEscape) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, closeOnEscape, onClose])

  if (!isOpen) return null

  return (
    <div
      className="modal-backdrop modal-backdrop--centered"
      onClick={closeOnBackdrop ? onClose : undefined}
    >
      <div
        role="dialog"
        aria-modal="true"
        className={`command-palette std-modal--${size} ${className}`.trim()}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  )
}

export interface StandardModalProps {
  isOpen?: boolean
  onClose: () => void
  title: ReactNode
  description?: ReactNode
  kicker?: ReactNode
  headerExtra?: ReactNode
  children: ReactNode
  footer?: ReactNode
  error?: string | null
  size?: ModalSize
  className?: string
  isForm?: boolean
  onSubmit?: (e: React.FormEvent<HTMLFormElement>) => void
  closeDisabled?: boolean
  closeOnBackdrop?: boolean
  closeOnEscape?: boolean
  bodyStyle?: React.CSSProperties
  bodyClassName?: string
}

/**
 * Unified centered modal aligned to the Edit Target design reference:
 * fixed header, scrollable body with validation alert slot, and fixed footer.
 */
export function StandardModal({
  isOpen = true,
  onClose,
  title,
  description,
  kicker,
  headerExtra,
  children,
  footer,
  error,
  size = 'md',
  className = '',
  isForm = false,
  onSubmit,
  closeDisabled = false,
  closeOnBackdrop = true,
  closeOnEscape = true,
  bodyStyle,
  bodyClassName = '',
}: StandardModalProps) {
  const { lang } = useT()

  const shellContent = (
    <>
      <div className="std-modal-header">
        <div style={{ minWidth: 0, flex: 1 }}>
          {(kicker || headerExtra) && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '4px' }}>
              {kicker && <span className="std-modal-kicker" style={{ marginBottom: 0 }}>{kicker}</span>}
              {headerExtra}
            </div>
          )}
          <h2 className="std-modal-title">{title}</h2>
          {description && <p className="std-modal-desc">{description}</p>}
        </div>
        <button
          type="button"
          className="std-modal-close"
          onClick={closeDisabled ? undefined : onClose}
          disabled={closeDisabled}
          aria-label={lang === 'ar' ? 'إغلاق' : 'Close'}
        >
          <X size={18} />
        </button>
      </div>

      <div className={`std-modal-body ${bodyClassName}`.trim()} style={bodyStyle}>
        {error && (
          <div role="alert" className="std-modal-error">
            {error}
          </div>
        )}
        {children}
      </div>

      {footer !== undefined && footer !== null && (
        <div className="std-modal-footer">
          {footer}
        </div>
      )}
    </>
  )

  return (
    <Modal
      isOpen={isOpen}
      onClose={closeDisabled ? () => {} : onClose}
      size={size}
      className={className}
      closeOnBackdrop={closeDisabled ? false : closeOnBackdrop}
      closeOnEscape={closeDisabled ? false : closeOnEscape}
    >
      {isForm || onSubmit ? (
        <form onSubmit={onSubmit} className="std-modal-shell">
          {shellContent}
        </form>
      ) : (
        <div className="std-modal-shell">
          {shellContent}
        </div>
      )}
    </Modal>
  )
}
