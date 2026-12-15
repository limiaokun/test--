import { Link, NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../../lib/auth'
import { ADVANCED_PATHS, PRIMARY_NAV } from '../../lib/navigation'
import { Icon } from '../common/Icon'

function isAdvancedPath(pathname: string): boolean {
  if (pathname === '/advanced') return true
  for (const path of ADVANCED_PATHS) {
    if (pathname === path || pathname.startsWith(`${path}/`)) return true
  }
  return false
}

function navClass(active: boolean) {
  return `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
    active
      ? 'bg-primary/10 text-primary'
      : 'text-text-muted hover:bg-surface-hover hover:text-text'
  }`
}

export function Sidebar() {
  const { me } = useAuth()
  const location = useLocation()
  const advancedActive = isAdvancedPath(location.pathname)
  const displayName = me?.user?.name || me?.user?.login || '当前账户'

  return (
    <>
      <aside className="sticky top-0 hidden h-dvh w-[248px] shrink-0 flex-col border-r border-border/80 bg-sidebar/95 md:flex">
        <div className="px-4 pb-5 pt-5">
          <Link
            to="/"
            className="flex items-center gap-3 rounded-xl px-2 py-1.5"
            aria-label="返回首页"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-white shadow-sm shadow-primary/20">
              <Icon name="sparkles" className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold tracking-tight">
                issue-fix-bot
              </div>
              <div className="mt-0.5 text-xs text-text-muted">AI 工作台</div>
            </div>
          </Link>
        </div>

        <nav className="flex-1 px-3 py-1" aria-label="主导航">
          <div className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-text-muted/80">
            工作区
          </div>
          <ul className="space-y-1">
            {PRIMARY_NAV.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.exact}
                  className={({ isActive }) => navClass(isActive)}
                >
                  <Icon name={item.icon} className="h-[18px] w-[18px]" />
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>

          <div className="my-5 border-t border-border/80" />
          <Link to="/advanced" className={navClass(advancedActive)}>
            <Icon name="terminal" className="h-[18px] w-[18px]" />
            高级工具
            <Icon name="arrow-right" className="ml-auto h-3.5 w-3.5 opacity-50" />
          </Link>
        </nav>

        <div className="border-t border-border/80 p-3">
          <Link
            to="/settings"
            className="flex items-center gap-3 rounded-xl p-2.5 transition hover:bg-surface-hover"
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-hover text-sm font-semibold text-text">
              {displayName.slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-text">{displayName}</div>
              <div className="truncate text-xs text-text-muted">
                {me?.tenant?.name || me?.workspace?.name || '个人工作区'}
              </div>
            </div>
            <Icon name="settings" className="h-4 w-4 shrink-0 text-text-muted" />
          </Link>
        </div>
      </aside>

      <nav
        className="fixed inset-x-0 bottom-0 z-40 border-t border-border/80 bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
        aria-label="移动端主导航"
      >
        <div className="grid h-[68px] grid-cols-4">
          {PRIMARY_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.exact}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition ${
                  isActive ? 'text-primary' : 'text-text-muted'
                }`
              }
            >
              <Icon name={item.icon} className="h-5 w-5" />
              {item.label}
            </NavLink>
          ))}
        </div>
      </nav>
    </>
  )
}
