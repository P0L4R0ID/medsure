import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { analyseBill } from '../api.js'
import AnalysingScreen from '../components/AnalysingScreen.jsx'
import BillPreview from '../components/BillPreview.jsx'
import { COPY } from '../copy.js'
import { Button } from '../components/ui/button.jsx'
import { Card, CardContent } from '../components/ui/card.jsx'
import { Input } from '../components/ui/input.jsx'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table.jsx'
import { Plus, RotateCcw } from 'lucide-react'
import { toast } from 'sonner'

function looksNonItemised(items, initialDetection) {
  const billable = items.filter((item) => item.item_name.trim() && Number(item.total_price) > 0)
  if (billable.length === 0) return Boolean(initialDetection)
  if (billable.length < 3) return true
  const broad = /^(hospital charges?|medical treatment|treatment charges?|surgical\s*(?:&|and)\s*ward package|surgery package|hospitalisation package|medical package|caj hospital|caj rawatan|pakej\s*(?:pembedahan|rawatan))(?:\s*[-:/].*)?$/i
  return billable.filter((item) => broad.test(item.item_name.trim())).length > billable.length / 2
}

export default function ReviewPage({ language, reviewData, sourceFile, setSourceFile, setBillData, setReviewedPayload }) {
  const navigate = useNavigate()
  const copy = COPY[language].review
  const [items, setItems] = useState(() =>
    (reviewData?.line_items || []).map((item) => ({
      ...item,
      item_name: item.item_name || '',
      quantity: item.quantity ?? '',
      unit_price: item.unit_price ?? '',
      total_price: item.total_price ?? '',
    }))
  )
  const [confirmed, setConfirmed] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selectedPage, setSelectedPage] = useState(1)
  const [selectedItem, setSelectedItem] = useState(null)

  const likelyNonItemised = looksNonItemised(items, reviewData?.non_itemised?.detected)

  if (!reviewData) return <Navigate to="/" replace />

  const updateItem = (index, field, value) => {
    setItems((previous) => previous.map((item, position) =>
      position === index ? { ...item, [field]: value } : item
    ))
    setConfirmed(false)
  }

  const addItem = () => {
    setItems((previous) => [...previous, {
      item_name: '', quantity: '', unit_price: '', total_price: '',
      raw_text: '', page_number: selectedPage, line_number: null,
    }])
  }

  const removeItem = (index) => {
    setItems((previous) => previous.filter((_, position) => position !== index))
    setSelectedItem(null)
    setConfirmed(false)
  }

  const selectItem = (index) => {
    setSelectedItem(index)
    const page = Number(items[index]?.page_number)
    if (page >= 1 && page <= Math.max(1, Number(reviewData.file_info.pages) || 1)) {
      setSelectedPage(page)
    }
  }

  const validItems = (items.length > 0 || reviewData.non_itemised?.detected) && items.every((item) =>
    item.item_name.trim() && item.total_price !== '' &&
    Number.isFinite(Number(item.total_price)) && Number(item.total_price) >= 0 &&
    (item.quantity === '' || (Number.isInteger(Number(item.quantity)) && Number(item.quantity) >= 1)) &&
    (item.unit_price === '' || (Number.isFinite(Number(item.unit_price)) && Number(item.unit_price) >= 0))
  )
  const canAnalyse = Boolean(sourceFile) && confirmed && validItems

  const buildReviewedPayload = () => ({
    bill_type: 'private',
    facility_type: 'private_hospital',
    letter_mode: 'local',
    letter_purpose: likelyNonItemised ? 'itemisation_request' : 'inquiry',
    currency: 'RM',
    confirmed: true,
    filename: reviewData.file_info.filename,
    pages: reviewData.file_info.pages,
    raw_text: reviewData.raw_text,
    line_items: items.map((item) => ({
      item_name: item.item_name.trim(),
      quantity: item.quantity === '' ? null : Number(item.quantity),
      unit_price: item.unit_price === '' ? null : Number(item.unit_price),
      total_price: Number(item.total_price),
      page_number: item.page_number,
      line_number: item.line_number,
      raw_text: item.raw_text || '',
    })),
  })

  const handleAnalyse = async () => {
    if (!canAnalyse) return
    setError('')
    setLoading(true)
    try {
      const reviewedPayload = buildReviewedPayload()
      const result = await analyseBill(reviewedPayload)
      setReviewedPayload(reviewedPayload)
      setBillData(result)
      setSourceFile(null)
      toast.success(language === 'bm' ? 'Analisis bil selesai.' : 'Bill analysis complete.')
      navigate('/results')
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setLoading(false)
    }
  }

  if (loading) return <AnalysingScreen language={language} fileName={reviewData.file_info.filename} />

  return (
    <main id="main-content" className="max-w-7xl mx-auto px-4 py-10 space-y-6 sm:px-6">
      <div>
        <h1 className="font-heading text-2xl font-bold text-foreground">{copy.title}</h1>
        <p className="text-sm text-muted-foreground mt-2">{copy.intro}</p>
        <p className="tabular-data text-sm text-muted-foreground">{reviewData.file_info.filename} · {copy.pageCount(reviewData.file_info.pages)}</p>
      </div>

      {items.length === 0 && (
        <Card className="border-border bg-card py-0"><CardContent className="flex flex-wrap items-center justify-between gap-4 p-6"><p className="max-w-2xl text-sm text-foreground">{copy.empty}</p><div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => { setSourceFile(null); navigate('/') }}><RotateCcw size={16} />{language === 'bm' ? 'Cuba foto lain' : 'Try another photo'}</Button><Button onClick={addItem}><Plus size={16} />{language === 'bm' ? 'Tambah baris pertama' : 'Add first row'}</Button></div></CardContent></Card>
      )}

      {likelyNonItemised && <div role="status" className="rounded-lg border border-border bg-secondary p-4 text-sm leading-6 text-secondary-foreground">{copy.nonItemisedHint}</div>}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] lg:items-start">
      <BillPreview language={language} sourceFile={sourceFile} pageCount={reviewData.file_info.pages} selectedPage={selectedPage} onPageChange={setSelectedPage} />
      <div className="space-y-5 min-w-0">
      <Card className="gap-0 border-border py-0 shadow-sm">
        <div className="px-4 pt-4">
          <h2 className="font-semibold text-foreground">{copy.rows}</h2>
          <p className="text-sm text-muted-foreground">{copy.rowsHelp}</p>
        </div>
        <Table className="min-w-[670px]">
          <TableHeader className="bg-muted text-left"><TableRow>
            {copy.columns.map((column) => <TableHead key={column} className="p-3">{column}</TableHead>)}
          </TableRow></TableHeader>
          <TableBody>
            {items.map((item, index) => {
              const ocrInputClass = item.needs_review ? 'border-amber-500 bg-amber-50/60' : ''
              return (
              <TableRow key={index} onFocusCapture={() => selectItem(index)} onClick={() => selectItem(index)} className={selectedItem === index ? 'bg-secondary' : item.needs_review ? 'bg-amber-50/40' : ''}>
                <TableCell className="p-2"><select aria-label={`${copy.item} ${index + 1} ${copy.columns[0]}`} className="h-11 rounded-lg border border-input bg-card px-2 transition-colors hover:border-primary" value={item.page_number || selectedPage} onChange={(e) => { const page = Number(e.target.value); updateItem(index, 'page_number', page); setSelectedPage(page) }}>
                  {Array.from({ length: Math.max(1, Number(reviewData.file_info.pages) || 1) }, (_, page) => <option key={page + 1} value={page + 1}>{page + 1}</option>)}
                </select></TableCell>
                <TableCell className="p-2"><Input aria-label={`${copy.item} ${index + 1} ${copy.columns[1]}${item.needs_review ? ` — ${copy.checkOcr}` : ''}`} className={`h-11 min-w-44 ${ocrInputClass}`} value={item.item_name} onChange={(e) => updateItem(index, 'item_name', e.target.value)} /></TableCell>
                <TableCell className="p-2"><Input aria-label={`${copy.item} ${index + 1} ${copy.columns[2]}${item.needs_review ? ` — ${copy.checkOcr}` : ''}`} type="number" min="1" className={`h-11 w-20 ${ocrInputClass}`} value={item.quantity} onChange={(e) => updateItem(index, 'quantity', e.target.value)} /></TableCell>
                <TableCell className="p-2"><Input aria-label={`${copy.item} ${index + 1} ${copy.columns[3]}${item.needs_review ? ` — ${copy.checkOcr}` : ''}`} type="number" min="0" step="0.01" className={`tabular-data h-11 w-28 ${ocrInputClass}`} value={item.unit_price} onChange={(e) => updateItem(index, 'unit_price', e.target.value)} /></TableCell>
                <TableCell className="p-2"><Input aria-label={`${copy.item} ${index + 1} ${copy.columns[4]}${item.needs_review ? ` — ${copy.checkOcr}` : ''}`} type="number" min="0" step="0.01" className={`tabular-data h-11 w-28 ${ocrInputClass} ${item.total_price === '' ? 'border-amber-600 bg-amber-50' : ''}`} value={item.total_price} onChange={(e) => updateItem(index, 'total_price', e.target.value)} /></TableCell>
                <TableCell className="p-2"><Button type="button" variant="ghost" className="text-destructive" onClick={() => removeItem(index)}>{copy.remove}</Button></TableCell>
              </TableRow>
              )
            })}
          </TableBody>
        </Table>
        <Button type="button" variant="outline" className="m-4" onClick={() => { addItem(); setConfirmed(false) }}><Plus size={16} aria-hidden="true" />{copy.add(selectedPage)}</Button>
      </Card>

      <details className="rounded-lg bg-muted/40 p-4">
        <summary className="cursor-pointer font-medium transition-colors hover:text-primary">{copy.raw}</summary>
        <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap text-xs text-foreground">{reviewData.raw_text || copy.noText}</pre>
      </details>

      <div className="space-y-3 rounded-lg bg-secondary/60 p-5">
          {!validItems && <p className="text-amber-800 text-sm">{copy.invalid}</p>}
          {error && <p className="text-red-700" role="alert">{error}</p>}
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm text-secondary-foreground"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="size-4 accent-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" />{copy.confirmed}</label>
          <Button type="button" size="lg" disabled={!canAnalyse} onClick={handleAnalyse} className="min-h-11 w-full">{copy.analyse}</Button>
      </div>
      </div>
      </div>
      <Button type="button" variant="outline" onClick={() => { setSourceFile(null); navigate('/') }}>{copy.another}</Button>
    </main>
  )
}
