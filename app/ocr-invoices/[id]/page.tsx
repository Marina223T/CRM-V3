import { redirect } from 'next/navigation'

export default async function OcrInvoiceRedirectPage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = await params
  redirect(`/?ocrDocId=${encodeURIComponent(id)}`)
}
