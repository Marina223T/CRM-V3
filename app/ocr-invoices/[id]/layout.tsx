import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Invoice Review | Navigen',
  robots: {
    index: false,
    follow: false,
  },
}

export default function OcrInvoiceLayout({ children }: { children: React.ReactNode }) {
  return children
}
