import { NavLink } from 'react-router-dom'

const NAV = [
  {
    group: '概览',
    items: [{ to: '/dashboard', label: '仪表盘' }],
  },
  {
    group: '工作区',
    items: [
      { to: '/projects', label: '项目' },
      { to: '/requirements', label: '需求' },
      { to: '/context', label: '上下文' },
      { to: '/plans', label: '计划' },
      { to: '/decisions', label: '审批' },
      { to: '/agents', label: 'Agents' },
      { to: '/skills', label: 'Skills' },
      { to: '/orchestrations', label: '编排' },
      { to: '/workflows', label: '工作流' },
      { to: '/integrations', label: '集成/沙箱' },
      { to: '/tasks', label: '任务' },
      { to: '/repositories', label: '仓库' },
      { to: '/fleet', label: 'Fleet 策略' },
    ],
  },
  {
    group: '运维',
    items: [
      { to: '/queue', label: '队列' },
      { to: '/monitoring', label: '监控' },
      { to: '/audit', label: '审计' },
    ],
  },
  {
    group: '分析',
    items: [{ to: '/costs', label: '成本' }],
  },
  {
    group: '账户',
    items: [
      { to: '/settings', label: '设置' },
      { to: '/login', label: '登录' },
      { to: '/onboarding', label: '引导' },
    ],
  },
]

export function Sidebar() {
  return (
    <aside className="flex w-[248px] shrink-0 flex-col border-r border-border bg-sidebar">
      <div className="border-b border-border px-5 py-5">
        <div className="text-sm font-semibold tracking-tight">issue-fix-bot</div>
        <div className="mt-1 text-xs text-text-muted">自动修复运维台</div>
      </div>
      <nav className="flex-1 overflow-y-auto px-3 py-4">
        {NAV.map((section) => (
          <div key={section.group} className="mb-5">
            <div className="mb-2 px-2 text-[11px] font-medium uppercase tracking-wider text-text-muted">
              {section.group}
            </div>
            <ul className="space-y-1">
              {section.items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    className={({ isActive }) =>
                      `block rounded-md px-3 py-2 text-sm transition ${
                        isActive
                          ? 'bg-surface-hover text-text'
                          : 'text-text-muted hover:bg-surface-hover/70 hover:text-text'
                      }`
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </aside>
  )
}
