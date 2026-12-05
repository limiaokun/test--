import { Outlet } from 'react-router-dom'
import { Sidebar } from '../components/layout/Sidebar'
import { useConsoleStatus } from '../hooks/useConsoleStatus'
import { StatusContext } from '../hooks/StatusContext'

export function ConsoleLayout() {
  const status = useConsoleStatus(5000)
  return (
    <StatusContext.Provider value={status}>
      <div className="flex min-h-screen bg-bg text-text">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Outlet />
        </div>
      </div>
    </StatusContext.Provider>
  )
}
