import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { useT } from '@/lib/i18n'

export type ModalSize = 'sm' | 'md' | 'lg' | 'xl'

interface ModalCloseContextValue {
  requestClose: () => void
  isDirty: boolean
}

const ModalCloseContext = createContext<ModalCloseContextValue | null>(null)

export function useModalClose() {
  return useContext(ModalCloseContext)
}

export interface ModalProps {
  isOpen?: boolean
  onClose: () => void
  children: ReactNode
  className?: string
  size?: ModalSize
  closeOnBackdrop?: boolean
  closeOnEscape?: boolean
  isDirty?: boolean
}

function ModalInner({
  onClose,
  children,
  className = '',
  size = 'md',
  closeOnBackdrop = false,
  closeOnEscape = true,
  isDirty,
}: Omit<ModalProps, 'isOpen'>) {
  const { lang } = useT()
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

  const confirmAndClose = useCallback(() => {
    setConfirmDiscard(false)
    setAutoDirty(false)
    onClose()
  }, [onClose])

  useEffect(() => {
    if (!closeOnEscape) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (effectiveDirty) {
          e.preventDefault()
          setConfirmDiscard(true)
          return
        }
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [closeOnEscape, effectiveDirty, onClose])

  return (
    <ModalCloseContext.Provider value={{ requestClose, isDirty: effectiveDirty }}>
      <div
        className="modal-backdrop modal-backdrop--centered"
        data-testid="modal-backdrop"
        onClick={closeOnBackdrop ? requestClose : undefined}
      >
        <div
          role="dialog"
          aria-modal="true"
          className={`command-palette std-modal--${size} ${className}`.trim()}
          onClick={(e) => e.stopPropagation()}
          onInputCapture={() => setAutoDirty(true)}
          onChangeCapture={() => setAutoDirty(true)}
        >
          {confirmDiscard && (
            <div
              role="alertdialog"
              aria-label={lang === 'ar' ? 'تجاهل التغييرات؟' : 'Discard changes?'}
              data-testid="discard-changes-banner"
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '12px',
                padding: '10px 16px',
                background: 'rgba(245, 158, 11, 0.14)',
                borderBottom: '1px solid rgba(245, 158, 11, 0.4)',
                fontSize: '13px',
                fontWeight: 600,
                color: 'var(--heading-text)',
              }}
            >
              <span>
                {lang === 'ar' ? 'هل تريد تجاهل التغييرات غير المحفوظة؟' : 'Discard unsaved changes?'}
              </span>
              <div style={{ display: 'flex', gap: '8px', flexShrink: 0 }}>
                <button
                  type="button"
                  onClick={() => setConfirmDiscard(false)}
                  data-testid="keep-editing-btn"
                  style={{
                    padding: '4px 10px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--heading-text)',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {lang === 'ar' ? 'متابعة التعديل' : 'Keep editing'}
                </button>
                <button
                  type="button"
                  onClick={confirmAndClose}
                  data-testid="confirm-discard-btn"
                  style={{
                    padding: '4px 10px',
                    borderRadius: '6px',
                    border: 'none',
                    background: '#dc2626',
                    color: '#fff',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {lang === 'ar' ? 'تجاهل' : 'Discard'}
                </button>
              </div>
            </div>
          )}
          {children}
        </div>
      </div>
    </ModalCloseContext.Provider>
  )
}

export function Modal({ isOpen = true, ...rest }: ModalProps) {
  if (!isOpen) return null
  return <ModalInner {...rest} />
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
  isDirty?: boolean
  bodyStyle?: React.CSSProperties
  bodyClassName?: string
}

function StandardModalCloseButton({
  closeDisabled,
  fallbackClose,
  lang,
}: {
  closeDisabled: boolean
  fallbackClose: () => void
  lang: string
}) {
  const ctx = useModalClose()
  return (
    <button
      type="button"
      className="std-modal-close"
      onClick={closeDisabled ? undefined : (ctx?.requestClose ?? fallbackClose)}
      disabled={closeDisabled}
      aria-label={lang === 'ar' ? 'إغلاق' : 'Close'}
    >
      <X size={18} />
    </button>
  )
}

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
  closeOnBackdrop = false,
  closeOnEscape = true,
  isDirty,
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
        <StandardModalCloseButton closeDisabled={closeDisabled} fallbackClose={onClose} lang={lang} />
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
      isDirty={isDirty}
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
