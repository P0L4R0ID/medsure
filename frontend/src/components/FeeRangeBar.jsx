import { formatRM } from '../utils.js'

export default function FeeRangeBar({ min, max, billed, language = 'en', conditional = false }) {
  if (min == null || max == null || billed == null) return null
  const floor = Number(min)
  const cap = Number(max)
  const charge = Number(billed)
  if (![floor, cap, charge].every(Number.isFinite) || cap <= 0 || floor < 0 || floor > cap) return null

  const scale = Math.max(cap * 1.18, charge * 1.08)
  const start = (floor / scale) * 100
  const end = (cap / scale) * 100
  const marker = Math.min(98, (charge / scale) * 100)
  const overCap = charge > cap
  const label = language === 'bm'
    ? `${conditional ? 'Julat andaian' : 'Julat fi disahkan'} ${formatRM(floor)} hingga ${formatRM(cap)}. Dicaj ${formatRM(charge)}${overCap ? ', melebihi had' : ', dalam had'}.`
    : `${conditional ? 'Assumed range' : 'Verified fee range'} ${formatRM(floor)} to ${formatRM(cap)}. Billed ${formatRM(charge)}${overCap ? ', above cap' : ', within cap'}.`

  return <figure className="my-4 max-w-lg" role="img" aria-label={label}>
    <div className="relative h-2 rounded-full bg-[#EFECE6]" aria-hidden="true">
      <span className="absolute top-0 h-2 rounded-full bg-[#0B3B36]" style={{ left: `${start}%`, width: `${end - start}%` }} />
      <span className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow-sm ${overCap ? 'bg-red-700' : 'bg-[#0B3B36]'}`} style={{ left: `${marker}%` }} />
    </div>
    <figcaption className="mt-3 flex flex-wrap justify-between gap-x-4 gap-y-1 text-xs text-muted-foreground">
      <span>{conditional ? (language === 'bm' ? 'Julat andaian' : 'Assumed range') : (language === 'bm' ? 'Julat fi disahkan' : 'Verified fee range')} {formatRM(floor)}–{formatRM(cap)}</span>
      <span className={overCap ? 'font-semibold text-red-800' : 'font-medium text-primary'}>{language === 'bm' ? 'Dicaj' : 'Billed'} {formatRM(charge)}{overCap ? (language === 'bm' ? ' · melebihi had' : ' · above cap') : ''}</span>
    </figcaption>
  </figure>
}
