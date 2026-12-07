import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Menu, ShieldCheck } from 'lucide-react'
import { Button } from './ui/button.jsx'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from './ui/dialog.jsx'

const LABELS = {
  en: { upload: 'Upload', review: 'Review', results: 'Results', menu: 'Open navigation', navigation: 'Bill workflow', note: 'Review each charge before trusting a finding.' },
  bm: { upload: 'Muat naik', review: 'Semak', results: 'Hasil', menu: 'Buka navigasi', navigation: 'Aliran semakan bil', note: 'Semak setiap caj sebelum menerima sesuatu dapatan.' },
}

export default function AppShell({ language, setLanguage, hasReview, hasResults, children }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const copy = LABELS[language]
  const steps = [
    { to: '/', label: copy.upload, enabled: true },
    { to: '/review', label: copy.review, enabled: hasReview },
    { to: '/results', label: copy.results, enabled: hasResults },
  ]

  const renderStep = (step, index, mobile = false) => {
    const active = pathname === step.to
    const classes = `${mobile ? 'w-full justify-start px-3' : 'px-1'} inline-flex min-h-11 items-center gap-2 rounded-md text-xs transition-colors ${active ? 'font-semibold text-primary' : step.enabled ? 'text-muted-foreground hover:text-foreground' : 'cursor-not-allowed text-muted-foreground/65'}`
    const content = <><span className="font-mono text-[11px] tabular-nums">0{index + 1}</span><span>{step.label}</span></>
    return step.enabled
      ? <Link to={step.to} aria-current={active ? 'step' : undefined} className={classes} onClick={() => setMenuOpen(false)}>{content}</Link>
      : <span aria-disabled="true" className={classes}>{content}</span>
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground">{language === 'bm' ? 'Langkau ke kandungan' : 'Skip to content'}</a>
      <header className="border-b border-border bg-card">
        <div className="mx-auto grid h-16 max-w-6xl grid-cols-[1fr_auto] items-center gap-4 px-4 sm:px-6 md:grid-cols-[1fr_auto_1fr]">
          <Link to="/" className="flex min-h-11 w-fit items-center gap-2.5 rounded-md text-primary" aria-label="MedSure — home">
            <svg className="size-9 shrink-0" viewBox="0 0 48 48" fill="none" aria-hidden="true">
              <rect width="48" height="48" rx="10" fill="#F7F6F2" />
              <path d="M24 5 39 10V24C39 33 32 40 24 44C16 40 9 33 9 24V10L24 5Z" stroke="currentColor" strokeWidth="1.3" />
              <path d="M16 28V16L24 25L32 16V28" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <span className="flex flex-col justify-center gap-0.5">
              <span className="font-editorial text-[26px] leading-[0.9] tracking-[-0.02em]">MedSure</span>
              <span className="font-sans text-[8px] font-medium leading-none tracking-[0.16em] text-muted-foreground">MEDICAL BILL CLARITY</span>
            </span>
          </Link>

          <nav aria-label={copy.navigation} className="hidden md:block">
            <ol className="flex items-center gap-3">
              {steps.map((step, index) => <li key={step.to} className="flex items-center gap-3">{index > 0 && <span className="h-px w-6 bg-border" aria-hidden="true" />}{renderStep(step, index)}</li>)}
            </ol>
          </nav>

          <div className="flex items-center justify-end">
            <div className="hidden rounded-lg border border-border bg-secondary p-1 sm:flex" role="group" aria-label="Language / Bahasa">
              <button type="button" onClick={() => setLanguage('en')} aria-pressed={language === 'en'} className={`min-h-10 min-w-11 rounded-md px-3 text-xs font-medium transition-colors ${language === 'en' ? 'bg-card text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)]' : 'text-muted-foreground hover:text-foreground'}`}>EN</button>
              <button type="button" onClick={() => setLanguage('bm')} aria-pressed={language === 'bm'} className={`min-h-10 min-w-11 rounded-md px-3 text-xs font-medium transition-colors ${language === 'bm' ? 'bg-card text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)]' : 'text-muted-foreground hover:text-foreground'}`}>BM</button>
            </div>
            <Dialog open={menuOpen} onOpenChange={setMenuOpen}>
              <Button className="ml-2 md:hidden" variant="outline" size="icon-lg" aria-label={copy.menu} onClick={() => setMenuOpen(true)}><Menu size={19} /></Button>
              <DialogContent className="top-0 right-0 left-auto flex h-dvh max-h-dvh w-[min(21rem,100vw)] max-w-none translate-x-0 translate-y-0 flex-col justify-start gap-6 rounded-none border-l border-border p-6 sm:max-w-none">
                <DialogHeader><DialogTitle>{copy.navigation}</DialogTitle></DialogHeader>
                <nav aria-label={copy.navigation} className="grid gap-2">
                  {steps.map((step, index) => <div key={step.to}>{renderStep(step, index, true)}</div>)}
                </nav>
                <div className="flex flex-wrap gap-2 border-t border-border pt-5"><Button variant={language === 'en' ? 'default' : 'outline'} onClick={() => setLanguage('en')}>English</Button><Button variant={language === 'bm' ? 'default' : 'outline'} onClick={() => setLanguage('bm')}>Bahasa Malaysia</Button></div>
              </DialogContent>
            </Dialog>
          </div>
        </div>
      </header>
      {children}
      <footer className="mx-auto mt-12 flex max-w-6xl items-start gap-2 border-t border-border px-4 py-5 text-xs leading-5 text-muted-foreground sm:px-6">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />{copy.note}
      </footer>
    </div>
  )
}
