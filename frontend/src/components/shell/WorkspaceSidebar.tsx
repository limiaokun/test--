import { Link, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import { useAuth } from '../../lib/auth'
import {
  isTaskActiveStatus,
  needsAttention,
} from '../../lib/taskCopy'
import { Icon, type IconName } from '../common/Icon'
import { Avatar } from './Avatar'
import { useWorkspace } from './WorkspaceContext'

function Section({
  title,
  action,
  children,
}: {
  title: string
  action?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="mt-4 first:mt-1">
      <div className="flex items-center justify-between px-2 pb-1">
        <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-text-faint">
          {title}
        </div>
        {action}
      </div>
      <div className="space-y-0.5">{children}</div>
    </section>
  )
}

function SideLink({
  to,
  icon,
  label,
  count,
  tone = 'muted',
  exact = false,
}: {
  to: string
  icon?: IconName
  label: string
  count?: number
  tone?: 'muted' | 'danger'
  exact?: boolean
}) {
  const location = useLocation()
  const current = exact
    ? location.pathname + location.search === to
    : location.pathname === to
  return (
    <Link
      to={to}
      className={`group flex h-8 items-center gap-2 rounded-md px-2 text-[13px] transition ${
        current
          ? 'bg-surface-selected font-medium text-text'
          : 'text-text-muted hover:bg-surface-hover hover:text-text'
      }`}
    >
      {icon ? (
        <Icon
          name={icon}
          className={`h-4 w-4 shrink-0 ${current ? 'text-text' : 'text-text-faint group-hover:text-text-muted'}`}
        />
      ) : (
        <span className="h-4 w-4 shrink-0" />
      )}
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {count != null && count > 0 ? (
        <span
          className={`rounded px-1.5 py-0.5 text-[10px] tabular-nums ${
            tone === 'danger'
              ? 'bg-danger/10 text-danger'
              : 'text-text-faint'
          }`}
        >
          {count > 999 ? '999+' : count}
        </span>
      ) : null}
    </Link>
  )
}

export function WorkspaceSidebar() {
  const { me } = useAuth()
  const { tasks, repositories } = useWorkspace()
  const location = useLocation()
  const activeCount = tasks.filter((task) => isTaskActiveStatus(task.status)).length
  const attention = tasks.filter(needsAttention).length
  const displayName = me?.user?.name || me?.user?.login || '当前账户'
  const workspaceName =
    me?.tenant?.name || me?.workspace?.name || '个人工作区'

  const taskCountByRepo = new Map<string, number>()
  for (const task of tasks) {
    taskCountByRepo.set(
      task.repository,
      (taskCountByRepo.get(task.repository) || 0) + 1,
    )
  }

  return (
    <aside className="hidden w-[236px] shrink-0 flex-col border-r border-border bg-sidebar lg:flex">
      <div className="px-2 pb-1 pt-2">
        <Link
          to="/"
          className="flex items-center gap-2 rounded-lg px-2 py-2 transition hover:bg-surface-hover"
        >
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-surface text-text">
            <Icon name="sparkles" className="h-4 w-4" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-semibold leading-4 text-text">
              {workspaceName}
            </span>
            <span className="block truncate text-[11px] leading-4 text-text-faint">
              issue-fix-bot
            </span>
          </span>
          <Icon name="chevron-down" className="h-3.5 w-3.5 text-text-faint" />
        </Link>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        <Section title="任务">
          <SideLink
            to="/tasks?filter=active"
            icon="clock"
            label="进行中"
            count={activeCount}
          />
          <SideLink
            to="/tasks"
            icon="tasks"
            label="全部任务"
            count={tasks.length}
            exact
          />
          <SideLink
            to="/inbox"
            icon="inbox"
            label="需要处理"
            count={attention}
            tone="danger"
          />
        </Section>

        <Section
          title="仓库"
          action={
            <Link
              to="/repositories"
              className="flex h-5 w-5 items-center justify-center rounded text-text-faint transition hover:bg-surface-hover hover:text-text"
              aria-label="管理仓库"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
            </Link>
          }
        >
          {repositories.slice(0, 7).map((repo) => {
            const active = location.pathname === '/repositories'
            return (
              <Link
                key={repo.full_name}
                to={`/tasks?repo=${encodeURIComponent(repo.full_name)}`}
                className={`group flex h-8 items-center gap-2 rounded-md px-2 text-[13px] transition ${
                  active
                    ? 'text-text'
                    : 'text-text-muted hover:bg-surface-hover hover:text-text'
                }`}
              >
                <span
                  className={`h-2 w-2 shrink-0 rounded-full ${
                    repo.enabled ? 'bg-success' : 'bg-text-faint/50'
                  }`}
                />
                <span className="min-w-0 flex-1 truncate">
                  {repo.full_name.split('/')[1] || repo.full_name}
                </span>
                <span className="text-[10px] tabular-nums text-text-faint">
                  {taskCountByRepo.get(repo.full_name) || ''}
                </span>
              </Link>
            )
          })}
          {repositories.length === 0 ? (
            <Link
              to="/repositories"
              className="flex h-8 items-center gap-2 rounded-md px-2 text-[12px] text-text-faint transition hover:bg-surface-hover hover:text-text"
            >
              <Icon name="repo" className="h-4 w-4" />
              连接第一个仓库
            </Link>
          ) : null}
          {repositories.length > 7 ? (
            <Link
              to="/repositories"
              className="flex h-8 items-center rounded-md px-2 text-[12px] text-text-faint transition hover:bg-surface-hover hover:text-text"
            >
              全部 {repositories.length} 个仓库
            </Link>
          ) : null}
        </Section>

        <Section title="资源">
          <SideLink to="/inbox" icon="inbox" label="收件箱" count={attention} />
          <SideLink to="/team" icon="bot" label="智能体" />
          <SideLink to="/usage" icon="chart" label="用量" />
          <SideLink to="/skills" icon="wand" label="技能" />
          <SideLink to="/fleet" icon="activity" label="运行策略" />
          <SideLink to="/advanced" icon="terminal" label="高级工具" />
        </Section>
      </div>

      <div className="border-t border-border p-2">
        <Link
          to="/settings"
          className="flex items-center gap-2 rounded-lg p-1.5 transition hover:bg-surface-hover"
        >
          <Avatar name={displayName} size="md" />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium leading-4 text-text">
              {displayName}
            </span>
            <span className="block truncate text-[11px] leading-4 text-text-faint">
              {workspaceName}
            </span>
          </span>
          <Icon name="settings" className="h-4 w-4 shrink-0 text-text-faint" />
        </Link>
      </div>
    </aside>
  )
}
