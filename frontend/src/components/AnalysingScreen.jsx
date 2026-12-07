import { useEffect, useState } from 'react'
import { COPY } from '../copy.js'
import { Skeleton } from './ui/skeleton.jsx'
import { ScanLine } from 'lucide-react'

const OCR_STEPS = [
  { delay: 0 },
  { delay: 4000 },
  { delay: 13000 },
]

const ANALYSIS_STEPS = [
  { delay: 0 },
  { delay: 4000 },
  { delay: 13000 },
  { delay: 24000 },
]

const STEP_STYLES = {
  active: {
    container: 'border-primary/30 bg-secondary',
    label: 'text-secondary-foreground font-medium',
  },
  done: {
    container: 'border-border bg-card',
    label: 'text-primary',
  },
  pending: {
    container: 'border-border bg-background',
    label: 'text-muted-foreground',
  },
}

export default function AnalysingScreen({ language = 'en', fileName, mode = 'analysis' }) {
  const [stepIndex, setStepIndex] = useState(0)
  const steps = mode === 'ocr' ? OCR_STEPS : ANALYSIS_STEPS
  const copy = COPY[language].loading
  const labels = mode === 'ocr' ? copy.ocrSteps : copy.analysisSteps

  useEffect(() => {
    const timers = steps.slice(1).map((step, i) =>
      setTimeout(() => setStepIndex(i + 1), step.delay)
    )
    return () => timers.forEach(clearTimeout)
  }, [steps])

  return (
    <div className="mx-auto w-full max-w-xl px-4 py-12 text-center sm:py-20" role="status" aria-live="polite">
      <div className="relative mx-auto mb-8 h-20 w-20">
        <div className="absolute inset-0 rounded-full border-4 border-secondary" />
        <div className="absolute inset-0 rounded-full border-4 border-primary border-t-transparent animate-spin" />
        <div className="absolute inset-0 flex items-center justify-center">
          <ScanLine className="size-8 text-primary" aria-hidden="true" />
        </div>
      </div>

      <h2 className="font-heading text-xl font-semibold text-foreground mb-1">{mode === 'ocr' ? copy.ocrTitle : copy.analysisTitle}</h2>
      <p className="text-sm text-muted-foreground mb-8 truncate">{fileName}</p>

      <div className="space-y-3 text-left">
        {steps.map((step, i) => {
          const isDone = i < stepIndex
          const isActive = i === stepIndex
          const state = isActive ? 'active' : isDone ? 'done' : 'pending'
          const styles = STEP_STYLES[state]
          return (
            <div
              key={i}
              className={`flex items-center gap-3 rounded-lg border px-4 py-3 transition-colors ${styles.container}`}
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full">
                {isDone ? (
                  <svg className="h-5 w-5 text-primary" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
                  </svg>
                ) : isActive ? (
                  <span className="h-3 w-3 rounded-full bg-primary animate-pulse" />
                ) : (
                  <span className="h-2 w-2 rounded-full bg-border" />
                )}
              </span>
              <span className={`text-sm ${styles.label}`}>
                {labels[i]}
              </span>
            </div>
          )
        })}
      </div>

      <div className="mt-6 rounded-xl border border-border bg-card p-5 text-left" aria-hidden="true">
        <Skeleton className="mb-4 h-4 w-2/5" />
        <Skeleton className="mb-3 h-9 w-full" />
        <Skeleton className="mb-3 h-9 w-11/12" />
        <Skeleton className="h-9 w-4/5" />
      </div>

      <p className="text-xs text-muted-foreground mt-6">
        {copy.wait}
      </p>
    </div>
  )
}
