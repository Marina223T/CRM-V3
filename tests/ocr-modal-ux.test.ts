import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('OCR Modal Dismissal & Unsaved-Work UX', () => {
  it('Modal & StandardModal support closeOnBackdrop=false and closeOnEscape=false', () => {
    const modalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/design-system/components/Modal.tsx'),
      'utf-8'
    )
    assert.ok(modalSrc.includes('closeOnBackdrop?: boolean'))
    assert.ok(modalSrc.includes('closeOnEscape?: boolean'))
    assert.ok(modalSrc.includes('onClick={closeOnBackdrop ? onClose : undefined}'))
    assert.ok(modalSrc.includes('closeOnBackdrop={closeDisabled ? false : closeOnBackdrop}'))
    assert.ok(modalSrc.includes('closeOnEscape={closeDisabled ? false : closeOnEscape}'))
  })

  it('UploadInvoiceModal enforces non-dismissal, unsaved-work confirmation, and terminal-status gating', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/UploadInvoiceModal.tsx'),
      'utf-8'
    )
    assert.ok(src.includes('closeOnBackdrop={false}'))
    assert.ok(src.includes('closeOnEscape={false}'))
    assert.ok(src.includes('onClose={requestClose}'))
    assert.ok(src.includes('confirmDiscardOpen'))
    assert.ok(src.includes('Keep Editing'))
    assert.ok(src.includes('Discard & Close'))
    assert.ok(src.includes("doc.status !== 'needs_review' && doc.status !== 'extracted'"))
    assert.ok(src.includes('Continue Waiting'))
  })

  it('OcrDocumentReviewDrawer enforces non-dismissal, unsaved-edit confirmation, and preserves edits on poll', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf-8'
    )
    assert.ok(src.includes('closeOnBackdrop={false}'))
    assert.ok(src.includes('closeOnEscape={false}'))
    assert.ok(src.includes('onClose={requestClose}'))
    assert.ok(src.includes('confirmDiscardOpen'))
    assert.ok(src.includes('if (!isEditing)'))
  })

  it('Delete confirmation dialogs block backdrop/escape dismissal across invoice and OCR screens', () => {
    const inboxSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentInbox.tsx'),
      'utf-8'
    )
    const invSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/index.tsx'),
      'utf-8'
    )
    const drawerSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf-8'
    )
    const uploadModalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrUploadModal.tsx'),
      'utf-8'
    )
    assert.ok(inboxSrc.includes('ocrApi.deleteDocument'))
    assert.ok(inboxSrc.includes('closeOnBackdrop={false}'))
    assert.ok(inboxSrc.includes('closeOnEscape={false}'))
    assert.ok(invSrc.includes('invoiceApi.deleteInvoice'))
    assert.ok(invSrc.includes('closeOnBackdrop={false}'))
    assert.ok(invSrc.includes('closeOnEscape={false}'))
    assert.ok(drawerSrc.includes('ocrApi.deleteDocument'))
    assert.ok(uploadModalSrc.includes('DuplicateDocumentError'))
  })
})
