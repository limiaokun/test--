import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import { HeaderButton, PageHeader } from '../components/shell/PageHeader'
import { useWorkspace } from '../components/shell/WorkspaceContext'
import { TaskBoardCard } from '../components/tasks/TaskBoardCard'
import { useNewTask } from '../components/tasks/NewTaskContext'
import {
  displayIssueRef,
  displayTaskTitle,
  formatRelativeTime,
  isTaskActiveStatus,
  isTaskDoneStatus,
  modeMeta,
  needsAttention,
  taskStatusMeta,
} from '../lib/taskCopy'
import type { PlatformTask } from '../types/platform'

type FilterId = 'all' | 'active' | 'attention' | 'done'

const FILTERS: Array<{ id: FilterId; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'active', label: '进行中' },
  { id: 'attention', label: '需要处理' },
  { id: 'done', label: '已完成' },
]

const COLUMNS = [
  {
    id: 'queued',
    label: '排队中',
    dot: 'bg-sky-500',
    match: (task: PlatformTask) =>
      ['pending', 'queued'].includes(task.status.toLowerCase()),
  },
  {
    id: 'running',
    label: '处理中',
    dot: 'bg-amber-500',
    match: (task: PlatformTask) =>
      ['running', 'retrying'].includes(task.status.toLowerCase()),
  },
  {
    id: 'done',
    label: '已完成',
    dot: 'bg-emerald-500',
    match: (task: PlatformTask) => isTaskDoneStatus(task.status),
  },
  {
    id: 'attention',
    label: '需要处理',
    dot: 'bg-rose-500',
    match: (task: PlatformTask) => needsAttention(task),
  },
]

function matchesFilter(task: PlatformTask, filter: FilterId): boolean {
  if (filter === 'active') return isTaskActiveStatus(task.status)
  if (filter === 'attention') return needsAttention(task)
  if (filter === 'done') return isTaskDoneStatus(task.status)
  return true
}

function matchesQuery(task: PlatformTask, query: string): boolean {
  if (!query) return true
  const haystack = [
    displayTaskTitle(task),
    task.repository,
    task.issue_title,
    task.issue_number != null ? `#${task.issue_number}` : '',
    task.id,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
  return haystack.includes(query)
}

function TaskListRow({ task }: { task: PlatformTask }) {
  const status = taskStatusMeta(task.status)
  const mode = modeMeta(task.mode)
  const issue = displayIssueRef(task)
  return (
    <Link
      to={`/tasks/${task.id}`}
      className="group grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-3 py-2.5 transition last:border-b-0 hover:bg-surface-hover sm:grid-cols-[auto_minmax(0,1fr)_150px_100px_92px]"
    >
      <span className={`h-2 w-2 shrink-0 rounded-full ${status.dot}`} />
      <span className="min-w-0">
        <span className="flex items-center gap-2">
          <span className="text-[11px] tabular-nums text-text-faint">
            {issue || task.id.slice(0, 6).toUpperCase()}
          </span>
          <span className="truncate text-[13px] font-medium text-text">
            {displayTaskTitle(task)}
          </span>
        </span>
        <span className="mt-0.5 block truncate text-[11px] text-text-faint sm:hidden">
          {task.repository} · {mode.shortLabel}
        </span>
      </span>
      <span className="hidden min-w-0 items-center gap-1.5 text-[11px] text-text-muted sm:flex">
        <Icon name="repo" className="h-3 w-3 shrink-0" />
        <span className="truncate">{task.repository}</span>
      </span>
      <span className="hidden items-center gap-1.5 text-[11px] text-text-muted sm:flex">
        <Icon name={mode.icon} className="h-3.5 w-3.5" />
        {mode.shortLabel}
      </span>
      <span className="text-right text-[11px] text-text-faint">
        {formatRelativeTime(task.updated_at)}
      </span>
    </Link>
  )
}

export function SimpleTasksPage() {
  const { openNewTask } = useNewTask()
  const { tasks, loading, refresh } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')

  const filter = (params.get('filter') as FilterId) || 'all'
  const repoFilter = params.get('repo') || ''
  const view = params.get('view') === 'list' ? 'list' : 'board'

  function updateParam(key: string, value: string | null) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const searchedTasks = useMemo(() => {
    const normalized = query.trim().toLowerCase()
    return tasks
      .filter((task) =>
        repoFilter ? task.repository === repoFilter : true,
      )
      .filter((task) => matchesQuery(task, normalized))
  }, [query, repoFilter, tasks])

  const counts = useMemo<Record<FilterId, number>>(
    () => ({
      all: searchedTasks.length,
      active: searchedTasks.filter((task) => matchesFilter(task, 'active')).length,
      attention: searchedTasks.filter((task) => matchesFilter(task, 'attention')).length,
      done: searchedTasks.filter((task) => matchesFilter(task, 'done')).length,
    }),
    [searchedTasks],
  )

  const visibleTasks = useMemo(
    () =>
      searchedTasks
        .filter((task) => matchesFilter(task, filter))
        .sort(
          (a, b) =>
            new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
        ),
    [filter, searchedTasks],
  )

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf={
          <span className="flex items-center gap-1.5">
            任务
            <span className="rounded bg-surface-hover px-1.5 py-0.5 text-[10px] font-normal tabular-nums text-text-faint">
              {counts.all}
            </span>
          </span>
        }
        actions={
          <>
            <div className="mr-1 hidden items-center rounded-md border border-border bg-surface p-0.5 sm:flex">
              <HeaderButton
                title="看板视图"
                active={view === 'board'}
                onClick={() => updateParam('view', null)}
              >
                <Icon name="board" className="h-3.5 w-3.5" />
              </HeaderButton>
              <HeaderButton
                title="列表视图"
                active={view === 'list'}
                onClick={() => updateParam('view', 'list')}
              >
                <Icon name="list" className="h-3.5 w-3.5" />
              </HeaderButton>
            </div>
            <HeaderButton title="刷新任务" onClick={() => void refresh(true)}>
              <Icon name="refresh" className="h-3.5 w-3.5" />
            </HeaderButton>
            <button
              type="button"
              onClick={() => openNewTask()}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-text px-3 text-[12px] font-medium text-white transition hover:bg-text/90"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              新建任务
            </button>
          </>
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2 sm:px-5">
        <div className="flex items-center gap-0.5">
          {FILTERS.map((item) => {
            const active = filter === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() =>
                  updateParam('filter', item.id === 'all' ? null : item.id)
                }
                className={`inline-flex h-7 items-center gap-1 rounded-md px-2 text-[12px] transition ${
                  active
                    ? 'bg-surface-selected font-medium text-text'
                    : 'text-text-muted hover:bg-surface-hover hover:text-text'
                }`}
              >
                {item.label}
                <span className="text-[10px] tabular-nums text-text-faint">
                  {counts[item.id]}
                </span>
              </button>
            )
          })}
        </div>

        <div className="flex min-w-0 flex-1 items-center justify-end gap-2">
          {repoFilter ? (
            <button
              type="button"
              onClick={() => updateParam('repo', null)}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-border bg-surface px-2 text-[11px] text-text-muted transition hover:bg-surface-hover"
            >
              <Icon name="repo" className="h-3 w-3" />
              <span className="max-w-[160px] truncate">{repoFilter}</span>
              <Icon name="close" className="h-3 w-3" />
            </button>
          ) : null}
          <div className="relative w-full max-w-[240px]">
            <Icon
              name="search"
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-text-faint"
            />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索任务、仓库或编号"
              aria-label="搜索任务"
              className="h-7 w-full rounded-md border border-border bg-surface pl-8 pr-2 text-[12px] text-text outline-none transition placeholder:text-text-faint focus:border-primary/50 focus:ring-2 focus:ring-primary/10"
            />
          </div>
        </div>
      </div>

      {view === 'board' ? (
        <div className="flex min-h-0 flex-1 items-start gap-2.5 overflow-x-auto px-3 py-3 sm:px-5">
          {COLUMNS.map((column) => {
            const columnTasks = visibleTasks.filter(column.match)
            return (
              <section
                key={column.id}
                className="flex h-[calc(100dvh-9.5rem)] min-h-[320px] w-[260px] shrink-0 flex-col rounded-lg bg-surface-hover/35 p-1.5"
              >
                <div className="flex h-8 items-center gap-2 px-1.5">
                  <span className={`h-2 w-2 rounded-full ${column.dot}`} />
                  <span className="text-[12px] font-semibold text-text">
                    {column.label}
                  </span>
                  <span className="text-[11px] tabular-nums text-text-faint">
                    {columnTasks.length}
                  </span>
                  <button
                    type="button"
                    title={`在${column.label}中新建任务`}
                    onClick={() => openNewTask()}
                    className="ml-auto flex h-6 w-6 items-center justify-center rounded text-text-faint transition hover:bg-surface-selected hover:text-text"
                  >
                    <Icon name="plus" className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="mt-1 min-h-0 flex-1 space-y-1.5 overflow-y-auto px-0.5 pb-1">
                  {loading && tasks.length === 0 ? (
                    Array.from({ length: 2 }).map((_, index) => (
                      <div
                        key={index}
                        className="h-[104px] animate-pulse rounded-lg bg-surface"
                      />
                    ))
                  ) : columnTasks.length > 0 ? (
                    columnTasks.map((task) => (
                      <TaskBoardCard key={task.id} task={task} />
                    ))
                  ) : (
                    <div className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-[11px] text-text-faint">
                      暂无任务
                    </div>
                  )}
                </div>
              </section>
            )
          })}
        </div>
      ) : (
        <div className="px-3 py-3 sm:px-5">
          <div className="overflow-hidden rounded-lg border border-border bg-surface">
            <div className="hidden grid-cols-[auto_minmax(0,1fr)_150px_100px_92px] gap-3 border-b border-border bg-surface-hover/50 px-3 py-2 text-[10px] font-medium uppercase tracking-[0.06em] text-text-faint sm:grid">
              <span className="w-2" />
              <span>任务</span>
              <span>仓库</span>
              <span>模式</span>
              <span className="text-right">更新</span>
            </div>
            {visibleTasks.length > 0 ? (
              visibleTasks.map((task) => (
                <TaskListRow key={task.id} task={task} />
              ))
            ) : (
              <div className="px-4 py-12 text-center text-[12px] text-text-faint">
                没有符合条件的任务。
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
