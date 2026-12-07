import { COPY } from '../copy.js'

const REGULATIONS = 'https://www.msqh.com.my/web/index.php/guidelines?download=62%3Aprivate-healthcare-facilities-and-services-regulation-2006'
const CKAPS = 'https://myckaps.spab.gov.my/'

export default function EscalationRoadmap({ language, nonItemised }) {
  const copy = COPY[language].roadmap
  return <section aria-labelledby="roadmap-title" className="rounded-xl border border-border bg-card p-6 sm:p-8">
    <div className="max-w-2xl">
      <p className="font-mono text-xs uppercase tracking-[0.14em] text-primary">{copy.eyebrow}</p>
      <h2 id="roadmap-title" className="mt-2 font-heading text-xl font-medium tracking-tight text-foreground">{copy.title}</h2>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">{nonItemised ? copy.introRequest : copy.intro}</p>
    </div>
    <ol className="mt-6 grid gap-0 md:grid-cols-3 md:gap-6">
      {copy.steps.map((step, index) => <li key={step.title} className="border-t border-border py-5 md:py-6">
        <span className="font-mono text-xs tabular-nums text-primary">0{index + 1}</span>
        <h3 className="mt-3 text-sm font-semibold text-foreground">{step.title}</h3>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">{step.description}</p>
        {index > 0 && <a href={index === 1 ? REGULATIONS : CKAPS} target="_blank" rel="noopener noreferrer" className="mt-3 inline-block min-h-11 rounded-sm py-2 text-sm font-medium text-primary underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{index === 1 ? copy.regulationsLink : copy.ckapsLink}</a>}
      </li>)}
    </ol>
  </section>
}
