import type { AgentExecution } from '../types/platform'

export interface ExecutionStatusMeta {
  label: string
  dot: string
  text: string
  badge: string
}

export function executionStatusMeta(status?: string | null): ExecutionStatusMeta {
  const key = (status || '').toLowerCase()
  if (['running', 'in_progress'].includes(key)) {
    return {
      label: '运行中',
      dot: 'bg-amber-500',
      text: 'text-amber-700',
      badge: 'bg-amber-50 text-amber-700',
    }
  }
  if (['queued', 'pending', 'created'].includes(key)) {
    return {
      label: '排队中',
      dot: 'bg-sky-500',
      text: 'text-sky-700',
      badge: 'bg-sky-50 text-sky-700',
    }
  }
  if (['succeeded', 'success', 'completed'].includes(key)) {
    return {
      label: '成功',
      dot: 'bg-emerald-500',
      text: 'text-emerald-700',
      badge: 'bg-emerald-50 text-emerald-700',
    }
  }
  if (['failed', 'error', 'dead'].includes(key)) {
    return {
      label: '失败',
      dot: 'bg-rose-500',
      text: 'text-rose-700',
      badge: 'bg-rose-50 text-rose-700',
    }
  }
  if (key === 'cancelled') {
    return {
      label: '已取消',
      dot: 'bg-slate-400',
      text: 'text-slate-600',
      badge: 'bg-slate-50 text-slate-600',
    }
  }
  return {
    label: status || '未知',
    dot: 'bg-slate-400',
    text: 'text-slate-600',
    badge: 'bg-slate-50 text-slate-600',
  }
}

export function isExecutionActive(status?: string | null): boolean {
  return ['running', 'in_progress', 'queued', 'pending', 'created'].includes(
    (status || '').toLowerCase(),
  )
}

export function executionDuration(execution: AgentExecution): string {
  const started = execution.started_at
    ? new Date(execution.started_at).getTime()
    : new Date(execution.created_at).getTime()
  const finished = execution.finished_at
    ? new Date(execution.finished_at).getTime()
    : Date.now()
  if (!Number.isFinite(started) || !Number.isFinite(finished)) return '—'
  const seconds = Math.max(0, Math.round((finished - started) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  if (minutes < 60) return `${minutes}m ${rest}s`
  const hours = Math.floor(minutes / 60)
  return `${hours}h ${minutes % 60}m`
}
