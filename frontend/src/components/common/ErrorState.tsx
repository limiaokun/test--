export function ErrorState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm">
      <div className="font-medium text-danger">{title}</div>
      {detail ? <pre className="mt-2 whitespace-pre-wrap font-mono text-xs text-text-muted">{detail}</pre> : null}
    </div>
  )
}
