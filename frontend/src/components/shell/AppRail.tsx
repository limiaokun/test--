import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../../lib/auth'
import { needsAttention } from '../../lib/taskCopy'
import { Icon, type IconName } from '../common/Icon'
import { Avatar } from './Avatar'
import { useWorkspace } from './WorkspaceContext'

const ITEMS: Array<{ to: string; label: string; icon: IconName; exact?: boolean }> = [
  { to: '/', label: '工作台', icon: 'home', exact: true },
  { to: '/inbox', label: '收件箱', icon: 'inbox' },
  { to: '/tasks', label: '任务', icon: 'tasks' },
  { to: '/team', label: '智能体', icon: 'bot' },
  { to: '/usage', label: '用量', icon: 'chart' },
]

function railClass(active: boolean): string {
  return `relative flex w-[52px] flex-col items-center gap-1 rounded-lg py-1.5 transition-colors ${
    active
      ? 'bg-surface-selected text-text'
      : 'text-text-muted hover:bg-surface-hover hover:text-text'
  }`
}

export function AppRail() {
  const { me } = useAuth()
  const { tasks } = useWorkspace()
  const attention = tasks.filter(needsAttention).length
  const displayName = me?.user?.name || me?.user?.login || '账户'

  return (
    <aside className="sticky top-0 hidden h-dvh w-[60px] shrink-0 flex-col items-center bg-app-shell py-3 md:flex">
      <Link
        to="/"
        aria-label="返回工作台"
        className="mb-4 flex size-9 items-center justify-center rounded-lg bg-text text-white shadow-sm"
      >
        <Icon name="sparkles" className="h-4 w-4" />
      </Link>

      <nav className="flex flex-1 flex-col items-center gap-1" aria-label="主导航">
        {ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.exact}
            title={item.label}
            className={({ isActive }) => railClass(isActive)}
          >
            <Icon name={item.icon} className="h-[18px] w-[18px]" />
            <span className="rail-label">{item.label}</span>
            {item.to === '/inbox' && attention > 0 ? (
              <span className="absolute right-1.5 top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[9px] font-semibold leading-none text-white ring-2 ring-app-shell">
                {attention > 99 ? '99+' : attention}
              </span>
            ) : null}
          </NavLink>
        ))}
      </nav>

      <div className="flex flex-col items-center gap-1">
        <Link
          to="/advanced"
          title="高级工具"
          className="flex size-9 items-center justify-center rounded-lg text-text-muted transition hover:bg-surface-hover hover:text-text"
        >
          <Icon name="terminal" className="h-[18px] w-[18px]" />
        </Link>
        <Link
          to="/settings"
          title="设置"
          className="flex size-9 items-center justify-center rounded-lg text-text-muted transition hover:bg-surface-hover hover:text-text"
        >
          <Icon name="settings" className="h-[18px] w-[18px]" />
        </Link>
        <Link to="/settings" title={displayName} className="mt-1">
          <Avatar name={displayName} size="md" />
        </Link>
      </div>
    </aside>
  )
}
