import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  PageHeading,
  Skeleton,
  Spinner,
} from '../components/common/ui'
import { useNewTask } from '../components/tasks/NewTaskContext'
import { TaskCard } from '../components/tasks/TaskCard'
import { friendlyError } from '../lib/errors'
import { listTasks } from '../lib/platformApi'
import {
  displayTaskTitle,
  isTaskActiveStatus,
  isTaskDoneStatus,
  needsAttention,
} from '../lib/taskCopy'
import type { PlatformTask } from '../types/platform'

type FilterId = 'all' | 'active' | 'attention' | 'done'

const FILTERS: Array<{ id: FilterId; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'active', label: '进行中' },
  { id: 'attention', label: '需处理' },
  { id: 'done', label: '已完成' },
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
    task.issue_number != null ? String(task.issue_number) : '',
    task.id,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
  return haystack.includes(query)
}

export function SimpleTasksPage() {
  const { openNewTask } = useNewTask()
  const location = useLocation()
  const [tasks, setTasks] = useState<PlatformTask[]>([])
  const [filter, setFilter] = useState<FilterId>('all')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const locationNotice = (
    location.state as { notice?: unknown } | null | undefined
  )?.notice
  const notice =
    typeof locationNotice === 'string' && locationNotice.trim()
      ? locationNotice.trim()
      : null

  const load = useCallback(async (silent = false) => {
    if (silent) {
      setRefreshing(true)
    } else {
      setLoading(true)
    }
    setError(null)
    try {
      const list = await listTasks({ limit: 200 })
      setTasks(list)
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const searchedTasks = useMemo(() => {
    const normalized = query.trim().toLowerCase()
    return tasks.filter((task) => matchesQuery(task, normalized))
  }, [query, tasks])

  const counts = useMemo<Record<FilterId, number>>(
    () => ({
      all: searchedTasks.length,
      active: searchedTasks.filter((task) => matchesFilter(task, 'active')).length,
      attention: searchedTasks.filter((task) => matchesFilter(task, 'attention'))
        .length,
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

  const hasActiveTasks = useMemo(
    () => tasks.some((task) => isTaskActiveStatus(task.status)),
    [tasks],
  )

  useEffect(() => {
    if (!hasActiveTasks || loading) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load(true)
    }, 10_000)
    return () => window.clearInterval(timer)
  }, [hasActiveTasks, load, loading])

  return (
    <div className="mx-auto w-full max-w-6xl px-4 pb-28 pt-6 sm:px-6 sm:pb-10 sm:pt-9 lg:px-10">
      <PageHeading
        eyebrow="任务中心"
        title="任务"
        description="描述你希望 AI 完成的事情，然后在这里查看进度和结果。任务会在后台处理，关闭页面不会中断。"
        actions={
          <button
            type="button"
            className={buttonClass('primary')}
            onClick={() => openNewTask()}
          >
            <Icon name="plus" className="h-4 w-4" />
            新建任务
          </button>
        }
      />

      {notice ? (
        <div className="mt-5">
          <Notice tone="success" title="任务已提交">
            {notice}
          </Notice>
        </div>
      ) : null}

      {error ? (
        <div className="mt-5">
          <Notice
            tone="danger"
            title="任务暂时加载失败"
            action={
              <button
                type="button"
                className={buttonClass('secondary', 'sm')}
                onClick={() => void load()}
              >
                重试
              </button>
            }
          >
            {error}
          </Notice>
        </div>
      ) : null}

      <section className="mt-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="w-full sm:max-w-[29rem]">
            <div
              className="grid grid-cols-4 items-center gap-1 rounded-xl bg-surface-hover/75 p-1"
              role="tablist"
              aria-label="任务筛选"
            >
              {FILTERS.map((item) => {
                const active = filter === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setFilter(item.id)}
                    className={`inline-flex h-9 min-w-0 items-center justify-center gap-1 rounded-lg px-1.5 text-xs font-medium transition sm:text-sm ${
                      active
                        ? 'bg-surface text-text shadow-sm'
                        : 'text-text-muted hover:text-text'
                    }`}
                  >
                    {item.label}
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[11px] tabular-nums ${
                        active
                          ? 'bg-primary/10 text-primary'
                          : 'bg-surface/70 text-text-muted'
                      }`}
                    >
                      {counts[item.id]}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void load(true)}
            className={buttonClass('ghost', 'sm', 'self-start sm:self-auto')}
          >
            {refreshing ? (
              <Spinner className="h-4 w-4" />
            ) : (
              <Icon name="refresh" className="h-4 w-4" />
            )}
            {refreshing ? '刷新中' : '刷新'}
          </button>
        </div>

        <div className="relative mt-3">
          <Icon
            name="search"
            className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-muted"
          />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索任务、仓库或 Issue 编号"
            aria-label="搜索任务"
            className="h-11 w-full rounded-xl border border-border bg-surface pl-10 pr-4 text-sm text-text outline-none transition placeholder:text-text-muted/70 focus:border-primary focus:ring-4 focus:ring-primary/10"
          />
        </div>
      </section>

      <section className="mt-5" aria-live="polite">
        {loading ? (
          <div className="grid gap-3 lg:grid-cols-2">
            {Array.from({ length: 6 }).map((_, index) => (
              <Skeleton key={index} className="h-[148px] rounded-2xl" />
            ))}
          </div>
        ) : visibleTasks.length > 0 ? (
          <div className="grid gap-3 lg:grid-cols-2">
            {visibleTasks.map((task) => (
              <TaskCard key={task.id} task={task} />
            ))}
          </div>
        ) : tasks.length === 0 ? (
          <div className={`${cardClass} px-5 py-12 text-center sm:py-16`}>
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-primary/[0.08] text-primary">
              <Icon name="sparkles" className="h-6 w-6" />
            </div>
            <h2 className="mt-4 text-lg font-semibold text-text">开始你的第一个任务</h2>
            <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-text-muted">
              描述一个问题、一段需要解释的代码，或者一次希望 AI 检查的改动。不需要配置工作流。
            </p>
            <button
              type="button"
              className={buttonClass('primary', 'lg', 'mt-5')}
              onClick={() => openNewTask()}
            >
              <Icon name="plus" className="h-4 w-4" />
              新建任务
            </button>
          </div>
        ) : (
          <div className={`${cardClass} px-5 py-12 text-center`}>
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-surface-hover text-text-muted">
              <Icon name="search" className="h-5 w-5" />
            </div>
            <h2 className="mt-3 text-base font-semibold text-text">
              没有找到符合条件的任务
            </h2>
            <p className="mt-1 text-sm text-text-muted">
              可以换个关键词，或者切换到“全部”查看。
            </p>
            <button
              type="button"
              className={buttonClass('secondary', 'md', 'mt-4')}
              onClick={() => {
                setQuery('')
                setFilter('all')
              }}
            >
              清除筛选
            </button>
          </div>
        )}
      </section>
    </div>
  )
}
