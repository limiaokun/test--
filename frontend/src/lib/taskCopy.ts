import type { IconName } from '../components/common/Icon'
import type { PlatformTask } from '../types/platform'

export type TaskMode = 'fix' | 'explain' | 'review' | 'ci_fix'

export interface TaskModeMeta {
  id: TaskMode
  label: string
  shortLabel: string
  description: string
  icon: IconName
  tone: string
}

export const TASK_MODES: TaskModeMeta[] = [
  {
    id: 'fix',
    label: '修复问题',
    shortLabel: '修复',
    description: '定位问题并尝试生成可用修复',
    icon: 'code',
    tone: 'bg-blue-50 text-blue-600',
  },
  {
    id: 'explain',
    label: '解释代码',
    shortLabel: '解释',
    description: '分析代码逻辑、影响范围和实现思路',
    icon: 'message',
    tone: 'bg-violet-50 text-violet-600',
  },
  {
    id: 'review',
    label: '审查变更',
    shortLabel: '审查',
    description: '检查缺陷、回归风险和改进建议',
    icon: 'eye',
    tone: 'bg-emerald-50 text-emerald-600',
  },
]

const MODE_BY_ID = new Map<string, TaskModeMeta>(
  [...TASK_MODES, {
    id: 'ci_fix',
    label: 'CI 修复',
    shortLabel: 'CI',
    description: '根据 CI 失败信息修复构建或测试',
    icon: 'refresh',
    tone: 'bg-amber-50 text-amber-600',
  }].map((item) => [item.id, item as TaskModeMeta]),
)

export function modeMeta(mode?: string | null): TaskModeMeta {
  const key = (mode || '').toLowerCase()
  return (
    MODE_BY_ID.get(key) ?? {
      id: 'fix',
      label: mode || '自动任务',
      shortLabel: mode || '任务',
      description: '由 AI 自动处理',
      icon: 'sparkles',
      tone: 'bg-primary/10 text-primary',
    }
  )
}

export function isTaskActiveStatus(status?: string | null): boolean {
  const key = (status || '').toLowerCase()
  return key === 'pending' || key === 'queued' || key === 'running' || key === 'retrying'
}

export function isTaskFailedStatus(status?: string | null): boolean {
  const key = (status || '').toLowerCase()
  return key === 'failed' || key === 'dead'
}

export function isTaskDoneStatus(status?: string | null): boolean {
  const key = (status || '').toLowerCase()
  return key === 'succeeded' || key === 'cancelled'
}

export function needsAttention(task: PlatformTask): boolean {
  return Boolean(task.recovery?.recoverable) || isTaskFailedStatus(task.status)
}

export function displayTaskTitle(task: PlatformTask): string {
  const title = (task.issue_title || '').trim()
  if (title) return title
  if (task.repository) return `${task.repository} 的自动任务`
  return '自动化任务'
}

export function displayIssueRef(task: PlatformTask): string | null {
  if (task.issue_number == null || task.issue_number <= 0) return null
  return `#${task.issue_number}`
}

export interface TaskStatusMeta {
  label: string
  description: string
  badge: string
  dot: string
}

export function taskStatusMeta(status?: string | null): TaskStatusMeta {
  const key = (status || '').toLowerCase()
  switch (key) {
    case 'pending':
    case 'queued':
      return {
        label: '排队中',
        description: '任务已提交，等待 AI 开始处理',
        badge: 'border-sky-200 bg-sky-50 text-sky-700',
        dot: 'bg-sky-500',
      }
    case 'running':
    case 'retrying':
      return {
        label: '处理中',
        description: 'AI 正在阅读代码并处理任务',
        badge: 'border-amber-200 bg-amber-50 text-amber-700',
        dot: 'bg-amber-500 animate-pulse',
      }
    case 'succeeded':
      return {
        label: '已完成',
        description: '任务已经处理完成',
        badge: 'border-emerald-200 bg-emerald-50 text-emerald-700',
        dot: 'bg-emerald-500',
      }
    case 'failed':
      return {
        label: '处理失败',
        description: '任务没有成功完成，可以重新尝试',
        badge: 'border-rose-200 bg-rose-50 text-rose-700',
        dot: 'bg-rose-500',
      }
    case 'dead':
      return {
        label: '已停止',
        description: '重试次数已用完，任务已停止',
        badge: 'border-rose-200 bg-rose-50 text-rose-700',
        dot: 'bg-rose-500',
      }
    case 'cancelled':
      return {
        label: '已取消',
        description: '任务已被取消',
        badge: 'border-slate-200 bg-slate-50 text-slate-600',
        dot: 'bg-slate-400',
      }
    default:
      return {
        label: status || '未知',
        description: '任务状态',
        badge: 'border-slate-200 bg-slate-50 text-slate-600',
        dot: 'bg-slate-400',
      }
  }
}

let relativeFormatter: Intl.RelativeTimeFormat | null = null

export function formatRelativeTime(value?: string | null): string {
  if (!value) return '—'
  const timestamp = new Date(value).getTime()
  if (Number.isNaN(timestamp)) return value
  const diff = timestamp - Date.now()
  const abs = Math.abs(diff)
  if (abs < 45_000) return '刚刚'
  if (!relativeFormatter) {
    relativeFormatter = new Intl.RelativeTimeFormat('zh-CN', { numeric: 'auto' })
  }
  if (abs < 3_600_000) return relativeFormatter.format(Math.round(diff / 60_000), 'minute')
  if (abs < 86_400_000) return relativeFormatter.format(Math.round(diff / 3_600_000), 'hour')
  if (abs < 2_592_000_000) {
    return relativeFormatter.format(Math.round(diff / 86_400_000), 'day')
  }
  if (abs < 31_536_000_000) {
    return relativeFormatter.format(Math.round(diff / 2_592_000_000), 'month')
  }
  return relativeFormatter.format(Math.round(diff / 31_536_000_000), 'year')
}
