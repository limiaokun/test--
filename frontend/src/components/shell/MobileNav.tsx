import { NavLink } from 'react-router-dom'
import { Icon } from '../common/Icon'

const ITEMS = [
  { to: '/', label: '首页', icon: 'home' as const, exact: true },
  { to: '/tasks', label: '任务', icon: 'tasks' as const },
  { to: '/repositories', label: '仓库', icon: 'repo' as const },
  { to: '/settings', label: '设置', icon: 'settings' as const, exact: true },
]

export function MobileNav() {
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-bg/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
      aria-label="移动端导航"
    >
      <div className="grid h-14 grid-cols-4">
        {ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.exact}
            className={({ isActive }) =>
              `flex flex-col items-center justify-center gap-0.5 text-[10px] font-medium transition ${
                isActive ? 'text-text' : 'text-text-muted'
              }`
            }
          >
            <Icon name={item.icon} className="h-5 w-5" />
            {item.label}
          </NavLink>
        ))}
      </div>
    </nav>
  )
}
