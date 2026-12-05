import { formatStatus } from '../../lib/format'
import type { JobStatus } from '../../types/status'

const TONE: Record<string, string> = {
  pending: 'bg-primary/15 text-primary border-primary/30',
  running: 'bg-warning/15 text-warning border-warning/30',
  succeeded: 'bg-success/15 text-success border-success/30',
  failed: 'bg-danger/15 text-danger border-danger/30',
  dead: 'bg-danger/20 text-danger border-danger/40',
  cancelled: 'bg-surface-hover text-text-muted border-border',
}

export function StatusBadge({ status }: { status: JobStatus }) {
  const key = String(status || '').toLowerCase()
  const tone = TONE[key] ?? 'bg-surface-hover text-text-muted border-border'
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${tone}`}>
      {formatStatus(status)}
    </span>
  )
}
