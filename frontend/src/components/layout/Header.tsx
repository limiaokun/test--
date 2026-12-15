import { formatDateTime } from '../../lib/format'
import { Icon } from '../common/Icon'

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
    <header className="sticky top-0 z-30 flex min-h-16 items-center justify-between gap-3 border-b border-border/80 bg-bg/90 px-4 py-3 backdrop-blur sm:px-6 lg:px-8">
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-xl font-semibold tracking-tight sm:text-2xl">
          {title}
        </h1>
        {subtitle ? (
          <p className="mt-0.5 truncate text-xs text-text-muted sm:text-sm">{subtitle}</p>
        ) : null}
      </div>
      <div className="flex shrink-0 items-center justify-end gap-2 sm:gap-3">
        <div className="hidden text-right text-xs text-text-muted lg:block">
          <div>更新于 {formatDateTime(generatedAt)}</div>
          <div>
            操作者{' '}
            <span className="text-text">
              {!operator || operator.toLowerCase() === 'anonymous' ? '匿名' : operator}
            </span>
            {stale ? <span className="ml-2 text-warning">数据可能已过期</span> : null}
          </div>
        </div>
        {actions}
        {onRefresh ? (
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex h-9 items-center justify-center gap-1.5 rounded-xl border border-border bg-surface px-3 text-sm transition hover:bg-surface-hover"
            aria-label="刷新"
          >
            <Icon name="refresh" className="h-4 w-4" />
            <span className="hidden sm:inline">刷新</span>
          </button>
        ) : null}
      </div>
    </header>
  )
}
