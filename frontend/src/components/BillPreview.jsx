import { useEffect, useState } from 'react'
import { COPY } from '../copy.js'
import { Button } from './ui/button.jsx'
import { ChevronLeft, ChevronRight } from 'lucide-react'

export default function BillPreview({ language = 'en', sourceFile, pageCount, selectedPage, onPageChange }) {
  const [previewUrl, setPreviewUrl] = useState('')
  const copy = COPY[language].preview

  useEffect(() => {
    if (!sourceFile) return undefined
    const url = URL.createObjectURL(sourceFile)
    setPreviewUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [sourceFile])

  const isPdf = sourceFile?.type === 'application/pdf' || sourceFile?.name.toLowerCase().endsWith('.pdf')
  const pages = Math.max(1, Number(pageCount) || 1)

  return (
    <section className="overflow-hidden rounded-xl border border-border bg-card shadow-sm lg:sticky lg:top-4" aria-label={copy.aria}>
      <div className="flex flex-wrap items-center justify-between gap-2 bg-secondary px-4 py-3">
        <div>
          <h2 className="font-semibold text-secondary-foreground">{copy.title}</h2>
          <p className="text-xs text-secondary-foreground">{copy.help}</p>
        </div>
        {pages > 1 && (
          <div className="flex items-center gap-2 text-sm">
            <Button type="button" variant="outline" size="icon" className="size-11" aria-label={copy.previous} disabled={selectedPage <= 1} onClick={() => onPageChange(selectedPage - 1)}><ChevronLeft size={18} aria-hidden="true" /></Button>
            <label htmlFor="preview-page" className="sr-only">{copy.page}</label>
            <select id="preview-page" value={selectedPage} onChange={(event) => onPageChange(Number(event.target.value))} className="h-11 rounded-lg border border-input bg-card px-2 text-foreground transition-colors hover:border-primary" aria-label={copy.page}>
              {Array.from({ length: pages }, (_, index) => <option key={index + 1} value={index + 1}>{copy.pageOf(index + 1, pages)}</option>)}
            </select>
            <Button type="button" variant="outline" size="icon" className="size-11" aria-label={copy.next} disabled={selectedPage >= pages} onClick={() => onPageChange(selectedPage + 1)}><ChevronRight size={18} aria-hidden="true" /></Button>
          </div>
        )}
      </div>
      {!previewUrl ? (
        <p className="p-5 text-sm text-amber-800">{copy.unavailable}</p>
      ) : isPdf ? (
        <iframe key={`${previewUrl}-${selectedPage}`} title={`${copy.title} ${selectedPage}`} src={`${previewUrl}#page=${selectedPage}&zoom=page-width`} className="h-[65vh] min-h-[420px] w-full bg-muted" />
      ) : (
        <div className="max-h-[65vh] min-h-[300px] overflow-auto bg-muted p-2">
          <img src={previewUrl} alt={copy.imageAlt} className="mx-auto h-auto max-w-full" />
        </div>
      )}
      <p className="px-4 py-3 text-xs text-muted-foreground">{copy.note}</p>
    </section>
  )
}
