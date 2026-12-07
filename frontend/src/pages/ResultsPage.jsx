import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import FlaggedItemsTable from '../components/FlaggedItemsTable.jsx'
import PatientPackage from '../components/PatientPackage.jsx'
import EscalationRoadmap from '../components/EscalationRoadmap.jsx'
import { formatRM } from '../utils.js'
import { COPY } from '../copy.js'
import { Button } from '../components/ui/button.jsx'
import { Card, CardContent } from '../components/ui/card.jsx'
import { Badge } from '../components/ui/badge.jsx'
import { ArrowRight, CircleCheck, RotateCcw, ShieldCheck } from 'lucide-react'
import FeeRangeBar from '../components/FeeRangeBar.jsx'
import { calculateVisitScenario } from '../visitScenario.js'
import LetterCustomization from '../components/LetterCustomization.jsx'

function bulletsFromString(text) {
  const bullets = []
  for (const rawLine of (text || '').split('\n')) {
    const line = rawLine.trim()
    if (!line) continue
    const startsBullet = /^[-•]\s+|^\d+[.)]\s+/.test(line)
    const content = line.replace(/^[-•]\s+|^\d+[.)]\s+/, '')
    if (startsBullet || bullets.length === 0) bullets.push(content)
    else bullets[bullets.length - 1] += ` ${content}`
  }
  return bullets
}

export default function ResultsPage({ language, billData, setBillData, reviewedPayload, setReviewedPayload, setReviewData, setSourceFile }) {
  const navigate = useNavigate()
  const copy = COPY[language].results
  const [visitSelections, setVisitSelections] = useState({})

  if (!billData) {
    return <Navigate to="/" replace />
  }

  const handleAnalyseAnother = () => {
    setBillData(null)
    setReviewData(null)
    setReviewedPayload(null)
    setSourceFile(null)
    navigate('/')
  }

  const { flags, letter, file_info: fileInfo } = billData
  const { summary, flagged_items: flaggedItems, clean_items: cleanItems } = flags
  const hospitalName = flags.hospital_name
  const billDate = flags.bill_date
  const impact = billData.impact
  const conditionalItems = flaggedItems.flatMap((item, index) => {
    const scenario = calculateVisitScenario(item, visitSelections[index])
    return scenario?.canCalculate && scenario.excess > 0 ? [{ item, scenario }] : []
  })
  const conditionalExcess = conditionalItems.reduce((sum, entry) => sum + entry.scenario.excess, 0)
  const displayedExcess = Math.round(((impact?.potential_excess_rm || 0) + conditionalExcess) * 100) / 100
  const isDemo = billData.sample_demo === true
  const nonItemised = billData.non_itemised?.detected === true

  const rightsBullets = bulletsFromString(letter.your_rights)

  return (
    <main id="main-content" className="results-page max-w-6xl mx-auto px-4 py-10 space-y-8 sm:px-6">
      <div className="print-only"><p className="font-editorial text-3xl text-primary">MedSure</p><p className="text-sm text-foreground">{hospitalName} · {billDate}</p></div>
      {isDemo && <div className="rounded-xl border border-primary/25 bg-secondary p-4 sm:p-5"><p className="font-mono text-xs font-semibold uppercase tracking-wide text-primary">{copy.demoLabel}</p><p className="mt-2 text-sm leading-6 text-secondary-foreground">{copy.demoHelp}</p><Button variant="outline" className="print-hide mt-4 min-h-11" onClick={handleAnalyseAnother}><RotateCcw size={16} />{copy.resetDemo}</Button></div>}
      <div>
        <Badge variant="outline" className="mb-3 border-primary/25 bg-secondary text-secondary-foreground"><ShieldCheck className="size-3.5" />{language === 'bm' ? 'Semakan bersumber' : 'Source-aware review'}</Badge>
        <h1 className="font-heading text-3xl font-semibold tracking-tight text-foreground">{copy.title}</h1>
        <p className="text-muted-foreground text-sm mt-1">
          {fileInfo.filename} &middot; {copy.pages(fileInfo.pages)} &middot; {copy.scanned(fileInfo.total_lines)}
        </p>
      </div>

      {nonItemised && <div role="status" className="rounded-xl border border-border bg-secondary p-6"><p className="font-mono text-xs uppercase tracking-[0.14em] text-primary">{copy.nonItemisedEyebrow}</p><h2 className="mt-2 font-heading text-xl text-foreground">{copy.nonItemisedTitle}</h2><p className="mt-2 max-w-3xl text-sm leading-6 text-secondary-foreground">{copy.nonItemisedHelp}</p><a href="#patient-package" className="mt-4 inline-block min-h-11 rounded-sm py-2 text-sm font-medium text-primary underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{copy.itemisationAction}</a></div>}

      {language === 'bm' && <p className="rounded-lg bg-secondary p-4 text-sm text-secondary-foreground">{copy.generatedEnglish}</p>}

      {/* Summary card */}
      {!nonItemised && <div className="grid gap-4 sm:grid-cols-3">
        {[[summary.red_flags, copy.red, 'text-red-800', 'bg-red-700'], [summary.yellow_flags, copy.yellow, 'text-amber-800', 'bg-amber-700'], [cleanItems.length, copy.clean, 'text-emerald-800', 'bg-emerald-700']].map(([count, label, color, dot]) => <Card key={label} className="gap-0 border-border py-0 shadow-sm"><CardContent className="p-6"><div className="mb-3 flex items-center gap-2 text-sm font-medium text-muted-foreground"><span aria-hidden="true" className={`size-2.5 rounded-full ${dot}`} />{label}</div><p className={`tabular-data font-heading text-4xl font-semibold ${color}`}>{count}</p></CardContent></Card>)}
      </div>}

      {!nonItemised && impact && <section aria-label={copy.potential} className="grid gap-6 lg:grid-cols-2">
        <Card className="gap-0 border border-red-200 bg-red-50/40 py-0"><CardContent className="p-6">
          <h2 className="text-base font-semibold text-foreground">{copy.potential}</h2>
          <p className="mt-3 font-mono text-3xl tabular-nums text-red-800" aria-live="polite">{formatRM(displayedExcess)}</p>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{copy.potentialHelp}</p>
          {conditionalExcess > 0 && <p className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">{language === 'bm' ? `Termasuk ${formatRM(conditionalExcess)} berdasarkan jenis lawatan yang anda pilih. Ini anggaran bersyarat, bukan pelanggaran yang disahkan; caj ini mungkin juga muncul dalam jumlah nasihat.` : `Includes ${formatRM(conditionalExcess)} based on your selected visit type. This is a conditional scenario, not a verified violation; the charge may also appear in the advisory total.`}</p>}
          <ul className="mt-5 space-y-4 border-t border-red-200 pt-4">
            {impact.potential_excess_items.map((item, i) => <li key={i} className="text-sm leading-6">
              <p className="font-medium text-foreground">{item.item_name}</p>
              <p className="mt-1 font-mono text-xs tabular-nums text-red-800 sm:text-sm">{copy.arithmetic(formatRM(item.billed_rm), formatRM(item.verified_cap_rm), formatRM(item.potential_excess_rm))}</p>
              <p className="mt-1 text-xs text-muted-foreground">{item.source} · {item.clause_or_schedule}</p>
              {item.source_url && <a className="text-xs text-primary underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" href={item.source_url} target="_blank" rel="noopener noreferrer">{copy.sourceLink}</a>}
              <ul className="mt-2 list-disc pl-5 text-xs text-muted-foreground">{item.assumption_codes.map((code) => <li key={code}>{copy.assumptions[code]}</li>)}</ul>
            </li>)}
            {conditionalItems.map(({ item, scenario }, i) => <li key={`scenario-${i}`} className="border-t border-amber-200 pt-3 text-sm leading-6"><p className="font-medium text-foreground">{item.item_name} · {language === 'bm' ? 'andaian' : 'assumed visit'}</p><p className="font-mono text-xs tabular-nums text-amber-900 sm:text-sm">{formatRM(scenario.billed)} − {formatRM(scenario.reference_max)} = {formatRM(scenario.excess)}{item.quantity > 1 ? ` × ${item.quantity}` : ''}</p></li>)}
          </ul>
        </CardContent></Card>
        <Card className="gap-0 border border-amber-200 bg-amber-50/40 py-0"><CardContent className="p-6">
          <h2 className="text-base font-semibold text-foreground">{copy.advisoryAmount}</h2>
          <p className="mt-3 font-mono text-3xl tabular-nums text-amber-800">{formatRM(impact.advisory_amount_rm)}</p>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{copy.advisoryHelp}</p>
          <ul className="mt-5 space-y-2 border-t border-amber-200 pt-4 text-sm">{impact.advisory_items.map((item, i) => <li key={i} className="flex justify-between gap-3"><span>{item.item_name}</span><span className="font-mono tabular-nums">{formatRM(item.billed_rm)}</span></li>)}</ul>
        </CardContent></Card>
      </section>}

      <div className="print-hide grid gap-6 lg:grid-cols-2">
        <Card className="gap-0 border border-border bg-secondary py-0"><CardContent className="p-6"><h2 className="mb-3 font-heading text-lg font-semibold text-secondary-foreground">{copy.summary}</h2><p className="text-sm leading-7 text-secondary-foreground">{letter.bill_summary}</p></CardContent></Card>
        <Card className="gap-0 border border-border py-0"><CardContent className="p-6"><h2 className="mb-3 font-heading text-lg font-semibold">{copy.rights}</h2><ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-foreground">{rightsBullets.map((bullet, i) => <li key={i}>{bullet}</li>)}</ul></CardContent></Card>
      </div>

      {/* Flagged items table */}
      {!nonItemised && <div>
        <h2 className="mb-2 font-heading text-xl font-semibold text-foreground">{copy.flagged}</h2>
        <p className="mb-4 text-sm text-muted-foreground">{copy.evidenceHelp}</p>
        {flaggedItems.length === 0 && <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-6"><p className="text-sm text-muted-foreground">{language === 'bm' ? 'Tiada caj ditandakan. Semak senarai tanpa isyarat di bawah; OCR masih boleh tersilap.' : 'No charges were flagged. Review the no-flags list below; OCR can still make mistakes.'}</p><Button variant="outline" onClick={handleAnalyseAnother}>{copy.another}<ArrowRight size={16} /></Button></div>}
        <FlaggedItemsTable language={language} flaggedItems={flaggedItems} visitSelections={visitSelections} onVisitSelection={(index, value) => setVisitSelections((previous) => ({ ...previous, [index]: value }))} />
      </div>}

      {/* Items without flags may still be unrecognised or incorrectly read. */}
      {!nonItemised && <details className="rounded-xl border border-border border-l-4 border-l-emerald-600 bg-card p-5">
        <summary className="cursor-pointer font-semibold text-foreground transition-colors hover:text-primary">
          <CircleCheck className="mr-2 inline size-5 align-text-bottom text-emerald-700" aria-hidden="true" />{copy.clean} ({cleanItems.length}) — {copy.cleanCaution}
        </summary>
        <ul className="mt-4 space-y-2 border-t border-border pt-4 text-sm text-foreground">
          {cleanItems.map((item, i) => (
            <li key={i}><div className="flex justify-between gap-4"><span className="min-w-0 break-words">{item.item_name || copy.unknown}</span><span className="money-data shrink-0 tabular-nums">{formatRM(item.total_price)}</span></div>{item.reference_type === 'legal_cap' && item.verification?.tier === 'gazetted_law' && item.verification?.status === 'verified' && item.verification?.source_url && <FeeRangeBar min={item.reference_min} max={item.reference_max} billed={item.quantity > 1 ? item.unit_price : item.total_price} language={language} />}</li>
          ))}
        </ul>
      </details>}

      {/* Action steps */}
      {!nonItemised && <Card className="print-hide gap-0 border border-border py-0 shadow-sm"><CardContent className="p-6">
        <h2 className="mb-3 font-heading text-xl font-semibold text-foreground">{copy.steps}</h2>
        <ol className="list-decimal list-inside space-y-2 text-sm leading-6 text-foreground">
          {letter.action_steps.map((step, i) => (
            <li key={i}>{step}</li>
          ))}
        </ol>
      </CardContent></Card>}

      {!nonItemised && <aside className="rounded-lg border border-border bg-[#FAF9F6] px-5 py-4 sm:px-6" aria-label={copy.industryGuideTitle}>
        <h2 className="text-sm font-medium text-[#0B3B36]">{copy.industryGuideTitle}</h2>
        <p className="mt-1 text-sm leading-6 text-muted-foreground">{copy.industryGuideNote}{' '}
          <a href="https://www.liam.org.my/about/healthcare/index.html" target="_blank" rel="noopener noreferrer" className="font-medium text-[#0B3B36] underline underline-offset-4 transition-colors hover:text-[#082C28] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{copy.industryGuideLink}</a>
        </p>
      </aside>}

      <div className="print-hide"><EscalationRoadmap language={language} nonItemised={nonItemised} /></div>

      {/* Patient package */}
      <div id="patient-package">
        <h2 className="mb-3 font-heading text-xl font-semibold text-foreground">{copy.package}</h2>
        <LetterCustomization language={language} billData={billData} reviewedPayload={reviewedPayload} onRegenerated={(result) => setBillData((previous) => ({ ...previous, letter: result.letter, letter_purpose: result.letter_purpose }))} />
        <PatientPackage language={language} letter={letter} hospitalName={hospitalName} billDate={billDate} requestMode={billData.letter_purpose === 'itemisation_request'} />
      </div>

      {/* Analyse another bill */}
      <div className="print-hide text-center pt-4">
        <Button size="lg" className="min-h-11" onClick={handleAnalyseAnother}><RotateCcw size={17} />{isDemo ? copy.resetDemo : copy.another}</Button>
      </div>
    </main>
  )
}
