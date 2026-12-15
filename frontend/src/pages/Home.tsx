import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon, type IconName } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  Skeleton,
} from '../components/common/ui'
import { TaskCard } from '../components/tasks/TaskCard'
import { TaskStatusPill } from '../components/tasks/TaskStatusPill'
import { useNewTask } from '../components/tasks/NewTaskContext'
import { useAuth } from '../lib/auth'
import { friendlyError } from '../lib/errors'
import {
  fetchBoundRepos,
  fetchOverview,
  getModelSettings,
  listTasks,
} from '../lib/platformApi'
import {
  displayTaskTitle,
  formatRelativeTime,
  isTaskActiveStatus,
  isTaskDoneStatus,
  isTaskFailedStatus,
  modeMeta,
  needsAttention,
} from '../lib/taskCopy'
import type {
  BoundRepository,
  ModelSettings,
  PlatformOverview,
  PlatformTask,
} from '../types/platform'

function getGreeting(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

export function HomePage() {
  const { me } = useAuth()
  const { openNewTask } = useNewTask()
  const [overview, setOverview] = useState<PlatformOverview | null>(null)
  const [tasks, setTasks] = useState<PlatformTask[]>([])
  const [repositories, setRepositories] = useState<BoundRepository[] | null>(null)
  const [modelSettings, setModelSettings] = useState<ModelSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)

    const [overviewResult, tasksResult, reposResult, modelResult] = await Promise.allSettled([
      fetchOverview(),
      listTasks({ limit: 20 }),
      fetchBoundRepos(),
      getModelSettings(),
    ])

    if (overviewResult.status === 'fulfilled') {
      setOverview(overviewResult.value)
    } else {
      setOverview(null)
    }

    if (tasksResult.status === 'fulfilled') {
      setTasks(tasksResult.value)
    } else {
      setTasks([])
    }

    setRepositories(
      reposResult.status === 'fulfilled' ? reposResult.value : null,
    )
    setModelSettings(
      modelResult.status === 'fulfilled' ? modelResult.value : null,
    )

    if (overviewResult.status === 'rejected' && tasksResult.status === 'rejected') {
      const reason =
        overviewResult.status === 'rejected'
          ? overviewResult.reason
          : tasksResult.status === 'rejected'
            ? tasksResult.reason
            : null
      setError(friendlyError(reason))
    }

    setLoading(false)
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const repoCount = repositories?.length ?? me?.repositories.length ?? 0
  const enabledRepoCount =
    repositories?.filter((repo) => repo.enabled).length ??
    me?.repositories.filter((repo) => repo.enabled).length ??
    0
  const aiReady = Boolean(
    modelSettings?.api_key_set && (modelSettings.model || modelSettings.provider),
  )

  const activeTasks = useMemo(
    () =>
      [...tasks]
        .filter((task) => isTaskActiveStatus(task.status))
        .sort(
          (a, b) =>
            new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
        )
        .slice(0, 4),
    [tasks],
  )

  const recentResults = useMemo(
    () =>
      [...tasks]
        .filter(
          (task) =>
            isTaskDoneStatus(task.status) || isTaskFailedStatus(task.status),
        )
        .sort(
          (a, b) =>
            new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
        )
        .slice(0, 4),
    [tasks],
  )

  const attentionCount = useMemo(() => {
    if (overview) return overview.tasks.failed
    return tasks.filter(needsAttention).length
  }, [overview, tasks])

  const activeTaskCount = overview?.health.active_tasks ?? activeTasks.length
  const executingCount =
    overview?.tasks.running ??
    tasks.filter((task) =>
      ['running', 'retrying'].includes(task.status.toLowerCase()),
    ).length
  const userName = me?.user?.name || me?.user?.login || ''
  const greeting = getGreeting()

  return (
    <div className="mx-auto w-full max-w-6xl px-4 pb-28 pt-6 sm:px-6 sm:pb-10 sm:pt-10 lg:px-10">
      <section className="relative overflow-hidden rounded-3xl border border-primary/10 bg-gradient-to-br from-white via-white to-primary/[0.06] px-5 py-7 shadow-[0_1px_3px_rgba(16,24,40,0.04)] sm:px-8 sm:py-9">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-14 -top-20 h-60 w-60 rounded-full bg-primary/[0.07] blur-2xl"
        />
        <div className="relative flex flex-col gap-7 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <div className="inline-flex items-center gap-2 rounded-full border border-primary/15 bg-primary/[0.06] px-3 py-1.5 text-xs font-medium text-primary">
              <Icon name="sparkles" className="h-3.5 w-3.5" />
              AI 工作台
            </div>
            <p className="mt-5 text-sm font-medium text-text-muted">
              {greeting}
              {userName ? `，${userName}` : ''}
            </p>
            <h1 className="mt-1 text-3xl font-semibold tracking-[-0.03em] text-text sm:text-4xl">
              今天想让 AI 做什么？
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-text-muted sm:text-[15px]">
              用日常语言描述问题和期望结果。AI 会阅读仓库、处理任务，并在完成后把结果带回来。
            </p>
          </div>
          <div className="flex shrink-0 flex-col gap-2 sm:flex-row">
            <button
              type="button"
              className={buttonClass('primary', 'lg')}
              onClick={() => openNewTask()}
            >
              <Icon name="plus" className="h-4 w-4" />
              新建任务
            </button>
            <Link to="/tasks" className={buttonClass('secondary', 'lg')}>
              查看全部任务
              <Icon name="arrow-right" className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      {error ? (
        <div className="mt-5">
          <Notice
            tone="danger"
            title="暂时无法加载工作区概况"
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

      <section className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {loading ? (
          Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-[104px] rounded-2xl" />
          ))
        ) : (
          <>
            <SummaryCard
              icon="repo"
              label="已连接仓库"
              value={String(repoCount)}
              hint={
                repoCount === 0
                  ? '连接后即可开始'
                  : `${enabledRepoCount} 个正在自动处理`
              }
              to="/repositories"
            />
            <SummaryCard
              icon="sparkles"
              label="AI 配置"
              value={aiReady ? '已就绪' : modelSettings ? '待完善' : '待检查'}
              hint={
                aiReady
                  ? modelSettings?.model || modelSettings?.provider || '可以开始处理任务'
                  : '配置模型与 API Key'
              }
              to="/settings"
            />
            <SummaryCard
              icon="clock"
              label="进行中"
              value={String(activeTaskCount)}
              hint={
                activeTaskCount > 0
                  ? executingCount > 0
                    ? 'AI 正在后台处理'
                    : '任务已排队，等待开始'
                  : '当前没有进行中的任务'
              }
              to="/tasks"
            />
            <SummaryCard
              icon="alert"
              label="需要关注"
              value={String(attentionCount)}
              hint={attentionCount > 0 ? '有任务需要处理或重试' : '暂时一切正常'}
              to="/tasks"
              tone={attentionCount > 0 ? 'warning' : 'default'}
            />
          </>
        )}
      </section>

      {!loading && (repoCount === 0 || !aiReady) ? (
        <section className="mt-6 grid gap-3 md:grid-cols-2">
          {repoCount === 0 ? (
            <SetupCard
              icon="repo"
              title="先连接一个仓库"
              description="AI 需要读取代码，才能定位问题并给出可用的结果。"
              actionLabel="连接仓库"
              to="/repositories"
            />
          ) : null}
          {!aiReady ? (
            <SetupCard
              icon="key"
              title="配置 AI"
              description="选择模型并填写 API Key，保存后即可开始处理任务。"
              actionLabel="去配置"
              to="/settings"
            />
          ) : null}
        </section>
      ) : null}

      <div className="mt-8 grid gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(320px,0.85fr)]">
        <section className="min-w-0">
          <SectionTitle
            title="进行中的任务"
            description="AI 会在后台持续处理，你可以放心离开这个页面。"
            action={
              <Link
                to="/tasks"
                className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
              >
                全部任务
                <Icon name="chevron-right" className="h-3.5 w-3.5" />
              </Link>
            }
          />
          <div className="mt-3 space-y-3">
            {loading ? (
              <>
                <Skeleton className="h-[112px] rounded-2xl" />
                <Skeleton className="h-[112px] rounded-2xl" />
              </>
            ) : activeTasks.length > 0 ? (
              activeTasks.map((task) => (
                <TaskCard key={task.id} task={task} compact />
              ))
            ) : (
              <div className={`${cardClass} px-5 py-8 text-center`}>
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-primary/[0.08] text-primary">
                  <Icon name="sparkles" className="h-5 w-5" />
                </div>
                <h3 className="mt-3 text-sm font-semibold text-text">
                  现在没有进行中的任务
                </h3>
                <p className="mx-auto mt-1 max-w-sm text-sm leading-6 text-text-muted">
                  从一个明确的小问题开始，通常最容易得到好结果。
                </p>
                <button
                  type="button"
                  className={buttonClass('soft', 'md', 'mt-4')}
                  onClick={() => openNewTask()}
                >
                  <Icon name="plus" className="h-4 w-4" />
                  新建任务
                </button>
              </div>
            )}
          </div>
        </section>

        <section className="min-w-0">
          <SectionTitle
            title="最近结果"
            description="最近完成或需要你处理的任务。"
          />
          <div className={`${cardClass} mt-3 overflow-hidden`}>
            {loading ? (
              <div className="space-y-1 p-3">
                <Skeleton className="h-[72px] rounded-xl" />
                <Skeleton className="h-[72px] rounded-xl" />
                <Skeleton className="h-[72px] rounded-xl" />
              </div>
            ) : recentResults.length > 0 ? (
              <ul className="divide-y divide-border">
                {recentResults.map((task) => (
                  <ResultRow key={task.id} task={task} />
                ))}
              </ul>
            ) : (
              <div className="px-5 py-9 text-center">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-surface-hover text-text-muted">
                  <Icon name="inbox" className="h-5 w-5" />
                </div>
                <h3 className="mt-3 text-sm font-semibold text-text">还没有结果</h3>
                <p className="mt-1 text-sm leading-6 text-text-muted">
                  任务完成后，摘要、链接和改动文件会显示在这里。
                </p>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}

function SummaryCard({
  icon,
  label,
  value,
  hint,
  to,
  tone = 'default',
}: {
  icon: IconName
  label: string
  value: string
  hint: string
  to: string
  tone?: 'default' | 'warning'
}) {
  return (
    <Link
      to={to}
      className={`${cardClass} group flex min-w-0 flex-col p-4 transition hover:-translate-y-0.5 hover:border-primary/25 hover:shadow-md sm:p-5`}
    >
      <div className="flex items-center justify-between gap-3">
        <span
          className={`flex h-9 w-9 items-center justify-center rounded-xl ${
            tone === 'warning'
              ? 'bg-warning/10 text-warning'
              : 'bg-primary/[0.08] text-primary'
          }`}
        >
          <Icon name={icon} className="h-4.5 w-4.5" />
        </span>
        <Icon
          name="chevron-right"
          className="h-4 w-4 text-text-muted/40 transition group-hover:translate-x-0.5 group-hover:text-primary"
        />
      </div>
      <div className="mt-3 min-w-0">
        <div className="text-xs font-medium text-text-muted">{label}</div>
        <div className="mt-0.5 truncate text-xl font-semibold tracking-tight text-text">
          {value}
        </div>
        <div className="mt-1 truncate text-xs text-text-muted">{hint}</div>
      </div>
    </Link>
  )
}

function SetupCard({
  icon,
  title,
  description,
  actionLabel,
  to,
}: {
  icon: IconName
  title: string
  description: string
  actionLabel: string
  to: string
}) {
  return (
    <div className={`${cardClass} flex items-start gap-4 p-5`}>
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/[0.08] text-primary">
        <Icon name={icon} className="h-5 w-5" />
      </div>
      <div className="min-w-0 flex-1">
        <h2 className="text-sm font-semibold text-text">{title}</h2>
        <p className="mt-1 text-sm leading-6 text-text-muted">{description}</p>
        <Link
          to={to}
          className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
        >
          {actionLabel}
          <Icon name="arrow-right" className="h-3.5 w-3.5" />
        </Link>
      </div>
    </div>
  )
}

function SectionTitle({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex items-end justify-between gap-4">
      <div className="min-w-0">
        <h2 className="text-base font-semibold tracking-tight text-text">{title}</h2>
        <p className="mt-1 text-sm text-text-muted">{description}</p>
      </div>
      {action ? <div className="shrink-0 pb-0.5">{action}</div> : null}
    </div>
  )
}

function ResultRow({ task }: { task: PlatformTask }) {
  const mode = modeMeta(task.mode)
  return (
    <li>
      <Link
        to={`/tasks/${encodeURIComponent(task.id)}`}
        className="group flex items-start gap-3 px-4 py-3.5 transition hover:bg-surface-hover/60 sm:px-5"
      >
        <span
          className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${mode.tone}`}
        >
          <Icon name={mode.icon} className="h-4 w-4" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-start justify-between gap-3">
            <span className="line-clamp-2 text-sm font-medium leading-5 text-text group-hover:text-primary">
              {displayTaskTitle(task)}
            </span>
            <TaskStatusPill status={task.status} className="shrink-0" />
          </span>
          <span className="mt-1.5 flex min-w-0 items-center gap-1.5 text-xs text-text-muted">
            <span className="truncate">{task.repository || '未指定仓库'}</span>
            <span aria-hidden="true">·</span>
            <span className="shrink-0">
              {formatRelativeTime(task.updated_at || task.created_at)}
            </span>
          </span>
        </span>
        <Icon
          name="chevron-right"
          className="mt-2 h-4 w-4 shrink-0 text-text-muted/40 transition group-hover:translate-x-0.5 group-hover:text-primary"
        />
      </Link>
    </li>
  )
}
