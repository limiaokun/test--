import { Link } from 'react-router-dom'
import { Icon } from '../common/Icon'
import { Avatar } from '../shell/Avatar'
import {
  displayIssueRef,
  displayTaskTitle,
  formatRelativeTime,
  modeMeta,
} from '../../lib/taskCopy'
import type { PlatformTask } from '../../types/platform'

export function TaskBoardCard({ task }: { task: PlatformTask }) {
  const mode = modeMeta(task.mode)
  const issue = displayIssueRef(task)
  const shortId = issue || task.id.slice(0, 8).toUpperCase()
  const repoName = task.repository.split('/')[1] || task.repository

  return (
    <Link
      to={`/tasks/${task.id}`}
      className="board-card group block rounded-lg border border-border bg-surface p-2.5 transition hover:border-border-strong hover:bg-surface-hover/40"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-1.5 text-[10px] text-text-faint">
          <Icon name={mode.icon} className="h-3.5 w-3.5" />
          <span className="truncate">{mode.shortLabel}</span>
        </span>
        <span className="shrink-0 text-[10px] tabular-nums text-text-faint">
          {shortId}
        </span>
      </div>

      <div className="mt-1.5 line-clamp-2 text-[13px] font-medium leading-5 text-text">
        {displayTaskTitle(task)}
      </div>

      {task.last_error ? (
        <div className="mt-1 line-clamp-2 rounded bg-danger/5 px-1.5 py-1 text-[10px] leading-4 text-danger/80">
          {task.last_error}
        </div>
      ) : null}

      <div className="mt-2.5 flex items-center justify-between gap-2">
        <span className="inline-flex min-w-0 items-center gap-1 rounded bg-surface-hover px-1.5 py-0.5 text-[10px] text-text-muted">
          <Icon name="repo" className="h-3 w-3 shrink-0" />
          <span className="truncate">{repoName}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1 text-[10px] text-text-faint">
          <Avatar name="AI" size="xs" />
          {formatRelativeTime(task.updated_at)}
        </span>
      </div>
    </Link>
  )
}
