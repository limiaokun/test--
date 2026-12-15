import { Link } from 'react-router-dom'
import type { ReactNode } from 'react'
import { Icon } from '../common/Icon'

export interface HeaderSegment {
  label: string
  to?: string
}

export function PageHeader({
  segments = [],
  leaf,
  actions,
  leading,
}: {
  segments?: HeaderSegment[]
  leaf: ReactNode
  actions?: ReactNode
  leading?: ReactNode
}) {
  return (
    <header className="sticky top-0 z-20 flex h-12 shrink-0 items-center gap-2 border-b border-border bg-bg/95 px-3 backdrop-blur sm:px-5">
      {leading}
      <div className="flex min-w-0 flex-1 items-center gap-1.5 text-[13px]">
        {segments.map((segment, index) => (
          <span key={`${segment.label}-${index}`} className="flex min-w-0 items-center gap-1.5">
            {segment.to ? (
              <Link
                to={segment.to}
                className="shrink-0 text-text-muted transition hover:text-text"
              >
                {segment.label}
              </Link>
            ) : (
              <span className="shrink-0 text-text-muted">{segment.label}</span>
            )}
            <Icon name="chevron-right" className="h-3 w-3 shrink-0 text-text-faint" />
          </span>
        ))}
        <div className="flex min-w-0 items-center gap-1.5 font-medium text-text">
          {leaf}
        </div>
      </div>
      {actions ? (
        <div className="flex shrink-0 items-center gap-1.5">{actions}</div>
      ) : null}
    </header>
  )
}

export function HeaderButton({
  children,
  onClick,
  title,
  active = false,
  disabled = false,
}: {
  children: ReactNode
  onClick?: () => void
  title?: string
  active?: boolean
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      aria-pressed={active}
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-[12px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
        active
          ? 'bg-surface-selected text-text'
          : 'text-text-muted hover:bg-surface-hover hover:text-text'
      }`}
    >
      {children}
    </button>
  )
}
