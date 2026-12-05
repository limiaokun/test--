export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel = '确认',
  cancelLabel = '取消',
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  children: React.ReactNode
  confirmLabel?: string
  cancelLabel?: string
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="w-full max-w-[480px] rounded-lg border border-border bg-surface shadow-xl">
        <div className="border-b border-border px-5 py-4 text-base font-semibold">{title}</div>
        <div className="px-5 py-4 text-sm text-text-muted">{children}</div>
        <div className="flex justify-end gap-2 border-t border-border px-5 py-3">
          <button
            type="button"
            className="h-9 rounded border border-border px-3 text-sm hover:bg-surface-hover disabled:opacity-50"
            onClick={onCancel}
            disabled={busy}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            className="h-10 rounded bg-primary px-4 text-sm font-medium text-white hover:bg-primary/90 disabled:opacity-50"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? '提交中…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
