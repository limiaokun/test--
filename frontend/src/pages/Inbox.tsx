import { Link } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import { PageHeader, HeaderButton } from '../components/shell/PageHeader'
import { useWorkspace } from '../components/shell/WorkspaceContext'
import {
  displayIssueRef,
  displayTaskTitle,
  formatRelativeTime,
  modeMeta,
  needsAttention,
  taskStatusMeta,
} from '../lib/taskCopy'

export function InboxPage() {
  const { tasks, loading, refresh } = useWorkspace()
  const items = tasks
    .filter(needsAttention)
    .sort(
      (a, b) =>
        new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
    )

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf={
          <span className="flex items-center gap-1.5">
            收件箱
            {items.length > 0 ? (
              <span className="rounded bg-danger/10 px-1.5 py-0.5 text-[10px] font-normal tabular-nums text-danger">
                {items.length}
              </span>
            ) : null}
          </span>
        }
        actions={
          <HeaderButton title="刷新" onClick={() => void refresh(true)}>
            <Icon name="refresh" className="h-3.5 w-3.5" />
          </HeaderButton>
        }
      />

      <div className="mx-auto w-full max-w-[900px] px-4 py-5 sm:px-6">
        <div className="flex items-end justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-text">
              需要处理
            </h1>
            <p className="mt-1 text-[12px] text-text-muted">
              失败、停止或卡住的任务会集中在这里，处理完就会离开收件箱。
            </p>
          </div>
          {items.length > 0 ? (
            <span className="shrink-0 text-[11px] text-text-faint">
              {items.length} 项
            </span>
          ) : null}
        </div>

        <div className="mt-4 overflow-hidden rounded-xl border border-border bg-surface">
          {loading && tasks.length === 0 ? (
            <div className="space-y-2 p-3">
              {Array.from({ length: 4 }).map((_, index) => (
                <div
                  key={index}
                  className="h-14 animate-pulse rounded-lg bg-surface-hover"
                />
              ))}
            </div>
          ) : items.length > 0 ? (
            <div className="divide-y divide-border">
              {items.map((task) => {
                const mode = modeMeta(task.mode)
                const status = taskStatusMeta(task.status)
                const issue = displayIssueRef(task)
                return (
                  <Link
                    key={task.id}
                    to={`/tasks/${task.id}`}
                    className="group flex items-start gap-3 px-3.5 py-3 transition hover:bg-surface-hover"
                  >
                    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-danger/10 text-danger">
                      <Icon name="alert" className="h-3.5 w-3.5" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span className="truncate text-[13px] font-medium text-text">
                          {displayTaskTitle(task)}
                        </span>
                        <span className={`shrink-0 text-[10px] ${status.badge} rounded border px-1.5 py-0.5`}>
                          {status.label}
                        </span>
                      </span>
                      <span className="mt-0.5 block truncate text-[11px] text-text-faint">
                        {task.repository}
                        {issue ? ` · ${issue}` : ''} · {mode.shortLabel}
                      </span>
                      {task.last_error ? (
                        <span className="mt-1 line-clamp-2 block rounded bg-danger/5 px-1.5 py-1 text-[10px] leading-4 text-danger/80">
                          {task.last_error}
                        </span>
                      ) : null}
                    </span>
                    <span className="shrink-0 text-[10px] text-text-faint">
                      {formatRelativeTime(task.updated_at)}
                    </span>
                  </Link>
                )
              })}
            </div>
          ) : (
            <div className="flex flex-col items-center px-4 py-14 text-center">
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-success/10 text-success">
                <Icon name="check-circle" className="h-5 w-5" />
              </span>
              <p className="mt-3 text-[13px] font-medium text-text">收件箱是空的</p>
              <p className="mt-1 text-[11px] text-text-faint">
                没有失败或卡住的任务，一切正常。
              </p>
              <Link
                to="/tasks"
                className="mt-3 inline-flex h-8 items-center rounded-md border border-border bg-surface px-3 text-[12px] text-text transition hover:bg-surface-hover"
              >
                去看任务
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
