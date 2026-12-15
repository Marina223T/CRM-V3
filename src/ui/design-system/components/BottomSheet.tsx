import type { ReactNode } from 'react'

export interface BottomSheetProps {
  isOpen?: boolean
  onClose: () => void
  children: ReactNode
  className?: string
  closeOnBackdrop?: boolean
}

export function BottomSheet({
  isOpen = true,
  onClose,
  children,
  className = '',
  closeOnBackdrop = false,
}: BottomSheetProps) {
  if (!isOpen) return null

  return (
    <div className="modal-backdrop" onClick={closeOnBackdrop ? onClose : undefined}>
      <div
        className={`bottom-sheet-panel ${className}`}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  )
}
