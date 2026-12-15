import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../lib/auth'
import { friendlyError } from '../../lib/errors'
import { Icon } from './Icon'
import { buttonClass, Spinner } from './ui'

export function AuthGate({ children }: { children: ReactNode }) {
  const { me, loading, error, authenticated, refresh } = useAuth()
  const location = useLocation()

  if (loading && !me) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg px-5">
        <div className="flex flex-col items-center gap-4 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary text-white shadow-lg shadow-primary/20">
            <Icon name="sparkles" className="h-6 w-6" />
          </div>
          <div>
            <div className="text-sm font-semibold text-text">正在打开工作台</div>
            <div className="mt-1 flex items-center justify-center gap-2 text-xs text-text-muted">
              <Spinner className="h-3.5 w-3.5" />
              检查登录状态…
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (error && !me) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg px-5">
        <div className="w-full max-w-md rounded-2xl border border-border bg-surface p-7 text-center shadow-sm">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-danger/10 text-danger">
            <Icon name="alert" className="h-5 w-5" />
          </div>
          <h1 className="mt-4 text-lg font-semibold text-text">暂时无法连接工作台</h1>
          <p className="mt-2 text-sm leading-6 text-text-muted">{friendlyError(error)}</p>
          <button
            type="button"
            className={buttonClass('primary', 'md', 'mt-5')}
            onClick={() => void refresh()}
          >
            <Icon name="refresh" className="h-4 w-4" />
            重试
          </button>
        </div>
      </div>
    )
  }

  if (!authenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  return <>{children}</>
}
