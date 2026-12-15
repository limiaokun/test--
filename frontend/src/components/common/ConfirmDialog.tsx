import { Modal } from './Modal'
import { buttonClass } from './ui'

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
  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={title}
      size="sm"
      closable={!busy}
      footer={
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className={buttonClass('secondary')}
            onClick={onCancel}
            disabled={busy}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            className={buttonClass('primary')}
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? '提交中…' : confirmLabel}
          </button>
        </div>
      }
    >
      <div className="text-sm leading-6 text-text-muted">{children}</div>
    </Modal>
  )
}
