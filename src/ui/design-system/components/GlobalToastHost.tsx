import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, X } from 'lucide-react'
import { subscribeToasts, type FeedbackToastItem } from '@/lib/feedback/mutation-feedback'

export function GlobalToastHost() {
  const [toasts, setToasts] = useState<FeedbackToastItem[]>([])

  useEffect(() => {
    return subscribeToasts((item) => {
      setToasts((prev) => [...prev.slice(-3), item])
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== item.id))
      }, 4500)
    })
  }, [])

  if (toasts.length === 0) return null

  return (
    <div
      data-testid="global-toast-host"
      style={{
        position: 'fixed',
        bottom: '20px',
        right: '20px',
        zIndex: 9999,
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        maxWidth: '420px',
      }}
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          role={t.kind === 'error' ? 'alert' : 'status'}
          data-testid={`global-toast-${t.kind}`}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            padding: '12px 14px',
            borderRadius: '10px',
            background: t.kind === 'error' ? '#991b1b' : '#065f46',
            color: '#fff',
            fontSize: '13px',
            fontWeight: 600,
            boxShadow: '0 10px 25px rgba(0, 0, 0, 0.22)',
          }}
        >
          {t.kind === 'error' ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
          <span style={{ flex: 1 }}>{t.message}</span>
          <button
            type="button"
            onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
            aria-label="Dismiss"
            style={{ background: 'transparent', border: 'none', color: '#fff', cursor: 'pointer', padding: 0, display: 'flex' }}
          >
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  )
}
