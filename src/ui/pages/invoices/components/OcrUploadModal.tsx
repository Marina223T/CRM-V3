import { useRef, useState } from 'react'
import { Upload, X, FileText, AlertCircle, CheckCircle, Eye, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { ocrApi, DuplicateDocumentError } from '@/lib/ocr/ocr-service'

interface OcrUploadModalProps {
  isOpen: boolean
  onClose: () => void
  onUploaded: (docId: string) => void
  onInspectExisting?: (docId: string) => void
}

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'application/pdf']
const MAX_SIZE_MB = 20

export function OcrUploadModal({ isOpen, onClose, onUploaded, onInspectExisting }: OcrUploadModalProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [duplicateInfo, setDuplicateInfo] = useState<{
    existingDocumentId?: string
    existingDocumentNumber?: string
    existingStatus?: string
  } | null>(null)
  const [retryingDup, setRetryingDup] = useState(false)
  const [success, setSuccess] = useState(false)
  const [dragOver, setDragOver] = useState(false)

  if (!isOpen) return null

  const reset = () => {
    setSelectedFile(null)
    setError(null)
    setDuplicateInfo(null)
    setRetryingDup(false)
    setSuccess(false)
    setUploading(false)
  }

  const handleClose = () => {
    reset()
    onClose()
  }

  const validateFile = (file: File): string | null => {
    if (!ACCEPTED_TYPES.includes(file.type)) {
      return `Unsupported file type "${file.type}". Accepted: JPEG, PNG, PDF.`
    }
    if (file.size > MAX_SIZE_MB * 1024 * 1024) {
      return `File is too large (${(file.size / 1024 / 1024).toFixed(1)} MB). Maximum: ${MAX_SIZE_MB} MB.`
    }
    return null
  }

  const selectFile = (file: File) => {
    setError(null)
    setSuccess(false)
    const err = validateFile(file)
    if (err) {
      setError(err)
      setSelectedFile(null)
    } else {
      setSelectedFile(file)
    }
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file) selectFile(file)
  }

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) selectFile(file)
    // Reset input so the same file can be re-selected
    e.target.value = ''
  }

  const handleUpload = async () => {
    if (!selectedFile) return
    setUploading(true)
    setError(null)
    setDuplicateInfo(null)
    try {
      const doc = await ocrApi.uploadDocument(selectedFile)
      setSuccess(true)
      setTimeout(() => {
        reset()
        onClose()
        onUploaded(doc.id)
      }, 900)
    } catch (err: any) {
      if (err instanceof DuplicateDocumentError) {
        setDuplicateInfo({
          existingDocumentId: err.existingDocumentId,
          existingDocumentNumber: err.existingDocumentNumber,
          existingStatus: err.existingStatus,
        })
      }
      setError(err?.message || 'Upload failed. Please try again.')
    } finally {
      setUploading(false)
    }
  }

  const handleRetryDuplicate = async () => {
    if (!duplicateInfo?.existingDocumentId) return
    setRetryingDup(true)
    try {
      await ocrApi.reviewDocument(duplicateInfo.existingDocumentId, 'retry')
      const targetId = duplicateInfo.existingDocumentId
      reset()
      onClose()
      if (onInspectExisting) onInspectExisting(targetId)
      else onUploaded(targetId)
    } catch (err: any) {
      setError(err?.message || 'Failed to retry existing document.')
    } finally {
      setRetryingDup(false)
    }
  }

  const formatBytes = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  }

  const getFileIcon = (type: string) => {
    if (type === 'application/pdf') return '📄'
    return '🖼️'
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={handleClose}
      title="Upload Invoice Document"
      kicker="OCR Document Intake"
      size="md"
      closeDisabled={uploading}
      closeOnBackdrop={false}
      closeOnEscape={false}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={handleClose} disabled={uploading}>
            Cancel
          </Button>
          <Button
            variant="primary"
            type="button"
            onClick={handleUpload}
            disabled={!selectedFile || uploading || success}
            loading={uploading}
          >
            <Upload size={15} data-icon="inline-start" />
            {uploading ? 'Uploading…' : 'Upload for OCR'}
          </Button>
        </>
      }
    >
      <div>
          {/* Drop Zone */}
          <div
            onDrop={handleDrop}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onClick={() => fileInputRef.current?.click()}
            style={{
              border: `2px dashed ${dragOver ? 'var(--sky, #3F6593)' : 'var(--border-input)'}`,
              borderRadius: '12px',
              padding: '36px 24px',
              textAlign: 'center',
              cursor: 'pointer',
              background: dragOver ? 'rgba(63, 101, 147, 0.12)' : 'var(--surface)',
              transition: 'all 0.15s ease',
            }}
          >
            <Upload
              size={32}
              style={{
                color: dragOver ? 'var(--sky, #3F6593)' : 'var(--muted-text)',
                margin: '0 auto 12px',
              }}
            />
            <p style={{ color: 'var(--heading-text)', fontSize: '14px', fontWeight: 600, margin: '0 0 4px' }}>
              {dragOver ? 'Drop the file here' : 'Drag & drop or click to browse'}
            </p>
            <p style={{ color: 'var(--muted-text)', fontSize: '12px', margin: 0 }}>
              Accepts JPEG, PNG, PDF · Max {MAX_SIZE_MB} MB
            </p>
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept=".jpg,.jpeg,.png,.pdf"
            style={{ display: 'none' }}
            onChange={handleFileInput}
          />

          {/* Selected file preview */}
          {selectedFile && !success && (
            <div
              style={{
                marginTop: '16px',
                padding: '12px 16px',
                background: 'var(--surface)',
                border: '1px solid var(--border-soft)',
                borderRadius: '10px',
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
              }}
            >
              <span style={{ fontSize: '24px' }}>{getFileIcon(selectedFile.type)}</span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <p style={{ margin: 0, fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {selectedFile.name}
                </p>
                <p style={{ margin: '2px 0 0', fontSize: '11px', color: 'var(--muted-text)' }}>
                  {formatBytes(selectedFile.size)}
                </p>
              </div>
              <button
                onClick={() => setSelectedFile(null)}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--muted-text)', padding: '4px', borderRadius: '4px', display: 'flex' }}
              >
                <X size={16} />
              </button>
            </div>
          )}

          {/* Success */}
          {success && (
            <div
              style={{
                marginTop: '16px',
                padding: '12px 16px',
                background: 'rgba(16,185,129,0.1)',
                border: '1px solid var(--emerald, #10b981)',
                borderRadius: '10px',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                color: 'var(--emerald, #10b981)',
              }}
            >
              <CheckCircle size={18} />
              <span style={{ fontSize: '13px', fontWeight: 600 }}>
                Document uploaded — OCR processing queued.
              </span>
            </div>
          )}

          {/* Error & Duplicate Handling */}
          {error && (
            <div
              style={{
                marginTop: '16px',
                padding: '14px 16px',
                background: 'rgba(239,68,68,0.08)',
                border: '1px solid var(--rose-text, #ef4444)',
                borderRadius: '10px',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
                color: 'var(--rose-text, #ef4444)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: '2px' }} />
                <span style={{ fontSize: '14px', fontWeight: 500 }}>{error}</span>
              </div>
              {duplicateInfo?.existingDocumentId && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', paddingInlineStart: '28px' }}>
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      const targetId = duplicateInfo.existingDocumentId!
                      reset()
                      onClose()
                      if (onInspectExisting) onInspectExisting(targetId)
                      else onUploaded(targetId)
                    }}
                  >
                    <Eye size={14} data-icon="inline-start" />
                    Inspect {duplicateInfo.existingDocumentNumber || 'Existing Document'}
                  </Button>
                  {duplicateInfo.existingStatus === 'failed' && (
                    <Button
                      variant="primary"
                      type="button"
                      onClick={handleRetryDuplicate}
                      loading={retryingDup}
                      disabled={retryingDup}
                    >
                      <RefreshCw size={14} data-icon="inline-start" />
                      Retry OCR
                    </Button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Info note */}
          <div
            style={{
              marginTop: '16px',
              padding: '10px 14px',
              background: 'rgba(59,130,246,0.08)',
              border: '1px solid rgba(59,130,246,0.22)',
              borderRadius: '8px',
              fontSize: '12px',
              color: 'var(--text-secondary)',
              lineHeight: 1.5,
            }}
          >
            <FileText size={13} style={{ display: 'inline', marginRight: '5px', verticalAlign: 'middle' }} />
            Uploaded documents are stored securely and processed for OCR extraction.
            Extracted data requires human review and approval before any invoice is created.
          </div>
      </div>
    </StandardModal>
  )
}
