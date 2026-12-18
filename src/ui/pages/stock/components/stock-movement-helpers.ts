import type { StockMovementItem } from '@/lib/inventory/inventory-service'

export type MovementBadgeTone =
  | 'emerald'
  | 'blue'
  | 'amber'
  | 'purple'
  | 'rose'
  | 'indigo'
  | 'slate'

export interface MovementTypeMeta {
  label: string
  tone: MovementBadgeTone
}

const MOVEMENT_TYPE_MAP: Record<string, MovementTypeMeta> = {
  receipt: { label: 'Receipt', tone: 'emerald' },
  transfer: { label: 'Transfer', tone: 'blue' },
  sell_out: { label: 'Sell-out', tone: 'amber' },
  'sell-out': { label: 'Sell-out', tone: 'amber' },
  adjustment: { label: 'Adjustment', tone: 'purple' },
  reversal: { label: 'Reversal', tone: 'rose' },
  rep_allocation: { label: 'Rep Allocation', tone: 'indigo' },
  issue: { label: 'Issue', tone: 'amber' },
  return_receipt: { label: 'Return Receipt', tone: 'emerald' },
  return_release: { label: 'Return Release', tone: 'blue' },
}

export function formatMovementTypeMeta(movementType?: string | null): MovementTypeMeta {
  const key = (movementType || '').trim().toLowerCase()
  if (MOVEMENT_TYPE_MAP[key]) {
    return MOVEMENT_TYPE_MAP[key]
  }
  if (!key) {
    return { label: 'Movement', tone: 'slate' }
  }
  const readable = key
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
  return { label: readable, tone: 'slate' }
}

export function validateReversalReason(reason: string): string | null {
  const trimmed = reason.trim()
  if (!trimmed) {
    return 'Reversal reason is required.'
  }
  if (trimmed.length < 3) {
    return 'Please enter at least 3 characters describing the reversal reason.'
  }
  return null
}

export function canReverseMovement(
  movement: Pick<StockMovementItem, 'is_reversed' | 'movement_type'>,
  role: string
): boolean {
  return role === 'admin' && !movement.is_reversed && movement.movement_type !== 'reversal'
}

export function formatMovementRoute(
  sourceName?: string | null,
  destinationName?: string | null
): { source: string; destination: string } {
  return {
    source: sourceName?.trim() || '—',
    destination: destinationName?.trim() || '—',
  }
}

export function formatMovementDateParts(isoDate?: string | null): { date: string; time: string } {
  if (!isoDate) return { date: '—', time: '' }
  const parsed = new Date(isoDate)
  if (Number.isNaN(parsed.getTime())) return { date: isoDate, time: '' }
  return {
    date: parsed.toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
    }),
    time: parsed.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
    }),
  }
}
