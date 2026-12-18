export interface RepOption {
  id: string
  name: string
  region?: string
}

export function getSafeInitials(name?: string | null): string {
  if (!name || !name.trim()) return ''
  return name
    .trim()
    .split(/\s+/)
    .map((part) => part[0])
    .filter(Boolean)
    .join('')
    .slice(0, 2)
    .toUpperCase()
}

export function resolveInitialRep(params: {
  repsList: RepOption[]
  role?: string
  currentUser?: { id: string; name: string; role?: string } | null
  mode?: 'create' | 'edit'
  initialRepId?: string | null
}): RepOption | null {
  const { repsList, role, currentUser, mode = 'create', initialRepId } = params
  if (role === 'rep' && currentUser?.id && currentUser?.name) {
    return (
      repsList.find(
        (r) => r.id === currentUser.id || r.name.toLowerCase() === currentUser.name.toLowerCase()
      ) || {
        id: currentUser.id,
        name: currentUser.name,
        region: 'Assigned region',
      }
    )
  }
  if (mode === 'edit' && initialRepId) {
    return repsList.find((r) => r.id === initialRepId) ?? null
  }
  return null
}

export function getRepSelectorState(params: {
  selectedRep: RepOption | null
  repsList: RepOption[]
  repsLoading?: boolean
  mode?: 'create' | 'edit'
  initialRepId?: string | null
  lang?: 'en' | 'ar'
}): {
  disabled: boolean
  isStaleEditRep: boolean
  displayLabel: string
  initials: string
} {
  const {
    selectedRep,
    repsList,
    repsLoading = false,
    mode = 'create',
    initialRepId = null,
    lang = 'en',
  } = params

  if (selectedRep) {
    return {
      disabled: repsLoading || repsList.length === 0,
      isStaleEditRep: false,
      displayLabel: selectedRep.name,
      initials: getSafeInitials(selectedRep.name),
    }
  }

  const isStaleEditRep = mode === 'edit' && Boolean(initialRepId) && !repsLoading
  const displayLabel = repsLoading
    ? (lang === 'ar' ? 'جاري تحميل المندوبين...' : 'Loading reps...')
    : repsList.length === 0
    ? (lang === 'ar' ? 'لا يوجد مندوبون متاحون (اختياري)' : 'No reps available (optional)')
    : isStaleEditRep
    ? (lang === 'ar' ? 'المندوب المعيّن لم يعد متاحاً — اختر مندوباً (اختياري)' : 'Assigned rep unavailable — select a rep (optional)')
    : (lang === 'ar' ? 'اختر مندوباً (اختياري)' : 'Select a rep (optional)')

  return {
    disabled: repsLoading || repsList.length === 0,
    isStaleEditRep,
    displayLabel,
    initials: '',
  }
}
