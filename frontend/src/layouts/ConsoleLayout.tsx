import { Outlet } from 'react-router-dom'
import { AppRail } from '../components/shell/AppRail'
import { MobileNav } from '../components/shell/MobileNav'
import { WorkspaceProvider } from '../components/shell/WorkspaceContext'
import { WorkspaceSidebar } from '../components/shell/WorkspaceSidebar'
import { NewTaskProvider } from '../components/tasks/NewTaskContext'
import { useConsoleStatus } from '../hooks/useConsoleStatus'
import { StatusContext } from '../hooks/StatusContext'

export function ConsoleLayout() {
  const status = useConsoleStatus(8000)
  return (
    <StatusContext.Provider value={status}>
      <WorkspaceProvider>
        <NewTaskProvider>
          <div className="flex h-dvh overflow-hidden bg-app-shell text-text">
            <AppRail />
            <div className="flex min-w-0 flex-1 flex-col md:py-2 md:pr-2">
              <div className="app-card flex min-h-0 flex-1 overflow-hidden bg-bg md:rounded-xl md:border md:border-border">
                <WorkspaceSidebar />
                <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto">
                  <Outlet />
                </main>
              </div>
            </div>
            <MobileNav />
          </div>
        </NewTaskProvider>
      </WorkspaceProvider>
    </StatusContext.Provider>
  )
}
