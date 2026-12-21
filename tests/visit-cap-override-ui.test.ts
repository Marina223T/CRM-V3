import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'

import {
  canOfferCapOverride,
  isDoctorCapExceededError,
  isValidCapOverrideReason,
} from '../src/ui/pages/visits/visit-lifecycle-helpers'

test('Doctor Visit Cap Admin Override UI & Permission Rules', async (t) => {
  const capError =
    'Visit cap exceeded for Dr. Ahmed (A): 2 visits already recorded against cap of 2 per 1 month(s).'

  await t.test('offers Allow extra visit action ONLY to admin when cap is exceeded', () => {
    assert.equal(isDoctorCapExceededError(capError), true)
    assert.equal(canOfferCapOverride('admin', capError), true)
    assert.equal(canOfferCapOverride('first_line_manager', capError), false)
    assert.equal(canOfferCapOverride('business_unit_manager', capError), false)
    assert.equal(canOfferCapOverride('rep', capError), false)
    assert.equal(canOfferCapOverride('admin', 'Some unrelated network error'), false)
  })

  await t.test('requires a non-empty reason before confirming override', () => {
    assert.equal(isValidCapOverrideReason(''), false)
    assert.equal(isValidCapOverrideReason('   '), false)
    assert.equal(isValidCapOverrideReason(null), false)
    assert.equal(isValidCapOverrideReason('Urgent medical follow-up'), true)
  })

  await t.test('NewVisitWizard & VisitDetailDrawer wire cap_override_reason and cap override marker', () => {
    const wizardSrc = fs.readFileSync(
      path.resolve('src/ui/pages/visits/components/NewVisitWizard.tsx'),
      'utf8',
    )
    assert.match(wizardSrc, /canOfferCapOverride\(role,\s*errorMsg\)/)
    assert.match(wizardSrc, /Allow extra visit/)
    assert.match(wizardSrc, /disabled=\{!isValidCapOverrideReason\(capOverrideReason\)\s*\|\|\s*isSaving\}/)
    assert.match(wizardSrc, /cap_override_reason:\s*overrideReason\?\.trim\(\)\s*\|\|\s*undefined/)

    const drawerSrc = fs.readFileSync(
      path.resolve('src/ui/pages/visits/components/VisitDetailDrawer.tsx'),
      'utf8',
    )
    assert.match(drawerSrc, /Cap Override/)
    assert.match(drawerSrc, /visit\.capOverrideByName/)
    assert.match(drawerSrc, /visit\.capOverrideAt/)
    assert.match(drawerSrc, /visit\.capOverrideReason/)
  })
})
