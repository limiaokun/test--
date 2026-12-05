const MODE_ZH: Record<string, string> = {
  fix: '修复',
  explain: '说明',
  review: '评审',
  ci_fix: 'CI修复',
}

const STATUS_ZH: Record<string, string> = {
  pending: '排队中',
  running: '进行中',
  succeeded: '已成功',
  failed: '已失败',
  dead: '已放弃',
  cancelled: '已取消',
}

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  try {
    const dt = new Date(value)
    if (Number.isNaN(dt.getTime())) return value
    const y = dt.getFullYear()
    const m = String(dt.getMonth() + 1).padStart(2, '0')
    const d = String(dt.getDate()).padStart(2, '0')
    const hh = String(dt.getHours()).padStart(2, '0')
    const mm = String(dt.getMinutes()).padStart(2, '0')
    return `${y}年${m}月${d}日 ${hh}:${mm}`
  } catch {
    return value
  }
}

export function formatMode(mode?: string | null): string {
  if (!mode) return '—'
  return MODE_ZH[mode.toLowerCase()] ?? mode
}

export function formatStatus(status?: string | null): string {
  if (!status) return '—'
  return STATUS_ZH[status.toLowerCase()] ?? status
}

export function formatMoney(value?: number | null): string {
  if (value == null || Number.isNaN(value)) return '不可用'
  return `$${value.toFixed(4)}`
}

export function shortId(id?: string | null): string {
  if (!id) return '—'
  return id.slice(0, 8)
}
