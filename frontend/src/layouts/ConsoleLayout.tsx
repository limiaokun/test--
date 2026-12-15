import { Outlet } from 'react-router-dom'
import { Sidebar } from '../components/layout/Sidebar'
import { NewTaskProvider } from '../components/tasks/NewTaskContext'
import { useConsoleStatus } from '../hooks/useConsoleStatus'
import { StatusContext } from '../hooks/StatusContext'

export function ConsoleLayout() {
  const status = useConsoleStatus(8000)
  return (
    <StatusContext.Provider value={status}>
      <NewTaskProvider>
        <div className="flex min-h-dvh bg-bg text-text">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <Outlet />
          </div>
        </div>
      </NewTaskProvider>
    </StatusContext.Provider>
  )
}
