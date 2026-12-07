import { useState } from 'react'
import { slugify, extractYear, downloadText } from '../utils.js'
import { COPY } from '../copy.js'
import { Button } from './ui/button.jsx'
import { Card, CardContent } from './ui/card.jsx'
import { Tabs, TabsList, TabsTrigger, TabsContent } from './ui/tabs.jsx'
import { Copy, Download, Printer } from 'lucide-react'
import { toast } from 'sonner'

export default function PatientPackage({ language = 'en', letter, hospitalName, billDate, requestMode = false }) {
  const hospitalSlug = slugify(hospitalName)
  const year = extractYear(billDate)
  const copy = COPY[language].package

  const tabs = [
    {
      id: 'letter_en',
      label: requestMode ? copy.requestTabs[0] : copy.tabs[0],
      content: letter.hospital_letter?.english || '',
      filenameBase: `letter_english_${hospitalSlug}_${year}`,
    },
    {
      id: 'letter_bm',
      label: requestMode ? copy.requestTabs[1] : copy.tabs[1],
      content: letter.hospital_letter?.bahasa_malaysia || '',
      filenameBase: `letter_bahasa_malaysia_${hospitalSlug}_${year}`,
    },
    {
      id: 'escalation',
      label: copy.tabs[2],
      content: letter.escalation_guide || '',
      filenameBase: `escalation_guide_${hospitalSlug}_${year}`,
    },
    {
      id: 'script',
      label: copy.tabs[3],
      content: letter.verbal_script || '',
      filenameBase: `phone_script_${hospitalSlug}_${year}`,
    },
  ]

  const [activeId, setActiveId] = useState(tabs[0].id)
  const [copied, setCopied] = useState(false)

  const active = tabs.find((t) => t.id === activeId)
  const printLanguage = activeId === 'letter_bm' ? 'bm' : activeId === 'letter_en' ? 'en' : language
  const printLetter = printLanguage === 'bm' ? letter.hospital_letter?.bahasa_malaysia : letter.hospital_letter?.english

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(active.content)
    } catch {
      // navigator.clipboard can reject under restrictive permissions
      // policies (some embedded/iframe contexts, older browsers) --
      // fall back to the legacy execCommand approach via a hidden textarea
      // so the button still works instead of silently doing nothing.
      const textarea = document.createElement('textarea')
      textarea.value = active.content
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      let copiedWithFallback = false
      try {
        copiedWithFallback = document.execCommand('copy')
      } catch {
        copiedWithFallback = false
      } finally {
        document.body.removeChild(textarea)
      }
      if (!copiedWithFallback) {
        toast.error(language === 'bm' ? 'Tidak dapat menyalin teks. Cuba pilih dan salin secara manual.' : 'Could not copy the text. Please select and copy it manually.')
        return
      }
    }
    setCopied(true)
    toast.success(language === 'bm' ? 'Disalin ke papan klip.' : 'Copied to clipboard.')
    setTimeout(() => setCopied(false), 2000)
  }

  const handleDownload = () => {
    try {
      downloadText(`${active.filenameBase}.txt`, active.content)
      toast.success(language === 'bm' ? 'Fail teks dimuat turun.' : 'Text file downloaded.')
    } catch {
      toast.error(language === 'bm' ? 'Muat turun gagal. Cuba lagi.' : 'Download failed. Please try again.')
    }
  }

  return (
    <div>
    <Tabs value={activeId} onValueChange={(value) => { setActiveId(value); setCopied(false) }}>
      <div className="print-hide mb-4 flex flex-wrap items-center justify-between gap-3">
      <TabsList variant="line" className="max-w-full flex-wrap justify-start gap-1">
        {tabs.map((tab) => (
          <TabsTrigger
            key={tab.id}
            value={tab.id}
            className="min-h-11 px-4"
          >
            {tab.label}
          </TabsTrigger>
        ))}
      </TabsList>
      <Button type="button" variant="outline" className="min-h-11" onClick={() => window.print()}><Printer size={16} aria-hidden="true" />{language === 'bm' ? 'Cetak / Eksport Pakej' : 'Print / Export Packet'}</Button>
      </div>

      {tabs.map((tab) => <TabsContent className="print-hide" key={tab.id} value={tab.id}><Card className="gap-0 border border-border py-0 shadow-sm"><CardContent className="p-6"><div className="mb-5 flex flex-wrap justify-end gap-2"><Button variant="outline" onClick={handleCopy}><Copy size={16} />{copied ? copy.copied : copy.copy}</Button><Button onClick={handleDownload}><Download size={16} />{copy.download}</Button></div><pre className="whitespace-pre-wrap font-sans text-sm leading-7 text-foreground">{tab.content}</pre></CardContent></Card></TabsContent>)}
    </Tabs>
    <article className="print-only print-letter"><h3 className="mb-4 font-heading text-lg font-semibold">{requestMode ? (printLanguage === 'bm' ? 'Permohonan Bil Terperinci' : 'Itemised Bill Request') : (printLanguage === 'bm' ? 'Surat Pertanyaan Hospital' : 'Hospital Inquiry Letter')}</h3><pre className="whitespace-pre-wrap font-sans text-sm leading-6">{printLetter || ''}</pre></article>
    </div>
  )
}
