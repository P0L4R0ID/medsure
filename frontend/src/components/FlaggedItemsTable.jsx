import { Fragment, useState } from 'react'
import { formatRM } from '../utils.js'
import { COPY } from '../copy.js'
import { Badge } from './ui/badge.jsx'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/table.jsx'
import { ChevronDown } from 'lucide-react'
import FeeRangeBar from './FeeRangeBar.jsx'
import { calculateVisitScenario } from '../visitScenario.js'

const SEVERITY_STYLES = {
  red: {
    row: 'bg-red-50 border-l-4 border-red-500 hover:bg-red-100/70',
    badge: 'bg-red-100 text-red-700',
  },
  yellow: {
    row: 'bg-yellow-50 border-l-4 border-yellow-400 hover:bg-yellow-100/70',
    badge: 'bg-yellow-100 text-yellow-800',
  },
}

// Human-readable labels for flagging.py's flag_type identifiers. Falls back
// to a generic snake_case -> Title Case conversion for any type not listed
// here, so a future flag_type added on the backend doesn't render blank.
const FLAG_TYPE_LABELS = {
  legal_cap_violation: 'Legal Cap Violation',
  possible_overcharge: 'Possible Overcharge',
  pac_tier1_unbundling: 'Parliamentary Room-Charge Query',
  unbundling_concern: 'Unbundling Concern',
  tier_2_hansard_testimony_unbundling: 'Parliamentary Testimony Unbundling',
  tier_3_expert_documented_unbundling: 'Expert-Documented Unbundling',
  tier4_lab_panel_unbundling: 'Lab Panel Unbundling',
  tier4_procedure_pair_unbundling: 'Procedure Pair Unbundling',
  tier5_price_discrimination: 'Price Discrimination',
  drug_overcharge: 'Drug Overcharge',
  sst_exempt_violation: 'SST Exemption Violation',
  sst_consultation_query: 'Consultation SST Query',
  duplicate_charge: 'Duplicate Charge',
  quantity_plausibility: 'Quantity Plausibility',
  context_needed: 'Context Needed',
}

const FLAG_TYPE_LABELS_BM = {
  legal_cap_violation: 'Melebihi Had Fi Undang-undang',
  possible_overcharge: 'Kemungkinan Caj Berlebihan',
  pac_tier1_unbundling: 'Pertanyaan Caj Bilik Parlimen',
  unbundling_concern: 'Kebimbangan Caj Berasingan',
  tier_2_hansard_testimony_unbundling: 'Caj Berasingan dalam Keterangan Parlimen',
  tier_3_expert_documented_unbundling: 'Caj Berasingan Dilaporkan Pakar',
  tier4_lab_panel_unbundling: 'Pecahan Caj Panel Makmal',
  tier4_procedure_pair_unbundling: 'Pecahan Caj Pasangan Prosedur',
  tier5_price_discrimination: 'Perbezaan Harga Mengikut Kaedah Bayaran',
  drug_overcharge: 'Caj Ubat Melebihi Rujukan',
  sst_exempt_violation: 'Cukai pada Kategori Dikecualikan SST',
  sst_consultation_query: 'Pertanyaan SST Fi Perundingan',
  duplicate_charge: 'Caj Berulang',
  quantity_plausibility: 'Kuantiti Perlu Disemak',
  context_needed: 'Konteks Diperlukan',
}

function formatFlagType(flagType, language) {
  if (language === 'bm' && FLAG_TYPE_LABELS_BM[flagType]) return FLAG_TYPE_LABELS_BM[flagType]
  if (FLAG_TYPE_LABELS[flagType]) return FLAG_TYPE_LABELS[flagType]
  return (flagType || '')
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

/**
 * Flattens flagged_items (each carrying a "flags" list, since one item can
 * have multiple flags at different severities) into one row per flag --
 * Message and Source are per-flag values, not per-item ones, so a single
 * item with 3 flags renders as 3 rows. Flag type is shown only in the
 * expanded detail view, not as its own column.
 */
function flattenToRows(flaggedItems) {
  const rows = []
  for (const [itemIndex, item] of flaggedItems.entries()) {
    for (const flag of item.flags || []) {
      rows.push({ item, flag, itemIndex })
    }
  }
  // Red flags first, then yellow.
  return rows.sort((a, b) => {
    if (a.flag.severity === b.flag.severity) return 0
    return a.flag.severity === 'red' ? -1 : 1
  })
}

export default function FlaggedItemsTable({ language = 'en', flaggedItems, visitSelections = {}, onVisitSelection }) {
  const [expanded, setExpanded] = useState(() => new Set())
  const copy = COPY[language].flags

  const rows = flattenToRows(flaggedItems || [])

  const toggleRow = (key) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(key)) {
        next.delete(key)
      } else {
        next.add(key)
      }
      return next
    })
  }

  if (rows.length === 0) {
    return null
  }

  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card">
      <Table className="min-w-[760px]">
        <TableHeader className="bg-muted"><TableRow>{copy.columns.map((column) => <TableHead key={column} className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{column}</TableHead>)}</TableRow></TableHeader>
        <TableBody>
        {rows.map(({ item, flag, itemIndex }, i) => {
          const key = `${item.matched_id || item.item_name}-${flag.flag_type}-${i}`
          const style = SEVERITY_STYLES[flag.severity] || SEVERITY_STYLES.yellow
          const isOpen = expanded.has(key)
          const verifiedFee = item.reference_type === 'legal_cap' && item.verification?.tier === 'gazetted_law' && item.verification?.status === 'verified' && item.verification?.source_url
          const visitSelection = visitSelections[itemIndex] || 'unconfirmed'
          const scenario = flag.flag_type === 'context_needed' ? calculateVisitScenario(item, visitSelection) : null

          return (
            <Fragment key={key}>
              <TableRow className={`${style.row} cursor-pointer transition-colors`} onClick={() => toggleRow(key)}>
                <TableCell className="px-4 py-3"><button type="button" aria-expanded={isOpen} aria-controls={`flag-detail-${i}`} onClick={(event) => { event.stopPropagation(); toggleRow(key) }} className="flex min-h-11 items-center gap-2 rounded-md text-left font-medium text-foreground transition-colors hover:text-primary"><ChevronDown className={`size-4 shrink-0 text-primary transition-transform ${isOpen ? 'rotate-180' : ''}`} aria-hidden="true" />{item.item_name || copy.unknown}</button>{verifiedFee && <FeeRangeBar min={item.reference_min} max={item.reference_max} billed={item.quantity > 1 ? item.unit_price : item.total_price} language={language} />}</TableCell>
                <TableCell className="money-data px-4 py-3 text-foreground">{formatRM(item.total_price)}</TableCell>
                <TableCell className="max-w-[20rem] truncate px-4 py-3 text-sm text-foreground">{flag.message}</TableCell>
                <TableCell className="px-4 py-3 text-xs text-muted-foreground">{flag.source}</TableCell>
              </TableRow>

              {isOpen && (
                <TableRow id={`flag-detail-${i}`}><TableCell colSpan={4} className={`whitespace-normal px-6 py-5 text-sm ${flag.severity === 'red' ? 'bg-red-50' : 'bg-amber-50'}`}>
                  <Badge className={`mb-3 ${style.badge}`}>{formatFlagType(flag.flag_type, language)}</Badge>
                  {flag.flag_type === 'context_needed' && (flag.alternatives || item.alternatives)?.length > 0 && <div className="mb-5 rounded-lg border border-amber-200 bg-card p-4">
                    <p className="mb-3 font-medium text-foreground">{language === 'bm' ? 'Pilih jenis lawatan untuk melihat anggaran bersyarat' : 'Choose the visit type to see a conditional estimate'}</p>
                    <div className="print-hide inline-flex max-w-full flex-wrap gap-1 rounded-lg bg-secondary p-1" role="group" aria-label={language === 'bm' ? 'Jenis lawatan' : 'Visit type'}>
                      {[['unconfirmed', language === 'bm' ? 'Belum disahkan' : 'Unconfirmed'], ['initial', language === 'bm' ? 'Lawatan Awal' : 'Initial Visit'], ['followup', language === 'bm' ? 'Lawatan Susulan' : 'Follow-Up Visit']].map(([value, label]) => <button key={value} type="button" aria-pressed={visitSelection === value} onClick={() => onVisitSelection(itemIndex, value)} className={`min-h-11 rounded-md px-3 text-xs font-medium transition-colors ${visitSelection === value ? 'bg-card text-primary shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}>{label}</button>)}
                    </div>
                    {scenario && <><FeeRangeBar min={scenario.reference_min} max={scenario.reference_max} billed={scenario.billed ?? item.total_price} language={language} conditional />
                      <p className="text-xs leading-5 text-amber-900">{scenario.canCalculate ? `${language === 'bm' ? 'Lebihan bersyarat' : 'Conditional excess'}: ${formatRM(scenario.excess)}. ${language === 'bm' ? 'Sahkan jenis fasiliti, peranan doktor, masa dan bilangan lawatan sebelum menggunakan had ini.' : 'Confirm facility, clinician, timing, and number of visits before relying on this cap.'}` : (language === 'bm' ? 'Sahkan kuantiti dan harga seunit sebelum mengira lebihan.' : 'Confirm quantity and unit price before calculating excess.')}</p>
                    </>}
                  </div>}
                  <p className="mb-2 text-foreground">
                    <span className="font-semibold">{copy.full} </span>
                    {flag.message}
                  </p>
                  <dl className="mb-3 grid gap-1 text-foreground sm:grid-cols-2">
                    <div><dt className="font-semibold inline">{copy.billed} </dt><dd className="inline">{formatRM(item.total_price)}</dd></div>
                    <div><dt className="font-semibold inline">{copy.reference} </dt><dd className="inline">{flag.reference_max != null ? `RM${Number(flag.reference_max).toFixed(2)}` : copy.noCap}</dd></div>
                    <div><dt className="font-semibold inline">{copy.evidence} </dt><dd className="inline">{flag.source || copy.noSource}</dd></div>
                    <div><dt className="font-semibold inline">{copy.verification} </dt><dd className="inline">{flag.verification_status ? (language === 'bm' ? ({ verified: 'disahkan', pending_review: 'menunggu semakan', unverified: 'belum disahkan' }[flag.verification_status] || flag.verification_status.replaceAll('_', ' ')) : flag.verification_status.replaceAll('_', ' ')) : copy.notRecorded}</dd></div>
                    {flag.matched_name && <div><dt className="font-semibold inline">{copy.matched} </dt><dd className="inline">{flag.matched_name}</dd></div>}
                    {flag.match_confidence != null && <div><dt className="font-semibold inline">{copy.confidence} </dt><dd className="inline">{Number(flag.match_confidence).toFixed(1)}% {copy.confidenceNote}</dd></div>}
                    {flag.rule_id && <div><dt className="font-semibold inline">{copy.rule} </dt><dd className="inline">{flag.rule_id}</dd></div>}
                    {flag.clause_or_schedule && <div><dt className="font-semibold inline">{copy.clause} </dt><dd className="inline">{flag.clause_or_schedule}</dd></div>}
                  </dl>
                  {flag.source_url?.startsWith('https://') && (
                    <a href={flag.source_url} target="_blank" rel="noopener noreferrer" className="mb-3 block w-fit rounded-sm font-medium text-primary underline underline-offset-2 transition-colors hover:text-secondary-foreground">{copy.sourceLink}</a>
                  )}
                  <p className="text-foreground">
                    <span className="font-semibold">{copy.action} </span>
                    {flag.action}
                  </p>
                </TableCell></TableRow>
              )}
            </Fragment>
          )
        })}
        </TableBody>
      </Table>
    </div>
  )
}
