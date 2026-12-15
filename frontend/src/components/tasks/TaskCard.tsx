import { Link } from 'react-router-dom'
import {
  displayIssueRef,
  displayTaskTitle,
  formatRelativeTime,
  modeMeta,
  needsAttention,
} from '../../lib/taskCopy'
import type { PlatformTask } from '../../types/platform'
import { Icon } from '../common/Icon'
import { cardClass } from '../common/ui'
import { TaskStatusPill } from './TaskStatusPill'

export function TaskCard({
  task,
  compact = false,
}: {
  task: PlatformTask
  compact?: boolean
}) {
  const mode = modeMeta(task.mode)
  const issue = displayIssueRef(task)
  const attention = needsAttention(task)
  const errorText = attention ? (task.last_error || '').trim() : ''
  const showError = !compact && attention && Boolean(errorText)

  return (
    <Link
      to={`/tasks/${encodeURIComponent(task.id)}`}
      className={`${cardClass} group block p-4 transition duration-200 hover:-translate-y-0.5 hover:border-primary/25 hover:shadow-md sm:p-5`}
    >
      <div className="flex items-start gap-3">
        <div
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${mode.tone}`}
        >
          <Icon name={mode.icon} className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-xs font-medium text-text-muted">{mode.shortLabel}</span>
            {issue ? (
              <span className="text-xs text-text-muted">· {issue}</span>
            ) : null}
            <span className="ml-auto">
              <TaskStatusPill status={task.status} />
            </span>
          </div>
          <h3 className="mt-2 line-clamp-2 text-[15px] font-semibold leading-6 text-text group-hover:text-primary">
            {displayTaskTitle(task)}
          </h3>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-muted">
            <span className="inline-flex min-w-0 items-center gap-1">
              <Icon name="repo" className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">{task.repository || '未指定仓库'}</span>
            </span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1">
              <Icon name="clock" className="h-3.5 w-3.5" />
              {formatRelativeTime(task.updated_at || task.created_at)}
            </span>
          </div>
          {showError ? (
            <div className="mt-3 flex items-start gap-2 rounded-lg bg-danger/5 px-3 py-2 text-xs leading-5 text-danger">
              <Icon name="alert" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="line-clamp-2">{errorText}</span>
            </div>
          ) : null}
        </div>
        <Icon
          name="chevron-right"
          className="mt-2 hidden h-4 w-4 shrink-0 text-text-muted/50 transition group-hover:translate-x-0.5 group-hover:text-primary sm:block"
        />
      </div>
    </Link>
  )
}
