import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  getSafeInitials,
  resolveInitialRep,
  getRepSelectorState,
  type RepOption,
} from '@/ui/design-system/components/record-form-rep'

const SAMPLE_REPS: RepOption[] = [
  { id: 'rep-1', name: 'Ahmed Hassan', region: 'Cairo' },
  { id: 'rep-2', name: 'Sara Ali', region: 'Giza' },
]

describe('RecordFormDrawer safe rep selection', () => {
  it('1. handles create drawer with an empty reps list', () => {
    const initial = resolveInitialRep({ repsList: [], role: 'admin', mode: 'create' })
    assert.equal(initial, null)
    const state = getRepSelectorState({ selectedRep: initial, repsList: [], mode: 'create' })
    assert.equal(state.disabled, true)
    assert.equal(state.displayLabel, 'No reps available (optional)')
    assert.equal(state.initials, '')
  })

  it('2. handles create drawer without selecting a rep by default', () => {
    const initial = resolveInitialRep({ repsList: SAMPLE_REPS, role: 'admin', mode: 'create' })
    assert.equal(initial, null)
    const state = getRepSelectorState({ selectedRep: initial, repsList: SAMPLE_REPS, mode: 'create' })
    assert.equal(state.disabled, false)
    assert.equal(state.displayLabel, 'Select a rep (optional)')
  })

  it('3. handles loading state while reps are loading', () => {
    const state = getRepSelectorState({ selectedRep: null, repsList: [], repsLoading: true, mode: 'create' })
    assert.equal(state.disabled, true)
    assert.equal(state.displayLabel, 'Loading reps...')
  })

  it('4. resolves valid assigned rep in edit mode', () => {
    const initial = resolveInitialRep({
      repsList: SAMPLE_REPS,
      role: 'admin',
      mode: 'edit',
      initialRepId: 'rep-2',
    })
    assert.deepEqual(initial, SAMPLE_REPS[1])
    const state = getRepSelectorState({
      selectedRep: initial,
      repsList: SAMPLE_REPS,
      mode: 'edit',
      initialRepId: 'rep-2',
    })
    assert.equal(state.displayLabel, 'Sara Ali')
    assert.equal(state.initials, 'SA')
    assert.equal(state.isStaleEditRep, false)
  })

  it('5. handles edit mode when assigned rep is no longer available', () => {
    const initial = resolveInitialRep({
      repsList: SAMPLE_REPS,
      role: 'admin',
      mode: 'edit',
      initialRepId: 'deleted-rep-99',
    })
    assert.equal(initial, null)
    const state = getRepSelectorState({
      selectedRep: initial,
      repsList: SAMPLE_REPS,
      mode: 'edit',
      initialRepId: 'deleted-rep-99',
    })
    assert.equal(state.isStaleEditRep, true)
    assert.equal(state.displayLabel, 'Assigned rep unavailable — select a rep (optional)')
  })

  it('6. supports selecting/changing rep, rep-role auto-assign, and safe initials/null guards', () => {
    const repAuto = resolveInitialRep({
      repsList: [],
      role: 'rep',
      currentUser: { id: 'u-rep', name: 'Mona Adel', role: 'rep' },
    })
    assert.equal(repAuto?.name, 'Mona Adel')

    const changed = getRepSelectorState({
      selectedRep: SAMPLE_REPS[0],
      repsList: SAMPLE_REPS,
      mode: 'create',
    })
    assert.equal(changed.displayLabel, 'Ahmed Hassan')
    assert.equal(changed.initials, 'AH')

    assert.equal(getSafeInitials(undefined), '')
    assert.equal(getSafeInitials(null), '')
    assert.equal(getSafeInitials('   '), '')

    // Source-level guard: RecordFormDrawer.tsx must never access selectedRep.name or selectedRep.id without null guard
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/design-system/components/RecordFormDrawer.tsx'),
      'utf-8'
    )
    assert.ok(!src.includes('getInitials(selectedRep.name)'))
    assert.ok(!src.includes('selectedRep.id ==='))
    assert.ok(!src.includes('repToSave.name'))
    assert.ok(!src.includes('repToSave.id'))
    // HCO (Add pharmacy) must not display or require HCP Class A/B/C
    assert.ok(!src.includes('pharmacyClassification'))
    assert.ok(src.includes('docClassification'))

    const editSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/clients/components/EditCustomerDrawer.tsx'),
      'utf-8'
    )
    assert.ok(editSrc.includes("clientCategory === 'hcp' && ("))
  })
})
