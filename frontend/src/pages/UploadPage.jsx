import { useCallback, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { uploadBill, loadDemoSample } from '../api.js'
import { prepareUploadFile } from '../prepareUploadFile.js'
import AnalysingScreen from '../components/AnalysingScreen.jsx'
import { COPY } from '../copy.js'
import { Button } from '../components/ui/button.jsx'
import { Card, CardContent } from '../components/ui/card.jsx'
import { FileScan, FileText, X } from 'lucide-react'
import { toast } from 'sonner'

const ALLOWED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png', '.webp']

function getExtension(filename) {
  const idx = filename.lastIndexOf('.')
  return idx === -1 ? '' : filename.slice(idx).toLowerCase()
}

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function UploadPage({ language, setReviewData, setSourceFile, setBillData }) {
  const copy = COPY[language].upload
  const navigate = useNavigate()
  const fileInputRef = useRef(null)
  const selectionIdRef = useRef(0)

  const [file, setFile] = useState(null)
  const [uploadFile, setUploadFile] = useState(null)
  const [isPreparing, setIsPreparing] = useState(false)
  const [fileError, setFileError] = useState('')
  const [isDragging, setIsDragging] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [isLoadingSample, setIsLoadingSample] = useState(false)
  const [apiError, setApiError] = useState(null)

  const validateAndSetFile = useCallback(async (candidate) => {
    if (!candidate) return
    const selectionId = ++selectionIdRef.current
    const ext = getExtension(candidate.name)
    setFile(null)
    setUploadFile(null)
    setIsPreparing(false)
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      const message = ext === '.heic' || ext === '.heif'
        ? copy.imageDecodeError
        : copy.unsupported(ext)
      setFileError(message)
      toast.error(message)
      return
    }
    setFileError('')
    setApiError(null)
    setFile(candidate)
    if (ext === '.pdf') {
      setUploadFile(candidate)
      return
    }

    setIsPreparing(true)
    try {
      const prepared = await prepareUploadFile(candidate)
      if (selectionId === selectionIdRef.current) setUploadFile(prepared)
    } catch {
      if (selectionId !== selectionIdRef.current) return
      setFile(null)
      setFileError(copy.imageDecodeError)
      toast.error(copy.imageDecodeError)
    } finally {
      if (selectionId === selectionIdRef.current) setIsPreparing(false)
    }
  }, [copy])

  const handleDrop = useCallback((e) => {
    e.preventDefault()
    setIsDragging(false)
    const dropped = e.dataTransfer.files?.[0]
    validateAndSetFile(dropped)
  }, [validateAndSetFile])

  const handleDragOver = useCallback((e) => {
    e.preventDefault()
    setIsDragging(true)
  }, [])

  const handleDragLeave = useCallback((e) => {
    e.preventDefault()
    setIsDragging(false)
  }, [])

  const handleFilePicked = useCallback((e) => {
    validateAndSetFile(e.target.files?.[0])
  }, [validateAndSetFile])

  const handleLoadSample = useCallback(async () => {
    setIsLoadingSample(true)
    try {
      const result = await loadDemoSample()
      setBillData(result)
      setReviewData(null)
      setSourceFile(null)
      navigate('/results')
    } catch (error) {
      setApiError(error)
      toast.error(error.message)
    } finally {
      setIsLoadingSample(false)
    }
  }, [navigate, setBillData, setReviewData, setSourceFile])

  const handleAnalyse = useCallback(async () => {
    if (!file || !uploadFile || isPreparing) return
    setIsLoading(true)
    setApiError(null)
    try {
      const result = await uploadBill(uploadFile)
      setSourceFile(file)
      setReviewData(result)
      toast.success(language === 'bm' ? 'Bil sedia untuk disemak.' : 'Bill ready for review.')
      navigate('/review')
    } catch (err) {
      setApiError(err)
      toast.error(err.message)
    } finally {
      setIsLoading(false)
    }
  }, [file, uploadFile, isPreparing, language, navigate, setReviewData, setSourceFile])

  if (isLoading) {
    return (
      <main id="main-content" className="min-h-screen bg-background flex items-center">
        <AnalysingScreen language={language} fileName={file?.name} mode="ocr" />
      </main>
    )
  }

  return (
    <main id="main-content" className="mx-auto grid max-w-6xl items-start gap-10 px-4 pb-6 pt-10 sm:px-6 lg:grid-cols-[minmax(0,0.94fr)_minmax(0,1.06fr)] lg:gap-x-16 lg:gap-y-8 lg:pt-20">
      <section className="max-w-lg lg:col-start-1 lg:row-start-1">
        <p className="font-mono text-[11px] font-medium uppercase tracking-[0.16em] text-primary">{copy.eyebrow}</p>
        <h1 className="mt-7 max-w-[13ch] font-editorial text-[3.25rem] font-normal leading-[1.02] tracking-[-0.025em] text-foreground sm:text-[3.5rem]">{copy.headline}</h1>
        <p className="mt-7 max-w-md text-base leading-7 text-muted-foreground">{copy.intro}</p>
      </section>

      <Card className="audit-sheet gap-0 border-border bg-card py-0 lg:col-start-2 lg:row-span-2 lg:row-start-1">
        <CardContent className="space-y-6 p-5 sm:p-8">
          <div className="flex items-start justify-between gap-4 border-b border-border pb-5">
            <div><p className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">01 / {copy.intakeLabel}</p><h2 className="mt-3 font-sans text-xl font-medium tracking-[-0.03em]">{copy.start}</h2><p className="mt-1 text-sm text-muted-foreground">{copy.startHelp}</p></div>
            <FileScan className="mt-1 size-5 text-primary" strokeWidth={1.5} aria-hidden="true" />
          </div>

          <div onDrop={handleDrop} onDragOver={handleDragOver} onDragLeave={handleDragLeave} className={`rounded-xl border border-dashed px-5 py-8 text-center transition-colors sm:py-9 ${isDragging ? 'border-primary bg-accent' : 'border-[var(--intake-border)] bg-[var(--intake-background)] hover:border-primary'}`}>
            <FileScan className="mx-auto size-7 text-primary" strokeWidth={1.4} aria-hidden="true" />
            <p className="mx-auto mt-4 max-w-sm text-sm leading-6 text-foreground">{copy.drop}</p>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-x-5 gap-y-2">
              <Button type="button" variant="outline" className="border-border bg-card px-5 hover:border-primary hover:bg-card" onClick={() => fileInputRef.current?.click()}>{copy.choose}</Button>
              <button type="button" className="min-h-11 rounded-sm text-xs font-medium text-primary underline underline-offset-4 transition-colors hover:text-secondary-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-wait disabled:opacity-60" onClick={handleLoadSample} disabled={isLoadingSample || isLoading}>{isLoadingSample ? copy.sampleLoading : copy.sample}</button>
            </div>
            <input ref={fileInputRef} type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={handleFilePicked} className="hidden" />
            <p className="mt-4 font-mono text-[11px] text-muted-foreground">{copy.formats}</p>
          </div>

          {fileError && <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-800">{fileError}</p>}
          {file && !fileError && <div className="flex items-center justify-between gap-3 rounded-md border border-border bg-[var(--intake-background)] p-3"><div className="flex min-w-0 items-center gap-3"><FileText className="size-5 shrink-0 text-primary" aria-hidden="true" /><div className="min-w-0"><p className="truncate text-sm font-medium">{file.name}</p><p className="font-mono text-[11px] tabular-nums text-muted-foreground">{formatFileSize(file.size)}</p></div></div><Button variant="ghost" size="icon" aria-label={copy.remove} onClick={() => { selectionIdRef.current += 1; setFile(null); setUploadFile(null); setIsPreparing(false); setApiError(null) }}><X size={16} /></Button></div>}
          {apiError && <div role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-800"><p className="font-medium">{apiError.message}</p>{apiError.hint && <p className="mt-1">{apiError.hint}</p>}</div>}
          <Button type="button" size="lg" className="h-11 w-full rounded-lg bg-primary font-medium text-primary-foreground transition-colors hover:bg-[var(--primary-hover)] disabled:bg-[var(--disabled-action-bg)] disabled:text-[var(--disabled-action-text)] disabled:opacity-100" onClick={handleAnalyse} disabled={!uploadFile || isPreparing}>{isPreparing ? copy.preparingImage : copy.read}</Button>
        </CardContent>
      </Card>

      <div className="max-w-lg border-t border-border pt-6 lg:col-start-1 lg:row-start-2">
        <div className="flex items-start gap-5"><p className="font-mono text-[1.75rem] leading-none tabular-nums text-foreground">2,174</p><p className="max-w-xs text-sm leading-6 text-muted-foreground">{copy.metricProcedures}. {copy.metricReviewHelp}.</p></div>
        <p className="mt-6 max-w-md text-xs leading-5 text-muted-foreground">{copy.footnote}</p>
      </div>
    </main>
  )
}
