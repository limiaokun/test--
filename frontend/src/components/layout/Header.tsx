import { formatDateTime } from '../../lib/format'

export function Header({
  title,
  subtitle,
  generatedAt,
  operator,
  stale,
  onRefresh,
  actions,
}: {
  title: string
  subtitle?: string
  generatedAt?: string | null
  operator?: string | null
  stale?: boolean
  onRefresh?: () => void
  actions?: React.ReactNode
}) {
  return (
    <header className="flex h-16 items-center justify-between gap-4 border-b border-border px-8">
      <div className="min-w-0">
        <h1 className="truncate text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle ? <p className="truncate text-sm text-text-muted">{subtitle}</p> : null}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-3">
        <div className="text-right text-xs text-text-muted">
          <div>更新于 {formatDateTime(generatedAt)}</div>
          <div>
            操作者 <span className="font-mono text-text">{operator || '匿名'}</span>
            {stale ? <span className="ml-2 text-warning">数据可能已过期</span> : null}
          </div>
        </div>
        {actions}
        {onRefresh ? (
          <button
            type="button"
            onClick={onRefresh}
            className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover"
          >
            刷新
          </button>
        ) : null}
      </div>
    </header>
  )
}
