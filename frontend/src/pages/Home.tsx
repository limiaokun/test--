import { Link } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import { PageHeader, HeaderButton } from '../components/shell/PageHeader'
import { useWorkspace } from '../components/shell/WorkspaceContext'
import { useNewTask } from '../components/tasks/NewTaskContext'
import { useAuth } from '../lib/auth'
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

function getGreeting(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

function money(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '$0'
  if (value === 0) return '$0'
  return `$${value.toFixed(value < 0.01 ? 4 : 2)}`
}

function KpiCard({
  icon,
  label,
  value,
  hint,
  to,
  tone = 'text-text-faint',
}: {
  icon: 'clock' | 'inbox' | 'repo' | 'dollar'
  label: string
  value: string
  hint: string
  to: string
  tone?: string
}) {
  return (
    <Link
      to={to}
      className="group rounded-xl border border-border bg-surface p-3.5 transition hover:border-border-strong hover:bg-surface-hover/40"
    >
      <div className="flex items-center justify-between">
        <span className="text-[12px] font-medium text-text-muted">{label}</span>
        <Icon name={icon} className={`h-4 w-4 ${tone}`} />
      </div>
      <div className="mt-3 text-[24px] font-semibold leading-none tracking-tight text-text">
        {value}
      </div>
      <div className="mt-2 truncate text-[11px] text-text-faint">{hint}</div>
    </Link>
  )
}

function TaskRow({ task }: { task: PlatformTask }) {
  const status = taskStatusMeta(task.status)
  const mode = modeMeta(task.mode)
  const issue = displayIssueRef(task)
  return (
    <Link
      to={`/tasks/${task.id}`}
      className="group flex items-center gap-3 rounded-lg px-2 py-2.5 transition hover:bg-surface-hover"
    >
      <span className={`h-2 w-2 shrink-0 rounded-full ${status.dot}`} />
      <span className="w-14 shrink-0 text-[11px] tabular-nums text-text-faint">
        {issue || task.id.slice(0, 6).toUpperCase()}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13px] font-medium text-text">
          {displayTaskTitle(task)}
        </span>
        <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-text-faint">
          <Icon name="repo" className="h-3 w-3" />
          <span className="truncate">{task.repository}</span>
          <span>·</span>
          <span>{mode.shortLabel}</span>
        </span>
      </span>
      <span className="hidden shrink-0 text-[11px] text-text-faint sm:block">
        {formatRelativeTime(task.updated_at)}
      </span>
      <Icon
        name="chevron-right"
        className="h-3.5 w-3.5 shrink-0 text-transparent transition group-hover:text-text-faint"
      />
    </Link>
  )
}

function Panel({
  title,
  action,
  children,
}: {
  title: string
  action?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <section className="rounded-xl border border-border bg-surface">
      <div className="flex h-10 items-center justify-between border-b border-border px-3">
        <h2 className="text-[12px] font-semibold text-text">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

export function HomePage() {
  const { me } = useAuth()
  const { openNewTask } = useNewTask()
  const {
    overview,
    tasks,
    repositories,
    modelSettings,
    loading,
    refresh,
    lastUpdated,
  } = useWorkspace()

  const activeTasks = tasks
    .filter((task) => isTaskActiveStatus(task.status))
    .sort(
      (a, b) =>
        new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
    )
  const attention = tasks.filter(needsAttention)
  const doneTasks = tasks
    .filter((task) => isTaskDoneStatus(task.status))
    .sort(
      (a, b) =>
        new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
    )
    .slice(0, 4)
  const userName = me?.user?.name || me?.user?.login || ''
  const aiReady = Boolean(
    modelSettings?.api_key_set && (modelSettings.model || modelSettings.provider),
  )
  const worker = overview?.health.worker
  const workerLabel = !worker?.seen
    ? '未连接'
    : worker.alive
      ? '运行中'
      : worker.stale
        ? '心跳超时'
        : '已停止'
  const health = [
    {
      label: 'AI 配置',
      value: aiReady
        ? (modelSettings?.model || '已就绪').split('/').pop() || '已就绪'
        : '待配置',
      ok: aiReady,
      to: '/settings',
    },
    {
      label: 'Worker',
      value: workerLabel,
      ok: Boolean(worker?.alive),
      to: '/monitoring',
    },
    {
      label: 'Webhook',
      value: overview?.health.webhook?.alive ? '在线' : '未连接',
      ok: Boolean(overview?.health.webhook?.alive),
      to: '/monitoring',
    },
    {
      label: 'Docker 沙箱',
      value: overview?.health.sandbox?.docker_available ? '可用' : '未启用',
      ok: Boolean(overview?.health.sandbox?.docker_available),
      to: '/advanced',
    },
  ]

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader
        segments={[{ label: '工作区' }]}
        leaf="工作台"
        actions={
          <>
            <HeaderButton title="刷新数据" onClick={() => void refresh(true)}>
              <Icon name="refresh" className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">刷新</span>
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

      <div className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-1.5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[12px] text-text-faint">
              {getGreeting()}
              {userName ? `，${userName}` : ''}
            </p>
            <h1 className="mt-1 text-[26px] font-semibold tracking-[-0.03em] text-text">
              你的 AI 修复工作台
            </h1>
            <p className="mt-1.5 max-w-2xl text-[13px] leading-5 text-text-muted">
              从 Issue 到 Draft PR，所有自动修复、运行记录和成本都集中在这里。
            </p>
          </div>
          <div className="text-[11px] text-text-faint">
            {lastUpdated
              ? `更新于 ${new Date(lastUpdated).toLocaleTimeString('zh-CN', {
                  hour: '2-digit',
                  minute: '2-digit',
                })}`
              : loading
                ? '正在加载…'
                : ''}
          </div>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <KpiCard
            icon="clock"
            label="进行中"
            value={String(activeTasks.length)}
            hint={
              activeTasks.length > 0
                ? 'AI 正在后台处理，可关闭页面'
                : '当前没有进行中的任务'
            }
            to="/tasks?filter=active"
            tone="text-warning"
          />
          <KpiCard
            icon="inbox"
            label="需要处理"
            value={String(attention.length)}
            hint={attention.length > 0 ? '失败或可恢复的任务' : '一切正常'}
            to="/inbox"
            tone="text-danger"
          />
          <KpiCard
            icon="repo"
            label="已连接仓库"
            value={String(repositories.length)}
            hint={`${repositories.filter((repo) => repo.enabled).length} 个已启用自动修复`}
            to="/repositories"
            tone="text-text-faint"
          />
          <KpiCard
            icon="dollar"
            label="今日成本"
            value={money(overview?.costs.today_usd ?? 0)}
            hint={
              overview?.costs.daily_cost_limit
                ? `预算上限 ${money(overview.costs.daily_cost_limit)}`
                : '未设置每日预算'
            }
            to="/usage"
            tone="text-success"
          />
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="space-y-4">
            <Panel
              title={`进行中的任务${activeTasks.length ? ` · ${activeTasks.length}` : ''}`}
              action={
                <Link
                  to="/tasks?filter=active"
                  className="text-[11px] text-text-faint transition hover:text-text"
                >
                  查看全部
                </Link>
              }
            >
              {loading && tasks.length === 0 ? (
                <div className="space-y-1 p-2">
                  {Array.from({ length: 3 }).map((_, index) => (
                    <div
                      key={index}
                      className="h-11 animate-pulse rounded-lg bg-surface-hover"
                    />
                  ))}
                </div>
              ) : activeTasks.length > 0 ? (
                <div className="p-1.5">
                  {activeTasks.slice(0, 6).map((task) => (
                    <TaskRow key={task.id} task={task} />
                  ))}
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center px-4 py-10 text-center">
                  <div className="flex h-9 w-9 items-center justify-center rounded-full bg-surface-hover text-text-faint">
                    <Icon name="sparkles" className="h-4 w-4" />
                  </div>
                  <p className="mt-3 text-[13px] font-medium text-text">
                    还没有进行中的任务
                  </p>
                  <p className="mt-1 text-[12px] text-text-faint">
                    描述一个问题，AI 会阅读仓库并生成修复。
                  </p>
                  <button
                    type="button"
                    onClick={() => openNewTask()}
                    className="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface px-3 text-[12px] font-medium text-text transition hover:bg-surface-hover"
                  >
                    <Icon name="plus" className="h-3.5 w-3.5" />
                    新建任务
                  </button>
                </div>
              )}
            </Panel>

            <Panel
              title="最近完成"
              action={
                <Link
                  to="/tasks?filter=done"
                  className="text-[11px] text-text-faint transition hover:text-text"
                >
                  查看全部
                </Link>
              }
            >
              {doneTasks.length > 0 ? (
                <div className="p-1.5">
                  {doneTasks.map((task) => (
                    <TaskRow key={task.id} task={task} />
                  ))}
                </div>
              ) : (
                <div className="px-4 py-8 text-center text-[12px] text-text-faint">
                  完成的任务会出现在这里。
                </div>
              )}
            </Panel>
          </div>

          <div className="space-y-4">
            <Panel title="工作区状态">
              <div className="divide-y divide-border">
                {health.map((item) => (
                  <Link
                    key={item.label}
                    to={item.to}
                    className="flex h-10 items-center gap-2 px-3 transition hover:bg-surface-hover"
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${item.ok ? 'bg-success' : 'bg-text-faint/50'}`}
                    />
                    <span className="flex-1 text-[12px] text-text-muted">
                      {item.label}
                    </span>
                    <span className="max-w-[150px] truncate text-[12px] font-medium text-text">
                      {item.value}
                    </span>
                  </Link>
                ))}
              </div>
            </Panel>

            <Panel
              title="仓库"
              action={
                <Link
                  to="/repositories"
                  className="text-[11px] text-text-faint transition hover:text-text"
                >
                  管理
                </Link>
              }
            >
              {repositories.length > 0 ? (
                <div className="divide-y divide-border">
                  {repositories.slice(0, 5).map((repo) => {
                    const repoActive = tasks.filter(
                      (task) =>
                        task.repository === repo.full_name &&
                        isTaskActiveStatus(task.status),
                    ).length
                    return (
                      <Link
                        key={repo.full_name}
                        to={`/tasks?repo=${encodeURIComponent(repo.full_name)}`}
                        className="flex h-10 items-center gap-2 px-3 transition hover:bg-surface-hover"
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${repo.enabled ? 'bg-success' : 'bg-text-faint/50'}`}
                        />
                        <span className="min-w-0 flex-1 truncate text-[12px] text-text">
                          {repo.full_name}
                        </span>
                        <span className="text-[10px] tabular-nums text-text-faint">
                          {repoActive > 0 ? `${repoActive} 进行中` : ''}
                        </span>
                      </Link>
                    )
                  })}
                </div>
              ) : (
                <div className="px-4 py-8 text-center text-[12px] text-text-faint">
                  还没有连接仓库。
                  <Link
                    to="/onboarding"
                    className="ml-1 text-text underline-offset-2 hover:underline"
                  >
                    去连接
                  </Link>
                </div>
              )}
            </Panel>
          </div>
        </div>
      </div>
    </div>
  )
}
