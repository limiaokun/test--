import type { ReactNode } from 'react'
import { Icon } from './Icon'

export const cardClass =
  'rounded-2xl border border-border bg-surface shadow-[0_1px_3px_rgba(16,24,40,0.04)]'

export const inputClass =
  'h-11 w-full rounded-xl border border-border bg-surface px-3.5 text-sm text-text outline-none transition placeholder:text-text-muted/65 focus:border-primary focus:ring-4 focus:ring-primary/10 disabled:cursor-not-allowed disabled:bg-surface-hover disabled:text-text-muted'

export const textareaClass =
  'w-full rounded-xl border border-border bg-surface px-3.5 py-3 text-sm leading-6 text-text outline-none transition placeholder:text-text-muted/65 focus:border-primary focus:ring-4 focus:ring-primary/10 disabled:cursor-not-allowed disabled:bg-surface-hover disabled:text-text-muted'

export const labelClass = 'mb-1.5 block text-sm font-medium text-text'

export function buttonClass(
  variant: 'primary' | 'secondary' | 'soft' | 'ghost' | 'danger' = 'primary',
  size: 'sm' | 'md' | 'lg' = 'md',
  extra = '',
): string {
  const variants = {
    primary: 'bg-primary text-white shadow-sm hover:bg-primary/90',
    secondary:
      'border border-border bg-surface text-text hover:border-border hover:bg-surface-hover',
    soft: 'bg-primary/10 text-primary hover:bg-primary/15',
    ghost: 'text-text-muted hover:bg-surface-hover hover:text-text',
    danger: 'border border-danger/25 bg-danger/5 text-danger hover:bg-danger/10',
  }
  const sizes = {
    sm: 'h-9 rounded-lg px-3 text-sm',
    md: 'h-10 rounded-xl px-4 text-sm',
    lg: 'h-11 rounded-xl px-5 text-sm',
  }
  return `inline-flex shrink-0 items-center justify-center gap-2 font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${variants[variant]} ${sizes[size]} ${extra}`.trim()
}

export function Spinner({ className = 'h-4 w-4' }: { className?: string }) {
  return <Icon name="loader" className={`animate-spin ${className}`} />
}

export function Notice({
  tone = 'info',
  title,
  children,
  action,
}: {
  tone?: 'info' | 'success' | 'warning' | 'danger'
  title?: string
  children?: ReactNode
  action?: ReactNode
}) {
  const tones = {
    info: 'border-primary/20 bg-primary/5 text-primary',
    success: 'border-success/20 bg-success/5 text-success',
    warning: 'border-warning/25 bg-warning/10 text-warning',
    danger: 'border-danger/20 bg-danger/5 text-danger',
  }
  const icons = {
    info: 'sparkles' as const,
    success: 'check-circle' as const,
    warning: 'alert' as const,
    danger: 'x-circle' as const,
  }
  return (
    <div
      className={`flex flex-col gap-2 rounded-xl border px-4 py-3 text-sm sm:flex-row sm:items-start ${tones[tone]}`}
      role="status"
    >
      <Icon name={icons[tone]} className="mt-0.5 h-5 w-5 shrink-0" />
      <div className="min-w-0 flex-1">
        {title ? <div className="font-medium">{title}</div> : null}
        {children ? <div className="text-text-muted">{children}</div> : null}
      </div>
      {action ? <div className="shrink-0 sm:pl-3">{action}</div> : null}
    </div>
  )
}

export function Skeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-surface-hover ${className}`} />
}

export function Toggle({
  checked,
  onChange,
  disabled = false,
  label,
}: {
  checked: boolean
  onChange: (next: boolean) => void
  disabled?: boolean
  label: string
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? 'bg-primary' : 'bg-border'
      }`}
    >
      <span
        className={`h-5 w-5 rounded-full bg-white shadow-sm transition ${
          checked ? 'translate-x-[22px]' : 'translate-x-0.5'
        }`}
      />
    </button>
  )
}

export function PageHeading({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string
  title: string
  description?: string
  actions?: ReactNode
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow ? (
          <div className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-primary">
            {eyebrow}
          </div>
        ) : null}
        <h1 className="text-2xl font-semibold tracking-tight text-text sm:text-3xl">
          {title}
        </h1>
        {description ? (
          <p className="mt-2 max-w-2xl text-sm leading-6 text-text-muted">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}
