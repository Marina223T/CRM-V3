'use client'

import { RotateCcw } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { ReturnsList } from './components/ReturnsList'

export interface ReturnsPageProps {
  onAction?: (msg: string) => void
}

export default function ReturnsPage({}: ReturnsPageProps) {
  const { t } = useT()

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <RotateCcw /> {t('returns.eyebrow')}
          </span>
          <h1>{t('returns.title')}</h1>
          <p className="story">{t('returns.story')}</p>
        </div>
      </div>

      <div style={{ marginTop: '36px' }}>
        <ReturnsList onSelect={() => {}} />
      </div>
    </section>
  )
}
