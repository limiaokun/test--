import { formatValidationStatus } from '../../lib/validationLabels'
import type { ValidationRunStatus } from '../../types/platform'

const TONE: Record<string, string> = {
  PASSED: 'bg-success/15 text-success border-success/30',
  FAILED: 'bg-danger/15 text-danger border-danger/30',
  BLOCKED: 'bg-warning/15 text-warning border-warning/30',
  RUNNING: 'bg-primary/15 text-primary border-primary/30',
  QUEUED: 'bg-primary/10 text-primary border-primary/20',
  CANCELLED: 'bg-surface-hover text-text-muted border-border',
  TIMEOUT: 'bg-danger/20 text-danger border-danger/40',
  SKIPPED: 'bg-surface-hover text-text-muted border-border',
  NOT_RUN: 'bg-surface-hover text-text-muted border-border',
}

export function TestStatusBadge({ status }: { status: ValidationRunStatus }) {
  const key = String(status || 'NOT_RUN').toUpperCase()
  const tone = TONE[key] ?? 'bg-surface-hover text-text-muted border-border'
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${tone}`}>
      {formatValidationStatus(key)}
    </span>
  )
}
