import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'
import { friendlyError } from '../../lib/errors'
import {
  fetchBoundRepos,
  fetchConsoleBootstrap,
  fetchOverview,
  getModelSettings,
  listTasks,
} from '../../lib/platformApi'
import { isTaskActiveStatus } from '../../lib/taskCopy'
import type {
  BoundRepository,
  ModelSettings,
  PlatformOverview,
  PlatformTask,
} from '../../types/platform'

export interface WorkspaceData {
  overview: PlatformOverview | null
  tasks: PlatformTask[]
  repositories: BoundRepository[]
  modelSettings: ModelSettings | null
  loading: boolean
  error: string | null
  lastUpdated: string | null
  refresh: (silent?: boolean) => Promise<void>
}

const WorkspaceContext = createContext<WorkspaceData | null>(null)

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [overview, setOverview] = useState<PlatformOverview | null>(null)
  const [tasks, setTasks] = useState<PlatformTask[]>([])
  const [repositories, setRepositories] = useState<BoundRepository[]>([])
  const [modelSettings, setModelSettings] = useState<ModelSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    setError(null)

    // One round-trip for the workspace shell; fall back to the individual
    // endpoints so older self-hosted backends keep working.
    const bootstrap = await fetchConsoleBootstrap(200).catch(() => null)
    if (bootstrap) {
      setOverview(bootstrap.overview)
      setTasks(bootstrap.tasks || [])
      setRepositories(bootstrap.repositories || [])
      setModelSettings(bootstrap.model_settings || null)
      setLastUpdated(bootstrap.generated_at || new Date().toISOString())
      setLoading(false)
      return
    }

    const [overviewResult, tasksResult, reposResult, modelResult] =
      await Promise.allSettled([
        fetchOverview(),
        listTasks({ limit: 200 }),
        fetchBoundRepos(),
        getModelSettings(),
      ])

    if (overviewResult.status === 'fulfilled') setOverview(overviewResult.value)
    if (tasksResult.status === 'fulfilled') setTasks(tasksResult.value)
    if (reposResult.status === 'fulfilled') setRepositories(reposResult.value)
    if (modelResult.status === 'fulfilled') setModelSettings(modelResult.value)

    if (
      overviewResult.status === 'rejected' &&
      tasksResult.status === 'rejected'
    ) {
      setError(
        friendlyError(
          overviewResult.status === 'rejected'
            ? overviewResult.reason
            : tasksResult.status === 'rejected'
              ? tasksResult.reason
              : null,
        ),
      )
    }
    setLastUpdated(new Date().toISOString())
    setLoading(false)
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const hasActiveTasks = useMemo(
    () => tasks.some((task) => isTaskActiveStatus(task.status)),
    [tasks],
  )

  useEffect(() => {
    if (!hasActiveTasks) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh(true)
    }, 15_000)
    return () => window.clearInterval(timer)
  }, [hasActiveTasks, refresh])

  useEffect(() => {
    const onFocus = () => {
      if (document.visibilityState === 'visible') void refresh(true)
    }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [refresh])

  const value = useMemo<WorkspaceData>(
    () => ({
      overview,
      tasks,
      repositories,
      modelSettings,
      loading,
      error,
      lastUpdated,
      refresh,
    }),
    [
      error,
      lastUpdated,
      loading,
      modelSettings,
      overview,
      refresh,
      repositories,
      tasks,
    ],
  )

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  )
}

export function useWorkspace(): WorkspaceData {
  const context = useContext(WorkspaceContext)
  if (!context) throw new Error('useWorkspace 必须在 WorkspaceProvider 内使用')
  return context
}
