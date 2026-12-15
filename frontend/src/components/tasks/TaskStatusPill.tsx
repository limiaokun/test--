import { taskStatusMeta } from '../../lib/taskCopy'

export function TaskStatusPill({
  status,
  className = '',
}: {
  status?: string | null
  className?: string
}) {
  const meta = taskStatusMeta(status)
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${meta.badge} ${className}`.trim()}
      title={meta.description}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  )
}
