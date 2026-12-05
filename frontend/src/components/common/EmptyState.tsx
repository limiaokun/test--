export function EmptyState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-surface/60 px-6 py-10 text-center">
      <div className="text-sm font-medium text-text">{title}</div>
      {detail ? <p className="mt-2 text-sm text-text-muted">{detail}</p> : null}
    </div>
  )
}
