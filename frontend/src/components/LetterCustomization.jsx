import { useRef, useState } from 'react'
import { previewCloudPayload, regenerateLetter } from '../api.js'
import { COPY } from '../copy.js'
import { Button } from './ui/button.jsx'
import { Input } from './ui/input.jsx'
import { toast } from 'sonner'

const METADATA_FIELDS = ['hospital_name', 'patient_name', 'bill_date', 'invoice_number', 'total_amount']

function payloadFromResults(billData, reviewedPayload) {
  if (reviewedPayload && !billData.sample_demo) return reviewedPayload
  return {
    bill_type: 'private', facility_type: 'private_hospital', currency: 'RM', confirmed: true,
    filename: billData.file_info.filename, pages: billData.file_info.pages,
    raw_text: '',
    line_items: billData.line_items.map((item) => ({
      item_name: item.item_name, quantity: item.quantity ?? null,
      unit_price: item.unit_price ?? null, total_price: item.total_price,
      page_number: item.page_number ?? null, line_number: item.line_number ?? null,
      raw_text: item.raw_text || '',
    })),
  }
}

export default function LetterCustomization({ language, billData, reviewedPayload, onRegenerated }) {
  const reviewCopy = COPY[language].review
  const copy = COPY[language].results
  const nonItemised = billData.non_itemised?.detected === true
  const [purpose, setPurpose] = useState(nonItemised ? 'itemisation_request' : billData.letter_purpose || 'inquiry')
  const [engine, setEngine] = useState('local')
  const [metadata, setMetadata] = useState(() => Object.fromEntries(
    METADATA_FIELDS.map((field) => [field, billData.sample_demo ? String(billData.flags?.[field] || '') : String(reviewedPayload?.[field] || '')])
  ))
  const [preview, setPreview] = useState(null)
  const [consent, setConsent] = useState(false)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [loadingLetter, setLoadingLetter] = useState(false)
  const [error, setError] = useState('')
  const previewVersion = useRef(0)

  const resetPreview = () => {
    previewVersion.current += 1
    setPreview(null)
    setConsent(false)
    setLoadingPreview(false)
    setError('')
  }

  const buildPayload = () => ({
    ...payloadFromResults(billData, reviewedPayload),
    ...metadata,
    letter_purpose: purpose,
  })

  const preparePreview = async () => {
    const version = ++previewVersion.current
    setPreview(null)
    setConsent(false)
    setError('')
    setLoadingPreview(true)
    try {
      const result = await previewCloudPayload(buildPayload())
      if (version === previewVersion.current) setPreview(result)
    } catch (err) {
      if (version === previewVersion.current) setError(err.message)
    } finally {
      if (version === previewVersion.current) setLoadingPreview(false)
    }
  }

  const handleRegenerate = async () => {
    if (engine === 'groq' && (!preview || !consent)) return
    setError('')
    setLoadingLetter(true)
    try {
      const result = await regenerateLetter({
        ...buildPayload(),
        letter_mode: engine,
        cloud_consent: engine === 'groq' && consent,
        privacy_preview_hash: engine === 'groq' ? preview.preview_hash : '',
      })
      onRegenerated(result)
      toast.success(copy.regenerated)
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setLoadingLetter(false)
    }
  }

  return (
    <details className="print-hide mb-4 rounded-xl border border-border bg-card">
      <summary className="min-h-11 cursor-pointer px-5 py-3 text-sm font-medium text-primary transition-colors hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{copy.customize}</summary>
      <div className="space-y-5 border-t border-border p-5">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-semibold text-foreground">{reviewCopy.letterPurpose}</legend>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm"><input type="radio" name="results-letter-purpose" checked={purpose === 'inquiry'} disabled={nonItemised} onChange={() => { setPurpose('inquiry'); resetPreview() }} className="size-4 accent-[var(--primary)]" />{reviewCopy.inquiry}</label>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm"><input type="radio" name="results-letter-purpose" checked={purpose === 'itemisation_request'} onChange={() => { setPurpose('itemisation_request'); setEngine('local'); resetPreview() }} className="size-4 accent-[var(--primary)]" />{reviewCopy.itemisationRequest}</label>
          {nonItemised && <p className="text-xs leading-5 text-muted-foreground">{reviewCopy.itemisationAuto}</p>}
        </fieldset>

        <fieldset className="space-y-2 border-t border-border pt-4">
          <legend className="mb-2 text-sm font-semibold text-foreground">{copy.draftEngine}</legend>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm"><input type="radio" name="results-drafting-engine" checked={engine === 'local'} onChange={() => { setEngine('local'); resetPreview() }} className="size-4 accent-[var(--primary)]" />{copy.localDraft}</label>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm"><input type="radio" name="results-drafting-engine" checked={engine === 'groq'} disabled={purpose === 'itemisation_request'} onChange={() => { setEngine('groq'); resetPreview() }} className="size-4 accent-[var(--primary)]" />{copy.cloudDraft}</label>
          {purpose === 'itemisation_request' && <p className="text-xs text-muted-foreground">{copy.cloudUnavailable} {reviewCopy.offlineRequest}</p>}
        </fieldset>

        <details className="rounded-lg bg-secondary/50 px-4 py-2">
          <summary className="min-h-11 cursor-pointer py-2 text-sm font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{copy.letterDetails}</summary>
          <div className="grid gap-3 pb-3 sm:grid-cols-2">
            {METADATA_FIELDS.map((field, index) => <label key={field} className="space-y-1 text-sm text-foreground"><span>{reviewCopy.metadata[index]}</span><Input value={metadata[field]} onChange={(event) => { setMetadata((previous) => ({ ...previous, [field]: event.target.value })); resetPreview() }} /></label>)}
          </div>
        </details>

        {engine === 'groq' && purpose === 'inquiry' && <section aria-label={reviewCopy.privacy.title} className="rounded-xl border border-border bg-secondary/40 p-4 sm:p-5">
          <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-primary">{reviewCopy.privacy.eyebrow}</p>
          <h3 className="mt-2 font-heading text-lg text-foreground">{reviewCopy.privacy.title}</h3>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{reviewCopy.privacy.help}</p>
          {preview && <p className="mt-4 inline-block rounded-md border border-border bg-card px-3 py-2 text-xs font-medium text-secondary-foreground">{preview.masked_fields.length ? preview.masked_fields.map((field) => reviewCopy.privacy.fields[field] || field).join(' · ') : reviewCopy.privacy.noFields} {reviewCopy.privacy.redacted}</p>}
          {loadingPreview && <p role="status" className="mt-4 text-sm text-primary">{reviewCopy.privacy.loading}</p>}
          {!preview && !loadingPreview && <Button type="button" variant="outline" className="mt-4 min-h-11" onClick={preparePreview}>{reviewCopy.privacy.refresh}</Button>}
          {preview && <details className="mt-4 rounded-lg border border-border bg-card p-4"><summary className="min-h-11 cursor-pointer py-2 text-sm font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{reviewCopy.privacy.preview}</summary><pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words border-t border-border pt-3 font-mono text-xs leading-5 text-foreground">{JSON.stringify(preview.outbound_payloads, null, 2)}</pre></details>}
          <label className="mt-4 flex min-h-11 items-start gap-3 text-sm leading-6 text-foreground"><input type="checkbox" className="mt-1 size-4 accent-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" checked={consent} disabled={!preview} onChange={(event) => setConsent(event.target.checked)} />{reviewCopy.privacy.consent}</label>
        </section>}

        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <Button type="button" className="min-h-11" disabled={loadingLetter || (engine === 'groq' && (!preview || !consent))} onClick={handleRegenerate}>{loadingLetter ? copy.regenerating : copy.regenerate}</Button>
      </div>
    </details>
  )
}
